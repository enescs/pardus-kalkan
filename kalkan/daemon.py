"""Ana program: systemd servisi olarak root yetkisiyle çalışır.

Üç iş parçacığı (thread) vardır:
    1. İzleme: halka tamponda olay belirdiği anda uyanır ve olayı işler.
       Ayrı bir iş parçacığıdır çünkü hızlı bir fidye yazılımı dosya başına
       ~2 ms harcar; "50 ms'de bir bak" gibi bir zamanlayıcı onu ancak
       onlarca dosya sonra durdurabilirdi.
    2. Ana döngü (GLib): D-Bus isteklerini yanıtlar, zamanlayıcıları çalıştırır
       (30 sn'de bir sessiz grupları unut, N dk'da bir yedek al).
    3. Yedekleme: büyük klasörlerde saniyeler sürebileceği için ayrı çalışır.

Karar motorunu hem izleme iş parçacığı (olaylar) hem ana döngü (kullanıcı
kararları) kullandığından, motora her erişim tek bir kilitle (self.lock)
sıraya sokulur.
"""

import glob
import json
import os
import sys
import threading

from gi.repository import GLib

from . import config as config_module
from .backup import Backup
from .dbus_api import DBusService
from .decoys import Decoys
from .engine import Engine
from .monitor import Monitor
from .responder import Responder


class Daemon:
    def __init__(self):
        self.config = config_module.load()
        os.makedirs(self.config.state_dir, mode=0o700, exist_ok=True)
        self.whitelist_file = os.path.join(self.config.state_dir, "beyaz_liste.json")
        self.report_dir = os.path.join(self.config.state_dir, "olaylar")
        self._load_whitelist()

        self.protected = self.config.protected_dirs()
        self.decoys = Decoys()
        self.decoys.place(self.protected)
        self.backup = Backup(os.path.join(self.config.state_dir, "yedekler"))
        self.backup_lock = threading.Lock()
        if not self.backup.snapshots():
            self.snapshot()  # ilk yedek olmadan "mevcut dosya" bilgisi olmaz

        self.dbus = DBusService({
            "Status": self.status,
            "Incidents": self.incidents,
            "Decide": self.decide,
            "TakeSnapshot": self.snapshot_now,
        })
        self.engine = Engine(self.config, Responder(), self.backup, self.decoys, self.protected,
                             notify=self.dbus.emit_threat, report_dir=self.report_dir)
        self._load_old_incidents()
        self.lock = threading.Lock()                # motora aynı anda tek iş parçacığı
        self.monitor = Monitor(self._on_event)      # eBPF programını yükler

    # ---- kalıcı veriler ----------------------------------------------------

    def _load_whitelist(self):
        if os.path.exists(self.whitelist_file):
            with open(self.whitelist_file, encoding="utf-8") as f:
                self.config.whitelist += [p for p in json.load(f) if p not in self.config.whitelist]

    def _save_whitelist(self):
        added = [p for p in self.config.whitelist if p not in config_module.DEFAULT_WHITELIST]
        with open(self.whitelist_file, "w", encoding="utf-8") as f:
            json.dump(added, f, ensure_ascii=False, indent=2)

    def _load_old_incidents(self):
        for path in sorted(glob.glob(os.path.join(self.report_dir, "*.json"))):
            with open(path, encoding="utf-8") as f:
                incident = json.load(f)
            if incident.get("durum") == "bekliyor":
                # Servis, karar beklenirken yeniden başlamış (ör. paket güncellemesi).
                # Dondurulan süreç hâlâ duruyorsa olay bekliyor kalsın: kullanıcı yine
                # karar verebilsin, yoksa süreç sonsuza dek donuk kalırdı.
                if any(_is_stopped(pid) for pid in incident["pidler"]):
                    self.engine.paused_backups = True
                else:
                    incident["durum"] = "yarim_kaldi"  # süreç artık yok
            self.engine.incidents[incident["id"]] = incident

    # ---- yedekleme ---------------------------------------------------------

    def snapshot(self):
        with self.backup_lock:
            self.decoys.place(self.protected)  # yeni alt klasörlere de tuzak koy
            return self.backup.take(self.protected, skip=self.decoys.is_decoy,
                                    keep=self.config.backup_keep)

    def _periodic_snapshot(self):
        if not self.engine.paused_backups and not self.backup_lock.locked():
            threading.Thread(target=self.snapshot, daemon=True).start()
        return True  # GLib: zamanlayıcı devam etsin

    # ---- D-Bus yöntemleri --------------------------------------------------

    def status(self):
        with self.lock:
            return self._status()

    def _status(self):
        snaps = self.backup.snapshots()
        return {
            "durum": "uyari" if self.engine.paused_backups else "koruma_acik",
            "korunan_klasorler": self.protected,
            "tuzak_sayisi": len(self.decoys.paths),
            "yedek_sayisi": len(snaps),
            "son_yedek": snaps[-1][0] if snaps else None,
            "olay_sayisi": len(self.engine.incidents),
        }

    def incidents(self):
        with self.lock:
            return sorted(self.engine.incidents.values(), key=lambda i: i["zaman"], reverse=True)

    def decide(self, incident_id, action):
        with self.lock:
            result = self.engine.decide(incident_id, action)
            if "hata" not in result:
                if action == "izin":
                    self._save_whitelist()
                self.dbus.emit_decided(result)  # açık uyarı penceresi kapansın
            return result

    def snapshot_now(self):
        if self.engine.paused_backups:
            return {"hata": "Bekleyen bir olay varken yedek alınmaz"}
        return {"yedek": self.snapshot()}

    # ---- ana döngü ---------------------------------------------------------

    def _on_event(self, event):
        with self.lock:
            self.engine.handle(event)

    def _monitor_loop(self):
        while True:
            self.monitor.poll(1000)  # olay gelene kadar (en çok 1 sn) uyur

    def _cleanup(self):
        with self.lock:
            self.engine.forget_idle()
        return True

    def run(self):
        threading.Thread(target=self._monitor_loop, daemon=True).start()
        GLib.timeout_add_seconds(30, self._cleanup)
        GLib.timeout_add_seconds(self.config.backup_interval_minutes * 60, self._periodic_snapshot)
        print(f"Pardus Kalkan çalışıyor. Korunan klasörler: {self.protected}", flush=True)
        GLib.MainLoop().run()


def _is_stopped(pid):
    """Süreç var ve durdurulmuş (SIGSTOP, durum 'T') mu?"""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] == "T"
    except (OSError, IndexError):
        return False


def main():
    if os.geteuid() != 0:
        sys.exit("Pardus Kalkan servisi root olarak çalışmalıdır.")
    Daemon().run()


if __name__ == "__main__":
    main()

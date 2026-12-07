"""Karar motoru: projenin kalbi.

Akış:
    olay -> kök süreci bul -> tuzak mı? -> korunan klasörde mi? -> puanla
         -> eşik aşıldı ya da tuzağa dokunuldu -> ağacı DONDUR -> kullanıcıya SOR
    kullanıcı kararı:
         "sonlandir" -> SIGKILL + dokunduğu dosyaları yedekten geri getir
         "izin"      -> SIGCONT + programı beyaz listeye ekle

Motor dış dünyayla yalnızca kendisine verilen nesneler üzerinden konuşur
(responder, backup, decoys, notify). Bu sayede testlerde hepsinin yerine
sahtesini koyup motoru Windows'ta bile deneyebiliriz.
"""

import fnmatch
import json
import os
import time

from . import events, scoring


class Group:
    """Bir kök sürecin (ve alt süreçlerinin) izlenen durumu."""

    def __init__(self, root, exe, comm, now, window_seconds, long_window_seconds):
        self.root = root
        self.exe = exe
        self.comm = comm
        self.first_seen = now     # geri yüklemede bu andan önceki yedek kullanılır
        self.last_seen = now
        self.window = scoring.Window(window_seconds)            # hızlı saldırı (5 sn)
        self.long_window = scoring.Window(long_window_seconds)  # yavaş saldırı (60 sn)
        self.random_new = set()   # rastgele veri yazılmış yeni dosyalar (atomik değiştirme)
        # Dokunulan dosyalar (sürecin TÜM ömrü boyunca; yalnızca son 5 saniye değil):
        self.changed = set()      # yazılan, silinen ya da adı değiştirilen eski dosyalar
        self.created = set()      # yeniden adlandırma sonucu oluşan yeni adlar
        self.incident = None      # dondurulduysa olay kaydı


class Engine:
    def __init__(self, config, responder, backup, decoys, protected_dirs,
                 notify=lambda incident: None, report_dir=None, clock=time.time):
        self.config = config
        self.responder = responder
        self.backup = backup
        self.decoys = decoys
        self.protected_dirs = [os.path.join(d, "") for d in protected_dirs]
        self.notify = notify          # arayüze haber veren fonksiyon (D-Bus sinyali)
        self.report_dir = report_dir  # olay raporlarının yazılacağı klasör
        self.clock = clock
        self.groups = {}              # kök pid -> Group
        self.incidents = {}           # olay no -> olay kaydı
        self.paused_backups = False   # bekleyen bir olay varken yedek alınmaz
        # "İzin ver" denmiş ama kalıcı beyaz listeye alınmamış süreç ağaçları
        # (ör. python3 ile çalışan bir betik): kök pid -> programın yolu.
        self.allowed_roots = {}

    # ---- yardımcılar -------------------------------------------------------

    def is_protected(self, path):
        return any(path.startswith(d) for d in self.protected_dirs)

    @staticmethod
    def _matches(exe, patterns):
        return any(fnmatch.fnmatch(exe, pattern) for pattern in patterns)

    def is_whitelisted(self, exe):
        return self._matches(exe, self.config.whitelist)

    def _is_allowed_root(self, group):
        """Kullanıcı bu ağaca bir kez izin verdi mi? (pid yeniden kullanılırsa program farklıdır)"""
        allowed_exe = self.allowed_roots.get(group.root)
        return allowed_exe is not None and allowed_exe == self.responder.exe_of(group.root)

    # ---- olay işleme -------------------------------------------------------

    def handle(self, event):
        now = self.clock()
        if event.pid == os.getpid():
            return  # kendi geri yükleme yazmalarımız
        root = self.responder.root_of(event.pid)
        group = self.groups.get(root)
        if group is None:
            exe = self.responder.exe_of(event.pid)
            group = self.groups[root] = Group(root, exe, event.comm, now, self.config.window_seconds,
                                              self.config.long_window_seconds)
        group.last_seen = now
        if event.comm != group.comm:
            # Süreç exec() ile başka bir programa dönüşmüş (ör. bash -> python3):
            # beyaz liste ve uyarı penceresi için güncel programı kullan.
            group.comm = event.comm
            group.exe = self.responder.exe_of(event.pid)

        # 1) Tuzak dosya: puana bakmadan hemen dondur (beyaz listedeki programlar dâhil).
        if self.decoys.touched_by(event):
            self._freeze(group, "Tuzak dosyaya dokunuldu: " + event.path, now, event)
            return

        touches = [p for p in (event.path, event.new_path) if p and self.is_protected(p)]
        if not touches or self._is_allowed_root(group):
            return
        whitelisted = self.is_whitelisted(group.exe)
        if whitelisted and not (event.kind == events.UNLINK
                                and self._matches(group.exe, self.config.delete_still_counts)):
            return  # beyaz listedeki programın yalnızca zip/7z silmeleri puanlanır

        # 2) Hangi dosyalara dokunduğunu kaydet (geri yükleme bu listeyi kullanır).
        #    Yazmak için açtığı, yazdığı, sildiği ya da adını değiştirdiği her dosya.
        if self.is_protected(event.path):
            group.changed.add(event.path)
        if event.kind == events.RENAME and self.is_protected(event.new_path):
            group.created.add(event.new_path)

        # 3) Puanla. Süreç zaten donmuşsa yalnızca kayıt tutulur (tampondan gecikmeli
        #    gelen olaylar kaybolmasın diye).
        if group.incident:
            group.incident["dosyalar"] = sorted(group.changed)[:200]
            group.incident["olusturulan"] = sorted(group.created)[:200]
            self._save(group.incident)  # servis yeniden başlarsa liste kayıttan okunur
            return
        for signal, path in scoring.signals_for(event, self.backup.has_file,
                                                self.config.entropy_threshold, group.random_new):
            group.window.add(signal, path, now)
            group.long_window.add(signal, path, now)
        score = group.window.score(now)
        if score >= self.config.score_threshold:
            self._freeze(group, f"Şüphe puanı {score} (eşik {self.config.score_threshold})", now, event)
            return
        long_score = group.long_window.score(now)
        if long_score >= self.config.long_score_threshold:
            self._freeze(group, f"Yavaş saldırı: son {self.config.long_window_seconds:g} sn'de şüphe "
                                f"puanı {long_score} (eşik {self.config.long_score_threshold})", now, event)

    def forget_idle(self, idle_seconds=None):
        """Uzun süredir sessiz ve donmamış grupları unutur (bellek sınırsız büyümesin).

        Uzun pencere (60 sn) dolmadan grubu unutmayız; yoksa yavaş saldırının puanı silinirdi.
        """
        if idle_seconds is None:
            idle_seconds = max(60, self.config.long_window_seconds)
        now = self.clock()
        for root, group in list(self.groups.items()):
            if not group.incident and now - group.last_seen > idle_seconds:
                del self.groups[root]
        for root in list(self.allowed_roots):
            if not self.responder.exe_of(root):  # süreç sonlanmış
                del self.allowed_roots[root]

    # ---- müdahale ----------------------------------------------------------

    def _freeze(self, group, reason, event_time, event):
        if group.incident:
            return
        pids = self.responder.freeze(group.root)
        # Gerçek gecikme: tetikleyen sistem çağrısının çekirdekte olduğu andan
        # dondurmaya kadar. Olayın kuyrukta (halka tampon) beklediği süreyi de içerir;
        # tepki_ms ise yalnızca olayın işlenmeye başlamasından dondurmaya kadardır.
        delay_ms = (round((time.monotonic_ns() - event.kernel_ns) / 1e6, 2)
                    if event.kernel_ns else None)
        now = self.clock()
        self.paused_backups = True
        incident = {
            "id": time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{group.root}",
            "durum": "bekliyor",
            "program": group.comm,
            "yol": group.exe,
            "kok_pid": group.root,
            "pidler": pids,
            "neden": reason,
            "sinyaller": group.long_window.summary(now),  # son 60 sn (5 sn'liği de kapsar)
            "dosyalar": sorted(group.changed)[:200],
            "olusturulan": sorted(group.created)[:200],
            "zaman": now,
            "tepki_ms": round((now - event_time) * 1000, 2),
            "gercek_gecikme_ms": delay_ms,
        }
        group.incident = incident
        self.incidents[incident["id"]] = incident
        self._save(incident)
        self.notify(incident)

    def decide(self, incident_id, action):
        """Kullanıcının kararını uygular. action: 'sonlandir' ya da 'izin'."""
        incident = self.incidents.get(incident_id)
        if not incident or incident["durum"] != "bekliyor":
            return {"hata": "Bekleyen böyle bir olay yok"}
        group = self.groups.pop(incident["kok_pid"], None)

        if action == "sonlandir":
            self.responder.kill(incident["pidler"])
            # Geri yüklenecekler: dokunduğu ve yedekte olan dosyalar.
            # Karantinaya: oluşturduğu ve yedekte olmayan dosyalar (ör. *.kilitli).
            # Servis arada yeniden başladıysa grup bellekte yoktur: olay kaydındaki
            # dosya listelerini kullanırız.
            changed = group.changed if group else set(incident.get("dosyalar", []))
            created = group.created if group else set(incident.get("olusturulan", []))
            candidates = changed | created
            restore = {p for p in candidates if self.backup.has_file(p) and not self.decoys.is_decoy(p)}
            remove = {p for p in candidates if not self.backup.has_file(p) and not self.decoys.is_decoy(p)}
            quarantine = os.path.join(self.config.state_dir, "karantina", incident_id)
            started = group.first_seen if group else incident["zaman"]
            incident["geri_yukleme"] = self.backup.restore(restore, remove, started, quarantine)
            incident["durum"] = "sonlandirildi"
        elif action == "izin":
            exe = incident["yol"]
            if self._matches(exe, self.config.never_whitelist):
                # Yorumlayıcı, kabuk ya da kullanıcı klasöründeki bir program: yalnızca
                # bu süreç ağacına izin ver; program kalıcı beyaz listeye girmez.
                self.allowed_roots[incident["kok_pid"]] = self.responder.exe_of(incident["kok_pid"])
                incident["izin_kapsami"] = "yalnizca_bu_surec"
            else:
                if exe not in self.config.whitelist:
                    self.config.whitelist.append(exe)
                incident["izin_kapsami"] = "beyaz_liste"
            self.responder.resume(incident["pidler"])
            incident["durum"] = "izin_verildi"
        else:
            return {"hata": "Bilinmeyen karar: " + action}

        incident["karar_zamani"] = self.clock()
        self.paused_backups = any(i["durum"] == "bekliyor" for i in self.incidents.values())
        self._save(incident)
        return incident

    def _save(self, incident):
        """Olay raporunu JSON olarak yazar (bilgi işlem birimine iletilebilir)."""
        if self.report_dir:
            os.makedirs(self.report_dir, exist_ok=True)
            path = os.path.join(self.report_dir, incident["id"] + ".json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(incident, f, ensure_ascii=False, indent=2)

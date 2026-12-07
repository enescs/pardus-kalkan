"""Pardus Kalkan kullanıcı arayüzü (Python + GTK 3).

Kullanıcı oturumunda, normal yetkiyle çalışır. Root servisle yalnızca D-Bus
üzerinden konuşur (kalkan/dbus_api.py):
    - Paneldeki kalkan simgesi: yeşil = koruma açık, kırmızı = bekleyen uyarı.
    - Servis ThreatDetected sinyali yayınlayınca Türkçe uyarı penceresi açılır.
    - Kullanıcının kararı Decide() yöntemiyle servise iletilir.
"""

import datetime
import json
import os
import sys
import threading

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Notify", "0.7")
from gi.repository import Gio, GLib, Gtk, Notify  # noqa: E402

try:  # Ayatana AppIndicator: Xfce panelinde simge göstermenin modern yolu
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402
except (ValueError, ImportError):
    AppIndicator = None  # yoksa eski Gtk.StatusIcon kullanılır

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from kalkan import dbus_api  # noqa: E402

# Kendi simgelerimiz (/usr/share/icons/hicolor/scalable/status/ altına kurulur);
# Pardus'un simge temasında "security-high" gibi genel adlar bulunmuyor.
ICON_OK = "pardus-kalkan-ok"
ICON_ALERT = "pardus-kalkan-uyari"
ICON_DIR = "/usr/share/icons/hicolor/scalable/status"
STATUS_TEXT = {"bekliyor": "Karar bekliyor", "sonlandirildi": "Sonlandırıldı",
               "izin_verildi": "İzin verildi", "yarim_kaldi": "Yarım kaldı"}


def notify(title, body, critical=False):
    note = Notify.Notification.new(title, body, ICON_ALERT if critical else ICON_OK)
    note.set_timeout(10000)  # 10 sn sonra kaybolsun; asıl uyarı penceredir
    note.show()


def run_in_background(work, done):
    """D-Bus çağrısını ayrı iş parçacığında yapar ki pencere donmasın.

    GTK yalnızca ana iş parçacığından güncellenebilir; sonucu GLib.idle_add
    ile ana döngüye geri veririz.
    """
    def worker():
        try:
            result, error = work(), None
        except GLib.Error as e:
            result, error = None, e.message
        GLib.idle_add(done, result, error)
    threading.Thread(target=worker, daemon=True).start()


class AlertWindow(Gtk.Window):
    """'Şüpheli program durduruldu' penceresi."""

    def __init__(self, incident, on_closed):
        super().__init__(title="Pardus Kalkan - Fidye yazılımı şüphesi")
        self.incident = incident
        self.on_closed = on_closed
        self.deciding = False  # karar bu pencereden verildi ve sonucu bekleniyor
        self.set_keep_above(True)
        self.set_urgency_hint(True)
        self.set_default_size(560, 420)
        self.set_border_width(16)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(box)

        title = Gtk.Label(xalign=0)
        title.set_markup("<big><b>Şüpheli bir program durduruldu</b></big>")
        box.pack_start(title, False, False, 0)

        files = incident.get("dosyalar", [])
        details = Gtk.Label(xalign=0, wrap=True)
        details.set_markup(
            f"<b>Program:</b> {GLib.markup_escape_text(incident['program'])}"
            f"  ({GLib.markup_escape_text(incident.get('yol') or '?')})\n"
            f"<b>Neden:</b> {GLib.markup_escape_text(incident['neden'])}\n"
            f"<b>Süreçler:</b> {', '.join(map(str, incident['pidler']))}\n"
            f"<b>Dokunduğu dosyalar:</b> {len(files)}")
        box.pack_start(details, False, False, 0)

        listing = Gtk.TextView(editable=False, cursor_visible=False, monospace=True)
        listing.get_buffer().set_text("\n".join(files) or "(dosya yok)")
        scroll = Gtk.ScrolledWindow()
        scroll.add(listing)
        box.pack_start(scroll, True, True, 0)

        info = Gtk.Label(xalign=0, wrap=True)
        info.set_text("Program şu anda dondurulmuş durumda ve dosyalarınıza dokunamıyor. "
                      "Bu programı siz başlatmadıysanız sonlandırın.")
        box.pack_start(info, False, False, 0)

        self.status = Gtk.Label(xalign=0)
        box.pack_start(self.status, False, False, 0)

        buttons = Gtk.Box(spacing=8)
        self.allow_button = Gtk.Button(label="İzin ver")
        self.allow_button.connect("clicked", lambda _b: self.decide("izin"))
        self.kill_button = Gtk.Button(label="Sonlandır ve dosyaları geri getir")
        self.kill_button.get_style_context().add_class("destructive-action")
        self.kill_button.connect("clicked", lambda _b: self.decide("sonlandir"))
        buttons.pack_end(self.kill_button, False, False, 0)
        buttons.pack_end(self.allow_button, False, False, 0)
        box.pack_start(buttons, False, False, 0)

        self.connect("delete-event", lambda *_: True)  # karar verilmeden kapanmasın
        self.show_all()

    def decide(self, action):
        self.deciding = True
        self.allow_button.set_sensitive(False)
        self.kill_button.set_sensitive(False)
        self.status.set_text("İzin için yönetici parolası bekleniyor..." if action == "izin"
                             else "Sonlandırılıyor, dosyalar geri getiriliyor...")
        run_in_background(lambda: dbus_api.call("Decide", self.incident["id"], action), self.decided)

    def decided(self, result, error):
        if error or (result and "hata" in result):
            self.deciding = False
            self.status.set_text("Hata: " + (error or result["hata"]))
            self.allow_button.set_sensitive(True)
            self.kill_button.set_sensitive(True)
            return
        if result["durum"] == "sonlandirildi":
            report = result["geri_yukleme"]
            notify("Program sonlandırıldı",
                   f"{len(report['geri_yuklenen'])} dosya geri getirildi, "
                   f"{len(report['karantinaya_alinan'])} dosya karantinaya alındı, "
                   f"{len(report['kurtarilamayan'])} dosya kurtarılamadı.")
        elif result.get("izin_kapsami") == "yalnizca_bu_surec":
            notify("İzin verildi", f"{result['program']} devam ediyor. Bu program (yorumlayıcı ya da "
                                   "kullanıcı klasöründeki bir dosya) kalıcı beyaz listeye eklenmedi.")
        else:
            notify("İzin verildi", f"{result['program']} beyaz listeye eklendi ve devam ediyor.")
        self.destroy()
        self.on_closed(self.incident["id"])


class HistoryWindow(Gtk.Window):
    """Geçmiş olayların listesi."""

    def __init__(self, incidents):
        super().__init__(title="Pardus Kalkan - Olay geçmişi")
        self.set_default_size(760, 360)
        store = Gtk.ListStore(str, str, str, str, str)
        for i in incidents:
            when = datetime.datetime.fromtimestamp(i["zaman"]).strftime("%d.%m.%Y %H:%M:%S")
            restored = len(i.get("geri_yukleme", {}).get("geri_yuklenen", []))
            store.append([when, i["program"], i["neden"], STATUS_TEXT.get(i["durum"], i["durum"]),
                          str(restored)])
        view = Gtk.TreeView(model=store)
        for column, title in enumerate(["Zaman", "Program", "Neden", "Durum", "Geri getirilen"]):
            view.append_column(Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=column))
        scroll = Gtk.ScrolledWindow()
        scroll.add(view)
        self.add(scroll)
        self.show_all()


class TrayApp:
    def __init__(self):
        Notify.init("Pardus Kalkan")
        self.open_alerts = {}  # olay no -> pencere
        self.menu = self._build_menu()
        if AppIndicator:
            self.indicator = AppIndicator.Indicator.new(
                "pardus-kalkan", ICON_OK, AppIndicator.IndicatorCategory.SYSTEM_SERVICES)
            self.indicator.set_icon_theme_path(ICON_DIR)
            self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            self.indicator.set_menu(self.menu)
        else:
            self.indicator = Gtk.StatusIcon.new_from_icon_name(ICON_OK)
            self.indicator.connect("popup-menu", lambda icon, button, t: self.menu.popup(
                None, None, Gtk.StatusIcon.position_menu, icon, button, t))
        self._set_icon(ICON_OK)

        # Bağlantıyı self üzerinde tutmak şart: yerel değişkende kalırsa Python onu
        # __init__ bitince serbest bırakır, bağlantı kapanır ve abonelik kaybolur.
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.bus.signal_subscribe(dbus_api.BUS_NAME, dbus_api.INTERFACE, "ThreatDetected",
                             dbus_api.OBJECT_PATH, None, Gio.DBusSignalFlags.NONE,
                             self._on_threat_signal)
        self.bus.signal_subscribe(dbus_api.BUS_NAME, dbus_api.INTERFACE, "IncidentDecided",
                                  dbus_api.OBJECT_PATH, None, Gio.DBusSignalFlags.NONE,
                                  self._on_decided_signal)
        GLib.idle_add(self._show_pending)  # arayüz kapalıyken oluşmuş olaylar

    def _build_menu(self):
        menu = Gtk.Menu()
        for label, handler in [("Durum", self.show_status), ("Olay geçmişi", self.show_history),
                               ("Şimdi yedek al", self.take_snapshot), (None, None),
                               ("Çıkış", lambda _i: Gtk.main_quit())]:
            item = Gtk.SeparatorMenuItem() if label is None else Gtk.MenuItem(label=label)
            if handler:
                item.connect("activate", handler)
            menu.append(item)
        menu.show_all()
        return menu

    def _set_icon(self, name):
        if AppIndicator:
            self.indicator.set_icon_full(name, "Pardus Kalkan")
        else:
            self.indicator.set_from_icon_name(name)

    # ---- uyarılar ----------------------------------------------------------

    def _on_threat_signal(self, _conn, _sender, _path, _iface, _signal, parameters):
        self.show_alert(json.loads(parameters.unpack()[0]))

    def _on_decided_signal(self, _conn, _sender, _path, _iface, _signal, parameters):
        """Karar başka yerden (ör. sudo kalkan-ctl) verildiyse açık pencereyi kapat."""
        incident = json.loads(parameters.unpack()[0])
        window = self.open_alerts.get(incident["id"])
        if window and not window.deciding:  # bu pencereden verildiyse kendisi kapanır
            window.destroy()
            self._alert_closed(incident["id"])

    def show_alert(self, incident):
        if incident["id"] in self.open_alerts:
            return
        self._set_icon(ICON_ALERT)
        notify("Fidye yazılımı şüphesi!", f"{incident['program']} durduruldu. Karar vermeniz gerekiyor.",
               critical=True)
        self.open_alerts[incident["id"]] = AlertWindow(incident, self._alert_closed)

    def _alert_closed(self, incident_id):
        self.open_alerts.pop(incident_id, None)
        if not self.open_alerts:
            self._set_icon(ICON_OK)

    def _show_pending(self, tries_left=12):
        # Oturum açılışında arayüz servisten önce başlayabilir (servis açılışta
        # eBPF programını derler; disk önbelleği soğukken bu bir dakikaya kadar
        # sürebilir). Hemen hata vermek yerine 10 saniyede
        # bir, toplam 2 dakika deneriz.
        try:
            for incident in dbus_api.call("Incidents"):
                if incident["durum"] == "bekliyor":
                    self.show_alert(incident)
        except GLib.Error:
            if tries_left > 0:
                GLib.timeout_add_seconds(10, self._show_pending, tries_left - 1)
            else:
                notify("Pardus Kalkan", "Koruma servisine ulaşılamıyor. Servis çalışıyor mu?", critical=True)
        return False

    # ---- menü --------------------------------------------------------------

    def show_status(self, _item):
        def done(status, error):
            if error:
                text = "Servise ulaşılamıyor:\n" + error
            else:
                last = status["son_yedek"]
                last = datetime.datetime.fromtimestamp(last).strftime("%d.%m.%Y %H:%M") if last else "yok"
                text = ("Koruma açık.\n\n" if status["durum"] == "koruma_acik" else "Bekleyen bir uyarı var!\n\n")
                text += ("Korunan klasörler:\n  " + "\n  ".join(status["korunan_klasorler"]) +
                         f"\n\nTuzak dosya: {status['tuzak_sayisi']}"
                         f"\nYedek sayısı: {status['yedek_sayisi']} (son: {last})"
                         f"\nKayıtlı olay: {status['olay_sayisi']}")
            dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK,
                                       text="Pardus Kalkan durumu")
            dialog.format_secondary_text(text)
            dialog.run()
            dialog.destroy()
        run_in_background(lambda: dbus_api.call("Status"), done)

    def show_history(self, _item):
        run_in_background(lambda: dbus_api.call("Incidents"),
                          lambda result, error: HistoryWindow(result or []))

    def take_snapshot(self, _item):
        def done(result, error):
            if error or "hata" in result:
                notify("Yedek alınamadı", error or result["hata"], critical=True)
            else:
                notify("Yedek alındı", "Korunan klasörlerin yeni bir anlık görüntüsü alındı.")
        run_in_background(lambda: dbus_api.call("TakeSnapshot"), done)


def main():
    app = TrayApp()  # noqa: F841  (Gtk.main sürdükçe nesne yaşasın)
    Gtk.main()


if __name__ == "__main__":
    main()

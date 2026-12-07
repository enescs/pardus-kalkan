"""Servis ile arayüz arasındaki D-Bus arabirimi ve polkit yetki denetimi.

Servis root olarak çalışır, arayüz ise kullanıcı oturumunda. İkisi sistem
D-Bus'ı (system bus) üzerinden konuşur:

    Yöntemler (arayüz -> servis):
        Status()                  -> durum bilgisi (JSON metni)
        Incidents()               -> olay geçmişi (JSON metni)
        Decide(olay_no, karar)    -> 'sonlandir' ya da 'izin'          [polkit]
        TakeSnapshot()            -> hemen yedek al                     [polkit]
    Sinyal (servis -> arayüz):
        ThreatDetected(olay_json) -> bir süreç donduruldu, kullanıcıya sor
        IncidentDecided(olay_json)-> olaya karar verildi (pencere varsa kapansın;
                                     karar ör. kalkan-ctl ile verilmiş olabilir)

POLKIT: Bu yöntemler çağrıldığında polkit'e "çağıranın bu işleme izni var mı?"
diye sorarız. Kuralları data/tr.org.pardus.kalkan.policy dosyası belirler. İki
ayrı işlem vardır, çünkü riskleri farklıdır:

    tr.org.pardus.kalkan.manage -> "Sonlandır ve geri getir", "Şimdi yedek al".
        Aktif oturumdaki kullanıcı parola girmeden yapabilir. Kötüye kullanılsa
        bile sonuç güvenlidir: şüpheli süreç ölür, dosyalar yedekten döner.
    tr.org.pardus.kalkan.allow  -> "İzin ver" (süreci devam ettir, beyaz listeye al).
        Yönetici parolası ister. Fidye yazılımı da aktif oturumda, kullanıcı
        haklarıyla çalışır: parola istenmeseydi donmuş fidye yazılımının
        önceden başlattığı ikinci bir süreç "kalkan-ctl karar son izin" çağırıp
        onu kendisi çözebilir ve kalıcı olarak beyaz listeye ekleyebilirdi.

Uzaktan (ör. SSH) bağlanan biri ikisini de yapamaz; root her zaman yetkilidir.
"""

import json
import threading

from gi.repository import Gio, GLib

BUS_NAME = "tr.org.pardus.Kalkan"
OBJECT_PATH = "/tr/org/pardus/Kalkan"
INTERFACE = "tr.org.pardus.Kalkan1"
POLKIT_ACTION = "tr.org.pardus.kalkan.manage"
POLKIT_ALLOW_ACTION = "tr.org.pardus.kalkan.allow"
POLKIT_ALLOW_USER_INTERACTION = 1  # CheckAuthorization bayrağı: parola penceresi açılabilir
AUTH_TIMEOUT_MS = 120000           # kullanıcının parolayı yazması için süre


def required_action(method, args):
    """Yöntemin gerektirdiği polkit işlemi (gerekmiyorsa None)."""
    if method == "Decide":
        return POLKIT_ACTION if len(args) == 2 and args[1] == "sonlandir" else POLKIT_ALLOW_ACTION
    if method == "TakeSnapshot":
        return POLKIT_ACTION
    return None

INTROSPECTION = f"""
<node>
  <interface name="{INTERFACE}">
    <method name="Status"><arg type="s" direction="out"/></method>
    <method name="Incidents"><arg type="s" direction="out"/></method>
    <method name="Decide">
      <arg name="incident_id" type="s" direction="in"/>
      <arg name="action" type="s" direction="in"/>
      <arg type="s" direction="out"/>
    </method>
    <method name="TakeSnapshot"><arg type="s" direction="out"/></method>
    <signal name="ThreatDetected"><arg name="incident_json" type="s"/></signal>
    <signal name="IncidentDecided"><arg name="incident_json" type="s"/></signal>
  </interface>
</node>
"""


class DBusService:
    def __init__(self, handlers):
        """handlers: yöntem adı -> Python fonksiyonu (sözlük döndürür)."""
        self.handlers = handlers
        self.connection = None
        Gio.bus_own_name(Gio.BusType.SYSTEM, BUS_NAME, Gio.BusNameOwnerFlags.NONE,
                         self._on_bus_acquired, None, self._on_name_lost)

    def _on_bus_acquired(self, connection, _name):
        self.connection = connection
        info = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION).interfaces[0]
        connection.register_object(OBJECT_PATH, info, self._on_call, None, None)

    def _on_name_lost(self, _connection, _name):
        raise SystemExit("D-Bus adı alınamadı (servis zaten çalışıyor olabilir)")

    def _on_call(self, _conn, sender, _path, _iface, method, parameters, invocation):
        # Yöntemi (ve polkit denetimini) ayrı bir iş parçacığında çalıştır: uzun süren
        # bir yedekleme (TakeSnapshot) ya da kullanıcının parola yazmasını bekleyen
        # polkit sorusu ana döngüyü kilitleyip diğer çağrıları bekletmesin.
        threading.Thread(target=self._run, args=(sender, method, parameters.unpack(), invocation),
                         daemon=True).start()

    def _run(self, sender, method, args, invocation):
        action = required_action(method, args)
        try:
            allowed = action is None or self._authorized(sender, action)
        except GLib.Error as error:
            allowed = False
            print(f"polkit sorgusu başarısız: {error.message}", flush=True)
        if not allowed:
            invocation.return_dbus_error("tr.org.pardus.Kalkan.Error.NotAuthorized",
                                         "Bu işlem için yetkiniz yok (polkit)")
            return
        try:
            result = self.handlers[method](*args)
        except Exception as error:  # hata servisi çökertmesin, çağırana dönsün
            invocation.return_dbus_error("tr.org.pardus.Kalkan.Error.Failed", str(error))
            return
        invocation.return_value(GLib.Variant("(s)", (json.dumps(result, ensure_ascii=False),)))

    def _authorized(self, sender, action):
        """polkit'e sorar: çağıran bu işlemi yapabilir mi? Gerekirse parola sorulur."""
        subject = ("system-bus-name", {"name": GLib.Variant("s", sender)})
        reply = self.connection.call_sync(
            "org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority",
            "org.freedesktop.PolicyKit1.Authority", "CheckAuthorization",
            GLib.Variant("((sa{sv})sa{ss}us)",
                         (subject, action, {}, POLKIT_ALLOW_USER_INTERACTION, "")),
            GLib.VariantType("((bba{ss}))"), Gio.DBusCallFlags.NONE, AUTH_TIMEOUT_MS, None)
        is_authorized, _is_challenge, _details = reply.unpack()[0]
        return is_authorized

    def emit_threat(self, incident):
        """Arayüze 'bir süreç donduruldu' sinyalini yayınlar."""
        self._emit("ThreatDetected", incident)

    def emit_decided(self, incident):
        """Arayüze 'bu olaya karar verildi' sinyalini yayınlar."""
        self._emit("IncidentDecided", incident)

    def _emit(self, name, incident):
        if self.connection:
            self.connection.emit_signal(None, OBJECT_PATH, INTERFACE, name,
                                        GLib.Variant("(s)", (json.dumps(incident, ensure_ascii=False),)))


def call(method, *args):
    """İstemci tarafı (arayüz ve kalkan-ctl): servisteki bir yöntemi çağırır."""
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    signature = "(" + "s" * len(args) + ")"
    # Büyük yedek uzun sürebilir; "izin" kararında kullanıcı parola yazar.
    timeout_ms = 600000 if method == "TakeSnapshot" else 180000 if method == "Decide" else 60000
    reply = bus.call_sync(BUS_NAME, OBJECT_PATH, INTERFACE, method,
                          GLib.Variant(signature, args) if args else None,
                          GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, timeout_ms, None)
    return json.loads(reply.unpack()[0])

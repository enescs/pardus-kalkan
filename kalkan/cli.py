"""kalkan-ctl: servisle komut satırından konuşmak için küçük araç.

Kullanım:
    kalkan-ctl durum
    kalkan-ctl olaylar
    kalkan-ctl karar <olay_no|son> <sonlandir|izin>     (sudo ya da aktif oturum)
    kalkan-ctl yedek-al                                  (sudo ya da aktif oturum)

'son' yazılırsa bekleyen en yeni olay seçilir. Otomatik test betikleri ve
arayüzü olmayan sunucular bunu kullanır; arayüz de aynı D-Bus yöntemlerini çağırır.
"""

import json
import sys

from .dbus_api import call


def _print(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        sys.exit(__doc__)
    command = args[0]

    if command == "durum":
        _print(call("Status"))
    elif command == "olaylar":
        _print(call("Incidents"))
    elif command == "yedek-al":
        _print(call("TakeSnapshot"))
    elif command == "karar" and len(args) == 3:
        incident_id, action = args[1], args[2]
        if incident_id == "son":
            pending = [i for i in call("Incidents") if i["durum"] == "bekliyor"]
            if not pending:
                sys.exit("Bekleyen olay yok")
            incident_id = pending[0]["id"]
        _print(call("Decide", incident_id, action))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

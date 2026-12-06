"""Pardus Kalkan: davranış tabanlı fidye yazılımı koruması.

Modüller (her biri tek bir iş yapar):
    events.py     -> çekirdekten gelen olayın Python karşılığı
    config.py     -> ayar dosyasını okur
    scoring.py    -> entropi ve 5 saniyelik pencerede şüphe puanı
    decoys.py     -> tuzak dosyaları yerleştirir ve tanır
    backup.py     -> anlık görüntü (yedek) alır ve geri yükler
    responder.py  -> süreç ağacını bulur; SIGSTOP / SIGCONT / SIGKILL
    engine.py     -> karar motoru: olay -> puan -> dondur -> kullanıcı kararı
    monitor.py    -> eBPF programını (bpf/monitor.c) çekirdeğe yükler
    dbus_api.py   -> arayüzle konuşan D-Bus servisi ve polkit denetimi
    daemon.py     -> hepsini birbirine bağlayan ana program (systemd servisi)
    cli.py        -> komut satırı aracı: kalkan-ctl
"""

__version__ = "0.1.0"

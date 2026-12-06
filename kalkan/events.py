"""Bir dosya olayının Python karşılığı.

eBPF programı çekirdekte C yapısı (struct event_t) üretir; monitor.py onu bu
sınıfa çevirir. Karar motoru (engine.py) yalnızca bu sınıfı tanır. Böylece motor
Linux olmadan da sahte olaylarla test edilebilir.
"""

from dataclasses import dataclass, field

# Olay türleri (bpf/monitor.c içindeki EV_* sabitleriyle aynı sırada)
OPEN = "open"      # dosya yazmak için açıldı
WRITE = "write"    # dosyaya veri yazıldı
RENAME = "rename"  # dosya yeniden adlandırıldı
UNLINK = "unlink"  # dosya silindi


@dataclass
class Event:
    kind: str                 # OPEN, WRITE, RENAME veya UNLINK
    pid: int                  # olayı üreten sürecin numarası
    comm: str                 # program adı (en çok 16 karakter)
    path: str                 # dosyanın tam yolu (RENAME için eski ad)
    new_path: str = ""        # yalnızca RENAME: yeni ad
    data: bytes = b""         # yalnızca WRITE: yazılan verinin ilk 256 baytı
    uid: int = 1000           # sürecin kullanıcı numarası
    time: float = field(default=0.0)  # olayın işlendiği an (saniye)
    kernel_ns: int = 0  # olayın çekirdekte oluştuğu an (time.monotonic_ns ile aynı saat)

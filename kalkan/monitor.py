"""eBPF izleyicinin kullanıcı alanı tarafı.

BCC kütüphanesi bpf/monitor.c dosyasını derler, çekirdeğe yükler ve izleme
noktalarına bağlar. Çekirdek olayları halka tampona (ring buffer) yazar;
biz poll() çağırdıkça BCC her olay için _handle() fonksiyonunu çalıştırır.

Burada iki iş yapılır:
  1. Göreli yolları tam yola çevirmek (/proc/PID/cwd ya da /proc/PID/fd/N).
  2. WRITE olayında yalnızca dosya tanımlayıcısı (fd) bilinir; hangi dosya
     olduğunu daha önce gördüğümüz OPEN olayından hatırlarız.
"""

import os

from bcc import BPF  # python3-bpfcc paketi; yalnızca Linux'ta vardır

from . import events

BPF_SOURCE = os.path.join(os.path.dirname(__file__), "bpf", "monitor.c")
AT_FDCWD = -100
KINDS = {0: events.OPEN, 1: events.WRITE, 2: events.RENAME, 3: events.UNLINK}


def _text(raw):
    return bytes(raw).split(b"\0", 1)[0].decode("utf-8", "surrogateescape")


def _resolve(pid, dfd, path):
    """Göreli yolu, sürecin bakış açısından tam yola çevirir."""
    if not path or path.startswith("/"):
        return os.path.normpath(path) if path else ""
    base = f"/proc/{pid}/cwd" if dfd == AT_FDCWD else f"/proc/{pid}/fd/{dfd}"
    try:
        return os.path.normpath(os.path.join(os.readlink(base), path))
    except OSError:
        return ""  # süreç bu arada sonlanmış


class Monitor:
    def __init__(self, on_event):
        self.on_event = on_event
        self.fd_paths = {}  # (pid, fd) -> dosya yolu
        self.bpf = BPF(src_file=BPF_SOURCE)  # derle + yükle + izleme noktalarına bağla
        self.bpf["events"].open_ring_buffer(self._handle)

    def poll(self, timeout_ms=0):
        """Halka tampondaki tüm olayları işler; timeout_ms kadar bekleyebilir."""
        self.bpf.ring_buffer_poll(timeout_ms)

    def _handle(self, _ctx, data, _size):
        raw = self.bpf["events"].event(data)
        kind = KINDS[raw.type]
        pid = raw.pid
        event = events.Event(kind=kind, pid=pid, uid=raw.uid, comm=_text(raw.comm), path="",
                             kernel_ns=raw.ts)

        if kind == events.OPEN:
            event.path = _resolve(pid, raw.dfd, _text(raw.path))
            if len(self.fd_paths) > 50000:
                # Tablo sınırsız büyümesin (servis günlerce çalışır). Silinen bir kayıt
                # için WRITE olayında yol /proc/PID/fd/N'den yeniden bulunur.
                self.fd_paths.clear()
            self.fd_paths[(pid, raw.fd)] = event.path
        elif kind == events.WRITE:
            event.path = self.fd_paths.get((pid, raw.fd)) or _resolve(pid, raw.fd, ".")
            event.data = bytes(raw.data[:raw.size])
        elif kind == events.RENAME:
            event.path = _resolve(pid, raw.dfd, _text(raw.path))
            event.new_path = _resolve(pid, raw.dfd2, _text(raw.path2))
        else:  # UNLINK
            event.path = _resolve(pid, raw.dfd, _text(raw.path))

        if event.path:
            self.on_event(event)

"""Süreçlere müdahale: süreç ağacını bulmak ve sinyal göndermek.

Kullanılan sinyaller:
    SIGSTOP -> süreci dondurur (durum 'T' olur). Süreç bu sinyali yakalayamaz
               ya da görmezden gelemez; çekirdek onu çalıştırmayı bırakır.
    SIGCONT -> donmuş süreci kaldığı yerden devam ettirir.
    SIGKILL -> süreci sonlandırır. Donmuş bir süreç de SIGKILL ile ölür.

Kök süreç: Puanı tek bir süreç için değil, bir süreç AĞACI için toplarız. Böylece
işi alt süreçlere bölen bir fidye yazılımı eşiğin altında kalamaz.
    - Terminalden başlatılan her iş kendi süreç grubunu (process group, PGID)
      oluşturur. Grubun lideri kök kabul edilir.
    - Süreç grubu tüm oturumla aynıysa (PGID == SID; örneğin masaüstünden
      başlatılmış bir program) grubu dondurmak masaüstünü de dondururdu. O
      durumda kök, sürecin kendisidir.

Bu dosya Linux'un /proc dosya sistemini okur; Windows'ta testler bunun yerine
tests/ içindeki sahte bir sınıfı kullanır.
"""

import os
import signal

MIN_UID = 1000  # sistem hesaplarına (root, servisler) asla dokunmayız


def _stat_fields(pid):
    """/proc/PID/stat alanları. Program adı boşluk içerebilir; son ')' sonrasını böleriz.

    Dönen listede: [0]=durum, [1]=ppid, [2]=pgid, [3]=sid
    """
    with open(f"/proc/{pid}/stat") as f:
        text = f.read()
    return text[text.rfind(")") + 2:].split()


def _uid(pid):
    return os.stat(f"/proc/{pid}").st_uid


class Responder:
    def root_of(self, pid):
        """Puanın toplanacağı kök süreç (yukarıdaki açıklamaya bakın)."""
        try:
            fields = _stat_fields(pid)
        except OSError:
            return pid
        pgid, sid = int(fields[2]), int(fields[3])
        return pgid if pgid != sid and pgid > 1 else pid

    def exe_of(self, pid):
        """Programın gerçek dosya yolu (beyaz liste için; ada güvenmiyoruz)."""
        try:
            return os.readlink(f"/proc/{pid}/exe")
        except OSError:
            return ""

    def tree(self, root):
        """Kök ve tüm alt süreçleri (aynı gruptakiler dâhil)."""
        parent_of, group_of = {}, {}
        for name in os.listdir("/proc"):
            if name.isdigit():
                try:
                    fields = _stat_fields(name)
                except OSError:
                    continue  # bu arada sonlanmış
                parent_of[int(name)] = int(fields[1])
                group_of[int(name)] = int(fields[2])
        members = {root} | {pid for pid, group in group_of.items() if group == root}
        changed = True
        while changed:  # bir alt sürecin alt süreçleri de eklenene kadar tekrarla
            children = {pid for pid, parent in parent_of.items() if parent in members}
            changed = not children <= members
            members |= children
        return {pid for pid in members if self._safe_to_touch(pid)}

    def _safe_to_touch(self, pid):
        try:
            return pid > 1 and pid != os.getpid() and _uid(pid) >= MIN_UID
        except OSError:
            return False

    def freeze(self, root):
        """Ağacı dondurur. Dondururken yeni alt süreç doğabileceği için birkaç tur döner.

        Önce kökü HEMEN durdururuz (tek bir kill çağrısı, mikrosaniyeler); /proc
        taraması ~20 ms sürer ve hızlı bir fidye yazılımı o sürede ~10 dosya daha
        şifreleyebilir. Alt süreçler taramayla ardından bulunur.
        """
        frozen = set()
        if self._safe_to_touch(root):
            self._send(root, signal.SIGSTOP)
            frozen.add(root)
        for _ in range(3):
            for pid in self.tree(root) - frozen:
                self._send(pid, signal.SIGSTOP)
                frozen.add(pid)
        return sorted(frozen)

    def resume(self, pids):
        for pid in pids:
            self._send(pid, signal.SIGCONT)

    def kill(self, pids):
        for pid in pids:
            self._send(pid, signal.SIGKILL)

    def _send(self, pid, sig):
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass  # süreç zaten yok

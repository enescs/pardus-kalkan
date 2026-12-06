"""Şüphe puanı: entropi hesabı, puan kuralları ve 5 saniyelik kayan pencere.

Fikir: Fidye yazılımı kısa sürede ÇOK SAYIDA MEVCUT dosyayı RASTGELE GÖRÜNEN
veriyle değiştirir, siler ya da uzantısını değiştirir. Meşru programlar
(zip, cp, git clone, indirme) çoğunlukla YENİ dosya üretir. Bu yüzden puanların
hepsi "mevcut dosya" (yani son yedekte bulunan dosya) üzerindeki işlemlere
verilir; yeni dosya oluşturmak, içeriği ne kadar rastgele olursa olsun, puan
getirmez.
"""

import math
import os
from collections import Counter

from . import events

# Her sinyalin puanı. Aynı dosya için aynı sinyal pencerede yalnızca bir kez sayılır.
POINTS = {
    "overwrite_random": 20,  # mevcut bir dosyaya rastgele görünen veri yazıldı
    "delete": 15,            # mevcut bir dosya silindi
    "ext_change": 20,        # mevcut bir dosyanın uzantısı değiştirildi
}
# Mevcut bir dosyaya DÜZ (rastgele görünmeyen) veri yazmak puan getirmez:
# belge kaydetmek ya da aynı adlı dosyaları yeniden oluşturmak olağan işlerdir.

# Eşik 100 iken sahte fidye yazılımının türleri kaçıncı dosyada durur?
#   (a) yerinde şifreleme:    20            puan/dosya -> 5. dosya
#   (b) kopya oluştur + sil:  15            puan/dosya -> 7. dosya
#   (c) şifrele + uzantı:     20 + 20 = 40  puan/dosya -> 3. dosya
#   (d) yavaş (2 sn'de bir):  5 sn'de en çok 3 dosya = 60 -> eşiğe ulaşmaz,
#                             onu tuzak dosyalar yakalar.

MIN_SAMPLE = 64  # bundan kısa örneklerde entropi güvenilir değil, bakılmaz


def shannon_entropy(data):
    """Verinin bayt başına bilgi miktarı (0..8 bit).

    Düz metin ~4-5 bit/bayt verir; şifreli ya da sıkıştırılmış veri her bayt
    değerini eşit sıklıkta kullanır ve 8'e yaklaşır. 256 baytlık bir örnekte
    rastgele veri bile en çok ~7.2 verir (256 farklı değer için 256 örnek az),
    bu yüzden varsayılan eşik 6.0'dır.
    """
    if not data:
        return 0.0
    n = len(data)
    return -sum(c / n * math.log2(c / n) for c in Counter(data).values())


def looks_random(data, threshold):
    return len(data) >= MIN_SAMPLE and shannon_entropy(data) >= threshold


def extension(path):
    return os.path.splitext(path)[1].lower()


def signals_for(event, is_existing, entropy_threshold):
    """Bir olaydan çıkan sinyalleri (sinyal_adı, dosya_yolu) listesi olarak döndürür.

    is_existing(path): dosya son yedekte var mı? (yani kullanıcının mevcut dosyası mı)
    """
    found = []
    if event.kind == events.WRITE:
        if is_existing(event.path) and looks_random(event.data, entropy_threshold):
            found.append(("overwrite_random", event.path))
    elif event.kind == events.UNLINK:
        if is_existing(event.path):
            found.append(("delete", event.path))
    elif event.kind == events.RENAME:
        if is_existing(event.path) and extension(event.path) != extension(event.new_path):
            found.append(("ext_change", event.path))
    return found


class Window:
    """Son N saniyedeki sinyalleri tutan kayan pencere (bir süreç ağacı için)."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.marks = {}  # (sinyal, yol) -> en son görüldüğü an

    def add(self, signal, path, now):
        self.marks[(signal, path)] = now

    def _forget_old(self, now):
        self.marks = {k: t for k, t in self.marks.items() if now - t <= self.seconds}

    def score(self, now):
        self._forget_old(now)
        return sum(POINTS[signal] for signal, _ in self.marks)

    def summary(self, now):
        """Hangi sinyalden kaç tane var: arayüzde ve raporda gösterilir."""
        self._forget_old(now)
        return dict(Counter(signal for signal, _ in self.marks))

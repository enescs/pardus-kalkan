"""Tuzak dosyalar.

Korunan her klasöre (ve onun ilk düzey alt klasörlerine) kullanıcının
göremediği iki gizli dosya koyarız. Hiçbir meşru programın bunlara yazması
için bir neden yoktur. Bir süreç tuzak dosyayı yazmak için açar, değiştirir,
yeniden adlandırır ya da silerse, puanından bağımsız olarak hemen dondurulur.

Adlar bilerek seçildi: biri alfabede en başa (".000..."), biri en sona
(".zzz...") düşer. Dosyaları sırayla şifreleyen bir fidye yazılımı, hangi
yönden başlarsa başlasın bir tuzağa erken rastlar. Bu, puanı eşiğe hiç
ulaşmayan YAVAŞ fidye yazılımını yakalamanın yoludur.
"""

import os

DECOY_NAMES = (".000_Butce_2026.xlsx", ".zzz_Personel_Listesi.docx")
_CONTENT = ("Bu dosya Pardus Kalkan tarafından konulmuş bir tuzak dosyadır. "
            "Lütfen silmeyin.\n").encode() * 40


def _create(path, owner):
    """Tuzağı GÜVENLE oluşturur.

    Servis root'tur ama kullanıcının klasörüne yazar. Kullanıcı tuzağın yerine
    /etc'deki bir dosyayı gösteren sembolik bağlantı bırakırsa düz open() bağlantıyı
    izler ve root o dosyayı oluşturur. O_NOFOLLOW bağlantıyı izlemeyi, O_EXCL var
    olan bir şeyin üzerine yazmayı reddeder. Hata olursa tuzak atlanır.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o644)
    except OSError:
        return
    with os.fdopen(fd, "wb") as f:
        f.write(_CONTENT)
        # Sahibi klasörün sahibi olsun; aksi hâlde kullanıcı haklarıyla çalışan
        # fidye yazılımı ona dokunamaz bile. fchown açık dosyaya uygulanır, yola değil.
        if hasattr(os, "fchown"):
            os.fchown(f.fileno(), owner.st_uid, owner.st_gid)


class Decoys:
    def __init__(self):
        self.paths = set()  # yerleştirilen tüm tuzakların tam yolları

    def place(self, protected_dirs):
        """Tuzakları yerleştirir (eksik olanları yeniden oluşturur)."""
        for top in protected_dirs:
            folders = [top] + [e.path for e in os.scandir(top)
                               if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")]
            for folder in folders:
                owner = os.stat(folder)
                for name in DECOY_NAMES:
                    path = os.path.join(folder, name)
                    self.paths.add(path)
                    if not os.path.lexists(path):
                        _create(path, owner)

    def is_decoy(self, path):
        """Yedeğe ve geri yüklemeye alınmayacak dosyalar: tuzak adını taşıyan her dosya."""
        return path in self.paths or os.path.basename(path) in DECOY_NAMES

    def touched_by(self, event):
        """Olay BİZİM yerleştirdiğimiz bir tuzağa mı dokunuyor?

        Yalnızca tam yola bakarız, ada bakmayız: başka bir yerde (ör. /tmp)
        aynı adı taşıyan bir dosya tuzak değildir. (VM'de birim testleri
        /tmp altında tuzak adlı dosyalar oluşturunca yanlış alarm çıkmıştı.)
        """
        return event.path in self.paths or (event.new_path in self.paths if event.new_path else False)

"""Ayarlar: /etc/pardus-kalkan/config.toml dosyasından okunur.

Dosya yoksa ya da bir ayar eksikse aşağıdaki varsayılanlar kullanılır.
TOML okuyucu (tomllib) Python 3.11'den beri standart kütüphanededir.
"""

import glob
import os
import tomllib
from dataclasses import dataclass, field

CONFIG_FILE = "/etc/pardus-kalkan/config.toml"
STATE_DIR = "/var/lib/pardus-kalkan"   # yalnızca root yazabilir

# Bilinen meşru programlar (yolun kendisi; ada güvenmiyoruz çünkü ad taklit edilebilir)
DEFAULT_WHITELIST = [
    "/usr/bin/zip", "/usr/bin/unzip", "/usr/bin/tar", "/usr/bin/gzip",
    "/usr/bin/xz", "/usr/bin/bzip2", "/usr/bin/7z*", "/usr/bin/cp",
    "/usr/bin/mv", "/usr/bin/rsync", "/usr/bin/git", "/usr/lib/git-core/*",
    "/usr/lib/libreoffice/program/*", "/usr/lib/firefox*/*",
    "/usr/bin/thunar", "/usr/bin/file-roller", "/usr/bin/engrampa",
    "/usr/bin/apt*", "/usr/bin/dpkg*",
]

# Beyaz listedeki bu programlar da dosya SİLDİĞİNDE puan alır. zip ve 7z dosyaları
# parolayla şifreleyip orijinalleri silebilir (zip -m -P, 7z a -p -sdl): sistemde
# hazır bulunan bir aracı fidye yazılımı olarak kullanmanın en kolay yolu budur.
# Bunların olağan kullanımı (arşiv oluşturma, açma) dosya silmez; yanlış alarm çıkmaz.
DELETE_STILL_COUNTS = ["/usr/bin/zip", "/usr/bin/7z*"]

# "İzin ver" kararı bu programları KALICI beyaz listeye eklemez; yalnızca o an
# donmuş olan süreç ağacına izin verilir. Yorumlayıcılar ve kabuklar her betiği
# çalıştırır: python3'ü beyaz listeye almak, sonraki her Python fidye yazılımını
# da beyaz listeye almak demektir. Kullanıcının yazabildiği klasörlerdeki
# programlar da eklenmez: fidye yazılımı aynı yola kendi dosyasını koyabilir.
NEVER_WHITELIST = [
    "/usr/bin/python*", "/usr/bin/perl*", "/usr/bin/ruby*", "/usr/bin/php*",
    "/usr/bin/node*", "/usr/bin/nodejs", "/usr/bin/java", "/usr/lib/jvm/*",
    "/usr/bin/bash", "/usr/bin/sh", "/usr/bin/dash", "/usr/bin/zsh", "/usr/bin/busybox",
    "/usr/bin/env", "/usr/bin/rm", "/usr/bin/shred", "/usr/bin/dd", "/usr/bin/openssl",
    "/usr/bin/gpg*", "/usr/bin/ccrypt", "/usr/bin/age",
    "/home/*", "/tmp/*", "/var/tmp/*", "/dev/shm/*", "/run/user/*", "",
]


@dataclass
class Config:
    # Korunan klasörler: her kullanıcının ev dizini altında aranır.
    # Pardus Türkçe kurulumda "Belgeler" vb. adları kullanır; İngilizce adlar da eklendi.
    protected_names: list = field(default_factory=lambda: [
        "Belgeler", "Masaüstü", "Resimler", "Documents", "Desktop", "Pictures"])
    extra_protected_dirs: list = field(default_factory=list)  # tam yollar

    window_seconds: float = 5.0        # kayan pencere uzunluğu
    score_threshold: int = 100         # bu puana ulaşan süreç dondurulur
    entropy_threshold: float = 6.0     # bit/bayt; 256 baytlık örnekte rastgele veri ~7.2 verir
    # Yavaş fidye yazılımı için ikinci pencere: 5 sn'lik eşiğin altında kalmak için
    # dosyaları aralıklı şifreleyen süreç burada birikir (2 sn'de bir dosya -> 10. dosya).
    long_window_seconds: float = 60.0
    long_score_threshold: int = 200

    backup_interval_minutes: int = 10  # kaç dakikada bir yedek alınır
    backup_keep: int = 24              # kaç anlık görüntü saklanır

    whitelist: list = field(default_factory=lambda: list(DEFAULT_WHITELIST))
    delete_still_counts: list = field(default_factory=lambda: list(DELETE_STILL_COUNTS))
    never_whitelist: list = field(default_factory=lambda: list(NEVER_WHITELIST))
    state_dir: str = STATE_DIR

    def protected_dirs(self):
        """Korunan klasörlerin tam yollarını döndürür (yalnızca var olanlar)."""
        dirs = []
        for home in sorted(glob.glob("/home/*")):
            for name in self.protected_names:
                path = os.path.join(home, name)
                # Sembolik bağlantı olan klasör atlanır: kullanıcı ~/Belgeler'i
                # /etc'ye bağlayıp root servisi oraya yazdıramasın.
                if os.path.isdir(path) and not os.path.islink(path):
                    dirs.append(path)
        dirs += [d for d in self.extra_protected_dirs if os.path.isdir(d)]
        return dirs


def load(path=CONFIG_FILE):
    """Ayar dosyasını okur; dosyadaki her anahtar varsayılanın üzerine yazılır."""
    config = Config()
    if os.path.exists(path):
        with open(path, "rb") as f:
            values = tomllib.load(f)
        for key, value in values.items():
            if hasattr(config, key):
                setattr(config, key, value)
    return config

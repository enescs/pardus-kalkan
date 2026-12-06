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

    backup_interval_minutes: int = 10  # kaç dakikada bir yedek alınır
    backup_keep: int = 24              # kaç anlık görüntü saklanır

    whitelist: list = field(default_factory=lambda: list(DEFAULT_WHITELIST))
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

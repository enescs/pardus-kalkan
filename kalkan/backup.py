"""Yedekleme ve hedefli geri yükleme.

Yedekler /var/lib/pardus-kalkan/yedekler altında tutulur. Bu klasöre yalnızca
root yazabilir; kullanıcı haklarıyla çalışan bir fidye yazılımı yedeklere
dokunamaz.

Her anlık görüntü (snapshot) korunan klasörlerin tam bir kopyası gibi görünür:
    yedekler/20261206-143000-000000/home/kalkan/Belgeler/rapor.odt

ARTIMLI YEDEK VE SABİT BAĞLANTI (hard link):
Bir dosya önceki anlık görüntüden beri değişmediyse onu yeniden kopyalamayız;
önceki görüntüdeki kopyaya sabit bağlantı (os.link) oluştururuz. İki ad aynı
inode'u gösterir, veri diskte tek kez durur. Bu yüzden değişmeyen dosyalar ek
yer kaplamaz. Eski bir görüntüyü silmek de diğerlerini bozmaz: inode, ona
bağlı son ad silinene kadar yaşar (bağlantı sayacı, st_nlink).

ÖNEMLİ TUZAK: Yedeği asla kullanıcının CANLI dosyasına bağlamayız. Bağlasaydık
iki ad aynı inode'u paylaşırdı ve dosyayı yerinde şifreleyen fidye yazılımı
yedeği de şifrelemiş olurdu. Sabit bağlantılar yalnızca yedekler ARASINDADIR.
"""

import datetime
import os
import shutil
import stat

NAME_FORMAT = "%Y%m%d-%H%M%S-%f"
INDEX_FILE = ".kalkan_dizin"   # görüntüdeki dosyaların tam yollarının listesi


def _copy_owner(src_stat, dest):
    """Sahiplik bilgisini taşır (servis root çalıştığı için kopyalar root'a ait olurdu)."""
    if hasattr(os, "chown"):
        os.chown(dest, src_stat.st_uid, src_stat.st_gid)


def _make_parents(parent, owner_stat):
    """Eksik klasörleri oluşturur ve sahibini dosyanın sahibi yapar.

    os.makedirs root olarak çalışınca klasörler root'a ait olurdu: fidye yazılımı
    bir klasörü tümden silmişse, geri getirilen klasöre kullanıcı artık dosya
    kaydedemezdi.
    """
    missing = []
    while parent and not os.path.lexists(parent):
        missing.append(parent)
        parent = os.path.dirname(parent)
    for folder in reversed(missing):
        os.mkdir(folder, 0o755)
        _copy_owner(owner_stat, folder)


def _restore_one(src, path):
    """Yedekteki src dosyasını canlı path yoluna GÜVENLE geri yazar.

    Servis root'tur ama kullanıcının klasörüne yazar. Saldırgan dosyanın yerine
    /etc'deki bir dosyayı gösteren sembolik bağlantı koyarsa, düz bir kopyalama
    bağlantıyı izler ve root o sistem dosyasının üzerine yazardı. Bunu önlemek için:
      1. Üst klasör yolunda sembolik bağlantı varsa geri yüklemeyiz.
      2. Veriyi aynı klasörde YENİ bir geçici dosyaya yazarız (O_EXCL | O_NOFOLLOW).
      3. os.replace ile yerine koyarız: rename bağlantıyı izlemez, onun yerine geçer.
    """
    parent = os.path.dirname(path)
    if os.path.normcase(os.path.realpath(parent)) != os.path.normcase(os.path.abspath(parent)):
        return False
    temp = os.path.join(parent, ".kalkan-geri-" + os.urandom(6).hex())
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        _make_parents(parent, os.stat(src))  # fidye yazılımı klasörü de silmiş olabilir
        fd = os.open(temp, flags, 0o600)
        with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
            shutil.copyfileobj(inp, out)
        shutil.copystat(src, temp)
        _copy_owner(os.stat(src), temp)
        os.replace(temp, path)
        return True
    except OSError:
        if os.path.lexists(temp):
            os.unlink(temp)
        return False


class Backup:
    def __init__(self, root):
        self.root = root
        os.makedirs(root, mode=0o700, exist_ok=True)
        self.index = self._load_index()  # son görüntüdeki dosyalar (küme)

    # ---- yardımcılar -------------------------------------------------------

    def _inside(self, snapshot, path):
        """Canlı dosya yolunun görüntü içindeki karşılığı."""
        drive, rest = os.path.splitdrive(os.path.abspath(path))
        return os.path.join(snapshot, drive.replace(":", ""), rest.lstrip("\\/"))

    def snapshots(self):
        """(zaman, klasör) listesi, eskiden yeniye."""
        result = []
        for name in os.listdir(self.root):
            try:
                when = datetime.datetime.strptime(name, NAME_FORMAT).timestamp()
            except ValueError:
                continue  # yarım kalmış ".tmp-" klasörleri vb.
            result.append((when, os.path.join(self.root, name)))
        return sorted(result)

    def _load_index(self):
        snaps = self.snapshots()
        if not snaps:
            return set()
        with open(os.path.join(snaps[-1][1], INDEX_FILE), encoding="utf-8") as f:
            return set(f.read().splitlines())

    def has_file(self, path):
        """Dosya son yedekte var mı? (puanlamada 'mevcut dosya' demek)"""
        return path in self.index

    # ---- yedek alma --------------------------------------------------------

    def take(self, sources, skip=lambda path: False, keep=24):
        """Yeni bir anlık görüntü alır ve klasörünü döndürür."""
        snaps = self.snapshots()
        previous = snaps[-1][1] if snaps else None
        temp = os.path.join(self.root, ".tmp-" + datetime.datetime.now().strftime(NAME_FORMAT))
        os.makedirs(temp)
        files = []

        for source in sources:
            for folder, _dirs, names in os.walk(source):
                for filename in names:
                    path = os.path.join(folder, filename)
                    if skip(path):
                        continue
                    try:
                        # Yalnızca normal dosyalar: sembolik bağlantı izlenmez; adlandırılmış
                        # boru (FIFO) okunmaya çalışılırsa yedek sonsuza dek beklerdi.
                        if not stat.S_ISREG(os.lstat(path).st_mode):
                            continue
                        self._save_one(path, temp, previous)
                        files.append(path)
                    except OSError:
                        pass  # okunamayan dosya: atla, yedeğin geri kalanı sürsün

        with open(os.path.join(temp, INDEX_FILE), "w", encoding="utf-8") as f:
            f.write("\n".join(files))
        # Görüntüye BİTİŞ zamanı ad olarak verilir. Uzun bir yedek sürerken bir
        # saldırı başlarsa yedek şifrelenmiş kopyalar içerebilir; bitiş zamanı
        # saldırıdan sonra olduğu için geri yüklemede bu görüntü seçilmez
        # (snapshot_before), ondan önceki sağlam görüntü kullanılır.
        name = datetime.datetime.now().strftime(NAME_FORMAT)
        final = os.path.join(self.root, name)
        os.rename(temp, final)  # yarım görüntü hiçbir zaman "hazır" görünmez
        self.index = set(files)
        self._prune(keep)
        return final

    def _save_one(self, path, snapshot, previous):
        st = os.stat(path)
        dest = self._inside(snapshot, path)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if previous:
            old = self._inside(previous, path)
            if os.path.isfile(old):
                old_st = os.stat(old)
                if old_st.st_size == st.st_size and old_st.st_mtime_ns == st.st_mtime_ns:
                    os.link(old, dest)   # değişmemiş: önceki kopyaya sabit bağlantı
                    return
        shutil.copy2(path, dest)         # yeni ya da değişmiş: gerçekten kopyala
        _copy_owner(st, dest)

    def _prune(self, keep):
        for _when, folder in self.snapshots()[:-keep]:
            shutil.rmtree(folder, ignore_errors=True)

    # ---- geri yükleme ------------------------------------------------------

    def snapshot_before(self, moment):
        """Verilen andan ÖNCE alınmış en yeni görüntü (saldırı başlamadan önceki)."""
        candidates = [folder for when, folder in self.snapshots() if when <= moment]
        return candidates[-1] if candidates else None

    def restore(self, restore_paths, remove_paths, before, quarantine_dir):
        """Hedefli geri yükleme.

        restore_paths: sürecin bozduğu, yedekte olan dosyalar -> yedekten geri yazılır
        remove_paths:  sürecin yarattığı dosyalar (ör. 'rapor.odt.kilitli')
                       -> silinmez, karantina klasörüne taşınır
        before:        saldırının başladığı an; bu andan önceki görüntü kullanılır
        """
        report = {"geri_yuklenen": [], "kurtarilamayan": [], "karantinaya_alinan": []}
        snapshot = self.snapshot_before(before)

        for path in sorted(remove_paths):
            if os.path.isfile(path):
                dest = self._inside(quarantine_dir, path)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(path, dest)
                report["karantinaya_alinan"].append(path)

        for path in sorted(restore_paths):
            src = self._inside(snapshot, path) if snapshot else None
            # src yoksa dosya son yedekten sonra oluşturulmuştur: kurtarılamaz.
            if src and os.path.isfile(src) and _restore_one(src, path):
                report["geri_yuklenen"].append(path)
            else:
                report["kurtarilamayan"].append(path)
        report["kullanilan_yedek"] = snapshot
        return report

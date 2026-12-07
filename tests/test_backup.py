import os
import time

from kalkan.backup import Backup


def _make_docs(folder, count=5):
    os.makedirs(folder, exist_ok=True)
    paths = []
    for i in range(count):
        path = os.path.join(folder, f"belge{i}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"belge {i} içeriği\n" * 50)
        paths.append(path)
    return paths


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def test_unchanged_files_are_hard_linked_between_snapshots(tmp_path):
    docs = str(tmp_path / "Belgeler")
    paths = _make_docs(docs)
    backup = Backup(str(tmp_path / "yedekler"))
    first = backup.take([docs])
    with open(paths[0], "a", encoding="utf-8") as f:
        f.write("değişti\n")
    second = backup.take([docs])

    unchanged_1 = backup._inside(first, paths[1])
    unchanged_2 = backup._inside(second, paths[1])
    changed_1 = backup._inside(first, paths[0])
    changed_2 = backup._inside(second, paths[0])
    assert os.path.samefile(unchanged_1, unchanged_2)       # aynı inode: yer kaplamaz
    assert not os.path.samefile(changed_1, changed_2)       # değişen gerçekten kopyalandı
    # Yedek, canlı dosyaya ASLA bağlı olmamalı:
    assert not os.path.samefile(unchanged_2, paths[1])


def test_snapshot_survives_in_place_encryption(tmp_path):
    docs = str(tmp_path / "Belgeler")
    paths = _make_docs(docs)
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([docs])
    original = _read(paths[2])
    with open(paths[2], "r+b") as f:  # yerinde "şifreleme"
        f.write(os.urandom(len(original)))
    snapshot = backup.snapshots()[-1][1]
    assert _read(backup._inside(snapshot, paths[2])) == original


def test_restore_and_quarantine(tmp_path):
    docs = str(tmp_path / "Belgeler")
    paths = _make_docs(docs)
    originals = {p: _read(p) for p in paths}
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([docs])
    attack_started = time.time() + 1

    # saldırı: iki dosyayı şifreli kopyala + sil
    for path in paths[:2]:
        with open(path + ".kilitli", "wb") as f:
            f.write(os.urandom(100))
        os.remove(path)

    report = backup.restore(restore_paths=set(paths[:2]),
                            remove_paths={p + ".kilitli" for p in paths[:2]},
                            before=attack_started,
                            quarantine_dir=str(tmp_path / "karantina"))
    assert sorted(report["geri_yuklenen"]) == sorted(paths[:2])
    assert len(report["karantinaya_alinan"]) == 2
    for path in paths:
        assert _read(path) == originals[path]
    assert not any(name.endswith(".kilitli") for name in os.listdir(docs))


def test_restore_uses_snapshot_from_before_the_attack(tmp_path):
    docs = str(tmp_path / "Belgeler")
    paths = _make_docs(docs, count=1)
    original = _read(paths[0])
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([docs])
    attack_started = time.time()
    time.sleep(0.01)
    with open(paths[0], "wb") as f:
        f.write(os.urandom(500))
    backup.take([docs])  # saldırı sürerken alınmış (bozuk) yedek kullanılmamalı

    backup.restore({paths[0]}, set(), attack_started, str(tmp_path / "k"))
    assert _read(paths[0]) == original


def test_old_snapshots_are_pruned(tmp_path):
    docs = str(tmp_path / "Belgeler")
    _make_docs(docs, count=2)
    backup = Backup(str(tmp_path / "yedekler"))
    for _ in range(4):
        backup.take([docs], keep=2)
    assert len(backup.snapshots()) == 2


# ---- root olarak kullanıcı klasörüne yazmanın güvenliği (Linux'ta çalışır) ----
import pytest  # noqa: E402

linux_only = pytest.mark.skipif(os.name != "posix", reason="sembolik bağlantı/FIFO Linux testi")


@linux_only
def test_restore_does_not_follow_symlink(tmp_path):
    # Saldırgan dosyanın yerine başka bir dosyayı gösteren bağlantı koyarsa,
    # geri yükleme bağlantının hedefine (ör. /etc/...) YAZMAMALI.
    docs = str(tmp_path / "Belgeler")
    paths = _make_docs(docs, 1)
    original = _read(paths[0])
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([docs])
    time.sleep(0.01)
    victim = tmp_path / "sistem_dosyasi"
    victim.write_text("dokunulmamalı")
    os.remove(paths[0])
    os.symlink(victim, paths[0])
    result = backup.restore({paths[0]}, set(), time.time(), str(tmp_path / "karantina"))
    assert victim.read_text() == "dokunulmamalı"
    assert not os.path.islink(paths[0]) and _read(paths[0]) == original
    assert result["geri_yuklenen"] == [paths[0]]


@linux_only
def test_restore_refuses_symlinked_parent(tmp_path):
    docs = str(tmp_path / "Belgeler")
    paths = _make_docs(docs, 1)
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([docs])
    time.sleep(0.01)
    elsewhere = tmp_path / "baska_yer"
    elsewhere.mkdir()
    os.rename(docs, str(tmp_path / "eski"))
    os.symlink(elsewhere, docs)                  # Belgeler artık başka yeri gösteriyor
    result = backup.restore({paths[0]}, set(), time.time(), str(tmp_path / "karantina"))
    assert result["kurtarilamayan"] == [paths[0]]
    assert os.listdir(elsewhere) == []


@linux_only
def test_backup_skips_fifo(tmp_path):
    # Adlandırılmış boru okunmaya çalışılsaydı yedek sonsuza dek beklerdi.
    docs = str(tmp_path / "Belgeler")
    _make_docs(docs, 2)
    os.mkfifo(os.path.join(docs, "boru"))
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([docs])
    assert not backup.has_file(os.path.join(docs, "boru"))
    assert backup.has_file(os.path.join(docs, "belge0.txt"))


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0,
                    reason="sahiplik testi root ister (servis root çalışır): sudo python3 -m pytest")
def test_restored_folders_belong_to_the_user(tmp_path):
    # Fidye yazılımı bir alt klasörü tümden silerse geri yükleme klasörü yeniden
    # oluşturur. Klasör root'a ait olsaydı kullanıcı oraya artık dosya kaydedemezdi.
    import shutil
    docs = tmp_path / "Belgeler"
    sub = docs / "Raporlar" / "2026"
    paths = _make_docs(str(sub), 2)
    for folder in (tmp_path, docs, docs / "Raporlar", sub, *map(type(tmp_path), paths)):
        os.chown(folder, 1000, 1000)
    backup = Backup(str(tmp_path / "yedekler"))
    backup.take([str(docs)])
    shutil.rmtree(docs / "Raporlar")
    report = backup.restore(set(paths), set(), time.time() + 1, str(tmp_path / "karantina"))
    assert sorted(report["geri_yuklenen"]) == sorted(paths)
    for folder in (docs / "Raporlar", sub):
        assert (os.stat(folder).st_uid, os.stat(folder).st_gid) == (1000, 1000)

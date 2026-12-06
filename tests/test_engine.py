"""Karar motorunun uçtan uca testi: gerçek dosyalar, gerçek yedek, sahte süreçler.

Sahte fidye yazılımının yaptığını adım adım taklit ediyoruz: diskteki dosyayı
gerçekten değiştiriyoruz ve eBPF'in göndereceği olayı motora veriyoruz.
"""

import os

import pytest

from kalkan import events
from kalkan.backup import Backup
from kalkan.config import Config
from kalkan.decoys import Decoys
from kalkan.engine import Engine
from kalkan.events import Event

PID = 4242


@pytest.fixture
def setup(tmp_path, responder, clock):
    docs = str(tmp_path / "Belgeler")
    os.makedirs(docs)
    paths = []
    for i in range(20):
        path = os.path.join(docs, f"belge{i:02d}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"Belge {i}: belediye bütçe raporu ve toplantı notları.\n" * 30)
        paths.append(path)
    originals = {p: open(p, "rb").read() for p in paths}

    config = Config(state_dir=str(tmp_path / "durum"))
    decoys = Decoys()
    decoys.place([docs])
    backup = Backup(str(tmp_path / "durum" / "yedekler"))
    backup.take([docs], skip=decoys.is_decoy)
    clock.now += 60
    alerts = []
    engine = Engine(config, responder, backup, decoys, [docs], notify=alerts.append,
                    report_dir=str(tmp_path / "durum" / "olaylar"), clock=clock)
    return engine, paths, originals, alerts, docs


def encrypt_in_place(engine, path):
    data = os.urandom(os.path.getsize(path))
    with open(path, "wb") as f:
        f.write(data)
    engine.handle(Event(kind=events.OPEN, pid=PID, comm="fatura", path=path))
    engine.handle(Event(kind=events.WRITE, pid=PID, comm="fatura", path=path, data=data[:256]))


def test_in_place_encryption_is_frozen_at_fifth_file(setup, responder):
    engine, paths, _originals, alerts, _docs = setup
    for i, path in enumerate(paths[:4]):
        encrypt_in_place(engine, path)
        assert responder.frozen == [], f"{i + 1}. dosyada erken alarm"
    encrypt_in_place(engine, paths[4])
    assert responder.frozen == [PID]
    assert len(alerts) == 1 and "puan" in alerts[0]["neden"]


def test_kill_and_restore_brings_files_back(setup, responder):
    engine, paths, originals, alerts, docs = setup
    for path in paths[:3]:               # (c) türü: şifrele + uzantı değiştir
        encrypt_in_place(engine, path)
        os.rename(path, path + ".kilitli")
        engine.handle(Event(kind=events.RENAME, pid=PID, comm="fatura", path=path, new_path=path + ".kilitli"))
    assert responder.frozen == [PID]

    result = engine.decide(alerts[0]["id"], "sonlandir")
    assert responder.killed == [PID]
    assert result["durum"] == "sonlandirildi"
    assert len(result["geri_yukleme"]["geri_yuklenen"]) == 3
    for path in paths:
        assert open(path, "rb").read() == originals[path]
    assert not [n for n in os.listdir(docs) if n.endswith(".kilitli")]
    assert os.path.exists(os.path.join(engine.report_dir, alerts[0]["id"] + ".json"))


def test_copy_and_delete_is_frozen(setup, responder):
    engine, paths, _o, _a, _d = setup
    for path in paths[:7]:               # (b) türü
        data = os.urandom(300)
        engine.handle(Event(kind=events.WRITE, pid=PID, comm="fatura", path=path + ".kilitli", data=data))
        engine.handle(Event(kind=events.UNLINK, pid=PID, comm="fatura", path=path))
    assert responder.frozen == [PID]


def test_decoy_freezes_immediately_even_if_slow(setup, responder):
    engine, _paths, _o, alerts, docs = setup
    decoy = sorted(engine.decoys.paths)[0]
    engine.handle(Event(kind=events.OPEN, pid=PID, comm="fatura", path=decoy))
    assert responder.frozen == [PID]
    assert alerts[0]["neden"].startswith("Tuzak")


def test_slow_attack_stays_under_threshold(setup, responder, clock):
    engine, paths, _o, _a, _d = setup
    for path in paths[:10]:              # (d) türü: 2 saniyede bir dosya
        encrypt_in_place(engine, path)
        clock.now += 2
    assert responder.frozen == []        # bunu puan değil tuzak yakalamalı


def test_new_files_never_raise_alarm(setup, responder):
    engine, _paths, _o, _a, docs = setup
    for i in range(500):                 # zip/cp/indirme: çok sayıda YENİ rastgele dosya
        engine.handle(Event(kind=events.WRITE, pid=PID, comm="unzip",
                            path=os.path.join(docs, f"foto{i}.jpg"), data=os.urandom(256)))
    assert responder.frozen == []


def test_allow_resumes_and_whitelists(setup, responder):
    engine, paths, _o, alerts, _d = setup
    for path in paths[:5]:
        encrypt_in_place(engine, path)
    engine.decide(alerts[0]["id"], "izin")
    assert responder.resumed == [PID]
    assert responder.exe_of(PID) in engine.config.whitelist
    for path in paths[5:15]:             # artık beyaz listede: alarm yok
        encrypt_in_place(engine, path)
    assert responder.frozen == [PID]


def test_events_outside_protected_dirs_are_ignored(setup, responder, tmp_path):
    engine, _p, _o, _a, _d = setup
    for i in range(50):
        engine.handle(Event(kind=events.UNLINK, pid=PID, comm="rm", path=str(tmp_path / f"cop{i}")))
    assert responder.frozen == []


def test_decoy_name_elsewhere_is_not_a_decoy(setup, responder, tmp_path):
    # VM'de bulundu: /tmp altında tuzakla AYNI ADLI bir dosya tuzak sayılmamalı.
    engine, _p, _o, alerts, _d = setup
    other = str(tmp_path / "baska" / ".000_Butce_2026.xlsx")
    engine.handle(Event(kind=events.OPEN, pid=PID, comm="pytest", path=other))
    assert responder.frozen == [] and alerts == []


def test_restore_works_after_service_restart(setup, responder):
    # Servis karar beklenirken yeniden başlarsa bellekteki grup kaybolur;
    # geri yükleme olay kaydındaki dosya listelerinden yapılmalı.
    engine, paths, originals, alerts, docs = setup
    for path in paths[:3]:
        encrypt_in_place(engine, path)
        os.rename(path, path + ".kilitli")
        engine.handle(Event(kind=events.RENAME, pid=PID, comm="fatura", path=path, new_path=path + ".kilitli"))
    engine.groups.clear()                # yeniden başlamanın etkisi
    result = engine.decide(alerts[0]["id"], "sonlandir")
    assert len(result["geri_yukleme"]["geri_yuklenen"]) == 3
    for path in paths:
        assert open(path, "rb").read() == originals[path]
    assert not [n for n in os.listdir(docs) if n.endswith(".kilitli")]


@pytest.mark.skipif(os.name != "posix", reason="sembolik bağlantı Linux testi")
def test_decoy_is_not_created_through_symlink(tmp_path):
    # Tuzak yerine bırakılan (hedefi olmayan) bağlantı izlenip başka yerde dosya açılmamalı.
    docs = tmp_path / "Belgeler"
    docs.mkdir()
    target = tmp_path / "etc_dosyasi"
    os.symlink(target, docs / ".000_Butce_2026.xlsx")
    Decoys().place([str(docs)])
    assert not target.exists()
    assert (docs / ".zzz_Personel_Listesi.docx").is_file()

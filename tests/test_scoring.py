import os

from kalkan import events, scoring
from kalkan.events import Event

TEXT = ("Belediye meclisi toplantı tutanağı. Gündem maddeleri görüşüldü. " * 10).encode()
RANDOM = os.urandom(256)


def test_entropy_separates_text_from_random():
    assert scoring.shannon_entropy(TEXT) < 5.0
    assert scoring.shannon_entropy(RANDOM) > 6.5
    assert scoring.shannon_entropy(b"") == 0.0
    assert scoring.shannon_entropy(b"a" * 100) == 0.0


def test_short_samples_are_not_judged():
    assert not scoring.looks_random(os.urandom(32), 6.0)
    assert scoring.looks_random(RANDOM, 6.0)


def _write(path, data):
    return Event(kind=events.WRITE, pid=1, comm="x", path=path, data=data)


def test_signals_only_for_existing_files():
    existing = {"/b/rapor.odt"}.__contains__
    assert scoring.signals_for(_write("/b/yeni.zip", RANDOM), existing, 6.0) == []
    assert scoring.signals_for(_write("/b/rapor.odt", TEXT), existing, 6.0) == []   # belge kaydetmek
    assert scoring.signals_for(_write("/b/rapor.odt", RANDOM), existing, 6.0) == [("overwrite_random", "/b/rapor.odt")]


def test_rename_counts_only_when_extension_changes():
    existing = {"/b/rapor.odt"}.__contains__
    same = Event(kind=events.RENAME, pid=1, comm="x", path="/b/rapor.odt", new_path="/b/rapor2.odt")
    changed = Event(kind=events.RENAME, pid=1, comm="x", path="/b/rapor.odt", new_path="/b/rapor.odt.kilitli")
    assert scoring.signals_for(same, existing, 6.0) == []
    assert scoring.signals_for(changed, existing, 6.0) == [("ext_change", "/b/rapor.odt")]


def test_window_counts_each_file_once_and_forgets_old_signals():
    window = scoring.Window(5)
    for _ in range(10):  # aynı dosyaya 10 kez yazmak tek sayılır
        window.add("delete", "/b/a.txt", now=0)
    assert window.score(now=0) == 15
    window.add("delete", "/b/b.txt", now=3)
    assert window.score(now=4) == 30
    assert window.score(now=7) == 15     # ilk sinyal 5 saniyeden eski
    assert window.score(now=20) == 0

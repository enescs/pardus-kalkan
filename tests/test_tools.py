"""Test araçlarının kendisi doğru mu? (sahte fidye yazılımı ve örnek belgeler)"""

import os
import subprocess
import sys

TOOLS = os.path.join(os.path.dirname(__file__), "..", "tools")


def run(*args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")  # Windows konsolunda Türkçe karakterler
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8", env=env)


def test_fake_ransomware_refuses_folders_without_marker(tmp_path):
    (tmp_path / "onemli.txt").write_text("gerçek belge")
    result = run(os.path.join(TOOLS, "sahte_fidye.py"), str(tmp_path), "--mod", "yerinde")
    assert result.returncode != 0
    assert (tmp_path / "onemli.txt").read_text() == "gerçek belge"


def test_each_mode_damages_and_verify_detects_it(tmp_path):
    for mode in ["yerinde", "kopya-sil", "uzanti"]:
        folder = str(tmp_path / mode)
        assert run(os.path.join(TOOLS, "ornek_belgeler.py"), "olustur", folder, "--adet", "10").returncode == 0
        assert run(os.path.join(TOOLS, "ornek_belgeler.py"), "dogrula", folder).returncode == 0
        assert run(os.path.join(TOOLS, "sahte_fidye.py"), folder, "--mod", mode).returncode == 0
        verify = run(os.path.join(TOOLS, "ornek_belgeler.py"), "dogrula", folder)
        assert verify.returncode == 1
        assert "saglam=0" in verify.stdout

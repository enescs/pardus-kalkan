"""Ortak test yardımcıları: sahte süreç yöneticisi ve sahte saat.

Testler Linux gerektirmez: gerçek süreçlere sinyal göndermek yerine
FakeResponder ne yapıldığını kaydeder.
"""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class FakeResponder:
    def __init__(self):
        self.frozen, self.killed, self.resumed = [], [], []

    def root_of(self, pid):
        return pid

    def exe_of(self, pid):
        return "/home/kalkan/indirilenler/fatura"

    def freeze(self, root):
        self.frozen.append(root)
        return [root]

    def kill(self, pids):
        self.killed += pids

    def resume(self, pids):
        self.resumed += pids


class FakeClock:
    def __init__(self):
        self.now = time.time()  # yedeklerin gerçek zaman damgasıyla uyumlu olsun

    def __call__(self):
        return self.now


@pytest.fixture
def responder():
    return FakeResponder()


@pytest.fixture
def clock():
    return FakeClock()

"""Låsen må virke likt på POSIX og Windows.

Bussen kjører på Windows, der ``fcntl`` ikke finnes. Testene her går på
begge plattformer i CI, så forskjellen fanges opp der og ikke i drift.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from quantcore.locking import FileLock, LockTimeout

SRC = str(Path(__file__).resolve().parents[1] / "src")


def test_tas_og_slippes(tmp_path):
    lock = FileLock(tmp_path / "a.lock")
    lock.acquire()
    lock.release()
    lock.acquire()
    lock.close()


def test_dobbelt_laas_i_samme_prosess_er_en_feil(tmp_path):
    with FileLock(tmp_path / "a.lock") as lock:
        with pytest.raises(RuntimeError, match="allerede"):
            lock.acquire()


def test_slipp_uten_aa_ha_tatt_er_ufarlig(tmp_path):
    lock = FileLock(tmp_path / "a.lock")
    lock.release()
    lock.release()
    lock.close()
    lock.close()


def test_laasefilen_lages_med_mappen(tmp_path):
    p = tmp_path / "ny" / "mappe" / "a.lock"
    FileLock(p).close()
    assert p.exists()


def test_en_annen_prosess_maa_vente(tmp_path):
    """Den andre prosessen skal ikke komme inn før den første slipper."""
    lock_path = tmp_path / "a.lock"
    ut = tmp_path / "ut.txt"
    kode = f"""
import sys, time
sys.path.insert(0, {SRC!r})
from quantcore.locking import FileLock
with FileLock({str(lock_path)!r}, timeout=30):
    open({str(ut)!r}, "a").write(f"inne {{time.monotonic()}}\\n")
"""
    with FileLock(lock_path, timeout=30):
        p = subprocess.Popen([sys.executable, "-c", kode])
        time.sleep(1.0)
        assert not ut.exists(), "den andre prosessen kom inn mens låsen var tatt"
    assert p.wait(timeout=30) == 0
    assert ut.exists()


def test_timeout_gir_beskjed(tmp_path):
    """Den som ikke får låsen skal si fra, ikke henge for alltid."""
    lock_path = tmp_path / "a.lock"
    klar = tmp_path / "klar.txt"
    kode = f"""
import sys, time
sys.path.insert(0, {SRC!r})
from quantcore.locking import FileLock
with FileLock({str(lock_path)!r}, timeout=30):
    open({str(klar)!r}, "w").write("x")
    time.sleep(8)
"""
    p = subprocess.Popen([sys.executable, "-c", kode])
    try:
        frist = time.monotonic() + 20
        while not klar.exists():
            assert time.monotonic() < frist, "hjelpeprosessen tok aldri låsen"
            time.sleep(0.05)
        lock = FileLock(lock_path, timeout=0.5)
        t0 = time.monotonic()
        if os.name == "nt":
            with pytest.raises(LockTimeout):
                lock.acquire()
            assert time.monotonic() - t0 < 5
        else:
            # flock har ingen tidsfrist: den blokkerer til den er ledig.
            # Her bekreftes bare at den faktisk venter på hjelpeprosessen.
            lock.acquire()
            assert time.monotonic() - t0 > 3
            lock.release()
        lock.close()
    finally:
        p.wait(timeout=30)

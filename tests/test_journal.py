"""Oppdiktede og ekte hendelser skal aldri kunne blandes."""

import json

import pytest

from quantcore import demo, journal
from quantcore.bus import EventBus


def test_merket_settes_en_gang(tmp_path):
    a = journal.init(tmp_path, synthetic=False, note="produksjon")
    assert a["synthetic"] is False
    b = journal.init(tmp_path, synthetic=True)
    assert b["synthetic"] is False, "merket skal ikke kunne endres ved nytt kall"


def test_umerket_journal_regnes_som_syntetisk(tmp_path):
    """Den trygge antakelsen: heller stemple ekte data som oppdiktet."""
    assert journal.read(tmp_path)["synthetic"] is True


def test_oedelagt_merking_regnes_som_syntetisk(tmp_path):
    (tmp_path / journal.META).write_text("{ ikke json")
    assert journal.read(tmp_path)["synthetic"] is True


def test_demo_nekter_aa_skrive_i_ekte_journal(tmp_path):
    journal.init(tmp_path, synthetic=False, note="produksjon")
    with EventBus(tmp_path, durable=False) as bus:
        bus.emit("market_radar", "signal", "BTC/USD", {})
        with pytest.raises(RuntimeError, match="ekte journal"):
            demo.historikk(bus, timer=0.1)


def test_tom_ekte_journal_kan_fortsatt_vernes(tmp_path):
    """Sperren slår først inn når journalen har hendelser i seg."""
    journal.init(tmp_path, synthetic=False)
    journal.guard_write(tmp_path, synthetic=True)  # tom: ingen blanding ennå
    with EventBus(tmp_path, durable=False) as bus:
        bus.emit("kev", "score", "A", {})
    with pytest.raises(RuntimeError):
        journal.guard_write(tmp_path, synthetic=True)


def test_merket_ligger_i_mappen(tmp_path):
    journal.init(tmp_path, synthetic=True, note="demo")
    meta = json.loads((tmp_path / journal.META).read_text())
    assert meta["synthetic"] is True and meta["note"] == "demo"

import os

import pytest

from quantcore.bus import CorruptLog, EventBus, EventReader, _read_last_line, verify
from quantcore.clock import FrozenClock
from quantcore.event import InvalidEvent


@pytest.fixture
def bus(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        yield b


def test_seq_starter_paa_en_og_oeker(bus):
    a = bus.emit("kev", "score", "A", {"score": 1})
    b = bus.emit("kev", "score", "B", {"score": 2})
    assert (a.seq, b.seq) == (1, 2)


def test_ts_gaar_aldri_bakover(bus):
    ts = [bus.emit("kev", "score", f"K{i}").ts for i in range(50)]
    assert ts == sorted(ts)
    assert len(set(ts)) == 50


def test_leseren_gir_bare_det_nye(bus, tmp_path):
    bus.emit("kev", "score", "A")
    r = EventReader(tmp_path)
    assert len(r.poll()) == 1
    assert r.poll() == []
    bus.emit("kev", "score", "B")
    nye = r.poll()
    assert [e.key for e in nye] == ["B"]
    assert r.last_seq == 2


def test_leseren_taaler_tom_mappe(tmp_path):
    assert EventReader(tmp_path / "finnes_ikke").poll() == []


def test_ny_buss_fortsetter_nummereringen(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        for i in range(5):
            b.emit("kev", "score", f"K{i}")
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        assert b.emit("kev", "score", "K5").seq == 6


def test_ugyldig_hendelse_skrives_ikke(bus, tmp_path):
    bus.emit("kev", "score", "A")
    with pytest.raises(InvalidEvent):
        bus.emit("Kev", "score", "B")
    assert verify(tmp_path).count == 1


def test_emit_many_er_alt_eller_ingenting(bus, tmp_path):
    from quantcore.event import Draft

    bus.emit("kev", "score", "A")
    with pytest.raises(InvalidEvent):
        bus.emit_many([Draft("kev", "score", "B"), Draft("kev", "tull", "C")])
    assert verify(tmp_path).count == 1


def test_emit_many_tar_ikke_ferdige_hendelser(bus):
    from quantcore.event import Event

    with pytest.raises(InvalidEvent) as e:
        bus.emit_many([Event(ts=1, module="kev", type="score", key="A")])
    assert "tildeles av bussen" in str(e.value)


def test_siste_linje_leses_ogsaa_naar_den_er_lang(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        b.emit("kev", "score", "A", {"tekst": "x" * 40_000})
        assert b.emit("kev", "score", "B").seq == 2
    line = _read_last_line(tmp_path / "events.jsonl")
    assert '"key":"B"' in line


def test_verify_paa_hel_logg(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        for i in range(20):
            b.emit("kev", "score", f"K{i}")
    r = verify(tmp_path)
    assert r.ok and r.count == 20 and (r.first_seq, r.last_seq) == (1, 20)


def test_verify_finner_hull(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        for i in range(5):
            b.emit("kev", "score", f"K{i}")
    p = tmp_path / "events.jsonl"
    lines = p.read_text().splitlines()
    p.write_text("\n".join(lines[:2] + lines[3:]) + "\n")
    r = verify(tmp_path)
    assert not r.ok and r.gaps == [(2, 4)]


def test_verify_finner_ulesbar_linje(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(), durable=False) as b:
        b.emit("kev", "score", "A")
    with open(tmp_path / "events.jsonl", "a") as f:
        f.write("halvveis skrevet\n")
    r = verify(tmp_path)
    assert not r.ok and r.unreadable == [2]


def test_verify_finner_tid_bakover(tmp_path):
    with EventBus(tmp_path, durable=False) as b:
        b.emit("kev", "score", "A", ts=2000)
        b.emit("kev", "score", "B", ts=1000)
    r = verify(tmp_path)
    assert not r.ok and r.time_reversals == [2]


def test_skadet_siste_linje_stopper_ny_skriving(tmp_path):
    with EventBus(tmp_path, durable=False) as b:
        b.emit("kev", "score", "A")
    with open(tmp_path / "events.jsonl", "a") as f:
        f.write("sop\n")
    with EventBus(tmp_path, durable=False) as b:
        with pytest.raises(CorruptLog):
            b.emit("kev", "score", "B")


def test_leseren_hopper_over_halvskrevet_siste_linje(tmp_path):
    with EventBus(tmp_path, durable=False) as b:
        b.emit("kev", "score", "A")
    with open(tmp_path / "events.jsonl", "a") as f:
        f.write('{"seq":2,"ts":1,"module":"kev"')  # ingen linjeskift
    r = EventReader(tmp_path)
    assert [e.key for e in r.poll()] == ["A"]


def test_durable_skriver_til_disk(tmp_path):
    with EventBus(tmp_path, durable=True) as b:
        b.emit("recorder", "fill", "WIF/SOL", {"side": "buy", "price": 1.0})
    assert os.path.getsize(tmp_path / "events.jsonl") > 0
    assert verify(tmp_path).ok

import pytest

from quantcore.event import EVENT_TYPES, Event, InvalidEvent


def ev(**kw):
    base = dict(ts=1_765_000_000_000, module="kev", type="score", key="WIF/SOL")
    base.update(kw)
    return Event(**base)


def test_tur_retur_json():
    e = ev(value={"score": 0.64, "trekk": 14})
    assert Event.from_json(e.to_json()) == e


def test_alle_typer_godtas():
    for t in EVENT_TYPES:
        ev(type=t)


@pytest.mark.parametrize(
    "kw, bit",
    [
        (dict(type="tull"), "ukjent type"),
        (dict(module="Kev"), "module"),
        (dict(module=""), "module"),
        (dict(module="k" * 33), "module"),
        (dict(key=""), "key"),
        (dict(key="a b"), "key"),
        (dict(ts=0), "ts"),
        (dict(ts="1765"), "ts"),
        (dict(value=[1, 2]), "value"),
        (dict(value={"x": float("nan")}), "JSON"),
    ],
)
def test_avviser(kw, bit):
    with pytest.raises(InvalidEvent) as e:
        ev(**kw)
    assert bit in str(e.value)


def test_hendelsen_kan_ikke_endres():
    e = ev()
    with pytest.raises(Exception):
        e.ts = 5


def test_ulesbar_linje():
    for bad in ["{", "ikke json", "[]", '{"seq":1}']:
        with pytest.raises(InvalidEvent):
            Event.from_json(bad)

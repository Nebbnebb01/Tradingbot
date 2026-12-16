"""Tjeneren leser, og bare leser."""

import json
import urllib.request

import pytest

from quantcore import demo, journal
from quantcore.bus import EventBus
from quantcore.serve import serve


@pytest.fixture
def srv(tmp_path):
    journal.init(tmp_path, synthetic=True, note="test")
    with EventBus(tmp_path, durable=False) as bus:
        demo.historikk(bus, timer=1.0)
    s = serve(tmp_path, port=0, block=False)
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()
    s.server_close()


def get(url: str):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.status, r.read()


def getj(url: str):
    _, body = get(url)
    return json.loads(body)


def test_summary_har_alt_de_tre_panelene_trenger(srv):
    d = getj(srv + "/api/summary")
    for felt in ("live", "sequence", "counts", "stages", "modules", "journal"):
        assert felt in d, felt
    assert d["journal"]["synthetic"] is True
    assert sum(d["counts"].values()) == len(d["sequence"])


def test_tallene_stemmer_mot_hverandre(srv):
    d = getj(srv + "/api/summary")
    stages = {s["stage"]: s for s in d["stages"]}
    assert stages["data_inn"]["reached"] == len(d["sequence"])
    assert stages["utforelse"]["reached"] <= stages["beslutning"]["reached"]


def test_events_siden(srv):
    alt = getj(srv + "/api/events?since=0")
    n = alt["last_seq"]
    assert n > 0
    rest = getj(srv + f"/api/events?since={n - 5}")
    assert [e["seq"] for e in rest["events"]] == list(range(n - 4, n + 1))
    assert getj(srv + f"/api/events?since={n}")["events"] == []


def test_verify_over_http(srv):
    d = getj(srv + "/api/verify")
    assert d["ok"] and d["gaps"] == [] and d["count"] > 0


def test_visningen_serveres(srv):
    status, body = get(srv + "/")
    assert status == 200 and b"QUANT" in body
    status, body = get(srv + "/lib/qc.js")
    assert status == 200 and b"QC" in body


def test_ingen_veier_ut_av_ui_mappen(srv):
    for sti in ("/../src/quantcore/bus.py", "/..%2f..%2fetc/passwd", "/lib/../../setup.py"):
        try:
            status, _ = get(srv + sti)
        except urllib.error.HTTPError as e:
            status = e.code
        assert status == 404, sti

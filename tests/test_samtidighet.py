"""To moduler som skriver samtidig skal kunne sorteres mot hverandre.

Dette er kravet hele fase 0 står og faller på, så det testes med ekte
prosesser og ekte fillås — ikke med tråder, som deler samme fildeskriptor
og dermed ville gjort testen enklere enn virkeligheten.
"""

import subprocess
import sys
from pathlib import Path

from quantcore.bus import EventReader, verify

SRC = str(Path(__file__).resolve().parents[1] / "src")

SKRIVER = """
import sys, time
sys.path.insert(0, {src!r})
from quantcore.bus import EventBus
modul, antall = sys.argv[1], int(sys.argv[2])
with EventBus({dir!r}, durable=False) as b:
    for i in range(antall):
        b.emit(modul, "score", f"{{modul}}-{{i}}", {{"i": i}})
"""


def test_fire_prosesser_skriver_samtidig(tmp_path):
    antall = 60
    moduler = ["market_radar", "kev", "qwen", "pumpfun"]
    kode = SKRIVER.format(src=SRC, dir=str(tmp_path))
    prosesser = [
        subprocess.Popen([sys.executable, "-c", kode, m, str(antall)])
        for m in moduler
    ]
    for p in prosesser:
        assert p.wait(timeout=60) == 0

    res = verify(tmp_path)
    assert res.ok, res.report()
    assert res.count == antall * len(moduler)
    assert (res.first_seq, res.last_seq) == (1, antall * len(moduler))

    events = EventReader(tmp_path).read_all()
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs), "rekkefølgen på disk er ikke stigende"
    assert len(set(seqs)) == len(seqs), "to hendelser fikk samme løpenummer"
    for m in moduler:
        egne = [e for e in events if e.module == m]
        assert len(egne) == antall
        # hver modul ser sine egne hendelser i den rekkefølgen den skrev dem
        assert [e.value["i"] for e in egne] == list(range(antall))


def test_leser_mens_det_skrives(tmp_path):
    kode = SKRIVER.format(src=SRC, dir=str(tmp_path))
    p = subprocess.Popen([sys.executable, "-c", kode, "market_radar", "300"])
    leser = EventReader(tmp_path)
    sett = []
    while p.poll() is None or leser.poll.__self__._offset < (tmp_path / "events.jsonl").stat().st_size:
        nye = leser.poll()
        sett.extend(nye)
        if len(sett) >= 300:
            break
    p.wait(timeout=60)
    sett.extend(leser.poll())
    assert leser.skipped == 0, "leseren så en linje den ikke kunne lese"
    assert [e.seq for e in sett] == list(range(1, 301))

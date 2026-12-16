"""Kommandolinjen rundt bussen.

    python -m quantcore init    journal --ekte
    python -m quantcore demo    journal --timer 6
    python -m quantcore live    journal
    python -m quantcore tail    journal -f
    python -m quantcore stats   journal
    python -m quantcore verify  journal
    python -m quantcore serve   journal
"""

from __future__ import annotations

import argparse
import datetime as dt
import random
import sys
import time
from pathlib import Path

from . import demo as demo_mod
from . import journal
from .bus import EventBus, EventReader, verify
from .clock import SYSTEM_CLOCK
from .derive import live_activity, sequence, sequence_counts, stage_counters

DIM = "\033[2m"
OFF = "\033[0m"
RED = "\033[31m"
YEL = "\033[33m"
GRN = "\033[32m"
CYA = "\033[36m"

STATE_COL = {
    "kjorer": GRN,
    "stille": YEL,
    "puls_uten_produksjon": YEL,
    "stoppet": RED,
    "ingen_kilde": DIM,
}


def klokke(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%H:%M:%S")


def cmd_init(a) -> int:
    meta = journal.init(a.dir, synthetic=not a.ekte, note=a.note)
    merke = "EKTE" if not meta["synthetic"] else "SYNTETISK"
    print(f"{a.dir}: journal merket {merke}")
    if meta["synthetic"] and a.ekte:
        print("  (fantes fra før som syntetisk — merket ble ikke endret)")
    return 0


def cmd_demo(a) -> int:
    journal.init(a.dir, synthetic=True, note="oppdiktede hendelser")
    with EventBus(a.dir, durable=False) as bus:
        n = demo_mod.historikk(bus, timer=a.timer)
    print(f"{n} oppdiktede hendelser skrevet til {a.dir}")
    print(verify(a.dir).report())
    return 0


def cmd_live(a) -> int:
    journal.init(a.dir, synthetic=True, note="oppdiktede hendelser")
    rnd = random.Random()
    n = 0
    print(f"skriver oppdiktede hendelser til {a.dir} — avslutt med ctrl-c")
    try:
        with EventBus(a.dir, durable=False) as bus:
            while True:
                n += demo_mod.steg(bus, rnd)
                print(f"\r{n} hendelser", end="", flush=True)
                time.sleep(a.pause)
    except KeyboardInterrupt:
        print()
    return 0


def cmd_tail(a) -> int:
    r = EventReader(a.dir)
    meta = journal.read(a.dir)
    if meta["synthetic"]:
        print(f"{YEL}SYNTETISK JOURNAL — ingenting her har skjedd{OFF}")
    first = r.poll()
    for e in live_activity(first, limit=a.n)[::-1]:
        _skriv(e)
    if not a.follow:
        return 0
    try:
        while True:
            for e in live_activity(r.poll(), limit=500)[::-1]:
                _skriv(e)
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    return 0


def _skriv(e: dict) -> None:
    v = e["value"]
    bit = " ".join(f"{k}={v[k]}" for k in list(v)[:3])
    print(
        f"{DIM}{e['seq']:>6}{OFF} {klokke(e['ts'])} "
        f"{CYA}{e['label']:<17}{OFF}{e['type']:<10} {e['key']:<22} {DIM}{bit}{OFF}"
    )


def cmd_stats(a) -> int:
    events = EventReader(a.dir).read_all()
    meta = journal.read(a.dir)
    if not events:
        print("tom journal — ingen hendelser")
        return 0
    now = SYSTEM_CLOCK.now_ms()
    merke = f"{YEL}SYNTETISK{OFF}" if meta["synthetic"] else f"{GRN}EKTE{OFF}"
    print(f"{a.dir}  [{merke}]  {len(events)} hendelser  "
          f"{klokke(events[0].ts)} → {klokke(events[-1].ts)}")
    print()
    print(f"{'TRINN':<13}{'HER':>6}{'NÅDDE':>8}{'RATE':>7}   MODULER")
    for r in stage_counters(events, now):
        rate = f"{100 * r['pass_rate']:.0f}%" if r["pass_rate"] is not None else "-"
        nadde = r["reached"] if r["reached"] is not None else "-"
        mods = "  ".join(
            f"{STATE_COL.get(m['state'], '')}{m['label']}:{m['state']}{OFF}"
            for m in r["modules"]
        )
        print(f"{r['label']:<13}{r['count']:>6}{nadde:>8}{rate:>7}   {mods}")
    print()
    rungs = sequence(events)
    c = sequence_counts(rungs)
    print(f"{len(rungs)} basepar: " + "  ".join(f"{k} {v}" for k, v in c.items() if v))
    pnl = [r.pnl for r in rungs if r.pnl is not None]
    if pnl:
        print(f"sum resultat {sum(pnl):+.3f} over {len(pnl)} oppgjorte handler")
    return 0


def cmd_verify(a) -> int:
    r = verify(a.dir)
    print(r.report())
    return 0 if r.ok else 1


def cmd_serve(a) -> int:
    from .serve import serve

    serve(a.dir, port=a.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser("quantcore", description="Quant Core · hendelsesbussen")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, hjelp):
        s = sub.add_parser(name, help=hjelp)
        s.add_argument("dir", type=Path, help="journalmappe")
        s.set_defaults(fn=fn)
        return s

    s = add("init", cmd_init, "opprett en journal og merk den")
    s.add_argument("--ekte", action="store_true", help="journalen skal ta ekte hendelser")
    s.add_argument("--note", default="", help="fritekst om hva journalen er")

    s = add("demo", cmd_demo, "fyll journalen med et oppdiktet døgnforløp")
    s.add_argument("--timer", type=float, default=6.0)

    s = add("live", cmd_live, "skriv oppdiktede hendelser fortløpende")
    s.add_argument("--pause", type=float, default=1.2)

    s = add("tail", cmd_tail, "skriv ut hendelsene, nyeste sist")
    s.add_argument("-n", type=int, default=30)
    s.add_argument("-f", "--follow", action="store_true")

    add("stats", cmd_stats, "trakt, utfall og modultilstand")
    add("verify", cmd_verify, "kontroller at loggen henger sammen")

    s = add("serve", cmd_serve, "server visningen på http")
    s.add_argument("--port", type=int, default=8731)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())

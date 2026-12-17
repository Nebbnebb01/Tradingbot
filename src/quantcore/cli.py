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
import os
import random
import sys
import time
from pathlib import Path

from . import demo as demo_mod
from . import journal
from .bus import CorruptLog, EventBus, EventReader, verify
from .clock import SYSTEM_CLOCK
from .derive import (
    coverage,
    live_activity,
    merker,
    realized,
    sequence,
    sequence_counts,
    stage_counters,
)
from .event import InvalidEvent
from .journal import WrongJournal
from .locking import LockTimeout


class F:
    """Fargekoder, eller tomme strenger når de ikke hører hjemme."""

    dim = off = red = yel = grn = cya = ""

    @classmethod
    def på(cls, ja: bool) -> None:
        v = ("\033[2m", "\033[0m", "\033[31m", "\033[33m", "\033[32m", "\033[36m")
        cls.dim, cls.off, cls.red, cls.yel, cls.grn, cls.cya = v if ja else ("",) * 6


def _oppsett() -> None:
    """Gjør utskriften trygg uansett hvor den havner.

    To ting som begge bet oss på Windows: konsollen der bruker cp1252, så
    en pil eller en tankestrek stopper hele kommandoen med
    UnicodeEncodeError — og fargekoder som skrives til en fil eller en
    CI-logg blir til søppel i stedet for farge.
    """
    for strøm in (sys.stdout, sys.stderr):
        try:
            strøm.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if os.environ.get("NO_COLOR"):
        F.på(False)
    elif os.environ.get("FORCE_COLOR"):
        F.på(True)
    else:
        F.på(bool(getattr(sys.stdout, "isatty", lambda: False)()))


def state_col(state: str) -> str:
    return {
        "kjorer": F.grn,
        "stille": F.yel,
        "puls_uten_produksjon": F.yel,
        "stoppet": F.red,
        "ingen_kilde": F.dim,
    }.get(state, "")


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
    journal.guard_write(a.dir, synthetic=True)
    with EventBus(a.dir, durable=False) as bus:
        n = demo_mod.historikk(bus, timer=a.timer)
    print(f"{n} oppdiktede hendelser skrevet til {a.dir}")
    print(verify(a.dir).report())
    return 0


def cmd_live(a) -> int:
    journal.init(a.dir, synthetic=True, note="oppdiktede hendelser")
    journal.guard_write(a.dir, synthetic=True)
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
        print(f"{F.yel}SYNTETISK JOURNAL — ingenting her har skjedd{F.off}")
    first = r.poll()
    sett = list(first)
    for e in live_activity(sett, limit=a.n, outcome_at_seq=merker(sequence(sett)))[::-1]:
        _skriv(e)
    if not a.follow:
        return 0
    try:
        while True:
            nye = r.poll()
            if nye:
                sett.extend(nye)
                m = merker(sequence(sett))
                for e in live_activity(nye, limit=500, outcome_at_seq=m)[::-1]:
                    _skriv(e)
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    return 0


#: Utfallsmerket slik det skrives i margen.
_MERKE = {
    "gevinst": ("GEV", "grn"),
    "tap": ("TAP", "red"),
    "apen": ("ÅPEN", "cya"),
    "avvik": ("AVVIK", "yel"),
    "avvist": ("SILT", "dim"),
    "avstaelse": ("AVSTÅTT", "dim"),
    "simulert": ("SIM", "dim"),
}


def _skriv(e: dict) -> None:
    v = e["value"]
    # Grunnen og statusen står alt i setningen.
    felt = [k for k in v if k not in ("reason", "status")][:3]
    bit = " ".join(f"{k}={v[k]}" for k in felt)
    tekst = e.get("text") or f"{e['label']} {e['type']} {e['key']}"
    ut = e.get("outcome")
    navn, farge = _MERKE.get(ut or "", ("", "dim"))
    merke = f"{getattr(F, farge)}{navn:>8}{F.off}" if navn else " " * 8
    print(
        f"{F.dim}{e['seq']:>6}{F.off} {klokke(e['ts'])} "
        f"{F.cya}{e['label']:<17}{F.off}{tekst:<58} {F.dim}{bit:<34}{F.off}{merke}"
    )


def cmd_stats(a) -> int:
    events = EventReader(a.dir).read_all()
    meta = journal.read(a.dir)
    if not events:
        print("tom journal — ingen hendelser")
        return 0
    now = SYSTEM_CLOCK.now_ms()
    merke = f"{F.yel}SYNTETISK{F.off}" if meta["synthetic"] else f"{F.grn}EKTE{F.off}"
    print(f"{a.dir}  [{merke}]  {len(events)} hendelser  "
          f"{klokke(events[0].ts)} → {klokke(events[-1].ts)}")
    print()
    print(f"{'TRINN':<13}{'HER':>6}{'NÅDDE':>8}{'RATE':>7}   MODULER")
    for r in stage_counters(events, now):
        rate = f"{100 * r['pass_rate']:.0f}%" if r["pass_rate"] is not None else "-"
        nadde = r["reached"] if r["reached"] is not None else "-"
        mods = "  ".join(
            f"{state_col(m['state'])}{m['label']}:{m['state']}{F.off}" for m in r["modules"]
        )
        print(f"{r['label']:<13}{r['count']:>6}{nadde:>8}{rate:>7}   {mods}")
    print()
    rungs = sequence(events)
    c = sequence_counts(rungs)
    print(f"{len(rungs)} basepar: " + "  ".join(f"{k} {v}" for k, v in c.items() if v))
    dek = coverage(rungs)
    pnl = [r.pnl for r in realized(rungs) if r.pnl is not None]
    if pnl:
        print(f"sum resultat {sum(pnl):+.3f} over {len(pnl)} oppgjorte handler")
    if dek["forsokt"]:
        andel = dek["andel"] or 0
        farge = F.red if andel < 0.5 else F.yel if andel < 0.8 else F.grn
        print(
            f"dekning {farge}{andel:.0%}{F.off} "
            f"({dek['oppgjort']} av {dek['forsokt']} forsøkte handler har et tall)"
            + (f"  mangler sluttpris {dek['mangler_sluttpris']}" if dek["mangler_sluttpris"] else "")
            + (f"  apne {dek['apne']}" if dek["apne"] else "")
            + (f"  simulert {dek['simulert']}" if dek["simulert"] else "")
        )
        if andel < 0.8:
            print(
                "  lav dekning: snittet er regnet på de handlene som fikk en "
                "sluttpris, og kan overvurdere resultatet"
            )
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
    _oppsett()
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
    try:
        return a.fn(a)
    except KeyboardInterrupt:
        print()
        return 130
    except (WrongJournal, CorruptLog, InvalidEvent, LockTimeout) as feil:
        # Feil vi selv har navngitt er beskjeder til brukeren, ikke krasj.
        print(f"{F.red}feil{F.off}: {feil}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

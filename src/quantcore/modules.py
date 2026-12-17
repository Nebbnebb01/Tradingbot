"""Modulregisteret.

Trinnene i rørledningsbåndet er ikke et oppsett i grensesnittet — de er en
egenskap ved systemet, og de hører derfor hjemme her, ved siden av bussen.
Står en modul ikke i registeret, blir hendelsene dens lest, men de havner
ikke i noe trinn. Det er med vilje: det skal være synlig at noen har glemt
å melde modulen inn.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Hvor lenge en modul kan tie før vi regner den som stille eller stoppet.
#: Verdiene er per modul fordi tempoet er forskjellig: Market Radar skal
#: levere hvert sekund, REA Strategi Lab kan bruke en halvtime på én backtest.
@dataclass(frozen=True, slots=True)
class Module:
    name: str          # id på bussen
    label: str         # det mennesker leser
    stage: str         # trinn i rørledningen
    quiet_s: int       # eldre enn dette: stille
    dead_s: int        # eldre enn dette: regnes som stoppet


STAGES = (
    "data_inn",
    "oppdagelse",
    "analyse",
    "beslutning",
    "utforelse",
    "laering",
)

STAGE_LABELS = {
    "data_inn": "Data inn",
    "oppdagelse": "Oppdagelse",
    "analyse": "Analyse",
    "beslutning": "Beslutning",
    "utforelse": "Utførelse",
    "laering": "Læring",
}

MODULES: dict[str, Module] = {
    m.name: m
    for m in (
        Module("market_radar", "Market Radar", "data_inn", 30, 300),
        Module("btc_live", "BTC Live", "data_inn", 15, 120),
        Module("sentiment", "Sentiment", "data_inn", 120, 900),
        Module("pumpfun", "Pump.fun", "oppdagelse", 30, 300),
        Module("scanner", "Scanner", "oppdagelse", 60, 600),
        Module("kev", "Kev", "analyse", 30, 300),
        Module("qwen", "Qwen", "analyse", 60, 600),
        Module("risk_engine", "Risk Engine", "analyse", 30, 300),
        Module("entry_lab", "Entry Lab", "beslutning", 120, 900),
        Module("exit_lab", "Exit Lab", "beslutning", 120, 900),
        Module("portfolio", "Portfolio", "utforelse", 60, 600),
        Module("recorder", "Recorder", "utforelse", 30, 300),
        Module("guardian", "Guardian", "utforelse", 60, 600),
        Module("learning_lab", "Learning Lab", "laering", 900, 3600),
        Module("rea_lab", "REA Strategi Lab", "laering", 1800, 7200),
    )
}

#: Modulene som kan utløse et basepar. Alt annet er behandling eller utfall.
#: REA Strategi Lab står ikke her med vilje: den forsker på strategier og
#: foreslår regler, den melder ikke inn enkeltpar. Hendelsene dens er
#: måletall om kjøringer, ikke signaler om et marked.
TRIGGER_MODULES = frozenset({"market_radar", "btc_live", "pumpfun", "scanner"})

#: Trinnene handelen faktisk går gjennom. Læring er en sidegren: den mates av
#: utfallene, men ingen nøkkel «passerer» dit, så den får ingen passeringsrate.
FUNNEL_STAGES = ("data_inn", "oppdagelse", "analyse", "beslutning", "utforelse")


def stage_of(module: str) -> str | None:
    m = MODULES.get(module)
    return m.stage if m else None


def label_of(module: str) -> str:
    m = MODULES.get(module)
    return m.label if m else module

"""Oppdiktede hendelser, til å prøve bussen og visningene med.

Alt denne modulen skriver er funnet på. Den nekter derfor å skrive til en
journal som ikke er merket syntetisk, og visningene som leser en slik
journal er pålagt å si fra om det.

Forløpet er laget så det inneholder de tingene som er vanskeligst å se:
et tapsbånd der samme utløser gir samme utfall seks ganger på rad, en modul
som slutter å produsere uten å stoppe, og et hull der en kilde tier helt.
"""

from __future__ import annotations

import random
from typing import Any

from .bus import EventBus
from .event import Draft
from .journal import guard_write

PAR = [
    "WIF/SOL", "BONK/SOL", "POPCAT/SOL", "MOODENG/SOL", "PNUT/SOL", "MEW/SOL",
    "GOAT/SOL", "CHILLGUY/SOL", "RETARDIO/SOL", "FWOG/SOL", "LOCKIN/SOL",
    "SIGMA/SOL", "BONKFUN/SOL", "WIFHAT/SOL",
]
GRUNNER = [
    "likviditet under terskel", "utvikler eier over 20 prosent",
    "for få holdere", "kontrakt kan fryse salg", "allerede i portefølje",
]

#: Hvorfor et oppdagelsesledd siler bort en kandidat før noen ser på den.
SILINGSGRUNNER = (
    "likviditet under terskel",
    "under ett minutt gammel",
    "for få unike kjøpere",
    "kontrakten er ikke verifisert",
    "eier holder over 40 prosent",
)


def historikk(
    bus: EventBus,
    timer: float = 6.0,
    slutt_ms: int | None = None,
    frø: int = 90210,
) -> int:
    """Skriv et helt døgnforløp med tidsstempler bakover i tid.

    Tidsstemplene settes eksplisitt, fordi hendelsene later som de allerede
    har skjedd. Det er den ene lovlige grunnen til å gå utenom klokken, og
    ``verify`` er det som fanger det opp hvis rekkefølgen blir feil.
    """
    guard_write(bus.dir, synthetic=True)
    rnd = random.Random(frø)
    slutt = slutt_ms if slutt_ms is not None else bus.clock.now_ms()
    start = slutt - int(timer * 3600 * 1000)
    span = slutt - start

    utkast: list[tuple[int, Draft]] = []

    def legg(ts: int, modul: str, type: str, key: str, value: dict[str, Any]) -> None:
        utkast.append((ts, Draft(modul, type, key, value, ts=ts)))

    # -- kilder som tikker jevnt ------------------------------------------
    for i in range(int(timer * 60)):          # ett BTC-kall i minuttet
        legg(start + i * 60_000, "btc_live", "metric", "BTC/USD",
             {"name": "barer", "v": 3420 + i})
    for i in range(int(timer * 12)):          # makrobilde hvert femte minutt
        legg(start + i * 300_000, "market_radar", "metric", "DXY",
             {"name": "endring", "v": round(rnd.uniform(-0.6, 0.6), 2)})

    # Sentiment stopper å produsere etter to timer, men holder pulsen.
    # Det er feilen som er umulig å se uten begge feltene.
    sentiment_stopp = start + int(2.0 * 3600 * 1000)
    for i in range(int(timer * 60)):
        ts = start + i * 60_000
        if ts <= sentiment_stopp:
            legg(ts, "sentiment", "metric", "marked",
                 {"name": "stemning", "v": round(rnd.uniform(-1, 1), 2)})
        else:
            # Pulsen bærer modulens egne ord om hva den holder på med. En
            # modul som ikke har noe å melde, skal kunne melde nettopp det.
            legg(ts, "sentiment", "heartbeat", "marked",
                 {"status": "ingen overskrifter"})

    # -- Pump.fun tier i fjorten minutter ---------------------------------
    hull = (start + int(span * 0.45), start + int(span * 0.45) + 14 * 60_000)

    # -- selve forløpet ----------------------------------------------------
    n = 342
    tapsbånd = range(int(n * 0.78), int(n * 0.78) + 6)
    for i in range(n):
        ts = start + int(span * (i + 0.5) / n)
        if hull[0] <= ts <= hull[1]:
            continue                                  # ingen koblinger i hullet
        par = PAR[i % len(PAR)] if i % 7 else f"T{i}/SOL"
        key = f"{par}#{i}"
        trigger = rnd.choices(
            ["pumpfun", "market_radar", "btc_live", "scanner"],
            weights=[50, 24, 17, 9],
        )[0]
        legg(ts, trigger, "signal", key, {"kilde": trigger})
        score = round(rnd.uniform(0.1, 0.95), 2)
        legg(ts + 900, "kev", "score", key, {"score": score, "trekk": rnd.randint(6, 22)})
        legg(ts + 1800, "qwen", "score", key,
             {"score": round(max(0.0, score + rnd.uniform(-0.3, 0.2)), 2)})

        if i in tapsbånd:
            utfall = "tap"
        elif score < 0.55:
            utfall = "avvist"
        else:
            utfall = rnd.choices(
                ["gevinst", "tap", "apen", "avvik", "avvist"],
                weights=[28, 17, 9, 3, 43],
            )[0]

        if utfall == "avvist":
            # To slags nei, fra hvert sitt ledd: Scanner siler bort det som
            # aldri var verdt å se på, Entry Lab avstår fra noe den har sett
            # på. Begge deler forekommer, og de skal kunne skilles på skjerm.
            if score < 0.42:
                legg(ts + 1800, "scanner", "reject", key,
                     {"reason": rnd.choice(SILINGSGRUNNER)})
            else:
                legg(ts + 2600, "entry_lab", "reject", key,
                     {"reason": rnd.choice(GRUNNER)})
            continue
        if utfall == "avvik":
            legg(ts + 2600, "guardian", "anomaly", key,
                 {"reason": "tre testsalg uten svar fra kontrakten"})
            continue

        legg(ts + 2600, "risk_engine", "score", key,
             {"score": round(rnd.uniform(0.1, 0.3), 2), "name": "eksponering"})
        legg(ts + 3400, "entry_lab", "order", key, {"side": "buy", "size": 0.42})
        pris = round(rnd.uniform(0.4, 3.2), 4)
        legg(ts + 4200, "portfolio", "fill", key,
             {"side": "buy", "size": 0.42, "price": pris})
        legg(ts + 4300, "recorder", "metric", key, {"name": "skrevet", "v": 1})
        if utfall == "apen":
            continue
        if i in tapsbånd:
            pnl = round(rnd.uniform(-0.99, -0.94), 4)      # nesten totale tap
        else:
            pnl = round(rnd.uniform(0.01, 0.14) if utfall == "gevinst"
                        else rnd.uniform(-0.09, -0.01), 4)
        # salget må falle innenfor vinduet, ellers forskyves hele
        # modulbildet av noen få handler som henger igjen etter slutt
        selg = min(slutt - 1000, ts + 4200 + rnd.randint(40_000, 900_000))
        # Hvorfor handelen ble avsluttet hører til i selve hendelsen. Uten
        # den må den som leser loggen gjette, og da gjetter alle forskjellig.
        sluttgrunn = (
            "stop" if pnl <= -0.5
            else "take_profit" if pnl > 0
            else rnd.choice(["stop", "stalled", "timeout"])
        )
        legg(selg, "portfolio", "fill", key,
             {"side": "sell", "size": 0.42, "price": round(pris * (1 + pnl), 4),
              "pnl": pnl, "reason": sluttgrunn})
        legg(ts + 4600, "exit_lab", "order", key,
             {"side": "sell", "size": 0.42, "reason": sluttgrunn})

    # -- læring ------------------------------------------------------------
    for e in range(1, 15):
        legg(start + int(span * 0.2) + e * 120_000, "learning_lab", "metric", "L-221",
             {"name": "val_loss", "v": round(0.95 * (0.95 ** e), 3), "epoke": e})
    for r, pf in enumerate([1.18, 0.94, 1.31], start=880):
        legg(start + int(span * 0.5) + r * 1000, "rea_lab", "metric", f"R-{r}",
             {"name": "profittfaktor", "v": pf})

    # Skriv i tidsrekkefølge, ellers lager vi den feilen verify er laget for.
    utkast.sort(key=lambda p: p[0])
    for i in range(0, len(utkast), 500):
        bus.emit_many([d for _, d in utkast[i : i + 500]])
    return len(utkast)


def steg(bus: EventBus, rnd: random.Random) -> int:
    """Én runde sanntidshendelser. Kalles i løkke av ``demo live``."""
    guard_write(bus.dir, synthetic=True)
    key = f"{rnd.choice(PAR)}#{rnd.randint(1000, 9999)}"
    trigger = rnd.choices(["pumpfun", "market_radar", "btc_live"], weights=[6, 3, 2])[0]
    bus.emit(trigger, "signal", key, {"kilde": trigger})
    score = round(rnd.uniform(0.1, 0.95), 2)
    bus.emit("kev", "score", key, {"score": score})
    bus.emit("btc_live", "metric", "BTC/USD", {"name": "barer", "v": rnd.randint(3400, 3500)})
    if score < 0.55:
        bus.emit("entry_lab", "reject", key, {"reason": rnd.choice(GRUNNER)})
        return 4
    bus.emit("entry_lab", "order", key, {"side": "buy", "size": 0.42})
    bus.emit("portfolio", "fill", key, {"side": "buy", "size": 0.42, "price": 1.0})
    if rnd.random() < 0.6:
        pnl = round(rnd.uniform(-0.08, 0.12), 4)
        bus.emit("portfolio", "fill", key,
                 {"side": "sell", "size": 0.42, "price": 1 + pnl, "pnl": pnl,
                  "reason": "take_profit" if pnl > 0 else "stop"})
        return 7
    return 6

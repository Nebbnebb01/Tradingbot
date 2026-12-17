"""Avledninger.

Tre paneler, én kilde. Live activity er loggen som liste, sekvensen er
loggen som form, rørledningsbåndet er loggen som telleverk. Ingen av dem
har en egen database, og ingen av dem kan vise et tall som ikke står i
loggen.

Alle funksjonene her tar hendelser og gir data. Ingen av dem skriver, og
ingen av dem leser klokken på egen hånd — ``now_ms`` sendes inn, så en
visning kan regnes ut på nytt for et tidspunkt som har vært.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

from .event import Event
from .modules import (
    FUNNEL_STAGES,
    MODULES,
    STAGE_LABELS,
    STAGES,
    TRIGGER_MODULES,
    label_of,
    stage_of,
)

#: Trinnene der et nei er en avståelse og ikke en siling.
DECISION_STAGES = ("beslutning", "utforelse")


# --------------------------------------------------------------------------
# 1 · loggen som liste
# --------------------------------------------------------------------------

#: Hvorfor en handel ble avsluttet, i ord. Produsenten sender nøkkelordet,
#: visningen skriver setningen — ellers blir loggen et språk til.
SLUTTGRUNNER = {
    "stop": "stopp",
    "take_profit": "gevinstmål",
    "timeout": "tid utløpt",
    "manual": "manuelt",
    "stalled": "bevegelsen stanset",
    "risk": "risikogrense",
}


def setning(e: Event) -> str:
    """Hendelsen som en setning: hvem gjorde hva, og hvorfor.

    Feltene er der uansett — dette er bare den lesbare formen. En logg der
    hver linje må dekodes blir ikke lest, og en logg som ikke blir lest er
    like god som ingen logg.
    """
    hvem = label_of(e.module)
    v = e.value if isinstance(e.value, dict) else {}
    grunn = str(v.get("reason") or "")
    grunn = SLUTTGRUNNER.get(grunn, grunn)
    hale = f" · {grunn}" if grunn else ""

    if e.type == "signal":
        return f"{hvem} fant {e.key}"
    if e.type == "score":
        sc = v.get("score")
        navn = v.get("name")
        hva = f" {navn}" if navn else ""
        return f"{hvem} vurderte{hva} {e.key}" + (f" til {sc}" if sc is not None else "")
    if e.type == "order":
        side = "kjøp" if v.get("side") == "buy" else "salg"
        return f"{hvem} bestilte {side} av {e.key}{hale}"
    if e.type == "fill":
        sim = " (simulert)" if v.get("simulated") else ""
        if v.get("side") == "sell":
            pnl = v.get("pnl")
            tall = f" · {pnl:+.4f}" if isinstance(pnl, (int, float)) else " · uten sluttpris"
            return f"{hvem} solgte {e.key}{tall}{hale}{sim}"
        return f"{hvem} kjøpte {e.key}{hale}{sim}"
    if e.type == "reject":
        verb = "avsto fra" if stage_of(e.module) in DECISION_STAGES else "forkastet"
        return f"{hvem} {verb} {e.key}{hale}"
    if e.type == "anomaly":
        return f"{hvem} meldte avvik på {e.key}{hale}"
    if e.type == "metric":
        navn = v.get("name") or e.key
        tall = v.get("value", v.get("v", v.get("score")))
        return f"{hvem} målte {navn}" + (f" = {tall}" if tall is not None else "")
    if e.type == "heartbeat":
        return f"{hvem} · {v.get('status') or 'ingen nye'}"
    return f"{hvem} {e.type} {e.key}"


def live_activity(
    events: Iterable[Event],
    limit: int = 40,
    outcome_at_seq: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """Siste hendelser, nyeste først, klare til å skrives ut.

    ``outcome_at_seq`` merker den ene linjen som faktisk avgjorde et
    basepar. Merkes hver linje som rører nøkkelen, blir margen støy; merkes
    bare avgjørelsen, kan den leses loddrett.
    """
    merker = outcome_at_seq or {}
    rows = [
        {
            "seq": e.seq,
            "ts": e.ts,
            "module": e.module,
            "label": label_of(e.module),
            "type": e.type,
            "key": e.key,
            "value": e.value,
            "text": setning(e),
            "outcome": merker.get(e.seq),
        }
        for e in events
    ]
    rows.sort(key=lambda r: r["seq"], reverse=True)
    return rows[:limit]


# --------------------------------------------------------------------------
# 2 · loggen som form
# --------------------------------------------------------------------------

#: Utfallene et basepar kan få. ``venter`` betyr at det ennå ikke er avgjort —
#: det er ikke et utfall, og skal tegnes som et ufullstendig trinn.
#:
#: ``avvist`` og ``avstaelse`` er begge et nei, men de er ikke samme nei.
#: Et silingsledd som forkaster en kandidat sier at den ikke var verdt å se
#: på. Et beslutningsledd som lar være å kjøpe har sett på den og valgt bort.
#: Blandes de, ser en modell som avstår fra alt ut som et strengt filter.
#:
#: ``simulert`` er et regnestykke, ikke en handel: en sammenligning av hva
#: som ville skjedd. Det skal aldri havne i resultatet.
OUTCOMES = (
    "gevinst",
    "tap",
    "apen",
    "avvik",
    "avvist",
    "avstaelse",
    "simulert",
    "venter",
)

#: Utfall som er gjort opp med ekte penger — papirpenger, men ekte regnskap.
SETTLED = ("gevinst", "tap")



@dataclass
class Rung:
    """Ett basepar: én utløser til venstre, ett utfall til høyre."""

    key: str
    trigger_module: str = ""
    trigger_ts: int = 0
    trigger_seq: int = 0
    owner: str = ""
    outcome: str = "venter"
    outcome_ts: int = 0
    outcome_seq: int = 0
    pnl: float | None = None
    reason: str = ""
    simulated: bool = False
    touched_by: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "trigger": self.trigger_module,
            "trigger_ts": self.trigger_ts,
            "owner": self.owner,
            "outcome": self.outcome,
            "outcome_ts": self.outcome_ts,
            "pnl": self.pnl,
            "reason": self.reason,
            "simulated": self.simulated,
            "touched_by": self.touched_by,
        }


def sequence(events: Iterable[Event]) -> list[Rung]:
    """Baseparene i rekkefølge, eldst først.

    Et basepar oppstår når en utløsermodul melder ``signal``. Det lukkes av
    det første utfallet som kommer: et salg med resultat, et avslag, et
    avvik. Et kjøp uten salg står som åpent. Hendelser som bare behandler
    nøkkelen — score, ordre — lukker ingenting, men noteres i ``touched_by``,
    så det er mulig å se hvem som faktisk var innom.
    """
    evs = sorted(events, key=lambda x: x.seq)

    # En nøkkel blir et basepar hvis den ble utløst av en kildemodul, eller
    # hvis den fikk et utfall. En nøkkel som bare bærer måletall — BTC-barer,
    # valideringstap, profittfaktor — er ikke en handel og hører ikke hjemme
    # i sekvensen.
    handel: set[str] = set()
    for e in evs:
        if (e.type == "signal" and e.module in TRIGGER_MODULES) or e.type in (
            "fill",
            "reject",
            "anomaly",
            "order",
        ):
            handel.add(e.key)

    rungs: dict[str, Rung] = {}
    order: list[str] = []

    for e in evs:
        if e.key not in handel:
            continue
        r = rungs.get(e.key)
        if r is None:
            # Bare en utløsermodul kan åpne et basepar. Kommer et utfall for
            # en nøkkel vi aldri så starten på, lager vi likevel baseparet —
            # men uten utløser, så hullet blir synlig i stedet for å forsvinne.
            r = Rung(key=e.key)
            rungs[e.key] = r
            order.append(e.key)

        if e.module not in r.touched_by:
            r.touched_by.append(e.module)

        # Hvem som eier posisjonen: den som bestilte den. Når Entry Lab og
        # Exit Lab er uenige, er det det første man vil vite.
        if e.type == "order" and not r.owner:
            r.owner = e.module
        elif e.type == "fill" and e.value.get("side") == "buy" and not r.owner:
            r.owner = e.module

        if e.type == "signal" and not r.trigger_module and e.module in TRIGGER_MODULES:
            r.trigger_module = e.module
            r.trigger_ts = e.ts
            r.trigger_seq = e.seq
            continue

        if r.outcome != "venter":
            continue  # første utfall gjelder; senere hendelser endrer ikke historien

        if e.type == "reject":
            # Hvem som sier nei avgjør hva slags nei det er.
            st = stage_of(e.module)
            r.outcome = "avstaelse" if st in DECISION_STAGES else "avvist"
            r.outcome_ts, r.outcome_seq = e.ts, e.seq
            r.reason = str(e.value.get("reason", ""))
        elif e.type == "anomaly":
            r.outcome = "avvik"
            r.outcome_ts, r.outcome_seq = e.ts, e.seq
            r.reason = str(e.value.get("reason", ""))
        elif e.type == "fill":
            side = e.value.get("side")
            sim = bool(e.value.get("simulated"))
            if side == "sell":
                pnl = e.value.get("pnl")
                r.pnl = float(pnl) if pnl is not None else None
                r.simulated = sim
                if sim:
                    # Et regnestykke om hva som ville skjedd. Det får sitt
                    # eget utfall, og holdes utenfor resultatet.
                    r.outcome = "simulert"
                elif r.pnl is None:
                    # Solgt, men uten sluttpris. Det er et hull i dekningen,
                    # ikke et resultat — og hullet skal være synlig.
                    r.outcome = "avvik"
                    r.reason = r.reason or "mangler sluttpris"
                else:
                    r.outcome = "gevinst" if r.pnl > 0 else "tap"
                r.outcome_ts, r.outcome_seq = e.ts, e.seq
            elif side == "buy":
                r.outcome = "apen"
                r.simulated = sim
                r.outcome_ts, r.outcome_seq = e.ts, e.seq

    # et kjøp som senere får salg: fanges fordi 'apen' ikke er endelig
    for e in evs:
        r = rungs.get(e.key)
        if r and r.outcome == "apen" and e.type == "fill" and e.value.get("side") == "sell":
            pnl = e.value.get("pnl")
            r.pnl = float(pnl) if pnl is not None else None
            r.simulated = bool(e.value.get("simulated"))
            if r.simulated:
                r.outcome = "simulert"
            elif r.pnl is None:
                r.outcome = "avvik"
                r.reason = r.reason or "mangler sluttpris"
            else:
                r.outcome = "gevinst" if r.pnl > 0 else "tap"
            r.outcome_ts, r.outcome_seq = e.ts, e.seq

    return [rungs[k] for k in order]


def sequence_counts(rungs: Iterable[Rung]) -> dict[str, int]:
    out = {o: 0 for o in OUTCOMES}
    for r in rungs:
        out[r.outcome] += 1
    return out


def realized(rungs: Iterable[Rung]) -> list[Rung]:
    """Baseparene som faktisk er gjort opp, med et tall å stå for.

    Regelen står ett sted, slik at ingen visning kan summere noe annet.
    """
    return [r for r in rungs if r.outcome in SETTLED and not r.simulated]


def coverage(rungs: Iterable[Rung]) -> dict[str, Any]:
    """Hvor stor del av det som ble forsøkt, som endte med et tall.

    Dette tallet er en innvending mot alle de andre. Et utvalg der bare de
    handlene som fikk en sluttpris er med, overvurderer resultatet: de som
    ikke fikk en, forsvant ofte fordi noe gikk galt. Står dekningen på
    elleve prosent, sier gjennomsnittet mer om hvilke rader som overlevde
    enn om strategien.
    """
    rs = list(rungs)
    forsokt = [r for r in rs if r.outcome not in ("avvist", "avstaelse", "venter")]
    oppgjort = realized(rs)
    simulert = [r for r in rs if r.outcome == "simulert"]
    mangler = [r for r in forsokt if r.outcome == "avvik" and r.pnl is None]
    n = len(forsokt)
    return {
        "forsokt": n,
        "oppgjort": len(oppgjort),
        "simulert": len(simulert),
        "mangler_sluttpris": len(mangler),
        "apne": len([r for r in rs if r.outcome == "apen"]),
        "andel": round(len(oppgjort) / n, 4) if n else None,
    }


# --------------------------------------------------------------------------
# 3 · loggen som telleverk
# --------------------------------------------------------------------------

#: Hva som teller som «passert» i hvert trinn. Tallene i rørledningsbåndet er
#: antall distinkte nøkler, ikke antall hendelser — ellers ville en modul som
#: skriver mye om det samme sett travlere ut enn den er.
STAGE_RULE = {
    "data_inn": lambda e: e.type == "signal",
    "oppdagelse": lambda e: e.type == "signal",
    "analyse": lambda e: e.type == "score",
    "beslutning": lambda e: e.type == "order",
    "utforelse": lambda e: e.type == "fill",
    "laering": lambda e: e.type in ("metric", "score"),
}


def stage_counters(events: Iterable[Event], now_ms: int) -> list[dict[str, Any]]:
    """Rørledningsbåndet.

    To tall per trinn, fordi ett ikke holder:

    ``count``   nøkler observert akkurat på dette trinnet. Dette viser hvor
                inntaket skjer — Market Radar og Pump.fun mater to ulike
                trinn, og summen av de to er inngangen til systemet.
    ``reached`` nøkler som nådde dette trinnet eller lenger. Dette er tallet
                som smalner av, og som gjør en flaskehals synlig.

    Uten skillet blir passeringsraten meningsløs: trinn to kan inneholde
    nøkler trinn én aldri så, og raten passerer hundre prosent.
    """
    keys: dict[str, set[str]] = {s: set() for s in STAGES}
    per_module: dict[str, dict[str, Any]] = {}

    for e in events:
        st = stage_of(e.module)
        if st is None:
            continue
        if STAGE_RULE[st](e):
            keys[st].add(e.key)
        m = per_module.setdefault(
            e.module, {"last_ts": 0, "count": 0, "last_type": "", "status": ""}
        )
        m["count"] += 1
        if e.ts >= m["last_ts"]:
            m["last_ts"] = e.ts
            m["last_type"] = e.type
        st_txt = e.value.get("status") if isinstance(e.value, dict) else None
        if st_txt:
            m["status"] = str(st_txt)

    reached: dict[str, int] = {}
    for i, st in enumerate(FUNNEL_STAGES):
        videre: set[str] = set()
        for later in FUNNEL_STAGES[i:]:
            videre |= keys[later]
        reached[st] = len(videre)

    rows = []
    prev = None
    for st in STAGES:
        n = len(keys[st])
        r = reached.get(st)
        rows.append(
            {
                "stage": st,
                "label": STAGE_LABELS[st],
                "count": n,
                "reached": r,
                "pass_rate": (r / prev) if (r is not None and prev) else None,
                "modules": [
                    module_status_one(name, per_module.get(name), now_ms)
                    for name, mod in MODULES.items()
                    if mod.stage == st
                ],
            }
        )
        if r is not None:
            prev = r
    return rows


# --------------------------------------------------------------------------
# modultilstand — puls og sist produsert er to forskjellige ting
# --------------------------------------------------------------------------

def module_status_one(
    name: str, seen: dict[str, Any] | None, now_ms: int
) -> dict[str, Any]:
    """Tilstanden til én modul.

    Merk skillet: ``heartbeat`` viser at prosessen lever, alle andre typer
    viser at den faktisk produserte noe. En modul som bare sender puls er
    ikke frisk — den er stille, og det er den feilen som er vanskeligst å se
    uten begge feltene.

    ``status`` er modulens egne ord om hva den holder på med, sist den sa
    noe: «ingen overskrifter», «venter på pris». En modul som ikke har noe
    å melde skal kunne melde nettopp det. Feltet er tomt til produsenten
    begynner å sende det — det er ingen visningen kan dikte opp.
    """
    mod = MODULES.get(name)
    if mod is None:
        return {"module": name, "label": name, "state": "ukjent"}
    if not seen or not seen["last_ts"]:
        return {
            "module": name,
            "label": mod.label,
            "state": "ingen_kilde",
            "age_s": None,
            "last_type": None,
            "status": "",
            "count": 0,
        }
    age = max(0.0, (now_ms - seen["last_ts"]) / 1000.0)
    if age > mod.dead_s:
        state = "stoppet"
    elif age > mod.quiet_s:
        state = "stille"
    elif seen["last_type"] == "heartbeat":
        state = "puls_uten_produksjon"
    else:
        state = "kjorer"
    return {
        "module": name,
        "label": mod.label,
        "state": state,
        "age_s": round(age, 1),
        "last_type": seen["last_type"],
        "status": seen.get("status", ""),
        "count": seen["count"],
    }


def module_status(events: Iterable[Event], now_ms: int) -> list[dict[str, Any]]:
    """Tilstanden til alle kjente moduler, også de som aldri har sagt noe."""
    seen: dict[str, dict[str, Any]] = {}
    produced: dict[str, int] = defaultdict(int)
    for e in events:
        m = seen.setdefault(
            e.module, {"last_ts": 0, "count": 0, "last_type": "", "status": ""}
        )
        m["count"] += 1
        if e.ts >= m["last_ts"]:
            m["last_ts"] = e.ts
            m["last_type"] = e.type
        st_txt = e.value.get("status") if isinstance(e.value, dict) else None
        if st_txt:
            m["status"] = str(st_txt)
        if e.type != "heartbeat":
            produced[e.module] = max(produced[e.module], e.ts)
    rows = [module_status_one(n, seen.get(n), now_ms) for n in MODULES]
    for r in rows:
        p = produced.get(r["module"], 0)
        r["last_produced_s"] = round((now_ms - p) / 1000.0, 1) if p else None
    return rows


def merker(rungs: Iterable[Rung]) -> dict[int, str]:
    """Hvilken loggline som avgjorde hvilket basepar."""
    return {r.outcome_seq: r.outcome for r in rungs if r.outcome_seq}


def summary(events: list[Event], now_ms: int) -> dict[str, Any]:
    """Alt de tre panelene trenger, i ett oppslag."""
    rungs = sequence(events)
    return {
        "now": now_ms,
        "events": len(events),
        "first_ts": events[0].ts if events else None,
        "last_ts": events[-1].ts if events else None,
        "live": live_activity(events, 40, outcome_at_seq=merker(rungs)),
        "sequence": [r.as_dict() for r in rungs],
        "counts": sequence_counts(rungs),
        "coverage": coverage(rungs),
        "stages": stage_counters(events, now_ms),
        "modules": module_status(events, now_ms),
    }

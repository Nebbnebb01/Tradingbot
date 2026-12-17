"""Hendelsen.

Én form, åtte typer. Alt cockpiten viser er avledet av disse feltene og
ingenting annet.

    {seq, ts, module, type, key, value}

``seq``    løpenummer, tildelt av bussen under lås. Sammenhengende fra 1.
``ts``     millisekunder siden epoke, UTC, fra ``Clock``.
``module`` hvem som registrerte hendelsen.
``type``   hva slags hendelse det er. Se ``EVENT_TYPES``.
``key``    hva hendelsen gjelder — paret, kjøringen eller strategien.
``value``  tallet eller objektet. Må kunne skrives som JSON.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

#: De eneste typene bussen tar imot. En ukjent type er en feil, ikke en
#: utvidelse: den ville gått rett forbi hver avledning uten å bli talt.
EVENT_TYPES = (
    "signal",     # en modul observerte noe
    "score",      # en modell ga en vurdering
    "order",      # en ordre ble sendt
    "fill",       # en ordre ble fylt
    "reject",     # kandidaten ble forkastet
    "anomaly",    # noe avvek fra det ventede
    "metric",     # en måling
    "heartbeat",  # modulen lever, uten at den har produsert noe
)

_NAME = re.compile(r"^[a-z0-9_]{1,32}$")
_KEY = re.compile(r"^[A-Za-z0-9_./:#+-]{1,64}$")


class InvalidEvent(ValueError):
    """Hendelsen kom ikke gjennom kontrollen og ble ikke skrevet."""


def _check(module: str, type: str, key: str, value: Any) -> None:
    if not _NAME.match(module or ""):
        raise InvalidEvent(
            f"module må være små bokstaver, tall og _, 1-32 tegn, fikk {module!r}"
        )
    if type not in EVENT_TYPES:
        raise InvalidEvent(f"ukjent type {type!r} — gyldige er {', '.join(EVENT_TYPES)}")
    if not _KEY.match(key or ""):
        raise InvalidEvent(f"key må være 1-64 tegn uten mellomrom, fikk {key!r}")
    if not isinstance(value, dict):
        raise InvalidEvent(f"value må være et objekt, fikk {type_name(value)}")
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise InvalidEvent(f"value kan ikke skrives som JSON: {exc}") from exc


def type_name(v: Any) -> str:
    return v.__class__.__name__


@dataclass(frozen=True, slots=True)
class Draft:
    """En hendelse som ennå ikke er skrevet, og derfor ikke har tid eller nummer.

    Både ``ts`` og ``seq`` tildeles av bussen under fillåsen. Gjør man det
    før, kan en prosess som venter på låsen skrive et eldre tidsstempel enn
    den som kom etter — og da er loggen ikke lenger sorterbar, som var hele
    poenget med å ha én.

    ``ts`` kan settes likevel, men bare for import av hendelser som allerede
    har skjedd. Da er det importøren som svarer for rekkefølgen, og
    ``verify`` er det som fanger det opp hvis den tar feil.
    """

    module: str
    type: str
    key: str
    value: dict[str, Any] = field(default_factory=dict)
    ts: int | None = None

    def __post_init__(self) -> None:
        _check(self.module, self.type, self.key, self.value)
        if self.ts is not None and (not isinstance(self.ts, int) or self.ts <= 0):
            raise InvalidEvent(f"ts må være et positivt heltall, fikk {self.ts!r}")

    def finalize(self, ts: int, seq: int) -> "Event":
        return Event(
            ts=self.ts if self.ts is not None else ts,
            module=self.module,
            type=self.type,
            key=self.key,
            value=self.value,
            seq=seq,
        )


@dataclass(frozen=True, slots=True)
class Event:
    """En hendelse slik den ligger på disk."""

    ts: int
    module: str
    type: str
    key: str
    value: dict[str, Any] = field(default_factory=dict)
    seq: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.ts, int) or self.ts <= 0:
            raise InvalidEvent(f"ts må være et positivt heltall, fikk {self.ts!r}")
        _check(self.module, self.type, self.key, self.value)

    # -- på og av disk ------------------------------------------------------

    def to_json(self) -> str:
        return json.dumps(
            {
                "seq": self.seq,
                "ts": self.ts,
                "module": self.module,
                "type": self.type,
                "key": self.key,
                "value": self.value,
            },
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
            sort_keys=False,
        )

    @classmethod
    def from_json(cls, line: str) -> "Event":
        try:
            d = json.loads(line)
        except json.JSONDecodeError as exc:
            raise InvalidEvent(f"linjen er ikke JSON: {exc}") from exc
        if not isinstance(d, dict):
            raise InvalidEvent("linjen er ikke et objekt")
        missing = {"seq", "ts", "module", "type", "key", "value"} - d.keys()
        if missing:
            raise InvalidEvent(f"mangler felt: {', '.join(sorted(missing))}")
        return cls(
            ts=d["ts"],
            module=d["module"],
            type=d["type"],
            key=d["key"],
            value=d["value"],
            seq=d["seq"],
        )

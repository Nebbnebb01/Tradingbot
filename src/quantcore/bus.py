"""Hendelsesbussen.

Én append-only logg i JSON-linjer. Skrevet én gang, aldri endret, aldri
slettet. Løpenummeret tildeles under fillås, så to prosesser som skriver
samtidig får en entydig rekkefølge uten at noen må gjette ut fra klokken.

    bus = EventBus("journal")
    bus.emit("market_radar", "signal", "WIF/SOL", {"kilde": "pumpfun"})

Lesing er like enkelt, og den samme leseren driver både et engangsoppslag
og en visning som følger loggen videre:

    for ev in EventReader("journal").poll():
        ...
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .clock import SYSTEM_CLOCK, Clock
from .event import Draft, Event, InvalidEvent
from .locking import FileLock

LOG_NAME = "events.jsonl"
LOCK_NAME = "events.lock"


# --------------------------------------------------------------------------
# skriving
# --------------------------------------------------------------------------

class EventBus:
    """Skriver hendelser til loggen. Trygg for flere prosesser samtidig.

    ``durable=True`` tvinger hver hendelse til disk med fsync. Det koster i
    størrelsesorden et par millisekunder per hendelse, men er det eneste som
    holder loggen hel gjennom et strømbrudd. Skru den av bare når tapte
    sekunder er akseptabelt — aldri for fills.
    """

    def __init__(
        self,
        directory: str | os.PathLike[str],
        clock: Clock | None = None,
        durable: bool = True,
    ) -> None:
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / LOG_NAME
        self.clock = clock or SYSTEM_CLOCK
        self.durable = durable
        self._fh = open(self.path, "a+", encoding="utf-8", newline="\n")
        self._lock = FileLock(self.dir / LOCK_NAME)
        self._seen_size = -1
        self._seen_seq = 0
        self._seen_ts = 0

    # -- livssyklus ---------------------------------------------------------

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.close()
        self._lock.close()

    def __enter__(self) -> "EventBus":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- skriving -----------------------------------------------------------

    def emit(
        self,
        module: str,
        type: str,
        key: str,
        value: dict[str, Any] | None = None,
        ts: int | None = None,
    ) -> Event:
        """Skriv én hendelse. Returnerer den slik den ble lagret.

        ``ts`` settes normalt av bussen under låsen. Oppgi den bare når du
        importerer noe som allerede har skjedd.
        """
        return self.emit_many([Draft(module, type, key, value or {}, ts)])[0]

    def emit_many(self, drafts: list[Draft]) -> list[Event]:
        """Skriv flere hendelser under én lås. Alle eller ingen.

        Kontrollen skjer på alle utkastene før den første linjen skrives, så
        en ugyldig hendelse midt i bunken etterlater ikke en halv bunke på
        disk.
        """
        if not drafts:
            return []
        for d in drafts:
            if not isinstance(d, Draft):
                raise InvalidEvent(
                    f"emit_many tar Draft, ikke {d.__class__.__name__} — "
                    "tid og løpenummer tildeles av bussen"
                )
        out: list[Event] = []
        fd = self._fh.fileno()
        self._lock.acquire()
        try:
            seq, last_ts = self._tail_locked()
            lines = []
            for d in drafts:
                seq += 1
                # Tiden leses her, innenfor låsen, og klemmes mot det som
                # allerede står i loggen. Da følger ts samme rekkefølge som
                # seq uansett hvor mange prosesser som skriver.
                ts = self.clock.now_ms()
                if ts <= last_ts:
                    ts = last_ts + 1
                stored = d.finalize(ts, seq)
                last_ts = stored.ts
                lines.append(stored.to_json())
                out.append(stored)
            self._fh.write("\n".join(lines) + "\n")
            self._fh.flush()
            if self.durable:
                os.fsync(fd)
            self._seen_size = os.fstat(fd).st_size
            self._seen_seq = seq
            self._seen_ts = last_ts
        finally:
            self._lock.release()
        return out

    # -- løpenummer og tid --------------------------------------------------

    def _tail_locked(self) -> tuple[int, int]:
        """(siste seq, siste ts) i loggen. Må kalles med låsen holdt.

        Leser bare siste linje, og hopper over selv den når filen ikke har
        endret seg siden vi sist skrev.
        """
        fd = self._fh.fileno()
        size = os.fstat(fd).st_size
        if size == 0:
            return 0, 0
        if size == self._seen_size and self._seen_seq:
            return self._seen_seq, self._seen_ts
        line = _read_last_line(self.path)
        if line is None:
            return 0, 0
        try:
            last = Event.from_json(line)
        except InvalidEvent as exc:
            raise CorruptLog(
                f"siste linje i {self.path} kan ikke leses, så nytt løpenummer "
                f"kan ikke tildeles: {exc}"
            ) from exc
        return last.seq, last.ts


class CorruptLog(RuntimeError):
    """Loggen kan ikke leses videre uten at noen ser på den."""


def _read_last_line(path: Path, chunk: int = 8192) -> str | None:
    """Siste ikke-tomme linje, lest bakfra."""
    with open(path, "rb") as f:
        end = f.seek(0, os.SEEK_END)
        if end == 0:
            return None
        buf = b""
        pos = end
        while pos > 0:
            step = min(chunk, pos)
            pos -= step
            f.seek(pos)
            buf = f.read(step) + buf
            parts = buf.split(b"\n")
            # siste element er det etter siste linjeskift; hopp over om tomt
            for part in reversed(parts):
                if part.strip():
                    if pos > 0 and part is parts[0]:
                        break  # kan være avkuttet, les mer
                    return part.decode("utf-8")
        return None


# --------------------------------------------------------------------------
# lesing
# --------------------------------------------------------------------------

class EventReader:
    """Leser loggen framover. Husker hvor den kom til.

    ``poll()`` gir hendelsene som har kommet til siden forrige kall, så den
    samme leseren kan brukes både til et engangsoppslag og til en visning som
    står og følger med.
    """

    def __init__(self, directory: str | os.PathLike[str]) -> None:
        self.path = Path(directory) / LOG_NAME
        self._offset = 0
        self.last_seq = 0
        self.skipped = 0  # linjer som ikke lot seg lese

    def reset(self) -> None:
        self._offset = 0
        self.last_seq = 0
        self.skipped = 0

    def poll(self) -> list[Event]:
        """Nye hendelser siden sist. Tom liste om ingenting er skrevet."""
        if not self.path.exists():
            return []
        out: list[Event] = []
        with open(self.path, "r", encoding="utf-8") as f:
            f.seek(self._offset)
            while True:
                line = f.readline()
                if not line:
                    break
                if not line.endswith("\n"):
                    # halvskrevet siste linje: la den ligge til neste runde
                    break
                self._offset += len(line.encode("utf-8"))
                s = line.strip()
                if not s:
                    continue
                try:
                    ev = Event.from_json(s)
                except InvalidEvent:
                    self.skipped += 1
                    continue
                self.last_seq = ev.seq
                out.append(ev)
        return out

    def read_all(self) -> list[Event]:
        self.reset()
        return self.poll()

    def __iter__(self) -> Iterator[Event]:
        return iter(self.read_all())


# --------------------------------------------------------------------------
# integritet
# --------------------------------------------------------------------------

class VerifyResult:
    def __init__(self) -> None:
        self.count = 0
        self.unreadable: list[int] = []     # linjenummer
        self.gaps: list[tuple[int, int]] = []   # (forrige seq, neste seq)
        self.time_reversals: list[int] = []     # seq der ts gikk bakover
        self.first_seq = 0
        self.last_seq = 0
        self.first_ts = 0
        self.last_ts = 0

    @property
    def ok(self) -> bool:
        return not (self.unreadable or self.gaps or self.time_reversals)

    def report(self) -> str:
        if self.count == 0:
            return "tom logg"
        lines = [
            f"{self.count} hendelser · seq {self.first_seq}–{self.last_seq} · "
            f"ts {self.first_ts}–{self.last_ts}"
        ]
        if self.ok:
            lines.append("sammenhengende, ingen tidsreversering, alle linjer lesbare")
        else:
            for a, b in self.gaps:
                lines.append(f"HULL: seq {a} følges av {b} — {b - a - 1} mangler")
            for n in self.unreadable:
                lines.append(f"ULESELIG: linje {n}")
            for s in self.time_reversals:
                lines.append(f"TID BAKOVER: ved seq {s}")
        return "\n".join(lines)


def verify(directory: str | os.PathLike[str]) -> VerifyResult:
    """Les hele loggen og se om den henger sammen.

    En append-only logg er bare verdt noe hvis den kan kontrolleres. Dette er
    kontrollen: sammenhengende løpenummer, ingen linje som ikke lar seg lese,
    og tid som aldri går bakover.
    """
    res = VerifyResult()
    path = Path(directory) / LOG_NAME
    if not path.exists():
        return res
    prev_seq = 0
    prev_ts = 0
    with open(path, "r", encoding="utf-8") as f:
        for n, line in enumerate(f, start=1):
            s = line.strip()
            if not s:
                continue
            try:
                ev = Event.from_json(s)
            except InvalidEvent:
                res.unreadable.append(n)
                continue
            res.count += 1
            if res.first_seq == 0:
                res.first_seq, res.first_ts = ev.seq, ev.ts
            if prev_seq and ev.seq != prev_seq + 1:
                res.gaps.append((prev_seq, ev.seq))
            if prev_ts and ev.ts < prev_ts:
                res.time_reversals.append(ev.seq)
            prev_seq, prev_ts = ev.seq, ev.ts
            res.last_seq, res.last_ts = ev.seq, ev.ts
    return res

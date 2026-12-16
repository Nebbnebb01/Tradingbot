"""Én klokke.

Hele poenget med hendelsesbussen er at to moduler skal kunne sorteres mot
hverandre uten å gjette. Da må tidsstemplene komme fra samme sted, og de må
aldri gå bakover — heller ikke når maskinens veggklokke justeres av NTP.

``Clock`` leser veggklokken, men holder en monoton bunn: et tidsstempel er
aldri lavere enn det forrige klokken har delt ut i samme prosess. Mellom
prosesser er rekkefølgen sikret av løpenummeret bussen tildeler under lås,
ikke av tidsstempelet.
"""

from __future__ import annotations

import threading
import time


class Clock:
    """Veggklokke i millisekunder siden epoke, UTC, som aldri går bakover."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last = 0

    def now_ms(self) -> int:
        with self._lock:
            ms = int(time.time() * 1000)
            if ms <= self._last:
                ms = self._last + 1
            self._last = ms
            return ms


class FrozenClock(Clock):
    """Klokke som står stille til noen flytter den. Bare for tester."""

    def __init__(self, start_ms: int = 1_765_000_000_000) -> None:
        super().__init__()
        self._now = start_ms

    def now_ms(self) -> int:
        with self._lock:
            self._now += 1
            return self._now

    def advance(self, ms: int) -> None:
        with self._lock:
            self._now += ms


SYSTEM_CLOCK = Clock()

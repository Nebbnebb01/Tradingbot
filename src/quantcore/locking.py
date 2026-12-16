"""Eksklusiv fillås som virker på både POSIX og Windows.

Bussen kjører på Windows — det er der Quant Core står — men ``fcntl``
finnes bare på POSIX. Låsen ligger derfor her, bak ett grensesnitt, med
hver sin implementasjon under.

Låsen tas på en egen fil ved siden av loggen, ikke på loggen selv. Det er
ikke bare for å slippe plattformforskjeller i hvordan man låser en fil man
samtidig skriver til i append-modus: det gjør også at låsen kan tas før
loggen finnes, og at en leser aldri rører den.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from types import TracebackType

try:  # POSIX
    import fcntl

    _WINDOWS = False
except ImportError:  # Windows
    import msvcrt

    _WINDOWS = True


class LockTimeout(RuntimeError):
    """Låsen ble ikke ledig i tide. Noen holder den, eller har gått ned."""


class FileLock:
    """Eksklusiv lås. Blokkerer til den er ledig, eller gir opp etter ``timeout``.

    Låsefilen opprettes og blir liggende. Den slettes ikke ved frigjøring:
    å slette en låsefil er en kappestrid i seg selv, der en prosess kan
    slette filen en annen akkurat har låst.
    """

    def __init__(self, path: str | os.PathLike[str], timeout: float = 30.0) -> None:
        self.path = Path(path)
        self.timeout = timeout
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        self._held = False

    def acquire(self) -> None:
        if self._held:
            raise RuntimeError("låsen holdes allerede av denne prosessen")
        frist = time.monotonic() + self.timeout
        if not _WINDOWS:
            # flock blokkerer selv, og slipper taket om prosessen dør
            fcntl.flock(self._fd, fcntl.LOCK_EX)
            self._held = True
            return
        # msvcrt låser en region fra filpekerens posisjon, og har ingen
        # blokkerende modus som er til å stole på — så vi prøver på nytt selv.
        pause = 0.001
        while True:
            try:
                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_NBLCK, 1)
                self._held = True
                return
            except OSError:
                if time.monotonic() >= frist:
                    raise LockTimeout(
                        f"fikk ikke låsen på {self.path} innen {self.timeout} s"
                    ) from None
                time.sleep(pause)
                pause = min(pause * 1.6, 0.05)

    def release(self) -> None:
        if not self._held:
            return
        try:
            if _WINDOWS:
                os.lseek(self._fd, 0, os.SEEK_SET)
                msvcrt.locking(self._fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            self._held = False

    def close(self) -> None:
        self.release()
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> "FileLock":
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()

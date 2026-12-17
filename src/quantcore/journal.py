"""Journalen — mappen loggen ligger i, og det vi vet om den.

En journal er merket syntetisk eller ekte, én gang, når den opprettes.
Merket følger med til hver leser, og visningene har plikt til å vise det.
Det er sperren mot at oppdiktede hendelser noen gang kan tas for ekte: de
kan ikke havne i samme journal som de ekte, og de kan ikke vises uten
merket.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

META = "journal.json"


def init(
    directory: str | os.PathLike[str], synthetic: bool, note: str = ""
) -> dict[str, Any]:
    """Opprett journalen, eller les merket hvis den finnes fra før."""
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    p = d / META
    if p.exists():
        return read(d)
    meta = {"synthetic": bool(synthetic), "note": note, "created": _now()}
    p.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def read(directory: str | os.PathLike[str]) -> dict[str, Any]:
    """Merket på journalen.

    En journal uten merke regnes som syntetisk. Det er den trygge antakelsen:
    en visning skal heller stemple ekte data som oppdiktet enn omvendt.
    """
    p = Path(directory) / META
    if not p.exists():
        return {"synthetic": True, "note": "journalen har ingen merking", "created": None}
    try:
        meta = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"synthetic": True, "note": "merkingen kan ikke leses", "created": None}
    meta["synthetic"] = bool(meta.get("synthetic", True))
    return meta


class WrongJournal(RuntimeError):
    """Skriveren og journalen er ikke enige om hva slags data dette er."""


def guard_write(directory: str | os.PathLike[str], synthetic: bool) -> None:
    """Nekt å blande oppdiktede og ekte hendelser i samme journal.

    Merket avgjør alene — ikke om loggen tilfeldigvis rakk å få innhold.
    En tom journal merket ekte er fortsatt en ekte journal, og den første
    oppdiktede hendelsen er nettopp den som gjør merket usant. Vil du
    bytte merke, slett `journal.json`; det skal være en bevisst handling.
    """
    meta = read(directory)
    if meta["synthetic"] != synthetic:
        har = "syntetisk" if meta["synthetic"] else "ekte"
        vil = "syntetiske" if synthetic else "ekte"
        raise WrongJournal(
            f"{directory} er en {har} journal, og kan ikke ta imot {vil} hendelser. "
            "Bruk en annen mappe."
        )


def _now() -> str:
    import datetime as _dt

    return _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")

"""Kommandolinjen skal også virke på Windows.

Testene kjører CLI-en i egne prosesser, med den tegnkodingen en
Windows-konsoll faktisk har. En cp1252-konsoll stoppet `stats` med
UnicodeEncodeError på en enkelt pil — feilen fantes i tre uker på papiret
og i ett CI-løp i praksis.
"""

import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")


def kjør(*args, env_extra=None, **kw):
    import os

    env = dict(os.environ)
    env["PYTHONPATH"] = SRC
    env.pop("FORCE_COLOR", None)
    env.pop("NO_COLOR", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "quantcore", *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=180,
        **kw,
    )


@pytest.fixture(scope="module")
def journal(tmp_path_factory):
    d = tmp_path_factory.mktemp("journal")
    r = kjør("demo", d, "--timer", "1")
    assert r.returncode == 0, r.stderr
    return d


@pytest.mark.parametrize("koding", ["cp1252", "ascii", "utf-8"])
def test_stats_taaler_en_smal_konsoll(journal, koding):
    """Kommandoen skal skrive ut noe, ikke stoppe, når tegnet ikke finnes."""
    r = kjør("stats", journal, env_extra={"PYTHONIOENCODING": koding})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "UnicodeEncodeError" not in r.stderr
    assert "TRINN" in r.stdout


@pytest.mark.parametrize("kommando", ["stats", "verify", "tail"])
def test_kommandoene_taaler_cp1252(journal, kommando):
    r = kjør(kommando, journal, env_extra={"PYTHONIOENCODING": "cp1252"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Traceback" not in r.stderr


def test_ingen_fargekoder_naar_utskriften_ikke_er_et_terminalvindu(journal):
    """Fanget her fordi subprocess alltid gir en rør, aldri en tty."""
    r = kjør("stats", journal)
    assert "\033[" not in r.stdout, "fargekoder havnet i en rør"


def test_no_color_respekteres(journal):
    r = kjør("stats", journal, env_extra={"FORCE_COLOR": "1", "NO_COLOR": "1"})
    assert "\033[" not in r.stdout


def test_force_color_gir_farger(journal):
    r = kjør("stats", journal, env_extra={"FORCE_COLOR": "1"})
    assert "\033[" in r.stdout


def test_verify_gir_null_paa_hel_logg(journal):
    assert kjør("verify", journal).returncode == 0


def test_verify_gir_ikke_null_paa_skadet_logg(tmp_path):
    assert kjør("demo", tmp_path, "--timer", "0.5").returncode == 0
    p = tmp_path / "events.jsonl"
    linjer = p.read_text(encoding="utf-8").splitlines()
    p.write_text("\n".join(linjer[:3] + linjer[6:]) + "\n", encoding="utf-8")
    r = kjør("verify", tmp_path)
    assert r.returncode == 1
    assert "HULL" in r.stdout


def test_stats_paa_tom_journal(tmp_path):
    r = kjør("stats", tmp_path)
    assert r.returncode == 0 and "tom journal" in r.stdout


def test_demo_nekter_i_ekte_journal(tmp_path):
    """Sperren mot å blande oppdiktede og ekte hendelser.

    Bussen oppretter loggfilen når den åpnes, så sperren slår inn allerede
    ved første forsøk — strengere enn `guard_write` alene, og den veien er
    den riktige: en ekte journal skal aldri se en oppdiktet hendelse.
    """
    assert kjør("init", tmp_path, "--ekte").returncode == 0
    r = kjør("demo", tmp_path, "--timer", "0.5")
    assert r.returncode != 0
    assert "ekte journal" in (r.stdout + r.stderr)
    assert "Traceback" not in r.stderr, "sperren skal melde fra, ikke krasje"

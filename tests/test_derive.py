"""De tre panelene er avledet av de samme hendelsene.

Testene her er mest opptatt av at tallene stemmer mot hverandre: det som
står i rørledningsbåndet skal kunne telles opp igjen i sekvensen, og
sekvensen skal kunne telles opp igjen i loggen.
"""

import pytest

from quantcore.bus import EventBus, EventReader
from quantcore.clock import FrozenClock
from quantcore.derive import (
    coverage,
    live_activity,
    merker,
    realized,
    setning,
    module_status,
    sequence,
    sequence_counts,
    stage_counters,
    summary,
)

T0 = 1_765_000_000_000


@pytest.fixture
def bus(tmp_path):
    with EventBus(tmp_path, clock=FrozenClock(T0), durable=False) as b:
        yield b


def hendelser(bus):
    return EventReader(bus.dir).read_all()


def handel(bus, key, utfall, trigger="pumpfun"):
    """Ett helt forløp for én nøkkel, fra signal til utfall."""
    bus.emit(trigger, "signal", key, {"kilde": trigger})
    bus.emit("kev", "score", key, {"score": 0.7})
    if utfall == "avvist":
        # Scanner siler: et nei fra et oppdagelsesledd.
        bus.emit("scanner", "reject", key, {"reason": "likviditet under terskel"})
        return
    if utfall == "avstaelse":
        # Entry Lab har sett på kandidaten og valgt den bort. Et annet nei.
        bus.emit("entry_lab", "reject", key, {"reason": "spread for bred"})
        return
    if utfall == "avvik":
        bus.emit("guardian", "anomaly", key, {"reason": "ingen salgspris"})
        return
    bus.emit("entry_lab", "order", key, {"side": "buy", "size": 1.0})
    bus.emit("portfolio", "fill", key, {"side": "buy", "size": 1.0, "price": 1.0})
    if utfall == "apen":
        return
    pnl = 0.09 if utfall == "gevinst" else -0.04
    bus.emit("portfolio", "fill", key, {"side": "sell", "size": 1.0, "price": 1.0 + pnl, "pnl": pnl})


# -- sekvensen -------------------------------------------------------------

@pytest.mark.parametrize(
    "utfall", ["gevinst", "tap", "apen", "avvist", "avstaelse", "avvik"]
)
def test_hvert_utfall_leses_tilbake(bus, utfall):
    handel(bus, "WIF/SOL", utfall)
    (r,) = sequence(hendelser(bus))
    assert r.outcome == utfall
    assert r.trigger_module == "pumpfun"


def test_apen_posisjon_lukkes_naar_salget_kommer(bus):
    handel(bus, "WIF/SOL", "apen")
    assert sequence(hendelser(bus))[0].outcome == "apen"
    bus.emit("portfolio", "fill", "WIF/SOL", {"side": "sell", "size": 1.0, "pnl": 0.05})
    r = sequence(hendelser(bus))[0]
    assert r.outcome == "gevinst" and r.pnl == 0.05


def test_signal_uten_utfall_staar_som_venter(bus):
    bus.emit("market_radar", "signal", "BTC/USD", {})
    assert sequence(hendelser(bus))[0].outcome == "venter"


def test_foerste_utfall_gjelder(bus):
    """Historien skrives ikke om. Et avslag etterpå endrer ikke en gevinst."""
    handel(bus, "WIF/SOL", "gevinst")
    bus.emit("entry_lab", "reject", "WIF/SOL", {"reason": "for sent"})
    assert sequence(hendelser(bus))[0].outcome == "gevinst"


def test_utfall_uten_utloeser_skjuler_ikke_hullet(bus):
    """Mangler starten, skal baseparet vises uten utløser — ikke forsvinne."""
    bus.emit("portfolio", "fill", "MEW/SOL", {"side": "sell", "pnl": 0.1})
    (r,) = sequence(hendelser(bus))
    assert r.outcome == "gevinst" and r.trigger_module == ""


def test_behandling_lukker_ingenting_men_noteres(bus):
    bus.emit("pumpfun", "signal", "WIF/SOL", {})
    bus.emit("kev", "score", "WIF/SOL", {"score": 0.6})
    bus.emit("qwen", "score", "WIF/SOL", {"score": 0.4})
    (r,) = sequence(hendelser(bus))
    assert r.outcome == "venter"
    assert r.touched_by == ["pumpfun", "kev", "qwen"]


def test_tellingen_gaar_opp(bus):
    plan = (
        ["gevinst"] * 5 + ["tap"] * 3 + ["apen"] * 2 + ["avvik"]
        + ["avvist"] * 9 + ["avstaelse"] * 4
    )
    for i, u in enumerate(plan):
        handel(bus, f"P{i}/SOL", u)
    c = sequence_counts(sequence(hendelser(bus)))
    assert c == {
        "gevinst": 5, "tap": 3, "apen": 2, "avvik": 1,
        "avvist": 9, "avstaelse": 4, "simulert": 0, "venter": 0,
    }
    assert sum(c.values()) == len(plan)


# -- avståelse, simulering og dekning -------------------------------------

def test_siling_og_avstaaelse_er_ikke_samme_nei(bus):
    """Et filter som forkaster, og en modell som lar være, er to ting.

    Blandes de, ser en modell som avstår fra alt ut som et strengt filter —
    og det er nettopp den feilen man vil oppdage.
    """
    handel(bus, "A/SOL", "avvist")
    handel(bus, "B/SOL", "avstaelse")
    utfall = {r.key: r.outcome for r in sequence(hendelser(bus))}
    assert utfall == {"A/SOL": "avvist", "B/SOL": "avstaelse"}


def test_simulert_salg_blir_ikke_et_resultat(bus):
    """En sammenligning av hva som ville skjedd er ikke en handel."""
    bus.emit("pumpfun", "signal", "SIM/SOL", {})
    bus.emit("entry_lab", "order", "SIM/SOL", {"side": "buy"})
    bus.emit(
        "entry_lab", "fill", "SIM/SOL",
        {"side": "sell", "pnl": 4.2, "simulated": True},
    )
    (r,) = sequence(hendelser(bus))
    assert r.outcome == "simulert" and r.simulated is True
    assert realized([r]) == []          # teller ikke som oppgjort
    assert coverage([r])["simulert"] == 1


def test_salg_uten_sluttpris_er_et_hull_ikke_en_gevinst(bus):
    """Mangler sluttprisen, finnes det ikke noe resultat å vise.

    Tidligere ble `pnl=None` lest som null og dermed som et tap. Da ble et
    manglende tall til et tall, og hullet forsvant fra skjermen.
    """
    bus.emit("pumpfun", "signal", "HULL/SOL", {})
    bus.emit("portfolio", "fill", "HULL/SOL", {"side": "buy"})
    bus.emit("portfolio", "fill", "HULL/SOL", {"side": "sell"})   # ingen pnl
    (r,) = sequence(hendelser(bus))
    assert r.outcome == "avvik" and r.pnl is None
    assert "sluttpris" in r.reason


def test_dekningen_viser_hvor_tynt_grunnlaget_er(bus):
    """14 av 125 var det faktiske tallet i Cockpit 1.2. Det skal være synlig."""
    for i in range(14):
        handel(bus, f"G{i}/SOL", "gevinst")
    for i in range(20):
        handel(bus, f"H{i}/SOL", "avvik")
    for i in range(91):
        handel(bus, f"N{i}/SOL", "avvist")

    d = coverage(sequence(hendelser(bus)))
    assert d["oppgjort"] == 14
    assert d["forsokt"] == 34          # avviste kandidater ble aldri forsøkt
    assert d["andel"] == round(14 / 34, 4)
    assert d["andel"] < 0.5


# -- rørledningsbåndet -----------------------------------------------------

def test_trinnene_teller_distinkte_noekler_ikke_hendelser(bus):
    bus.emit("pumpfun", "signal", "A/SOL", {})
    bus.emit("pumpfun", "signal", "A/SOL", {})   # samme nøkkel igjen
    bus.emit("pumpfun", "signal", "B/SOL", {})
    rader = {r["stage"]: r for r in stage_counters(hendelser(bus), T0 + 1000)}
    assert rader["oppdagelse"]["count"] == 2


def test_trinnene_smalner_av(bus):
    for i in range(10):
        handel(bus, f"P{i}/SOL", "avvist" if i >= 4 else "gevinst")
    rader = {r["stage"]: r for r in stage_counters(hendelser(bus), T0 + 1000)}
    assert rader["data_inn"]["count"] == 0        # ingen signaler fra Market Radar
    assert rader["oppdagelse"]["count"] == 10
    assert rader["analyse"]["count"] == 10
    assert rader["beslutning"]["count"] == 4
    assert rader["utforelse"]["count"] == 4
    # trakten smalner på «nådde hit eller lenger», ikke på «observert her»
    assert [rader[s]["reached"] for s in
            ("data_inn", "oppdagelse", "analyse", "beslutning", "utforelse")] == [10, 10, 10, 4, 4]
    assert rader["beslutning"]["pass_rate"] == pytest.approx(0.4)
    assert rader["laering"]["reached"] is None


def test_parallelle_inntak_gir_ikke_rate_over_hundre(bus):
    """Market Radar og Pump.fun mater hvert sitt trinn. Begge er inngang."""
    for i in range(6):
        handel(bus, f"R{i}/SOL", "avvist", trigger="market_radar")
    for i in range(4):
        handel(bus, f"P{i}/SOL", "avvist", trigger="pumpfun")
    rader = {r["stage"]: r for r in stage_counters(hendelser(bus), T0 + 1000)}
    assert rader["data_inn"]["count"] == 6
    assert rader["oppdagelse"]["count"] == 4
    assert rader["data_inn"]["reached"] == 10      # alle ti er i systemet
    assert rader["oppdagelse"]["reached"] == 10    # alle ti nådde minst hit
    assert rader["analyse"]["pass_rate"] == pytest.approx(1.0)
    assert rader["beslutning"]["reached"] == 0


# -- modultilstand ---------------------------------------------------------

def test_modul_uten_hendelser_har_ingen_kilde(bus):
    bus.emit("kev", "score", "A/SOL", {"score": 1})
    st = {m["module"]: m for m in module_status(hendelser(bus), T0 + 1000)}
    assert st["kev"]["state"] == "kjorer"
    assert st["rea_lab"]["state"] == "ingen_kilde"
    assert st["rea_lab"]["age_s"] is None


def test_puls_uten_produksjon_er_ikke_frisk(bus):
    """Den vanskeligste feilen: prosessen lever, men produserer ingenting."""
    bus.emit("sentiment", "signal", "marked", {"score": 0.1})
    bus.clock.advance(60_000)          # ett minutt uten å produsere noe
    for _ in range(5):
        bus.emit("sentiment", "heartbeat", "marked", {})
    ev = hendelser(bus)
    st = {m["module"]: m for m in module_status(ev, ev[-1].ts + 1000)}
    assert st["sentiment"]["state"] == "puls_uten_produksjon"
    # pulsen er fersk, men det modulen sist produserte er et minutt gammelt
    assert st["sentiment"]["age_s"] < 2
    assert st["sentiment"]["last_produced_s"] > 60


def test_stille_og_stoppet_har_hver_sin_grense(bus):
    bus.emit("market_radar", "signal", "BTC/USD", {})   # quiet 30 s, dead 300 s
    ev = hendelser(bus)
    ts = ev[-1].ts
    s = lambda d: {m["module"]: m for m in module_status(ev, ts + d * 1000)}
    assert s(5)["market_radar"]["state"] == "kjorer"
    assert s(60)["market_radar"]["state"] == "stille"
    assert s(600)["market_radar"]["state"] == "stoppet"


# -- loggen som liste ------------------------------------------------------

def test_live_activity_er_nyeste_foerst(bus):
    for i in range(10):
        bus.emit("kev", "score", f"K{i}", {"score": i})
    rader = live_activity(hendelser(bus), limit=4)
    assert [r["seq"] for r in rader] == [10, 9, 8, 7]
    assert rader[0]["label"] == "Kev"


def test_summary_henger_sammen(bus):
    for i in range(6):
        handel(bus, f"P{i}/SOL", "gevinst" if i % 2 else "avvist")
    ev = hendelser(bus)
    s = summary(ev, T0 + 10_000)
    assert s["events"] == len(ev)
    assert sum(s["counts"].values()) == len(s["sequence"])
    stages = {r["stage"]: r for r in s["stages"]}
    assert stages["data_inn"]["reached"] == len(s["sequence"])


# -- loggen som setninger -------------------------------------------------

def test_hendelsen_blir_en_setning_med_aktoer_og_grunn(bus):
    """En logg som må dekodes blir ikke lest."""
    bus.emit("pumpfun", "signal", "WIF/SOL", {})
    bus.emit("entry_lab", "order", "WIF/SOL", {"side": "buy"})
    bus.emit("portfolio", "fill", "WIF/SOL",
             {"side": "sell", "pnl": 0.09, "reason": "take_profit"})
    bus.emit("scanner", "reject", "MEW/SOL", {"reason": "for få unike kjøpere"})
    bus.emit("entry_lab", "reject", "BONK/SOL", {"reason": "spread for bred"})
    bus.emit("sentiment", "heartbeat", "marked", {"status": "ingen overskrifter"})

    t = [r["text"] for r in live_activity(hendelser(bus))][::-1]
    assert t[0] == "Pump.fun fant WIF/SOL"
    assert t[1] == "Entry Lab bestilte kjøp av WIF/SOL"
    assert t[2] == "Portfolio solgte WIF/SOL · +0.0900 · gevinstmål"
    assert t[3] == "Scanner forkastet MEW/SOL · for få unike kjøpere"
    assert t[4] == "Entry Lab avsto fra BONK/SOL · spread for bred"   # ikke «forkastet»
    assert t[5] == "Sentiment · ingen overskrifter"


def test_salg_uten_sluttpris_sier_det_i_klartekst(bus):
    bus.emit("portfolio", "fill", "HULL/SOL", {"side": "sell"})
    assert live_activity(hendelser(bus))[0]["text"] == (
        "Portfolio solgte HULL/SOL · uten sluttpris"
    )


def test_utfallsmerket_staar_bare_paa_linjen_som_avgjorde(bus):
    """Merkes hver linje som rører nøkkelen, blir margen støy."""
    handel(bus, "WIF/SOL", "gevinst")
    rungs = sequence(hendelser(bus))
    rader = live_activity(hendelser(bus), outcome_at_seq=merker(rungs))
    merket = [r for r in rader if r["outcome"]]
    assert len(merket) == 1
    assert merket[0]["outcome"] == "gevinst"
    assert merket[0]["type"] == "fill"


def test_venter_gir_ikke_noe_merke(bus):
    bus.emit("pumpfun", "signal", "WIF/SOL", {})
    rader = live_activity(hendelser(bus), outcome_at_seq=merker(sequence(hendelser(bus))))
    assert all(r["outcome"] is None for r in rader)


# -- hvem eier posisjonen -------------------------------------------------

def test_baseparet_vet_hvem_som_bestilte_det(bus):
    """Når Entry Lab og Exit Lab er uenige, er det det man vil vite først."""
    handel(bus, "WIF/SOL", "gevinst")
    (r,) = sequence(hendelser(bus))
    assert r.trigger_module == "pumpfun"      # hvem fant den
    assert r.owner == "entry_lab"             # hvem bestilte den


def test_uten_ordre_er_den_som_kjoepte_eier(bus):
    bus.emit("pumpfun", "signal", "MEW/SOL", {})
    bus.emit("portfolio", "fill", "MEW/SOL", {"side": "buy"})
    assert sequence(hendelser(bus))[0].owner == "portfolio"


# -- modulen sier hva den gjør --------------------------------------------

def test_modulen_kan_melde_at_den_ikke_har_noe(bus):
    """«ingen overskrifter» er en melding. En tom brikke er det ikke."""
    bus.emit("sentiment", "heartbeat", "marked", {"status": "ingen overskrifter"})
    m = {r["module"]: r for r in module_status(hendelser(bus), T0 + 1000)}
    assert m["sentiment"]["status"] == "ingen overskrifter"
    assert m["sentiment"]["state"] == "puls_uten_produksjon"
    assert m["kev"]["status"] == ""           # ingen visning dikter den opp


def test_siste_status_gjelder(bus):
    bus.emit("market_radar", "heartbeat", "marked", {"status": "venter på pris"})
    bus.clock.advance(1000)
    bus.emit("market_radar", "signal", "BTC/USD", {"status": "3 420 barer"})
    m = {r["module"]: r for r in module_status(hendelser(bus), T0 + 5000)}
    assert m["market_radar"]["status"] == "3 420 barer"

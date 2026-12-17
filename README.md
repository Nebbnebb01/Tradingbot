# Quant Core — hendelsesbussen

[![tester](https://github.com/Nebbnebb01/Tradingbot/actions/workflows/tester.yml/badge.svg)](https://github.com/Nebbnebb01/Tradingbot/actions/workflows/tester.yml)

Fase 0 av [roadmapen](#roadmap): én hendelse, ett format, én klokke.

Alt Quant Core viser skal kunne spores tilbake til en registrert hendelse.
Denne pakken er stedet de registreres, og de tre første panelene som leser
dem — Live activity, sekvensen og rørledningsbåndet. De tre er samme kilde
sett tre måter: loggen som liste, som form, som telleverk.

```
pip install -e ".[dev]"

quantcore demo   journal-demo --timer 6     # oppdiktet døgnforløp
quantcore stats  journal-demo               # trakt, utfall, modultilstand
quantcore tail   journal-demo -f            # hendelsene etter hvert som de kommer
quantcore verify journal-demo               # henger loggen sammen?
quantcore serve  journal-demo               # http://127.0.0.1:8731/
```

For ekte hendelser: `quantcore init journal --ekte --note "produksjon"`.

![Live-visningen på hendelser fra bussen](ui/live-eksempel.png)

## Hendelsen

```json
{"seq":1,"ts":1765000000000,"module":"market_radar","type":"signal","key":"WIF/SOL","value":{"kilde":"pumpfun"}}
```

| felt | hva |
|---|---|
| `seq` | løpenummer, tildelt av bussen under fillås. Sammenhengende fra 1. |
| `ts` | millisekunder siden epoke, UTC. Også tildelt under låsen. |
| `module` | hvem som registrerte hendelsen. Små bokstaver, tall og `_`. |
| `type` | `signal` `score` `order` `fill` `reject` `anomaly` `metric` `heartbeat` |
| `key` | hva hendelsen gjelder — paret, kjøringen eller strategien. |
| `value` | tallet eller objektet. Må kunne skrives som JSON. |

En ukjent `type` avvises. Det er med vilje: den ville gått rett forbi hver
avledning uten å bli talt, og tallene på skjermen ville vært for lave uten
at noe sa fra.

```python
from quantcore import EventBus

with EventBus("journal") as bus:
    bus.emit("market_radar", "signal", "WIF/SOL", {"kilde": "pumpfun"})
    bus.emit("kev", "score", "WIF/SOL", {"score": 0.64})
```

### Tre felter i `value` som visningen leser

`value` er fritt, men tre navn har mening. Ingen av dem er påkrevd, og
ingen visning dikter dem opp — står de tomme, står de tomme.

| felt | på hvilken type | hva det gjør |
|---|---|---|
| `reason` | `fill` (salg), `order`, `reject`, `anomaly` | hvorfor. `stop`, `take_profit`, `timeout`, `manual`, `stalled`, `risk` skrives om til norsk; alt annet vises som det står. |
| `status` | hvilken som helst, oftest `heartbeat` | modulens egne ord om hva den holder på med: `"ingen overskrifter"`, `"venter på pris"`. |
| `simulated` | `fill` | `true` betyr at dette er et regnestykke om hva som ville skjedd. Det får sitt eget utfall og kommer aldri inn i resultatet. |

`reason` er den som betyr mest. Et salg uten grunn tvinger den som leser
loggen til å gjette, og da gjetter alle forskjellig:

```
Portfolio solgte WIF/SOL · +0.0900 · gevinstmål          GEV
Portfolio solgte MEW/SOL · -0.0570 · bevegelsen stanset  TAP
```

`status` finnes fordi en modul som ikke har noe å melde skal kunne melde
nettopp det. «Sentiment · ingen overskrifter · 2m» sier tre ting:
modulen lever, den har sett etter, og den fant ingenting. En tom brikke
sier ingen av delene.

## Hvorfor tiden settes under låsen

Dette er den ene tingen fase 0 må få riktig.

Leses klokken *før* låsen tas, kan en prosess som står og venter skrive et
eldre tidsstempel enn den som kom etter. Loggen er da ikke lenger sorterbar,
og det var hele grunnen til å ha én felles logg. Testen
`test_fire_prosesser_skriver_samtidig` fanget nøyaktig det: løpenumrene var
korrekte, tiden gikk bakover fire steder.

`EventBus` leser derfor klokken innenfor `flock`, og klemmer den mot siste
tidsstempel i loggen. Tiden følger samme rekkefølge som løpenummeret,
uansett hvor mange prosesser som skriver.

`emit(ts=...)` går likevel utenom — men bare for å importere hendelser som
allerede har skjedd. Da er det importøren som svarer for rekkefølgen, og
`verify` er det som fanger det opp hvis den tar feil.

## Append-only, og kontrollen av det

Loggen skrives én gang, endres aldri, slettes aldri. En slik logg er bare
verdt noe hvis den kan kontrolleres:

```
$ quantcore verify journal-demo
2578 hendelser · seq 1–2578 · ts 1797435698142–1797457297142
sammenhengende, ingen tidsreversering, alle linjer lesbare
```

`verify` fanger hull i løpenummeret, linjer som ikke lar seg lese, og tid
som går bakover. Er siste linje skadet, nekter bussen å skrive videre
heller enn å gjette på et nytt løpenummer.

## Syntetisk og ekte skal aldri blandes

Hver journal er merket én gang, når den opprettes, og merket følger med til
hver leser. `demo` nekter å skrive i en journal som er merket ekte. En
journal uten merke regnes som syntetisk — den trygge antakelsen er heller å
stemple ekte data som oppdiktet enn omvendt.

Visningen viser merket øverst, i gult når journalen er syntetisk. Alt på
skjermbildet over er funnet på, og det står på skjermbildet.

## De tre avledningene

Ingen av dem har egen database, og ingen av dem kan vise et tall som ikke
står i loggen.

**Live activity** er loggen som liste.

**Sekvensen** er loggen som form. Hvert basepar er én nøkkel: utløseren til
venstre, utfallet til høyre. Et basepar oppstår når en kildemodul melder
`signal`, og lukkes av det første utfallet som kommer. Det første utfallet
gjelder — et avslag som kommer etter en gevinst skriver ikke om historien.
Kommer et utfall for en nøkkel vi aldri så starten på, lages baseparet
likevel, uten utløser, så hullet blir synlig i stedet for å forsvinne.

**Rørledningsbåndet** er loggen som telleverk, med to tall per trinn:

```
TRINN           HER   NÅDDE   RATE   MODULER
Data inn        143     329      -   Market Radar:stille  BTC Live:stille  Sentiment:puls_uten_produksjon
Oppdagelse      186     329   100%   Pump.fun:stille  Scanner:stille
Analyse         329     329   100%   Kev:stille  Qwen:kjorer  Risk Engine:stoppet
Beslutning       97      97    29%   Entry Lab:kjorer  Exit Lab:stille
Utførelse        97      97   100%   Portfolio:kjorer  Recorder:stoppet  Guardian:stoppet
Læring            4       -      -   Learning Lab:stoppet  REA Strategi Lab:stoppet
```

`HER` er nøkler observert på trinnet, `NÅDDE` er nøkler som kom hit eller
lenger. Skillet trengs fordi Market Radar og Pump.fun mater hvert sitt
trinn: uten det passerer passeringsraten hundre prosent, og tallet blir
verdiløst. Flaskehalsen er de 29 prosentene ved Beslutning.

## Hvem eier posisjonen

Et basepar har to moduler knyttet til seg, og de er ikke det samme:

- `trigger_module` — hvem som **fant** den. En kildemodul: Pump.fun,
  Market Radar, Scanner, BTC Live.
- `owner` — hvem som **bestilte** den. Modulen bak `order`, eller bak
  kjøpet hvis ordren mangler.

Skillet er der for den dagen Entry Lab og Exit Lab er uenige om en
posisjon. Da er det første spørsmålet hvem som åpnet den.

## Puls og produksjon er to forskjellige ting

`heartbeat` viser at prosessen lever. Alle andre typer viser at den faktisk
produserte noe. En modul som bare sender puls er ikke frisk — den er
`puls_uten_produksjon`, og det er den feilen som er vanskeligst å se uten
begge feltene. I demoforløpet slutter Sentiment å produsere etter to timer
uten å stoppe, nettopp for at avledningen skal få noe å finne.

Grensene for `stille` og `stoppet` står per modul i `modules.py`, fordi
tempoet er forskjellig: Market Radar skal levere hvert sekund, REA Strategi
Lab kan bruke en halvtime på én backtest.

## Plattform

Linux, macOS og **Windows**. Det siste er ikke en bonus: Quant Core kjører
på Windows, og `fcntl` finnes ikke der. Låsen ligger derfor i `locking.py`
bak ett grensesnitt, med `fcntl.flock` på POSIX og `msvcrt.locking` med egen
forsøksløkke på Windows — den siste har ingen blokkerende modus som er til
å stole på.

Låsen tas på `events.lock` ved siden av loggen, ikke på loggen selv. Det gjør
at den kan tas før loggen finnes, og at en leser aldri rører den.

CI kjører hele testsuiten på ubuntu og windows, python 3.11 og 3.13, slik at
forskjellen fanges der og ikke i drift.

## Hva som ikke er bygget

Rotering av loggen. Én journal er i dag én fil. Den tåler et døgn med god
margin — demoforløpet på seks timer er 2 578 hendelser og under én megabyte
— men en journal som skal stå i måneder trenger segmenter med hvert sitt
løpenummerområde.

Fase 1 til 6 i roadmapen. Bussen låser opp tre paneler. De fjorten andre
venter på regnskap, hjerteslag, matinger, lab, Second Brain og mandat.

## Roadmap

Se `ROADMAP.md` i mockup-arbeidet for rekkefølgen og koblingskartet. Kort
sagt: bussen er fase 0, og alt annet henger på den.

## Tester

```
python -m pytest -q      # 69 tester
```

Samtidighetstesten starter fire ekte prosesser som skriver til samme logg.
Tråder ville gjort testen enklere enn virkeligheten, siden de deler
fildeskriptor. Låsetestene gjør det samme for `locking.py`, og kjører på
begge plattformer.

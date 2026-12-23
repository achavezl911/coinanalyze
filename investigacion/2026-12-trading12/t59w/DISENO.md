# T59-W · What to build with this

The study found no class above NOISE, so **nothing here is a trading signal and no notice should read like one**. What is worth building is smaller: make the existing card honest, keep a record of what the app said and when, and serve the live range as a fact about the chart. Nothing goes to production until the 72 h data gate passes. Line numbers are from `19ca909a`.

**Start now:** only the record of labels (PR 1). It is the one thing that cannot be rebuilt later.

## What already exists and is reused

| Piece | Where | Use |
|---|---|---|
| Daily Wyckoff card: range, reading, phase | `app/wyckoff.py:450`, fed by `app/scalp_logic.py:1699`, served at `app/rutas/estructura.py:359` | Fixed and annotated, not replaced |
| Card consumers | `app/ai_context.py:1064`, `static/mesa/mesa-paneles.js:362`, `app/field_disambiguation.py:434` | New fields are added; none is renamed |
| Five-test range validator | `app/zones.py:562` | Stays as it is; answers another question (is this box I drew a range?) |
| Base rate of level breaks | `app/scalp_logic.py:1725` | The same style of answer: n and interval next to the figure |
| Structure between two instants | `/api/rango/estructura` in `app/rutas/estructura.py` | Model for parameters and closed windows |
| Closed candles only, final version | `finales()`, `app/datos/ohlcv.py:143` | The only way the new route reads candles |
| Reject unknown parameters | `app/rutas/comun.py:150` | Same behaviour in the new route |
| 5-minute candles kept 1,500 days | `app/daily_agg.py:1211`, `HTF_DATA_RETENTION_DAYS` in `app/config.py:294` | 1h candles are built from them: `ohlcv` has no 1h interval (`sql/schema.sql:159`) |
| Raw liquidations, OI, funding, long/short ratio | archived by `tools/archivo/archiva.sh:58` | No new capture needed |

## Data: what is stored, what is lost

| Data | Today | Needed for | Action | Size |
|---|---|---|---|---|
| The label shown at each moment (card and live range) | **Not stored** | Q5 on the real product; proving later what was said before the fact | **Start now**, PR 1 | About 10 rows a day for three coins, under 10 KB |
| Second-by-second liquidations | Archived since 2026-10-20 | Q8 with real liquidations, end of 2028 | None; check that the archive stays complete | About 360 KB a day (`app/config.py:272`) |
| Spot 1-minute prices | Volumes only (`spot_trades_agg`, `sql/schema.sql:299`) | Q7 live | Not urgent: public files can be downloaded later | About 0.4 MB a day if ever stored (my estimate: 4,320 rows of 100 bytes) |
| OI in contracts, funding, long/short ratio | Stored and archived | Q8, Q12, net of costs | None | — |

The card cannot be rebuilt exactly afterwards because `daily_session_agg` is recalculated when late data arrives. What the screen said on a given day exists only if it is written down that day.

### Table (PR 1)

```sql
CREATE TABLE IF NOT EXISTS rango_registro (
    visto_en    timestamptz NOT NULL,            -- when the service knew it
    vela        timestamptz NOT NULL,            -- close of the candle that produced it
    symbol      text NOT NULL REFERENCES symbols(symbol),
    marco       text NOT NULL CHECK (marco IN ('1h','4h','1d')),
    origen      text NOT NULL CHECK (origen IN ('ficha','D1','D2')),
    version     smallint NOT NULL,               -- version of the rule
    estado      text NOT NULL,                   -- state or phase, as shown
    soporte     double precision,                -- NULL = no range, never 0
    resistencia double precision,
    detalle     jsonb NOT NULL,
    PRIMARY KEY (symbol, marco, origen, version, vela)
);
```

- Only inserts. A correction is a new row with another `version`, never an update.
- One row when the state changes, plus one a day per coin for the card.
- Kept for ever: about 3.5 MB a year.

## Route (PR 4): `GET /api/rangos/estado?symbol=…&marco=1h|4h|1d`

A fact about the chart, with the figures of this study beside it.

```json
{
  "symbol": "…", "marco": "1h", "vela": "2026-12-23T01:00:00Z", "version": 1,
  "D1": {"estado": "sin_rango", "soporte": null, "resistencia": null, "motivo": null},
  "D2": {
    "estado": "vivo", "soporte": 0.0, "resistencia": 0.0,
    "desde": "…", "reconocido_en": "…", "velas_vivo": 7, "velas_tipicas_restantes": 23,
    "ultima_perforacion": {"tipo": "spring", "vela": "…", "volumen_relativo": -0.2, "contado_rompio": null}
  },
  "historia": {
    "aviso": "spring", "n": 1184, "a_favor_pct": 54, "a_favor_al_azar_pct": 54,
    "clase": "RUIDO", "hasta": "2025-06-30"
  }
}
```

(The two prices are placeholders.)

- States: `sin_rango`, `vivo`, `perforado` (broken, still within the 3 candles), `roto`, `sin_dato`.
- `sin_dato` comes with a `motivo` and the missing candle. A missing value is `null`, never 0. If a candle is missing the range is dropped, as in the study.
- `historia` always travels with the state, so nobody can show «spring» without the figure that says it was noise.
- The rules are those of `scripts/lib.py`, ported to plain Python: production does not declare numpy or pandas.

**Cost of computing it live** (`tablas/coste_vivo.tsv`, one thread, the study's code). With the last 500 candles, the live range is the same as with the whole history in 5,400 of 5,400 checks: 300 random moments × 3 coins × 3 frames × 2 definitions. With 200 candles it fails in up to 18 % of the moments, depending on the series. Each calculation takes 16 to 66 ms. Once per closed candle that is 186 calculations a day for three coins, some 10 seconds of processor. For 1h it reads 6,000 five-minute rows per coin.

## Text of each notice, with its word of doubt

They go to the panel first. They would only be sent out if the owner asks for it, behind a switch that starts off.

| When | Text (Spanish, as shown) |
|---|---|
| Range recognised | «BTC 1 h: posible rango entre {soporte} y {resistencia}. Lleva {n} velas. Los de este tipo suelen durar unas {m} velas más.» |
| Break below that returns | «BTC 1 h: posible spring en {soporte}. Con esta regla el precio subió después 54 de cada 100 veces, igual que con un rango al azar.» |
| Break above that returns | «BTC 1 h: posible upthrust en {resistencia}. Con esta regla el precio bajó después 55 de cada 100 veces; al azar, 50. La ventaja no se mantuvo en los datos más recientes.» |
| Range broken | «BTC 1 h: el rango {soporte}–{resistencia} parece roto: tres velas sin cerrar dentro.» |
| Label withdrawn | «BTC 1 h: se retira el posible rango anunciado a las {hora}.» |
| Missing data | «BTC 1 h: sin dato. Falta la vela de las {hora} y no se puede decir si hay rango.» |
| Phase on the daily card | «Fase {letra}, provisional. De cada 100 días con ficha, 39 mantenían la misma fase 20 días después.» |
| Reading on the daily card, until PR 3 | «Lectura provisional: esta ficha casi nunca dice acumulación, por cómo cuenta los flujos.» |

No text says «entrar», «salir», «comprar» or «vender». The figures in the texts are read from one constants file, not typed twice.

## PR plan

Order: 1 before the rest, because every day without it is lost.

| PR | Size | What | Done when |
|---|---|---|---|
| 1 · Record | S | Table `rango_registro` and a writer for the daily card, in the existing daily job | After 7 days: 3 rows a day, none missing, and a test shows that a second run of the same day adds nothing |
| 2 · Honest card | S | Add `estabilidad` (same phase after 1, 5, 20 and 40 days, with n) and the provisional text to `/api/wyckoff` | A test compares the constants with `tablas/ficha_app.tsv`; no existing field changes name or value |
| 3 · Balanced card | S | Compare spot flow and futures flow with their own usual level over the previous year, instead of with zero (`app/wyckoff.py:266`); new card version | First count in production how often each reading appears. Then `scripts/ficha.py`, over the same 5,464 coin-days, gives neither «acumulación» nor «distribución» more than twice as often as the other. This balances a label; it does not make it predictive, and the text of PR 2 stays. **Not ready to build:** with production data this repair turns the bias round (63 «acumulación», 0 «distribución» of 1,239; with the mean, 165 and 0; audit, 2026-12-23), so it fails its own criterion and needs its own pre-registration |
| 4 · Live range | M | `app/rangos.py`, the route above, and D1/D2 rows in `rango_registro` | Over 2020-01 to 2025-06 it reproduces the 2,332 first alerts of the study, one by one, with the same candle and borders. Deleting the future at 20 random moments changes nothing. The route answers in under 300 ms at the 95th percentile |
| 5 · Panel | S | One line per frame in the existing Wyckoff panel (`static/mesa/mesa-paneles.js:362`) | `sin_dato` shows as such with a missing candle, and the historical figure is always visible beside the state |
| 6 · Reading of 2029 | S | Run `scripts/confirma.py` once, on or after 2029-07-01 | `tablas/confirma.tsv` exists with five verdicts, and the texts are updated with them |

There is no L. An L would be an engine of full A–E phases inside the day, and the data say not to build it: 14 complete sequences in five and a half years, as many as chance gives.

## What should not be built

- A notice of «accumulation» or «distribution» at 1h or 4h. Two out of three phase A labels are withdrawn within 40 candles.
- Any use of springs or upthrusts by the bot, as entry, filter or size.
- An alert on the buying climax. It was found after the fact and it is frozen as C5 until 2029.
- New thresholds for the range rules. The two definitions are closed; changing them restarts the count of hypotheses.

## Risks

- **Holes.** Losing half an hour a day at a fixed time removes about 93 % of the 1h alerts. The route must say `sin_dato`, not «no hay rango».
- **Two cards that disagree.** The daily card and D1/D2 use different borders. The panel must name the rule beside each one.
- **Closed candles only.** The state changes at the close. During the candle the panel shows the last closed state and its time.

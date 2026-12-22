# T47 · What would be built

**In short:** build ONE thing, the trend of each frame with its hour and its measured life. Do not build divergence, break, figure or POC alerts: measured, they add nothing. Correct the texts that already go
out. Nothing here goes to production before the 72 h data gate. File and line numbers are those of 1babdb4e.

| piece | what the measurement says | proposal |
|---|---|---|
| Trend per frame (F7) | describes the past; at 3m–1h the E label lasts less than by chance | build the route and the record of changes |
| Notice of a turn, which the bot already has | the price does not go on after the turn | keep only 4h, 8h and 1d; new text |
| Divergences (F1–F4) | RUIDO, at 10 bars and at 24 h | no notice; the existing route says what was measured |
| Breaks and figures (F5) | RUIDO, at 10 bars and at 24 h; `choch` at 3m is a DESCRIPTOR of about 1 bp | do not build |
| POC, value area, low-volume nodes (F6) | same bounce as at any price | reference lines only, never a notice |

## 1. What exists and is reused

| what | where | remark |
|---|---|---|
| Pivots of 3 bars and HH/HL label | `app/scalp_logic.py:941` | same k as definition E |
| Structure by horizon, 1h to 9d | `app/scalp_logic.py:2426`, horizons at `:1223` | k = 2; daily frames use New York session closes, not UTC days |
| Trend matrix, 15m to 3d | `app/scalp_logic.py:6328` | structure + flow + momentum by majority |
| Closed bars from 5-min candles | `app/estructura_cerrada.py`, route at `app/rutas/estructura.py:696` | the right pattern: complete bars only, one common cut |
| Divergences by slope | `app/scalp_logic.py:2076` and `:2204`, route at `app/rutas/estructura.py:459` | another definition (slopes in a window). It was NOT measured here |
| Volume profile, POC, value area | `app/orderflow_lectura.py:141`, `:148`, `:438`; route at `app/rutas/orderflow.py:48` | enough for F6; nothing new |
| Notices of structure and their memory | `app/bot/estructura.py:157`, `:218`; loop at `app/bot/servicio.py:1718` | the text is changed here |
| Hours in which the liquidation feed was silent | `app/liq_canal_mudo.py` → table `data_gap` | whole hours only |

Three traps to know before touching it:
- **The 3d and 9d frames move their start every day.** `_dsr` (`app/scalp_logic.py:2418`) and `trend_matrix` (`:6408`) take one close of every n counting back from the last one, so yesterday's 3d bar is not today's.
  In our data, moving the start changes the label on 20–31 % of the days. The new route fixes the start at 2020-01-01T00:00Z.
- **5-min OI is stored in USD** (`app/ingest.py:793` and `:797`, `convert_to_usd=True`). A percentage of that is mostly price. For anything of F3, divide by the close of the same 5 min first.
- **The public source prints OI = 0 when it fails** (481 readings of BTC, 215 of ETH and 201 of SOL since 2020). Our own table had none between 2026-08-18 and 2026-12-15 (102,489 rows), but any reader of OI must take a value
  of 0 or less as missing, and a refill from the public history must drop it.

`app/scalp_logic.py` is frozen in size (K132), so the new code goes in its own module.

## 2. Route `GET /api/tendencia?symbol=…&marcos=…`

New module `app/tendencia.py` (pure functions plus one reader); the route goes next to `/api/estructura/cerrada`. Default `marcos`: the nine. Unknown parameters are rejected, as in the neighbouring routes.

```json
{
  "symbol": "BTC",
  "generado": "2027-01-10T16:00:07Z",
  "definicion": {"id": "D20", "texto": "sube si en 20 velas cerradas el precio se movio mas de lo normal hacia arriba; baja, lo contrario"},
  "marcos": {
    "4h": {
      "estado": "sube",
      "cerrada_hasta": "2027-01-10T16:00:00Z",
      "edad_s": 7,
      "ultimo_cambio": {"a": "sube", "conocido_ts": "2027-01-08T08:00:00Z", "cierre": 98400.0, "extremo": 91350.0, "recorrido_pct": 7.7},
      "velas_desde_el_cambio": 14,
      "medido": {"sigue_igual_10_velas_pct": 43.2, "por_azar_pct": 39.6, "tramo": "2021-02..2023-12", "clase": "RUIDO"},
      "falta": null
    },
    "9d": {"estado": null, "cerrada_hasta": null, "medido": {"clase": "SIN CALIBRAR"}, "falta": "hay 41 velas y hacen falta 51"}
  }
}
```

The prices are an example of the shape. Rules of the contract:
- `estado` is `sube`, `baja`, `sin_tendencia` or null. Null always comes with `falta` in words, never with 0.
- `conocido_ts` is the close of the bar, never the hour of the extreme.
- `medido` comes from a versioned file generated from `tablas/F7.tsv`; nobody types it.
- One cut for all frames, as in `estructura_cerrada.leer`. There is NO «alineacion» field: confluence between frames added nothing.

**Data it needs, and they exist.** 3m and 9m from `ohlcv` 1min; 15m to 8h from 5min; 1d, 3d and 9d from `daily`, which is never deleted (`app/datos/ohlcv.py:136`). D needs 51 closes, so 9d needs 459 days.
**Cost** (`tablas/coste_vivo.tsv`, 400 bars, one core of the test server): 1–2 ms per frame for the trend; divergences would be 9–17 ms and breaks 7–15 ms. The bulk is reading about 14,000 candles
per coin the first time (120 bars per frame). A state only changes when a bar closes, so it is kept in memory until the next close. If the last turn is older than 120 bars, `ultimo_cambio` comes from the
table of section 3, or is null.

## 3. What to start storing

| what | why | size | when |
|---|---|---|---|
| Table `tendencia_giro`: coin, frame, definition, `conocido_ts`, state before and after, close, extreme and its hour, `escrito_at` | the turns can be recomputed from the candles; the hour at which our system REALLY knew them cannot | about 40 rows a day with D (120 with E too), under 20 KB | **now**, as soon as the gate allows |
| Exact silences of the liquidation feed, by exchange, from 30 min | `data_gap` works by whole hours; the four holes we found start mid-hour and the shortest contains no whole hour | a few rows a day, under 1 KB | **now**: Q3 depends on it |
| Own liquidations one by one | already stored for 400 days (`app/config.py:265`), about 360 KB a day. Do not lower it: Q3 needs ten months | no change | already on |
| 5-min OI beyond the general retention | would allow repeating F3 and Q5 with our own data | about 1,700 rows, 0.2 MB a day | optional: the exchanges' public history has it |

Everything else that T47 used can be downloaded again. No new capture is needed for divergences.

## 4. Texts (Spanish, as the owner would read them)

**Change of trend, 4h, 8h and 1d only.** At most one per coin, frame and closed bar; at that rate, 3 or 4 a week in total for the three coins.

> BTC · 4 h: la tendencia pasa a subir. Se sabe desde el cierre de las 16:00 (98.400). Desde el mínimo ya había subido un 7,7 %. Esto cuenta lo que ya pasó: no hay prueba de que el precio siga después (452 cambios medidos).

**1d, while it is SIN CALIBRAR:**

> ETH · 1 día: la tendencia pasa a bajar. Se sabe desde el cierre de las 00:00 UTC. Sin calibrar: solo hay 83 cambios parecidos medidos y no dicen qué hace el precio después.

**3m to 1h:** no notice. At 1h alone they would be 8 a week with D and 18 with E, and they announce nothing. On request:

> BTC · 15 min: ahora mismo, bajando desde las 11:45. En este marco la etiqueta cambia unas 11 veces por semana.

**Divergence, only if he asks:**

> BTC · 1 h: el precio hizo un máximo más alto y las compras de futuros no lo acompañaron. Se sabe desde las 15:00, tres velas después del máximo. Medido en 2.672 casos: no adelanta ni un giro ni una continuación, ni en 10 horas ni en un día, y con comisiones perdió un 0,1 % de media.

**POC of the day, only if he asks:**

> El precio más negociado de ayer en BTC fue 97.250. Medido en 2.141 toques: rebota igual que en cualquier otro precio a la misma distancia.

**A rise with contracts closing, only if he asks:**

> BTC sube un 3,1 % en 4 horas mientras se cierran contratos. La mitad de las 1.189 subidas parecidas había devuelto la mitad en unas 4 horas. Con contratos nuevos duraron casi lo mismo.

**Missing datum:**

> SOL · 9 m: sin dato. Faltan velas de 1 minuto entre las 10:02 y las 10:31.

The words «alcista», «bajista», «entrada» and «señal» do not appear, as in the texts the bot already corrected (`app/bot/estructura.py:20`).

## 5. PR plan

| PR | size | what | done when |
|---|---|---|---|
| 1 | S | `app/tendencia.py`: D and E over closed bars, and their turns, copied from `scripts/familias.py` | 0 differences against `/datos/investigacion/trading12/tdivc/tendencia/*.parquet` over 90 days, 9 frames and 3 coins; the cut test of `tests/test_r1.py` passes on it |
| 2 | M | route `/api/tendencia`, its reader and its entry in `tests/contrato_rutas.json` | 27 states equal to PR 1 on the same candles; p95 under 300 ms cold and 20 ms warm; a removed candle gives null with its reason |
| 3 | S | `medido`: file generated from `tablas/F7.tsv` | a test compares every figure with the TSV; editing the file by hand makes it fail |
| 4 | S | bot: new text, and turns only at 4h, 8h and 1d, read from the new route | 14 days in shadow: every notice is a turn of PR 1 and none is missing (7 expected); golden text updated |
| 5 | M | table `tendencia_giro` and exact silences of the liquidation feed | 14 days: every turn recomputed offline is in the table with the same `conocido_ts`; the median of `escrito_at − conocido_ts` is published |
| 6 | S | `/api/divergences` adds one sentence saying that the pattern by slope has not been measured and the one by pivots is noise | the contract changes only by that field |

Order: 1, 2, 3, 4; 5 can go in parallel after 1; 6 at any time. There is no L. New tables carry their rows in K104 and K130. Screens come after PR 4 and only read these contracts.

**Not to do:** no notice, score or vote made of divergences, figures or POC touches; no summary "the frames agree"; no use of these labels to open, close or size a position.

## 6. For the other tasks

`/datos/investigacion/trading12/tdivc/tendencia/<coin>_<frame>.parquet` has one row per closed bar with `conocido_ts`, `cierre`, `E` and `D` (+1, 0, −1, null = no data), 2020-01..2026-12-15. A row can be used from its
`conocido_ts` on, not before. The rows after 2025-07 are «tramo ya usado».

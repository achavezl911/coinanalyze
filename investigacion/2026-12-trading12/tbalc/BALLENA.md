# BALLENA · one definition for the whole product (section D)

Tree inventoried: `1babdb4e`. Plan: `preregistro/D.md` (registered 2026-12-22T14:27:34Z, before any figure). Tables: `D1_CONTRASTES.tsv`,
`D1_NIVELES.tsv`, `D2_TAMANOS.tsv`, `D2_EJEMPLO_1M.tsv`, `D2_VIGENTES.tsv`, `D3_FIJOS.tsv`, `D3_COBERTURA.tsv`.

## Para el dueño (en español, para leer en el teléfono)

**«Ballena» pasa a ser una sola regla: lo que está en el 10 % de arriba del dinero de su clase en los últimos 7 días.** Cada moneda y cada
mercado (futuros o spot) tiene su propio tamaño, se recalcula cada día y solo vale desde que se publica.
- **Orden grande** (alguien que compra o vende a mercado): en BTC futuros, unos 2,4 M USD; en BTC spot, unos 490 mil.
- **Ballena pasiva** (alguien que aguanta con órdenes puestas mientras le venden, el punto verde): en BTC futuros, unos 40 M USD netos en 5 minutos;
  en spot, unos 19 M. Sale menos de una vez al día.
- Su ejemplo de 1 M en 100 USD no es raro: en BTC futuros pasa entre 21 y 33 veces al día. Por eso no sirve para marcar una ballena.
- Es el tamaño de una orden o de una zona, no el nombre de nadie: los datos son anónimos.

Tamaños del 12 de noviembre de 2026, con tres bolsas; en producción son nueve, así que el número saldrá algo distinto.

## 1 · The definition

| | «orden grande» (aggressive) | «ballena pasiva» (absorption, the green dot) |
|---|---|---|
| Unit | order M: same venue, coin, aggressor side and millisecond, summed (T41, kept) | closed 5-minute window, all venues of the market type summed |
| Quantity | its USD | \|buys − sells\| at market, only when price did **not** follow them |
| Rule | USD ≥ **U** | USD ≥ **Q** |
| Threshold | size above which lies the top **10 %** of the USD of all M orders | size above which lies the top **10 %** of the USD absorbed |
| Scope | one per coin × {perp, spot} | one per coin × {perp, spot} |
| Window and cadence | 7 closed UTC days, recomputed **every day** | same |
| Validity | from the instant it is **published** (01:15Z at the latest), never backdated | same |
| Zone | — | [low, high] of the window |
| Second tone | «muy grande» = top 2 % (unchanged) | none |

Same law for both, so «whale» means the same thing everywhere: *the top tenth of the money of its kind in the last seven days*.

## 2 · Why this rule: the daily exact cut beats the weekly ladder now in production

Loss L = |ln(captured share / 10 %)| per day; negative = better. Pre-registered family of 10 contrasts per sample, Holm 5 %, 30-day blocks,
10,000 replicas. n = coin-days (three coins move together: read the blocks, not the n).

| Contrast | Type | Fit 2020-01..2023-12: ΔL [95 % CI] · n / blocks | Selection 2024-01..2025-06 | Holm fit / sel. |
|---|---|---|---|---|
| V0 today's fixed 1 M/400k/150k − weekly | perp | +0.958 [+0.626, +1.339] · 4,095 / 49 | +0.626 [+0.569, +0.682] · 1,641 / 19 | 0.001 / 0.001 |
| | spot | +2.222 [+1.758, +2.735] · 4,123 / 49 | +0.532 [+0.450, +0.614] · 1,641 / 19 | 0.001 / 0.001 |
| V2 daily, same ladder − weekly | perp | −0.022 [−0.033, −0.012] | −0.008 [−0.018, +0.000] | 0.001 / **0.229** |
| | spot | −0.021 [−0.028, −0.015] | −0.017 [−0.025, −0.010] | 0.001 / 0.001 |
| **V3 daily, 7 days, exact cut − weekly** | perp | **−0.106 [−0.123, −0.090]** | **−0.076 [−0.092, −0.061]** | 0.001 / 0.001 |
| | spot | **−0.050 [−0.060, −0.040]** | **−0.053 [−0.064, −0.043]** | 0.001 / 0.001 |
| V4 daily, 28 days, exact cut − weekly | perp | −0.070 [−0.089, −0.049] | −0.063 [−0.079, −0.047] | 0.001 / 0.001 |
| | spot | −0.018 [−0.033, −0.002] | −0.041 [−0.057, −0.025] | **0.073** / 0.001 |
| V5 = V3 × volatility factor − V3 | perp | −0.002 [−0.004, +0.000] | +0.001 [−0.002, +0.003] | 0.220 / 1 |
| | spot | −0.000 [−0.002, +0.001] | +0.000 [−0.002, +0.002] | 0.691 / 1 |

**Adopted: V3**, the simplest rule that passes in both samples and both types. Spent stretch 2025-07..2026-11 («tramo ya usado», looked at once, V3
only): −0.069 [−0.083, −0.053] perp, −0.044 [−0.060, −0.029] spot. Class: calibration of a DESCRIPTOR. It says how big, never where price goes.

- **Regime.** With V3 the captured share stays between 9.3 % and 10.4 % in the calm, normal and moved terciles of forecast volatility, in the three
  coins, both types and the three stretches (54 cells, `D1_NIVELES.tsv`). The seven-day window already carries the regime; a separate volatility knob
  (V5) buys nothing and is not added.
- **Ladder bias.** The production rule takes the *highest* half-log2 step whose tail reaches 10 %, so it always over-captures: 11.5–12.7 %.
- **The number of whales still follows the day.** BTC perp, selection: 29 per hour in calm days, 44 in moved ones. That is a fact, not a defect.

**The passive threshold behaves alike across coins, years and regimes** (2021–2026): 0.5–1.3 dots per day in every coin and type, except SOL
perp in 2021 (2.7). BTC perp 0.54–0.74 a day; zone 142–310 USD wide (31–65 bp). Q is 22–39 times U in BTC perp: a passive whale is not one order,
it is what a price zone swallows from many.

**The owner's example (1 M in 100 USD) is ordinary, not a whale.** BTC, 5-minute windows that absorbed ≥ 1 M net inside ≤ 100 USD:

| | 2023 | 2024 | 2025, half «tramo ya usado» | 2026 to 11-12, «tramo ya usado» |
|---|---|---|---|---|
| perp, per day | 33.0 | 24.2 | 20.9 | 31.2 |
| spot, per day | 9.3 | 9.2 | 10.7 | 11.5 |

## 3 · Two things to fix in the rule that already runs in production

1. **It is backdated.** `recalcula_umbrales` writes `desde` = Monday 00:00Z (`app/orderflow.py:1783`, `:1833-1840`) although Sunday's histogram only
   exists after Sunday closes and the hourly lap runs (≥ 00:11Z, `app/config.py:170`, `:310`); after a late start the gap is hours. Every reader judges an
   order with `umbral_vigente(…, order time)` (`sql/schema.sql:3580`), so an order of Monday 00:05Z is judged with a value nobody had. Fix:
   `desde` = publication instant, plus a `publicado` column so old backdated rows can be told apart.
2. **It hardly ever has its seven days.** It asks for 7 of 7 days with all nine venues ≥ 99 % covered (`app/orderflow.py:319-327`,
   `app/config.py:297`). In our own coverage from 2026-11-18 to 12-14 (27 days, every minute still kept) only **1 of 3** full weeks qualified and **3 of 21** days had
   seven good days behind them; otherwise the lap returns `pocos_dias` and keeps the old value, today still the 6-hour start-up one unless a good week came.
   Asking for «7 good days among the last 14» with ≥ 90 % per venue gives **19 of 21**. The screen must show how many days and which venues went in.

## 4 · Inventory: every place that calls something «whale», «large» or «grande»

Unit: S = one execution; M = order (1 ms). «Per day» and «% vol.»: public tape, three venues, 2024-01..2025-06, counted as M orders (`D3_FIJOS.tsv`), so S counts are lower.

| # | What | Threshold today | Where it is set → computed → stored | Who shows or uses it | Verdict |
|---|---|---|---|---|---|
| 1 | «Whale» spot | S ≥ 5 M / 1 M / 200k (BTC/ETH/SOL), spot only | `app/config.py:26`, `:33-46`, `:163` → `app/ws_collector.py:41`, `:103`, `:133` → `spot_trades_agg.inst_*_usd` (`sql/schema.sql:306-307`, `:335-336`) | `/api/whale/delta` (`app/rutas/series.py:1275`, note `:1224-1268`); `app/rutas/operacion.py:398`; `app/metrics.py:18`, `:99`, `:679-681`, `:724-725` with **weight 30 of 100** in the regime score (`:126`, `:232-234`); `metrics_snapshot.whale_*` (`sql/schema.sql:1180-1181`); `app/ai_context.py:199-200`; `app/rango.py:38-44`, `:82`, `:233-238`; `static/index.html:468-473`; `static/js/05-mercado-y-precio.js:410-448`; `static/js/07-decision-y-ciclos.js:419`; `static/manual.html:51-60` | **Replace.** 15× U in BTC (0.2 % vol.), 1.4× U in SOL (7.7 %): the same word means different things per coin |
| 2 | «Large trade» futures | S ≥ 1 M / 400k / 150k | `app/config.py:27`, `:166` → `app/scalp_collector.py:69`, `:142-147`, `:172`, `:179` → `futures_trades_*.large_*_usd` (`sql/schema.sql:363-364`, `:381-382`) | `app/rutas/operacion.py:409` (`large_delta_5s`) | **Replace.** 0.30–0.44× U: 20–27 % of the volume is «large» |
| 3 | «Grandes» of the order flow | S ≥ 1 M / 400k / 150k, **same number in spot** | `config/orderflow.json:3` → `app/orderflow.py:566-569`, `:798-800` → `orderflow_grande` (`sql/schema.sql:3324`) → `orderflow_minuto.*_grande*` (`app/orderflow.py:178-195`); refill `scripts/orderflow_repone.py:666` | `/api/orderflow/grandes` (`app/rutas/orderflow.py:80`, `app/orderflow_lectura.py:505-519`); circles in `static/flujo/flujo-indicadores.js:36`, `:461-523`; `app/flujo_neto.py:23-24`, `:73-80`; bot notices #5 | **Replace the reading, keep the table** (its key is the execution id) |
| 4 | «Orden grande / muy grande» (T41) | M ≥ U weekly, top 10 % / 2 % | `app/orderflow.py:274`, `:291`, `:1653-1663`, `:1772-1841` → `orderflow_umbral` (`sql/schema.sql:3551`, start-up values `:3568-3577`) → `orderflow_orden` (`:3473`) | `/api/orderflow/grandes-ahora`, `-zona`, `-spot`, `-capa` (`app/rutas/orderflow.py:202`, `:207`, `:227`, `:234`; `app/orderflow_lectura.py:1219-1725`); `static/terminal/terminal-og.js`, `terminal-capa.js` | **This is the base.** Change cadence, cut and validity (section 3) |
| 5 | Bot notices GRA and CONT | sum of #3 in 1 minute and one side ≥ p99.9 of 10 days | `app/bot/seguimiento.py:40-41`, `:102-117`, `:228-238`, `:298-314` | the owner's phone (GRA); log only (CONT) | **Keep the rarity rule**, feed it with M ≥ U. Say «minuto cargado de órdenes grandes», not whale |
| 6 | Capture floor | 250k / 100k / 37.5k perp; 32k / 23k / 11k spot; or U/4 if lower | `app/orderflow.py:203-204`, `:1629-1633` | storage only | **Keep.** Not a definition |
| 7 | «Órdenes grandes» in the anatomy | S ≥ 100k and ≥ 1 M, all coins, perp and spot | `app/anatomia.py:50-51`, `:60-61`, `:101-104` | shadow candidates `app/bot/sombra.py:43`, `:59` | **Keep, rename** to «≥100k» and «≥1M»: frozen study variables; changing them voids the running shadow test. 100k is 64 % of BTC perp volume |
| 8 | **Absorption notice ABS** | \|5-min delta\| ≥ p95 of 30 days and price ≤ 0.1 ATR in its favour | `app/bot/seguimiento.py:48-49`, `:341-348` | log only | **The green dot in spot is this one** (84–88 % of the dots); in futures only 40–42 % (`INFORME.md`, A). Re-base on Q, one rule for both; keep it log-only |
| 9 | Absorption, 3 m to 4 h | \|delta\|/volume ≥ p75 of its window | `app/scalp_logic.py:190-206`, `:711`, `:5693`; route `app/rutas/scalp.py:214` | DECIDE (weight 20, `app/scalp_logic.py:738`; `app/signal_attribution.py:39`), checklist `app/setups.py:493-500`, table at `static/index.html:459-460` | **Keep apart, never call it whale**: it is a ratio, with no size |
| 10 | Absorption by visit | effort ÷ displacement ≥ 1.7 / 3.4 | `app/zones.py:68-69`, `:176` | zone analysis | **Keep apart**, same reason |
| 11 | Large in the ladder | ≥ 3 × mean of the visible rows | `static/libro/libro-calculo.js:425`, `:450`; `libro-escalera.js:466` | bold row | **Keep, rename** «fila destacada»: resting, not executed, and depends on the zoom |
| 12 | Wall | price of the biggest level among the levels received | `app/scalp_collector.py:402-403` | `app/ai_context.py:678`, `app/scalp_logic.py:881-882` | **Keep.** Position, not size |
| 13 | Positions of large accounts | top 20 % of users by margin, defined by the exchange | `app/ratio_posiciones.py:1-6`, `ratio_posiciones_grandes` | captured, no screen | **Keep**: the only one about accounts. Always name the source |
| 14 | Footprint cell size, liquidation ≥ 10k | the user's filter; fixed 10,000 USD | `static/flujo/flujo-calculo.js:252-255`, `static/flujo.html:78`; tape filter `static/flujo/flujo-cinta.js:110`, `:128`; `static/flujo/flujo-liq.js:11` | visual filters | **Keep.** Not whales. 10k ignores the coin: scale it when T48 is built |
| 15 | «Institucional», «ballenas compran» | words | `static/manual.html:51-57`, `:145`; `app/rutas/series.py:1224-1268`; `app/rango.py:38-44`; `app/interpretation.py:135`; columns `inst_*` | texts | **Remove the attribution**: size does not identify anybody. `app/external_macro.py:470-472` talks about ETFs and stays |
| 16 | «Fuerte» in the spot table | none: `SIN CALIBRAR` with its n of days | `app/orderflow_lectura.py:1551` | spot table | **Leave it uncalibrated** |
| 17 | «Evento grande» of liquidation | 250k / 100k / 50k | `scripts/anatomia_comun.py:105`, `:228`; `scripts/anatomia_extrae.py:257` | anatomy study only, no screen | **Keep, rename** «liquidación ≥250k»: a frozen study variable, forced orders and not whales |

The brief mentions a 500k footprint and «1 % of the delta» in the spot table: **neither is in this tree**. They lived in mock-ups (T41 A5); nothing to change.

## 5 · What changes and in what order

| PR | Size | What | Done when |
|---|---|---|---|
| D-1 | M | `orderflow_umbral`: daily, exact cut, `desde` = publication, `publicado`, 7 good days of 14, venues that entered; the ladder stays only for the histogram | On 14 days of tape, captured share per coin and type averages 9–11 %; a test plants an order between midnight and publication and it is judged with the **old** U |
| D-2 | S | Level `absorcion` (Q) in the same table, computed from `orderflow_minuto` and closed candles | Q equals `scripts/puntos.py` to the dollar on the same 7 days; recomputed with the data cut at 20 instants, nothing earlier changes |
| D-3 | M | #3 and #2 read M ≥ U from `orderflow_orden`; the config number stops being a definition and becomes a capture floor | No route or notice compares against 1 M / 400k / 150k (grep in CI) |
| D-4 | M | #1: spot «whale» becomes net M ≥ U spot; the regime component **abstains** until its effect is measured; `whale_threshold_usd` retired | `whale_intensity` is null, never 0, with no data; `K59` keeps passing; the version of the score goes up |
| D-5 | S | Texts and names: #5, #7, #11, #15, manual section 4 | No «ballena» or «institucional» next to a size without «estimado»; the manual quotes the definition of section 1 |

D-1 changes what is stored from now on, so it goes first. None touches past rows.

## 6 · Limits

- The tape has three venues; production has nine. U and Q must be recomputed with production data; the *rule* is what is transferred, not the numbers.
- Bybit perp from 2021-12-07 to 2022-12-20 has whole-second stamps: no M orders, that venue is absent from U (not zero) in those months.
- Two different orders in the same millisecond merge into one. Not measured (T41 said the same).
- The 10 % and the 5 minutes were fixed beforehand, not optimised. No other values were tried.

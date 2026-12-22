# Design · size and tails (T53), funding by venue (T57), «what changed» (T52), trade log (T51)

Only routes, tables, captures and data contracts. No screens, no orders, no buy or sell verdict. Nothing goes to production or to the bot before the 72 h data gate passes.
Line numbers are those of this branch. Rules for every route: each number carries `fuente`, `hora`, `n` and `clase`; a missing datum is `null` plus a `motivo`, never 0; a figure that did not
hold in the last reading is not served.

## 1. What should start NOW (what is not stored is lost)

| # | capture | why it cannot wait | rows per day | size per day |
|---|---|---|---|---|
| 1 | **Context at the entry of each real trade** (`operacion_contexto`, §5) | 1-min candles live 14 days (`app/config.py:282`) and raw position readings 90 days (`bot_crudo`, `sql/schema.sql:4051`): after that the context cannot be rebuilt | one per trade | about 2 KB each |
| 2 | **Context every 5 min, 3 coins** (`contexto_5m`): what the trades are compared with at the same hour | same reason; without it real trades have no control | 864 | 0.35 MB |
| 3 | **Funding paid, by venue** (`funding_pago`): Binance, Bybit, OKX, with its real interval | production stores only the Binance series. Binance and Bybit can be downloaded later; as far as I know OKX publishes only the last months (to be checked by the implementer: no web here) | 27 or more | 3 KB |
| 4 | **OKX predicted funding, once a minute**, in `derivados_vivo` | there is no other source for the past | 4,320 | 0.5 MB |
| 5 | Notices of §4, with the time at which they were given | to check that live = recomputed | about 20 | 12 KB |

Quarterly contracts are already captured once a minute (`app/derivados.py:459-590`) and archived (`tools/archivo/archiva.sh:53`). Retention in the database is 90 days (`app/config.py:316`): the first rows are
deleted from about 2027-03-22, so the archive has to be checked before that date. Sizes are estimates (rows × 400 to 600 bytes with indexes), not measurements.

## 2. T53 · size calculator and tail panel

**Reuse.** `app/bot/calc.py:45` (`calcula`) and `:39` (`perdida_al_stop`), with the isolated margin and liquidation of `:31`. `/api/volatility` (`app/rutas/contexto.py:321`) stays as it is: it describes the past; this one forecasts.

**Table `volatilidad_dia`** (coin, day, realised variance from 5-min candles, forecast `sigma_d`, tercile, coefficients, model version): 3 rows a day. It must be SEEDED with 2 years of public history, because the
model needs 365 days and production keeps 14 days of 1-min candles. Retention: none.

**Frozen file `colas.json`**: the past moves divided by their sigma (fit sample), by coin and horizon, 500 quantiles each (about 60 KB). It changes only with a new version and a new reading.

`GET /api/colas?symbol=BTC` →
`{symbol, hora, sigma_d_pct, tercil, tercil_desde, horizontes: [{h: "1h", x_pct: 1.0, prob, n, clase, calibrada: true|false, visto_ultima_lectura}], maximo: [{minutos, p50_pct, p95_pct, p99_pct, n}], fuente}`
- Models: 1 h and 4 h with the hour-of-day profile; 1 d without. `calibrada` comes from `CONFIRMA_usado_sesgo.tsv`: today false for medium at 1 h, medium and fast at 4 h, fast at 1 d; and for any
  probability above 70 %.
- NOT served: the frequency table by tercile. It failed in selection.

`GET /api/calculadora?symbol&entrada&stop&riesgo&horas` → the output of `scripts/calculadora.py`: size, distance in sigmas at 1, 4 and 24 h, and the loss split into price, fees, spread and slippage, funding.
If there is no forecast, the sigmas are `null` with their reason and the rest is still served. It does not propose a size other than the one the risk gives (T46 rejected).

`GET /api/excursion?symbol&lado&horas` → p50, p80, p95 and p99 of the move against, at the age of the trade, in today's tercile (`T53_Q4.tsv`), with n.

Texts (Spanish, as the owner reads them):
- «Con la volatilidad de hoy, 21 de cada 100 veces BTC se mueve más de un 1 % en una hora, hacia arriba o hacia abajo. Es una frecuencia, no un aviso de dirección.»
- «Tu stop está a 0,7 sigmas del día. Si salta pierdes 5,00 USD: 4,58 de precio, 0,34 de comisión, 0,05 de roce y 0,03 de funding. El roce es supuesto.»
- «Vas dos sigmas en contra en 24 horas. En mercado tranquilo le pasó a 13 de cada 100 entradas simuladas; en movido, a 7. No dice si va a volver.»

Do not write anywhere: «stop detrás de zona es más seguro» (Q1a) or «SOL sufre menos cascadas» (Q2a, it did not hold).

Live cost (`X_tiempo.tsv`, one core of the test server): 0.03 s per coin once a day for the forecast; 2 microseconds per probability.

## 3. T57 · funding, basis and carry

**What is wrong today.** `app/carry.py:35` fixes three payments a day. It is right today for the three coins, but it was wrong for SOL in 2022, when 9 % of Binance payments and 33 % of Bybit's came at another interval. The
interval must come from the payments. `matriz_de_carry` (`app/carry.py:100`) uses the daily average of Binance only.

**Table `funding_pago`** (venue, symbol, ts of the payment, rate, real interval in hours or NULL, received): append only, key (venue, symbol, ts). Sources: the public history of each venue, every 8 h, asking again for the last
3 days. A gap goes to `data_gap` (`app/datos/data_gap.py`), not to 0.

`GET /api/funding/bolsas?symbol=BTC` →
`{symbol, bolsas: [{venue, ultimo_pago_8h_pct, hora, intervalo_h, previsto_8h_pct, previsto_hora, falta_min, media_3d_8h_pct, percentil_90d, n, clase}], diferencia_8h_pct, signo_distinto, sin_dato: ["okx"]}`
- It reuses `derivados_vivo` for the predicted rate (`app/derivados_lectura.py:42`). With two venues it gives no «average of the market».

`GET /api/carry/bolsas?symbol&dias=7` → for each venue `{cobrado_pct, coste_pb: 33, neto_pb, capital: "1,33 x", anual_sobre_capital_pct, regla_activa, n, n_ef, clase: "SIN CALIBRAR"}`. The present `/api/carry/matriz`
(`app/rutas/contexto.py:93`) is kept; its yearly figure changes to the real interval.

`GET /api/base/trimestrales?symbol` → `{contratos: [{venue, symbol, vence, dias, base_pct, base_anual_pct, oi_base, hora}], funding_anual_pct, desde, n_dias, clase}`, from `derivados_vivo`. It says «desde <fecha>» and
`SIN CALIBRAR` until there are 30 separate weeks (about 2027-07-20).

Texts:
- «Funding de BTC: Binance 0,010 % y Bybit 0,008 % por 8 horas. OKX: sin dato. Las dos bolsas marcan signo distinto 1 de cada 5 veces: no saques el signo de una sola.»
- «Cubrir un corto con spot cuesta 0,33 % entre entrada y salida. Con este funding tardarías N días en pagarlo, si no cambia. Con pocos casos medidos: sin calibrar.»
- «El funding previsto cambia hasta el pago: a 7 horas falla casi como repetir el último.»

Live cost: nil (one query of the last rows per venue).

## 4. T52 · «what changed»

**Reuse, do not duplicate.** The bot already sends three changes: structure turn, large liquidations and passive flow (`app/bot/estructura.py:157`, `:170`, `:193`), with their silence in `_libre` (`:247`). Bursts come from
`app/rafagas.py:69-117` with the thresholds of `app/bot/centinela.py:20`. The trend rule is `app/scalp_logic.py:941` and passive flow `:6167`. The whale threshold is the weekly p99.9 (`umbral_de`, `app/orderflow.py:1653`).

**Hysteresis.** A state changes only if the new value repeats (2 closed candles in a trend, 2 hours in who pushes). Where there is a threshold, the line to leave is not the line to enter (jumps: 4 deviations to
fire, under 2 and 4 h to re-arm; funding sign: beyond ±0.001 %). The exact values are in `preregistro/T52.md` and in
`scripts/cambios.py`. A silent source is not a change: the state becomes «sin dato» and the next good value does not trigger a notice.

**Table `cambio`** (append only): `id, conocido_en` (when it could be known), `escrito_en, symbol, clase, de, a, lado, fuente, n, caso jsonb, version, UNIQUE (symbol, clase, conocido_en, version)`. About 20 rows a day. No deletes: 4 MB a year.

`GET /api/cambios?symbol&desde&clases` → `{cambios: [{hora, symbol, clase, de, a, lado, fuente, n, clase_medida, texto, contradice: [id]}], sin_mirar: [{clase, desde, motivo}]}`

| kind | per week and coin | what it was measured to do | text |
|---|---|---|---|
| 1 h trend | 6 | nothing | «BTC pasa a máximos y mínimos más bajos en velas de 1 hora. Describe lo que ya pasó: medido, no adelanta hacia dónde va.» |
| 4 h, 1 d trend | 1.5 and 0.3 | nothing | same, with its frame |
| whale | 1.4 to 1.8 | larger moves in fit, not proved in selection | «Órdenes grandes compran más de lo habitual en la última hora. No se sabe quién es ni si sigue. Dirección: no demostrada.» |
| open interest jump | 2 | same | «Los contratos abiertos suben de golpe un N % en BTC (contados en monedas). Entra gente nueva, no se sabe de qué lado.» |
| passive 1 h, 4 h | 3 to 5, and 0.3 | nothing | «Ventas agresivas absorbidas y spot comprando, en 1 hora. Entrar largo con este aviso en un rango perdió 0,24 % por operación en la simulación.» |
| passive 8 h | 0.1 | too few cases | same, with «sin calibrar» |
| divergence 1 h, 4 h | 5 and 1 | nothing that repeats | «Divergencia bajista de 1 hora: máximo más alto con menos compra agresiva. Sale a menudo contra la tendencia de 1 hora; no elige por ti.» |
| who pushes | 6 to 7 | nothing | «Ahora empuja spot (antes, futuros). Este cambio dura unas 16 horas de mediana.» |
| volatility regime | 1.5 to 2 | nothing | «El mercado pasa de tranquilo a medio. Cambia cuánto se mueve, no hacia dónde.» |
| enters, leaves a range | 4 | less movement after entering, in selection | «BTC entra en rango entre A y B.» / «BTC sale del rango por arriba. Medido, salir no adelanta que siga.» |
| funding sign, funding extreme | 2 to 4, and 0.5 | nothing | «El funding de Binance pasa a negativo: pagan los cortos. Medido, no dice qué hará el precio.» |
| data gap | 1.3 per venue | fact | «Sin datos de Deribit desde las 09:00. Lo que dependa de esa bolsa sale como sin dato, no como cero.» |

Out: the 1-min burst (8 to 17 per week). It stays where it is today, in the sentinel of open positions; it does not enter this feed.
Cap: 3 notices per hour and coin. What does not fit goes in one line with its count («y 4 cambios más»), never hidden.
**Contradictions.** Two notices of opposite sides within 60 min: the second one carries `contradice` and the text «Hay otro aviso en contra a las HH:MM. Se enseñan los dos.» No score, no majority. Expected: 10 a month and coin.

Live cost: 1.5 s of CPU per coin to recompute trends, divergences, passive flow, bursts, open interest and who pushes over 120 days (measured). The longest window they need is 30 days: about 0.4 s per coin and
minute (scaled, not measured). Funding kinds are computed only at payments.

## 5. T51 · trade log

**What there is, and what is missing.**
- `bot_operacion` (`sql/schema.sql:3987`) has the columns `abierta` and `lado`, but the bot does not fill them: `app/bot/servicio.py:1204` writes order, symbol, size, prices, result, leverage and closing time.
- The opening time is inside the position identifier (`app/bot/bybit.py:200`, `aperturas`) and the result by life in `bot_evaluacion` (rows `cierre`). That is what `scripts/sql/operaciones.sql` uses.
- `app/bot/historial.py` downloads the real account history to a private file and does not analyse it. `app/diario/marcador.py:51` (`contra_rejilla`) already compares simulated entries with a control grid: same idea, reuse it.
- `app/entradas/foto.py:59` (`horas_de_insumos`) already stores the hour of each input next to its value. Use that contract for the context.

**Table `operacion_contexto`** (private, append only, one row per position life): `posicion` (primary key), `symbol, lado, abierta, registrada_en, version`, and `contexto jsonb` with, for each field, `{valor, hora, fuente, estado}`.
Fields: 4 h and 1 d trend, volatility tercile and `sigma_d`, distance to stop and target in sigmas, session, live range, who pushes, funding by venue and minutes to the payment, live notices of the last 24 h, zones at entry.
**Table `operacion_cierre`** (private): `posicion, cerrada, neto_pb, r, mae_sigmas, mfe_sigmas, duracion_min, motivo, minutos_sin_dato`, computed at the close, while the 1-min candles exist.

**«Sin dato» (T51-Q3).** Each field has `estado`: `ok`, `viejo` (with its age), `sin_dato` (with the reason) or `sin_calcular`. Limits: price and tape 2 min; open interest and funding 10 min; order flow and book, every venue with 30 s or
more in the last closed minute. The analytics leaves out of each cut the trades whose field is not `ok` and says how many («3 de 40 sin dato»). A trade with a missing field never counts for or against the signal. The final order-flow
minute is written 70 s after it closes: at entry, use the last FINAL minute and say its hour.

**Routes** (private: token, `no-store`, like `/api/posicion`, `app/rutas/operacion.py:282`): `GET /api/registro` (list with context), `GET /api/registro/analitica?corte=tendencia` →
`{corte, celdas: [{celda, n, sin_dato, ganan, neto_pb, li, ls, mae_sigmas, mfe_sigmas, horas, clase}], control: {fuente: "contexto_5m, mismas horas"}, faltan_para_25_pb}`.
- `clase` is `SIN CALIBRAR` under 30 trades. `faltan_para_25_pb` comes from the spread of the owner's own trades; on the grid it is 960 to 1,700 per cell.
- Text: «Con tendencia a favor llevas 12 operaciones: ganan 7. Son pocas para saber si es por la tendencia; harían falta unas 1.000 en cada lado.»

Privacy: the repository and the reports carry aggregates of 5 or more trades. No row leaves production.
Live cost: the context is one read of tables that already exist, once per trade and every 5 min per coin.

## 6. PR plan

| PR | size | what | done when |
|---|---|---|---|
| R1 | S | the bot fills `abierta` and `lado` in `bot_operacion` for new rows, from the position identifier; NULL when the life is ambiguous | on a scratch database with the bot simulator, 100 % of non-ambiguous closes have both columns, equal to the truth of the simulator, and no old row changes |
| R2 | M | `contexto_5m` and `operacion_contexto`, with states | 3 coins × 288 rows on a full day; stopping one venue turns its fields to `sin_dato` within 2 min; context cut at T equals the one stored at T for 20 random T |
| F1 | M | `funding_pago` for Binance, Bybit and OKX, and OKX predicted rate | 7 days in a row with every expected payment and its real interval; the Binance and Bybit rows equal to their public history; no 0 where there is no payment |
| V1 | M | `volatilidad_dia`, seed, frozen `colas.json`, `/api/colas`, `/api/excursion` | the forecast of 30 past days equals `sigma_m1` of this folder to 1e-9; the probabilities equal the ones of `t53.py` in 1,000 cases; `calibrada` follows the last reading |
| V2 | S | `/api/calculadora` over `app/bot/calc.py` | with spread, slippage and funding at 0 it equals `perdida_al_stop` in 1,000 random plans; without forecast it answers with `null` and its reason |
| F2 | S | real interval in `/api/carry/matriz`; `/api/funding/bolsas`; `/api/carry/bolsas` | SOL in November 2022 (test data with a changed interval) gives the right yearly figure; OKX shows «sin dato» until F1 has rows |
| C1 | L | table `cambio`, the kinds of §4, `/api/cambios` | replaying 30 days minute by minute gives the same notices as computing them at once; each kind ≤ 10 per week and coin; no notice before its candle closes |
| C2 | S | contradictions and the cap | in the same replay, every opposite pair within 60 min is marked, and never more than 3 notices per hour and coin |
| R3 | M | `operacion_cierre` and `/api/registro/analitica` | on invented trades, each cell equals the SQL of this folder; under 30 trades the class is always `SIN CALIBRAR`; a trade with `sin_dato` is in no cell of that cut |
| F3 | S | `/api/base/trimestrales` | the basis of one contract equals (mark - index) / index by hand; it changes contract by itself after the first expiry |

Order: **R1, R2 and F1 first** (they stop losing data), then V1, V2, F2, C1, C2, R3, F3. V1 before C1, because the volatility regime and the ranges use `sigma_d`; C1 before R3, because the log stores live notices.
New tables need their owner and retention declared in the harness (`harness/checks/K130-el-dueno-de-cada-tabla.sh`, `K115-archivo.py`).

## 7. Decisions for the owner

1. «¿Guardo desde ya el contexto de cada operación tuya al entrar (solo en producción, nunca en el repositorio)?» What is not stored from today cannot be rebuilt.
2. «¿Capturo el funding de OKX?» Without it, the third venue will always be «sin dato».
3. «Los avisos de cambio, ¿todos por mensaje o solo en el tablero?» None has shown direction. My proposal: on the dashboard, and by message only the ones the bot already sends today.

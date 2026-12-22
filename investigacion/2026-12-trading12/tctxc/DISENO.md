# Design: event line and notice, seasonality by hour, correlation panel
Only routes, tables and data contracts; screens come last. Paths and lines are those of `1babdb4e`.
Rules for all of it: every figure carries its source, its hour and its n; a missing value is `null` with a `motivo` and is shown as «sin dato», never 0; no text says where the price will go, because nothing measured here says it. The JSON blocks show the format; their live values are invented.

## 0. What is worth building
| Piece | Worth it | Reason (INFORME.md) |
|---|---|---|
| Event line plus expected size of the move | Yes, first | The clearest effect of the study: x3 to x4 in the first minutes, with a known duration |
| Notice 60 min before and reading 15 min after | Yes, as information | The stop is touched 3.7 times more often around CPI; direction is a coin toss |
| Seasonality by hour and day: volume, volatility | Yes, small | The profile repeats every year |
| Net flow by hour or day | No | Not stable (6 of 6 cells) |
| Correlation panel, 30 days, with n | Yes | 30 days beats the whole history |
| Same-day Nasdaq and dollar next to it | Yes, as context | +0.50 and -0.21; no next-day value. The dollar changes sign in 6 % of the 60-day windows, the Nasdaq never |
| Notice «BTC moved, ETH has not» | No | The gap closes as often the other way |
| Notice «BTC falls through futures, leave ETH» | No | Half of the fall is done within 1 to 3 s |
| Any entry filter from this study | No | 0 CANDIDATA |

## 1. Events
### 1.1 Reuse
- Calendar: `macro_event` (`sql/schema.sql:1445`), filled by `refresh_external_macro` (`app/external_macro.py:657`), kept 800 days (`app/config.py:217`).
- Risk text already served: `event_risk` (`app/external_macro.py:579`) in `/api/external-macro` (`app/rutas/contexto.py:350`).
- The entry engine reads the same table by importance (`app/entradas/insumos.py:94`, `app/entradas/motor.py:811`).
- Notices: send, state and no-repeat of the bot (`app/bot/servicio.py:1770` to `1816`), with the modes `apagado`, `sombra` and `enviar` of `app/bot/estructura.py`.

### 1.2 Defects to fix first (they put false lines on a chart)
1. A Fed "notation vote" is stored as a decision: `parse_fomc_calendar` takes the last number of the date cell (`app/external_macro.py:218`). It comes back at every refresh, so deleting the row is not enough.
2. "Apr/May" and "Jan/Feb" are not in `MONTHS` (`app/external_macro.py:66`), so those meetings are dropped without a warning (`:219`).
3. Rows that the source withdraws stay for ever. An open branch (LR1-R) already handles future rows; the past ones (`bls-nfp-202503201400`, `bls-nfp-202604281400`, `fomc-20250822`) need one cleaning with its own record.
4. JOLTS has the same importance (3) as CPI (`app/external_macro.py:178`), yet its effect is not measurable. The entry engine sends to shadow any candidate with an event of importance 3 in the next 240 min (`config/entradas/reglamento.json:288`), so JOLTS does that too. Moving it to 2 ends it. **Decision for the owner**: it changes when the engine enters.
5. `event_risk` calls 24 to 72 h before an event «elevado» (`app/external_macro.py:500`). Nothing unusual was measured before events, nor more than 4 h after. The text can stay as a reminder, but it should not claim more volatility.
6. For information: that 240 min window only looks forward (`app/entradas/motor.py:811`). A candidate born 10 min after a CPI is not marked, although the extra volatility lasts about 1 h (NFP), 2 h (CPI) and 4 h (Fed). Whether entries born then do worse was not measured here.

### 1.3 Route `GET /api/eventos?symbol=&desde=&hasta=`
```json
{"symbol": "BTC", "corte": "2027-01-13T13:46:00Z", "calendario_hasta": {"BLS": "2027-12-10", "FOMC": "2027-12-08"},
 "eventos": [{"clave": "bls-cpi-202701131330", "tipo": "CPI", "hora": "2027-01-13T13:30:00Z", "fuente": "BLS",
   "leido": "2027-01-13T12:10:00Z",
   "referencia": {"conocida_en": "2027-01-13T12:30:00Z", "n": 66, "mov60_mediana_pb": 65, "control60_mediana_pb": 29,
                  "control_n": 16, "duracion_min": 120, "clase": "DESCRIPTOR*"},
   "reaccion": {"conocida_en": "2027-01-13T13:45:00Z", "mov15_pb": -41, "vol_x_control": 3.1, "volumen_x_control": 6.2,
                "cambio_oi_pct": null, "motivo": "el OI de 13:45 se conoce a las 13:50"},
   "ruptura": {"conocida_en": null, "lado": null}}]}
```
`referencia` uses only earlier events of the same type, `reaccion` exists from minute 15, `ruptura` from the close of the minute that breaks, and «fue trampa» 240 min later. All of them are the output of `lectura_evento` (`scripts/eventos_lib.py`), whose cut test is in `tests/test_corte.py`. New module `app/eventos.py`; `app/scalp_logic.py` is not touched.

Table `evento_lectura(event_key, event_at, symbol, medida, conocida_en, valor, n, PRIMARY KEY (event_key, event_at, symbol, medida))`: about 45 events x 3 assets x 8 measures = 1,100 rows a year, under 0.5 MB.

Cost: one event reading with its reference takes 9 ms of calculation on the 7-year grid of this study. In production the 16 control windows read about 2,000 rows of `ohlcv` 1 min by primary key, but that interval only lives 14 days (`app/config.py:282`), so controls older than that come from 5-minute candles (kept 1,500 days, `app/config.py:283`) or from `evento_lectura`. Database time is not measured.

### 1.4 Notices (off, then in shadow for 4 weeks, then the owner decides)
60 minutes before CPI, NFP or the Fed:
> En 60 min sale el IPC de EE. UU. (08:30 de Nueva York). En los 66 medidos entre 2020 y mediados de 2025, BTC se movió unos 0,65 % en la hora siguiente; un día normal a esa hora, 0,29 %. Subió la mitad de las veces: esto no dice hacia dónde. Hoy puede ser distinto.

With an open position and a stop, one more line:
> Si aguantas, el stop se toca más de lo normal: 12 de cada 100 veces en las dos horas de alrededor, contra 3 de cada 100. El objetivo se toca más en la misma medida.

15 minutes after:
> IPC, primeros 15 min: BTC −0,41 %, con 3 veces la agitación normal de esa hora. Lo habitual es que se calme en unas 2 horas. No hay ventaja medida en seguir este primer movimiento ni en ir en contra.

At most 2 notices per event and about 32 events a year. JOLTS, PPI and expiries send nothing.

## 2. Seasonality
What `/api/orderflow/sesiones` lacks (`app/rutas/orderflow.py:113`, `app/orderflow_lectura.py:760`): volatility, open interest, a reference per hour with its n, and more than 7 days (`RANGO_SESIONES`, `:633`). Its sessions are fixed in UTC (`:591`), so «eeuu 13:30-20:00» is one hour off in New York from November to March. Measured by hour, the New York clock does not describe volume better than UTC (B2), so there is no reason to change the profiles; it is enough to show the New York opening as a line.

Route `GET /api/estacional?symbol=&variable=volumen|volatilidad|oi`:
```json
{"symbol": "BTC", "variable": "volumen", "unidad": "veces la media de 30 dias", "perfil_de": "2025", "corte": "2026-12-22T14:00:00Z",
 "horas": [{"hora_utc": 14, "valor": 1.35, "lo": 1.28, "hi": 1.41, "n": 1984}],
 "ahora": {"hora_utc": 14, "valor": 1.10, "conocido_en": "2026-12-22T15:00:00Z"}, "clase": "DESCRIPTOR"}
```
Table `perfil_hora(symbol, variable, ano, hora, media, lo, hi, n)`: 3 x 3 x 24 = 216 rows a year. It is seeded with `resultados/b_perfil.tsv` and recalculated once a year by the daily job (`app/daily_agg.py:1133`), from `orderflow_minuto` (`sql/schema.sql:3397`, 400 days). BTC open interest by hour stays out: it failed in the last stretch.

## 3. Correlation panel
Today `/api/cross-asset` (`app/rutas/contexto.py:307`, `app/scalp_logic.py:3667`) gives the 1 h, 4 h and 24 h correlation and beta, without n, without a reference and without saying what is usual. It stays as it is; the panel is a new route.

Route `GET /api/correlacion?symbol=`:
```json
{"corte": "2026-12-22T00:00:00Z", "clase": "DESCRIPTOR",
 "pares": [{"par": "BTC-ETH", "hoy": 0.91, "hoy_n": 288, "media30": 0.88, "dias": 30, "error_tipico_semana": 0.03, "beta": 1.16}],
 "externas": [{"serie": "nasdaq", "corr60": 0.52, "lo": 0.41, "hi": 0.61, "habitual": [0.36, 0.61], "n": 60, "ultimo_dia": "2026-12-21", "conocido_en": "2026-12-22T00:00:00Z"},
              {"serie": "usd_broad", "corr60": -0.31, "lo": -0.50, "hi": -0.10, "habitual": [-0.45, -0.04], "n": 60, "ultimo_dia": "2026-12-18", "conocido_en": "2026-12-22T00:00:00Z"}],
 "ethbtc": {"corr60_con_btc": 0.12, "n": 60}}
```
- `hoy` = Pearson of the 288 five-minute returns of the UTC day (270 needed); `media30` = Fisher mean of the 30 previous days. That is what C1 measured. `error_tipico_semana` = mean distance between `media30` and the following week, in correlation units (`resultados/c1_error.tsv`: 0.03 BTC-ETH, 0.06 the pairs with SOL).
- `habitual` = 10th to 90th percentile of the 60-day windows of `resultados/r_rodante.tsv`: it tells whether today is unusual without a threshold of our own.
- Daily series: dollar, Nasdaq, S&P 500, VIX and ETH/BTC, with the time each value became known. The dollar carries its own delay.
- Text next to the dollar and the Nasdaq: «Mismo día. No dice nada del día siguiente (538 días medidos).»
- During heavy volume the raw correlation looks higher than it is. If it is ever shown live inside a burst, it has to be compared with hours of the same BTC variance.

Table `correlacion_dia(dia, a, b, corr, n, beta, conocido_en, PRIMARY KEY (dia, a, b))`: 3 pairs and 15 external ones, 18 rows a day, about 2 kB. It can be filled back from the 5-minute candles. Cost: 25,920 candle rows for 3 pairs and 30 days, 0.5 ms of calculation; with the table, 90 rows.

## 4. What should start being stored now
| Capture | Why it is lost | Size | Start |
|---|---|---|---|
| First value seen of each external series, and when: `external_macro_vista(series, observed_on, value, visto_en, PRIMARY KEY (series, observed_on, value))`, insert only | the refresh overwrites value and time (`app/external_macro.py:735`); without this no study can say what was known on a given day | about 10 rows, 2 kB a day | **Now** |
| Calendar as read: `macro_event_vista(event_key, event_at, primera_vez, ultima_vez)` | the same overwrite at `app/external_macro.py:746`; a withdrawn or moved date leaves no trace | under 1 kB a day | **Now** |
| Published figure and forecast of CPI, NFP and the Fed | neither is stored; without a forecast there is no "surprise" | under 1 kB a day | when the owner chooses a source for the forecast (none is configured) |
| Dollar and Nasdaq within the day, 1 min | only daily values exist | 2 x 1,440 rows, about 200 kB a day | only if the owner wants the intraday question; it needs a source |
| 1-second prices around events | the tape is dropped from the database after 2 to 3 days, but it is archived first (`app/config.py:289`) | 6 series x 75 min = 27,000 rows, about 2 MB per event | not urgent: it can be rebuilt from the archive |

Some of the external series may keep their old versions at the source. I could not check it (no web); if they do, the first row can be filled back.
Already stored and enough: own liquidations (400 days, `app/config.py:265`), open interest of options by expiry (400 days, `app/config.py:220`), flow per minute (400 days).

## 5. PR plan
Not a PR, but first in line for the studies: repair the Binance perpetual days of `/datos/derivados/v2` listed in `resultados/v_dias.tsv`. The converter must drop repeated trade numbers and write a day without data as a gap (`cobertura` 0, value NULL), not as volume 0. Done when `scripts/verifica.py` leaves in `v_dias.tsv` only the rows «todos los dias comparados», or days marked as a gap.

| PR | Size | Contents | Done when |
|---|---|---|---|
| 1 | S | Calendar: written votes out, double months in, one cleaning of the 3 past rows. After LR1-R is merged | parsing the two saved official pages gives exactly the 55 decisions of `resultados/eventos.tsv` up to today, and `macro_event` minus the official list is 0 rows |
| 2 | S | The two "as seen" tables of section 4, written in the same transaction as the refresh | two refreshes with one changed value leave 2 rows with different `visto_en`; a refresh without changes adds 0 |
| 3 | M | `app/eventos.py`, `evento_lectura`, `GET /api/eventos` | for the CPIs of the last 12 months the route gives the same `mov15_pb` and `ruptura` as `lectura_evento`; cut at 20 random times, every value with `conocida_en` <= T is identical |
| 4 | M | `correlacion_dia`, daily job, `GET /api/correlacion` | the last 30 days equal those of `c_correl.py` within 0.001; a day with fewer than 270 candles comes out `null` with its reason |
| 5 | S | `perfil_hora`, seed, `GET /api/estacional` | the 24 volume values of BTC equal `b_perfil.tsv` |
| 6 | M | Event notices in the bot, `BOT_EVENTOS=apagado\|sombra\|enviar`, starting in `sombra` | 4 weeks in shadow: one row per event and notice, none repeated after a restart, no notice without a reference of n >= 30 |
| 7 | L | Screens: vertical lines, panel and profile | after 3, 4 and 5; every figure on screen shows source, hour and n |

Decisions for the owner: the importance of JOLTS (1.2, point 4), whether to look for a forecast source, and whether the notices leave shadow mode.

**Correction, 2026-12-22, to the repair of the tape:** SOL 2025-07-16 is not repeated trades but sizes about 100 times too large from 17:00 to 17:05Z; dropping repeated trade numbers does not repair it. See the operator's notes at the end of INFORME.md.

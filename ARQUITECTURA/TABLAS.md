# ARQUITECTURA · las tablas, y por donde viaja el impacto

> Generado por `harness/bin/arquitectura`. No editar a mano.

**El acoplamiento de este sistema NO viaja solo por la pila de llamadas: viaja por la**
**tabla.** Medido: `compute_snapshot` (`app/metrics.py:429`) no aparece en el cierre de
llamadas de ninguna de las 68 rutas, y aun asi tumbo el snapshot de los tres simbolos
durante 24 dias. El camino real es de dos saltos:

```
compute_snapshot --escribe--> metrics_snapshot --la leen--> N rutas
```

Un grafo de llamadas no ve esa arista porque no es una llamada. Esta tabla si.

## Tablas que alguna ruta lee o escribe

| tabla | escritores en el arbol | rutas que la leen | rutas que la escriben |
|---|---|---|---|
| [`bot_estado`](#bot-estado) | 2 | 2 | 0 |
| [`daily_session_agg`](#daily-session-agg) | 4 | 28 | 0 |
| [`daily_verdict_outcome`](#daily-verdict-outcome) | 1 | 3 | 0 |
| [`daily_verdict_snapshot`](#daily-verdict-snapshot) | 1 | 3 | 0 |
| [`data_gap`](#data-gap) | 40 | 19 | 0 |
| [`derivados_vivo`](#derivados-vivo) | 1 | 1 | 0 |
| [`entrada_latido`](#entrada-latido) | 1 | 2 | 0 |
| [`entrada_registro`](#entrada-registro) | 1 | 2 | 0 |
| [`entrada_reglamento`](#entrada-reglamento) | 1 | 2 | 0 |
| [`entrada_resultado`](#entrada-resultado) | 1 | 2 | 2 |
| [`external_macro_observation`](#external-macro-observation) | 2 | 3 | 0 |
| [`funding_rate`](#funding-rate) | 2 | 7 | 0 |
| [`futures_trades_agg`](#futures-trades-agg) | 3 | 7 | 0 |
| [`futures_trades_realtime`](#futures-trades-realtime) | 1 | 19 | 0 |
| [`liquidations`](#liquidations) | 2 | 8 | 0 |
| [`liquidations_realtime`](#liquidations-realtime) | 2 | 16 | 0 |
| [`long_short_ratio`](#long-short-ratio) | 3 | 3 | 0 |
| [`macro_event`](#macro-event) | 2 | 3 | 0 |
| [`market_feed_health`](#market-feed-health) | 4 | 13 | 0 |
| [`metric_baseline`](#metric-baseline) | 1 | 15 | 0 |
| [`metrics_snapshot`](#metrics-snapshot) | 2 | 9 | 0 |
| [`ohlcv`](#ohlcv) | 7 | 44 | 0 |
| [`oi_bybit`](#oi-bybit) | 4 | 3 | 0 |
| [`open_interest`](#open-interest) | 4 | 20 | 0 |
| [`orderbook_depth`](#orderbook-depth) | 1 | 2 | 0 |
| [`orderbook_snapshot`](#orderbook-snapshot) | 2 | 15 | 0 |
| [`orderflow_paso`](#orderflow-paso) | **0 · PENDIENTE** | 1 | 0 |
| [`pipeline_heartbeat`](#pipeline-heartbeat) | 4 | 14 | 1 |
| [`predicted_funding_rate`](#predicted-funding-rate) | 2 | 3 | 0 |
| [`scalp_signal_snapshot`](#scalp-signal-snapshot) | 1 | 5 | 0 |
| [`signal_execution_snapshot`](#signal-execution-snapshot) | 1 | 1 | 0 |
| [`signal_observation`](#signal-observation) | 1 | 7 | 0 |
| [`signal_outcome`](#signal-outcome) | 4 | 2 | 0 |
| [`signal_outcome_final_visibility`](#signal-outcome-final-visibility) | 1 | 1 | 0 |
| [`signal_replay_frame`](#signal-replay-frame) | 1 | 1 | 0 |
| [`spot_trades_agg`](#spot-trades-agg) | 9 | 13 | 0 |
| [`spot_trades_realtime`](#spot-trades-realtime) | 2 | 16 | 0 |

## LA COBERTURA · que tablas dicen CUANTO del periodo se observo

**Un lector no puede juzgar una fila sin saber cada cuanto deberia haberla, ni cuanto
del periodo se llego a medir.** Una serie con huecos y una completa se leen igual si la
tabla no lo declara.

Definiciones, escritas antes del recuento:

- **tabla de serie**: su clave incluye una columna de tiempo por bucket (`ts`,
  `bucket`, `observed_minute`, `session_date`).
- **declara cobertura**: tiene una columna que dice **cuanto** del periodo se observo.
- **cuantitativa**: esa columna es un numero, no un booleano. Solo asi se separa
  *"periodo medido a medias"* de *"periodo no medido"*.

| | de 77 tablas del esquema |
|---|---|
| de SERIE | **48** |
| de serie que DECLARAN cobertura cuantitativa | **7** |
| de serie que NO declaran ninguna | **41** |

| tabla | columnas de cobertura |
|---|---|
| `daily_session_agg` | `cvd_fut_2v_minutes`, `session_expected_minutes`, `futures_ohlcv_minutes`, `spot_2v_minutes`, `session_expected_5m_samples`, `oi_5m_samples`, `funding_5m_samples`, `inst_2v_minutes` |
| `futures_trades_agg` | `covered_seconds`, `venue_count` |
| `futures_trades_realtime` | `venue_count` |
| `orderbook_snapshot` | `venue_count` |
| `signal_observation` | `evidence_coverage_pct` |
| `spot_trades_agg` | `covered_seconds`, `venue_count` |
| `spot_trades_realtime` | `venue_count` |

**Las 41 de serie SIN cobertura declarada.** No es un defecto por si mismo
—una tabla de eventos periodicos puede no necesitarla—, pero es lo que impide
distinguir un periodo vacio de uno no medido:

- `bot_crudo`
- `bot_estado`
- `bot_evaluacion`
- `bot_evento`
- `bot_llamada`
- `bot_operacion`
- `bot_sombra_candidata`
- `daily_verdict`
- `daily_verdict_snapshot`
- `derivados_vivo`
- `external_api_rate_event`
- `funding_rate`
- `libro_cobertura`
- `libro_foto`
- `libro_honda`
- `libro_minuto`
- `libro_reposicion`
- `liquidations`
- `liquidations_realtime`
- `long_short_ratio`
- `metrics_snapshot`
- `ohlcv`
- `oi_bybit`
- `opciones_oi`
- `opciones_oi_foto`
- `open_interest`
- `open_interest_daily`
- `orderbook_depth`
- `orderflow_celda`
- `orderflow_celda_hora`
- `orderflow_cinta`
- `orderflow_cobertura`
- `orderflow_grande`
- `orderflow_hora_hecha`
- `orderflow_minuto`
- `orderflow_minuto_hecha`
- `orderflow_orden`
- `orderflow_orden_hecha`
- `predicted_funding_rate`
- `ratio_posiciones_grandes`
- `scalp_signal_snapshot`

### Columnas que NO estan en su `CREATE TABLE`

**34 columnas en 8 tablas** se añaden con
`ALTER TABLE ... ADD COLUMN`. Un instrumento que lea solo los `CREATE` no las ve — y
**este generador no las veia hasta F4**: `daily_session_agg` figuraba con 14 columnas
y tiene 37, y entre las que faltaban estaba **`covered_seconds`**, que es justamente
la columna con la que el sistema declara si un minuto se midio entero.

- `daily_session_agg` — 24: `cvd_fut_2v_usd`, `cvd_fut_2v_minutes`, `cvd_diff_2v_usd`, `volume_usd`, `price_high`, `price_low` _(+18)_
- `futures_trades_agg` — 2: `covered_seconds`, `venue_count`
- `futures_trades_realtime` — 1: `venue_count`
- `orderbook_snapshot` — 2: `venue_count`, `oldest_source_ts`
- `orderflow_orden_hecha` — 1: `falta`
- `pipeline_heartbeat` — 1: `release`
- `spot_trades_agg` — 2: `covered_seconds`, `venue_count`
- `spot_trades_realtime` — 1: `venue_count`

## LA CADENCIA · cada cuanto escribe quien escribe

**Ninguna tabla de SERIE guarda su cadencia esperada.** Pero *"hay que salir de la
base para averiguarlo"* —que es lo que decia la version anterior de esta seccion— **es
falso, y hay contraejemplo medido**:

```sql
-- sql/schema.sql:1422
expected_cadence interval,          -- en data_gap

-- medido en 140 por el operador:
00:05:00  en 816 filas / 5 feeds
00:01:00  en 435 filas / 1 feed
total 1251 = TODAS las filas de data_gap
```

**`data_gap.expected_cadence` es una fuente de cadencia que ya existe dentro de la**
**base**, y ademas el esquema la usa en una restriccion: `feed_class = 'cadence'` exige
`expected_cadence > 0` y `feed_class = 'event_stream'` exige que sea NULL
(`sql/schema.sql:1443-1446`). O sea que el sistema **ya distingue** un feed con ritmo de
uno de eventos, y lo guarda.

**Su limite, que es lo que la hace parcial y no total:** solo aparecen ahi **los feeds
que han tenido hueco**. Un feed que nunca fallo no tiene fila en `data_gap`, asi que su
cadencia no esta. Por eso las constantes de abajo siguen haciendo falta.

| constante | valor | de `app/config.py` |
|---|---|---|
| `BINANCE_BOOK_FORCE_RECONNECT_SECONDS` | 82_800 | |
| `BINANCE_BOOK_MAX_EVENT_LAG_SECONDS` | 10 | |
| `BINANCE_BOOK_STALE_SECONDS` | 15 | |
| `EXTERNAL_MACRO_REFRESH_SECONDS` | 3600 | |
| `INGEST_INTERVAL_SECONDS` | 60 | |
| `SCALP_FLUSH_SECONDS` | 2 | |
| `SCALP_ORDERBOOK_FLUSH_SECONDS` | 2 | |
| `SCALP_SIGNAL_INTERVAL_SECONDS` | 10 | |
| `TRADESTORE_MAX_BUCKET_MINUTES` | 20 | |

Y que bucle duerme con cual:

| funcion | constante | valor | sitio |
|---|---|---|---|
| `app.scalp_collector.flush_books` | `SCALP_ORDERBOOK_FLUSH_SECONDS` | 2 | `app/scalp_collector.py:899` |
| `app.scalp_collector.flush_trades` | `SCALP_FLUSH_SECONDS` | 2 | `app/scalp_collector.py:625` |
| `app.scalp_collector.persist_scalp_signals` | `SCALP_SIGNAL_INTERVAL_SECONDS` | 10 | `app/scalp_collector.py:1588` |

## EL BUCKET CORTO DEL LADO DE LA PARADA · cerrado

**El defecto que habia:** el minuto en que el colector PARA se escribia como completo. El
2026-09-04T17:16 el de spot estuvo 55 s y su fila decia `covered_seconds = 60`. Un hueco que se ve
es un hueco; un minuto que miente que esta completo no lo ve nadie.

**Como se cerro (#158, 2026-09-06), en quien escribe la pata y no en el agregador:**
`segundos_cubiertos` recibe `fin`, el instante de la parada, en `app/ws_collector.py` (spot) y en
`app/scalp_collector.py` (futuros); el drenaje de apagado se lo pasa a cada fila que escribe. La
fila `combined` (`_write_combined_minute` y `app/datos/spot_trades_agg.py`) toma el
`MIN(covered_seconds)` de sus dos patas, y NULL si una no lo sabe.

**Tablas que declaran cobertura por segundo (2):** `futures_trades_agg`, `spot_trades_agg`.

**Quien lo vigila:** en `spot_trades_agg`, K92 (la parada contra su minuto) y K52 (ningun minuto que
solape un reinicio pasa por completo), que leen las paradas del journal y no de la tabla. En
`futures_trades_agg` no lo mira ningun check de produccion: solo las pruebas del arbol.

## Detalle · quien escribe cada una

### bot_estado

`sql/schema.sql:3824`, 3 columnas.

La escriben:

- `app.datos.bot.latido` — **INSERT** en `app/datos/bot.py:23`
- `app.datos.bot.estado_vigia` — **INSERT** en `app/datos/bot.py:36`

**Si cambia el contenido o el esquema de `bot_estado`, estas 2 rutas lo notan:**

- [`/api/healthz`](rutas/api-healthz.md)
- [`/api/posicion`](rutas/api-posicion.md)

### daily_session_agg

`sql/schema.sql:1237`, 38 columnas.

La escriben:

- `app.daily_agg.apply_retention` — **DELETE** en `app/daily_agg.py:1288`
- `app.daily_agg.compute_session` — **INSERT** en `app/daily_agg.py:399`
- `app.daily_agg.pon_spot_de_sesion` — **UPDATE** en `app/daily_agg.py:602`
- `app.daily_agg.pon_sesion` — **UPDATE** en `app/daily_agg.py:641`

**Si cambia el contenido o el esquema de `daily_session_agg`, estas 28 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/carry/matriz`](rutas/api-carry-matriz.md)
- [`/api/cvd`](rutas/api-cvd.md)
- [`/api/cvd/spot`](rutas/api-cvd-spot.md)
- [`/api/daily`](rutas/api-daily.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/divergences`](rutas/api-divergences.md)
- [`/api/external-macro`](rutas/api-external-macro.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/liquidations`](rutas/api-liquidations.md)
- [`/api/macro-context`](rutas/api-macro-context.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/ohlcv`](rutas/api-ohlcv.md)
- [`/api/oi`](rutas/api-oi.md)
- [`/api/oi-context`](rutas/api-oi-context.md)
- [`/api/price-barriers`](rutas/api-price-barriers.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/setup`](rutas/api-setup.md)
- [`/api/structure`](rutas/api-structure.md)
- [`/api/structure-detail`](rutas/api-structure-detail.md)
- [`/api/swing-score`](rutas/api-swing-score.md)
- [`/api/trend-matrix`](rutas/api-trend-matrix.md)
- [`/api/volatility`](rutas/api-volatility.md)
- [`/api/whale/delta`](rutas/api-whale-delta.md)
- [`/api/wyckoff`](rutas/api-wyckoff.md)
- [`/api/zone/analysis`](rutas/api-zone-analysis.md)

### daily_verdict_outcome

`sql/schema.sql:2537`, 10 columnas.

La escriben:

- `app.daily_agg.materialize_daily_verdict_outcomes` — **INSERT** en `app/daily_agg.py:988`

**Si cambia el contenido o el esquema de `daily_verdict_outcome`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/verdicts`](rutas/api-verdicts.md)

### daily_verdict_snapshot

`sql/schema.sql:1304`, 26 columnas.

La escriben:

- `app.daily_agg.persist_verdicts` — **INSERT** en `app/daily_agg.py:831`

**Si cambia el contenido o el esquema de `daily_verdict_snapshot`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/verdicts`](rutas/api-verdicts.md)

### data_gap

`sql/schema.sql:1623`, 22 columnas.

La escriben:

- `app.datos.data_gap.cierra_partido` — **UPDATE** en `app/datos/data_gap.py:115`
- `app.datos.data_gap.marca_irrecuperable` — **UPDATE** en `app/datos/data_gap.py:133`
- `app.datos.data_gap.apunta_fallo` — **UPDATE** en `app/datos/data_gap.py:141`
- `app.datos.data_gap.marca_recuperado` — **UPDATE** en `app/datos/data_gap.py:148`
- `app.datos.data_gap.apunta_intento_fichero` — **UPDATE** en `app/datos/data_gap.py:159`
- `app.datos.data_gap.declara_hueco` — **UPDATE** en `app/datos/data_gap.py:170`
- `app.datos.data_gap.declara_hueco` — **UPDATE** en `app/datos/data_gap.py:203`
- `app.datos.data_gap.declara_hueco_derivados` — **UPDATE** en `app/datos/data_gap.py:232`
- `app.datos.data_gap.alarga_silencio_liquidaciones` — **UPDATE** en `app/datos/data_gap.py:254`
- `app.datos.data_gap.archiva_sin_eventos` — **UPDATE** en `app/datos/data_gap.py:262`
- `app.datos.data_gap.archiva_sucesos_perdidos` — **UPDATE** en `app/datos/data_gap.py:273`
- `app.datos.data_gap.repone` — **UPDATE** en `app/datos/data_gap.py:283`
- `app.datos.data_gap.repone_suelto` — **INSERT** en `app/datos/data_gap.py:292`
- `app.datos.data_gap.trozo` — **INSERT** en `app/datos/data_gap.py:302`
- `app.datos.data_gap.registra` — **INSERT** en `app/datos/data_gap.py:31`
- `app.datos.data_gap.parte` — **UPDATE** en `app/datos/data_gap.py:313`
- `app.datos.data_gap.archiva_horizonte` — **UPDATE** en `app/datos/data_gap.py:359`
- `app.datos.data_gap.archiva_horizonte` — **UPDATE** en `app/datos/data_gap.py:359`
- `app.datos.data_gap.archiva_ausencia` — **UPDATE** en `app/datos/data_gap.py:392`
- `app.datos.data_gap.archiva_ausencia` — **UPDATE** en `app/datos/data_gap.py:392`
- `app.datos.data_gap.reabre` — **UPDATE** en `app/datos/data_gap.py:43`
- `app.datos.data_gap.recorta_hueco` — **UPDATE** en `app/datos/data_gap.py:461`
- `app.datos.data_gap.tope_a_cobertura` — **UPDATE** en `app/datos/data_gap.py:473`
- `app.datos.data_gap.marca_spot` — **INSERT** en `app/datos/data_gap.py:491`
- `app.datos.data_gap.archiva_ausencia_por_id` — **UPDATE** en `app/datos/data_gap.py:50`
- `app.datos.data_gap.marca_velas` — **INSERT** en `app/datos/data_gap.py:505`
- `app.datos.data_gap.quita_marcas_spot` — **DELETE** en `app/datos/data_gap.py:512`
- `app.datos.data_gap.junta` — **UPDATE** en `app/datos/data_gap.py:550`
- `app.datos.data_gap.quita_trozos` — **DELETE** en `app/datos/data_gap.py:558`
- `app.datos.data_gap.devuelve` — **UPDATE** en `app/datos/data_gap.py:565`
- `app.datos.data_gap.devuelve_trozo` — **INSERT** en `app/datos/data_gap.py:575`
- `app.datos.data_gap.reabre_repuesto` — **UPDATE** en `app/datos/data_gap.py:582`
- `app.datos.data_gap.quita_sueltos` — **DELETE** en `app/datos/data_gap.py:592`
- `app.datos.data_gap.deshace_rebaja` — **DELETE** en `app/datos/data_gap.py:601`
- `app.datos.data_gap.deshace_rebaja` — **UPDATE** en `app/datos/data_gap.py:602`
- `app.datos.data_gap.declara_libro_parado` — **INSERT** en `app/datos/data_gap.py:626`
- `app.datos.data_gap.adjunta_prueba` — **UPDATE** en `app/datos/data_gap.py:638`
- `app.datos.data_gap.quita_marcas_velas` — **DELETE** en `app/datos/data_gap.py:645`
- `app.datos.data_gap.recupera_por_cadencia` — **UPDATE** en `app/datos/data_gap.py:68`
- `app.datos.data_gap.recupera_en_tabla` — **UPDATE** en `app/datos/data_gap.py:88`

**Si cambia el contenido o el esquema de `data_gap`, estas 19 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/cvd`](rutas/api-cvd.md)
- [`/api/cvd-matrix`](rutas/api-cvd-matrix.md)
- [`/api/cvd/divergence`](rutas/api-cvd-divergence.md)
- [`/api/cvd/spot`](rutas/api-cvd-spot.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/external-macro`](rutas/api-external-macro.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)
- [`/api/ohlcv`](rutas/api-ohlcv.md)
- [`/api/oi`](rutas/api-oi.md)
- [`/api/passive-flow`](rutas/api-passive-flow.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/delta-matrix`](rutas/api-scalp-delta-matrix.md)
- [`/api/swing-score`](rutas/api-swing-score.md)
- [`/api/trend-matrix`](rutas/api-trend-matrix.md)

### derivados_vivo

`sql/schema.sql:3513`, 10 columnas.

La escriben:

- `app.derivados.escribe` — **INSERT** en `app/derivados.py:681`

**Si cambia el contenido o el esquema de `derivados_vivo`, estas 1 rutas lo notan:**

- [`/api/derivados/vivo`](rutas/api-derivados-vivo.md)

### entrada_latido

`sql/schema.sql:2965`, 8 columnas.

La escriben:

- `app.entradas.registro.latir` — **INSERT** en `app/entradas/registro.py:222`

**Si cambia el contenido o el esquema de `entrada_latido`, estas 2 rutas lo notan:**

- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)

### entrada_registro

`sql/schema.sql:2928`, 26 columnas.

La escriben:

- `app.entradas.registro.insertar` — **INSERT** en `app/entradas/registro.py:31`

**Si cambia el contenido o el esquema de `entrada_registro`, estas 2 rutas lo notan:**

- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)

### entrada_reglamento

`sql/schema.sql:2918`, 6 columnas.

La escriben:

- `app.entradas.registro.registrar_reglamento` — **INSERT** en `app/entradas/registro.py:85`

**Si cambia el contenido o el esquema de `entrada_reglamento`, estas 2 rutas lo notan:**

- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)

### entrada_resultado

`sql/schema.sql:3107`, 12 columnas.

La escriben:

- `app.entradas.resultados.guardar` — **INSERT** en `app/entradas/resultados.py:62`

**Si cambia el contenido o el esquema de `entrada_resultado`, estas 2 rutas lo notan:**

- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)

Rutas que ESCRIBEN en `entrada_resultado`: `/api/entradas`, `/api/mesa/entradas`

### external_macro_observation

`sql/schema.sql:1434`, 5 columnas.

La escriben:

- `app.external_macro.refresh_external_macro` — **INSERT** en `app/external_macro.py:1408`
- `app.external_macro.refresh_external_macro` — **DELETE** en `app/external_macro.py:1429`

**Si cambia el contenido o el esquema de `external_macro_observation`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/external-macro`](rutas/api-external-macro.md)

### funding_rate

`sql/schema.sql:247`, 7 columnas.

La escriben:

- `app.datos.funding_rate.upsert` — **INSERT** en `app/datos/funding_rate.py:16`
- `app.datos.funding_rate.retencion` — **DELETE** en `app/datos/funding_rate.py:26`

**Si cambia el contenido o el esquema de `funding_rate`, estas 7 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/funding-context`](rutas/api-funding-context.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)
- [`/api/posicion`](rutas/api-posicion.md)
- [`/api/rango/estructura`](rutas/api-rango-estructura.md)

### futures_trades_agg

`sql/schema.sql:374`, 11 columnas.

La escriben:

- `app.scalp_collector.cleanup_expired_rows` — **DELETE** en `app/scalp_collector.py:1849`
- `app.scalp_collector._write_combined_minute` — **INSERT** en `app/scalp_collector.py:838`
- `app.scalp_collector._write_enteros` — **INSERT** en `app/scalp_collector.py:867`

**Si cambia el contenido o el esquema de `futures_trades_agg`, estas 7 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/price-barriers`](rutas/api-price-barriers.md)

### futures_trades_realtime

`sql/schema.sql:357`, 11 columnas.

La escriben:

- `app.scalp_collector._write_combined_realtime` — **INSERT** en `app/scalp_collector.py:805`

**Si cambia el contenido o el esquema de `futures_trades_realtime`, estas 19 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/cvd-matrix`](rutas/api-cvd-matrix.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/data-confidence`](rutas/api-data-confidence.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/absorption`](rutas/api-scalp-absorption.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/basis`](rutas/api-scalp-basis.md)
- [`/api/scalp/delta-matrix`](rutas/api-scalp-delta-matrix.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/liquidation-levels`](rutas/api-scalp-liquidation-levels.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)
- [`/api/stream`](rutas/api-stream.md)
- [`/metrics`](rutas/metrics.md)

### liquidations

`sql/schema.sql:275`, 5 columnas.

La escriben:

- `app.datos.liquidations.upsert` — **INSERT** en `app/datos/liquidations.py:16`
- `app.datos.liquidations.retencion` — **DELETE** en `app/datos/liquidations.py:23`

**Si cambia el contenido o el esquema de `liquidations`, estas 8 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/daily`](rutas/api-daily.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/liquidations`](rutas/api-liquidations.md)
- [`/api/rango/estructura`](rutas/api-rango-estructura.md)
- [`/api/setup`](rutas/api-setup.md)
- [`/api/structure`](rutas/api-structure.md)

### liquidations_realtime

`sql/schema.sql:440`, 9 columnas.

La escriben:

- `app.datos.liquidations_realtime.inserta` — **INSERT** en `app/datos/liquidations_realtime.py:17`
- `app.datos.liquidations_realtime.restaura` — **INSERT** en `app/datos/liquidations_realtime.py:26`

**Si cambia el contenido o el esquema de `liquidations_realtime`, estas 16 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/ai/context/liq-burst`](rutas/api-ai-context-liq-burst.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/liquidation-map`](rutas/api-liquidation-map.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/liquidation-levels`](rutas/api-scalp-liquidation-levels.md)
- [`/api/scalp/liquidations`](rutas/api-scalp-liquidations.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)
- [`/api/structure`](rutas/api-structure.md)
- [`/metrics`](rutas/metrics.md)

### long_short_ratio

`sql/schema.sql:288`, 6 columnas.

La escriben:

- `app.datos.long_short_ratio.upsert` — **INSERT** en `app/datos/long_short_ratio.py:16`
- `app.datos.long_short_ratio.retencion` — **DELETE** en `app/datos/long_short_ratio.py:23`
- `app.datos.long_short_ratio.quita` — **DELETE** en `app/datos/long_short_ratio.py:32`

**Si cambia el contenido o el esquema de `long_short_ratio`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/positioning`](rutas/api-positioning.md)

### macro_event

`sql/schema.sql:1445`, 6 columnas.

La escriben:

- `app.external_macro.refresh_external_macro` — **INSERT** en `app/external_macro.py:1419`
- `app.external_macro.refresh_external_macro` — **DELETE** en `app/external_macro.py:1432`

**Si cambia el contenido o el esquema de `macro_event`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/external-macro`](rutas/api-external-macro.md)

### market_feed_health

`sql/schema.sql:1521`, 7 columnas.

La escriben:

- `app.datos.market_feed_health.latido_agregado` — **UPDATE** en `app/datos/market_feed_health.py:139`
- `app.datos.market_feed_health.conectado` — **INSERT** en `app/datos/market_feed_health.py:17`
- `app.datos.market_feed_health.no_sano` — **INSERT** en `app/datos/market_feed_health.py:33`
- `app.datos.market_feed_health.agregado` — **INSERT** en `app/datos/market_feed_health.py:75`

**Si cambia el contenido o el esquema de `market_feed_health`, estas 13 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/ai/context/liq-burst`](rutas/api-ai-context-liq-burst.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/liquidation-map`](rutas/api-liquidation-map.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/liquidations`](rutas/api-scalp-liquidations.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)

### metric_baseline

`sql/schema.sql:1465`, 14 columnas.

La escriben:

- `app.daily_agg._store_baseline` — **INSERT** en `app/daily_agg.py:1511`

**Si cambia el contenido o el esquema de `metric_baseline`, estas 15 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/baselines`](rutas/api-baselines.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/market-impact`](rutas/api-market-impact.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/absorption`](rutas/api-scalp-absorption.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/delta-matrix`](rutas/api-scalp-delta-matrix.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)

### metrics_snapshot

`sql/schema.sql:1150`, 35 columnas.

La escriben:

- `app.datos.metrics_snapshot.inserta` — **INSERT** en `app/datos/metrics_snapshot.py:18`
- `app.datos.metrics_snapshot.retencion` — **DELETE** en `app/datos/metrics_snapshot.py:34`

**Si cambia el contenido o el esquema de `metrics_snapshot`, estas 9 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/data-confidence`](rutas/api-data-confidence.md)
- [`/api/healthz`](rutas/api-healthz.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/setup`](rutas/api-setup.md)
- [`/api/snapshot`](rutas/api-snapshot.md)
- [`/metrics`](rutas/metrics.md)

### ohlcv

`sql/schema.sql:156`, 13 columnas.

La escriben:

- `app.datos.ohlcv.retencion` — **DELETE** en `app/datos/ohlcv.py:137`
- `app.datos.ohlcv.upsert` — **INSERT** en `app/datos/ohlcv.py:24`
- `app.datos.ohlcv.quita` — **DELETE** en `app/datos/ohlcv.py:304`
- `app.datos.ohlcv.repone` — **INSERT** en `app/datos/ohlcv.py:314`
- `app.datos.ohlcv.rollup_5m` — **INSERT** en `app/datos/ohlcv.py:342`
- `app.datos.ohlcv.rollup_5m` — **INSERT** en `app/datos/ohlcv.py:343`
- `app.datos.ohlcv.pon_rehechas` — **INSERT** en `app/datos/ohlcv.py:44`

**Si cambia el contenido o el esquema de `ohlcv`, estas 44 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/cross-asset`](rutas/api-cross-asset.md)
- [`/api/cvd`](rutas/api-cvd.md)
- [`/api/cvd/divergence`](rutas/api-cvd-divergence.md)
- [`/api/daily`](rutas/api-daily.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/delta-profile`](rutas/api-delta-profile.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/divergences`](rutas/api-divergences.md)
- [`/api/entradas`](rutas/api-entradas.md)
- [`/api/estructura/cerrada`](rutas/api-estructura-cerrada.md)
- [`/api/external-macro`](rutas/api-external-macro.md)
- [`/api/flow/spot-vs-perp`](rutas/api-flow-spot-vs-perp.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/level/breakout`](rutas/api-level-breakout.md)
- [`/api/liquidation-map`](rutas/api-liquidation-map.md)
- [`/api/market-impact`](rutas/api-market-impact.md)
- [`/api/market-memory`](rutas/api-market-memory.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/mesa/entradas`](rutas/api-mesa-entradas.md)
- [`/api/ohlcv`](rutas/api-ohlcv.md)
- [`/api/oi-context`](rutas/api-oi-context.md)
- [`/api/passive-flow`](rutas/api-passive-flow.md)
- [`/api/posicion`](rutas/api-posicion.md)
- [`/api/price-barriers`](rutas/api-price-barriers.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/range/validate`](rutas/api-range-validate.md)
- [`/api/rango/estructura`](rutas/api-rango-estructura.md)
- [`/api/reference-levels`](rutas/api-reference-levels.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/delta-matrix`](rutas/api-scalp-delta-matrix.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/liquidation-levels`](rutas/api-scalp-liquidation-levels.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)
- [`/api/structure`](rutas/api-structure.md)
- [`/api/structure-detail`](rutas/api-structure-detail.md)
- [`/api/swing-score`](rutas/api-swing-score.md)
- [`/api/trend-matrix`](rutas/api-trend-matrix.md)
- [`/api/volatility`](rutas/api-volatility.md)
- [`/api/volume-profile`](rutas/api-volume-profile.md)
- [`/api/wyckoff`](rutas/api-wyckoff.md)
- [`/api/zone/analysis`](rutas/api-zone-analysis.md)

### oi_bybit

`sql/schema.sql:198`, 7 columnas.

La escriben:

- `app.datos.oi_bybit.upsert` — **INSERT** en `app/datos/oi_bybit.py:16`
- `app.datos.oi_bybit.repone` — **INSERT** en `app/datos/oi_bybit.py:27`
- `app.datos.oi_bybit.quita` — **DELETE** en `app/datos/oi_bybit.py:35`
- `app.datos.oi_bybit.retencion` — **DELETE** en `app/datos/oi_bybit.py:43`

**Si cambia el contenido o el esquema de `oi_bybit`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/oi-context`](rutas/api-oi-context.md)

### open_interest

`sql/schema.sql:184`, 7 columnas.

La escriben:

- `app.datos.open_interest.upsert` — **INSERT** en `app/datos/open_interest.py:16`
- `app.datos.open_interest.repone` — **INSERT** en `app/datos/open_interest.py:27`
- `app.datos.open_interest.quita` — **DELETE** en `app/datos/open_interest.py:35`
- `app.datos.open_interest.retencion` — **DELETE** en `app/datos/open_interest.py:43`

**Si cambia el contenido o el esquema de `open_interest`, estas 20 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/external-macro`](rutas/api-external-macro.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/oi`](rutas/api-oi.md)
- [`/api/oi-context`](rutas/api-oi-context.md)
- [`/api/passive-flow`](rutas/api-passive-flow.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/rango/estructura`](rutas/api-rango-estructura.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/delta-matrix`](rutas/api-scalp-delta-matrix.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)
- [`/api/structure`](rutas/api-structure.md)
- [`/api/swing-score`](rutas/api-swing-score.md)
- [`/api/trend-matrix`](rutas/api-trend-matrix.md)

### orderbook_depth

`sql/schema.sql:430`, 6 columnas.

La escriben:

- `app.scalp_collector._write_ladders` — **INSERT** en `app/scalp_collector.py:950`

**Si cambia el contenido o el esquema de `orderbook_depth`, estas 2 rutas lo notan:**

- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)

### orderbook_snapshot

`sql/schema.sql:388`, 20 columnas.

La escriben:

- `app.scalp_collector.flush_books` — **INSERT** en `app/scalp_collector.py:918`
- `app.scalp_collector._write_combined_books` — **INSERT** en `app/scalp_collector.py:982`

**Si cambia el contenido o el esquema de `orderbook_snapshot`, estas 15 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/data-confidence`](rutas/api-data-confidence.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/price-barriers`](rutas/api-price-barriers.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/orderbook`](rutas/api-scalp-orderbook.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)
- [`/api/stream`](rutas/api-stream.md)
- [`/metrics`](rutas/metrics.md)

### orderflow_paso

`sql/schema.sql:3185`, 2 columnas.

**PENDIENTE · ninguna funcion de `app/` la escribe con SQL literal.** O la llena
algo fuera del paquete analizado, o el SQL se arma en ejecucion.

**Si cambia el contenido o el esquema de `orderflow_paso`, estas 1 rutas lo notan:**

- [`/api/libro/ultimo`](rutas/api-libro-ultimo.md)

### pipeline_heartbeat

`sql/schema.sql:1484`, 5 columnas.

La escriben:

- `app.db.heartbeat` — **INSERT** en `app/db.py:558`
- `app.db.retira_latido` — **DELETE** en `app/db.py:575`
- `app.db.heartbeat_component` — **INSERT** en `app/db.py:619`
- `app.db.heartbeat_shard` — **INSERT** en `app/db.py:692`

**Si cambia el contenido o el esquema de `pipeline_heartbeat`, estas 14 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/cvd`](rutas/api-cvd.md)
- [`/api/cvd/spot`](rutas/api-cvd-spot.md)
- [`/api/data-confidence`](rutas/api-data-confidence.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/healthz`](rutas/api-healthz.md)
- [`/api/liquidations`](rutas/api-liquidations.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/ohlcv`](rutas/api-ohlcv.md)
- [`/api/oi`](rutas/api-oi.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/whale/delta`](rutas/api-whale-delta.md)
- [`/metrics`](rutas/metrics.md)

Rutas que ESCRIBEN en `pipeline_heartbeat`: `/api/healthz`

### predicted_funding_rate

`sql/schema.sql:261`, 7 columnas.

La escriben:

- `app.datos.predicted_funding_rate.upsert` — **INSERT** en `app/datos/predicted_funding_rate.py:16`
- `app.datos.predicted_funding_rate.retencion` — **DELETE** en `app/datos/predicted_funding_rate.py:26`

**Si cambia el contenido o el esquema de `predicted_funding_rate`, estas 3 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/funding-context`](rutas/api-funding-context.md)

### scalp_signal_snapshot

`sql/schema.sql:487`, 16 columnas.

La escriben:

- `app.scalp_collector.persist_scalp_signals` — **INSERT** en `app/scalp_collector.py:1646`

**Si cambia el contenido o el esquema de `scalp_signal_snapshot`, estas 5 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/scalp/signals`](rutas/api-scalp-signals.md)
- [`/metrics`](rutas/metrics.md)

### signal_execution_snapshot

`sql/schema.sql:992`, 21 columnas.

La escriben:

- `app.signal_execution.persist_signal_execution_snapshots` — **INSERT** en `app/signal_execution.py:483`

**Si cambia el contenido o el esquema de `signal_execution_snapshot`, estas 1 rutas lo notan:**

- [`/api/signals/execution`](rutas/api-signals-execution.md)

### signal_observation

`sql/schema.sql:521`, 34 columnas.

La escriben:

- `app.signal_ledger.persist_signal_observations` — **INSERT** en `app/signal_ledger.py:371`

**Si cambia el contenido o el esquema de `signal_observation`, estas 7 rutas lo notan:**

- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/signals/execution`](rutas/api-signals-execution.md)
- [`/api/signals/ledger`](rutas/api-signals-ledger.md)
- [`/api/signals/outcomes`](rutas/api-signals-outcomes.md)
- [`/api/signals/replay`](rutas/api-signals-replay.md)
- [`/api/signals/visibility`](rutas/api-signals-visibility.md)

### signal_outcome

`sql/schema.sql:750`, 27 columnas.

La escriben:

- `app.signal_outcomes.schedule_signal_outcomes` — **INSERT** en `app/signal_outcomes.py:338`
- `app.signal_outcomes._finalize_not_evaluable` — **UPDATE** en `app/signal_outcomes.py:368`
- `app.signal_outcomes._defer_missing_path` — **UPDATE** en `app/signal_outcomes.py:395`
- `app.signal_outcomes._finalize_evaluated` — **UPDATE** en `app/signal_outcomes.py:421`

**Si cambia el contenido o el esquema de `signal_outcome`, estas 2 rutas lo notan:**

- [`/api/signals/outcomes`](rutas/api-signals-outcomes.md)
- [`/api/signals/visibility`](rutas/api-signals-visibility.md)

### signal_outcome_final_visibility

`sql/schema.sql:2730`, 8 columnas.

La escriben:

- `app.signal_visibility._certify_final_outcomes_once` — **INSERT** en `app/signal_visibility.py:713`

**Si cambia el contenido o el esquema de `signal_outcome_final_visibility`, estas 1 rutas lo notan:**

- [`/api/signals/visibility`](rutas/api-signals-visibility.md)

### signal_replay_frame

`sql/schema.sql:945`, 7 columnas.

La escriben:

- `app.signal_replay.persist_signal_replay_frame` — **INSERT** en `app/signal_replay.py:164`

**Si cambia el contenido o el esquema de `signal_replay_frame`, estas 1 rutas lo notan:**

- [`/api/signals/replay`](rutas/api-signals-replay.md)

### spot_trades_agg

`sql/schema.sql:299`, 15 columnas.

La escriben:

- `app.datos.spot_trades_agg.repone_cortos_de_60` — **UPDATE** en `app/datos/spot_trades_agg.py:109`
- `app.datos.spot_trades_agg.da_por_enteros` — **UPDATE** en `app/datos/spot_trades_agg.py:123`
- `app.datos.spot_trades_agg.devuelve` — **DELETE** en `app/datos/spot_trades_agg.py:130`
- `app.datos.spot_trades_agg.devuelve` — **INSERT** en `app/datos/spot_trades_agg.py:132`
- `app.datos.spot_trades_agg.retencion` — **DELETE** en `app/datos/spot_trades_agg.py:135`
- `app.datos.spot_trades_agg.escribe_minuto` — **INSERT** en `app/datos/spot_trades_agg.py:22`
- `app.datos.spot_trades_agg.escribe_minuto` — **INSERT** en `app/datos/spot_trades_agg.py:50`
- `app.datos.spot_trades_agg.repone` — **INSERT** en `app/datos/spot_trades_agg.py:50`
- `app.datos.spot_trades_agg.repone` — **INSERT** en `app/datos/spot_trades_agg.py:86`

**Si cambia el contenido o el esquema de `spot_trades_agg`, estas 13 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/cvd/divergence`](rutas/api-cvd-divergence.md)
- [`/api/cvd/spot`](rutas/api-cvd-spot.md)
- [`/api/daily`](rutas/api-daily.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/divergences`](rutas/api-divergences.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/price-barriers`](rutas/api-price-barriers.md)
- [`/api/rango/estructura`](rutas/api-rango-estructura.md)
- [`/api/whale/delta`](rutas/api-whale-delta.md)

### spot_trades_realtime

`sql/schema.sql:329`, 11 columnas.

La escriben:

- `app.ws_collector.flush_realtime` — **INSERT** en `app/ws_collector.py:484`
- `app.ws_collector.flush_realtime` — **INSERT** en `app/ws_collector.py:504`

**Si cambia el contenido o el esquema de `spot_trades_realtime`, estas 16 rutas lo notan:**

- [`/api/ai/context`](rutas/api-ai-context.md)
- [`/api/ai/context/bundle`](rutas/api-ai-context-bundle.md)
- [`/api/cvd-matrix`](rutas/api-cvd-matrix.md)
- [`/api/dashboard/state`](rutas/api-dashboard-state.md)
- [`/api/data-confidence`](rutas/api-data-confidence.md)
- [`/api/desk/state`](rutas/api-desk-state.md)
- [`/api/hypothesis`](rutas/api-hypothesis.md)
- [`/api/mesa/decide`](rutas/api-mesa-decide.md)
- [`/api/profile`](rutas/api-profile.md)
- [`/api/quality/feeds`](rutas/api-quality-feeds.md)
- [`/api/scalp/alerts`](rutas/api-scalp-alerts.md)
- [`/api/scalp/basis`](rutas/api-scalp-basis.md)
- [`/api/scalp/delta-matrix`](rutas/api-scalp-delta-matrix.md)
- [`/api/scalp/execution-cost`](rutas/api-scalp-execution-cost.md)
- [`/api/scalp/summary`](rutas/api-scalp-summary.md)
- [`/api/stream`](rutas/api-stream.md)

## Tablas que se escriben pero que ninguna ruta lee

Existen y se llenan, pero **no se publican por ninguna ruta**. No es
necesariamente un fallo -puede ser estado interno-, pero es exactamente la forma
del patron que en esta casa se ha repetido nueve veces: algo que existe, parece
completo, y no esta conectado a nada. Merece una mirada, no una conclusion.

- `bot_crudo` — la escriben 2: `app/bot/servicio.py:1122`, `app/bot/servicio.py:1130`
- `bot_evaluacion` — la escriben 3: `app/bot/servicio.py:1319`, `app/bot/servicio.py:1377`, `app/bot/servicio.py:1425`
- `bot_evento` — la escriben 2: `app/datos/bot.py:17`, `app/datos/bot.py:32`
- `bot_llamada` — la escriben 1: `app/bot/servicio.py:737`
- `bot_operacion` — la escriben 1: `app/bot/servicio.py:1222`
- `bot_sombra` — la escriben 3: `app/bot/sombra.py:318`, `app/bot/sombra.py:324`, `app/bot/sombra.py:324`
- `bot_sombra_candidata` — la escriben 2: `app/bot/sombra.py:273`, `app/bot/sombra.py:327`
- `daily_verdict` — la escriben 2: `app/daily_agg.py:1292`, `app/daily_agg.py:872`
- `external_api_rate_event` — la escriben 3: `app/coinalyze.py:121`, `app/coinalyze.py:75`, `app/coinalyze.py:94`
- `libro_cobertura` — la escriben 5: `app/libro.py:1354`, `app/libro.py:1382`, `app/libro.py:1391`, `app/libro.py:1480`
- `libro_foto` — la escriben 1: `app/libro.py:1350`
- `libro_honda` — la escriben 1: `app/libro_honda.py:195`
- `libro_minuto` — la escriben 1: `app/libro_minuto.py:19`
- `libro_reposicion` — la escriben 1: `app/libro_reposicion.py:30`
- `market_assets` — la escriben 1: `app/db.py:324`
- `market_feed_health_shard` — la escriben 2: `app/datos/market_feed_health.py:133`, `app/datos/market_feed_health.py:48`
- `opciones_oi` — la escriben 2: `app/opciones_oi.py:204`, `app/opciones_oi.py:63`
- `opciones_oi_foto` — la escriben 2: `app/opciones_oi.py:295`, `app/opciones_oi.py:68`
- `open_interest_daily` — la escriben 3: `app/daily_agg.py:1066`, `app/daily_agg.py:1066`, `app/daily_agg.py:1104`
- `orderflow_celda` — la escriben 8: `app/orderflow.py:1027`, `app/orderflow.py:1032`, `app/orderflow.py:797`, `app/orderflow.py:800`
- `orderflow_celda_hora` — la escriben 5: `app/orderflow.py:1065`, `app/orderflow.py:1084`, `app/orderflow.py:1125`, `app/orderflow.py:1557`
- `orderflow_cobertura` — la escriben 11: `app/orderflow.py:1036`, `app/orderflow.py:1041`, `app/orderflow.py:1130`, `app/orderflow.py:1187`
- `orderflow_grande` — la escriben 5: `app/orderflow.py:1052`, `app/orderflow.py:1512`, `app/orderflow.py:961`, `app/orderflow.py:961`
- `orderflow_hora_hecha` — la escriben 4: `app/orderflow.py:1074`, `app/orderflow.py:1109`, `app/orderflow.py:1520`, `app/orderflow.py:200`
- `orderflow_minuto` — la escriben 5: `app/orderflow.py:1059`, `app/orderflow.py:1082`, `app/orderflow.py:1082`, `app/orderflow.py:1121`
- `orderflow_minuto_hecha` — la escriben 5: `app/orderflow.py:1079`, `app/orderflow.py:1079`, `app/orderflow.py:1110`, `app/orderflow.py:1524`
- `orderflow_orden` — la escriben 3: `app/orderflow.py:1620`, `app/orderflow.py:996`, `app/orderflow.py:998`
- `orderflow_orden_hecha` — la escriben 3: `app/orderflow.py:1528`, `app/orderflow.py:308`, `app/orderflow.py:312`
- `orderflow_tamano` — la escriben 2: `app/orderflow.py:1664`, `app/orderflow.py:358`
- `orderflow_tamano_hecha` — la escriben 2: `app/orderflow.py:340`, `app/orderflow.py:362`
- `orderflow_umbral` — la escriben 2: `app/orderflow.py:1876`, `app/orderflow.py:1879`
- `ratio_posiciones_grandes` — la escriben 1: `app/ratio_posiciones.py:75`
- `rutas_marcadas_uso` — la escriben 1: `app/rutas_marcadas.py:65`
- `service_ownership` — la escriben 2: `app/db.py:404`, `app/db.py:410`
- `signal_research_bundle_visibility` — la escriben 1: `app/signal_visibility.py:590`
- `signal_walk_forward_manifest` — la escriben 1: `app/signal_walk_forward.py:603`
- `symbols` — la escriben 1: `app/db.py:329`


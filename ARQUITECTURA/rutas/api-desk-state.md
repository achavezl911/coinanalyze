# `GET /api/desk/state`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `desk_state` · `app/rutas/contexto.py:129` (cuerpo hasta la 237) · decorador en la linea 128.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `profile` | `str` | `'intradia'` | no |
| `direction` | `str | None` | `None` | no |
| `setup` | `str` | `'ninguno'` | no |

## Campos que publica

26 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/contexto.py:211 |
| `components` | literal en app/rutas/contexto.py:215 |
| `components.data_quality` | literal en app/rutas/contexto.py:196 |
| `components.delta_matrix` | literal en app/rutas/contexto.py:192 |
| `components.hypothesis` | literal en app/rutas/contexto.py:194 |
| `components.profile` | literal en app/rutas/contexto.py:193 |
| `components.reference_levels` | literal en app/rutas/contexto.py:201 |
| `components.scalp` | literal en app/rutas/contexto.py:195 |
| `components.trend_matrix` | literal en app/rutas/contexto.py:191 |
| `direction` | literal en app/rutas/contexto.py:213 |
| `note` | literal en app/rutas/contexto.py:232 |
| `partial` | literal en app/rutas/contexto.py:226 |
| `partial.profile_coverage_pct` | literal en app/rutas/contexto.py:230 |
| `partial.profile_missing_data` | literal en app/rutas/contexto.py:228 |
| `partial.scalp_coverage_pct` | literal en app/rutas/contexto.py:229 |
| `partial.scalp_missing_components` | literal en app/rutas/contexto.py:227 |
| `profile` | literal en app/rutas/contexto.py:212 |
| `setup` | literal en app/rutas/contexto.py:214 |
| `source_timestamps` | literal en app/rutas/contexto.py:216 |
| `source_timestamps.basis_status` | literal en app/rutas/contexto.py:219 |
| `source_timestamps.book_lag_seconds` | literal en app/rutas/contexto.py:217 |
| `source_timestamps.book_status` | literal en app/rutas/contexto.py:218 |
| `source_timestamps.collectors` | literal en app/rutas/contexto.py:221 |
| `source_timestamps.liquidations_last_event_age_s` | literal en app/rutas/contexto.py:222 |
| `source_timestamps.liquidations_measured` | literal en app/rutas/contexto.py:220 |
| `symbol` | literal en app/rutas/contexto.py:210 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:267`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:978`
- `data_gap` — `sql/schema.sql:1618`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:114`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:132`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:140`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:147`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:157`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:177`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:202`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:221`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:229`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:238`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:284`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:284`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:30`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:317`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:317`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:398`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:408`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:42`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:49`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:67`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:87`
- `futures_trades_agg` — `sql/schema.sql:374`, 9 columnas
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:1002`
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1821`
- `futures_trades_realtime` — `sql/schema.sql:357`, 10 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:972`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1516`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1460`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1114`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:119`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:120`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:26`
- `orderbook_snapshot` — `sql/schema.sql:388`, 18 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:1046`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1110`
- `pipeline_heartbeat` — `sql/schema.sql:1479`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:526`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:582`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:655`
- `spot_trades_agg` — `sql/schema.sql:299`, 13 columnas
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:19`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:45`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:74`
- `spot_trades_realtime` — `sql/schema.sql:329`, 10 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:429`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:449`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `agg_cov`
- `agg_span`
- `c0.agg_hi`
- `choice`
- `choice1`
- `edges`
- `exchanges`
- `now`
- `parts`
- `r`
- `requested`
- `required`
- `rt_span`
- `source`
- `ts`

## Funciones que la componen

89 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:626`
- `app.scalp_logic.data_quality` — `app/scalp_logic.py:4367`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4676`
- `app.scalp_logic.hypothesis_evidence` — `app/scalp_logic.py:5086`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1323`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4891`
- `app.scalp_logic.reference_levels` — `app/scalp_logic.py:3526`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2598`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:322`
- `app.scalp_logic.setup_confirmation_bundle` — `app/scalp_logic.py:2524`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2435`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6342`
- `app.setups.build_setup_context` — `app/setups.py:1200`

<details><summary>Alcanzables de forma indirecta (75)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:195`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:112`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:768`
- `app.interpretation._barrier_zones` — `app/interpretation.py:863`
- `app.interpretation.number` — `app/interpretation.py:12`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:961`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:45`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.metrics.optional_finite` — `app/metrics.py:83`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:994`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:541`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3257`
- `app.scalp_logic._banda` — `app/scalp_logic.py:5423`
- `app.scalp_logic._bps` — `app/scalp_logic.py:5349`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:107`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:588`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:965`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:975`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:564`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2427`
- `app.scalp_logic._evento_hasta` — `app/scalp_logic.py:4465`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2592`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:500`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4878`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2625`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2610`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2618`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2655`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4471`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4435`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4447`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:512`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:556`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4648`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:6327`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4568`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1248`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2385`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2371`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3246`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:81`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:925`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1317`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:147`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:228`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:190`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:5356`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:5432`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4812`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2941`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:171`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:289`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:314`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2882`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2862`
- `app.setups._apertura` — `app/setups.py:823`
- `app.setups._bars_closed_beyond` — `app/setups.py:885`
- `app.setups._breakout_frontier` — `app/setups.py:766`
- `app.setups._gap_in` — `app/setups.py:878`
- `app.setups._last_pivots` — `app/setups.py:1004`
- `app.setups._level_defended` — `app/setups.py:1087`
- `app.setups._norm_bars` — `app/setups.py:802`
- `app.setups._obs` — `app/setups.py:741`
- `app.setups._pullback` — `app/setups.py:1011`
- `app.setups._retest_done` — `app/setups.py:968`
- `app.setups._returned_inside` — `app/setups.py:924`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups._structure_event` — `app/setups.py:675`
- `app.setups._tolerance` — `app/setups.py:787`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.episodio` — `app/setups.py:851`
- `app.setups.evaluate_setup` — `app/setups.py:1338`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.setups.setup_observables` — `app/setups.py:1156`
- `app.setups.split_hypothesis` — `app/setups.py:88`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (9)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `as_of.isoformat`
- `componentes.values`
- `isinstance`
- `quality.get`
- `request.app.state.pool.acquire`
- `scalp.get`
- `view.get`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/contexto.py:150` | el propio handler |
| 422 | — | `app/rutas/contexto.py:154` | el propio handler |
| 422 | — | `app/rutas/contexto.py:158` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:165` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:320` | — |
| **tests** | `tests/test_rutas_mercado.py:304`, `tests/test_v150_desk_snapshot.py:142` | `tests/test_l33r_hipotesis_coste.py:187`, `tests/test_l33r_hipotesis_coste.py:281`, `tests/test_pr22_cvd_semantics.py:180`, `tests/test_pr22_cvd_semantics.py:744` _(+2)_ |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['direction', 'profile', 'setup', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `source_timestamps.book_lag_seconds`
- `source_timestamps.liquidations_last_event_age_s`

## Capa DECLARADA

**Declarada** en [`declarada/api-desk-state.md`](../declarada/api-desk-state.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.as_float` | 39 | **0** | 11 ↑ | **39** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.basis_quality` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.classify_absorption` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.config.realtime_leg_fresh` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-config.md) |
| `app.scalp_logic._closed_5m_oi_bounds` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._closed_window_move_pct` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._first_present` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._liquidation_window_measured` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._measured_event_sum` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_bias_label` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.score_component` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups.classify_oi` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.setups.oi_price_reading` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| _… y 65 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

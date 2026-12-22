# `GET /api/hypothesis`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `hypothesis` · `app/rutas/estructura.py:89` (cuerpo hasta la 177) · decorador en la linea 88.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `profile` | `str` | `'intradia'` | no |
| `direction` | `str | None` | `None` | no |
| `setup` | `str` | `'ninguno'` | no |
| `hypothesis` | `str | None` | `None` | no |
| `entry` | `float | None` | `None` | no |
| `target` | `float | None` | `None` | no |
| `stop` | `float | None` | `None` | no |
| `size_usd` | `float | str | None` | `None` | no |
| `fee_bps_per_side` | `float | None` | `None` | no |
| `order_type` | `str | None` | `None` | no |
| `exchange` | `str | None` | `None` | no |
| `slippage_bps` | `float | None` | `None` | no |
| `funding_bps` | `float | None` | `None` | no |

## Campos que publica

83 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/estructura.py:151 |
| `context` | literal en app/scalp_logic.py:5242 |
| `counts` | literal en app/scalp_logic.py:5251 |
| `data_coverage_pct` | literal en app/scalp_logic.py:5244 |
| `direction` | literal en app/scalp_logic.py:5230 |
| `direction_label` | literal en app/scalp_logic.py:5231 |
| `evidence` | literal en app/scalp_logic.py:5250 |
| `evidence.a_favor` | literal en app/scalp_logic.py:5124 |
| `evidence.en_contra` | literal en app/scalp_logic.py:5125 |
| `evidence.neutral` | literal en app/scalp_logic.py:5126 |
| `evidence.no_evaluable` | literal en app/scalp_logic.py:5128 |
| `evidence.pendiente` | literal en app/scalp_logic.py:5127 |
| `execution` | literal en app/scalp_logic.py:5248 |
| `execution.bands_note` | literal en app/scalp_logic.py:5558 |
| `execution.cost_components_bps` | literal en app/scalp_logic.py:5531 |
| `execution.cost_components_missing` | literal en app/scalp_logic.py:5532 |
| `execution.cost_to_risk` | literal en app/scalp_logic.py:5536 |
| `execution.cost_to_risk_band` | literal en app/scalp_logic.py:5538 |
| `execution.cost_to_target` | literal en app/scalp_logic.py:5535 |
| `execution.cost_to_target_band` | literal en app/scalp_logic.py:5537 |
| `execution.horizon` | literal en app/scalp_logic.py:5527 |
| `execution.inputs` | literal en app/scalp_logic.py:5540 |
| `execution.missing_inputs` | literal en app/scalp_logic.py:5539 |
| `execution.note` | literal en app/scalp_logic.py:5563 |
| `execution.plan_coherence` | literal en app/scalp_logic.py:5555 |
| `execution.plan_incoherencias` | literal en app/scalp_logic.py:5556 |
| `execution.plan_warning` | literal en app/scalp_logic.py:5557 |
| `execution.profile` | literal en app/scalp_logic.py:5525 |
| `execution.profile_label` | literal en app/scalp_logic.py:5526 |
| `execution.risk_bps` | literal en app/scalp_logic.py:5534 |
| `execution.spread_warn_bps` | literal en app/scalp_logic.py:5552 |
| `execution.spread_warning` | literal en app/scalp_logic.py:5551 |
| `execution.status` | literal en app/scalp_logic.py:5528 |
| `execution.target_bps` | literal en app/scalp_logic.py:5533 |
| `execution.total_cost_bps` | literal en app/scalp_logic.py:5530 |
| `execution.verdict` | literal en app/scalp_logic.py:5529 |
| `hypothesis` | literal en app/scalp_logic.py:5229 |
| `invalidations` | literal en app/scalp_logic.py:5253 |
| `label` | literal en app/scalp_logic.py:5236 |
| `note` | literal en app/scalp_logic.py:5261 |
| `pending_conditions` | literal en app/scalp_logic.py:5252 |
| `profile` | literal en app/scalp_logic.py:5241 |
| `profile_coverage_pct` | literal en app/scalp_logic.py:5245 |
| `setup` | literal en app/scalp_logic.py:5232 |
| `setup_evaluation` | literal en app/scalp_logic.py:5235 |
| `setup_evaluation.confirmation_evaluable` | literal en app/setups.py:1440 |
| `setup_evaluation.confirmation_met` | literal en app/setups.py:1441 |
| `setup_evaluation.confirmation_total` | literal en app/setups.py:1439 |
| `setup_evaluation.coverage_pct` | literal en app/setups.py:1435 |
| `setup_evaluation.critical_evaluable` | literal en app/setups.py:1437 |
| `setup_evaluation.critical_met` | literal en app/setups.py:1438 |
| `setup_evaluation.critical_total` | literal en app/setups.py:1436 |
| `setup_evaluation.cumplidos` | literal en app/setups.py:1430 |
| `setup_evaluation.direction` | literal en app/setups.py:1422 |
| `setup_evaluation.direction_label` | literal en app/setups.py:1423 |
| `setup_evaluation.episodio` | literal en app/setups.py:1447 |
| `setup_evaluation.faltantes` | literal en app/setups.py:1431 |
| `setup_evaluation.invalidaciones` | literal en app/setups.py:1428 |
| `setup_evaluation.label` | literal en app/setups.py:1421 |
| `setup_evaluation.min_confirmations` | literal en app/setups.py:1444 |
| `setup_evaluation.min_coverage_pct` | literal en app/setups.py:1445 |
| `setup_evaluation.missing_confirmation` | literal en app/setups.py:1443 |
| `setup_evaluation.missing_critical` | literal en app/setups.py:1442 |
| `setup_evaluation.no_evaluables` | literal en app/setups.py:1429 |
| `setup_evaluation.note` | literal en app/setups.py:1448 |
| `setup_evaluation.pendientes` | literal en app/setups.py:1427 |
| `setup_evaluation.requisitos` | literal en app/setups.py:1426 |
| `setup_evaluation.requisitos_evaluables` | literal en app/setups.py:1433 |
| `setup_evaluation.requisitos_totales` | literal en app/setups.py:1432 |
| `setup_evaluation.setup` | literal en app/setups.py:1420 |
| `setup_evaluation.state` | literal en app/setups.py:1425 |
| `setup_evaluation.thesis` | literal en app/setups.py:1424 |
| `setup_label` | literal en app/scalp_logic.py:5233 |
| `setup_observables` | literal en app/scalp_logic.py:5254 |
| `setup_state` | literal en app/scalp_logic.py:5234 |
| `setup_zone` | literal en app/scalp_logic.py:5255 |
| `setup_zone.breakout_boundary` | literal en app/scalp_logic.py:5259 |
| `setup_zone.zone_center` | literal en app/scalp_logic.py:5258 |
| `setup_zone.zone_high` | literal en app/scalp_logic.py:5257 |
| `setup_zone.zone_low` | literal en app/scalp_logic.py:5256 |
| `spread_bps` | literal en app/scalp_logic.py:5249 |
| `symbol` | literal en app/rutas/estructura.py:150 |
| `timing` | literal en app/scalp_logic.py:5243 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:221`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:777`
- `data_gap` — `sql/schema.sql:1610`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:114`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:132`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:140`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:147`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:157`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:172`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:190`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:209`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:217`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:226`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:272`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:272`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:30`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:305`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:305`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:42`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:49`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:67`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:87`
- `futures_trades_agg` — `sql/schema.sql:374`, 9 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1723`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:921`
- `futures_trades_realtime` — `sql/schema.sql:357`, 10 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:892`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1516`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1460`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:913`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:114`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:115`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:98`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:26`
- `orderbook_depth` — `sql/schema.sql:430`, 6 columnas
  - la llena `app.scalp_collector._write_ladders` (INSERT) — `app/scalp_collector.py:996`
- `orderbook_snapshot` — `sql/schema.sql:388`, 18 columnas
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1020`
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:964`
- `spot_trades_agg` — `sql/schema.sql:299`, 13 columnas
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:17`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:37`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:66`
- `spot_trades_realtime` — `sql/schema.sql:329`, 10 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:380`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:397`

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

90 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.scalp._slippage_para` — `app/rutas/scalp.py:183`
- `app.rutas.scalp._spread_para` — `app/rutas/scalp.py:171`
- `app.rutas.scalp.tamano_pedido` — `app/rutas/scalp.py:149`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:626`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4673`
- `app.scalp_logic.execution_cost` — `app/scalp_logic.py:5572`
- `app.scalp_logic.hypothesis_evidence` — `app/scalp_logic.py:5080`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1308`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4888`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2596`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:322`
- `app.scalp_logic.setup_confirmation_bundle` — `app/scalp_logic.py:2522`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2433`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6335`
- `app.setups.build_setup_context` — `app/setups.py:1192`
- `app.setups.split_hypothesis` — `app/setups.py:88`

<details><summary>Alcanzables de forma indirecta (73)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:178`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:112`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:684`
- `app.interpretation._barrier_zones` — `app/interpretation.py:779`
- `app.interpretation.number` — `app/interpretation.py:10`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:877`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:45`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.metrics.optional_finite` — `app/metrics.py:83`
- `app.rutas.scalp._foto_de` — `app/rutas/scalp.py:162`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:541`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3255`
- `app.scalp_logic._banda` — `app/scalp_logic.py:5420`
- `app.scalp_logic._bps` — `app/scalp_logic.py:5346`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:107`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:588`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:965`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:975`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:564`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2425`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2590`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:500`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4875`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2623`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2608`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2616`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2653`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4464`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4434`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4446`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:512`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:556`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4645`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4561`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1233`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2376`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2362`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3244`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:81`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:925`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1302`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:147`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:228`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:190`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:5353`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:5429`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4809`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2931`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:171`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:289`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:314`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2870`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2860`
- `app.scalp_logic.walk_book` — `app/scalp_logic.py:5268`
- `app.setups._apertura` — `app/setups.py:815`
- `app.setups._bars_closed_beyond` — `app/setups.py:877`
- `app.setups._breakout_frontier` — `app/setups.py:758`
- `app.setups._gap_in` — `app/setups.py:870`
- `app.setups._last_pivots` — `app/setups.py:996`
- `app.setups._level_defended` — `app/setups.py:1079`
- `app.setups._norm_bars` — `app/setups.py:794`
- `app.setups._obs` — `app/setups.py:733`
- `app.setups._pullback` — `app/setups.py:1003`
- `app.setups._retest_done` — `app/setups.py:960`
- `app.setups._returned_inside` — `app/setups.py:916`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups._structure_event` — `app/setups.py:675`
- `app.setups._tolerance` — `app/setups.py:779`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.episodio` — `app/setups.py:843`
- `app.setups.evaluate_setup` — `app/setups.py:1330`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.setups.setup_observables` — `app/setups.py:1148`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `as_of.isoformat`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/estructura.py:120` | el propio handler |
| 422 | — | `app/rutas/estructura.py:124` | el propio handler |
| 422 | — | `app/rutas/estructura.py:128` | el propio handler |
| 422 | — | `app/rutas/estructura.py:132` | el propio handler |
| 422 | size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000 | `app/rutas/scalp.py:156` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:69`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:95`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:99`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:100` _(+8)_ | `harness/checks/K31-cubos.py:65`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:2` |
| **tests** | `tests/test_duenos_tabla_2_r1.py:27`, `tests/test_l33r_hipotesis_coste.py:292`, `tests/test_l33r_hipotesis_coste.py:306`, `tests/test_v150_desk_snapshot.py:140` | `tests/test_duenos_tabla_2_r1.py:25`, `tests/test_l33r_hipotesis_coste.py:1`, `tests/test_pr22_cvd_semantics.py:745` |

**No la llama el panel**, pero si 16 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['direction', 'entry', 'exchange', 'fee_bps_per_side', 'funding_bps', 'hypothesis', 'order_type', 'profile', 'setup', 'size_usd', 'slippage_bps', 'stop', 'symbol', 'target']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `execution.cost_to_risk`
- `execution.cost_to_risk_band`
- `execution.cost_to_target`
- `execution.cost_to_target_band`

## Capa DECLARADA

**Declarada** en [`declarada/api-hypothesis.md`](../declarada/api-hypothesis.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 67 | **0** | 0 | **67** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.current_nyse_start` | 16 | **0** | 15 ↑ | **16** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 25 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 25 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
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
| _… y 66 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

# `GET /api/hypothesis`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `hypothesis` · `app/rutas/estructura.py:215` (cuerpo hasta la 303) · decorador en la linea 214.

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
| `as_of` | literal en app/rutas/estructura.py:277 |
| `context` | literal en app/scalp_logic.py:5236 |
| `counts` | literal en app/scalp_logic.py:5245 |
| `data_coverage_pct` | literal en app/scalp_logic.py:5238 |
| `direction` | literal en app/scalp_logic.py:5224 |
| `direction_label` | literal en app/scalp_logic.py:5225 |
| `evidence` | literal en app/scalp_logic.py:5244 |
| `evidence.a_favor` | literal en app/scalp_logic.py:5121 |
| `evidence.en_contra` | literal en app/scalp_logic.py:5122 |
| `evidence.neutral` | literal en app/scalp_logic.py:5123 |
| `evidence.no_evaluable` | literal en app/scalp_logic.py:5125 |
| `evidence.pendiente` | literal en app/scalp_logic.py:5124 |
| `execution` | literal en app/scalp_logic.py:5242 |
| `execution.bands_note` | literal en app/scalp_logic.py:5552 |
| `execution.cost_components_bps` | literal en app/scalp_logic.py:5526 |
| `execution.cost_components_missing` | literal en app/scalp_logic.py:5527 |
| `execution.cost_to_risk` | literal en app/scalp_logic.py:5531 |
| `execution.cost_to_risk_band` | literal en app/scalp_logic.py:5533 |
| `execution.cost_to_target` | literal en app/scalp_logic.py:5530 |
| `execution.cost_to_target_band` | literal en app/scalp_logic.py:5532 |
| `execution.horizon` | literal en app/scalp_logic.py:5522 |
| `execution.inputs` | literal en app/scalp_logic.py:5535 |
| `execution.missing_inputs` | literal en app/scalp_logic.py:5534 |
| `execution.note` | literal en app/scalp_logic.py:5557 |
| `execution.plan_coherence` | literal en app/scalp_logic.py:5549 |
| `execution.plan_incoherencias` | literal en app/scalp_logic.py:5550 |
| `execution.plan_warning` | literal en app/scalp_logic.py:5551 |
| `execution.profile` | literal en app/scalp_logic.py:5520 |
| `execution.profile_label` | literal en app/scalp_logic.py:5521 |
| `execution.risk_bps` | literal en app/scalp_logic.py:5529 |
| `execution.spread_warn_bps` | literal en app/scalp_logic.py:5547 |
| `execution.spread_warning` | literal en app/scalp_logic.py:5546 |
| `execution.status` | literal en app/scalp_logic.py:5523 |
| `execution.target_bps` | literal en app/scalp_logic.py:5528 |
| `execution.total_cost_bps` | literal en app/scalp_logic.py:5525 |
| `execution.verdict` | literal en app/scalp_logic.py:5524 |
| `hypothesis` | literal en app/scalp_logic.py:5223 |
| `invalidations` | literal en app/scalp_logic.py:5247 |
| `label` | literal en app/scalp_logic.py:5230 |
| `note` | literal en app/scalp_logic.py:5255 |
| `pending_conditions` | literal en app/scalp_logic.py:5246 |
| `profile` | literal en app/scalp_logic.py:5235 |
| `profile_coverage_pct` | literal en app/scalp_logic.py:5239 |
| `setup` | literal en app/scalp_logic.py:5226 |
| `setup_evaluation` | literal en app/scalp_logic.py:5229 |
| `setup_evaluation.confirmation_evaluable` | literal en app/setups.py:1448 |
| `setup_evaluation.confirmation_met` | literal en app/setups.py:1449 |
| `setup_evaluation.confirmation_total` | literal en app/setups.py:1447 |
| `setup_evaluation.coverage_pct` | literal en app/setups.py:1443 |
| `setup_evaluation.critical_evaluable` | literal en app/setups.py:1445 |
| `setup_evaluation.critical_met` | literal en app/setups.py:1446 |
| `setup_evaluation.critical_total` | literal en app/setups.py:1444 |
| `setup_evaluation.cumplidos` | literal en app/setups.py:1438 |
| `setup_evaluation.direction` | literal en app/setups.py:1430 |
| `setup_evaluation.direction_label` | literal en app/setups.py:1431 |
| `setup_evaluation.episodio` | literal en app/setups.py:1455 |
| `setup_evaluation.faltantes` | literal en app/setups.py:1439 |
| `setup_evaluation.invalidaciones` | literal en app/setups.py:1436 |
| `setup_evaluation.label` | literal en app/setups.py:1429 |
| `setup_evaluation.min_confirmations` | literal en app/setups.py:1452 |
| `setup_evaluation.min_coverage_pct` | literal en app/setups.py:1453 |
| `setup_evaluation.missing_confirmation` | literal en app/setups.py:1451 |
| `setup_evaluation.missing_critical` | literal en app/setups.py:1450 |
| `setup_evaluation.no_evaluables` | literal en app/setups.py:1437 |
| `setup_evaluation.note` | literal en app/setups.py:1456 |
| `setup_evaluation.pendientes` | literal en app/setups.py:1435 |
| `setup_evaluation.requisitos` | literal en app/setups.py:1434 |
| `setup_evaluation.requisitos_evaluables` | literal en app/setups.py:1441 |
| `setup_evaluation.requisitos_totales` | literal en app/setups.py:1440 |
| `setup_evaluation.setup` | literal en app/setups.py:1428 |
| `setup_evaluation.state` | literal en app/setups.py:1433 |
| `setup_evaluation.thesis` | literal en app/setups.py:1432 |
| `setup_label` | literal en app/scalp_logic.py:5227 |
| `setup_observables` | literal en app/scalp_logic.py:5248 |
| `setup_state` | literal en app/scalp_logic.py:5228 |
| `setup_zone` | literal en app/scalp_logic.py:5249 |
| `setup_zone.breakout_boundary` | literal en app/scalp_logic.py:5253 |
| `setup_zone.zone_center` | literal en app/scalp_logic.py:5252 |
| `setup_zone.zone_high` | literal en app/scalp_logic.py:5251 |
| `setup_zone.zone_low` | literal en app/scalp_logic.py:5250 |
| `spread_bps` | literal en app/scalp_logic.py:5243 |
| `symbol` | literal en app/rutas/estructura.py:276 |
| `timing` | literal en app/scalp_logic.py:5237 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:267`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:978`
- `data_gap` — `sql/schema.sql:1623`, 22 columnas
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
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1817`
- `futures_trades_realtime` — `sql/schema.sql:357`, 10 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:972`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1117`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:26`
- `orderbook_depth` — `sql/schema.sql:430`, 6 columnas
  - la llena `app.scalp_collector._write_ladders` (INSERT) — `app/scalp_collector.py:1078`
- `orderbook_snapshot` — `sql/schema.sql:388`, 18 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:1046`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1110`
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

93 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.scalp._slippage_para` — `app/rutas/scalp.py:185`
- `app.rutas.scalp._spread_para` — `app/rutas/scalp.py:173`
- `app.rutas.scalp.tamano_pedido` — `app/rutas/scalp.py:151`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:629`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4667`
- `app.scalp_logic.execution_cost` — `app/scalp_logic.py:5566`
- `app.scalp_logic.hypothesis_evidence` — `app/scalp_logic.py:5077`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1313`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4882`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2588`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:325`
- `app.scalp_logic.setup_confirmation_bundle` — `app/scalp_logic.py:2514`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2425`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6328`
- `app.setups.build_setup_context` — `app/setups.py:1200`
- `app.setups.split_hypothesis` — `app/setups.py:88`

<details><summary>Alcanzables de forma indirecta (76)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:116`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:143`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:166`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:768`
- `app.interpretation._barrier_zones` — `app/interpretation.py:863`
- `app.interpretation.number` — `app/interpretation.py:12`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:961`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:45`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.metrics.optional_finite` — `app/metrics.py:83`
- `app.rutas.scalp._foto_de` — `app/rutas/scalp.py:164`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:544`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3247`
- `app.scalp_logic._banda` — `app/scalp_logic.py:5414`
- `app.scalp_logic._bps` — `app/scalp_logic.py:5340`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:110`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:591`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:968`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:978`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:567`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2417`
- `app.scalp_logic._evento_hasta` — `app/scalp_logic.py:4456`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2582`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:503`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4869`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2615`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2600`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2608`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2645`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4462`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4426`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4438`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:515`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:559`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4639`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4559`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1236`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2375`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2361`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3236`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:84`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:928`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1307`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:150`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:231`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:193`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:5347`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:5423`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4803`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2931`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:174`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:292`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:317`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2872`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2852`
- `app.scalp_logic.walk_book` — `app/scalp_logic.py:5262`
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
| 422 | — | `app/rutas/estructura.py:246` | el propio handler |
| 422 | — | `app/rutas/estructura.py:250` | el propio handler |
| 422 | — | `app/rutas/estructura.py:254` | el propio handler |
| 422 | — | `app/rutas/estructura.py:258` | el propio handler |
| 422 | size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000 | `app/rutas/scalp.py:158` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:72`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:98`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:102`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:103` _(+8)_ | `harness/checks/K31-cubos.py:65`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:2` |
| **tests** | `tests/test_duenos_tabla_2_r1.py:27`, `tests/test_l33n_coste_no_finito.py:128`, `tests/test_l33r_hipotesis_coste.py:292`, `tests/test_l33r_hipotesis_coste.py:306` _(+1)_ | `tests/test_duenos_tabla_2_r1.py:25`, `tests/test_l33n_coste_no_finito.py:3`, `tests/test_l33r_hipotesis_coste.py:1`, `tests/test_pr22_cvd_semantics.py:746` |

**No la llama el panel**, pero si 17 linea(s) de codigo fuera de el.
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
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 0 | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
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
| _… y 69 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

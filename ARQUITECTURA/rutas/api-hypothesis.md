# `GET /api/hypothesis`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `hypothesis` · `app/rutas/estructura.py:104` (cuerpo hasta la 195) · decorador en la linea 103.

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
| `as_of` | literal en app/rutas/estructura.py:169 |
| `context` | literal en app/scalp_logic.py:4744 |
| `counts` | literal en app/scalp_logic.py:4753 |
| `data_coverage_pct` | literal en app/scalp_logic.py:4746 |
| `direction` | literal en app/scalp_logic.py:4732 |
| `direction_label` | literal en app/scalp_logic.py:4733 |
| `evidence` | literal en app/scalp_logic.py:4752 |
| `evidence.a_favor` | literal en app/scalp_logic.py:4629 |
| `evidence.en_contra` | literal en app/scalp_logic.py:4630 |
| `evidence.neutral` | literal en app/scalp_logic.py:4631 |
| `evidence.no_evaluable` | literal en app/scalp_logic.py:4633 |
| `evidence.pendiente` | literal en app/scalp_logic.py:4632 |
| `execution` | literal en app/scalp_logic.py:4750 |
| `execution.bands_note` | literal en app/scalp_logic.py:5060 |
| `execution.cost_components_bps` | literal en app/scalp_logic.py:5034 |
| `execution.cost_components_missing` | literal en app/scalp_logic.py:5035 |
| `execution.cost_to_risk` | literal en app/scalp_logic.py:5039 |
| `execution.cost_to_risk_band` | literal en app/scalp_logic.py:5041 |
| `execution.cost_to_target` | literal en app/scalp_logic.py:5038 |
| `execution.cost_to_target_band` | literal en app/scalp_logic.py:5040 |
| `execution.horizon` | literal en app/scalp_logic.py:5030 |
| `execution.inputs` | literal en app/scalp_logic.py:5043 |
| `execution.missing_inputs` | literal en app/scalp_logic.py:5042 |
| `execution.note` | literal en app/scalp_logic.py:5065 |
| `execution.plan_coherence` | literal en app/scalp_logic.py:5057 |
| `execution.plan_incoherencias` | literal en app/scalp_logic.py:5058 |
| `execution.plan_warning` | literal en app/scalp_logic.py:5059 |
| `execution.profile` | literal en app/scalp_logic.py:5028 |
| `execution.profile_label` | literal en app/scalp_logic.py:5029 |
| `execution.risk_bps` | literal en app/scalp_logic.py:5037 |
| `execution.spread_warn_bps` | literal en app/scalp_logic.py:5055 |
| `execution.spread_warning` | literal en app/scalp_logic.py:5054 |
| `execution.status` | literal en app/scalp_logic.py:5031 |
| `execution.target_bps` | literal en app/scalp_logic.py:5036 |
| `execution.total_cost_bps` | literal en app/scalp_logic.py:5033 |
| `execution.verdict` | literal en app/scalp_logic.py:5032 |
| `hypothesis` | literal en app/scalp_logic.py:4731 |
| `invalidations` | literal en app/scalp_logic.py:4755 |
| `label` | literal en app/scalp_logic.py:4738 |
| `note` | literal en app/scalp_logic.py:4763 |
| `pending_conditions` | literal en app/scalp_logic.py:4754 |
| `profile` | literal en app/scalp_logic.py:4743 |
| `profile_coverage_pct` | literal en app/scalp_logic.py:4747 |
| `setup` | literal en app/scalp_logic.py:4734 |
| `setup_evaluation` | literal en app/scalp_logic.py:4737 |
| `setup_evaluation.confirmation_evaluable` | literal en app/setups.py:1480 |
| `setup_evaluation.confirmation_met` | literal en app/setups.py:1481 |
| `setup_evaluation.confirmation_total` | literal en app/setups.py:1479 |
| `setup_evaluation.coverage_pct` | literal en app/setups.py:1475 |
| `setup_evaluation.critical_evaluable` | literal en app/setups.py:1477 |
| `setup_evaluation.critical_met` | literal en app/setups.py:1478 |
| `setup_evaluation.critical_total` | literal en app/setups.py:1476 |
| `setup_evaluation.cumplidos` | literal en app/setups.py:1470 |
| `setup_evaluation.direction` | literal en app/setups.py:1462 |
| `setup_evaluation.direction_label` | literal en app/setups.py:1463 |
| `setup_evaluation.episodio` | literal en app/setups.py:1487 |
| `setup_evaluation.faltantes` | literal en app/setups.py:1471 |
| `setup_evaluation.invalidaciones` | literal en app/setups.py:1468 |
| `setup_evaluation.label` | literal en app/setups.py:1461 |
| `setup_evaluation.min_confirmations` | literal en app/setups.py:1484 |
| `setup_evaluation.min_coverage_pct` | literal en app/setups.py:1485 |
| `setup_evaluation.missing_confirmation` | literal en app/setups.py:1483 |
| `setup_evaluation.missing_critical` | literal en app/setups.py:1482 |
| `setup_evaluation.no_evaluables` | literal en app/setups.py:1469 |
| `setup_evaluation.note` | literal en app/setups.py:1488 |
| `setup_evaluation.pendientes` | literal en app/setups.py:1467 |
| `setup_evaluation.requisitos` | literal en app/setups.py:1466 |
| `setup_evaluation.requisitos_evaluables` | literal en app/setups.py:1473 |
| `setup_evaluation.requisitos_totales` | literal en app/setups.py:1472 |
| `setup_evaluation.setup` | literal en app/setups.py:1460 |
| `setup_evaluation.state` | literal en app/setups.py:1465 |
| `setup_evaluation.thesis` | literal en app/setups.py:1464 |
| `setup_label` | literal en app/scalp_logic.py:4735 |
| `setup_observables` | literal en app/scalp_logic.py:4756 |
| `setup_state` | literal en app/scalp_logic.py:4736 |
| `setup_zone` | literal en app/scalp_logic.py:4757 |
| `setup_zone.breakout_boundary` | literal en app/scalp_logic.py:4761 |
| `setup_zone.zone_center` | literal en app/scalp_logic.py:4760 |
| `setup_zone.zone_high` | literal en app/scalp_logic.py:4759 |
| `setup_zone.zone_low` | literal en app/scalp_logic.py:4758 |
| `spread_bps` | literal en app/scalp_logic.py:4751 |
| `symbol` | literal en app/rutas/estructura.py:168 |
| `timing` | literal en app/scalp_logic.py:4745 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1288`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:399`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:602`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:641`
- `data_gap` — `sql/schema.sql:1623`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:115`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:133`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:141`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:148`
  - la llena `app.datos.data_gap.apunta_intento_fichero` (UPDATE) — `app/datos/data_gap.py:159`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:170`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:203`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:232`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:254`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:262`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:273`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:283`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:292`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:302`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:313`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:461`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:473`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:491`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:505`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:512`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:550`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:558`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:565`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:575`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:582`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:592`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:601`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:602`
  - la llena `app.datos.data_gap.declara_libro_parado` (INSERT) — `app/datos/data_gap.py:626`
  - la llena `app.datos.data_gap.adjunta_prueba` (UPDATE) — `app/datos/data_gap.py:638`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:645`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`
- `futures_trades_agg` — `sql/schema.sql:374`, 11 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1849`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:838`
  - la llena `app.scalp_collector._write_enteros` (INSERT) — `app/scalp_collector.py:867`
- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:805`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1511`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`
- `orderbook_depth` — `sql/schema.sql:430`, 6 columnas
  - la llena `app.scalp_collector._write_ladders` (INSERT) — `app/scalp_collector.py:950`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:918`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:982`
- `spot_trades_agg` — `sql/schema.sql:299`, 15 columnas
  - la llena `app.datos.spot_trades_agg.repone_cortos_de_60` (UPDATE) — `app/datos/spot_trades_agg.py:109`
  - la llena `app.datos.spot_trades_agg.da_por_enteros` (UPDATE) — `app/datos/spot_trades_agg.py:123`
  - la llena `app.datos.spot_trades_agg.devuelve` (DELETE) — `app/datos/spot_trades_agg.py:130`
  - la llena `app.datos.spot_trades_agg.devuelve` (INSERT) — `app/datos/spot_trades_agg.py:132`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:135`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:22`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:86`
- `spot_trades_realtime` — `sql/schema.sql:329`, 11 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:484`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:504`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `agg_cov`
- `agg_span`
- `baseline`
- `c0.agg_hi`
- `cerrado`
- `choice`
- `choice1`
- `edges`
- `exchanges`
- `filas`
- `fut_1m`
- `fut_1min`
- `fut_3m`
- `fut_px`
- `h.ts`
- `minutos`
- `now`
- `parts`
- `price`
- `r`
- `recent`
- `requested`
- `required`
- `rt_span`
- `source`
- `spot_1min`
- `spot_3m`
- `spot_px`
- `tramo`
- `ts`

## Funciones que la componen

135 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.scalp._slippage_para` — `app/rutas/scalp.py:205`
- `app.rutas.scalp._spread_para` — `app/rutas/scalp.py:193`
- `app.rutas.scalp.orden_con_sentido` — `app/rutas/scalp.py:156`
- `app.rutas.scalp.tamano_pedido` — `app/rutas/scalp.py:171`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:694`
- `app.scalp_logic.execution_cost` — `app/scalp_logic.py:5074`
- `app.scalp_logic.hypothesis_evidence` — `app/scalp_logic.py:4585`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1360`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4390`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2373`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:360`
- `app.scalp_logic.setup_confirmation_bundle` — `app/scalp_logic.py:2299`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2209`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:5785`
- `app.setups.build_setup_context` — `app/setups.py:1225`
- `app.setups.split_hypothesis` — `app/setups.py:88`
- `app.ventana_corta.matriz` — `app/ventana_corta.py:66`

<details><summary>Alcanzables de forma indirecta (117)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
- `app.direccion.cierre_de_la_ultima` — `app/direccion.py:73`
- `app.direccion.esta_rota` — `app/direccion.py:78`
- `app.direccion.quita_la_cruzada` — `app/direccion.py:84`
- `app.direccion.reparto_por_ancla` — `app/direccion.py:62`
- `app.edad._vela` — `app/edad.py:35`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.sin_precio` — `app/edad.py:39`
- `app.edad.vela_actual` — `app/edad.py:22`
- `app.edad.vela_cerrada` — `app/edad.py:28`
- `app.flujo_ventana._al_minuto` — `app/flujo_ventana.py:93`
- `app.flujo_ventana._cubos` — `app/flujo_ventana.py:234`
- `app.flujo_ventana._lee` — `app/flujo_ventana.py:277`
- `app.flujo_ventana._por_bolsa` — `app/flujo_ventana.py:392`
- `app.flujo_ventana._principios` — `app/flujo_ventana.py:326`
- `app.flujo_ventana.desde_minuto` — `app/flujo_ventana.py:266`
- `app.flujo_ventana.evento_hasta` — `app/flujo_ventana.py:58`
- `app.flujo_ventana.flujo` — `app/flujo_ventana.py:443`
- `app.flujo_ventana.juzga` — `app/flujo_ventana.py:345`
- `app.flujo_ventana.suma` — `app/flujo_ventana.py:420`
- `app.flujo_ventana.ultimo_cubo` — `app/flujo_ventana.py:65`
- `app.giros._de_un_lado` — `app/giros.py:23`
- `app.giros.giros` — `app/giros.py:36`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:1139`
- `app.interpretation._barrier_zones` — `app/interpretation.py:1234`
- `app.interpretation._por_rechazo` — `app/interpretation.py:1332`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:1339`
- `app.llegada.minutos` — `app/llegada.py:46`
- `app.llegada.tope_minutos` — `app/llegada.py:41`
- `app.llegada.ultima_escrita` — `app/llegada.py:24`
- `app.medidas_precio._entera` — `app/medidas_precio.py:53`
- `app.medidas_precio._inicio` — `app/medidas_precio.py:47`
- `app.medidas_precio._media` — `app/medidas_precio.py:71`
- `app.medidas_precio._numero` — `app/medidas_precio.py:40`
- `app.medidas_precio.atr` — `app/medidas_precio.py:77`
- `app.medidas_precio.rangos_verdaderos` — `app/medidas_precio.py:58`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.current_nyse_start` — `app/metrics.py:66`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.metrics.segundos_cubiertos_sql` — `app/metrics.py:49`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_ventana` — `app/oi_monedas.py:79`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.cambio_pct_sql` — `app/oi_monedas.py:69`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.monedas_sql` — `app/oi_monedas.py:63`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.presion.presion_viva` — `app/presion.py:34`
- `app.rutas.scalp._foto_de` — `app/rutas/scalp.py:184`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:1033`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:609`
- `app.scalp_logic._banda` — `app/scalp_logic.py:4922`
- `app.scalp_logic._bps` — `app/scalp_logic.py:4848`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:146`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:656`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1014`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:632`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2204`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2367`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:568`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4377`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2400`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2385`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2393`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2433`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:580`
- `app.scalp_logic._marcos_en_conflicto` — `app/scalp_logic.py:4370`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:624`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4171`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:5769`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4092`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1283`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2162`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:120`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1354`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:185`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:266`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:228`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:4855`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4182`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:4931`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4303`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2689`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:209`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4048`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:327`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:352`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2664`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2644`
- `app.scalp_logic.walk_book` — `app/scalp_logic.py:4770`
- `app.setups._apertura` — `app/setups.py:842`
- `app.setups._bars_closed_beyond` — `app/setups.py:904`
- `app.setups._breakout_frontier` — `app/setups.py:785`
- `app.setups._gap_in` — `app/setups.py:897`
- `app.setups._last_pivots` — `app/setups.py:1028`
- `app.setups._level_defended` — `app/setups.py:1111`
- `app.setups._norm_bars` — `app/setups.py:821`
- `app.setups._obs` — `app/setups.py:760`
- `app.setups._pullback` — `app/setups.py:1035`
- `app.setups._retest_done` — `app/setups.py:987`
- `app.setups._returned_inside` — `app/setups.py:943`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups._structure_event` — `app/setups.py:694`
- `app.setups._tolerance` — `app/setups.py:806`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.episodio` — `app/setups.py:870`
- `app.setups.evaluate_setup` — `app/setups.py:1370`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.setups.setup_observables` — `app/setups.py:1180`
- `app.ventana_corta.a_la_lectura` — `app/ventana_corta.py:48`
- `app.ventana_corta.fin_servido` — `app/ventana_corta.py:38`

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
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | — | `app/rutas/estructura.py:138` | el propio handler |
| 422 | — | `app/rutas/estructura.py:142` | el propio handler |
| 422 | — | `app/rutas/estructura.py:146` | el propio handler |
| 422 | — | `app/rutas/estructura.py:150` | el propio handler |
| 422 | — | `app/rutas/scalp.py:162` | una funcion de su cierre |
| 422 | — | `app/rutas/scalp.py:165` | una funcion de su cierre |
| 422 | — | `app/rutas/scalp.py:168` | una funcion de su cierre |
| 422 | size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000 | `app/rutas/scalp.py:178` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:72`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:98`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:102`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:103` _(+8)_ | `harness/checks/K31-cubos.py:65`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:2` |
| **tests** | `tests/test_l33n_coste_no_finito.py:128`, `tests/test_l33r_hipotesis_coste.py:295`, `tests/test_l33r_hipotesis_coste.py:309`, `tests/test_v150_desk_snapshot.py:140` | `tests/test_l33n_coste_no_finito.py:3`, `tests/test_l33r_hipotesis_coste.py:1`, `tests/test_pr22_cvd_semantics.py:740` |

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
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 52 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.metrics.cobertura_suficiente` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.llegada.minutos` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-llegada.md) |
| `app.llegada.tope_minutos` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-llegada.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 111 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

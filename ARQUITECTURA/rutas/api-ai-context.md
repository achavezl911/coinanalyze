# `GET /api/ai/context`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `ai_context` · `app/rutas/operacion.py:112` (cuerpo hasta la 126) · decorador en la linea 111.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `profile` | `str` | `'default'` | no |
| `bucket_bps` | `Annotated[int, Query(ge=1, le=100)]` | `10` | no |

## Campos que publica

52 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `absorption` | literal en app/ai_context.py:1088 |
| `asset` | literal en app/ai_context.py:1040 |
| `basis` | literal en app/ai_context.py:1093 |
| `build_finished_at` | asignado en app/ai_context.py:1140 |
| `build_started_at` | asignado en app/ai_context.py:1139 |
| `context_metadata` | literal en app/ai_context.py:1094 |
| `cross_asset` | literal en app/ai_context.py:1060 |
| `cvd_matrix` | literal en app/ai_context.py:1054 |
| `cvd_swing_90d` | literal en app/ai_context.py:1046 |
| `daily_history` | asignado en app/ai_context.py:1125 |
| `data_confidence` | literal en app/ai_context.py:1041 |
| `data_quality` | literal en app/ai_context.py:1095 |
| `delta_matrix` | literal en app/ai_context.py:1047 |
| `divergences` | literal en app/ai_context.py:1107 |
| `envelope_cut` | literal en app/ai_context.py:1018 |
| `external_macro_context` | literal en app/ai_context.py:1106 |
| `feed_quality` | literal en app/ai_context.py:1102 |
| `funding_context` | literal en app/ai_context.py:1061 |
| `generated_at` | literal en app/ai_context.py:1037 |
| `interpretation_prompt` | literal en app/ai_context.py:1006 |
| `liq_burst` | literal en app/ai_context.py:1110 |
| `liquidation_levels` | literal en app/ai_context.py:1111 |
| `liquidation_map` | literal en app/ai_context.py:1062 |
| `local_alerts` | literal en app/ai_context.py:1045 |
| `macro_context` | literal en app/ai_context.py:1105 |
| `market_impact` | literal en app/ai_context.py:1072 |
| `market_memory_2y` | literal en app/ai_context.py:1065 |
| `market_structure` | literal en app/ai_context.py:1051 |
| `oi_context` | literal en app/ai_context.py:1057 |
| `operator_read` | literal en app/ai_context.py:1044 |
| `orderbook` | literal en app/ai_context.py:1050 |
| `passive_flow` | literal en app/ai_context.py:1055 |
| `positioning` | literal en app/ai_context.py:1077 |
| `price_barriers` | literal en app/ai_context.py:1064 |
| `profile` | literal en app/ai_context.py:1038 |
| `recent_signals` | asignado en app/ai_context.py:1123 |
| `reference_levels` | literal en app/ai_context.py:1059 |
| `rough_token_estimate` | asignado en app/ai_context.py:1141 |
| `scalp` | literal en app/ai_context.py:1043 |
| `scalp_liquidations` | literal en app/ai_context.py:1092 |
| `schema_version` | literal en app/ai_context.py:1005 |
| `setup` | asignado en app/ai_context.py:1121 |
| `snapshot` | literal en app/ai_context.py:1042 |
| `structure_detail` | literal en app/ai_context.py:1053 |
| `structure_horizons` | literal en app/ai_context.py:1052 |
| `swing_score` | asignado en app/ai_context.py:1128 |
| `symbol` | literal en app/ai_context.py:1039 |
| `trend_matrix` | literal en app/ai_context.py:1056 |
| `verdict_history` | asignado en app/ai_context.py:1127 |
| `volatility` | literal en app/ai_context.py:1058 |
| `volume_profile` | literal en app/ai_context.py:1063 |
| `wyckoff` | literal en app/ai_context.py:1078 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- una clave del objeto es una expresion, no un literal

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1106`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:304`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:485`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:524`
- `daily_verdict_outcome` — `sql/schema.sql:2633`, 10 columnas
  - la llena `app.daily_agg.materialize_daily_verdict_outcomes` (INSERT) — `app/daily_agg.py:868`
- `daily_verdict_snapshot` — `sql/schema.sql:1304`, 26 columnas
  - la llena `app.daily_agg.persist_verdicts` (INSERT) — `app/daily_agg.py:711`
- `data_gap` — `sql/schema.sql:1623`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:115`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:133`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:141`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:148`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:158`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:183`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:211`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:233`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:241`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:252`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:262`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:271`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:281`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:292`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:338`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:338`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:371`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:371`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:435`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:447`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:464`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:478`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:485`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:523`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:531`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:538`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:548`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:555`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:565`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:574`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:575`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:596`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`
- `external_macro_observation` — `sql/schema.sql:1434`, 5 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:1305`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:1326`
- `funding_rate` — `sql/schema.sql:247`, 7 columnas
  - la llena `app.datos.funding_rate.upsert` (INSERT) — `app/datos/funding_rate.py:16`
  - la llena `app.datos.funding_rate.retencion` (DELETE) — `app/datos/funding_rate.py:26`
- `futures_trades_agg` — `sql/schema.sql:374`, 11 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1764`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:831`
  - la llena `app.scalp_collector._write_enteros` (INSERT) — `app/scalp_collector.py:860`
- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:798`
- `liquidations` — `sql/schema.sql:275`, 5 columnas
  - la llena `app.datos.liquidations.upsert` (INSERT) — `app/datos/liquidations.py:16`
  - la llena `app.datos.liquidations.retencion` (DELETE) — `app/datos/liquidations.py:23`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `long_short_ratio` — `sql/schema.sql:288`, 6 columnas
  - la llena `app.datos.long_short_ratio.upsert` (INSERT) — `app/datos/long_short_ratio.py:16`
  - la llena `app.datos.long_short_ratio.retencion` (DELETE) — `app/datos/long_short_ratio.py:23`
  - la llena `app.datos.long_short_ratio.quita` (DELETE) — `app/datos/long_short_ratio.py:32`
- `macro_event` — `sql/schema.sql:1445`, 6 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:1316`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:1329`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1285`
- `metrics_snapshot` — `sql/schema.sql:1150`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:116`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:252`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:262`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:290`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:291`
- `oi_bybit` — `sql/schema.sql:198`, 7 columnas
  - la llena `app.datos.oi_bybit.upsert` (INSERT) — `app/datos/oi_bybit.py:16`
  - la llena `app.datos.oi_bybit.repone` (INSERT) — `app/datos/oi_bybit.py:27`
  - la llena `app.datos.oi_bybit.quita` (DELETE) — `app/datos/oi_bybit.py:35`
  - la llena `app.datos.oi_bybit.retencion` (DELETE) — `app/datos/oi_bybit.py:43`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:911`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:975`
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:547`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:603`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:676`
- `predicted_funding_rate` — `sql/schema.sql:261`, 7 columnas
  - la llena `app.datos.predicted_funding_rate.upsert` (INSERT) — `app/datos/predicted_funding_rate.py:16`
  - la llena `app.datos.predicted_funding_rate.retencion` (DELETE) — `app/datos/predicted_funding_rate.py:26`
- `scalp_signal_snapshot` — `sql/schema.sql:487`, 16 columnas
  - la llena `app.scalp_collector.persist_scalp_signals` (INSERT) — `app/scalp_collector.py:1559`
- `spot_trades_agg` — `sql/schema.sql:299`, 15 columnas
  - la llena `app.datos.spot_trades_agg.repone_cortos_de_60` (UPDATE) — `app/datos/spot_trades_agg.py:105`
  - la llena `app.datos.spot_trades_agg.da_por_enteros` (UPDATE) — `app/datos/spot_trades_agg.py:119`
  - la llena `app.datos.spot_trades_agg.devuelve` (DELETE) — `app/datos/spot_trades_agg.py:126`
  - la llena `app.datos.spot_trades_agg.devuelve` (INSERT) — `app/datos/spot_trades_agg.py:128`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:131`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:19`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:46`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:46`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:82`
- `spot_trades_realtime` — `sql/schema.sql:329`, 11 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:483`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:503`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `agg_cov`
- `agg_span`
- `c0.agg_hi`
- `cerrado`
- `choice`
- `choice1`
- `edges`
- `exchanges`
- `max`
- `now`
- `parts`
- `r`
- `requested`
- `required`
- `rt_span`
- `selected`
- `source`
- `ts`

## Funciones que la componen

231 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.ai_context.build_ai_symbol_context` — `app/ai_context.py:955`
- `app.ai_context.normalize_profile` — `app/ai_context.py:234`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`

<details><summary>Alcanzables de forma indirecta (228)</summary>

- `app.ai_context._armar_sobre` — `app/ai_context.py:973`
- `app.ai_context._corte_unico` — `app/ai_context.py:919`
- `app.ai_context._round_number` — `app/ai_context.py:241`
- `app.ai_context.build_operator_read` — `app/ai_context.py:808`
- `app.ai_context.compact_dict` — `app/ai_context.py:268`
- `app.ai_context.compact_value` — `app/ai_context.py:252`
- `app.ai_context.daily_data` — `app/ai_context.py:320`
- `app.ai_context.daily_history` — `app/ai_context.py:426`
- `app.ai_context.data_confidence_row` — `app/ai_context.py:579`
- `app.ai_context.field_disambiguation` — `app/ai_context.py:89`
- `app.ai_context.latest_orderbook` — `app/ai_context.py:741`
- `app.ai_context.latest_snapshot` — `app/ai_context.py:313`
- `app.ai_context.liquidation_levels` — `app/ai_context.py:769`
- `app.ai_context.local_alerts` — `app/ai_context.py:861`
- `app.ai_context.orderbook_freshness` — `app/ai_context.py:729`
- `app.ai_context.quality_score` — `app/ai_context.py:665`
- `app.ai_context.recent_signals` — `app/ai_context.py:753`
- `app.ai_context.rough_token_estimate` — `app/ai_context.py:298`
- `app.ai_context.sin_perder_los_nulos` — `app/ai_context.py:279`
- `app.ai_context.verdict_history` — `app/ai_context.py:525`
- `app.config.get_settings` — `app/config.py:456`
- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.daily_agg.liquidaciones_que_faltan` — `app/daily_agg.py:216`
- `app.daily_agg.sesiones_por_version` — `app/daily_agg.py:106`
- `app.daily_agg.versiones_de_veredicto` — `app/daily_agg.py:97`
- `app.data_gaps._anula_diario` — `app/data_gaps.py:1872`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._huecos_diarios` — `app/data_gaps.py:1856`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.data_gaps.enmascara_diario` — `app/data_gaps.py:1914`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.data_gaps.ventana_de_sesion` — `app/data_gaps.py:1893`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:184`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:217`
- `app.db._ingest_required_max_ages` — `app/db.py:49`
- `app.db.ai_context_required_max_ages` — `app/db.py:65`
- `app.db.estado_de_latido` — `app/db.py:172`
- `app.db.required_heartbeat_failures` — `app/db.py:187`
- `app.external_macro._acaban_antes` — `app/external_macro.py:751`
- `app.external_macro._btc_return_5d` — `app/external_macro.py:784`
- `app.external_macro._calendario_hasta` — `app/external_macro.py:740`
- `app.external_macro._direction` — `app/external_macro.py:798`
- `app.external_macro._metric` — `app/external_macro.py:816`
- `app.external_macro._pct_change` — `app/external_macro.py:778`
- `app.external_macro._pillar` — `app/external_macro.py:863`
- `app.external_macro._state` — `app/external_macro.py:805`
- `app.external_macro.align_with_internal` — `app/external_macro.py:1107`
- `app.external_macro.build_external_macro_context` — `app/external_macro.py:872`
- `app.external_macro.external_macro_context` — `app/external_macro.py:1134`
- `app.field_disambiguation.build` — `app/field_disambiguation.py:72`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:1048`
- `app.interpretation._barrier_zones` — `app/interpretation.py:1143`
- `app.interpretation._consecutive_run` — `app/interpretation.py:621`
- `app.interpretation._cvd_calendar` — `app/interpretation.py:646`
- `app.interpretation._cvd_counts` — `app/interpretation.py:661`
- `app.interpretation._cvd_coverage` — `app/interpretation.py:789`
- `app.interpretation._cvd_missing` — `app/interpretation.py:896`
- `app.interpretation._cvd_observation` — `app/interpretation.py:674`
- `app.interpretation._cvd_range` — `app/interpretation.py:742`
- `app.interpretation._cvd_rows` — `app/interpretation.py:635`
- `app.interpretation._cvd_side` — `app/interpretation.py:841`
- `app.interpretation._cvd_vuelve` — `app/interpretation.py:903`
- `app.interpretation._cvd_window_ok` — `app/interpretation.py:667`
- `app.interpretation._flujo_sin_medir` — `app/interpretation.py:148`
- `app.interpretation._memory_features` — `app/interpretation.py:460`
- `app.interpretation._minutos` — `app/interpretation.py:785`
- `app.interpretation._pendiente_corta` — `app/interpretation.py:163`
- `app.interpretation._percentile` — `app/interpretation.py:456`
- `app.interpretation._session_days` — `app/interpretation.py:609`
- `app.interpretation._since` — `app/interpretation.py:916`
- `app.interpretation.cvd_lo_que_falta` — `app/interpretation.py:849`
- `app.interpretation.cvd_swing_read` — `app/interpretation.py:924`
- `app.interpretation.evaluate_setups` — `app/interpretation.py:172`
- `app.interpretation.market_memory_read` — `app/interpretation.py:488`
- `app.interpretation.notas_de_lo_callado` — `app/interpretation.py:244`
- `app.interpretation.number` — `app/interpretation.py:12`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:1241`
- `app.liq_escucha._lectura` — `app/liq_escucha.py:85`
- `app.liq_escucha._silencios` — `app/liq_escucha.py:24`
- `app.liq_escucha._une` — `app/liq_escucha.py:73`
- `app.liq_escucha.rafaga` — `app/liq_escucha.py:111`
- `app.liq_escucha.sin_oir` — `app/liq_escucha.py:103`
- `app.metrics._cuanto_falta` — `app/metrics.py:1069`
- `app.metrics._de_un_feed` — `app/metrics.py:966`
- `app.metrics._margen` — `app/metrics.py:1128`
- `app.metrics._minutos_tocados` — `app/metrics.py:979`
- `app.metrics._pone_margenes` — `app/metrics.py:1140`
- `app.metrics._recordado` — `app/metrics.py:997`
- `app.metrics._recuerda` — `app/metrics.py:991`
- `app.metrics._volumenes` — `app/metrics.py:1077`
- `app.metrics.cobertura_para_leer` — `app/metrics.py:1002`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:55`
- `app.metrics.corte_de_las_liquidaciones` — `app/metrics.py:419`
- `app.metrics.current_nyse_start` — `app/metrics.py:63`
- `app.metrics.enmascara_para_leer` — `app/metrics.py:846`
- `app.metrics.lo_que_mueven` — `app/metrics.py:1117`
- `app.metrics.minutos_que_pueden_faltar` — `app/metrics.py:974`
- `app.metrics.optional_finite` — `app/metrics.py:101`
- `app.metrics.sesiones_con_hueco` — `app/metrics.py:835`
- `app.metrics.session_bounds` — `app/metrics.py:74`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:998`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:545`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3254`
- `app.scalp_logic._beta` — `app/scalp_logic.py:3638`
- `app.scalp_logic._binned` — `app/scalp_logic.py:3650`
- `app.scalp_logic._buckets_observados` — `app/scalp_logic.py:3314`
- `app.scalp_logic._classify_passive` — `app/scalp_logic.py:6175`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:112`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:592`
- `app.scalp_logic._closes_1min` — `app/scalp_logic.py:3233`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:969`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1912`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:979`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:568`
- `app.scalp_logic._cvd_fut_window` — `app/scalp_logic.py:1042`
- `app.scalp_logic._cvd_src` — `app/scalp_logic.py:2957`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2426`
- `app.scalp_logic._evento_hasta` — `app/scalp_logic.py:4464`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`
- `app.scalp_logic._feed_status` — `app/scalp_logic.py:4243`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:504`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2624`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2609`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2617`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2661`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1902`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4470`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4434`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4446`
- `app.scalp_logic._intraday_divergences` — `app/scalp_logic.py:2084`
- `app.scalp_logic._liquidation_feed_quality_status` — `app/scalp_logic.py:4208`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:516`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:560`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4647`
- `app.scalp_logic._oi_coverage` — `app/scalp_logic.py:3326`
- `app.scalp_logic._oi_quadrant` — `app/scalp_logic.py:3276`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1874`
- `app.scalp_logic._pearson` — `app/scalp_logic.py:3625`
- `app.scalp_logic._pivot_structure` — `app/scalp_logic.py:945`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:6327`
- `app.scalp_logic._profile` — `app/scalp_logic.py:3895`
- `app.scalp_logic._realized_vol` — `app/scalp_logic.py:3262`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4567`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1883`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1252`
- `app.scalp_logic._return_stdev_pct` — `app/scalp_logic.py:2071`
- `app.scalp_logic._returns` — `app/scalp_logic.py:3617`
- `app.scalp_logic._sign_vote` — `app/scalp_logic.py:963`
- `app.scalp_logic._slope_pct` — `app/scalp_logic.py:2039`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2384`
- `app.scalp_logic._structure_layer` — `app/scalp_logic.py:1007`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2370`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3243`
- `app.scalp_logic._ultimo_cubo` — `app/scalp_logic.py:2654`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:86`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:929`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1323`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:151`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:232`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:194`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:630`
- `app.scalp_logic.compute_swing_score` — `app/scalp_logic.py:6500`
- `app.scalp_logic.context_metadata` — `app/scalp_logic.py:3992`
- `app.scalp_logic.cross_asset` — `app/scalp_logic.py:3671`
- `app.scalp_logic.cvd_matrix` — `app/scalp_logic.py:3008`
- `app.scalp_logic.data_quality` — `app/scalp_logic.py:4366`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4675`
- `app.scalp_logic.divergence_scan` — `app/scalp_logic.py:2212`
- `app.scalp_logic.feed_quality` — `app/scalp_logic.py:4083`
- `app.scalp_logic.feed_quality_view` — `app/scalp_logic.py:5657`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4811`
- `app.scalp_logic.funding_context` — `app/scalp_logic.py:3718`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2946`
- `app.scalp_logic.horizon_structure` — `app/scalp_logic.py:1772`
- `app.scalp_logic.liquidation_burst` — `app/scalp_logic.py:1829`
- `app.scalp_logic.liquidation_map` — `app/scalp_logic.py:3790`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:175`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:1952`
- `app.scalp_logic.market_impact` — `app/scalp_logic.py:5892`
- `app.scalp_logic.market_memory` — `app/scalp_logic.py:1753`
- `app.scalp_logic.market_structure` — `app/scalp_logic.py:1062`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4523`
- `app.scalp_logic.metric_quality` — `app/scalp_logic.py:4272`
- `app.scalp_logic.oi_context` — `app/scalp_logic.py:3345`
- `app.scalp_logic.passive_flow` — `app/scalp_logic.py:6208`
- `app.scalp_logic.positioning_context` — `app/scalp_logic.py:5997`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1329`
- `app.scalp_logic.reference_levels` — `app/scalp_logic.py:3523`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`
- `app.scalp_logic.scalp_absorption` — `app/scalp_logic.py:5700`
- `app.scalp_logic.scalp_basis` — `app/scalp_logic.py:5854`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:293`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:326`
- `app.scalp_logic.scalp_liquidations` — `app/scalp_logic.py:5793`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:318`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2887`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2867`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2434`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6342`
- `app.scalp_logic.volatility_context` — `app/scalp_logic.py:3473`
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3932`
- `app.scalp_logic.wyckoff_context` — `app/scalp_logic.py:1700`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.wyckoff._atr_abs` — `app/wyckoff.py:188`
- `app.wyckoff._bar_date` — `app/wyckoff.py:47`
- `app.wyckoff._bias_read` — `app/wyckoff.py:271`
- `app.wyckoff._candidate_rank` — `app/wyckoff.py:88`
- `app.wyckoff._clamp` — `app/wyckoff.py:30`
- `app.wyckoff._clean_bars` — `app/wyckoff.py:59`
- `app.wyckoff._events` — `app/wyckoff.py:202`
- `app.wyckoff._phase` — `app/wyckoff.py:410`
- `app.wyckoff._quantile` — `app/wyckoff.py:34`
- `app.wyckoff._range_bounds` — `app/wyckoff.py:71`
- `app.wyckoff._session_date` — `app/wyckoff.py:259`
- `app.wyckoff._signed_balance` — `app/wyckoff.py:183`
- `app.wyckoff.detect_latest_range` — `app/wyckoff.py:104`
- `app.wyckoff.wyckoff_auto_read` — `app/wyckoff.py:456`
- `app.zones._atr_abs` — `app/zones.py:546`
- `app.zones._edge_episodes` — `app/zones.py:526`
- `app.zones._ols_slope` — `app/zones.py:498`
- `app.zones._rotations` — `app/zones.py:510`
- `app.zones.range_validate_read` — `app/zones.py:562`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `Query`
- `request.app.state.pool.acquire`
- `str`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | — | `app/rutas/operacion.py:122` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K101-un-nombre-dos-cosas.sh:126`, `harness/checks/K101-un-nombre-dos-cosas.sh:207`, `harness/checks/K102-mesa.py:681`, `harness/checks/K102-mesa.py:719` _(+30)_ | `harness/checks/K101-un-nombre-dos-cosas.sh:26`, `harness/checks/K102-control.bash:977`, `harness/checks/K102-mesa.py:676`, `harness/checks/K31-eslabon5.sh:60` _(+10)_ |
| **panel** | `static/js/02-canal.js:40`, `static/js/02-canal.js:69`, `static/js/10-contexto-y-estructura.js:929`, `static/js/10-contexto-y-estructura.js:954` _(+7)_ | — |
| **panel-html** | `static/index.html:85` | — |
| **tests** | `tests/js/panel_sobre.test.js:96`, `tests/test_bot.py:343`, `tests/test_bot_estructura.py:137`, `tests/test_compara_rutas.py:63` _(+8)_ | `tests/test_compara_rutas.py:7`, `tests/test_compara_rutas.py:179`, `tests/test_compara_rutas.py:370`, `tests/test_compara_rutas.py:481` _(+9)_ |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['bucket_bps', 'profile', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `build_finished_at`
- `build_started_at`
- `generated_at`

## Capa DECLARADA

**Declarada** en [`declarada/api-ai-context.md`](../declarada/api-ai-context.md) — pregunta del trader,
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
| `app.config.get_settings` | 3 | **0** | 54 ↑ | **3** | [impacto](../impacto/app-config.md) |
| `app.metrics.session_bounds` | 6 | **0** | 54 ↑ | **6** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation.evaluate_setups` | 4 | **0** | 51 ↑ | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 51 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.external_macro._acaban_antes` | 3 | **0** | 35 ↑ | **3** | [impacto](../impacto/app-external_macro.md) |
| `app.external_macro._calendario_hasta` | 3 | **0** | 35 ↑ | **3** | [impacto](../impacto/app-external_macro.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.data_gaps._aware_utc` | 19 | **0** | 19 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 19 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.basis_quality` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.classify_absorption` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.config.realtime_leg_fresh` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-config.md) |
| _… y 207 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

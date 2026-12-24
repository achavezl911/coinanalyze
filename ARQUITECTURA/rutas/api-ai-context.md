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
| `absorption` | literal en app/ai_context.py:1089 |
| `asset` | literal en app/ai_context.py:1041 |
| `basis` | literal en app/ai_context.py:1094 |
| `build_finished_at` | asignado en app/ai_context.py:1141 |
| `build_started_at` | asignado en app/ai_context.py:1140 |
| `context_metadata` | literal en app/ai_context.py:1095 |
| `cross_asset` | literal en app/ai_context.py:1061 |
| `cvd_matrix` | literal en app/ai_context.py:1055 |
| `cvd_swing_90d` | literal en app/ai_context.py:1047 |
| `daily_history` | asignado en app/ai_context.py:1126 |
| `data_confidence` | literal en app/ai_context.py:1042 |
| `data_quality` | literal en app/ai_context.py:1096 |
| `delta_matrix` | literal en app/ai_context.py:1048 |
| `divergences` | literal en app/ai_context.py:1108 |
| `envelope_cut` | literal en app/ai_context.py:1019 |
| `external_macro_context` | literal en app/ai_context.py:1107 |
| `feed_quality` | literal en app/ai_context.py:1103 |
| `funding_context` | literal en app/ai_context.py:1062 |
| `generated_at` | literal en app/ai_context.py:1038 |
| `interpretation_prompt` | literal en app/ai_context.py:1007 |
| `liq_burst` | literal en app/ai_context.py:1111 |
| `liquidation_levels` | literal en app/ai_context.py:1112 |
| `liquidation_map` | literal en app/ai_context.py:1063 |
| `local_alerts` | literal en app/ai_context.py:1046 |
| `macro_context` | literal en app/ai_context.py:1106 |
| `market_impact` | literal en app/ai_context.py:1073 |
| `market_memory_2y` | literal en app/ai_context.py:1066 |
| `market_structure` | literal en app/ai_context.py:1052 |
| `oi_context` | literal en app/ai_context.py:1058 |
| `operator_read` | literal en app/ai_context.py:1045 |
| `orderbook` | literal en app/ai_context.py:1051 |
| `passive_flow` | literal en app/ai_context.py:1056 |
| `positioning` | literal en app/ai_context.py:1078 |
| `price_barriers` | literal en app/ai_context.py:1065 |
| `profile` | literal en app/ai_context.py:1039 |
| `recent_signals` | asignado en app/ai_context.py:1124 |
| `reference_levels` | literal en app/ai_context.py:1060 |
| `rough_token_estimate` | asignado en app/ai_context.py:1142 |
| `scalp` | literal en app/ai_context.py:1044 |
| `scalp_liquidations` | literal en app/ai_context.py:1093 |
| `schema_version` | literal en app/ai_context.py:1006 |
| `setup` | asignado en app/ai_context.py:1122 |
| `snapshot` | literal en app/ai_context.py:1043 |
| `structure_detail` | literal en app/ai_context.py:1054 |
| `structure_horizons` | literal en app/ai_context.py:1053 |
| `swing_score` | asignado en app/ai_context.py:1129 |
| `symbol` | literal en app/ai_context.py:1040 |
| `trend_matrix` | literal en app/ai_context.py:1057 |
| `verdict_history` | asignado en app/ai_context.py:1128 |
| `volatility` | literal en app/ai_context.py:1059 |
| `volume_profile` | literal en app/ai_context.py:1064 |
| `wyckoff` | literal en app/ai_context.py:1079 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- una clave del objeto es una expresion, no un literal

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1177`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:370`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:553`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:592`
- `daily_verdict_outcome` — `sql/schema.sql:2633`, 10 columnas
  - la llena `app.daily_agg.materialize_daily_verdict_outcomes` (INSERT) — `app/daily_agg.py:939`
- `daily_verdict_snapshot` — `sql/schema.sql:1304`, 26 columnas
  - la llena `app.daily_agg.persist_verdicts` (INSERT) — `app/daily_agg.py:782`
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
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1356`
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
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:546`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:602`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:675`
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
- `filas`
- `fut_1m`
- `fut_1min`
- `fut_3m`
- `fut_px`
- `h.ts`
- `max`
- `minutos`
- `now`
- `parts`
- `price`
- `r`
- `requested`
- `required`
- `rt_span`
- `selected`
- `source`
- `spot_1min`
- `spot_3m`
- `spot_px`
- `ts`

## Funciones que la componen

248 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.ai_context.build_ai_symbol_context` — `app/ai_context.py:956`
- `app.ai_context.normalize_profile` — `app/ai_context.py:235`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`

<details><summary>Alcanzables de forma indirecta (245)</summary>

- `app.ai_context._armar_sobre` — `app/ai_context.py:974`
- `app.ai_context._corte_unico` — `app/ai_context.py:920`
- `app.ai_context._round_number` — `app/ai_context.py:242`
- `app.ai_context.build_operator_read` — `app/ai_context.py:809`
- `app.ai_context.compact_dict` — `app/ai_context.py:269`
- `app.ai_context.compact_value` — `app/ai_context.py:253`
- `app.ai_context.daily_data` — `app/ai_context.py:321`
- `app.ai_context.daily_history` — `app/ai_context.py:427`
- `app.ai_context.data_confidence_row` — `app/ai_context.py:580`
- `app.ai_context.field_disambiguation` — `app/ai_context.py:90`
- `app.ai_context.latest_orderbook` — `app/ai_context.py:742`
- `app.ai_context.latest_snapshot` — `app/ai_context.py:314`
- `app.ai_context.liquidation_levels` — `app/ai_context.py:770`
- `app.ai_context.local_alerts` — `app/ai_context.py:862`
- `app.ai_context.orderbook_freshness` — `app/ai_context.py:730`
- `app.ai_context.quality_score` — `app/ai_context.py:666`
- `app.ai_context.recent_signals` — `app/ai_context.py:754`
- `app.ai_context.rough_token_estimate` — `app/ai_context.py:299`
- `app.ai_context.sin_perder_los_nulos` — `app/ai_context.py:280`
- `app.ai_context.verdict_history` — `app/ai_context.py:526`
- `app.config.get_settings` — `app/config.py:456`
- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.daily_agg.liquidaciones_que_faltan` — `app/daily_agg.py:275`
- `app.daily_agg.sesiones_por_version` — `app/daily_agg.py:113`
- `app.daily_agg.versiones_de_veredicto` — `app/daily_agg.py:102`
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
- `app.db._ingest_required_max_ages` — `app/db.py:47`
- `app.db.ai_context_required_max_ages` — `app/db.py:63`
- `app.db.estado_de_latido` — `app/db.py:171`
- `app.db.required_heartbeat_failures` — `app/db.py:186`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
- `app.direccion.cierre_de_la_ultima` — `app/direccion.py:73`
- `app.direccion.esta_rota` — `app/direccion.py:78`
- `app.direccion.lectura_funding` — `app/direccion.py:153`
- `app.direccion.motivo_sin_invalidacion` — `app/direccion.py:119`
- `app.direccion.por_que_estructura` — `app/direccion.py:102`
- `app.direccion.quita_la_cruzada` — `app/direccion.py:84`
- `app.direccion.reparto_por_ancla` — `app/direccion.py:62`
- `app.direccion.voto_estructura` — `app/direccion.py:92`
- `app.direccion.voto_funding` — `app/direccion.py:130`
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
- `app.flujo_ventana._al_minuto` — `app/flujo_ventana.py:86`
- `app.flujo_ventana._cubos` — `app/flujo_ventana.py:224`
- `app.flujo_ventana._lee` — `app/flujo_ventana.py:267`
- `app.flujo_ventana._por_bolsa` — `app/flujo_ventana.py:368`
- `app.flujo_ventana._principios` — `app/flujo_ventana.py:316`
- `app.flujo_ventana.desde_minuto` — `app/flujo_ventana.py:256`
- `app.flujo_ventana.evento_hasta` — `app/flujo_ventana.py:52`
- `app.flujo_ventana.flujo` — `app/flujo_ventana.py:419`
- `app.flujo_ventana.juzga` — `app/flujo_ventana.py:325`
- `app.flujo_ventana.suma` — `app/flujo_ventana.py:396`
- `app.flujo_ventana.totales` — `app/flujo_ventana.py:261`
- `app.flujo_ventana.ultimo_cubo` — `app/flujo_ventana.py:59`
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
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:1038`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:585`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3216`
- `app.scalp_logic._beta` — `app/scalp_logic.py:3600`
- `app.scalp_logic._binned` — `app/scalp_logic.py:3612`
- `app.scalp_logic._buckets_observados` — `app/scalp_logic.py:3276`
- `app.scalp_logic._classify_passive` — `app/scalp_logic.py:6017`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:126`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:632`
- `app.scalp_logic._closes_1min` — `app/scalp_logic.py:3195`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1009`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1946`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:1019`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:608`
- `app.scalp_logic._cvd_fut_window` — `app/scalp_logic.py:1082`
- `app.scalp_logic._cvd_src` — `app/scalp_logic.py:2956`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2460`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2623`
- `app.scalp_logic._feed_status` — `app/scalp_logic.py:4200`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:544`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2656`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2641`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2649`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2689`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1936`
- `app.scalp_logic._intraday_divergences` — `app/scalp_logic.py:2118`
- `app.scalp_logic._liquidation_feed_quality_status` — `app/scalp_logic.py:4165`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:556`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:600`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4500`
- `app.scalp_logic._oi_coverage` — `app/scalp_logic.py:3288`
- `app.scalp_logic._oi_quadrant` — `app/scalp_logic.py:3238`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1908`
- `app.scalp_logic._pearson` — `app/scalp_logic.py:3587`
- `app.scalp_logic._pivot_structure` — `app/scalp_logic.py:985`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:6169`
- `app.scalp_logic._profile` — `app/scalp_logic.py:3852`
- `app.scalp_logic._realized_vol` — `app/scalp_logic.py:3224`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4421`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1917`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1286`
- `app.scalp_logic._return_stdev_pct` — `app/scalp_logic.py:2105`
- `app.scalp_logic._returns` — `app/scalp_logic.py:3579`
- `app.scalp_logic._sign_vote` — `app/scalp_logic.py:1003`
- `app.scalp_logic._slope_pct` — `app/scalp_logic.py:2073`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2418`
- `app.scalp_logic._structure_layer` — `app/scalp_logic.py:1047`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2404`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3205`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:100`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:969`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1357`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:165`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:246`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:208`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:670`
- `app.scalp_logic.compute_swing_score` — `app/scalp_logic.py:6339`
- `app.scalp_logic.context_metadata` — `app/scalp_logic.py:3949`
- `app.scalp_logic.cross_asset` — `app/scalp_logic.py:3633`
- `app.scalp_logic.cvd_matrix` — `app/scalp_logic.py:3007`
- `app.scalp_logic.data_quality` — `app/scalp_logic.py:4323`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4528`
- `app.scalp_logic.divergence_scan` — `app/scalp_logic.py:2246`
- `app.scalp_logic.feed_quality` — `app/scalp_logic.py:4040`
- `app.scalp_logic.feed_quality_view` — `app/scalp_logic.py:5495`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4649`
- `app.scalp_logic.funding_context` — `app/scalp_logic.py:3680`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2945`
- `app.scalp_logic.horizon_structure` — `app/scalp_logic.py:1806`
- `app.scalp_logic.liquidation_burst` — `app/scalp_logic.py:1863`
- `app.scalp_logic.liquidation_map` — `app/scalp_logic.py:3747`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:189`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:1986`
- `app.scalp_logic.market_impact` — `app/scalp_logic.py:5734`
- `app.scalp_logic.market_memory` — `app/scalp_logic.py:1787`
- `app.scalp_logic.market_structure` — `app/scalp_logic.py:1095`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4377`
- `app.scalp_logic.metric_quality` — `app/scalp_logic.py:4229`
- `app.scalp_logic.oi_context` — `app/scalp_logic.py:3307`
- `app.scalp_logic.passive_flow` — `app/scalp_logic.py:6050`
- `app.scalp_logic.positioning_context` — `app/scalp_logic.py:5839`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1363`
- `app.scalp_logic.reference_levels` — `app/scalp_logic.py:3485`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2629`
- `app.scalp_logic.scalp_absorption` — `app/scalp_logic.py:5538`
- `app.scalp_logic.scalp_basis` — `app/scalp_logic.py:5696`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:307`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:340`
- `app.scalp_logic.scalp_liquidations` — `app/scalp_logic.py:5635`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:332`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2920`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2900`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2465`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6184`
- `app.scalp_logic.volatility_context` — `app/scalp_logic.py:3435`
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3889`
- `app.scalp_logic.wyckoff_context` — `app/scalp_logic.py:1734`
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
| **tests** | `tests/js/panel_sobre.test.js:96`, `tests/test_bot.py:343`, `tests/test_bot_estructura.py:137`, `tests/test_compara_rutas.py:63` _(+8)_ | `tests/test_compara_rutas.py:7`, `tests/test_compara_rutas.py:179`, `tests/test_compara_rutas.py:370`, `tests/test_compara_rutas.py:481` _(+8)_ |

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
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.optional_finite` | 15 | **0** | 9 ↑ | **15** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 224 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

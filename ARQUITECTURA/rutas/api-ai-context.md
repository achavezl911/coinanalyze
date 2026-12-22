# `GET /api/ai/context`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `ai_context` · `app/rutas/operacion.py:104` (cuerpo hasta la 118) · decorador en la linea 103.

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
| `absorption` | literal en app/ai_context.py:1071 |
| `asset` | literal en app/ai_context.py:1023 |
| `basis` | literal en app/ai_context.py:1076 |
| `build_finished_at` | asignado en app/ai_context.py:1122 |
| `build_started_at` | asignado en app/ai_context.py:1121 |
| `context_metadata` | literal en app/ai_context.py:1077 |
| `cross_asset` | literal en app/ai_context.py:1043 |
| `cvd_matrix` | literal en app/ai_context.py:1037 |
| `cvd_swing_90d` | literal en app/ai_context.py:1029 |
| `daily_history` | asignado en app/ai_context.py:1107 |
| `data_confidence` | literal en app/ai_context.py:1024 |
| `data_quality` | literal en app/ai_context.py:1078 |
| `delta_matrix` | literal en app/ai_context.py:1030 |
| `divergences` | literal en app/ai_context.py:1090 |
| `envelope_cut` | literal en app/ai_context.py:1001 |
| `external_macro_context` | literal en app/ai_context.py:1089 |
| `feed_quality` | literal en app/ai_context.py:1085 |
| `funding_context` | literal en app/ai_context.py:1044 |
| `generated_at` | literal en app/ai_context.py:1020 |
| `interpretation_prompt` | literal en app/ai_context.py:989 |
| `liq_burst` | literal en app/ai_context.py:1093 |
| `liquidation_levels` | literal en app/ai_context.py:1094 |
| `liquidation_map` | literal en app/ai_context.py:1045 |
| `local_alerts` | literal en app/ai_context.py:1028 |
| `macro_context` | literal en app/ai_context.py:1088 |
| `market_impact` | literal en app/ai_context.py:1055 |
| `market_memory_2y` | literal en app/ai_context.py:1048 |
| `market_structure` | literal en app/ai_context.py:1034 |
| `oi_context` | literal en app/ai_context.py:1040 |
| `operator_read` | literal en app/ai_context.py:1027 |
| `orderbook` | literal en app/ai_context.py:1033 |
| `passive_flow` | literal en app/ai_context.py:1038 |
| `positioning` | literal en app/ai_context.py:1060 |
| `price_barriers` | literal en app/ai_context.py:1047 |
| `profile` | literal en app/ai_context.py:1021 |
| `recent_signals` | asignado en app/ai_context.py:1105 |
| `reference_levels` | literal en app/ai_context.py:1042 |
| `rough_token_estimate` | asignado en app/ai_context.py:1123 |
| `scalp` | literal en app/ai_context.py:1026 |
| `scalp_liquidations` | literal en app/ai_context.py:1075 |
| `schema_version` | literal en app/ai_context.py:988 |
| `setup` | asignado en app/ai_context.py:1103 |
| `snapshot` | literal en app/ai_context.py:1025 |
| `structure_detail` | literal en app/ai_context.py:1036 |
| `structure_horizons` | literal en app/ai_context.py:1035 |
| `swing_score` | asignado en app/ai_context.py:1110 |
| `symbol` | literal en app/ai_context.py:1022 |
| `trend_matrix` | literal en app/ai_context.py:1039 |
| `verdict_history` | asignado en app/ai_context.py:1109 |
| `volatility` | literal en app/ai_context.py:1041 |
| `volume_profile` | literal en app/ai_context.py:1046 |
| `wyckoff` | literal en app/ai_context.py:1061 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- una clave del objeto es una expresion, no un literal

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:267`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:978`
- `daily_verdict_outcome` — `sql/schema.sql:2589`, 10 columnas
  - la llena `app.daily_agg.materialize_daily_verdict_outcomes` (INSERT) — `app/daily_agg.py:764`
- `daily_verdict_snapshot` — `sql/schema.sql:1299`, 26 columnas
  - la llena `app.daily_agg.persist_verdicts` (INSERT) — `app/daily_agg.py:607`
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
- `external_macro_observation` — `sql/schema.sql:1429`, 5 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:873`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:894`
- `funding_rate` — `sql/schema.sql:247`, 7 columnas
  - la llena `app.datos.funding_rate.upsert` (INSERT) — `app/datos/funding_rate.py:16`
  - la llena `app.datos.funding_rate.retencion` (DELETE) — `app/datos/funding_rate.py:26`
- `futures_trades_agg` — `sql/schema.sql:374`, 9 columnas
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:1002`
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1817`
- `futures_trades_realtime` — `sql/schema.sql:357`, 10 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:972`
- `liquidations` — `sql/schema.sql:275`, 5 columnas
  - la llena `app.datos.liquidations.upsert` (INSERT) — `app/datos/liquidations.py:16`
  - la llena `app.datos.liquidations.retencion` (DELETE) — `app/datos/liquidations.py:23`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `long_short_ratio` — `sql/schema.sql:288`, 6 columnas
  - la llena `app.datos.long_short_ratio.upsert` (INSERT) — `app/datos/long_short_ratio.py:16`
  - la llena `app.datos.long_short_ratio.retencion` (DELETE) — `app/datos/long_short_ratio.py:23`
- `macro_event` — `sql/schema.sql:1440`, 6 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:884`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:897`
- `market_feed_health` — `sql/schema.sql:1516`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1460`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1114`
- `metrics_snapshot` — `sql/schema.sql:1145`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:119`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:120`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
- `oi_bybit` — `sql/schema.sql:198`, 7 columnas
  - la llena `app.datos.oi_bybit.upsert` (INSERT) — `app/datos/oi_bybit.py:16`
  - la llena `app.datos.oi_bybit.retencion` (DELETE) — `app/datos/oi_bybit.py:26`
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
- `predicted_funding_rate` — `sql/schema.sql:261`, 7 columnas
  - la llena `app.datos.predicted_funding_rate.upsert` (INSERT) — `app/datos/predicted_funding_rate.py:16`
  - la llena `app.datos.predicted_funding_rate.retencion` (DELETE) — `app/datos/predicted_funding_rate.py:26`
- `scalp_signal_snapshot` — `sql/schema.sql:487`, 16 columnas
  - la llena `app.scalp_collector.persist_scalp_signals` (INSERT) — `app/scalp_collector.py:1639`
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
- `max`
- `now`
- `parts`
- `r`
- `requested`
- `required`
- `rt_span`
- `source`
- `ts`

## Funciones que la componen

198 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.ai_context.build_ai_symbol_context` — `app/ai_context.py:929`
- `app.ai_context.normalize_profile` — `app/ai_context.py:224`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Alcanzables de forma indirecta (195)</summary>

- `app.ai_context._armar_sobre` — `app/ai_context.py:956`
- `app.ai_context._corte_unico` — `app/ai_context.py:893`
- `app.ai_context._round_number` — `app/ai_context.py:231`
- `app.ai_context.build_operator_read` — `app/ai_context.py:785`
- `app.ai_context.compact_dict` — `app/ai_context.py:258`
- `app.ai_context.compact_value` — `app/ai_context.py:242`
- `app.ai_context.daily_data` — `app/ai_context.py:310`
- `app.ai_context.daily_history` — `app/ai_context.py:406`
- `app.ai_context.data_confidence_row` — `app/ai_context.py:556`
- `app.ai_context.enmascara_para_leer` — `app/ai_context.py:947`
- `app.ai_context.field_disambiguation` — `app/ai_context.py:79`
- `app.ai_context.latest_orderbook` — `app/ai_context.py:718`
- `app.ai_context.latest_snapshot` — `app/ai_context.py:303`
- `app.ai_context.liquidation_levels` — `app/ai_context.py:746`
- `app.ai_context.local_alerts` — `app/ai_context.py:835`
- `app.ai_context.orderbook_freshness` — `app/ai_context.py:706`
- `app.ai_context.quality_score` — `app/ai_context.py:642`
- `app.ai_context.recent_signals` — `app/ai_context.py:730`
- `app.ai_context.rough_token_estimate` — `app/ai_context.py:288`
- `app.ai_context.sin_perder_los_nulos` — `app/ai_context.py:269`
- `app.ai_context.verdict_history` — `app/ai_context.py:502`
- `app.config.get_settings` — `app/config.py:429`
- `app.config.realtime_leg_fresh` — `app/config.py:195`
- `app.daily_agg.sesiones_por_version` — `app/daily_agg.py:104`
- `app.daily_agg.versiones_de_veredicto` — `app/daily_agg.py:95`
- `app.data_gaps._anula_diario` — `app/data_gaps.py:1787`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:65`
- `app.data_gaps._huecos_diarios` — `app/data_gaps.py:1771`
- `app.data_gaps._validated_window` — `app/data_gaps.py:71`
- `app.data_gaps.align_down` — `app/data_gaps.py:240`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:116`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:261`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:205`
- `app.data_gaps.enmascara_diario` — `app/data_gaps.py:1829`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:253`
- `app.data_gaps.ventana_de_sesion` — `app/data_gaps.py:1808`
- `app.db._ingest_required_max_ages` — `app/db.py:48`
- `app.db.ai_context_required_max_ages` — `app/db.py:64`
- `app.db.required_heartbeat_failures` — `app/db.py:167`
- `app.external_macro._acaban_antes` — `app/external_macro.py:368`
- `app.external_macro._btc_return_5d` — `app/external_macro.py:401`
- `app.external_macro._calendario_hasta` — `app/external_macro.py:357`
- `app.external_macro._direction` — `app/external_macro.py:415`
- `app.external_macro._metric` — `app/external_macro.py:430`
- `app.external_macro._pct_change` — `app/external_macro.py:395`
- `app.external_macro._pillar` — `app/external_macro.py:477`
- `app.external_macro._state` — `app/external_macro.py:422`
- `app.external_macro.align_with_internal` — `app/external_macro.py:716`
- `app.external_macro.build_external_macro_context` — `app/external_macro.py:482`
- `app.external_macro.external_macro_context` — `app/external_macro.py:740`
- `app.field_disambiguation.build` — `app/field_disambiguation.py:72`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:768`
- `app.interpretation._barrier_zones` — `app/interpretation.py:863`
- `app.interpretation._consecutive_run` — `app/interpretation.py:536`
- `app.interpretation._cvd_missing` — `app/interpretation.py:613`
- `app.interpretation._cvd_observation` — `app/interpretation.py:550`
- `app.interpretation._cvd_side` — `app/interpretation.py:605`
- `app.interpretation._memory_features` — `app/interpretation.py:375`
- `app.interpretation._percentile` — `app/interpretation.py:371`
- `app.interpretation._session_days` — `app/interpretation.py:524`
- `app.interpretation._since` — `app/interpretation.py:643`
- `app.interpretation.cvd_swing_read` — `app/interpretation.py:651`
- `app.interpretation.evaluate_setups` — `app/interpretation.py:141`
- `app.interpretation.market_memory_read` — `app/interpretation.py:403`
- `app.interpretation.number` — `app/interpretation.py:12`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:961`
- `app.liq_escucha._lectura` — `app/liq_escucha.py:85`
- `app.liq_escucha._silencios` — `app/liq_escucha.py:24`
- `app.liq_escucha._une` — `app/liq_escucha.py:73`
- `app.liq_escucha.rafaga` — `app/liq_escucha.py:111`
- `app.liq_escucha.sin_oir` — `app/liq_escucha.py:103`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:45`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.metrics.optional_finite` — `app/metrics.py:83`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:543`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3248`
- `app.scalp_logic._beta` — `app/scalp_logic.py:3632`
- `app.scalp_logic._binned` — `app/scalp_logic.py:3646`
- `app.scalp_logic._buckets_observados` — `app/scalp_logic.py:3308`
- `app.scalp_logic._classify_passive` — `app/scalp_logic.py:6167`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:109`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:590`
- `app.scalp_logic._closes_1min` — `app/scalp_logic.py:3227`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:967`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1898`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:977`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:566`
- `app.scalp_logic._cvd_fut_window` — `app/scalp_logic.py:1028`
- `app.scalp_logic._cvd_src` — `app/scalp_logic.py:2943`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2418`
- `app.scalp_logic._evento_hasta` — `app/scalp_logic.py:4457`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2583`
- `app.scalp_logic._feed_status` — `app/scalp_logic.py:4236`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:502`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2616`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2601`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2609`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2646`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1888`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4463`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4427`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4439`
- `app.scalp_logic._intraday_divergences` — `app/scalp_logic.py:2076`
- `app.scalp_logic._liquidation_feed_quality_status` — `app/scalp_logic.py:4201`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:514`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:558`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4640`
- `app.scalp_logic._oi_coverage` — `app/scalp_logic.py:3320`
- `app.scalp_logic._oi_quadrant` — `app/scalp_logic.py:3270`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1860`
- `app.scalp_logic._pearson` — `app/scalp_logic.py:3619`
- `app.scalp_logic._pivot_structure` — `app/scalp_logic.py:943`
- `app.scalp_logic._profile` — `app/scalp_logic.py:3888`
- `app.scalp_logic._realized_vol` — `app/scalp_logic.py:3256`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4560`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1869`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1235`
- `app.scalp_logic._return_stdev_pct` — `app/scalp_logic.py:2063`
- `app.scalp_logic._returns` — `app/scalp_logic.py:3611`
- `app.scalp_logic._sign_vote` — `app/scalp_logic.py:961`
- `app.scalp_logic._slope_pct` — `app/scalp_logic.py:2031`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2376`
- `app.scalp_logic._structure_layer` — `app/scalp_logic.py:996`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2362`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3237`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:83`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:927`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1304`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:149`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:230`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:192`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:628`
- `app.scalp_logic.compute_swing_score` — `app/scalp_logic.py:6502`
- `app.scalp_logic.context_metadata` — `app/scalp_logic.py:3985`
- `app.scalp_logic.cross_asset` — `app/scalp_logic.py:3667`
- `app.scalp_logic.cvd_matrix` — `app/scalp_logic.py:3002`
- `app.scalp_logic.data_quality` — `app/scalp_logic.py:4359`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4668`
- `app.scalp_logic.divergence_scan` — `app/scalp_logic.py:2204`
- `app.scalp_logic.feed_quality` — `app/scalp_logic.py:4076`
- `app.scalp_logic.feed_quality_view` — `app/scalp_logic.py:5650`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4804`
- `app.scalp_logic.funding_context` — `app/scalp_logic.py:3710`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2932`
- `app.scalp_logic.horizon_structure` — `app/scalp_logic.py:1758`
- `app.scalp_logic.liquidation_burst` — `app/scalp_logic.py:1815`
- `app.scalp_logic.liquidation_map` — `app/scalp_logic.py:3783`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:173`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:1938`
- `app.scalp_logic.market_impact` — `app/scalp_logic.py:5885`
- `app.scalp_logic.market_memory` — `app/scalp_logic.py:1739`
- `app.scalp_logic.market_structure` — `app/scalp_logic.py:1048`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4516`
- `app.scalp_logic.metric_quality` — `app/scalp_logic.py:4265`
- `app.scalp_logic.oi_context` — `app/scalp_logic.py:3339`
- `app.scalp_logic.passive_flow` — `app/scalp_logic.py:6200`
- `app.scalp_logic.positioning_context` — `app/scalp_logic.py:5990`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1310`
- `app.scalp_logic.reference_levels` — `app/scalp_logic.py:3517`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2589`
- `app.scalp_logic.scalp_absorption` — `app/scalp_logic.py:5693`
- `app.scalp_logic.scalp_basis` — `app/scalp_logic.py:5847`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:291`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:324`
- `app.scalp_logic.scalp_liquidations` — `app/scalp_logic.py:5786`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:316`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2873`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2853`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2426`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6328`
- `app.scalp_logic.volatility_context` — `app/scalp_logic.py:3467`
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3925`
- `app.scalp_logic.wyckoff_context` — `app/scalp_logic.py:1685`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.wyckoff._atr_abs` — `app/wyckoff.py:183`
- `app.wyckoff._bar_date` — `app/wyckoff.py:42`
- `app.wyckoff._bias_read` — `app/wyckoff.py:266`
- `app.wyckoff._candidate_rank` — `app/wyckoff.py:83`
- `app.wyckoff._clamp` — `app/wyckoff.py:25`
- `app.wyckoff._clean_bars` — `app/wyckoff.py:54`
- `app.wyckoff._events` — `app/wyckoff.py:197`
- `app.wyckoff._phase` — `app/wyckoff.py:404`
- `app.wyckoff._quantile` — `app/wyckoff.py:29`
- `app.wyckoff._range_bounds` — `app/wyckoff.py:66`
- `app.wyckoff._session_date` — `app/wyckoff.py:254`
- `app.wyckoff._signed_balance` — `app/wyckoff.py:178`
- `app.wyckoff.detect_latest_range` — `app/wyckoff.py:99`
- `app.wyckoff.wyckoff_auto_read` — `app/wyckoff.py:450`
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
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/operacion.py:114` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K101-un-nombre-dos-cosas.sh:126`, `harness/checks/K101-un-nombre-dos-cosas.sh:207`, `harness/checks/K102-mesa.py:681`, `harness/checks/K102-mesa.py:719` _(+30)_ | `harness/checks/K101-un-nombre-dos-cosas.sh:26`, `harness/checks/K102-control.bash:977`, `harness/checks/K102-mesa.py:676`, `harness/checks/K31-eslabon5.sh:60` _(+10)_ |
| **panel** | `static/js/02-canal.js:40`, `static/js/02-canal.js:55`, `static/js/02-canal.js:59`, `static/js/10-contexto-y-estructura.js:927` _(+8)_ | — |
| **panel-html** | `static/index.html:85` | — |
| **tests** | `tests/js/panel_sobre.test.js:96`, `tests/test_bot.py:342`, `tests/test_bot_estructura.py:137`, `tests/test_compara_rutas.py:62` _(+8)_ | `tests/test_compara_rutas.py:7`, `tests/test_compara_rutas.py:178`, `tests/test_compara_rutas.py:337`, `tests/test_compara_rutas.py:425` _(+9)_ |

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
| `app.config.get_settings` | 3 | **0** | 53 ↑ | **3** | [impacto](../impacto/app-config.md) |
| `app.interpretation.evaluate_setups` | 4 | **0** | 50 ↑ | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.external_macro._acaban_antes` | 3 | **0** | 33 ↑ | **3** | [impacto](../impacto/app-external_macro.md) |
| `app.external_macro._calendario_hasta` | 3 | **0** | 33 ↑ | **3** | [impacto](../impacto/app-external_macro.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps._aware_utc` | 18 | **0** | 19 ↑ | **18** | [impacto](../impacto/app-data_gaps.md) |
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
| `app.scalp_logic._closed_5m_oi_bounds` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._closed_window_move_pct` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._first_present` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| _… y 174 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

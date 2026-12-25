# `GET /api/dashboard/state`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `dashboard_state` · `app/rutas/contexto.py:733` (cuerpo hasta la 770) · decorador en la linea 732.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

168 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `barriers` | literal en app/rutas/contexto.py:768 |
| `barriers.active_zone` | literal en app/interpretation.py:1413 |
| `barriers.available` | literal en app/interpretation.py:1410 |
| `barriers.current_price` | literal en app/interpretation.py:1411 |
| `barriers.decision` | literal en app/interpretation.py:1412 |
| `barriers.intraday_source_interval` | literal en app/scalp_logic.py:1489 |
| `barriers.live_pressure` | literal en app/interpretation.py:1416 |
| `barriers.long_case` | literal en app/interpretation.py:1433 |
| `barriers.method` | literal en app/interpretation.py:1447 |
| `barriers.nearest_resistance` | literal en app/interpretation.py:1415 |
| `barriers.nearest_support` | literal en app/interpretation.py:1414 |
| `barriers.reason` | literal en app/interpretation.py:1298 |
| `barriers.short_case` | literal en app/interpretation.py:1440 |
| `barriers.symbol` | literal en app/scalp_logic.py:1488 |
| `barriers.warning` | literal en app/interpretation.py:1469 |
| `barriers.warnings` | literal en app/interpretation.py:1460 |
| `cvd_swing` | literal en app/rutas/contexto.py:767 |
| `cvd_swing.as_of` | literal en app/interpretation.py:1054 |
| `cvd_swing.available` | literal en app/interpretation.py:1053 |
| `cvd_swing.backtest` | literal en app/interpretation.py:1072 |
| `cvd_swing.evidence` | literal en app/interpretation.py:1061 |
| `cvd_swing.horizon` | literal en app/interpretation.py:1058 |
| `cvd_swing.invalidation` | literal en app/interpretation.py:1060 |
| `cvd_swing.method` | literal en app/interpretation.py:1084 |
| `cvd_swing.reason` | literal en app/interpretation.py:992 |
| `cvd_swing.reference_levels` | literal en app/interpretation.py:1071 |
| `cvd_swing.score` | literal en app/interpretation.py:1056 |
| `cvd_swing.sessions` | literal en app/interpretation.py:994 |
| `cvd_swing.signal` | literal en app/interpretation.py:1055 |
| `cvd_swing.strength` | literal en app/interpretation.py:1057 |
| `cvd_swing.thesis` | literal en app/interpretation.py:1059 |
| `cvd_swing.warning` | literal en app/interpretation.py:1091 |
| `market_memory` | literal en app/rutas/contexto.py:769 |
| `market_memory.analog_summary` | literal en app/interpretation.py:643 |
| `market_memory.analogs` | literal en app/interpretation.py:642 |
| `market_memory.available` | literal en app/interpretation.py:626 |
| `market_memory.coverage` | literal en app/interpretation.py:627 |
| `market_memory.current` | literal en app/interpretation.py:635 |
| `market_memory.historical_tilt` | literal en app/interpretation.py:634 |
| `market_memory.method` | literal en app/interpretation.py:650 |
| `market_memory.phase` | literal en app/interpretation.py:633 |
| `market_memory.reason` | literal en app/interpretation.py:547 |
| `market_memory.sessions` | literal en app/interpretation.py:546 |
| `market_memory.source` | literal en app/interpretation.py:651 |
| `market_memory.symbol` | literal en app/scalp_logic.py:1811 |
| `market_memory.warning` | literal en app/interpretation.py:652 |
| `scalp` | literal en app/rutas/contexto.py:761 |
| `scalp.absorption` | literal en app/scalp_logic.py:977 |
| `scalp.absorption_context` | literal en app/scalp_logic.py:979 |
| `scalp.absorption_delta_ratio` | literal en app/scalp_logic.py:978 |
| `scalp.basis_bps` | literal en app/scalp_logic.py:928 |
| `scalp.basis_detail` | literal en app/scalp_logic.py:930 |
| `scalp.basis_status` | literal en app/scalp_logic.py:929 |
| `scalp.book_lag_seconds` | literal en app/scalp_logic.py:932 |
| `scalp.book_status` | literal en app/scalp_logic.py:931 |
| `scalp.confidence` | literal en app/scalp_logic.py:908 |
| `scalp.diff_3m` | literal en app/scalp_logic.py:916 |
| `scalp.evidence_coverage_pct` | literal en app/scalp_logic.py:924 |
| `scalp.expected_weight` | literal en app/scalp_logic.py:923 |
| `scalp.fut_buckets_3m` | literal en app/scalp_logic.py:934 |
| `scalp.fut_delta_1m` | literal en app/scalp_logic.py:910 |
| `scalp.fut_delta_3m` | literal en app/scalp_logic.py:911 |
| `scalp.fut_leg_status` | literal en app/scalp_logic.py:934 |
| `scalp.fut_price` | literal en app/scalp_logic.py:926 |
| `scalp.fut_volume_1m` | literal en app/scalp_logic.py:912 |
| `scalp.imbalance_l1` | literal en app/scalp_logic.py:936 |
| `scalp.imbalance_l10` | literal en app/scalp_logic.py:938 |
| `scalp.imbalance_l5` | literal en app/scalp_logic.py:937 |
| `scalp.liquidation_feed_health` | literal en app/scalp_logic.py:947 |
| `scalp.liquidations_measured` | literal en app/scalp_logic.py:945 |
| `scalp.liquidations_window` | literal en app/scalp_logic.py:946 |
| `scalp.long_liq_5m` | literal en app/scalp_logic.py:941 |
| `scalp.long_score` | literal en app/scalp_logic.py:905 |
| `scalp.measured_weight` | literal en app/scalp_logic.py:922 |
| `scalp.missing_components` | literal en app/scalp_logic.py:925 |
| `scalp.oi_chg_15m_pct` | literal en app/scalp_logic.py:956 |
| `scalp.oi_contributes_direction` | literal en app/scalp_logic.py:970 |
| `scalp.oi_directional_support` | literal en app/scalp_logic.py:967 |
| `scalp.oi_new_positioning` | literal en app/scalp_logic.py:968 |
| `scalp.oi_now` | literal en app/scalp_logic.py:958 |
| `scalp.oi_price_quadrant` | literal en app/scalp_logic.py:965 |
| `scalp.oi_price_status` | literal en app/scalp_logic.py:974 |
| `scalp.oi_reading` | literal en app/scalp_logic.py:966 |
| `scalp.oi_start` | literal en app/scalp_logic.py:957 |
| `scalp.oi_state` | literal en app/scalp_logic.py:964 |
| `scalp.oi_timeframe` | literal en app/scalp_logic.py:969 |
| `scalp.oi_window_end` | literal en app/scalp_logic.py:960 |
| `scalp.oi_window_samples` | literal en app/scalp_logic.py:961 |
| `scalp.oi_window_start` | literal en app/scalp_logic.py:959 |
| `scalp.oi_window_status` | literal en app/scalp_logic.py:962 |
| `scalp.price_move_15m_coverage` | literal en app/scalp_logic.py:973 |
| `scalp.price_move_15m_pct` | literal en app/scalp_logic.py:971 |
| `scalp.price_move_15m_status` | literal en app/scalp_logic.py:972 |
| `scalp.price_move_3m_pct` | literal en app/scalp_logic.py:933 |
| `scalp.reason` | literal en app/scalp_logic.py:909 |
| `scalp.session_vwap` | literal en app/scalp_logic.py:975 |
| `scalp.short_liq_5m` | literal en app/scalp_logic.py:942 |
| `scalp.short_score` | literal en app/scalp_logic.py:906 |
| `scalp.spot_delta_3m` | literal en app/scalp_logic.py:913 |
| `scalp.spot_fut_divergence_norm` | literal en app/scalp_logic.py:921 |
| `scalp.spot_price` | literal en app/scalp_logic.py:927 |
| `scalp.spread_bps` | literal en app/scalp_logic.py:935 |
| `scalp.state` | literal en app/scalp_logic.py:907 |
| `scalp.vwap_dist_pct` | literal en app/scalp_logic.py:976 |
| `scalp.wall_down_pct` | literal en app/scalp_logic.py:940 |
| `scalp.wall_up_pct` | literal en app/scalp_logic.py:939 |
| `scalp_persistence` | literal en app/rutas/contexto.py:763 |
| `scalp_persistence.as_of` | literal en app/rutas/comun.py:514 |
| `scalp_persistence.available` | literal en app/rutas/comun.py:505 |
| `scalp_persistence.dias` | literal en app/rutas/comun.py:513 |
| `scalp_persistence.episodios` | literal en app/rutas/comun.py:509 |
| `scalp_persistence.etiqueta` | literal en app/rutas/comun.py:515 |
| `scalp_persistence.maximo_min` | literal en app/rutas/comun.py:508 |
| `scalp_persistence.mediana_min` | literal en app/rutas/comun.py:506 |
| `scalp_persistence.minutos_muestra` | literal en app/rutas/comun.py:510 |
| `scalp_persistence.p90_min` | literal en app/rutas/comun.py:507 |
| `scalp_persistence.p90_no_accionable_min` | literal en app/rutas/comun.py:511 |
| `setup` | literal en app/rutas/contexto.py:766 |
| `setup.daily_flow_source` | literal en app/interpretation.py:238 |
| `setup.daily_slope` | literal en app/interpretation.py:237 |
| `setup.daily_streak` | literal en app/interpretation.py:236 |
| `setup.primary` | literal en app/interpretation.py:240 |
| `setup.setups` | literal en app/interpretation.py:241 |
| `setup.warning` | literal en app/interpretation.py:242 |
| `signal_base_rate` | literal en app/rutas/contexto.py:765 |
| `signal_base_rate.as_of` | literal en app/rutas/contexto.py:637 |
| `signal_base_rate.dias_pedidos` | literal en app/rutas/contexto.py:633 |
| `signal_base_rate.horizonte_min` | literal en app/rutas/contexto.py:634 |
| `signal_base_rate.motivo` | asignado en app/rutas/contexto.py:752 |
| `signal_base_rate.ventana_pedida_desde` | literal en app/rutas/contexto.py:635 |
| `signal_base_rate.ventana_pedida_hasta` | literal en app/rutas/contexto.py:636 |
| `snapshot` | literal en app/rutas/contexto.py:760 |
| `snapshot.btr_15m` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.btr_1h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.btr_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_diff_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_diff_ses` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_fut_imbalance_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_nyse_session` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_session` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_spot_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_spot_imbalance_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.cvd_spot_session` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.delta_3min` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.fr_avg` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.liq_ratio_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.long_liq_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.metrics_cutoff_at` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.oi` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.oi_bybit` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.oi_chg_24h_pct` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.oi_vol_24h_ratio` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.pfr_avg` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.pfr_fr_div` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.price` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.price_cutoff_at` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.price_dir_1h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.regime_label` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.regime_logic_version` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.regime_score` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.short_liq_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.spot_vol_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.symbol` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.ts` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.vol_24h` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.whale_intensity` | columna de metrics_snapshot (sql/schema.sql) |
| `snapshot.whale_label` | columna de metrics_snapshot (sql/schema.sql) |
| `symbol` | literal en app/rutas/contexto.py:759 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1178`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:371`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:554`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:593`
- `futures_trades_agg` — `sql/schema.sql:374`, 11 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1810`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:846`
  - la llena `app.scalp_collector._write_enteros` (INSERT) — `app/scalp_collector.py:875`
- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:813`
- `liquidations` — `sql/schema.sql:275`, 5 columnas
  - la llena `app.datos.liquidations.upsert` (INSERT) — `app/datos/liquidations.py:16`
  - la llena `app.datos.liquidations.retencion` (DELETE) — `app/datos/liquidations.py:23`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1357`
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
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:926`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:990`
- `signal_execution_snapshot` — `sql/schema.sql:992`, 21 columnas
  - la llena `app.signal_execution.persist_signal_execution_snapshots` (INSERT) — `app/signal_execution.py:483`
- `signal_observation` — `sql/schema.sql:521`, 34 columnas
  - la llena `app.signal_ledger.persist_signal_observations` (INSERT) — `app/signal_ledger.py:371`
- `signal_outcome` — `sql/schema.sql:750`, 27 columnas
  - la llena `app.signal_outcomes.schedule_signal_outcomes` (INSERT) — `app/signal_outcomes.py:338`
  - la llena `app.signal_outcomes._finalize_not_evaluable` (UPDATE) — `app/signal_outcomes.py:368`
  - la llena `app.signal_outcomes._defer_missing_path` (UPDATE) — `app/signal_outcomes.py:395`
  - la llena `app.signal_outcomes._finalize_evaluated` (UPDATE) — `app/signal_outcomes.py:421`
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

- `filas`
- `fut_1m`
- `fut_1min`
- `fut_3m`
- `fut_px`
- `h.ts`
- `m`
- `minutos`
- `observed_minute`
- `price`
- `r`
- `spot_1min`
- `spot_3m`
- `spot_px`

## Funciones que la componen

88 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.interpretation.cvd_swing_read` — `app/interpretation.py:972`
- `app.interpretation.evaluate_setups` — `app/interpretation.py:174`
- `app.rutas.comun.daily_data` — `app/rutas/comun.py:222`
- `app.rutas.comun.latest_snapshot` — `app/rutas/comun.py:195`
- `app.rutas.comun.scalp_persistence` — `app/rutas/comun.py:479`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.rutas.contexto.signal_base_rate` — `app/rutas/contexto.py:600`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:686`
- `app.scalp_logic.market_memory` — `app/scalp_logic.py:1795`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1369`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:354`

<details><summary>Alcanzables de forma indirecta (77)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.daily_agg.liquidaciones_que_faltan` — `app/daily_agg.py:276`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:184`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:217`
- `app.flujo_ventana._al_minuto` — `app/flujo_ventana.py:92`
- `app.flujo_ventana._cubos` — `app/flujo_ventana.py:233`
- `app.flujo_ventana._lee` — `app/flujo_ventana.py:276`
- `app.flujo_ventana._por_bolsa` — `app/flujo_ventana.py:377`
- `app.flujo_ventana._principios` — `app/flujo_ventana.py:325`
- `app.flujo_ventana.desde_minuto` — `app/flujo_ventana.py:265`
- `app.flujo_ventana.evento_hasta` — `app/flujo_ventana.py:58`
- `app.flujo_ventana.flujo` — `app/flujo_ventana.py:428`
- `app.flujo_ventana.juzga` — `app/flujo_ventana.py:334`
- `app.flujo_ventana.suma` — `app/flujo_ventana.py:405`
- `app.flujo_ventana.ultimo_cubo` — `app/flujo_ventana.py:65`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:1096`
- `app.interpretation._barrier_zones` — `app/interpretation.py:1191`
- `app.interpretation._consecutive_run` — `app/interpretation.py:669`
- `app.interpretation._cvd_calendar` — `app/interpretation.py:694`
- `app.interpretation._cvd_counts` — `app/interpretation.py:709`
- `app.interpretation._cvd_coverage` — `app/interpretation.py:837`
- `app.interpretation._cvd_missing` — `app/interpretation.py:944`
- `app.interpretation._cvd_observation` — `app/interpretation.py:722`
- `app.interpretation._cvd_range` — `app/interpretation.py:790`
- `app.interpretation._cvd_rows` — `app/interpretation.py:683`
- `app.interpretation._cvd_side` — `app/interpretation.py:889`
- `app.interpretation._cvd_vuelve` — `app/interpretation.py:951`
- `app.interpretation._cvd_window_ok` — `app/interpretation.py:715`
- `app.interpretation._flujo_sin_medir` — `app/interpretation.py:150`
- `app.interpretation._memory_absent` — `app/interpretation.py:508`
- `app.interpretation._memory_days` — `app/interpretation.py:462`
- `app.interpretation._memory_features` — `app/interpretation.py:471`
- `app.interpretation._memory_reason` — `app/interpretation.py:524`
- `app.interpretation._minutos` — `app/interpretation.py:833`
- `app.interpretation._pendiente_corta` — `app/interpretation.py:165`
- `app.interpretation._percentile` — `app/interpretation.py:458`
- `app.interpretation._session_days` — `app/interpretation.py:657`
- `app.interpretation._since` — `app/interpretation.py:964`
- `app.interpretation.cvd_lo_que_falta` — `app/interpretation.py:897`
- `app.interpretation.daily_flow_read` — `app/interpretation.py:294`
- `app.interpretation.market_memory_read` — `app/interpretation.py:535`
- `app.interpretation.motivo_sin_racha` — `app/interpretation.py:143`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:1289`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:56`
- `app.metrics.current_nyse_start` — `app/metrics.py:64`
- `app.metrics.optional_finite` — `app/metrics.py:102`
- `app.metrics.session_bounds` — `app/metrics.py:75`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.rutas.comun.records` — `app/rutas/comun.py:36`
- `app.rutas.contexto._version_de_la_tasa_base` — `app/rutas/contexto.py:590`
- `app.rutas.contexto.lectura_codigo_tasa_base` — `app/rutas/contexto.py:574`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:601`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:140`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:648`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:624`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2454`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:560`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:572`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:616`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1292`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:114`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:983`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:179`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:260`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:222`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:203`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2460`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:321`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:346`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.signal_outcomes.outcome_rows_sql` — `app/signal_outcomes.py:110`
- `app.signal_outcomes.require_outcome_version` — `app/signal_outcomes.py:89`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `LOGGER.warning`
- `enmascara_para_leer`
- `request.app.state.pool.acquire`
- `type`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:157`, `harness/checks/K43-foto-unica.sh:228`, `harness/checks/K43-foto-unica.sh:229`, `harness/checks/K43-foto-unica.sh:230` _(+20)_ | `harness/checks/K43-foto-unica.sh:236`, `harness/checks/K44-control.bash:254`, `harness/checks/K44-control.bash:628`, `harness/checks/K44-control.bash:720` _(+7)_ |
| **panel** | `static/js/07-decision-y-ciclos.js:380` | `static/js/07-decision-y-ciclos.js:156`, `static/js/07-decision-y-ciclos.js:163`, `static/js/07-decision-y-ciclos.js:372` |
| **tests** | `tests/test_deploy_wrapper.py:382`, `tests/test_l8_estado_dashboard.py:131`, `tests/test_metrics_endpoint.py:261`, `tests/test_rutas_mercado.py:304` _(+2)_ | `tests/js/tasa_base_lectura.test.js:19`, `tests/test_l35_diario_mascara.py:311`, `tests/test_l8_estado_dashboard.py:1`, `tests/test_lr5_diario.py:1` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `scalp.book_lag_seconds`
- `scalp.liquidations_window`
- `scalp.oi_start`
- `scalp.oi_window_end`
- `scalp.oi_window_samples`
- `scalp.oi_window_start`
- `scalp.oi_window_status`
- `snapshot.metrics_cutoff_at`
- `snapshot.price_cutoff_at`

## Capa DECLARADA

**Declarada** en [`declarada/api-dashboard-state.md`](../declarada/api-dashboard-state.md) — pregunta del trader,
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
| `app.metrics.session_bounds` | 6 | **0** | 55 ↑ | **6** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation.evaluate_setups` | 4 | **0** | 52 ↑ | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 52 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.metrics.optional_finite` | 21 | **0** | 9 ↑ | **21** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 18 | **0** | 9 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 64 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

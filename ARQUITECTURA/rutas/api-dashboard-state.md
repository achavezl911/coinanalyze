# `GET /api/dashboard/state`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `dashboard_state` · `app/rutas/contexto.py:753` (cuerpo hasta la 790) · decorador en la linea 752.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

168 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `barriers` | literal en app/rutas/contexto.py:788 |
| `barriers.active_zone` | literal en app/interpretation.py:1457 |
| `barriers.available` | literal en app/interpretation.py:1454 |
| `barriers.current_price` | literal en app/interpretation.py:1455 |
| `barriers.decision` | literal en app/interpretation.py:1456 |
| `barriers.intraday_source_interval` | literal en app/scalp_logic.py:1414 |
| `barriers.live_pressure` | literal en app/interpretation.py:1460 |
| `barriers.long_case` | literal en app/interpretation.py:1481 |
| `barriers.method` | literal en app/interpretation.py:1495 |
| `barriers.nearest_resistance` | literal en app/interpretation.py:1459 |
| `barriers.nearest_support` | literal en app/interpretation.py:1458 |
| `barriers.reason` | literal en app/interpretation.py:1341 |
| `barriers.short_case` | literal en app/interpretation.py:1488 |
| `barriers.symbol` | literal en app/scalp_logic.py:1413 |
| `barriers.warning` | literal en app/interpretation.py:1520 |
| `barriers.warnings` | literal en app/interpretation.py:1508 |
| `cvd_swing` | literal en app/rutas/contexto.py:787 |
| `cvd_swing.as_of` | literal en app/interpretation.py:1097 |
| `cvd_swing.available` | literal en app/interpretation.py:1096 |
| `cvd_swing.backtest` | literal en app/interpretation.py:1115 |
| `cvd_swing.evidence` | literal en app/interpretation.py:1104 |
| `cvd_swing.horizon` | literal en app/interpretation.py:1101 |
| `cvd_swing.invalidation` | literal en app/interpretation.py:1103 |
| `cvd_swing.method` | literal en app/interpretation.py:1127 |
| `cvd_swing.reason` | literal en app/interpretation.py:1035 |
| `cvd_swing.reference_levels` | literal en app/interpretation.py:1114 |
| `cvd_swing.score` | literal en app/interpretation.py:1099 |
| `cvd_swing.sessions` | literal en app/interpretation.py:1037 |
| `cvd_swing.signal` | literal en app/interpretation.py:1098 |
| `cvd_swing.strength` | literal en app/interpretation.py:1100 |
| `cvd_swing.thesis` | literal en app/interpretation.py:1102 |
| `cvd_swing.warning` | literal en app/interpretation.py:1134 |
| `market_memory` | literal en app/rutas/contexto.py:789 |
| `market_memory.analog_summary` | literal en app/interpretation.py:681 |
| `market_memory.analogs` | literal en app/interpretation.py:680 |
| `market_memory.available` | literal en app/interpretation.py:664 |
| `market_memory.coverage` | literal en app/interpretation.py:665 |
| `market_memory.current` | literal en app/interpretation.py:673 |
| `market_memory.historical_tilt` | literal en app/interpretation.py:672 |
| `market_memory.method` | literal en app/interpretation.py:688 |
| `market_memory.phase` | literal en app/interpretation.py:671 |
| `market_memory.reason` | literal en app/interpretation.py:585 |
| `market_memory.sessions` | literal en app/interpretation.py:584 |
| `market_memory.source` | literal en app/interpretation.py:689 |
| `market_memory.symbol` | literal en app/scalp_logic.py:1736 |
| `market_memory.warning` | literal en app/interpretation.py:690 |
| `scalp` | literal en app/rutas/contexto.py:781 |
| `scalp.absorption` | literal en app/scalp_logic.py:981 |
| `scalp.absorption_context` | literal en app/scalp_logic.py:983 |
| `scalp.absorption_delta_ratio` | literal en app/scalp_logic.py:982 |
| `scalp.basis_bps` | literal en app/scalp_logic.py:932 |
| `scalp.basis_detail` | literal en app/scalp_logic.py:934 |
| `scalp.basis_status` | literal en app/scalp_logic.py:933 |
| `scalp.book_lag_seconds` | literal en app/scalp_logic.py:936 |
| `scalp.book_status` | literal en app/scalp_logic.py:935 |
| `scalp.confidence` | literal en app/scalp_logic.py:912 |
| `scalp.diff_3m` | literal en app/scalp_logic.py:920 |
| `scalp.evidence_coverage_pct` | literal en app/scalp_logic.py:928 |
| `scalp.expected_weight` | literal en app/scalp_logic.py:927 |
| `scalp.fut_buckets_3m` | literal en app/scalp_logic.py:938 |
| `scalp.fut_delta_1m` | literal en app/scalp_logic.py:914 |
| `scalp.fut_delta_3m` | literal en app/scalp_logic.py:915 |
| `scalp.fut_leg_status` | literal en app/scalp_logic.py:938 |
| `scalp.fut_price` | literal en app/scalp_logic.py:930 |
| `scalp.fut_volume_1m` | literal en app/scalp_logic.py:916 |
| `scalp.imbalance_l1` | literal en app/scalp_logic.py:940 |
| `scalp.imbalance_l10` | literal en app/scalp_logic.py:942 |
| `scalp.imbalance_l5` | literal en app/scalp_logic.py:941 |
| `scalp.liquidation_feed_health` | literal en app/scalp_logic.py:951 |
| `scalp.liquidations_measured` | literal en app/scalp_logic.py:949 |
| `scalp.liquidations_window` | literal en app/scalp_logic.py:950 |
| `scalp.long_liq_5m` | literal en app/scalp_logic.py:945 |
| `scalp.long_score` | literal en app/scalp_logic.py:909 |
| `scalp.measured_weight` | literal en app/scalp_logic.py:926 |
| `scalp.missing_components` | literal en app/scalp_logic.py:929 |
| `scalp.oi_chg_15m_pct` | literal en app/scalp_logic.py:960 |
| `scalp.oi_contributes_direction` | literal en app/scalp_logic.py:974 |
| `scalp.oi_directional_support` | literal en app/scalp_logic.py:971 |
| `scalp.oi_new_positioning` | literal en app/scalp_logic.py:972 |
| `scalp.oi_now` | literal en app/scalp_logic.py:962 |
| `scalp.oi_price_quadrant` | literal en app/scalp_logic.py:969 |
| `scalp.oi_price_status` | literal en app/scalp_logic.py:978 |
| `scalp.oi_reading` | literal en app/scalp_logic.py:970 |
| `scalp.oi_start` | literal en app/scalp_logic.py:961 |
| `scalp.oi_state` | literal en app/scalp_logic.py:968 |
| `scalp.oi_timeframe` | literal en app/scalp_logic.py:973 |
| `scalp.oi_window_end` | literal en app/scalp_logic.py:964 |
| `scalp.oi_window_samples` | literal en app/scalp_logic.py:965 |
| `scalp.oi_window_start` | literal en app/scalp_logic.py:963 |
| `scalp.oi_window_status` | literal en app/scalp_logic.py:966 |
| `scalp.price_move_15m_coverage` | literal en app/scalp_logic.py:977 |
| `scalp.price_move_15m_pct` | literal en app/scalp_logic.py:975 |
| `scalp.price_move_15m_status` | literal en app/scalp_logic.py:976 |
| `scalp.price_move_3m_pct` | literal en app/scalp_logic.py:937 |
| `scalp.reason` | literal en app/scalp_logic.py:913 |
| `scalp.session_vwap` | literal en app/scalp_logic.py:979 |
| `scalp.short_liq_5m` | literal en app/scalp_logic.py:946 |
| `scalp.short_score` | literal en app/scalp_logic.py:910 |
| `scalp.spot_delta_3m` | literal en app/scalp_logic.py:917 |
| `scalp.spot_fut_divergence_norm` | literal en app/scalp_logic.py:925 |
| `scalp.spot_price` | literal en app/scalp_logic.py:931 |
| `scalp.spread_bps` | literal en app/scalp_logic.py:939 |
| `scalp.state` | literal en app/scalp_logic.py:911 |
| `scalp.vwap_dist_pct` | literal en app/scalp_logic.py:980 |
| `scalp.wall_down_pct` | literal en app/scalp_logic.py:944 |
| `scalp.wall_up_pct` | literal en app/scalp_logic.py:943 |
| `scalp_persistence` | literal en app/rutas/contexto.py:783 |
| `scalp_persistence.as_of` | literal en app/rutas/comun.py:526 |
| `scalp_persistence.available` | literal en app/rutas/comun.py:517 |
| `scalp_persistence.dias` | literal en app/rutas/comun.py:525 |
| `scalp_persistence.episodios` | literal en app/rutas/comun.py:521 |
| `scalp_persistence.etiqueta` | literal en app/rutas/comun.py:527 |
| `scalp_persistence.maximo_min` | literal en app/rutas/comun.py:520 |
| `scalp_persistence.mediana_min` | literal en app/rutas/comun.py:518 |
| `scalp_persistence.minutos_muestra` | literal en app/rutas/comun.py:522 |
| `scalp_persistence.p90_min` | literal en app/rutas/comun.py:519 |
| `scalp_persistence.p90_no_accionable_min` | literal en app/rutas/comun.py:523 |
| `setup` | literal en app/rutas/contexto.py:786 |
| `setup.daily_flow_source` | literal en app/interpretation.py:265 |
| `setup.daily_slope` | literal en app/interpretation.py:264 |
| `setup.daily_streak` | literal en app/interpretation.py:263 |
| `setup.primary` | literal en app/interpretation.py:267 |
| `setup.setups` | literal en app/interpretation.py:268 |
| `setup.warning` | literal en app/interpretation.py:269 |
| `signal_base_rate` | literal en app/rutas/contexto.py:785 |
| `signal_base_rate.as_of` | literal en app/rutas/contexto.py:653 |
| `signal_base_rate.dias_pedidos` | literal en app/rutas/contexto.py:649 |
| `signal_base_rate.horizonte_min` | literal en app/rutas/contexto.py:650 |
| `signal_base_rate.motivo` | asignado en app/rutas/contexto.py:772 |
| `signal_base_rate.ventana_pedida_desde` | literal en app/rutas/contexto.py:651 |
| `signal_base_rate.ventana_pedida_hasta` | literal en app/rutas/contexto.py:652 |
| `snapshot` | literal en app/rutas/contexto.py:780 |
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
| `symbol` | literal en app/rutas/contexto.py:779 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1288`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:399`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:602`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:641`
- `futures_trades_agg` — `sql/schema.sql:374`, 11 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1849`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:838`
  - la llena `app.scalp_collector._write_enteros` (INSERT) — `app/scalp_collector.py:867`
- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:805`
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
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1511`
- `metrics_snapshot` — `sql/schema.sql:1150`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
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
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:918`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:982`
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

- `baseline`
- `filas`
- `fut_1m`
- `fut_1min`
- `fut_3m`
- `fut_px`
- `h.ts`
- `minutos`
- `price`
- `r`
- `recent`
- `spot_1min`
- `spot_3m`
- `spot_px`
- `tramo`

## Funciones que la componen

101 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.interpretation.cvd_swing_read` — `app/interpretation.py:1015`
- `app.interpretation.evaluate_setups` — `app/interpretation.py:206`
- `app.rutas.comun.daily_data` — `app/rutas/comun.py:224`
- `app.rutas.comun.latest_snapshot` — `app/rutas/comun.py:197`
- `app.rutas.comun.scalp_persistence` — `app/rutas/comun.py:483`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.contexto.signal_base_rate` — `app/rutas/contexto.py:610`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:690`
- `app.scalp_logic.market_memory` — `app/scalp_logic.py:1720`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1355`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:358`

<details><summary>Alcanzables de forma indirecta (90)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.daily_agg.liquidaciones_que_faltan` — `app/daily_agg.py:304`
- `app.data_gaps._anula_diario` — `app/data_gaps.py:1883`
- `app.data_gaps._huecos_diarios` — `app/data_gaps.py:1867`
- `app.data_gaps.enmascara_diario` — `app/data_gaps.py:1925`
- `app.data_gaps.ventana_de_sesion` — `app/data_gaps.py:1904`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.precio_actual` — `app/edad.py:22`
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
- `app.interpretation._barrier_candidates` — `app/interpretation.py:1139`
- `app.interpretation._barrier_zones` — `app/interpretation.py:1234`
- `app.interpretation._consecutive_run` — `app/interpretation.py:707`
- `app.interpretation._cvd_calendar` — `app/interpretation.py:732`
- `app.interpretation._cvd_counts` — `app/interpretation.py:747`
- `app.interpretation._cvd_coverage` — `app/interpretation.py:875`
- `app.interpretation._cvd_missing` — `app/interpretation.py:987`
- `app.interpretation._cvd_observation` — `app/interpretation.py:760`
- `app.interpretation._cvd_range` — `app/interpretation.py:828`
- `app.interpretation._cvd_rows` — `app/interpretation.py:721`
- `app.interpretation._cvd_side` — `app/interpretation.py:932`
- `app.interpretation._cvd_vuelve` — `app/interpretation.py:994`
- `app.interpretation._cvd_window_ok` — `app/interpretation.py:753`
- `app.interpretation._flujo_sin_medir` — `app/interpretation.py:162`
- `app.interpretation._memory_absent` — `app/interpretation.py:546`
- `app.interpretation._memory_days` — `app/interpretation.py:498`
- `app.interpretation._memory_features` — `app/interpretation.py:509`
- `app.interpretation._memory_reason` — `app/interpretation.py:562`
- `app.interpretation._minutos` — `app/interpretation.py:871`
- `app.interpretation._pendiente_corta` — `app/interpretation.py:177`
- `app.interpretation._percentile` — `app/interpretation.py:491`
- `app.interpretation._rango_spot` — `app/interpretation.py:321`
- `app.interpretation._session_days` — `app/interpretation.py:695`
- `app.interpretation._since` — `app/interpretation.py:1007`
- `app.interpretation.cvd_lo_que_falta` — `app/interpretation.py:940`
- `app.interpretation.daily_flow_read` — `app/interpretation.py:327`
- `app.interpretation.market_memory_read` — `app/interpretation.py:573`
- `app.interpretation.motivo_sin_racha` — `app/interpretation.py:155`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:1332`
- `app.interpretation.racha_diaria` — `app/interpretation.py:191`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.current_nyse_start` — `app/metrics.py:66`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.metrics.segundos_cubiertos_sql` — `app/metrics.py:49`
- `app.metrics.sesiones_con_hueco` — `app/metrics.py:908`
- `app.metrics.session_bounds` — `app/metrics.py:77`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.presion.presion_viva` — `app/presion.py:34`
- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.rutas.contexto._version_de_la_tasa_base` — `app/rutas/contexto.py:600`
- `app.rutas.contexto.lectura_codigo_tasa_base` — `app/rutas/contexto.py:584`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:605`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:144`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:652`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:628`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2365`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:564`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:576`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:620`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1278`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:118`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:987`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:183`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:264`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:226`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:207`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2371`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:325`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:350`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.signal_outcomes.outcome_rows_sql` — `app/signal_outcomes.py:110`
- `app.signal_outcomes.require_outcome_version` — `app/signal_outcomes.py:89`
- `app.signal_replay.con_la_regla_vigente` — `app/signal_replay.py:26`
- `app.signal_replay.regla_vigente` — `app/signal_replay.py:56`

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
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:157`, `harness/checks/K43-foto-unica.sh:228`, `harness/checks/K43-foto-unica.sh:229`, `harness/checks/K43-foto-unica.sh:230` _(+20)_ | `harness/checks/K43-foto-unica.sh:236`, `harness/checks/K44-control.bash:254`, `harness/checks/K44-control.bash:628`, `harness/checks/K44-control.bash:720` _(+7)_ |
| **panel** | `static/js/07-decision-y-ciclos.js:385` | `static/js/07-decision-y-ciclos.js:161`, `static/js/07-decision-y-ciclos.js:168`, `static/js/07-decision-y-ciclos.js:377` |
| **tests** | `tests/canales_que_fallan.py:185`, `tests/test_ctl1_mas.py:263`, `tests/test_deploy_wrapper.py:382`, `tests/test_l8_estado_dashboard.py:133` _(+7)_ | `tests/js/tasa_base_lectura.test.js:19`, `tests/test_l35_diario_mascara.py:315`, `tests/test_l8_estado_dashboard.py:1`, `tests/test_lr5_diario.py:1` |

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
| `app.metrics.optional_finite` | 23 | **0** | 9 ↑ | **23** | [impacto](../impacto/app-metrics.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 20 | **0** | 9 ↑ | **20** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 77 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

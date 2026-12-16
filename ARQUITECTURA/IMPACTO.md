# ARQUITECTURA · IMPACTO · si toco esto, que rutas cambian

> Generado por `harness/bin/arquitectura`. No editar a mano.

## Los dos caminos, y por que van separados

| camino | que significa | exactitud |
|---|---|---|
| **por llamada** | la ruta **ejecuta** esta funcion | **exacto**: esta en su cierre o no |
| **por tabla · k=0** | la funcion **escribe ella misma** una tabla que la ruta **lee** | **exacto** |
| **por tabla · k<=2** | ella *o quien la llama hasta k=2* escribe una tabla que la ruta lee | **cota superior** |

La ruta no ejecuta nada del camino por tabla: **se entera por el dato**. Fundir
cualquiera de estos en un solo numero ocultaria justo la mitad que importa.

```
compute_snapshot   por llamada:      0 rutas   <- un grafo de llamadas diria 'no afecta a nada'
                   por tabla k=0:    0 rutas   <- no escribe nada: es una funcion pura
                   por tabla k<=2:   8 rutas   <- y tumbo el snapshot 24 dias
```

## Por que DOS numeros, y no uno · una correccion de F2

F2 publicaba solo el `k<=2` y afirmaba que el corte era **un limite estructural del**
**codigo, porque a k=3 aparece el orquestador**. Era falso, y estaba ajustado a UN
caso. El segundo caso lo tira:

```
ws_collector._write_minute escribe spot_trades_agg ELLA MISMA (INSERT :254 y :275)
   k=0   -> 10 rutas   exacto, y lo confirma un grep de fichas independiente
   k<=2  -> 17 rutas   las 7 de mas entran por ws_collector.run, el bucle del colector
```

El **mismo tipo de orquestador** que para `compute_snapshot` quedaba fuera a k=3, aqui
esta **dentro a k=2**, porque la cadena de llamadas es mas corta. El corte no depende
de la estructura del sistema sino de **la profundidad de cada cadena**, y eso no es un
limite: es un numero que acierta en el caso con el que se ajusto.

**Sobre las 789 funciones con radio, 343 tienen la cota mas ancha que su k=0.** El 17 no era
falso -es una cota verdadera-: lo que faltaba era **decir que es una cota**.

Solo **62** de las 789 escriben alguna tabla
ellas mismas. Para el resto -las funciones puras- la cota es lo unico que hay, y por
eso se sigue publicando: sin ella, `compute_snapshot` tendria radio cero.

## A · si toco una TABLA

| tabla | la escriben | rutas que la leen | rutas que la escriben |
|---|---|---|---|
| [`bot_estado`](TABLAS.md#bot-estado) | 2 | **2** | 0 |
| [`daily_session_agg`](TABLAS.md#daily-session-agg) | 2 | **22** | 0 |
| [`daily_verdict_outcome`](TABLAS.md#daily-verdict-outcome) | 1 | **3** | 0 |
| [`daily_verdict_snapshot`](TABLAS.md#daily-verdict-snapshot) | 1 | **3** | 0 |
| [`data_gap`](TABLAS.md#data-gap) | 17 | **21** | 0 |
| [`derivados_vivo`](TABLAS.md#derivados-vivo) | 1 | **1** | 0 |
| [`entrada_latido`](TABLAS.md#entrada-latido) | 1 | **2** | 0 |
| [`entrada_registro`](TABLAS.md#entrada-registro) | 1 | **2** | 0 |
| [`entrada_reglamento`](TABLAS.md#entrada-reglamento) | 1 | **2** | 0 |
| [`entrada_resultado`](TABLAS.md#entrada-resultado) | 1 | **2** | 2 |
| [`external_macro_observation`](TABLAS.md#external-macro-observation) | 2 | **3** | 0 |
| [`funding_rate`](TABLAS.md#funding-rate) | 1 | **7** | 0 |
| [`futures_trades_agg`](TABLAS.md#futures-trades-agg) | 2 | **7** | 0 |
| [`futures_trades_realtime`](TABLAS.md#futures-trades-realtime) | 1 | **17** | 0 |
| [`liquidations`](TABLAS.md#liquidations) | 2 | **5** | 0 |
| [`liquidations_realtime`](TABLAS.md#liquidations-realtime) | 1 | **15** | 0 |
| [`long_short_ratio`](TABLAS.md#long-short-ratio) | 2 | **3** | 0 |
| [`macro_event`](TABLAS.md#macro-event) | 2 | **3** | 0 |
| [`market_feed_health`](TABLAS.md#market-feed-health) | 4 | **11** | 0 |
| [`metric_baseline`](TABLAS.md#metric-baseline) | 1 | **15** | 0 |
| [`metrics_snapshot`](TABLAS.md#metrics-snapshot) | 2 | **9** | 0 |
| [`ohlcv`](TABLAS.md#ohlcv) | 4 | **41** | 0 |
| [`oi_bybit`](TABLAS.md#oi-bybit) | 1 | **3** | 0 |
| [`open_interest`](TABLAS.md#open-interest) | 1 | **20** | 0 |
| [`orderbook_depth`](TABLAS.md#orderbook-depth) | 1 | **1** | 0 |
| [`orderbook_snapshot`](TABLAS.md#orderbook-snapshot) | 2 | **15** | 0 |
| [`orderflow_paso`](TABLAS.md#orderflow-paso) | 0 | **1** | 0 |
| [`pipeline_heartbeat`](TABLAS.md#pipeline-heartbeat) | 3 | **14** | 1 |
| [`predicted_funding_rate`](TABLAS.md#predicted-funding-rate) | 1 | **3** | 0 |
| [`scalp_signal_snapshot`](TABLAS.md#scalp-signal-snapshot) | 1 | **5** | 0 |
| [`signal_execution_snapshot`](TABLAS.md#signal-execution-snapshot) | 1 | **1** | 0 |
| [`signal_observation`](TABLAS.md#signal-observation) | 1 | **7** | 0 |
| [`signal_outcome`](TABLAS.md#signal-outcome) | 4 | **3** | 0 |
| [`signal_outcome_final_visibility`](TABLAS.md#signal-outcome-final-visibility) | 1 | **1** | 0 |
| [`signal_replay_frame`](TABLAS.md#signal-replay-frame) | 1 | **1** | 0 |
| [`spot_trades_agg`](TABLAS.md#spot-trades-agg) | 3 | **12** | 0 |
| [`spot_trades_realtime`](TABLAS.md#spot-trades-realtime) | 2 | **13** | 0 |

## B · si toco una FUNCION

789 funciones alcanzan alguna ruta. Ordenadas por radio total. **Abre solo el
fichero de su modulo**: `impacto/<modulo>.md`.

| funcion | sitio | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`app.rutas.comun.validate_symbol`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:25` | 66 | **0** | 0 | **66** |
| [`app.daily_agg.apply_retention`](impacto/app-daily_agg.md) | `app/daily_agg.py:647` | 0 | **56** | 57 ↑ | **56** |
| [`app.ingest.rollup_ohlcv_5m`](impacto/app-ingest.md) | `app/ingest.py:188` | 0 | **41** | 49 ↑ | **41** |
| [`app.ingest.upsert_ohlcv`](impacto/app-ingest.md) | `app/ingest.py:105` | 0 | **41** | 49 ↑ | **41** |
| [`app.scalp_logic.as_float`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:925` | 38 | **0** | 11 ↑ | **38** |
| [`app.rutas.comun.rechaza_parametros_desconocidos`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:146` | 33 | **0** | 0 | **33** |
| [`app.rutas.comun._utc_iso`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:139` | 32 | **0** | 0 | **32** |
| [`app.scalp_logic._explicit_as_of`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2591` | 25 | **0** | 0 | **25** |
| [`app.scalp_logic.resolve_matrix_as_of`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2597` | 24 | **0** | 12 ↑ | **24** |
| [`app.daily_agg.compute_session`](impacto/app-daily_agg.md) | `app/daily_agg.py:143` | 0 | **22** | 53 ↑ | **22** |
| [`app.rutas.comun.records`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:31` | 22 | **0** | 14 ↑ | **22** |
| [`app.derivados.escribe`](impacto/app-derivados.md) | `app/derivados.py:332` | 0 | **22** | 22 | **22** |
| [`app.rutas.comun._orderflow`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:163` | 22 | **0** | 0 | **22** |
| [`app.data_gaps.reconcile_cadence_coverage`](impacto/app-data_gaps.md) | `app/data_gaps.py:489` | 0 | **21** | 52 ↑ | **21** |
| [`app.scalp_collector.declare_liquidation_silence`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:493` | 0 | **21** | 36 ↑ | **21** |
| [`app.derivados.declara_parada_anterior`](impacto/app-derivados.md) | `app/derivados.py:349` | 0 | **21** | 22 ↑ | **21** |
| [`app.data_gaps._mark_unrecoverable`](impacto/app-data_gaps.md) | `app/data_gaps.py:1247` | 0 | **21** | 21 | **21** |
| [`app.data_gaps._record_recovery_failure`](impacto/app-data_gaps.md) | `app/data_gaps.py:1272` | 0 | **21** | 21 | **21** |
| [`app.data_gaps.archive_beyond_source_horizon`](impacto/app-data_gaps.md) | `app/data_gaps.py:737` | 0 | **21** | 21 | **21** |
| [`app.data_gaps.archive_source_response_absence`](impacto/app-data_gaps.md) | `app/data_gaps.py:807` | 0 | **21** | 21 | **21** |
| [`app.data_gaps.close_partitioned_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:1060` | 0 | **21** | 21 | **21** |
| [`app.data_gaps.record_data_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:302` | 0 | **21** | 21 | **21** |
| [`app.data_gaps.recover_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:1289` | 0 | **21** | 21 | **21** |
| [`app.libro.declara_hueco`](impacto/app-libro.md) | `app/libro.py:837` | 0 | **21** | 21 | **21** |
| [`app.orderflow.declara_hueco`](impacto/app-orderflow.md) | `app/orderflow.py:786` | 0 | **21** | 21 | **21** |
| [`app.data_gaps.blocking_requirement_keys`](impacto/app-data_gaps.md) | `app/data_gaps.py:123` | 19 | **0** | 15 ↑ | **19** |
| [`app.scalp_collector._write_combined_realtime`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:907` | 0 | **17** | 22 ↑ | **17** |
| [`app.metrics.current_nyse_start`](impacto/app-metrics.md) | `app/metrics.py:52` | 16 | **0** | 15 ↑ | **16** |
| [`app.daily_agg._store_baseline`](impacto/app-daily_agg.md) | `app/daily_agg.py:773` | 0 | **15** | 52 ↑ | **15** |
| [`app.data_gaps._aware_utc`](impacto/app-data_gaps.md) | `app/data_gaps.py:72` | 15 | **0** | 21 ↑ | **15** |
| [`app.data_gaps._validated_window`](impacto/app-data_gaps.md) | `app/data_gaps.py:78` | 15 | **0** | 21 ↑ | **15** |
| [`app.scalp_logic.load_baselines`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:163` | 15 | **0** | 11 ↑ | **15** |
| [`app.scalp_collector._write_combined_books`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1037` | 0 | **15** | 20 ↑ | **15** |
| [`app.scalp_collector.flush_books`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:962` | 0 | **15** | 20 ↑ | **15** |
| [`app.scalp_collector.flush_liquidations`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1095` | 0 | **15** | 20 ↑ | **15** |
| [`app.scalp_logic._resample_highs_lows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1232` | 15 | **0** | 0 | **15** |
| [`app.db.heartbeat`](impacto/app-db.md) | `app/db.py:465` | 1 | **14** | 52 ↑ | **14** |
| [`app.db.heartbeat_component`](impacto/app-db.md) | `app/db.py:501` | 0 | **14** | 49 ↑ | **14** |
| [`app.db.heartbeat_shard`](impacto/app-db.md) | `app/db.py:583` | 0 | **14** | 28 ↑ | **14** |
| [`app.scalp_logic.baseline_band`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:139` | 14 | **0** | 11 ↑ | **14** |
| [`app.interpretation.number`](impacto/app-interpretation.md) | `app/interpretation.py:10` | 14 | **0** | 3 ↑ | **14** |
| [`app.data_gaps.coverage_entry`](impacto/app-data_gaps.md) | `app/data_gaps.py:268` | 14 | **0** | 0 | **14** |
| [`app.ws_collector.flush_realtime`](impacto/app-ws_collector.md) | `app/ws_collector.py:402` | 0 | **13** | 13 | **13** |
| [`app.data_gaps.expected_buckets`](impacto/app-data_gaps.md) | `app/data_gaps.py:260` | 12 | **0** | 21 ↑ | **12** |
| [`app.metrics.cobertura_suficiente`](impacto/app-metrics.md) | `app/metrics.py:44` | 12 | **0** | 9 ↑ | **12** |
| [`app.metrics.optional_finite`](impacto/app-metrics.md) | `app/metrics.py:82` | 12 | **0** | 9 ↑ | **12** |
| [`app.ws_collector._write_minute`](impacto/app-ws_collector.md) | `app/ws_collector.py:253` | 0 | **12** | 19 ↑ | **12** |
| [`app.scalp_logic._flow_coverage_reason`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2624` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic._flow_windows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2654` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic._gap_and_baseline`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4461` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic._gap_threshold_seconds`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4431` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic._gap_too_large`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4443` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic.spot_flow_windows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2861` | 12 | **0** | 0 | **12** |
| [`app.scalp_collector._restore_liquidation_heartbeat`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:715` | 0 | **11** | 36 ↑ | **11** |
| [`app.db._mark_feed_shard_health`](impacto/app-db.md) | `app/db.py:713` | 0 | **11** | 27 ↑ | **11** |
| [`app.scalp_logic.basis_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:236` | 11 | **0** | 11 ↑ | **11** |
| [`app.scalp_logic.classify_absorption`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:198` | 11 | **0** | 11 ↑ | **11** |
| [`app.db._mark_feed_unhealthy`](impacto/app-db.md) | `app/db.py:663` | 0 | **11** | 11 | **11** |
| [`app.db.mark_feed_connected`](impacto/app-db.md) | `app/db.py:635` | 0 | **11** | 11 | **11** |
| [`app.scalp_logic._as_utc_datetime`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:548` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic._contiguous_measured_suffix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:975` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic._oi_change_pct`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4642` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic._realtime_flow`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4558` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic.compute_scalp_summary`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:633` | 10 | **0** | 25 ↑ | **10** |
| [`app.scalp_logic.scalp_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:330` | 10 | **0** | 25 ↑ | **10** |
| [`app.scalp_logic._closed_5m_oi_bounds`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:99` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._closed_window_move_pct`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:595` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._first_present`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:507` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._liquidation_window_measured`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:519` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._measured_event_sum`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:563` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic.scalp_bias_label`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:297` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic.score_component`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:322` | 10 | **0** | 11 ↑ | **10** |
| [`app.setups.classify_oi`](impacto/app-setups.md) | `app/setups.py:162` | 10 | **0** | 11 ↑ | **10** |
| [`app.setups.oi_price_reading`](impacto/app-setups.md) | `app/setups.py:228` | 10 | **0** | 11 ↑ | **10** |
| [`app.data_gaps.align_down`](impacto/app-data_gaps.md) | `app/data_gaps.py:247` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._complete_tail_values`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:965` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._coverage_status`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:571` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._structure_from_swings`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2377` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._swings`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2363` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._utc_now`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:73` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic.flow_confirmation`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4810` | 10 | **0** | 0 | **10** |
| [`app.setups._sign`](impacto/app-setups.md) | `app/setups.py:95` | 10 | **0** | 0 | **10** |
| [`app.metrics.insert_snapshot`](impacto/app-metrics.md) | `app/metrics.py:744` | 0 | **9** | 9 | **9** |
| [`app.scalp_logic._atr`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3256` | 9 | **0** | 0 | **9** |
| [`app.scalp_logic._tr_series`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3245` | 9 | **0** | 0 | **9** |
| [`app.scalp_logic.structure_detail`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2434` | 8 | **0** | 3 ↑ | **8** |
| [`app.scalp_logic.trend_matrix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6336` | 8 | **0** | 3 ↑ | **8** |
| [`app.scalp_logic._dsr`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2426` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic._flow_imbalance`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2609` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic._flow_rate`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2617` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.bars_incomplete_inside`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1303` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.futures_flow_windows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2932` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.spot_con_guarda`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2871` | 8 | **0** | 0 | **8** |
| [`app.signal_ledger.persist_signal_observations`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:227` | 0 | **7** | 25 ↑ | **7** |
| [`app.scalp_collector._write_combined_minute`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:936` | 0 | **7** | 22 ↑ | **7** |
| [`app.scalp_collector.cleanup_expired_rows`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1735` | 0 | **7** | 20 ↑ | **7** |
| [`app.data_gaps.declared_gap_windows`](impacto/app-data_gaps.md) | `app/data_gaps.py:212` | 7 | **0** | 0 | **7** |
| [`app.interpretation._barrier_candidates`](impacto/app-interpretation.md) | `app/interpretation.py:684` | 7 | **0** | 0 | **7** |
| [`app.interpretation._barrier_zones`](impacto/app-interpretation.md) | `app/interpretation.py:779` | 7 | **0** | 0 | **7** |
| [`app.interpretation.price_barrier_read`](impacto/app-interpretation.md) | `app/interpretation.py:877` | 7 | **0** | 0 | **7** |
| [`app.rutas.comun.mask_gapped_series_rows`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:35` | 7 | **0** | 0 | **7** |
| [`app.rutas.series.historical_interval_value`](impacto/app-rutas-series.md) | `app/rutas/series.py:45` | 7 | **0** | 0 | **7** |
| [`app.scalp_logic._pct_rank`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1861` | 7 | **0** | 0 | **7** |
| [`app.scalp_logic.delta_matrix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4674` | 7 | **0** | 0 | **7** |
| [`app.scalp_logic.price_barriers`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1309` | 7 | **0** | 0 | **7** |
| [`app.orderflow_lectura._barrido_liquidaciones`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:1015` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.cubos_tolerados`](impacto/app-rutas-series.md) | `app/rutas/series.py:101` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.declared_series_response`](impacto/app-rutas-series.md) | `app/rutas/series.py:230` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.lo_pedido`](impacto/app-rutas-series.md) | `app/rutas/series.py:149` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.minutos_de_las_filas`](impacto/app-rutas-series.md) | `app/rutas/series.py:109` | 6 | **0** | 0 | **6** |
| [`app.scalp_logic._profile`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3892` | 6 | **0** | 0 | **6** |
| [`app.scalp_logic.volume_profile`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3929` | 6 | **0** | 0 | **6** |
| [`app.scalp_collector.persist_scalp_signals`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1510` | 0 | **5** | 25 ↑ | **5** |
| [`app.ingest.upsert_liquidations`](impacto/app-ingest.md) | `app/ingest.py:297` | 0 | **5** | 18 ↑ | **5** |
| [`app.db._ingest_required_max_ages`](impacto/app-db.md) | `app/db.py:47` | 5 | **0** | 14 ↑ | **5** |
| [`app.db.required_heartbeat_failures`](impacto/app-db.md) | `app/db.py:166` | 5 | **0** | 14 ↑ | **5** |
| [`app.scalp_logic.cross_asset`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3671` | 5 | **0** | 3 ↑ | **5** |
| [`app.scalp_logic.macro_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1939` | 5 | **0** | 3 ↑ | **5** |
| [`app.scalp_logic.passive_flow`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6208` | 5 | **0** | 3 ↑ | **5** |
| [`app.scalp_logic._beta`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3636` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._binned`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3650` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._classify_passive`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6175` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._conditional_outcome`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1899` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._forward_returns`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1889` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._pearson`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3623` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._regime`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1870` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._returns`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3615` | 5 | **0** | 0 | **5** |
| [`app.interpretation.evaluate_setups`](impacto/app-interpretation.md) | `app/interpretation.py:139` | 4 | **0** | 49 ↑ | **4** |
| [`app.scalp_logic.compute_swing_score`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6510` | 4 | **0** | 3 ↑ | **4** |
| [`app.ai_context.data_confidence_row`](impacto/app-ai_context.md) | `app/ai_context.py:532` | 4 | **0** | 0 | **4** |
| [`app.ai_context.quality_score`](impacto/app-ai_context.md) | `app/ai_context.py:615` | 4 | **0** | 0 | **4** |
| [`app.db.ai_context_required_max_ages`](impacto/app-db.md) | `app/db.py:63` | 4 | **0** | 0 | **4** |
| [`app.interpretation._memory_features`](impacto/app-interpretation.md) | `app/interpretation.py:372` | 4 | **0** | 0 | **4** |
| [`app.interpretation.market_memory_read`](impacto/app-interpretation.md) | `app/interpretation.py:400` | 4 | **0** | 0 | **4** |
| [`app.rutas.comun.ventana_pedida`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:317` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic._liquidation_feed_quality_status`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4205` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.data_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4363` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.market_impact`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5893` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.market_memory`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1739` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.reference_levels`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3521` | 4 | **0** | 0 | **4** |
| [`app.zones._atr_abs`](impacto/app-zones.md) | `app/zones.py:545` | 4 | **0** | 0 | **4** |
| [`app.zones._edge_episodes`](impacto/app-zones.md) | `app/zones.py:525` | 4 | **0** | 0 | **4** |
| [`app.zones._ols_slope`](impacto/app-zones.md) | `app/zones.py:497` | 4 | **0** | 0 | **4** |
| [`app.zones._rotations`](impacto/app-zones.md) | `app/zones.py:509` | 4 | **0** | 0 | **4** |
| [`app.zones.range_validate_read`](impacto/app-zones.md) | `app/zones.py:561` | 4 | **0** | 0 | **4** |
| [`app.config.get_settings`](impacto/app-config.md) | `app/config.py:342` | 3 | **0** | 53 ↑ | **3** |
| [`app.daily_agg.materialize_daily_verdict_outcomes`](impacto/app-daily_agg.md) | `app/daily_agg.py:523` | 0 | **3** | 49 ↑ | **3** |
| [`app.daily_agg.persist_verdicts`](impacto/app-daily_agg.md) | `app/daily_agg.py:355` | 0 | **3** | 49 ↑ | **3** |
| [`app.external_macro.refresh_external_macro`](impacto/app-external_macro.md) | `app/external_macro.py:526` | 0 | **3** | 18 ↑ | **3** |
| [`app.ingest.upsert_long_short`](impacto/app-ingest.md) | `app/ingest.py:330` | 0 | **3** | 18 ↑ | **3** |
| [`app.signal_outcomes._defer_missing_path`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:217` | 0 | **3** | 11 ↑ | **3** |
| [`app.signal_outcomes._finalize_evaluated`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:241` | 0 | **3** | 11 ↑ | **3** |
| [`app.signal_outcomes._finalize_not_evaluable`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:189` | 0 | **3** | 11 ↑ | **3** |
| [`app.signal_outcomes.schedule_signal_outcomes`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:155` | 0 | **3** | 11 ↑ | **3** |
| [`app.ai_context._corte_unico`](impacto/app-ai_context.md) | `app/ai_context.py:851` | 3 | **0** | 0 | **3** |
| [`app.ai_context._round_number`](impacto/app-ai_context.md) | `app/ai_context.py:227` | 3 | **0** | 0 | **3** |
| [`app.ai_context.build_operator_read`](impacto/app-ai_context.md) | `app/ai_context.py:743` | 3 | **0** | 0 | **3** |
| [`app.ai_context.compact_dict`](impacto/app-ai_context.md) | `app/ai_context.py:254` | 3 | **0** | 0 | **3** |
| [`app.ai_context.compact_value`](impacto/app-ai_context.md) | `app/ai_context.py:238` | 3 | **0** | 0 | **3** |
| [`app.ai_context.latest_snapshot`](impacto/app-ai_context.md) | `app/ai_context.py:299` | 3 | **0** | 0 | **3** |
| [`app.ai_context.orderbook_freshness`](impacto/app-ai_context.md) | `app/ai_context.py:664` | 3 | **0** | 0 | **3** |
| [`app.external_macro._direction`](impacto/app-external_macro.md) | `app/external_macro.py:204` | 3 | **0** | 0 | **3** |
| [`app.external_macro._metric`](impacto/app-external_macro.md) | `app/external_macro.py:219` | 3 | **0** | 0 | **3** |
| [`app.external_macro._pct_change`](impacto/app-external_macro.md) | `app/external_macro.py:198` | 3 | **0** | 0 | **3** |
| [`app.external_macro._pillar`](impacto/app-external_macro.md) | `app/external_macro.py:266` | 3 | **0** | 0 | **3** |
| [`app.external_macro._state`](impacto/app-external_macro.md) | `app/external_macro.py:211` | 3 | **0** | 0 | **3** |
| [`app.external_macro.align_with_internal`](impacto/app-external_macro.md) | `app/external_macro.py:463` | 3 | **0** | 0 | **3** |
| [`app.external_macro.build_external_macro_context`](impacto/app-external_macro.md) | `app/external_macro.py:271` | 3 | **0** | 0 | **3** |
| [`app.external_macro.external_macro_context`](impacto/app-external_macro.md) | `app/external_macro.py:485` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_observation`](impacto/app-interpretation.md) | `app/interpretation.py:521` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_side`](impacto/app-interpretation.md) | `app/interpretation.py:570` | 3 | **0** | 0 | **3** |
| [`app.interpretation._percentile`](impacto/app-interpretation.md) | `app/interpretation.py:368` | 3 | **0** | 0 | **3** |
| [`app.interpretation.cvd_swing_read`](impacto/app-interpretation.md) | `app/interpretation.py:578` | 3 | **0** | 0 | **3** |
| [`app.interpretation.daily_flow_read`](impacto/app-interpretation.md) | `app/interpretation.py:208` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.daily_data`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:202` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.declara_ventana`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:350` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.latest_snapshot`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:175` | 3 | **0** | 0 | **3** |
| [`app.rutas.estructura.sella_respuesta`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:231` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._banda`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5421` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._bps`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5347` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._buckets_observados`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3308` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._closes_1min`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3235` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._cvd_fut_window`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1026` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._cvd_src`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2951` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._feed_status`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4240` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._flow_bias`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4876` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._intraday_divergences`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2077` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._oi_coverage`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3320` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._oi_quadrant`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3278` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._pivot_structure`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:941` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._realized_vol`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3264` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._return_stdev_pct`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2064` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._sign_vote`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:959` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._slope_pct`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2032` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._structure_layer`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:994` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.coherencia_del_plan`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5354` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.context_metadata`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3989` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.cvd_matrix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3010` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.divergence_scan`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2205` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.execution_assessment`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5430` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.feed_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4080` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.feed_quality_view`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5656` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.funding_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3714` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.liquidation_map`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3787` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.market_structure`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1046` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.max_internal_gap`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4514` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.metric_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4269` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.oi_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3351` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.positioning_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5998` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.profile_view`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4889` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.scalp_absorption`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5699` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.scalp_basis`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5855` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.scalp_liquidations`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5794` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.volatility_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3471` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.wyckoff_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1685` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._atr_abs`](impacto/app-wyckoff.md) | `app/wyckoff.py:183` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._bar_date`](impacto/app-wyckoff.md) | `app/wyckoff.py:42` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._bias_read`](impacto/app-wyckoff.md) | `app/wyckoff.py:263` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._candidate_rank`](impacto/app-wyckoff.md) | `app/wyckoff.py:83` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._clamp`](impacto/app-wyckoff.md) | `app/wyckoff.py:25` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._clean_bars`](impacto/app-wyckoff.md) | `app/wyckoff.py:54` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._events`](impacto/app-wyckoff.md) | `app/wyckoff.py:197` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._phase`](impacto/app-wyckoff.md) | `app/wyckoff.py:401` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._quantile`](impacto/app-wyckoff.md) | `app/wyckoff.py:29` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._range_bounds`](impacto/app-wyckoff.md) | `app/wyckoff.py:66` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._session_date`](impacto/app-wyckoff.md) | `app/wyckoff.py:251` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._signed_balance`](impacto/app-wyckoff.md) | `app/wyckoff.py:178` | 3 | **0** | 0 | **3** |
| [`app.wyckoff.detect_latest_range`](impacto/app-wyckoff.md) | `app/wyckoff.py:99` | 3 | **0** | 0 | **3** |
| [`app.wyckoff.wyckoff_auto_read`](impacto/app-wyckoff.md) | `app/wyckoff.py:447` | 3 | **0** | 0 | **3** |
| [`app.metrics.session_bounds`](impacto/app-metrics.md) | `app/metrics.py:63` | 2 | **0** | 53 ↑ | **2** |
| [`app.scalp_logic.swing_score`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6661` | 2 | **0** | 49 ↑ | **2** |
| [`app.entradas.reglamento.cargar_valido`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:387` | 2 | **0** | 16 ↑ | **2** |
| [`app.entradas.reglamento.valores`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:119` | 2 | **0** | 16 ↑ | **2** |
| [`app.entradas.reglamento.versiones_en_curso`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:395` | 2 | **0** | 16 ↑ | **2** |
| [`app.ai_context._armar_sobre`](impacto/app-ai_context.md) | `app/ai_context.py:905` | 2 | **0** | 0 | **2** |
| [`app.ai_context.build_ai_symbol_context`](impacto/app-ai_context.md) | `app/ai_context.py:887` | 2 | **0** | 0 | **2** |
| [`app.ai_context.daily_data`](impacto/app-ai_context.md) | `app/ai_context.py:306` | 2 | **0** | 0 | **2** |
| [`app.ai_context.daily_history`](impacto/app-ai_context.md) | `app/ai_context.py:395` | 2 | **0** | 0 | **2** |
| [`app.ai_context.field_disambiguation`](impacto/app-ai_context.md) | `app/ai_context.py:75` | 2 | **0** | 0 | **2** |
| [`app.ai_context.latest_orderbook`](impacto/app-ai_context.md) | `app/ai_context.py:676` | 2 | **0** | 0 | **2** |
| [`app.ai_context.liquidation_levels`](impacto/app-ai_context.md) | `app/ai_context.py:704` | 2 | **0** | 0 | **2** |
| [`app.ai_context.local_alerts`](impacto/app-ai_context.md) | `app/ai_context.py:793` | 2 | **0** | 0 | **2** |
| [`app.ai_context.normalize_profile`](impacto/app-ai_context.md) | `app/ai_context.py:220` | 2 | **0** | 0 | **2** |
| [`app.ai_context.recent_signals`](impacto/app-ai_context.md) | `app/ai_context.py:688` | 2 | **0** | 0 | **2** |
| [`app.ai_context.rough_token_estimate`](impacto/app-ai_context.md) | `app/ai_context.py:284` | 2 | **0** | 0 | **2** |
| [`app.ai_context.sin_perder_los_nulos`](impacto/app-ai_context.md) | `app/ai_context.py:265` | 2 | **0** | 0 | **2** |
| [`app.ai_context.verdict_history`](impacto/app-ai_context.md) | `app/ai_context.py:487` | 2 | **0** | 0 | **2** |
| [`app.bot.servicio.Bot.latido`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:597` | 0 | **2** | 2 | **2** |
| [`app.bot.vigia.pasada`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:688` | 0 | **2** | 2 | **2** |
| [`app.entradas.papel._pendiente`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:63` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel._sin_resultado`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:74` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel._usd`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:59` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel.cuenta`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:87` | 2 | **0** | 0 | **2** |
| [`app.entradas.registro.insertar`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:180` | 0 | **2** | 2 | **2** |
| [`app.entradas.registro.latir`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:219` | 0 | **2** | 2 | **2** |
| [`app.entradas.registro.registrar_reglamento`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:66` | 0 | **2** | 2 | **2** |
| [`app.entradas.reglamento._texto`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:127` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento._valida_apuestas`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:308` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento._valida_bloque`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:131` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento._valida_calendario`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:229` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento._valida_version`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:150` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.apuestas`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:340` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.canonico`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:57` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.cargar`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:383` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.celdas`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:302` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.contenido_bloque`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:75` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.contenido_revision`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:92` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.diferencia_con_padre`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:418` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.huella`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:64` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.huella_bloque`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:88` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.huella_revision`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:115` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.instante`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:68` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.registros_esperados`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:444` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.revision_vigente`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:409` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.validar`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:357` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.reglamento.version`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:405` | 2 | **0** | 0 | **2** |
| [`app.entradas.reglamento.version_activa`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:400` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._cero`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:503` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._cobros`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:488` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._minuto`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:187` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._pata`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:217` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._t`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:175` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor._t23`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:481` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor.cobros_funding`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:207` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.entrada_t`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:196` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.foto_de`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:191` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor.iso`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:183` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor.resolver`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:228` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.ventana`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:201` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados.barrido`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:138` | 2 | **0** | 0 | **2** |
| [`app.entradas.resultados.de_filas`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:119` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados.guardar`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:104` | 2 | **2** | 2 | **2** |
| [`app.entradas.resultados.resolver_fila`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:89` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.ruta._hipotesis`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:357` | 2 | **0** | 0 | **2** |
| [`app.entradas.ruta._reglamento`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:379` | 2 | **0** | 0 | **2** |
| [`app.entradas.ruta._resumen`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:164` | 2 | **0** | 0 | **2** |
| [`app.entradas.ruta.construir`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:207` | 2 | **0** | 0 | **2** |
| [`app.field_disambiguation.build`](impacto/app-field_disambiguation.md) | `app/field_disambiguation.py:72` | 2 | **0** | 0 | **2** |
| [`app.rutas.comun.scalp_persistence`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:420` | 2 | **0** | 0 | **2** |
| [`app.rutas.estructura._session_window`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:66` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.horizon_structure`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1758` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.hypothesis_evidence`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5081` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.liquidation_burst`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1815` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.setup_confirmation_bundle`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2523` | 2 | **0** | 0 | **2** |
| [`app.setups._apertura`](impacto/app-setups.md) | `app/setups.py:815` | 2 | **0** | 0 | **2** |
| [`app.setups._bars_closed_beyond`](impacto/app-setups.md) | `app/setups.py:877` | 2 | **0** | 0 | **2** |
| [`app.setups._breakout_frontier`](impacto/app-setups.md) | `app/setups.py:758` | 2 | **0** | 0 | **2** |
| [`app.setups._gap_in`](impacto/app-setups.md) | `app/setups.py:870` | 2 | **0** | 0 | **2** |
| [`app.setups._last_pivots`](impacto/app-setups.md) | `app/setups.py:996` | 2 | **0** | 0 | **2** |
| [`app.setups._level_defended`](impacto/app-setups.md) | `app/setups.py:1079` | 2 | **0** | 0 | **2** |
| [`app.setups._norm_bars`](impacto/app-setups.md) | `app/setups.py:794` | 2 | **0** | 0 | **2** |
| [`app.setups._obs`](impacto/app-setups.md) | `app/setups.py:733` | 2 | **0** | 0 | **2** |
| [`app.setups._pullback`](impacto/app-setups.md) | `app/setups.py:1003` | 2 | **0** | 0 | **2** |
| [`app.setups._retest_done`](impacto/app-setups.md) | `app/setups.py:960` | 2 | **0** | 0 | **2** |
| [`app.setups._returned_inside`](impacto/app-setups.md) | `app/setups.py:916` | 2 | **0** | 0 | **2** |
| [`app.setups._structure_event`](impacto/app-setups.md) | `app/setups.py:675` | 2 | **0** | 0 | **2** |
| [`app.setups._tolerance`](impacto/app-setups.md) | `app/setups.py:779` | 2 | **0** | 0 | **2** |
| [`app.setups.build_setup_context`](impacto/app-setups.md) | `app/setups.py:1192` | 2 | **0** | 0 | **2** |
| [`app.setups.episodio`](impacto/app-setups.md) | `app/setups.py:843` | 2 | **0** | 0 | **2** |
| [`app.setups.evaluate_setup`](impacto/app-setups.md) | `app/setups.py:1330` | 2 | **0** | 0 | **2** |
| [`app.setups.setup_observables`](impacto/app-setups.md) | `app/setups.py:1148` | 2 | **0** | 0 | **2** |
| [`app.setups.split_hypothesis`](impacto/app-setups.md) | `app/setups.py:88` | 2 | **0** | 0 | **2** |
| [`app.scalp_collector._write_ladders`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1005` | 0 | **1** | 20 ↑ | **1** |
| [`app.api.health`](impacto/app-api.md) | `app/api.py:1122` | 1 | **0** | 14 ↑ | **1** |
| [`app.api.latido_vigia`](impacto/app-api.md) | `app/api.py:1107` | 1 | **0** | 14 ↑ | **1** |
| [`app.db.db_identity`](impacto/app-db.md) | `app/db.py:120` | 1 | **0** | 14 ↑ | **1** |
| [`app.db.healthz_required_max_ages`](impacto/app-db.md) | `app/db.py:54` | 1 | **0** | 14 ↑ | **1** |
| [`app.db.heartbeat_max_age`](impacto/app-db.md) | `app/db.py:151` | 1 | **0** | 14 ↑ | **1** |
| [`app.signal_execution.persist_signal_execution_snapshots`](impacto/app-signal_execution.md) | `app/signal_execution.py:429` | 0 | **1** | 11 ↑ | **1** |
| [`app.signal_ledger.classify_signal_observation`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:62` | 1 | **0** | 11 ↑ | **1** |
| [`app.signal_replay.persist_signal_replay_frame`](impacto/app-signal_replay.md) | `app/signal_replay.py:90` | 0 | **1** | 11 ↑ | **1** |
| [`app.signal_ledger._finite`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:52` | 1 | **0** | 7 ↑ | **1** |
| [`app.ai_context._dura`](impacto/app-ai_context.md) | `app/ai_context.py:1427` | 1 | **0** | 0 | **1** |
| [`app.ai_context._hora`](impacto/app-ai_context.md) | `app/ai_context.py:1423` | 1 | **0** | 0 | **1** |
| [`app.ai_context._sin_lado`](impacto/app-ai_context.md) | `app/ai_context.py:1321` | 1 | **0** | 0 | **1** |
| [`app.ai_context.build_ai_context`](impacto/app-ai_context.md) | `app/ai_context.py:1075` | 1 | **0** | 0 | **1** |
| [`app.ai_context.build_mesa_decide`](impacto/app-ai_context.md) | `app/ai_context.py:1567` | 1 | **0** | 0 | **1** |
| [`app.ai_context.campo_mesa`](impacto/app-ai_context.md) | `app/ai_context.py:1281` | 1 | **0** | 0 | **1** |
| [`app.ai_context.frase_del_instante`](impacto/app-ai_context.md) | `app/ai_context.py:1435` | 1 | **0** | 0 | **1** |
| [`app.ai_context.palabra_de_la_decision`](impacto/app-ai_context.md) | `app/ai_context.py:1212` | 1 | **0** | 0 | **1** |
| [`app.ai_context.palabra_registrada`](impacto/app-ai_context.md) | `app/ai_context.py:1416` | 1 | **0** | 0 | **1** |
| [`app.ai_context.palabra_sostenida`](impacto/app-ai_context.md) | `app/ai_context.py:1442` | 1 | **0** | 0 | **1** |
| [`app.api._parse_heartbeat_detail`](impacto/app-api.md) | `app/api.py:965` | 1 | **0** | 0 | **1** |
| [`app.api.ai_context`](impacto/app-api.md) | `app/api.py:904` | 1 | **0** | 0 | **1** |
| [`app.api.ai_context_bundle`](impacto/app-api.md) | `app/api.py:921` | 1 | **0** | 0 | **1** |
| [`app.api.ai_profiles`](impacto/app-api.md) | `app/api.py:942` | 1 | **0** | 0 | **1** |
| [`app.api.carry_matriz`](impacto/app-api.md) | `app/api.py:248` | 1 | **0** | 0 | **1** |
| [`app.api.context_metadata_endpoint`](impacto/app-api.md) | `app/api.py:501` | 1 | **0** | 0 | **1** |
| [`app.api.cross_asset_endpoint`](impacto/app-api.md) | `app/api.py:508` | 1 | **0** | 0 | **1** |
| [`app.api.cvd_matrix_endpoint`](impacto/app-api.md) | `app/api.py:536` | 1 | **0** | 0 | **1** |
| [`app.api.dashboard_state`](impacto/app-api.md) | `app/api.py:873` | 1 | **0** | 0 | **1** |
| [`app.api.data_confidence`](impacto/app-api.md) | `app/api.py:568` | 1 | **0** | 0 | **1** |
| [`app.api.desk_state`](impacto/app-api.md) | `app/api.py:316` | 1 | **0** | 0 | **1** |
| [`app.api.entradas`](impacto/app-api.md) | `app/api.py:267` | 1 | **0** | 0 | **1** |
| [`app.api.espacio`](impacto/app-api.md) | `app/api.py:1335` | 1 | **0** | 0 | **1** |
| [`app.api.external_macro_endpoint`](impacto/app-api.md) | `app/api.py:551` | 1 | **0** | 0 | **1** |
| [`app.api.flow_spot_vs_perp`](impacto/app-api.md) | `app/api.py:461` | 1 | **0** | 0 | **1** |
| [`app.api.flujo`](impacto/app-api.md) | `app/api.py:1328` | 1 | **0** | 0 | **1** |
| [`app.api.flujo_neto_ruta`](impacto/app-api.md) | `app/api.py:1304` | 1 | **0** | 0 | **1** |
| [`app.api.funding_context_endpoint`](impacto/app-api.md) | `app/api.py:487` | 1 | **0** | 0 | **1** |
| [`app.api.index`](impacto/app-api.md) | `app/api.py:1351` | 1 | **0** | 0 | **1** |
| [`app.api.libro`](impacto/app-api.md) | `app/api.py:1343` | 1 | **0** | 0 | **1** |
| [`app.api.liquidation_map_endpoint`](impacto/app-api.md) | `app/api.py:494` | 1 | **0** | 0 | **1** |
| [`app.api.macro_context_endpoint`](impacto/app-api.md) | `app/api.py:544` | 1 | **0** | 0 | **1** |
| [`app.api.market_impact_endpoint`](impacto/app-api.md) | `app/api.py:300` | 1 | **0** | 0 | **1** |
| [`app.api.mesa`](impacto/app-api.md) | `app/api.py:1312` | 1 | **0** | 0 | **1** |
| [`app.api.mesa_decide`](impacto/app-api.md) | `app/api.py:1248` | 1 | **0** | 0 | **1** |
| [`app.api.mesa_entradas`](impacto/app-api.md) | `app/api.py:1287` | 1 | **0** | 0 | **1** |
| [`app.api.metric_baselines`](impacto/app-api.md) | `app/api.py:443` | 1 | **0** | 0 | **1** |
| [`app.api.oi_context_endpoint`](impacto/app-api.md) | `app/api.py:515` | 1 | **0** | 0 | **1** |
| [`app.api.panel`](impacto/app-api.md) | `app/api.py:1322` | 1 | **0** | 0 | **1** |
| [`app.api.passive_flow_endpoint`](impacto/app-api.md) | `app/api.py:529` | 1 | **0** | 0 | **1** |
| [`app.api.posicion_abierta`](impacto/app-api.md) | `app/api.py:1067` | 1 | **0** | 0 | **1** |
| [`app.api.positioning`](impacto/app-api.md) | `app/api.py:308` | 1 | **0** | 0 | **1** |
| [`app.api.prometheus_metrics`](impacto/app-api.md) | `app/api.py:983` | 1 | **0** | 0 | **1** |
| [`app.api.quality_feeds`](impacto/app-api.md) | `app/api.py:427` | 1 | **0** | 0 | **1** |
| [`app.api.signal_base_rate`](impacto/app-api.md) | `app/api.py:748` | 1 | **0** | 0 | **1** |
| [`app.api.snapshot`](impacto/app-api.md) | `app/api.py:224` | 1 | **0** | 0 | **1** |
| [`app.api.stream`](impacto/app-api.md) | `app/api.py:1239` | 1 | **0** | 0 | **1** |
| [`app.api.stream_generator`](impacto/app-api.md) | `app/api.py:1191` | 1 | **0** | 0 | **1** |
| [`app.api.symbols`](impacto/app-api.md) | `app/api.py:219` | 1 | **0** | 0 | **1** |
| [`app.api.volatility_endpoint`](impacto/app-api.md) | `app/api.py:522` | 1 | **0** | 0 | **1** |
| [`app.breakout._atr`](impacto/app-breakout.md) | `app/breakout.py:58` | 1 | **0** | 0 | **1** |
| [`app.breakout._confirmation_checks`](impacto/app-breakout.md) | `app/breakout.py:330` | 1 | **0** | 0 | **1** |
| [`app.breakout._delta_usd`](impacto/app-breakout.md) | `app/breakout.py:77` | 1 | **0** | 0 | **1** |
| [`app.breakout._rate`](impacto/app-breakout.md) | `app/breakout.py:187` | 1 | **0** | 0 | **1** |
| [`app.breakout.attempt_features`](impacto/app-breakout.md) | `app/breakout.py:149` | 1 | **0** | 0 | **1** |
| [`app.breakout.breakout_read`](impacto/app-breakout.md) | `app/breakout.py:215` | 1 | **0** | 0 | **1** |
| [`app.breakout.build_corpus`](impacto/app-breakout.md) | `app/breakout.py:173` | 1 | **0** | 0 | **1** |
| [`app.breakout.classify_outcome`](impacto/app-breakout.md) | `app/breakout.py:125` | 1 | **0** | 0 | **1** |
| [`app.breakout.find_attempts`](impacto/app-breakout.md) | `app/breakout.py:90` | 1 | **0** | 0 | **1** |
| [`app.breakout.wilson_ci`](impacto/app-breakout.md) | `app/breakout.py:46` | 1 | **0** | 0 | **1** |
| [`app.carry._iso`](impacto/app-carry.md) | `app/carry.py:67` | 1 | **0** | 0 | **1** |
| [`app.carry._pct`](impacto/app-carry.md) | `app/carry.py:63` | 1 | **0** | 0 | **1** |
| [`app.carry.celda_completa`](impacto/app-carry.md) | `app/carry.py:53` | 1 | **0** | 0 | **1** |
| [`app.carry.coste_de_carry`](impacto/app-carry.md) | `app/carry.py:71` | 1 | **0** | 0 | **1** |
| [`app.carry.matriz_de_carry`](impacto/app-carry.md) | `app/carry.py:99` | 1 | **0** | 0 | **1** |
| [`app.carry.quien_paga`](impacto/app-carry.md) | `app/carry.py:88` | 1 | **0** | 0 | **1** |
| [`app.delta_profile._floor_log10`](impacto/app-delta_profile.md) | `app/delta_profile.py:79` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.bucket_index`](impacto/app-delta_profile.md) | `app/delta_profile.py:69` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.bucket_size`](impacto/app-delta_profile.md) | `app/delta_profile.py:56` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.delta_profile`](impacto/app-delta_profile.md) | `app/delta_profile.py:222` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.profile_read`](impacto/app-delta_profile.md) | `app/delta_profile.py:115` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.value_area`](impacto/app-delta_profile.md) | `app/delta_profile.py:92` | 1 | **0** | 0 | **1** |
| [`app.derivados_lectura._texto`](impacto/app-derivados_lectura.md) | `app/derivados_lectura.py:26` | 1 | **0** | 0 | **1** |
| [`app.derivados_lectura.derivados_vivo`](impacto/app-derivados_lectura.md) | `app/derivados_lectura.py:42` | 1 | **0** | 0 | **1** |
| [`app.derivados_lectura.venue`](impacto/app-derivados_lectura.md) | `app/derivados_lectura.py:34` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._ancla_no_puede`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:580` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._base`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:335` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._de`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:514` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._decide`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:250` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._disparado`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:463` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._distancia`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:322` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._fila_corta`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:420` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._firmeza`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:371` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._fraccion`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:188` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._hora`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:361` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._muestra`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:545` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._orden`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:520` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._papel`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:427` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._papeles`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:529` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._precio`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:175` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._r`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:184` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._requisitos`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:347` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._resolutor`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:769` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._resultado`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:379` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._rotulo_de`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:366` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._significado`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:201` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._sombra`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:504` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._vigilando`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:355` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista._zona`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:317` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista.componer`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:631` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista.construir`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:603` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista.pasada_en_curso`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:560` | 1 | **0** | 0 | **1** |
| [`app.entradas.vista.precio_ahora`](impacto/app-entradas-vista.md) | `app/entradas/vista.py:165` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura._escalera`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:490` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.mensaje`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:507` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.parametros`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:518` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.paso_de`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:78` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.reagrega`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:90` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.ultimo`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:600` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.venues_de`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:68` | 1 | **0** | 0 | **1** |
| [`app.orderflow.nivel_de`](impacto/app-orderflow.md) | `app/orderflow.py:547` | 1 | **0** | 0 | **1** |
| [`app.orderflow_lectura.activo_de`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:75` | 1 | **0** | 0 | **1** |
| [`app.orderflow_lectura.pasos`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:100` | 1 | **0** | 0 | **1** |
| [`app.orderflow_lectura.texto`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:53` | 1 | **0** | 0 | **1** |
| [`app.posicion._fecha`](impacto/app-posicion.md) | `app/posicion.py:47` | 1 | **0** | 0 | **1** |
| [`app.posicion._iso`](impacto/app-posicion.md) | `app/posicion.py:43` | 1 | **0** | 0 | **1** |
| [`app.posicion._num`](impacto/app-posicion.md) | `app/posicion.py:57` | 1 | **0** | 0 | **1** |
| [`app.posicion.agregado`](impacto/app-posicion.md) | `app/posicion.py:61` | 1 | **0** | 0 | **1** |
| [`app.posicion.excursion`](impacto/app-posicion.md) | `app/posicion.py:76` | 1 | **0** | 0 | **1** |
| [`app.posicion.funding`](impacto/app-posicion.md) | `app/posicion.py:97` | 1 | **0** | 0 | **1** |
| [`app.posicion.liquidaciones`](impacto/app-posicion.md) | `app/posicion.py:66` | 1 | **0** | 0 | **1** |
| [`app.posicion.posicion`](impacto/app-posicion.md) | `app/posicion.py:121` | 1 | **0** | 0 | **1** |
| [`app.rango._hechos`](impacto/app-rango.md) | `app/rango.py:204` | 1 | **0** | 0 | **1** |
| [`app.rango._prueba`](impacto/app-rango.md) | `app/rango.py:107` | 1 | **0** | 0 | **1** |
| [`app.rango._pruebas`](impacto/app-rango.md) | `app/rango.py:111` | 1 | **0** | 0 | **1** |
| [`app.rango._ventana`](impacto/app-rango.md) | `app/rango.py:51` | 1 | **0** | 0 | **1** |
| [`app.rango._veredicto`](impacto/app-rango.md) | `app/rango.py:219` | 1 | **0** | 0 | **1** |
| [`app.rango.estructura_de_rango`](impacto/app-rango.md) | `app/rango.py:268` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.daily`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:502` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.delta_profile_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:195` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.divergences_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:390` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.hypothesis`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:86` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.level_breakout_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:310` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.market_memory_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:397` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.price_barriers_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:225` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.range_validate_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:275` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.rango_estructura`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:335` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.reference_levels_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:362` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.setup`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:588` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.structure`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:495` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.structure_detail_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:383` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.swing_score_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:369` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.trading_profile`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:168` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.trend_matrix_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:376` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.verdicts`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:404` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.volume_profile_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:188` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.wyckoff_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:327` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.zone_analysis_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:248` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_cobertura`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:75` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_fotos`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:27` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_honda`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:61` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_mapa`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:43` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_referencia`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:22` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_ultimo`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:92` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_cinta`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:64` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_cobertura`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:94` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_footprint`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:26` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:79` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_ahora`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:195` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_capa`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:226` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_spot`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:219` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_zona`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:200` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_indicadores`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:162` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_ordenes`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:176` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_perfil`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:48` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_referencia`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:18` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_sesiones`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:110` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_tamanos`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:214` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_tpo`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:127` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_vwap`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:143` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp._slippage_para`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:137` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.liquidation_levels`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:344` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_absorption`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:172` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_alerts`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:188` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_basis`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:337` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_delta_matrix`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:51` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_execution_cost`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:80` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_liquidations`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:181` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_orderbook`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:156` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_signals`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:294` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_summary`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:43` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.statistical_alerts`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:252` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_execution`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:349` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_ledger`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:132` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_outcomes`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:263` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_replay`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:437` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_visibility`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:521` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.cvd`](impacto/app-rutas-series.md) | `app/rutas/series.py:439` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.cvd_divergence`](impacto/app-rutas-series.md) | `app/rutas/series.py:605` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.cvd_spot`](impacto/app-rutas-series.md) | `app/rutas/series.py:502` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.declarar_tramo_no_medible`](impacto/app-rutas-series.md) | `app/rutas/series.py:827` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.liquidation_series`](impacto/app-rutas-series.md) | `app/rutas/series.py:775` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.ohlcv`](impacto/app-rutas-series.md) | `app/rutas/series.py:370` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.oi`](impacto/app-rutas-series.md) | `app/rutas/series.py:724` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.unpriced_candles_are_not_covered`](impacto/app-rutas-series.md) | `app/rutas/series.py:55` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.whale_delta`](impacto/app-rutas-series.md) | `app/rutas/series.py:880` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.execution_cost`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5573` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.level_breakout`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1711` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.range_validate`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1586` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.spot_perp_flow`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6077` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.walk_book`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5269` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.zone_analysis`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1438` | 1 | **0** | 0 | **1** |
| [`app.signal_visibility._certify_final_outcomes_once`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:249` | 0 | **1** | 1 | **1** |
| [`app.zones._atr_pct`](impacto/app-zones.md) | `app/zones.py:104` | 1 | **0** | 0 | **1** |
| [`app.zones._clamp`](impacto/app-zones.md) | `app/zones.py:100` | 1 | **0** | 0 | **1** |
| [`app.zones._effort_result`](impacto/app-zones.md) | `app/zones.py:128` | 1 | **0** | 0 | **1** |
| [`app.zones._narrative`](impacto/app-zones.md) | `app/zones.py:420` | 1 | **0** | 0 | **1** |
| [`app.zones._oi_behaviour`](impacto/app-zones.md) | `app/zones.py:208` | 1 | **0** | 0 | **1** |
| [`app.zones._percentile`](impacto/app-zones.md) | `app/zones.py:121` | 1 | **0** | 0 | **1** |
| [`app.zones._rejection`](impacto/app-zones.md) | `app/zones.py:194` | 1 | **0** | 0 | **1** |
| [`app.zones.zone_character_read`](impacto/app-zones.md) | `app/zones.py:220` | 1 | **0** | 0 | **1** |
| [`app.db.assert_service_ownership`](impacto/app-db.md) | `app/db.py:357` | 0 | **0** | 65 ↑ | **0** |
| [`app.db.fenced_transaction`](impacto/app-db.md) | `app/db.py:389` | 0 | **0** | 65 ↑ | **0** |
| [`app.partitioning.apply_temporal_retention`](impacto/app-partitioning.md) | `app/partitioning.py:86` | 0 | **0** | 58 ↑ | **0** |
| [`app.daily_agg.retencion_o_aplazar`](impacto/app-daily_agg.md) | `app/daily_agg.py:700` | 0 | **0** | 57 ↑ | **0** |
| [`app.db.heartbeat_owned`](impacto/app-db.md) | `app/db.py:489` | 0 | **0** | 55 ↑ | **0** |
| [`app.daily_agg.backfill`](impacto/app-daily_agg.md) | `app/daily_agg.py:301` | 0 | **0** | 53 ↑ | **0** |
| [`app.daily_agg.latest_closed_session_date`](impacto/app-daily_agg.md) | `app/daily_agg.py:47` | 0 | **0** | 53 ↑ | **0** |
| [`app.daily_agg.refresh_baselines`](impacto/app-daily_agg.md) | `app/daily_agg.py:759` | 0 | **0** | 52 ↑ | **0** |
| [`app.ingest._reconcile_persisted_cadence`](impacto/app-ingest.md) | `app/ingest.py:460` | 0 | **0** | 52 ↑ | **0** |
| [`app.ingest._reconcile_response_cadence`](impacto/app-ingest.md) | `app/ingest.py:624` | 0 | **0** | 52 ↑ | **0** |
| [`app.cutoffs.ClosedCutoff.at`](impacto/app-cutoffs.md) | `app/cutoffs.py:22` | 0 | **0** | 51 ↑ | **0** |
| [`app.metrics.compute_and_store_all`](impacto/app-metrics.md) | `app/metrics.py:779` | 0 | **0** | 51 ↑ | **0** |
| [`app.ingest.finite`](impacto/app-ingest.md) | `app/ingest.py:50` | 0 | **0** | 50 ↑ | **0** |
| [`app.ingest.rows_for`](impacto/app-ingest.md) | `app/ingest.py:93` | 0 | **0** | 50 ↑ | **0** |
| [`app.ingest.valid_ts`](impacto/app-ingest.md) | `app/ingest.py:63` | 0 | **0** | 50 ↑ | **0** |
| [`app.daily_agg.cycle`](impacto/app-daily_agg.md) | `app/daily_agg.py:845` | 0 | **0** | 49 ↑ | **0** |
| [`app.daily_agg.rollup_open_interest_daily`](impacto/app-daily_agg.md) | `app/daily_agg.py:578` | 0 | **0** | 49 ↑ | **0** |
| [`app.daily_agg.ventana_barrido_5m`](impacto/app-daily_agg.md) | `app/daily_agg.py:633` | 0 | **0** | 49 ↑ | **0** |
| [`app.ingest._coverage_heartbeat_detail`](impacto/app-ingest.md) | `app/ingest.py:692` | 0 | **0** | 49 ↑ | **0** |
| [`app.ingest.barrido_cadencia_persistido`](impacto/app-ingest.md) | `app/ingest.py:573` | 0 | **0** | 49 ↑ | **0** |
| [`app.ingest.publish_snapshot`](impacto/app-ingest.md) | `app/ingest.py:371` | 0 | **0** | 49 ↑ | **0** |
| [`app.ingest.ventana_barrido_cadencia`](impacto/app-ingest.md) | `app/ingest.py:545` | 0 | **0** | 49 ↑ | **0** |
| [`app.metrics.certified_metrics_cutoff`](impacto/app-metrics.md) | `app/metrics.py:367` | 0 | **0** | 49 ↑ | **0** |
| [`app.ingest.ingest_ohlcv_cycle`](impacto/app-ingest.md) | `app/ingest.py:751` | 0 | **0** | 48 ↑ | **0** |
| [`app.db.acquire_service_lock`](impacto/app-db.md) | `app/db.py:318` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.create_pool`](impacto/app-db.md) | `app/db.py:218` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.monitor_service_lock`](impacto/app-db.md) | `app/db.py:399` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.read_db_identity`](impacto/app-db.md) | `app/db.py:125` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.sync_market_catalog`](impacto/app-db.md) | `app/db.py:291` | 0 | **0** | 40 ↑ | **0** |
| [`app.partitioning.ensure_temporal_partitions`](impacto/app-partitioning.md) | `app/partitioning.py:81` | 0 | **0** | 40 ↑ | **0** |
| [`app.guardian.base_contesta`](impacto/app-guardian.md) | `app/guardian.py:132` | 0 | **0** | 39 ↑ | **0** |
| [`app.db.mark_feed_shard_degraded`](impacto/app-db.md) | `app/db.py:856` | 0 | **0** | 36 ↑ | **0** |
| [`app.scalp_collector.reset_liquidation_feed_health`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:679` | 0 | **0** | 36 ↑ | **0** |
| [`app.db.wait_for_stop_or_lock_loss`](impacto/app-db.md) | `app/db.py:430` | 0 | **0** | 33 ↑ | **0** |
| [`app.scalp_collector.owns_global_cleanup`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1731` | 0 | **0** | 32 ↑ | **0** |
| [`app.data_gaps.record_event_stream_loss`](impacto/app-data_gaps.md) | `app/data_gaps.py:363` | 0 | **0** | 27 ↑ | **0** |
| [`app.db.mark_feed_shard_connected`](impacto/app-db.md) | `app/db.py:832` | 0 | **0** | 27 ↑ | **0** |
| [`app.scalp_collector.all_expected_fresh`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:742` | 0 | **0** | 27 ↑ | **0** |
| [`app.scalp_collector.monitor`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1615` | 0 | **0** | 27 ↑ | **0** |
| [`app.scalp_collector.persist_liquidation_health_snapshot`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:618` | 0 | **0** | 27 ↑ | **0** |
| [`app.scalp_collector.vigila_canal_mudo`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1690` | 0 | **0** | 27 ↑ | **0** |
| [`app.scalp_collector._write_liquidation_health`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:548` | 0 | **0** | 26 ↑ | **0** |
| [`app.signal_outcomes.materialize_due_signal_outcomes`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:289` | 0 | **0** | 25 ↑ | **0** |
| [`app.signal_visibility.run_certification_cycle`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:373` | 0 | **0** | 25 ↑ | **0** |
| [`app.daily_agg._coverage_complete`](impacto/app-daily_agg.md) | `app/daily_agg.py:75` | 0 | **0** | 22 ↑ | **0** |
| [`app.daily_agg._expected_session_samples`](impacto/app-daily_agg.md) | `app/daily_agg.py:66` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados._corre`](impacto/app-derivados.md) | `app/derivados.py:470` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados._hasta`](impacto/app-derivados.md) | `app/derivados.py:366` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados._ts`](impacto/app-derivados.md) | `app/derivados.py:328` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.cortador`](impacto/app-derivados.md) | `app/derivados.py:379` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.escritor`](impacto/app-derivados.md) | `app/derivados.py:384` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.estado`](impacto/app-derivados.md) | `app/derivados.py:415` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.latido`](impacto/app-derivados.md) | `app/derivados.py:426` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.poda`](impacto/app-derivados.md) | `app/derivados.py:439` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.relevo`](impacto/app-derivados.md) | `app/derivados.py:400` | 0 | **0** | 22 ↑ | **0** |
| [`app.derivados.sondeo`](impacto/app-derivados.md) | `app/derivados.py:373` | 0 | **0** | 22 ↑ | **0** |
| [`app.metrics.liquidation_history_observation`](impacto/app-metrics.md) | `app/metrics.py:284` | 0 | **0** | 22 ↑ | **0** |
| [`app.scalp_collector._write_trade_rows`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:850` | 0 | **0** | 22 ↑ | **0** |
| [`app.scalp_collector.flush_trades`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:750` | 0 | **0** | 22 ↑ | **0** |
| [`app.data_gaps.DataGap.from_record`](impacto/app-data_gaps.md) | `app/data_gaps.py:1157` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps._cubierto_por_otro_detector`](impacto/app-data_gaps.md) | `app/data_gaps.py:454` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps._load_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:1237` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps.missing_cadence_windows`](impacto/app-data_gaps.md) | `app/data_gaps.py:393` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps.partition_gap_by_source_coverage`](impacto/app-data_gaps.md) | `app/data_gaps.py:982` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps.partition_runs`](impacto/app-data_gaps.md) | `app/data_gaps.py:937` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps.recover_unresolved_gaps`](impacto/app-data_gaps.md) | `app/data_gaps.py:1356` | 0 | **0** | 21 ↑ | **0** |
| [`app.data_gaps.validate_recovery`](impacto/app-data_gaps.md) | `app/data_gaps.py:1193` | 0 | **0** | 21 ↑ | **0** |
| [`app.libro._evidencia`](impacto/app-libro.md) | `app/libro.py:844` | 0 | **0** | 21 ↑ | **0** |
| [`app.libro._olvida`](impacto/app-libro.md) | `app/libro.py:874` | 0 | **0** | 21 ↑ | **0** |
| [`app.libro._ts`](impacto/app-libro.md) | `app/libro.py:833` | 0 | **0** | 21 ↑ | **0** |
| [`app.libro.declara_parada_anterior`](impacto/app-libro.md) | `app/libro.py:919` | 0 | **0** | 21 ↑ | **0** |
| [`app.libro.escribe_minuto`](impacto/app-libro.md) | `app/libro.py:853` | 0 | **0** | 21 ↑ | **0** |
| [`app.libro.vuelca`](impacto/app-libro.md) | `app/libro.py:885` | 0 | **0** | 21 ↑ | **0** |
| [`app.orderflow._trozos`](impacto/app-orderflow.md) | `app/orderflow.py:860` | 0 | **0** | 21 ↑ | **0** |
| [`app.orderflow._ts`](impacto/app-orderflow.md) | `app/orderflow.py:782` | 0 | **0** | 21 ↑ | **0** |
| [`app.orderflow.declara_parada_anterior`](impacto/app-orderflow.md) | `app/orderflow.py:997` | 0 | **0** | 21 ↑ | **0** |
| [`app.orderflow.escribe_minutos`](impacto/app-orderflow.md) | `app/orderflow.py:794` | 0 | **0** | 21 ↑ | **0** |
| [`app.ws_collector.heartbeat_loop`](impacto/app-ws_collector.md) | `app/ws_collector.py:575` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector._corre`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1796` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.binance_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1129` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.binance_market_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1249` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.bybit_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1303` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.cleanup`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1766` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.drenar_minutos`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:821` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.handle_binance`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1188` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.handle_bybit`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1394` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.mark_exchange_disconnected`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:737` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.persist_liquidation_feed_state`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:589` | 0 | **0** | 20 ↑ | **0** |
| [`app.ws_collector._base_contesta`](impacto/app-ws_collector.md) | `app/ws_collector.py:337` | 0 | **0** | 19 ↑ | **0** |
| [`app.ws_collector.drain_closed_minutes`](impacto/app-ws_collector.md) | `app/ws_collector.py:370` | 0 | **0** | 19 ↑ | **0** |
| [`app.ws_collector.flush_minute`](impacto/app-ws_collector.md) | `app/ws_collector.py:347` | 0 | **0** | 19 ↑ | **0** |
| [`app.external_macro._get`](impacto/app-external_macro.md) | `app/external_macro.py:520` | 0 | **0** | 18 ↑ | **0** |
| [`app.external_macro.parse_bls_calendar`](impacto/app-external_macro.md) | `app/external_macro.py:127` | 0 | **0** | 18 ↑ | **0** |
| [`app.external_macro.parse_coinglass_etf`](impacto/app-external_macro.md) | `app/external_macro.py:102` | 0 | **0** | 18 ↑ | **0** |
| [`app.external_macro.parse_fomc_calendar`](impacto/app-external_macro.md) | `app/external_macro.py:164` | 0 | **0** | 18 ↑ | **0** |
| [`app.external_macro.parse_fred_csv`](impacto/app-external_macro.md) | `app/external_macro.py:72` | 0 | **0** | 18 ↑ | **0** |
| [`app.external_macro.parse_stablecoin_history`](impacto/app-external_macro.md) | `app/external_macro.py:88` | 0 | **0** | 18 ↑ | **0** |
| [`app.ingest._liquidation_history_observation`](impacto/app-ingest.md) | `app/ingest.py:654` | 0 | **0** | 18 ↑ | **0** |
| [`app.ingest.ingest_metrics_cycle`](impacto/app-ingest.md) | `app/ingest.py:825` | 0 | **0** | 18 ↑ | **0** |
| [`app.ingest.source_response_buckets`](impacto/app-ingest.md) | `app/ingest.py:70` | 0 | **0** | 18 ↑ | **0** |
| [`app.ingest.upsert_ohlc_metric`](impacto/app-ingest.md) | `app/ingest.py:244` | 0 | **0** | 18 ↑ | **0** |
| [`app.scalp_collector.segundos_cubiertos`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:798` | 0 | **0** | 18 ↑ | **0** |
| [`app.entradas.servicio._latido_suelto`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:92` | 0 | **0** | 16 ↑ | **0** |
| [`app.entradas.servicio._pasada_async`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:235` | 0 | **0** | 16 ↑ | **0** |
| [`app.entradas.servicio.plan_de_marcha`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:76` | 0 | **0** | 16 ↑ | **0** |
| [`app.api._asienta_resultados`](impacto/app-api.md) | `app/api.py:116` | 0 | **0** | 14 ↑ | **0** |
| [`app.api.lifespan`](impacto/app-api.md) | `app/api.py:132` | 0 | **0** | 14 ↑ | **0** |
| [`app.coinalyze.validate_rate_budget`](impacto/app-coinalyze.md) | `app/coinalyze.py:116` | 0 | **0** | 14 ↑ | **0** |
| [`app.entradas.resultados.asentar_pendientes`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:178` | 0 | **0** | 14 ↑ | **0** |
| [`app.entradas.servicio.pasada`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:104` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest._corre`](impacto/app-ingest.md) | `app/ingest.py:1082` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.marca_error`](impacto/app-ingest.md) | `app/ingest.py:1047` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.run_aligned_feed`](impacto/app-ingest.md) | `app/ingest.py:1021` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.seconds_until_aligned_run`](impacto/app-ingest.md) | `app/ingest.py:1012` | 0 | **0** | 14 ↑ | **0** |
| [`app.liq_canal_mudo.vuelta`](impacto/app-liq_canal_mudo.md) | `app/liq_canal_mudo.py:149` | 0 | **0** | 14 ↑ | **0** |
| [`app.opciones_oi.vuelta`](impacto/app-opciones_oi.md) | `app/opciones_oi.py:202` | 0 | **0** | 14 ↑ | **0** |
| [`app.ratio_posiciones.vuelta`](impacto/app-ratio_posiciones.md) | `app/ratio_posiciones.py:199` | 0 | **0** | 14 ↑ | **0** |
| [`app.ratio_posiciones.vuelta_segura`](impacto/app-ratio_posiciones.md) | `app/ratio_posiciones.py:284` | 0 | **0** | 14 ↑ | **0** |
| [`app.scalp_collector.persist_liquidation_event_loss`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:655` | 0 | **0** | 14 ↑ | **0** |
| [`app.scalp_collector.reconecta_liquidaciones`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1716` | 0 | **0** | 14 ↑ | **0** |
| [`app.sharding.assigned_symbols`](impacto/app-sharding.md) | `app/sharding.py:13` | 0 | **0** | 13 ↑ | **0** |
| [`app.sharding.symbol_shard`](impacto/app-sharding.md) | `app/sharding.py:6` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector._corre`](impacto/app-ws_collector.md) | `app/ws_collector.py:653` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector.binance_consumer`](impacto/app-ws_collector.md) | `app/ws_collector.py:476` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector.binance_url`](impacto/app-ws_collector.md) | `app/ws_collector.py:226` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector.bybit_consumer`](impacto/app-ws_collector.md) | `app/ws_collector.py:522` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector.spot_pairs`](impacto/app-ws_collector.md) | `app/ws_collector.py:222` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector.valid_trade`](impacto/app-ws_collector.md) | `app/ws_collector.py:231` | 0 | **0** | 13 ↑ | **0** |
| [`app.escucha.segundos_sin_oir`](impacto/app-escucha.md) | `app/escucha.py:54` | 0 | **0** | 12 ↑ | **0** |
| [`app.ws_collector._cortes`](impacto/app-ws_collector.md) | `app/ws_collector.py:248` | 0 | **0** | 12 ↑ | **0** |
| [`app.ws_collector.segundos_cubiertos`](impacto/app-ws_collector.md) | `app/ws_collector.py:50` | 0 | **0** | 12 ↑ | **0** |
| [`app.db.mark_feed_degraded`](impacto/app-db.md) | `app/db.py:693` | 0 | **0** | 11 ↑ | **0** |
| [`app.db.mark_feed_error`](impacto/app-db.md) | `app/db.py:703` | 0 | **0** | 11 ↑ | **0** |
| [`app.db.mark_feed_shard_error`](impacto/app-db.md) | `app/db.py:881` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_execution.load_signal_execution_inputs`](impacto/app-signal_execution.md) | `app/signal_execution.py:410` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger._validated_required_fields`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:201` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger.decision_fingerprint`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:179` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger.select_reference_price`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:95` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger.serialize_signal_evidence`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:166` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes._aware_utc`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:57` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes._finite_positive`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:63` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes.compute_path_metrics`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:96` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes.expected_bar_timestamps`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:89` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_replay.replay_context_as_of`](impacto/app-signal_replay.md) | `app/signal_replay.py:76` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_visibility.certify_final_outcomes`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:357` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_visibility.certify_research_bundles`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:338` | 0 | **0** | 11 ↑ | **0** |
| [`app.metrics._liquidation_history_observed`](impacto/app-metrics.md) | `app/metrics.py:347` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.compute_regime`](impacto/app-metrics.md) | `app/metrics.py:198` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.compute_snapshot`](impacto/app-metrics.md) | `app/metrics.py:497` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.normalized_cvd_imbalance`](impacto/app-metrics.md) | `app/metrics.py:178` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.whale_classification`](impacto/app-metrics.md) | `app/metrics.py:98` | 0 | **0** | 9 ↑ | **0** |
| [`app.signal_execution._canonical_json`](impacto/app-signal_execution.md) | `app/signal_execution.py:139` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_execution.execution_snapshot_record`](impacto/app-signal_execution.md) | `app/signal_execution.py:263` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_outcomes.outcome_window`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:73` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_replay.canonical_json_object`](impacto/app-signal_replay.md) | `app/signal_replay.py:49` | 0 | **0** | 7 ↑ | **0** |
| [`app.external_macro._plain_html`](impacto/app-external_macro.md) | `app/external_macro.py:160` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._unfold_ics`](impacto/app-external_macro.md) | `app/external_macro.py:117` | 0 | **0** | 3 ↑ | **0** |
| [`app.bot.servicio._sin_nul`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:151` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.aperturas`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:280` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.errores_vigentes`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:323` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.js`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:161` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.limpia`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:138` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.posiciones_publicas`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:291` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.semana_iso`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:308` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._disco`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:356` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._entero`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:175` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._hora`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:427` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._muestras`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:183` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._nodo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:382` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._ojos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:226` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._recupera`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:305` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._systemctl_show`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:533` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.apunta_disco`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:332` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.disco_raiz`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:619` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.en_la_base`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:794` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.escribe_estado`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:526` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.inciertos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:292` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.juicio_respaldo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:434` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_despliegue`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:665` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_estado`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:514` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_meminfo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:654` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_nodo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:551` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_ojos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:678` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_recupera`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:609` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_serie`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:575` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.linea_diario`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:816` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.mensajes`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:502` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.mide_disco`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:593` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.pregunta_api`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:628` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.principal`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:804` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.problemas`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:112` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.recuerda`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:189` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.recuerda_nodo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:373` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.repite`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:297` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sin_juzgar`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:473` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sin_leer`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:452` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sin_leer_ojos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:269` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.transicion`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:487` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.unidad_bot`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:542` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.unidad_respaldo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:546` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.codigo.contenido`](impacto/app-entradas-codigo.md) | `app/entradas/codigo.py:48` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.codigo.piezas`](impacto/app-entradas-codigo.md) | `app/entradas/codigo.py:35` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.codigo.registradas`](impacto/app-entradas-codigo.md) | `app/entradas/codigo.py:56` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos._f`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:104` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.barras`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:146` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.cargar`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:222` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.flujos`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:186` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.libro`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:202` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.listos`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:302` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.vela_de_T_completa`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:295` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.velas_perfil`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:120` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.ventana_velas`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:111` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor._avanza`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:1033` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor._nuevo_episodio`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:999` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor._ocupaciones`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:827` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.arma`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:451` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.atr_mediana`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:225` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.completa`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:212` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.construir_zonas`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:290` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.de_iso`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:176` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.elegible`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:444` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.estructura`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:433` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.foto_canonica`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:184` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.grupos_por_comun`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:261` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.incompatibilidades`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:131` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.iso`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:171` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.paso`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:872` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.motor.solapan`](impacto/app-entradas-motor.md) | `app/entradas/motor.py:247` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.registro._argumentos`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:164` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.registro.cargar_previos`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:127` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.registro.como_sombra_tardia`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:175` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.registro.filas_esperadas`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:54` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.registro.ultimo_tick`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:233` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.registro.ventana_previos`](impacto/app-entradas-registro.md) | `app/entradas/registro.py:112` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._alineada`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:153` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._conexion_kw`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:63` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._hasta`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:171` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._pendientes`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:157` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio.evaluar_vela`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:178` | 0 | **0** | 2 ↑ | **0** |
| [`app.signal_execution._aware_utc`](impacto/app-signal_execution.md) | `app/signal_execution.py:127` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._cost_curve`](impacto/app-signal_execution.md) | `app/signal_execution.py:245` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._decode_depth_levels`](impacto/app-signal_execution.md) | `app/signal_execution.py:168` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._hash_book_payload`](impacto/app-signal_execution.md) | `app/signal_execution.py:150` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._ordered_depth`](impacto/app-signal_execution.md) | `app/signal_execution.py:189` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._aware_utc`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:141` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._validate_batch_size`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:147` | 0 | **0** | 1 ↑ | **0** |

La flecha ↑ marca las funciones cuya cota es mas ancha que su dato exacto: ahi el
numero de la cota **es un techo**, no una lista de afectadas.

## C · los tres controles de respuesta conocida

Un grafo de impacto es facil de mirar y dificil de creer: sale un numero y no hay con
que contrastarlo. Estos tres tienen respuesta conocida de antes, y los mide el propio
generador en cada corrida, asi que K88 los compara sin que nadie se acuerde de nada.

| control | esperado | cuadra |
|---|---|---|
| `compute_snapshot` | por_llamada vacio; por_tabla == las lectoras de metrics_snapshot | **si** |
| `spot_trades_agg` | 2 INSERT en app/ws_collector.py y 1 DELETE en app/daily_agg.py | **si** |
| `liquidations_realtime` | 1 escritor en app/scalp_collector.py:76 y 15 rutas lectoras | **si** |

Los tres cuadran: **True**.

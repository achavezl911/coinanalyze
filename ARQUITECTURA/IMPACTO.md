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

**Sobre las 1203 funciones con radio, 549 tienen la cota mas ancha que su k=0.** El 17 no era
falso -es una cota verdadera-: lo que faltaba era **decir que es una cota**.

Solo **161** de las 1203 escriben alguna tabla
ellas mismas. Para el resto -las funciones puras- la cota es lo unico que hay, y por
eso se sigue publicando: sin ella, `compute_snapshot` tendria radio cero.

## A · si toco una TABLA

| tabla | la escriben | rutas que la leen | rutas que la escriben |
|---|---|---|---|
| [`bot_estado`](TABLAS.md#bot-estado) | 2 | **2** | 0 |
| [`daily_session_agg`](TABLAS.md#daily-session-agg) | 4 | **28** | 0 |
| [`daily_verdict_outcome`](TABLAS.md#daily-verdict-outcome) | 1 | **3** | 0 |
| [`daily_verdict_snapshot`](TABLAS.md#daily-verdict-snapshot) | 1 | **3** | 0 |
| [`data_gap`](TABLAS.md#data-gap) | 40 | **19** | 0 |
| [`derivados_vivo`](TABLAS.md#derivados-vivo) | 1 | **1** | 0 |
| [`entrada_latido`](TABLAS.md#entrada-latido) | 1 | **2** | 0 |
| [`entrada_registro`](TABLAS.md#entrada-registro) | 1 | **2** | 0 |
| [`entrada_reglamento`](TABLAS.md#entrada-reglamento) | 1 | **2** | 0 |
| [`entrada_resultado`](TABLAS.md#entrada-resultado) | 1 | **2** | 2 |
| [`external_macro_observation`](TABLAS.md#external-macro-observation) | 2 | **3** | 0 |
| [`funding_rate`](TABLAS.md#funding-rate) | 2 | **7** | 0 |
| [`futures_trades_agg`](TABLAS.md#futures-trades-agg) | 3 | **7** | 0 |
| [`futures_trades_realtime`](TABLAS.md#futures-trades-realtime) | 1 | **19** | 0 |
| [`liquidations`](TABLAS.md#liquidations) | 2 | **8** | 0 |
| [`liquidations_realtime`](TABLAS.md#liquidations-realtime) | 2 | **16** | 0 |
| [`long_short_ratio`](TABLAS.md#long-short-ratio) | 3 | **3** | 0 |
| [`macro_event`](TABLAS.md#macro-event) | 2 | **3** | 0 |
| [`market_feed_health`](TABLAS.md#market-feed-health) | 4 | **13** | 0 |
| [`metric_baseline`](TABLAS.md#metric-baseline) | 1 | **15** | 0 |
| [`metrics_snapshot`](TABLAS.md#metrics-snapshot) | 2 | **9** | 0 |
| [`ohlcv`](TABLAS.md#ohlcv) | 7 | **44** | 0 |
| [`oi_bybit`](TABLAS.md#oi-bybit) | 4 | **3** | 0 |
| [`open_interest`](TABLAS.md#open-interest) | 4 | **20** | 0 |
| [`orderbook_depth`](TABLAS.md#orderbook-depth) | 1 | **2** | 0 |
| [`orderbook_snapshot`](TABLAS.md#orderbook-snapshot) | 2 | **15** | 0 |
| [`orderflow_paso`](TABLAS.md#orderflow-paso) | 0 | **1** | 0 |
| [`pipeline_heartbeat`](TABLAS.md#pipeline-heartbeat) | 4 | **14** | 1 |
| [`predicted_funding_rate`](TABLAS.md#predicted-funding-rate) | 2 | **3** | 0 |
| [`scalp_signal_snapshot`](TABLAS.md#scalp-signal-snapshot) | 1 | **5** | 0 |
| [`signal_execution_snapshot`](TABLAS.md#signal-execution-snapshot) | 1 | **1** | 0 |
| [`signal_observation`](TABLAS.md#signal-observation) | 1 | **7** | 0 |
| [`signal_outcome`](TABLAS.md#signal-outcome) | 4 | **2** | 0 |
| [`signal_outcome_final_visibility`](TABLAS.md#signal-outcome-final-visibility) | 1 | **1** | 0 |
| [`signal_replay_frame`](TABLAS.md#signal-replay-frame) | 1 | **1** | 0 |
| [`spot_trades_agg`](TABLAS.md#spot-trades-agg) | 9 | **13** | 0 |
| [`spot_trades_realtime`](TABLAS.md#spot-trades-realtime) | 2 | **16** | 0 |

## B · si toco una FUNCION

1203 funciones alcanzan alguna ruta. Ordenadas por radio total. **Abre solo el
fichero de su modulo**: `impacto/<modulo>.md`.

| funcion | sitio | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`app.rutas.comun.validate_symbol`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:29` | 68 | **0** | 0 | **68** |
| [`app.daily_agg.apply_retention`](impacto/app-daily_agg.md) | `app/daily_agg.py:1257` | 0 | **57** | 58 ↑ | **57** |
| [`app.vela_contraste.Contraste._escribe`](impacto/app-vela_contraste.md) | `app/vela_contraste.py:530` | 0 | **47** | 47 | **47** |
| [`app.datos.ohlcv.retencion`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:359` | 0 | **44** | 57 ↑ | **44** |
| [`app.daily_agg.asienta`](impacto/app-daily_agg.md) | `app/daily_agg.py:1530` | 0 | **44** | 52 ↑ | **44** |
| [`app.datos.ohlcv.pon_rehechas`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:270` | 0 | **44** | 52 ↑ | **44** |
| [`app.datos.ohlcv.quita`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:301` | 0 | **44** | 52 ↑ | **44** |
| [`app.datos.ohlcv.rollup_5m`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:337` | 0 | **44** | 52 ↑ | **44** |
| [`app.datos.ohlcv.upsert`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:333` | 0 | **44** | 52 ↑ | **44** |
| [`app.ingest.rollup_ohlcv_5m`](impacto/app-ingest.md) | `app/ingest.py:246` | 0 | **44** | 52 ↑ | **44** |
| [`app.ingest.upsert_ohlcv`](impacto/app-ingest.md) | `app/ingest.py:173` | 0 | **44** | 52 ↑ | **44** |
| [`app.datos.ohlcv.repone`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:328` | 0 | **44** | 47 ↑ | **44** |
| [`app.vela_contraste.Contraste._suma_la_de_cinco`](impacto/app-vela_contraste.md) | `app/vela_contraste.py:565` | 0 | **44** | 44 | **44** |
| [`app.scalp_logic.as_float`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:992` | 37 | **0** | 11 ↑ | **37** |
| [`app.rutas.comun.rechaza_parametros_desconocidos`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:153` | 34 | **0** | 0 | **34** |
| [`app.rutas.comun._utc_iso`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:146` | 32 | **0** | 0 | **32** |
| [`app.metrics.optional_finite`](impacto/app-metrics.md) | `app/metrics.py:104` | 29 | **0** | 9 ↑ | **29** |
| [`app.daily_agg.compute_session`](impacto/app-daily_agg.md) | `app/daily_agg.py:326` | 0 | **28** | 55 ↑ | **28** |
| [`app.daily_agg.pon_sesion`](impacto/app-daily_agg.md) | `app/daily_agg.py:636` | 0 | **28** | 28 | **28** |
| [`app.daily_agg.pon_spot_de_sesion`](impacto/app-daily_agg.md) | `app/daily_agg.py:598` | 0 | **28** | 28 | **28** |
| [`app.metrics.cobertura_suficiente`](impacto/app-metrics.md) | `app/metrics.py:58` | 26 | **0** | 9 ↑ | **26** |
| [`app.scalp_logic._explicit_as_of`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2367` | 26 | **0** | 0 | **26** |
| [`app.scalp_logic.resolve_matrix_as_of`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2373` | 25 | **0** | 12 ↑ | **25** |
| [`app.ingest.upsert_ohlc_metric`](impacto/app-ingest.md) | `app/ingest.py:265` | 0 | **24** | 37 ↑ | **24** |
| [`app.config.activo_pedido`](impacto/app-config.md) | `app/config.py:154` | 24 | **0** | 0 | **24** |
| [`app.data_gaps._aware_utc`](impacto/app-data_gaps.md) | `app/data_gaps.py:66` | 22 | **0** | 19 ↑ | **22** |
| [`app.datos.ohlcv.finales`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:205` | 22 | **0** | 15 ↑ | **22** |
| [`app.rutas.comun.records`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:38` | 22 | **0** | 14 ↑ | **22** |
| [`app.oi_monedas._finito`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:26` | 22 | **0** | 0 | **22** |
| [`app.rutas.comun._orderflow`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:170` | 22 | **0** | 0 | **22** |
| [`app.oi_monedas.cambio_pct`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:44` | 21 | **0** | 15 ↑ | **21** |
| [`app.datos.open_interest.retencion`](impacto/app-datos-open_interest.md) | `app/datos/open_interest.py:59` | 0 | **20** | 57 ↑ | **20** |
| [`app.datos.open_interest.upsert`](impacto/app-datos-open_interest.md) | `app/datos/open_interest.py:46` | 0 | **20** | 37 ↑ | **20** |
| [`app.oi_monedas.monedas`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:36` | 20 | **0** | 15 ↑ | **20** |
| [`app.datos.open_interest.quita`](impacto/app-datos-open_interest.md) | `app/datos/open_interest.py:55` | 0 | **20** | 20 | **20** |
| [`app.datos.open_interest.repone`](impacto/app-datos-open_interest.md) | `app/datos/open_interest.py:50` | 0 | **20** | 20 | **20** |
| [`app.derivados.escribe`](impacto/app-derivados.md) | `app/derivados.py:696` | 0 | **20** | 20 | **20** |
| [`app.data_gaps.reconcile_cadence_coverage`](impacto/app-data_gaps.md) | `app/data_gaps.py:491` | 0 | **19** | 55 ↑ | **19** |
| [`app.datos.data_gap.marca_velas`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:616` | 0 | **19** | 47 ↑ | **19** |
| [`app.data_gaps.concilia_contra_tabla`](impacto/app-data_gaps.md) | `app/data_gaps.py:734` | 0 | **19** | 37 ↑ | **19** |
| [`app.data_gaps.record_data_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:296` | 0 | **19** | 37 ↑ | **19** |
| [`app.datos.data_gap.archiva_ausencia_por_id`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:335` | 0 | **19** | 37 ↑ | **19** |
| [`app.datos.data_gap.reabre`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:330` | 0 | **19** | 37 ↑ | **19** |
| [`app.datos.data_gap.recupera_en_tabla`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:346` | 0 | **19** | 37 ↑ | **19** |
| [`app.ingest._declara_liquidaciones`](impacto/app-ingest.md) | `app/ingest.py:759` | 0 | **19** | 37 ↑ | **19** |
| [`app.scalp_collector.declare_liquidation_silence`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:377` | 0 | **19** | 35 ↑ | **19** |
| [`app.datos.data_gap.alarga_silencio_liquidaciones`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:515` | 0 | **19** | 27 ↑ | **19** |
| [`app.flujo_ventana.desde_minuto`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:266` | 19 | **0** | 11 ↑ | **19** |
| [`app.flujo_ventana.juzga`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:345` | 19 | **0** | 11 ↑ | **19** |
| [`app.scalp_collector._write_combined_realtime`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:795` | 0 | **19** | 26 ↑ | **19** |
| [`app.datos.data_gap.declara_hueco_derivados`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:480` | 0 | **19** | 20 ↑ | **19** |
| [`app.derivados.declara_parada_anterior`](impacto/app-derivados.md) | `app/derivados.py:715` | 0 | **19** | 20 ↑ | **19** |
| [`app.data_gaps._apunta_y_reabre`](impacto/app-data_gaps.md) | `app/data_gaps.py:476` | 0 | **19** | 19 | **19** |
| [`app.data_gaps._mark_unrecoverable`](impacto/app-data_gaps.md) | `app/data_gaps.py:1259` | 0 | **19** | 19 | **19** |
| [`app.data_gaps._record_recovery_failure`](impacto/app-data_gaps.md) | `app/data_gaps.py:1274` | 0 | **19** | 19 | **19** |
| [`app.data_gaps._rellena_tramo`](impacto/app-data_gaps.md) | `app/data_gaps.py:1658` | 0 | **19** | 19 | **19** |
| [`app.data_gaps.archive_beyond_source_horizon`](impacto/app-data_gaps.md) | `app/data_gaps.py:810` | 0 | **19** | 19 | **19** |
| [`app.data_gaps.archive_source_response_absence`](impacto/app-data_gaps.md) | `app/data_gaps.py:858` | 0 | **19** | 19 | **19** |
| [`app.data_gaps.close_partitioned_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:1088` | 0 | **19** | 19 | **19** |
| [`app.data_gaps.recover_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:1282` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.adjunta_prueba`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:634` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.apunta_fallo`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:433` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.apunta_intento_fichero`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:441` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.archiva_ausencia`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:385` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.archiva_horizonte`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:354` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.archiva_sin_eventos`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:419` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.archiva_sucesos_perdidos`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:521` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.cierra_partido`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:424` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.declara_hueco`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:446` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.declara_libro_parado`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:622` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.deshace_rebaja`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:598` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.devuelve`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:562` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.devuelve_trozo`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:572` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.junta`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:547` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.marca_irrecuperable`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:429` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.marca_recuperado`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:437` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.marca_spot`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:606` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.parte`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:541` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.quita_marcas_spot`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:612` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.quita_marcas_velas`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:644` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.quita_sueltos`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:588` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.quita_trozos`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:555` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.reabre_repuesto`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:578` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.recorta_hueco`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:457` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.recupera_por_cadencia`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:341` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.registra`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:322` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.repone`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:527` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.repone_suelto`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:531` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.tope_a_cobertura`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:468` | 0 | **19** | 19 | **19** |
| [`app.datos.data_gap.trozo`](impacto/app-datos-data_gap.md) | `app/datos/data_gap.py:536` | 0 | **19** | 19 | **19** |
| [`app.flujo_ventana._al_minuto`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:93` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana._cubos`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:234` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana._lee`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:277` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana._por_bolsa`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:392` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana._principios`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:326` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana.evento_hasta`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:58` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana.suma`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:420` | 19 | **0** | 0 | **19** |
| [`app.flujo_ventana.ultimo_cubo`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:65` | 19 | **0** | 0 | **19** |
| [`app.libro.declara_hueco`](impacto/app-libro.md) | `app/libro.py:1371` | 0 | **19** | 19 | **19** |
| [`app.orderflow.declara_hueco`](impacto/app-orderflow.md) | `app/orderflow.py:739` | 0 | **19** | 19 | **19** |
| [`app.orderflow.rebaja_minuto`](impacto/app-orderflow.md) | `app/orderflow.py:830` | 0 | **19** | 19 | **19** |
| [`app.orderflow_cobertura.dice_salto`](impacto/app-orderflow_cobertura.md) | `app/orderflow_cobertura.py:764` | 0 | **19** | 19 | **19** |
| [`app.datos.ohlcv.tabla_finales`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:238` | 18 | **0** | 52 ↑ | **18** |
| [`app.metrics.current_nyse_start`](impacto/app-metrics.md) | `app/metrics.py:66` | 18 | **0** | 15 ↑ | **18** |
| [`app.data_gaps._validated_window`](impacto/app-data_gaps.md) | `app/data_gaps.py:72` | 17 | **0** | 37 ↑ | **17** |
| [`app.data_gaps.blocking_requirement_keys`](impacto/app-data_gaps.md) | `app/data_gaps.py:117` | 17 | **0** | 15 ↑ | **17** |
| [`app.data_gaps.align_down`](impacto/app-data_gaps.md) | `app/data_gaps.py:241` | 17 | **0** | 0 | **17** |
| [`app.datos.liquidations_realtime.inserta`](impacto/app-datos-liquidations_realtime.md) | `app/datos/liquidations_realtime.py:35` | 0 | **16** | 21 ↑ | **16** |
| [`app.scalp_collector.drenar_liquidaciones`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1070` | 0 | **16** | 21 ↑ | **16** |
| [`app.scalp_collector.flush_liquidations`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1039` | 0 | **16** | 21 ↑ | **16** |
| [`app.datos.liquidations_realtime.restaura`](impacto/app-datos-liquidations_realtime.md) | `app/datos/liquidations_realtime.py:39` | 0 | **16** | 16 | **16** |
| [`app.ws_collector.flush_realtime`](impacto/app-ws_collector.md) | `app/ws_collector.py:455` | 0 | **16** | 16 | **16** |
| [`app.daily_agg._store_baseline`](impacto/app-daily_agg.md) | `app/daily_agg.py:1458` | 0 | **15** | 54 ↑ | **15** |
| [`app.scalp_logic.load_baselines`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:209` | 15 | **0** | 11 ↑ | **15** |
| [`app.scalp_collector._write_combined_books`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:969` | 0 | **15** | 21 ↑ | **15** |
| [`app.scalp_collector.flush_books`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:894` | 0 | **15** | 21 ↑ | **15** |
| [`app.scalp_logic._resample_highs_lows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1283` | 15 | **0** | 0 | **15** |
| [`app.db.heartbeat`](impacto/app-db.md) | `app/db.py:549` | 1 | **14** | 62 ↑ | **14** |
| [`app.db.heartbeat_component`](impacto/app-db.md) | `app/db.py:590` | 0 | **14** | 55 ↑ | **14** |
| [`app.db.heartbeat_shard`](impacto/app-db.md) | `app/db.py:672` | 0 | **14** | 32 ↑ | **14** |
| [`app.llegada.minutos`](impacto/app-llegada.md) | `app/llegada.py:46` | 14 | **0** | 11 ↑ | **14** |
| [`app.llegada.tope_minutos`](impacto/app-llegada.md) | `app/llegada.py:41` | 14 | **0** | 11 ↑ | **14** |
| [`app.scalp_logic.baseline_band`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:185` | 14 | **0** | 11 ↑ | **14** |
| [`app.interpretation.number`](impacto/app-interpretation.md) | `app/interpretation.py:14` | 14 | **0** | 3 ↑ | **14** |
| [`app.data_gaps.coverage_entry`](impacto/app-data_gaps.md) | `app/data_gaps.py:262` | 14 | **0** | 0 | **14** |
| [`app.db.retira_latido`](impacto/app-db.md) | `app/db.py:573` | 0 | **14** | 14 | **14** |
| [`app.edad.es_actual`](impacto/app-edad.md) | `app/edad.py:18` | 14 | **0** | 0 | **14** |
| [`app.llegada.ultima_escrita`](impacto/app-llegada.md) | `app/llegada.py:24` | 14 | **0** | 0 | **14** |
| [`app.oi_monedas.precio_de_barra_sql`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:74` | 14 | **0** | 0 | **14** |
| [`app.datos.spot_trades_agg.retencion`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:181` | 0 | **13** | 57 ↑ | **13** |
| [`app.scalp_collector._restore_liquidation_heartbeat`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:599` | 0 | **13** | 35 ↑ | **13** |
| [`app.datos.market_feed_health.latido_agregado`](impacto/app-datos-market_feed_health.md) | `app/datos/market_feed_health.py:181` | 0 | **13** | 27 ↑ | **13** |
| [`app.db._mark_feed_shard_health`](impacto/app-db.md) | `app/db.py:765` | 0 | **13** | 27 ↑ | **13** |
| [`app.ws_collector._write_minute`](impacto/app-ws_collector.md) | `app/ws_collector.py:331` | 0 | **13** | 23 ↑ | **13** |
| [`app.datos.market_feed_health.agregado`](impacto/app-datos-market_feed_health.md) | `app/datos/market_feed_health.py:169` | 0 | **13** | 13 | **13** |
| [`app.datos.market_feed_health.conectado`](impacto/app-datos-market_feed_health.md) | `app/datos/market_feed_health.py:146` | 0 | **13** | 13 | **13** |
| [`app.datos.market_feed_health.no_sano`](impacto/app-datos-market_feed_health.md) | `app/datos/market_feed_health.py:150` | 0 | **13** | 13 | **13** |
| [`app.datos.spot_trades_agg.da_por_enteros`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:170` | 0 | **13** | 13 | **13** |
| [`app.datos.spot_trades_agg.devuelve`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:175` | 0 | **13** | 13 | **13** |
| [`app.datos.spot_trades_agg.escribe_minuto`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:145` | 0 | **13** | 13 | **13** |
| [`app.datos.spot_trades_agg.repone`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:157` | 0 | **13** | 13 | **13** |
| [`app.datos.spot_trades_agg.repone_cortos_de_60`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:164` | 0 | **13** | 13 | **13** |
| [`app.db._mark_feed_unhealthy`](impacto/app-db.md) | `app/db.py:734` | 0 | **13** | 13 | **13** |
| [`app.db.mark_feed_connected`](impacto/app-db.md) | `app/db.py:724` | 0 | **13** | 13 | **13** |
| [`app.edad._vela`](impacto/app-edad.md) | `app/edad.py:35` | 13 | **0** | 0 | **13** |
| [`app.rutas.comun.ventana_por_defecto`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:187` | 13 | **0** | 0 | **13** |
| [`app.ws_collector._combina_enteros`](impacto/app-ws_collector.md) | `app/ws_collector.py:377` | 0 | **13** | 13 | **13** |
| [`app.ws_collector._pone_enteros`](impacto/app-ws_collector.md) | `app/ws_collector.py:373` | 0 | **13** | 13 | **13** |
| [`app.data_gaps.expected_buckets`](impacto/app-data_gaps.md) | `app/data_gaps.py:254` | 12 | **0** | 19 ↑ | **12** |
| [`app.flujo_ventana.flujo`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:443` | 12 | **0** | 11 ↑ | **12** |
| [`app.data_gaps.declared_gap_windows`](impacto/app-data_gaps.md) | `app/data_gaps.py:206` | 12 | **0** | 0 | **12** |
| [`app.oi_monedas.monedas_sql`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:63` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic._flow_coverage_reason`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2400` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic._flow_windows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2433` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic.spot_flow_windows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2644` | 12 | **0** | 0 | **12** |
| [`app.scalp_logic.basis_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:266` | 11 | **0** | 11 ↑ | **11** |
| [`app.scalp_logic.classify_absorption`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:228` | 11 | **0** | 11 ↑ | **11** |
| [`app.direccion.barras_de_sesiones`](impacto/app-direccion.md) | `app/direccion.py:27` | 11 | **0** | 0 | **11** |
| [`app.giros._de_un_lado`](impacto/app-giros.md) | `app/giros.py:23` | 11 | **0** | 0 | **11** |
| [`app.giros.giros`](impacto/app-giros.md) | `app/giros.py:36` | 11 | **0** | 0 | **11** |
| [`app.oi_monedas.cambio_de_ventana`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:79` | 11 | **0** | 0 | **11** |
| [`app.oi_monedas.cambio_pct_sql`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:69` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic._as_utc_datetime`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:609` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic._oi_change_pct`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4171` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic._realtime_flow`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4092` | 11 | **0** | 0 | **11** |
| [`app.scalp_logic.compute_scalp_summary`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:694` | 10 | **0** | 26 ↑ | **10** |
| [`app.scalp_logic.scalp_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:360` | 10 | **0** | 26 ↑ | **10** |
| [`app.config.realtime_leg_fresh`](impacto/app-config.md) | `app/config.py:206` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._closed_5m_oi_bounds`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:146` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._closed_window_move_pct`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:656` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._first_present`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:568` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._liquidation_window_measured`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:580` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._measured_event_sum`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:624` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic.scalp_bias_label`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:327` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic.score_component`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:352` | 10 | **0** | 11 ↑ | **10** |
| [`app.setups.classify_oi`](impacto/app-setups.md) | `app/setups.py:162` | 10 | **0** | 11 ↑ | **10** |
| [`app.setups.oi_price_reading`](impacto/app-setups.md) | `app/setups.py:228` | 10 | **0** | 11 ↑ | **10** |
| [`app.scalp_logic._complete_tail_values`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1014` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._coverage_status`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:632` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._estructura_de_barras`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2204` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._structure_from_swings`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2162` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic._utc_now`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:120` | 10 | **0** | 0 | **10** |
| [`app.scalp_logic.flow_confirmation`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4303` | 10 | **0** | 0 | **10** |
| [`app.setups._sign`](impacto/app-setups.md) | `app/setups.py:95` | 10 | **0** | 0 | **10** |
| [`app.datos.metrics_snapshot.retencion`](impacto/app-datos-metrics_snapshot.md) | `app/datos/metrics_snapshot.py:42` | 0 | **9** | 57 ↑ | **9** |
| [`app.datos.metrics_snapshot.inserta`](impacto/app-datos-metrics_snapshot.md) | `app/datos/metrics_snapshot.py:37` | 0 | **9** | 9 | **9** |
| [`app.edad.sin_precio`](impacto/app-edad.md) | `app/edad.py:39` | 9 | **0** | 0 | **9** |
| [`app.edad.vela_cerrada`](impacto/app-edad.md) | `app/edad.py:28` | 9 | **0** | 0 | **9** |
| [`app.medidas_precio._entera`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:53` | 9 | **0** | 0 | **9** |
| [`app.medidas_precio._inicio`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:47` | 9 | **0** | 0 | **9** |
| [`app.medidas_precio._media`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:71` | 9 | **0** | 0 | **9** |
| [`app.medidas_precio._numero`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:40` | 9 | **0** | 0 | **9** |
| [`app.medidas_precio.atr`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:77` | 9 | **0** | 0 | **9** |
| [`app.medidas_precio.rangos_verdaderos`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:58` | 9 | **0** | 0 | **9** |
| [`app.metrics.insert_snapshot`](impacto/app-metrics.md) | `app/metrics.py:869` | 0 | **9** | 9 | **9** |
| [`app.scalp_logic._acuerdo`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1033` | 9 | **0** | 0 | **9** |
| [`app.scalp_logic._precio_al_empezar`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5769` | 9 | **0** | 0 | **9** |
| [`app.datos.liquidations.retencion`](impacto/app-datos-liquidations.md) | `app/datos/liquidations.py:30` | 0 | **8** | 57 ↑ | **8** |
| [`app.datos.liquidations.upsert`](impacto/app-datos-liquidations.md) | `app/datos/liquidations.py:26` | 0 | **8** | 37 ↑ | **8** |
| [`app.ingest.upsert_liquidations`](impacto/app-ingest.md) | `app/ingest.py:325` | 0 | **8** | 37 ↑ | **8** |
| [`app.db.estado_de_latido`](impacto/app-db.md) | `app/db.py:171` | 8 | **0** | 14 ↑ | **8** |
| [`app.scalp_logic.structure_detail`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2209` | 8 | **0** | 3 ↑ | **8** |
| [`app.scalp_logic.trend_matrix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5785` | 8 | **0** | 3 ↑ | **8** |
| [`app.direccion.cierre_de_la_ultima`](impacto/app-direccion.md) | `app/direccion.py:73` | 8 | **0** | 0 | **8** |
| [`app.direccion.esta_rota`](impacto/app-direccion.md) | `app/direccion.py:78` | 8 | **0** | 0 | **8** |
| [`app.direccion.quita_la_cruzada`](impacto/app-direccion.md) | `app/direccion.py:84` | 8 | **0** | 0 | **8** |
| [`app.direccion.reparto_por_ancla`](impacto/app-direccion.md) | `app/direccion.py:62` | 8 | **0** | 0 | **8** |
| [`app.edad.vela_actual`](impacto/app-edad.md) | `app/edad.py:22` | 8 | **0** | 0 | **8** |
| [`app.metrics.segundos_cubiertos_sql`](impacto/app-metrics.md) | `app/metrics.py:49` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic._flow_imbalance`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2385` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic._flow_rate`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2393` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.bars_incomplete_inside`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1354` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.futures_flow_windows`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2689` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.max_internal_gap`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4048` | 8 | **0** | 0 | **8** |
| [`app.scalp_logic.spot_con_guarda`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2664` | 8 | **0** | 0 | **8** |
| [`app.ventana_corta.fin_servido`](impacto/app-ventana_corta.md) | `app/ventana_corta.py:38` | 8 | **0** | 0 | **8** |
| [`app.datos.funding_rate.retencion`](impacto/app-datos-funding_rate.md) | `app/datos/funding_rate.py:33` | 0 | **7** | 57 ↑ | **7** |
| [`app.datos.funding_rate.upsert`](impacto/app-datos-funding_rate.md) | `app/datos/funding_rate.py:29` | 0 | **7** | 37 ↑ | **7** |
| [`app.scalp_collector._write_combined_minute`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:827` | 0 | **7** | 26 ↑ | **7** |
| [`app.signal_ledger.persist_signal_observations`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:227` | 0 | **7** | 26 ↑ | **7** |
| [`app.scalp_collector.cleanup_expired_rows`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1839` | 0 | **7** | 21 ↑ | **7** |
| [`app.cutoffs.tramo_certificado`](impacto/app-cutoffs.md) | `app/cutoffs.py:50` | 7 | **0** | 0 | **7** |
| [`app.interpretation._barrier_candidates`](impacto/app-interpretation.md) | `app/interpretation.py:1139` | 7 | **0** | 0 | **7** |
| [`app.interpretation._barrier_zones`](impacto/app-interpretation.md) | `app/interpretation.py:1234` | 7 | **0** | 0 | **7** |
| [`app.interpretation._por_rechazo`](impacto/app-interpretation.md) | `app/interpretation.py:1332` | 7 | **0** | 0 | **7** |
| [`app.interpretation.price_barrier_read`](impacto/app-interpretation.md) | `app/interpretation.py:1339` | 7 | **0** | 0 | **7** |
| [`app.medidas_precio.value_area`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:135` | 7 | **0** | 0 | **7** |
| [`app.presion.presion_viva`](impacto/app-presion.md) | `app/presion.py:34` | 7 | **0** | 0 | **7** |
| [`app.rutas.series.cubierto`](impacto/app-rutas-series.md) | `app/rutas/series.py:275` | 7 | **0** | 0 | **7** |
| [`app.rutas.series.cubos_sin_fila`](impacto/app-rutas-series.md) | `app/rutas/series.py:333` | 7 | **0** | 0 | **7** |
| [`app.rutas.series.cubos_tolerados`](impacto/app-rutas-series.md) | `app/rutas/series.py:216` | 7 | **0** | 0 | **7** |
| [`app.rutas.series.historical_interval_value`](impacto/app-rutas-series.md) | `app/rutas/series.py:54` | 7 | **0** | 0 | **7** |
| [`app.rutas.series.lo_pedido`](impacto/app-rutas-series.md) | `app/rutas/series.py:368` | 7 | **0** | 0 | **7** |
| [`app.scalp_collector._write_enteros`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:863` | 0 | **7** | 7 | **7** |
| [`app.scalp_logic._pct_rank`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1843` | 7 | **0** | 0 | **7** |
| [`app.scalp_logic.delta_matrix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4182` | 7 | **0** | 0 | **7** |
| [`app.scalp_logic.price_barriers`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1360` | 7 | **0** | 0 | **7** |
| [`app.ventana_corta.a_la_lectura`](impacto/app-ventana_corta.md) | `app/ventana_corta.py:48` | 7 | **0** | 0 | **7** |
| [`app.ventana_corta.matriz`](impacto/app-ventana_corta.md) | `app/ventana_corta.py:66` | 7 | **0** | 0 | **7** |
| [`app.metrics.session_bounds`](impacto/app-metrics.md) | `app/metrics.py:77` | 6 | **0** | 55 ↑ | **6** |
| [`app.metrics.barrido_de_liquidaciones`](impacto/app-metrics.md) | `app/metrics.py:306` | 6 | **0** | 28 ↑ | **6** |
| [`app.db._ingest_required_max_ages`](impacto/app-db.md) | `app/db.py:47` | 6 | **0** | 14 ↑ | **6** |
| [`app.db.required_heartbeat_failures`](impacto/app-db.md) | `app/db.py:186` | 6 | **0** | 14 ↑ | **6** |
| [`app.interpretation._session_days`](impacto/app-interpretation.md) | `app/interpretation.py:695` | 6 | **0** | 3 ↑ | **6** |
| [`app.data_gaps.ventana_de_sesion`](impacto/app-data_gaps.md) | `app/data_gaps.py:1904` | 6 | **0** | 0 | **6** |
| [`app.medidas_precio.perfil`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:158` | 6 | **0** | 0 | **6** |
| [`app.oi_monedas.cambio_de_sesion`](impacto/app-oi_monedas.md) | `app/oi_monedas.py:51` | 6 | **0** | 0 | **6** |
| [`app.orderflow_lectura._barrido_liquidaciones`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:1158` | 6 | **0** | 0 | **6** |
| [`app.orderflow_lectura.barrido_del_simbolo`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:1175` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.anula_sin_barrido`](impacto/app-rutas-series.md) | `app/rutas/series.py:302` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.barridos_de_sesion`](impacto/app-rutas-series.md) | `app/rutas/series.py:280` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.declared_series_response`](impacto/app-rutas-series.md) | `app/rutas/series.py:440` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.minutos_de_las_filas`](impacto/app-rutas-series.md) | `app/rutas/series.py:224` | 6 | **0** | 0 | **6** |
| [`app.rutas.series.une_tramos`](impacto/app-rutas-series.md) | `app/rutas/series.py:264` | 6 | **0** | 0 | **6** |
| [`app.scalp_logic.volume_profile`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3558` | 6 | **0** | 0 | **6** |
| [`app.scalp_collector.persist_scalp_signals`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1580` | 0 | **5** | 26 ↑ | **5** |
| [`app.interpretation._consecutive_run`](impacto/app-interpretation.md) | `app/interpretation.py:707` | 5 | **0** | 3 ↑ | **5** |
| [`app.interpretation.racha_diaria`](impacto/app-interpretation.md) | `app/interpretation.py:191` | 5 | **0** | 3 ↑ | **5** |
| [`app.scalp_logic.cross_asset`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3350` | 5 | **0** | 3 ↑ | **5** |
| [`app.scalp_logic.macro_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1919` | 5 | **0** | 3 ↑ | **5** |
| [`app.scalp_logic.passive_flow`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5653` | 5 | **0** | 3 ↑ | **5** |
| [`app.daily_agg.liquidaciones_que_faltan`](impacto/app-daily_agg.md) | `app/daily_agg.py:304` | 5 | **0** | 0 | **5** |
| [`app.data_gaps._anula_diario`](impacto/app-data_gaps.md) | `app/data_gaps.py:1883` | 5 | **0** | 0 | **5** |
| [`app.data_gaps._huecos_diarios`](impacto/app-data_gaps.md) | `app/data_gaps.py:1867` | 5 | **0** | 0 | **5** |
| [`app.data_gaps.enmascara_diario`](impacto/app-data_gaps.md) | `app/data_gaps.py:1925` | 5 | **0** | 0 | **5** |
| [`app.direccion.motivo_sin_invalidacion`](impacto/app-direccion.md) | `app/direccion.py:119` | 5 | **0** | 0 | **5** |
| [`app.interpretation._cvd_calendar`](impacto/app-interpretation.md) | `app/interpretation.py:732` | 5 | **0** | 0 | **5** |
| [`app.liq_escucha._lectura`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:90` | 5 | **0** | 0 | **5** |
| [`app.liq_escucha._silencios`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:29` | 5 | **0** | 0 | **5** |
| [`app.liq_escucha._tramos`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:113` | 5 | **0** | 0 | **5** |
| [`app.liq_escucha._une`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:78` | 5 | **0** | 0 | **5** |
| [`app.metrics.sesiones_con_hueco`](impacto/app-metrics.md) | `app/metrics.py:908` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._beta`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3317` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._binned`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3329` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._classify_passive`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5617` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._conditional_outcome`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1879` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._forward_returns`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1871` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._pearson`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3304` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._regime`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1852` | 5 | **0** | 0 | **5** |
| [`app.scalp_logic._returns`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3296` | 5 | **0** | 0 | **5** |
| [`app.interpretation.evaluate_setups`](impacto/app-interpretation.md) | `app/interpretation.py:206` | 4 | **0** | 52 ↑ | **4** |
| [`app.interpretation._flujo_sin_medir`](impacto/app-interpretation.md) | `app/interpretation.py:162` | 4 | **0** | 3 ↑ | **4** |
| [`app.interpretation._pendiente_corta`](impacto/app-interpretation.md) | `app/interpretation.py:177` | 4 | **0** | 3 ↑ | **4** |
| [`app.scalp_logic.compute_swing_score`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5932` | 4 | **0** | 3 ↑ | **4** |
| [`app.ai_context.data_confidence_row`](impacto/app-ai_context.md) | `app/ai_context.py:579` | 4 | **0** | 0 | **4** |
| [`app.ai_context.quality_score`](impacto/app-ai_context.md) | `app/ai_context.py:665` | 4 | **0** | 0 | **4** |
| [`app.db.ai_context_required_max_ages`](impacto/app-db.md) | `app/db.py:63` | 4 | **0** | 0 | **4** |
| [`app.direccion.por_que_estructura`](impacto/app-direccion.md) | `app/direccion.py:102` | 4 | **0** | 0 | **4** |
| [`app.direccion.voto_estructura`](impacto/app-direccion.md) | `app/direccion.py:92` | 4 | **0** | 0 | **4** |
| [`app.direccion.voto_funding`](impacto/app-direccion.md) | `app/direccion.py:130` | 4 | **0** | 0 | **4** |
| [`app.interpretation._memory_absent`](impacto/app-interpretation.md) | `app/interpretation.py:546` | 4 | **0** | 0 | **4** |
| [`app.interpretation._memory_days`](impacto/app-interpretation.md) | `app/interpretation.py:498` | 4 | **0** | 0 | **4** |
| [`app.interpretation._memory_features`](impacto/app-interpretation.md) | `app/interpretation.py:509` | 4 | **0** | 0 | **4** |
| [`app.interpretation._memory_reason`](impacto/app-interpretation.md) | `app/interpretation.py:562` | 4 | **0** | 0 | **4** |
| [`app.interpretation._minutos`](impacto/app-interpretation.md) | `app/interpretation.py:871` | 4 | **0** | 0 | **4** |
| [`app.interpretation._since`](impacto/app-interpretation.md) | `app/interpretation.py:1007` | 4 | **0** | 0 | **4** |
| [`app.interpretation.cvd_lo_que_falta`](impacto/app-interpretation.md) | `app/interpretation.py:940` | 4 | **0** | 0 | **4** |
| [`app.interpretation.market_memory_read`](impacto/app-interpretation.md) | `app/interpretation.py:573` | 4 | **0** | 0 | **4** |
| [`app.liq_escucha.por_ventana`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:139` | 4 | **0** | 0 | **4** |
| [`app.rutas.comun.mask_gapped_series_rows`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:42` | 4 | **0** | 0 | **4** |
| [`app.rutas.comun.ventana_pedida`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:365` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic._liquidation_feed_quality_status`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3836` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.data_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3995` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.market_memory`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1722` | 4 | **0** | 0 | **4** |
| [`app.scalp_logic.reference_levels`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3201` | 4 | **0** | 0 | **4** |
| [`app.sesiones_plaza.de_hoy`](impacto/app-sesiones_plaza.md) | `app/sesiones_plaza.py:24` | 4 | **0** | 0 | **4** |
| [`app.sesiones_plaza.en_utc`](impacto/app-sesiones_plaza.md) | `app/sesiones_plaza.py:18` | 4 | **0** | 0 | **4** |
| [`app.zones._atr_abs`](impacto/app-zones.md) | `app/zones.py:546` | 4 | **0** | 0 | **4** |
| [`app.zones._edge_episodes`](impacto/app-zones.md) | `app/zones.py:526` | 4 | **0** | 0 | **4** |
| [`app.zones._ols_slope`](impacto/app-zones.md) | `app/zones.py:498` | 4 | **0** | 0 | **4** |
| [`app.zones._precio`](impacto/app-zones.md) | `app/zones.py:562` | 4 | **0** | 0 | **4** |
| [`app.zones._rotations`](impacto/app-zones.md) | `app/zones.py:510` | 4 | **0** | 0 | **4** |
| [`app.zones.range_validate_read`](impacto/app-zones.md) | `app/zones.py:569` | 4 | **0** | 0 | **4** |
| [`app.config.get_settings`](impacto/app-config.md) | `app/config.py:456` | 3 | **0** | 60 ↑ | **3** |
| [`app.datos.long_short_ratio.retencion`](impacto/app-datos-long_short_ratio.md) | `app/datos/long_short_ratio.py:40` | 0 | **3** | 57 ↑ | **3** |
| [`app.datos.oi_bybit.retencion`](impacto/app-datos-oi_bybit.md) | `app/datos/oi_bybit.py:59` | 0 | **3** | 57 ↑ | **3** |
| [`app.datos.predicted_funding_rate.retencion`](impacto/app-datos-predicted_funding_rate.md) | `app/datos/predicted_funding_rate.py:33` | 0 | **3** | 57 ↑ | **3** |
| [`app.daily_agg.materialize_daily_verdict_outcomes`](impacto/app-daily_agg.md) | `app/daily_agg.py:952` | 0 | **3** | 52 ↑ | **3** |
| [`app.daily_agg.persist_verdicts`](impacto/app-daily_agg.md) | `app/daily_agg.py:748` | 0 | **3** | 52 ↑ | **3** |
| [`app.datos.long_short_ratio.upsert`](impacto/app-datos-long_short_ratio.md) | `app/datos/long_short_ratio.py:26` | 0 | **3** | 37 ↑ | **3** |
| [`app.datos.oi_bybit.upsert`](impacto/app-datos-oi_bybit.md) | `app/datos/oi_bybit.py:46` | 0 | **3** | 37 ↑ | **3** |
| [`app.datos.predicted_funding_rate.upsert`](impacto/app-datos-predicted_funding_rate.md) | `app/datos/predicted_funding_rate.py:29` | 0 | **3** | 37 ↑ | **3** |
| [`app.external_macro._acaban_antes`](impacto/app-external_macro.md) | `app/external_macro.py:752` | 3 | **0** | 37 ↑ | **3** |
| [`app.external_macro._calendario_hasta`](impacto/app-external_macro.md) | `app/external_macro.py:741` | 3 | **0** | 37 ↑ | **3** |
| [`app.external_macro.refresh_external_macro`](impacto/app-external_macro.md) | `app/external_macro.py:1278` | 0 | **3** | 37 ↑ | **3** |
| [`app.ingest.upsert_long_short`](impacto/app-ingest.md) | `app/ingest.py:360` | 0 | **3** | 37 ↑ | **3** |
| [`app.ai_context._corte_unico`](impacto/app-ai_context.md) | `app/ai_context.py:920` | 3 | **0** | 0 | **3** |
| [`app.ai_context._round_number`](impacto/app-ai_context.md) | `app/ai_context.py:241` | 3 | **0** | 0 | **3** |
| [`app.ai_context.build_operator_read`](impacto/app-ai_context.md) | `app/ai_context.py:808` | 3 | **0** | 0 | **3** |
| [`app.ai_context.compact_dict`](impacto/app-ai_context.md) | `app/ai_context.py:268` | 3 | **0** | 0 | **3** |
| [`app.ai_context.compact_value`](impacto/app-ai_context.md) | `app/ai_context.py:252` | 3 | **0** | 0 | **3** |
| [`app.ai_context.latest_snapshot`](impacto/app-ai_context.md) | `app/ai_context.py:313` | 3 | **0** | 0 | **3** |
| [`app.ai_context.orderbook_freshness`](impacto/app-ai_context.md) | `app/ai_context.py:729` | 3 | **0** | 0 | **3** |
| [`app.daily_agg.sesiones_por_version`](impacto/app-daily_agg.md) | `app/daily_agg.py:115` | 3 | **0** | 0 | **3** |
| [`app.daily_agg.versiones_de_veredicto`](impacto/app-daily_agg.md) | `app/daily_agg.py:104` | 3 | **0** | 0 | **3** |
| [`app.datos.long_short_ratio.quita`](impacto/app-datos-long_short_ratio.md) | `app/datos/long_short_ratio.py:30` | 0 | **3** | 3 | **3** |
| [`app.datos.oi_bybit.quita`](impacto/app-datos-oi_bybit.md) | `app/datos/oi_bybit.py:55` | 0 | **3** | 3 | **3** |
| [`app.datos.oi_bybit.repone`](impacto/app-datos-oi_bybit.md) | `app/datos/oi_bybit.py:50` | 0 | **3** | 3 | **3** |
| [`app.direccion.lectura_funding`](impacto/app-direccion.md) | `app/direccion.py:153` | 3 | **0** | 0 | **3** |
| [`app.divergencias._ventana`](impacto/app-divergencias.md) | `app/divergencias.py:70` | 3 | **0** | 0 | **3** |
| [`app.divergencias.intraday_divergences`](impacto/app-divergencias.md) | `app/divergencias.py:135` | 3 | **0** | 0 | **3** |
| [`app.divergencias.return_stdev_pct`](impacto/app-divergencias.md) | `app/divergencias.py:60` | 3 | **0** | 0 | **3** |
| [`app.divergencias.slope_pct`](impacto/app-divergencias.md) | `app/divergencias.py:43` | 3 | **0** | 0 | **3** |
| [`app.edad._tasa`](impacto/app-edad.md) | `app/edad.py:64` | 3 | **0** | 0 | **3** |
| [`app.edad.funding_actual`](impacto/app-edad.md) | `app/edad.py:52` | 3 | **0** | 0 | **3** |
| [`app.edad.funding_previsto`](impacto/app-edad.md) | `app/edad.py:58` | 3 | **0** | 0 | **3** |
| [`app.external_macro._btc_return_5d`](impacto/app-external_macro.md) | `app/external_macro.py:785` | 3 | **0** | 0 | **3** |
| [`app.external_macro._direction`](impacto/app-external_macro.md) | `app/external_macro.py:881` | 3 | **0** | 0 | **3** |
| [`app.external_macro._flujo_de`](impacto/app-external_macro.md) | `app/external_macro.py:843` | 3 | **0** | 0 | **3** |
| [`app.external_macro._metric`](impacto/app-external_macro.md) | `app/external_macro.py:899` | 3 | **0** | 0 | **3** |
| [`app.external_macro._pct_change`](impacto/app-external_macro.md) | `app/external_macro.py:779` | 3 | **0** | 0 | **3** |
| [`app.external_macro._pillar`](impacto/app-external_macro.md) | `app/external_macro.py:946` | 3 | **0** | 0 | **3** |
| [`app.external_macro._sesiones_hasta`](impacto/app-external_macro.md) | `app/external_macro.py:833` | 3 | **0** | 0 | **3** |
| [`app.external_macro._state`](impacto/app-external_macro.md) | `app/external_macro.py:888` | 3 | **0** | 0 | **3** |
| [`app.external_macro.align_with_internal`](impacto/app-external_macro.md) | `app/external_macro.py:1209` | 3 | **0** | 0 | **3** |
| [`app.external_macro.build_external_macro_context`](impacto/app-external_macro.md) | `app/external_macro.py:955` | 3 | **0** | 0 | **3** |
| [`app.external_macro.cierre_de_bolsa`](impacto/app-external_macro.md) | `app/external_macro.py:850` | 3 | **0** | 0 | **3** |
| [`app.external_macro.cierres_del_flujo`](impacto/app-external_macro.md) | `app/external_macro.py:870` | 3 | **0** | 0 | **3** |
| [`app.external_macro.es_sesion_de_bolsa`](impacto/app-external_macro.md) | `app/external_macro.py:829` | 3 | **0** | 0 | **3** |
| [`app.external_macro.external_macro_context`](impacto/app-external_macro.md) | `app/external_macro.py:1236` | 3 | **0** | 0 | **3** |
| [`app.external_macro.festivos_bolsa`](impacto/app-external_macro.md) | `app/external_macro.py:805` | 3 | **0** | 0 | **3** |
| [`app.external_macro.tramo_del_flujo`](impacto/app-external_macro.md) | `app/external_macro.py:857` | 3 | **0** | 0 | **3** |
| [`app.external_macro.ultima_del_flujo`](impacto/app-external_macro.md) | `app/external_macro.py:864` | 3 | **0** | 0 | **3** |
| [`app.flujo_ventana.totales`](impacto/app-flujo_ventana.md) | `app/flujo_ventana.py:271` | 3 | **0** | 0 | **3** |
| [`app.giros.patron`](impacto/app-giros.md) | `app/giros.py:41` | 3 | **0** | 0 | **3** |
| [`app.impacto.ventana`](impacto/app-impacto.md) | `app/impacto.py:49` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_counts`](impacto/app-interpretation.md) | `app/interpretation.py:747` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_coverage`](impacto/app-interpretation.md) | `app/interpretation.py:875` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_missing`](impacto/app-interpretation.md) | `app/interpretation.py:987` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_observation`](impacto/app-interpretation.md) | `app/interpretation.py:760` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_range`](impacto/app-interpretation.md) | `app/interpretation.py:828` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_rows`](impacto/app-interpretation.md) | `app/interpretation.py:721` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_side`](impacto/app-interpretation.md) | `app/interpretation.py:932` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_vuelve`](impacto/app-interpretation.md) | `app/interpretation.py:994` | 3 | **0** | 0 | **3** |
| [`app.interpretation._cvd_window_ok`](impacto/app-interpretation.md) | `app/interpretation.py:753` | 3 | **0** | 0 | **3** |
| [`app.interpretation._percentile`](impacto/app-interpretation.md) | `app/interpretation.py:491` | 3 | **0** | 0 | **3** |
| [`app.interpretation._rango_spot`](impacto/app-interpretation.md) | `app/interpretation.py:321` | 3 | **0** | 0 | **3** |
| [`app.interpretation.cvd_swing_read`](impacto/app-interpretation.md) | `app/interpretation.py:1015` | 3 | **0** | 0 | **3** |
| [`app.interpretation.daily_flow_read`](impacto/app-interpretation.md) | `app/interpretation.py:327` | 3 | **0** | 0 | **3** |
| [`app.interpretation.motivo_sin_racha`](impacto/app-interpretation.md) | `app/interpretation.py:155` | 3 | **0** | 0 | **3** |
| [`app.liq_escucha.motivo`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:146` | 3 | **0** | 0 | **3** |
| [`app.liq_escucha.rafaga`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:119` | 3 | **0** | 0 | **3** |
| [`app.liq_escucha.sin_oir`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:108` | 3 | **0** | 0 | **3** |
| [`app.liq_escucha.ventana`](impacto/app-liq_escucha.md) | `app/liq_escucha.py:152` | 3 | **0** | 0 | **3** |
| [`app.llegada.barras`](impacto/app-llegada.md) | `app/llegada.py:30` | 3 | **0** | 0 | **3** |
| [`app.medidas_precio.compresion`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:81` | 3 | **0** | 0 | **3** |
| [`app.medidas_precio.cuadrante_oi`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:128` | 3 | **0** | 0 | **3** |
| [`app.medidas_precio.falta_vol`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:105` | 3 | **0** | 0 | **3** |
| [`app.medidas_precio.signo_publicado`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:122` | 3 | **0** | 0 | **3** |
| [`app.medidas_precio.vol_realizada`](impacto/app-medidas_precio.md) | `app/medidas_precio.py:90` | 3 | **0** | 0 | **3** |
| [`app.metrics._cuanto_falta`](impacto/app-metrics.md) | `app/metrics.py:1143` | 3 | **0** | 0 | **3** |
| [`app.metrics._de_un_feed`](impacto/app-metrics.md) | `app/metrics.py:1040` | 3 | **0** | 0 | **3** |
| [`app.metrics._minutos_tocados`](impacto/app-metrics.md) | `app/metrics.py:1053` | 3 | **0** | 0 | **3** |
| [`app.metrics._recordado`](impacto/app-metrics.md) | `app/metrics.py:1071` | 3 | **0** | 0 | **3** |
| [`app.metrics._recuerda`](impacto/app-metrics.md) | `app/metrics.py:1065` | 3 | **0** | 0 | **3** |
| [`app.metrics.cobertura_para_leer`](impacto/app-metrics.md) | `app/metrics.py:1076` | 3 | **0** | 0 | **3** |
| [`app.metrics.minutos_que_pueden_faltar`](impacto/app-metrics.md) | `app/metrics.py:1048` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.daily_data`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:224` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.declara_ventana`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:408` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.fin_servido`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:398` | 3 | **0** | 0 | **3** |
| [`app.rutas.comun.latest_snapshot`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:197` | 3 | **0** | 0 | **3** |
| [`app.rutas.estructura.sella_respuesta`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:263` | 3 | **0** | 0 | **3** |
| [`app.rutas.series.minutos_que_faltan`](impacto/app-rutas-series.md) | `app/rutas/series.py:911` | 3 | **0** | 0 | **3** |
| [`app.rutas.series.suma_por_tramos`](impacto/app-rutas-series.md) | `app/rutas/series.py:933` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._banda`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4922` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._bps`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4848` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._buckets_observados`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2964` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._cvd_fut_window`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1077` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._cvd_src`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2700` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._feed_status`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3871` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._flow_bias`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4377` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._marcos_en_conflicto`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4370` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._oi_coverage`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2976` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._sign_vote`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1008` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic._structure_layer`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1042` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.coherencia_del_plan`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4855` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.context_metadata`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3618` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.cvd_matrix`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2751` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.divergence_scan`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2004` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.execution_assessment`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4931` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.feed_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3708` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.feed_quality_view`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5157` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.funding_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3397` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.liquidation_burst`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1798` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.liquidation_map`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3457` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.market_impact`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5397` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.market_structure`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1090` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.metric_quality`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3900` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.oi_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2995` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.positioning_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5432` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.profile_view`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4390` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.scalp_absorption`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5202` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.scalp_basis`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5359` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.scalp_liquidations`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5299` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.volatility_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:3130` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.wyckoff_context`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1669` | 3 | **0** | 0 | **3** |
| [`app.ventana_corta._sin_cifra`](impacto/app-ventana_corta.md) | `app/ventana_corta.py:98` | 3 | **0** | 0 | **3** |
| [`app.ventana_corta.matriz_cvd`](impacto/app-ventana_corta.md) | `app/ventana_corta.py:79` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._atr_abs`](impacto/app-wyckoff.md) | `app/wyckoff.py:189` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._bar_date`](impacto/app-wyckoff.md) | `app/wyckoff.py:48` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._bias_read`](impacto/app-wyckoff.md) | `app/wyckoff.py:272` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._candidate_rank`](impacto/app-wyckoff.md) | `app/wyckoff.py:89` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._clamp`](impacto/app-wyckoff.md) | `app/wyckoff.py:31` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._clean_bars`](impacto/app-wyckoff.md) | `app/wyckoff.py:60` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._events`](impacto/app-wyckoff.md) | `app/wyckoff.py:203` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._phase`](impacto/app-wyckoff.md) | `app/wyckoff.py:411` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._quantile`](impacto/app-wyckoff.md) | `app/wyckoff.py:35` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._range_bounds`](impacto/app-wyckoff.md) | `app/wyckoff.py:72` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._session_date`](impacto/app-wyckoff.md) | `app/wyckoff.py:260` | 3 | **0** | 0 | **3** |
| [`app.wyckoff._signed_balance`](impacto/app-wyckoff.md) | `app/wyckoff.py:184` | 3 | **0** | 0 | **3** |
| [`app.wyckoff.detect_latest_range`](impacto/app-wyckoff.md) | `app/wyckoff.py:105` | 3 | **0** | 0 | **3** |
| [`app.wyckoff.wyckoff_auto_read`](impacto/app-wyckoff.md) | `app/wyckoff.py:464` | 3 | **0** | 0 | **3** |
| [`app.scalp_logic.swing_score`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:6074` | 2 | **0** | 52 ↑ | **2** |
| [`app.scalp_collector._write_ladders`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:937` | 0 | **2** | 21 ↑ | **2** |
| [`app.entradas.reglamento.cargar_valido`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:387` | 2 | **0** | 16 ↑ | **2** |
| [`app.entradas.reglamento.valores`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:119` | 2 | **0** | 16 ↑ | **2** |
| [`app.entradas.reglamento.versiones_en_curso`](impacto/app-entradas-reglamento.md) | `app/entradas/reglamento.py:395` | 2 | **0** | 16 ↑ | **2** |
| [`app.db.healthz_required_max_ages`](impacto/app-db.md) | `app/db.py:54` | 2 | **0** | 14 ↑ | **2** |
| [`app.db.heartbeat_max_age`](impacto/app-db.md) | `app/db.py:152` | 2 | **0** | 14 ↑ | **2** |
| [`app.signal_outcomes._defer_missing_path`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:386` | 0 | **2** | 11 ↑ | **2** |
| [`app.signal_outcomes._finalize_evaluated`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:410` | 0 | **2** | 11 ↑ | **2** |
| [`app.signal_outcomes._finalize_not_evaluable`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:358` | 0 | **2** | 11 ↑ | **2** |
| [`app.signal_outcomes.schedule_signal_outcomes`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:324` | 0 | **2** | 11 ↑ | **2** |
| [`app.ai_context._armar_sobre`](impacto/app-ai_context.md) | `app/ai_context.py:974` | 2 | **0** | 0 | **2** |
| [`app.ai_context.build_ai_symbol_context`](impacto/app-ai_context.md) | `app/ai_context.py:956` | 2 | **0** | 0 | **2** |
| [`app.ai_context.daily_data`](impacto/app-ai_context.md) | `app/ai_context.py:320` | 2 | **0** | 0 | **2** |
| [`app.ai_context.daily_history`](impacto/app-ai_context.md) | `app/ai_context.py:426` | 2 | **0** | 0 | **2** |
| [`app.ai_context.field_disambiguation`](impacto/app-ai_context.md) | `app/ai_context.py:89` | 2 | **0** | 0 | **2** |
| [`app.ai_context.latest_orderbook`](impacto/app-ai_context.md) | `app/ai_context.py:741` | 2 | **0** | 0 | **2** |
| [`app.ai_context.liquidation_levels`](impacto/app-ai_context.md) | `app/ai_context.py:769` | 2 | **0** | 0 | **2** |
| [`app.ai_context.local_alerts`](impacto/app-ai_context.md) | `app/ai_context.py:862` | 2 | **0** | 0 | **2** |
| [`app.ai_context.normalize_profile`](impacto/app-ai_context.md) | `app/ai_context.py:234` | 2 | **0** | 0 | **2** |
| [`app.ai_context.recent_signals`](impacto/app-ai_context.md) | `app/ai_context.py:753` | 2 | **0** | 0 | **2** |
| [`app.ai_context.rough_token_estimate`](impacto/app-ai_context.md) | `app/ai_context.py:298` | 2 | **0** | 0 | **2** |
| [`app.ai_context.sin_perder_los_nulos`](impacto/app-ai_context.md) | `app/ai_context.py:279` | 2 | **0** | 0 | **2** |
| [`app.ai_context.verdict_history`](impacto/app-ai_context.md) | `app/ai_context.py:525` | 2 | **0** | 0 | **2** |
| [`app.bot.servicio.Bot.latido`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:650` | 0 | **2** | 2 | **2** |
| [`app.bot.vigia.pasada`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1161` | 0 | **2** | 2 | **2** |
| [`app.datos.bot.estado_vigia`](impacto/app-datos-bot.md) | `app/datos/bot.py:62` | 0 | **2** | 2 | **2** |
| [`app.datos.bot.latido`](impacto/app-datos-bot.md) | `app/datos/bot.py:54` | 0 | **2** | 2 | **2** |
| [`app.entradas.papel._libera`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:94` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel._pendiente`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:70` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel._sin_resultado`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:81` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel._usd`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:66` | 2 | **0** | 0 | **2** |
| [`app.entradas.papel.cuenta`](impacto/app-entradas-papel.md) | `app/entradas/papel.py:103` | 2 | **0** | 0 | **2** |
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
| [`app.entradas.resolutor._cero`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:505` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._cobros`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:490` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._minuto`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:187` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._pata`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:217` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor._t`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:175` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor._t23`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:483` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor.cobros_funding`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:207` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.entrada_t`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:196` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.foto_de`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:191` | 2 | **0** | 0 | **2** |
| [`app.entradas.resolutor.iso`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:183` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.resolver`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:228` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resolutor.ventana`](impacto/app-entradas-resolutor.md) | `app/entradas/resolutor.py:201` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados._a_mercado_al_corte`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:155` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados._con_foto`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:120` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados.al_corte`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:126` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados.barrido`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:190` | 2 | **0** | 0 | **2** |
| [`app.entradas.resultados.de_filas`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:170` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.resultados.guardar`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:105` | 2 | **2** | 2 | **2** |
| [`app.entradas.resultados.resolver_fila`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:89` | 2 | **0** | 2 ↑ | **2** |
| [`app.entradas.ruta._hipotesis`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:371` | 2 | **0** | 0 | **2** |
| [`app.entradas.ruta._reglamento`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:393` | 2 | **0** | 0 | **2** |
| [`app.entradas.ruta._resumen`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:166` | 2 | **0** | 0 | **2** |
| [`app.entradas.ruta.construir`](impacto/app-entradas-ruta.md) | `app/entradas/ruta.py:209` | 2 | **0** | 0 | **2** |
| [`app.field_disambiguation.build`](impacto/app-field_disambiguation.md) | `app/field_disambiguation.py:72` | 2 | **0** | 0 | **2** |
| [`app.interpretation.notas_de_lo_callado`](impacto/app-interpretation.md) | `app/interpretation.py:273` | 2 | **0** | 0 | **2** |
| [`app.libro_lectura.venues_de`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:73` | 2 | **0** | 0 | **2** |
| [`app.metrics._margen`](impacto/app-metrics.md) | `app/metrics.py:1202` | 2 | **0** | 0 | **2** |
| [`app.metrics._pone_margenes`](impacto/app-metrics.md) | `app/metrics.py:1214` | 2 | **0** | 0 | **2** |
| [`app.metrics._ventanas_sin_dato`](impacto/app-metrics.md) | `app/metrics.py:435` | 2 | **0** | 0 | **2** |
| [`app.metrics._volumenes`](impacto/app-metrics.md) | `app/metrics.py:1151` | 2 | **0** | 0 | **2** |
| [`app.metrics.corte_de_las_liquidaciones`](impacto/app-metrics.md) | `app/metrics.py:444` | 2 | **0** | 0 | **2** |
| [`app.metrics.enmascara_para_leer`](impacto/app-metrics.md) | `app/metrics.py:919` | 2 | **0** | 0 | **2** |
| [`app.metrics.lo_que_mueven`](impacto/app-metrics.md) | `app/metrics.py:1191` | 2 | **0** | 0 | **2** |
| [`app.orderflow_lectura.activo_de`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:87` | 2 | **0** | 0 | **2** |
| [`app.rutas.comun.scalp_persistence`](impacto/app-rutas-comun.md) | `app/rutas/comun.py:483` | 2 | **0** | 0 | **2** |
| [`app.rutas.scalp._foto_de`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:184` | 2 | **0** | 0 | **2** |
| [`app.rutas.scalp._slippage_para`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:205` | 2 | **0** | 0 | **2** |
| [`app.rutas.scalp._spread_para`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:193` | 2 | **0** | 0 | **2** |
| [`app.rutas.scalp.orden_con_sentido`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:156` | 2 | **0** | 0 | **2** |
| [`app.rutas.scalp.tamano_pedido`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:171` | 2 | **0** | 0 | **2** |
| [`app.rutas.series.acumula_por_tramos`](impacto/app-rutas-series.md) | `app/rutas/series.py:1016` | 2 | **0** | 0 | **2** |
| [`app.rutas.series.cubos_sin_dato`](impacto/app-rutas-series.md) | `app/rutas/series.py:1011` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.execution_cost`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5074` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.horizon_structure`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1741` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.hypothesis_evidence`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4585` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.setup_confirmation_bundle`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:2299` | 2 | **0** | 0 | **2** |
| [`app.scalp_logic.walk_book`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:4770` | 2 | **0** | 0 | **2** |
| [`app.setups._apertura`](impacto/app-setups.md) | `app/setups.py:842` | 2 | **0** | 0 | **2** |
| [`app.setups._bars_closed_beyond`](impacto/app-setups.md) | `app/setups.py:904` | 2 | **0** | 0 | **2** |
| [`app.setups._breakout_frontier`](impacto/app-setups.md) | `app/setups.py:785` | 2 | **0** | 0 | **2** |
| [`app.setups._gap_in`](impacto/app-setups.md) | `app/setups.py:897` | 2 | **0** | 0 | **2** |
| [`app.setups._last_pivots`](impacto/app-setups.md) | `app/setups.py:1028` | 2 | **0** | 0 | **2** |
| [`app.setups._level_defended`](impacto/app-setups.md) | `app/setups.py:1111` | 2 | **0** | 0 | **2** |
| [`app.setups._norm_bars`](impacto/app-setups.md) | `app/setups.py:821` | 2 | **0** | 0 | **2** |
| [`app.setups._obs`](impacto/app-setups.md) | `app/setups.py:760` | 2 | **0** | 0 | **2** |
| [`app.setups._pullback`](impacto/app-setups.md) | `app/setups.py:1035` | 2 | **0** | 0 | **2** |
| [`app.setups._retest_done`](impacto/app-setups.md) | `app/setups.py:987` | 2 | **0** | 0 | **2** |
| [`app.setups._returned_inside`](impacto/app-setups.md) | `app/setups.py:943` | 2 | **0** | 0 | **2** |
| [`app.setups._structure_event`](impacto/app-setups.md) | `app/setups.py:694` | 2 | **0** | 0 | **2** |
| [`app.setups._tolerance`](impacto/app-setups.md) | `app/setups.py:806` | 2 | **0** | 0 | **2** |
| [`app.setups.build_setup_context`](impacto/app-setups.md) | `app/setups.py:1225` | 2 | **0** | 0 | **2** |
| [`app.setups.episodio`](impacto/app-setups.md) | `app/setups.py:870` | 2 | **0** | 0 | **2** |
| [`app.setups.evaluate_setup`](impacto/app-setups.md) | `app/setups.py:1370` | 2 | **0** | 0 | **2** |
| [`app.setups.setup_observables`](impacto/app-setups.md) | `app/setups.py:1180` | 2 | **0** | 0 | **2** |
| [`app.setups.split_hypothesis`](impacto/app-setups.md) | `app/setups.py:88` | 2 | **0** | 0 | **2** |
| [`app.signal_replay.con_la_regla_vigente`](impacto/app-signal_replay.md) | `app/signal_replay.py:26` | 2 | **0** | 0 | **2** |
| [`app.signal_replay.regla_vigente`](impacto/app-signal_replay.md) | `app/signal_replay.py:56` | 2 | **0** | 0 | **2** |
| [`app.daily_agg._coverage_complete`](impacto/app-daily_agg.md) | `app/daily_agg.py:129` | 1 | **0** | 28 ↑ | **1** |
| [`app.daily_agg._expected_session_samples`](impacto/app-daily_agg.md) | `app/daily_agg.py:120` | 1 | **0** | 28 ↑ | **1** |
| [`app.conexiones.plazas_dichas`](impacto/app-conexiones.md) | `app/conexiones.py:132` | 1 | **0** | 14 ↑ | **1** |
| [`app.db.db_identity`](impacto/app-db.md) | `app/db.py:121` | 1 | **0** | 14 ↑ | **1** |
| [`app.rutas.operacion.health`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:331` | 1 | **0** | 14 ↑ | **1** |
| [`app.rutas.operacion.latido_vigia`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:316` | 1 | **0** | 14 ↑ | **1** |
| [`app.signal_execution.persist_signal_execution_snapshots`](impacto/app-signal_execution.md) | `app/signal_execution.py:460` | 0 | **1** | 11 ↑ | **1** |
| [`app.signal_ledger.classify_signal_observation`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:62` | 1 | **0** | 11 ↑ | **1** |
| [`app.signal_replay.persist_signal_replay_frame`](impacto/app-signal_replay.md) | `app/signal_replay.py:143` | 0 | **1** | 11 ↑ | **1** |
| [`app.signal_ledger._finite`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:52` | 1 | **0** | 7 ↑ | **1** |
| [`app.ai_context._dura`](impacto/app-ai_context.md) | `app/ai_context.py:1501` | 1 | **0** | 0 | **1** |
| [`app.ai_context._hora`](impacto/app-ai_context.md) | `app/ai_context.py:1497` | 1 | **0** | 0 | **1** |
| [`app.ai_context._sin_lado`](impacto/app-ai_context.md) | `app/ai_context.py:1392` | 1 | **0** | 0 | **1** |
| [`app.ai_context.build_ai_context`](impacto/app-ai_context.md) | `app/ai_context.py:1146` | 1 | **0** | 0 | **1** |
| [`app.ai_context.build_mesa_decide`](impacto/app-ai_context.md) | `app/ai_context.py:1648` | 1 | **0** | 0 | **1** |
| [`app.ai_context.campo_mesa`](impacto/app-ai_context.md) | `app/ai_context.py:1352` | 1 | **0** | 0 | **1** |
| [`app.ai_context.frase_del_instante`](impacto/app-ai_context.md) | `app/ai_context.py:1509` | 1 | **0** | 0 | **1** |
| [`app.ai_context.palabra_de_la_decision`](impacto/app-ai_context.md) | `app/ai_context.py:1283` | 1 | **0** | 0 | **1** |
| [`app.ai_context.palabra_registrada`](impacto/app-ai_context.md) | `app/ai_context.py:1490` | 1 | **0** | 0 | **1** |
| [`app.ai_context.palabra_sostenida`](impacto/app-ai_context.md) | `app/ai_context.py:1516` | 1 | **0** | 0 | **1** |
| [`app.breakout._atr`](impacto/app-breakout.md) | `app/breakout.py:67` | 1 | **0** | 0 | **1** |
| [`app.breakout._by_time`](impacto/app-breakout.md) | `app/breakout.py:61` | 1 | **0** | 0 | **1** |
| [`app.breakout._confirmation_checks`](impacto/app-breakout.md) | `app/breakout.py:350` | 1 | **0** | 0 | **1** |
| [`app.breakout._delta_usd`](impacto/app-breakout.md) | `app/breakout.py:86` | 1 | **0** | 0 | **1** |
| [`app.breakout._rate`](impacto/app-breakout.md) | `app/breakout.py:203` | 1 | **0** | 0 | **1** |
| [`app.breakout.attempt_features`](impacto/app-breakout.md) | `app/breakout.py:164` | 1 | **0** | 0 | **1** |
| [`app.breakout.breakout_read`](impacto/app-breakout.md) | `app/breakout.py:231` | 1 | **0** | 0 | **1** |
| [`app.breakout.build_corpus`](impacto/app-breakout.md) | `app/breakout.py:188` | 1 | **0** | 0 | **1** |
| [`app.breakout.classify_outcome`](impacto/app-breakout.md) | `app/breakout.py:134` | 1 | **0** | 0 | **1** |
| [`app.breakout.find_attempts`](impacto/app-breakout.md) | `app/breakout.py:99` | 1 | **0** | 0 | **1** |
| [`app.breakout.wilson_ci`](impacto/app-breakout.md) | `app/breakout.py:49` | 1 | **0** | 0 | **1** |
| [`app.carry._iso`](impacto/app-carry.md) | `app/carry.py:69` | 1 | **0** | 0 | **1** |
| [`app.carry._pct`](impacto/app-carry.md) | `app/carry.py:65` | 1 | **0** | 0 | **1** |
| [`app.carry.coste_de_carry`](impacto/app-carry.md) | `app/carry.py:76` | 1 | **0** | 0 | **1** |
| [`app.carry.matriz_de_carry`](impacto/app-carry.md) | `app/carry.py:105` | 1 | **0** | 0 | **1** |
| [`app.carry.quien_paga`](impacto/app-carry.md) | `app/carry.py:93` | 1 | **0** | 0 | **1** |
| [`app.delta_profile._floor_log10`](impacto/app-delta_profile.md) | `app/delta_profile.py:79` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.bucket_index`](impacto/app-delta_profile.md) | `app/delta_profile.py:69` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.bucket_size`](impacto/app-delta_profile.md) | `app/delta_profile.py:56` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.delta_profile`](impacto/app-delta_profile.md) | `app/delta_profile.py:199` | 1 | **0** | 0 | **1** |
| [`app.delta_profile.profile_read`](impacto/app-delta_profile.md) | `app/delta_profile.py:92` | 1 | **0** | 0 | **1** |
| [`app.derivados_lectura._texto`](impacto/app-derivados_lectura.md) | `app/derivados_lectura.py:28` | 1 | **0** | 0 | **1** |
| [`app.derivados_lectura.derivados_vivo`](impacto/app-derivados_lectura.md) | `app/derivados_lectura.py:44` | 1 | **0** | 0 | **1** |
| [`app.derivados_lectura.venue`](impacto/app-derivados_lectura.md) | `app/derivados_lectura.py:36` | 1 | **0** | 0 | **1** |
| [`app.direccion.con_motivo_del_nivel`](impacto/app-direccion.md) | `app/direccion.py:112` | 1 | **0** | 0 | **1** |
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
| [`app.estructura_cerrada.leer`](impacto/app-estructura_cerrada.md) | `app/estructura_cerrada.py:20` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura._escalera`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:673` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.mensaje`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:690` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.parametros`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:701` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.paso_de`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:83` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.reagrega`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:95` | 1 | **0** | 0 | **1** |
| [`app.libro_lectura.ultimo`](impacto/app-libro_lectura.md) | `app/libro_lectura.py:838` | 1 | **0** | 0 | **1** |
| [`app.orderflow_lectura.pasos`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:112` | 1 | **0** | 0 | **1** |
| [`app.orderflow_lectura.texto`](impacto/app-orderflow_lectura.md) | `app/orderflow_lectura.py:65` | 1 | **0** | 0 | **1** |
| [`app.posicion._de_ms`](impacto/app-posicion.md) | `app/posicion.py:88` | 1 | **0** | 0 | **1** |
| [`app.posicion._fecha`](impacto/app-posicion.md) | `app/posicion.py:55` | 1 | **0** | 0 | **1** |
| [`app.posicion._iso`](impacto/app-posicion.md) | `app/posicion.py:51` | 1 | **0** | 0 | **1** |
| [`app.posicion._ms`](impacto/app-posicion.md) | `app/posicion.py:84` | 1 | **0** | 0 | **1** |
| [`app.posicion._num`](impacto/app-posicion.md) | `app/posicion.py:65` | 1 | **0** | 0 | **1** |
| [`app.posicion.agregado`](impacto/app-posicion.md) | `app/posicion.py:69` | 1 | **0** | 0 | **1** |
| [`app.posicion.excursion`](impacto/app-posicion.md) | `app/posicion.py:123` | 1 | **0** | 0 | **1** |
| [`app.posicion.funding`](impacto/app-posicion.md) | `app/posicion.py:162` | 1 | **0** | 0 | **1** |
| [`app.posicion.liquidaciones`](impacto/app-posicion.md) | `app/posicion.py:74` | 1 | **0** | 0 | **1** |
| [`app.posicion.posicion`](impacto/app-posicion.md) | `app/posicion.py:193` | 1 | **0** | 0 | **1** |
| [`app.posicion.tramos`](impacto/app-posicion.md) | `app/posicion.py:92` | 1 | **0** | 0 | **1** |
| [`app.posicion.vigente`](impacto/app-posicion.md) | `app/posicion.py:118` | 1 | **0** | 0 | **1** |
| [`app.rango._hechos`](impacto/app-rango.md) | `app/rango.py:331` | 1 | **0** | 0 | **1** |
| [`app.rango._minutos`](impacto/app-rango.md) | `app/rango.py:105` | 1 | **0** | 0 | **1** |
| [`app.rango._minutos_esperados`](impacto/app-rango.md) | `app/rango.py:64` | 1 | **0** | 0 | **1** |
| [`app.rango._oido`](impacto/app-rango.md) | `app/rango.py:79` | 1 | **0** | 0 | **1** |
| [`app.rango._prueba`](impacto/app-rango.md) | `app/rango.py:185` | 1 | **0** | 0 | **1** |
| [`app.rango._pruebas`](impacto/app-rango.md) | `app/rango.py:189` | 1 | **0** | 0 | **1** |
| [`app.rango._redondea`](impacto/app-rango.md) | `app/rango.py:85` | 1 | **0** | 0 | **1** |
| [`app.rango._sobre_minutos`](impacto/app-rango.md) | `app/rango.py:71` | 1 | **0** | 0 | **1** |
| [`app.rango._ventana`](impacto/app-rango.md) | `app/rango.py:110` | 1 | **0** | 0 | **1** |
| [`app.rango._veredicto`](impacto/app-rango.md) | `app/rango.py:352` | 1 | **0** | 0 | **1** |
| [`app.rango.estructura_de_rango`](impacto/app-rango.md) | `app/rango.py:407` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.carry_matriz`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:97` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.context_metadata_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:306` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.cross_asset_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:313` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.cvd_matrix_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:341` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.dashboard_state`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:785` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.data_confidence`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:366` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.desk_state`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:132` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.external_macro_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:356` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.flow_spot_vs_perp`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:264` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.flujo_neto_ruta`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:816` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.funding_context_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:292` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.liquidation_map_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:299` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.macro_context_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:349` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.market_impact_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:116` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.metric_baselines`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:244` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.oi_context_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:320` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.passive_flow_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:334` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.positioning`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:124` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.snapshot`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:76` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.tasa_base_servida`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:774` | 1 | **0** | 0 | **1** |
| [`app.rutas.contexto.volatility_endpoint`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:327` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura._hueco_declarado`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:82` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura._session_window`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:99` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.daily`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:556` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.delta_profile_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:226` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.divergences_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:423` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.estructura_cerrada_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:649` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.hypothesis`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:104` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.level_breakout_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:343` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.market_memory_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:430` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.price_barriers_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:257` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.range_validate_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:308` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.rango_estructura`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:368` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.reference_levels_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:395` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.setup`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:632` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.structure`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:549` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.structure_detail_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:416` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.swing_score_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:402` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.trading_profile`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:199` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.trend_matrix_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:409` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.verdicts`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:437` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.volume_profile_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:219` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.wyckoff_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:360` | 1 | **0** | 0 | **1** |
| [`app.rutas.estructura.zone_analysis_endpoint`](impacto/app-rutas-estructura.md) | `app/rutas/estructura.py:280` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.cada_para`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:35` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_cobertura`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:113` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_fotos`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:54` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_honda`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:99` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_mapa`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:80` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_referencia`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:31` | 1 | **0** | 0 | **1** |
| [`app.rutas.libro.libro_ultimo`](impacto/app-rutas-libro.md) | `app/rutas/libro.py:131` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion._parse_heartbeat_detail`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:194` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.ai_context`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:113` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.ai_context_bundle`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:131` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.ai_context_liq_burst`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:153` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.ai_profiles`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:167` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.entradas`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:60` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.mesa_decide`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:467` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.mesa_entradas`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:506` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.posicion_abierta`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:300` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.prometheus_metrics`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:213` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.quality_feeds`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:97` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.stream`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:458` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.stream_generator`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:409` | 1 | **0** | 0 | **1** |
| [`app.rutas.operacion.symbols`](impacto/app-rutas-operacion.md) | `app/rutas/operacion.py:55` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_cinta`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:66` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_cobertura`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:97` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_footprint`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:26` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:81` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_ahora`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:203` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_capa`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:235` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_spot`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:228` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_grandes_zona`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:208` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_indicadores`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:169` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_ordenes`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:184` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_perfil`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:49` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_referencia`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:18` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_sesiones`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:114` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_tamanos`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:223` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_tpo`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:132` | 1 | **0** | 0 | **1** |
| [`app.rutas.orderflow.orderflow_vwap`](impacto/app-rutas-orderflow.md) | `app/rutas/orderflow.py:149` | 1 | **0** | 0 | **1** |
| [`app.rutas.paginas.espacio`](impacto/app-rutas-paginas.md) | `app/rutas/paginas.py:38` | 1 | **0** | 0 | **1** |
| [`app.rutas.paginas.flujo`](impacto/app-rutas-paginas.md) | `app/rutas/paginas.py:31` | 1 | **0** | 0 | **1** |
| [`app.rutas.paginas.index`](impacto/app-rutas-paginas.md) | `app/rutas/paginas.py:54` | 1 | **0** | 0 | **1** |
| [`app.rutas.paginas.libro`](impacto/app-rutas-paginas.md) | `app/rutas/paginas.py:46` | 1 | **0** | 0 | **1** |
| [`app.rutas.paginas.mesa`](impacto/app-rutas-paginas.md) | `app/rutas/paginas.py:15` | 1 | **0** | 0 | **1** |
| [`app.rutas.paginas.panel`](impacto/app-rutas-paginas.md) | `app/rutas/paginas.py:25` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.liquidation_levels`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:398` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_absorption`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:237` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_alerts`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:253` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_basis`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:391` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_delta_matrix`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:57` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_execution_cost`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:87` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_liquidations`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:246` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_orderbook`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:221` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_signals`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:348` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.scalp_summary`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:49` | 1 | **0** | 0 | **1** |
| [`app.rutas.scalp.statistical_alerts`](impacto/app-rutas-scalp.md) | `app/rutas/scalp.py:318` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_execution`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:349` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_ledger`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:132` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_outcomes`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:263` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_replay`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:437` | 1 | **0** | 0 | **1** |
| [`app.rutas.senales.signals_visibility`](impacto/app-rutas-senales.md) | `app/rutas/senales.py:521` | 1 | **0** | 0 | **1** |
| [`app.rutas.series._reloj`](impacto/app-rutas-series.md) | `app/rutas/series.py:1039` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.cvd`](impacto/app-rutas-series.md) | `app/rutas/series.py:696` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.cvd_divergence`](impacto/app-rutas-series.md) | `app/rutas/series.py:1123` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.cvd_spot`](impacto/app-rutas-series.md) | `app/rutas/series.py:784` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.declarar_tramo_no_medible`](impacto/app-rutas-series.md) | `app/rutas/series.py:1392` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.divergencia_por_tramos`](impacto/app-rutas-series.md) | `app/rutas/series.py:987` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.liquidation_series`](impacto/app-rutas-series.md) | `app/rutas/series.py:1336` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.ohlcv`](impacto/app-rutas-series.md) | `app/rutas/series.py:608` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.oi`](impacto/app-rutas-series.md) | `app/rutas/series.py:1270` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.patas_hasta_ahora`](impacto/app-rutas-series.md) | `app/rutas/series.py:1064` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.sirve_velas_nativas`](impacto/app-rutas-series.md) | `app/rutas/series.py:89` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.unpriced_candles_are_not_covered`](impacto/app-rutas-series.md) | `app/rutas/series.py:64` | 1 | **0** | 0 | **1** |
| [`app.rutas.series.whale_delta`](impacto/app-rutas-series.md) | `app/rutas/series.py:1451` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic._mediana_sql`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1426` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.level_breakout`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1694` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.range_validate`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1574` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.spot_perp_flow`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:5513` | 1 | **0** | 0 | **1** |
| [`app.scalp_logic.zone_analysis`](impacto/app-scalp_logic.md) | `app/scalp_logic.py:1432` | 1 | **0** | 0 | **1** |
| [`app.signal_visibility._certify_final_outcomes_once`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:611` | 0 | **1** | 1 | **1** |
| [`app.zones._atr_pct`](impacto/app-zones.md) | `app/zones.py:105` | 1 | **0** | 0 | **1** |
| [`app.zones._clamp`](impacto/app-zones.md) | `app/zones.py:101` | 1 | **0** | 0 | **1** |
| [`app.zones._effort_result`](impacto/app-zones.md) | `app/zones.py:129` | 1 | **0** | 0 | **1** |
| [`app.zones._narrative`](impacto/app-zones.md) | `app/zones.py:421` | 1 | **0** | 0 | **1** |
| [`app.zones._oi_behaviour`](impacto/app-zones.md) | `app/zones.py:209` | 1 | **0** | 0 | **1** |
| [`app.zones._percentile`](impacto/app-zones.md) | `app/zones.py:122` | 1 | **0** | 0 | **1** |
| [`app.zones._rejection`](impacto/app-zones.md) | `app/zones.py:195` | 1 | **0** | 0 | **1** |
| [`app.zones.zone_character_read`](impacto/app-zones.md) | `app/zones.py:221` | 1 | **0** | 0 | **1** |
| [`app.db.assert_service_ownership`](impacto/app-db.md) | `app/db.py:429` | 0 | **0** | 72 ↑ | **0** |
| [`app.db.fenced_transaction`](impacto/app-db.md) | `app/db.py:461` | 0 | **0** | 72 ↑ | **0** |
| [`app.db._duenos_de_otro_reparto`](impacto/app-db.md) | `app/db.py:352` | 0 | **0** | 65 ↑ | **0** |
| [`app.db.acquire_service_lock`](impacto/app-db.md) | `app/db.py:374` | 0 | **0** | 65 ↑ | **0** |
| [`app.partitioning.apply_temporal_retention`](impacto/app-partitioning.md) | `app/partitioning.py:96` | 0 | **0** | 59 ↑ | **0** |
| [`app.daily_agg.retencion_o_aplazar`](impacto/app-daily_agg.md) | `app/daily_agg.py:1301` | 0 | **0** | 58 ↑ | **0** |
| [`app.daily_agg.acorta_retencion`](impacto/app-daily_agg.md) | `app/daily_agg.py:1331` | 0 | **0** | 57 ↑ | **0** |
| [`app.daily_agg.poda_pendiente`](impacto/app-daily_agg.md) | `app/daily_agg.py:1241` | 0 | **0** | 57 ↑ | **0** |
| [`app.cutoffs.ClosedCutoff.at`](impacto/app-cutoffs.md) | `app/cutoffs.py:27` | 0 | **0** | 56 ↑ | **0** |
| [`app.data_gaps.sin_pisar_captura`](impacto/app-data_gaps.md) | `app/data_gaps.py:1770` | 0 | **0** | 56 ↑ | **0** |
| [`app.db.heartbeat_owned`](impacto/app-db.md) | `app/db.py:578` | 0 | **0** | 56 ↑ | **0** |
| [`app.ingest._cuenta_desalineadas`](impacto/app-ingest.md) | `app/ingest.py:165` | 0 | **0** | 56 ↑ | **0** |
| [`app.ingest.finite`](impacto/app-ingest.md) | `app/ingest.py:77` | 0 | **0** | 56 ↑ | **0** |
| [`app.ingest.rows_for`](impacto/app-ingest.md) | `app/ingest.py:153` | 0 | **0** | 56 ↑ | **0** |
| [`app.ingest.valid_ts`](impacto/app-ingest.md) | `app/ingest.py:96` | 0 | **0** | 56 ↑ | **0** |
| [`app.metrics.compute_and_store_all`](impacto/app-metrics.md) | `app/metrics.py:888` | 0 | **0** | 56 ↑ | **0** |
| [`app.daily_agg._por_rehacer`](impacto/app-daily_agg.md) | `app/daily_agg.py:683` | 0 | **0** | 55 ↑ | **0** |
| [`app.daily_agg.backfill`](impacto/app-daily_agg.md) | `app/daily_agg.py:703` | 0 | **0** | 55 ↑ | **0** |
| [`app.daily_agg.latest_closed_session_date`](impacto/app-daily_agg.md) | `app/daily_agg.py:64` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._coverage_heartbeat_detail`](impacto/app-ingest.md) | `app/ingest.py:1107` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._es_de_la_fuente`](impacto/app-ingest.md) | `app/ingest.py:1166` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._junta_el_detalle`](impacto/app-ingest.md) | `app/ingest.py:1045` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._lo_que_hay`](impacto/app-ingest.md) | `app/ingest.py:1071` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._no_llega`](impacto/app-ingest.md) | `app/ingest.py:987` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._reconcile_response_cadence`](impacto/app-ingest.md) | `app/ingest.py:655` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest._respuestas_cortas`](impacto/app-ingest.md) | `app/ingest.py:1038` | 0 | **0** | 55 ↑ | **0** |
| [`app.ingest.publish_snapshot`](impacto/app-ingest.md) | `app/ingest.py:402` | 0 | **0** | 55 ↑ | **0** |
| [`app.metrics.certified_metrics_cutoff`](impacto/app-metrics.md) | `app/metrics.py:409` | 0 | **0** | 55 ↑ | **0** |
| [`app.daily_agg.refresh_baselines`](impacto/app-daily_agg.md) | `app/daily_agg.py:1401` | 0 | **0** | 54 ↑ | **0** |
| [`app.ingest._reconcile_persisted_cadence`](impacto/app-ingest.md) | `app/ingest.py:491` | 0 | **0** | 53 ↑ | **0** |
| [`app.daily_agg.cycle`](impacto/app-daily_agg.md) | `app/daily_agg.py:1558` | 0 | **0** | 52 ↑ | **0** |
| [`app.daily_agg.fotos_distintas_del_cierre`](impacto/app-daily_agg.md) | `app/daily_agg.py:916` | 0 | **0** | 52 ↑ | **0** |
| [`app.daily_agg.retencion_senales`](impacto/app-daily_agg.md) | `app/daily_agg.py:1159` | 0 | **0** | 52 ↑ | **0** |
| [`app.daily_agg.rollup_open_interest_daily`](impacto/app-daily_agg.md) | `app/daily_agg.py:1031` | 0 | **0** | 52 ↑ | **0** |
| [`app.daily_agg.vela_de_cierre`](impacto/app-daily_agg.md) | `app/daily_agg.py:133` | 0 | **0** | 52 ↑ | **0** |
| [`app.daily_agg.ventana_barrido_5m`](impacto/app-daily_agg.md) | `app/daily_agg.py:1117` | 0 | **0** | 52 ↑ | **0** |
| [`app.datos.ohlcv.entraron`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:275` | 0 | **0** | 52 ↑ | **0** |
| [`app.datos.ohlcv.rehechas`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:244` | 0 | **0** | 52 ↑ | **0** |
| [`app.datos.ohlcv.terminada`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:292` | 0 | **0** | 52 ↑ | **0** |
| [`app.ingest.barrido_cadencia_persistido`](impacto/app-ingest.md) | `app/ingest.py:604` | 0 | **0** | 52 ↑ | **0** |
| [`app.ingest.ventana_barrido_cadencia`](impacto/app-ingest.md) | `app/ingest.py:576` | 0 | **0** | 52 ↑ | **0** |
| [`app.ingest._presentes`](impacto/app-ingest.md) | `app/ingest.py:1093` | 0 | **0** | 51 ↑ | **0** |
| [`app.ingest.ingest_ohlcv_cycle`](impacto/app-ingest.md) | `app/ingest.py:1209` | 0 | **0** | 51 ↑ | **0** |
| [`app.data_gaps._candado_captura`](impacto/app-data_gaps.md) | `app/data_gaps.py:1545` | 0 | **0** | 49 ↑ | **0** |
| [`app.data_gaps.buckets_de_captura`](impacto/app-data_gaps.md) | `app/data_gaps.py:1750` | 0 | **0** | 49 ↑ | **0** |
| [`app.data_gaps._guardadas`](impacto/app-data_gaps.md) | `app/data_gaps.py:1463` | 0 | **0** | 47 ↑ | **0** |
| [`app.data_gaps._igual`](impacto/app-data_gaps.md) | `app/data_gaps.py:1457` | 0 | **0** | 47 ↑ | **0** |
| [`app.datos.ohlcv.cerrojo`](impacto/app-datos-ohlcv.md) | `app/datos/ohlcv.py:322` | 0 | **0** | 47 ↑ | **0** |
| [`app.vela_contraste._texto`](impacto/app-vela_contraste.md) | `app/vela_contraste.py:358` | 0 | **0** | 47 ↑ | **0** |
| [`app.vela_contraste.cabe`](impacto/app-vela_contraste.md) | `app/vela_contraste.py:349` | 0 | **0** | 47 ↑ | **0** |
| [`app.conexiones.abre`](impacto/app-conexiones.md) | `app/conexiones.py:121` | 0 | **0** | 40 ↑ | **0** |
| [`app.conexiones.empieza_la_parada`](impacto/app-conexiones.md) | `app/conexiones.py:137` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.create_pool`](impacto/app-db.md) | `app/db.py:237` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.monitor_service_lock`](impacto/app-db.md) | `app/db.py:471` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.read_db_identity`](impacto/app-db.md) | `app/db.py:126` | 0 | **0** | 40 ↑ | **0** |
| [`app.db.sync_market_catalog`](impacto/app-db.md) | `app/db.py:312` | 0 | **0** | 40 ↑ | **0** |
| [`app.partitioning.ensure_temporal_partitions`](impacto/app-partitioning.md) | `app/partitioning.py:91` | 0 | **0** | 40 ↑ | **0** |
| [`app.guardian.base_contesta`](impacto/app-guardian.md) | `app/guardian.py:134` | 0 | **0** | 38 ↑ | **0** |
| [`app.external_macro._anio_ny`](impacto/app-external_macro.md) | `app/external_macro.py:327` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro._get`](impacto/app-external_macro.md) | `app/external_macro.py:1272` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro._pagina_bls`](impacto/app-external_macro.md) | `app/external_macro.py:269` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro._recuerda`](impacto/app-external_macro.md) | `app/external_macro.py:734` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro._sin_decir`](impacto/app-external_macro.md) | `app/external_macro.py:725` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.anios_enteros_fomc`](impacto/app-external_macro.md) | `app/external_macro.py:574` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.bls_futuras_sin_prueba`](impacto/app-external_macro.md) | `app/external_macro.py:698` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.bls_ya_no_da`](impacto/app-external_macro.md) | `app/external_macro.py:679` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.con_fin_del_calendario`](impacto/app-external_macro.md) | `app/external_macro.py:758` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.falta_en_el_ics`](impacto/app-external_macro.md) | `app/external_macro.py:239` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.parse_bls_calendar`](impacto/app-external_macro.md) | `app/external_macro.py:203` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.parse_bls_pagina`](impacto/app-external_macro.md) | `app/external_macro.py:276` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.parse_coinglass_etf`](impacto/app-external_macro.md) | `app/external_macro.py:134` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.parse_fomc_calendar`](impacto/app-external_macro.md) | `app/external_macro.py:479` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.parse_fred_csv`](impacto/app-external_macro.md) | `app/external_macro.py:104` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.parse_stablecoin_history`](impacto/app-external_macro.md) | `app/external_macro.py:120` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.pasadas_sin_fuente`](impacto/app-external_macro.md) | `app/external_macro.py:655` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.pasados_enteros_fomc`](impacto/app-external_macro.md) | `app/external_macro.py:592` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.retira_fomc`](impacto/app-external_macro.md) | `app/external_macro.py:612` | 0 | **0** | 37 ↑ | **0** |
| [`app.external_macro.une_bls`](impacto/app-external_macro.md) | `app/external_macro.py:409` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._cobertura_de`](impacto/app-ingest.md) | `app/ingest.py:888` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._el_fallo`](impacto/app-ingest.md) | `app/ingest.py:1189` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._guardados_en_ventana`](impacto/app-ingest.md) | `app/ingest.py:921` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._liquidaciones_que_faltan`](impacto/app-ingest.md) | `app/ingest.py:728` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._liquidation_history_observation`](impacto/app-ingest.md) | `app/ingest.py:822` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._lo_certificable`](impacto/app-ingest.md) | `app/ingest.py:812` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._lo_que_vino`](impacto/app-ingest.md) | `app/ingest.py:1171` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._oido`](impacto/app-ingest.md) | `app/ingest.py:723` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._rachas`](impacto/app-ingest.md) | `app/ingest.py:712` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest._series_de_liquidaciones`](impacto/app-ingest.md) | `app/ingest.py:946` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest.ingest_metrics_cycle`](impacto/app-ingest.md) | `app/ingest.py:1303` | 0 | **0** | 37 ↑ | **0** |
| [`app.ingest.source_response_buckets`](impacto/app-ingest.md) | `app/ingest.py:110` | 0 | **0** | 37 ↑ | **0** |
| [`app.db.mark_feed_shard_degraded`](impacto/app-db.md) | `app/db.py:814` | 0 | **0** | 35 ↑ | **0** |
| [`app.scalp_collector.reset_liquidation_feed_health`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:563` | 0 | **0** | 35 ↑ | **0** |
| [`app.scalp_collector.owns_global_cleanup`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1835` | 0 | **0** | 33 ↑ | **0** |
| [`app.db.wait_for_stop_or_lock_loss`](impacto/app-db.md) | `app/db.py:502` | 0 | **0** | 32 ↑ | **0** |
| [`app.data_gaps.record_event_stream_loss`](impacto/app-data_gaps.md) | `app/data_gaps.py:347` | 0 | **0** | 30 ↑ | **0** |
| [`app.sharding.symbol_shard`](impacto/app-sharding.md) | `app/sharding.py:6` | 0 | **0** | 30 ↑ | **0** |
| [`app.daily_agg._cierre_por_corregir`](impacto/app-daily_agg.md) | `app/daily_agg.py:661` | 0 | **0** | 28 ↑ | **0** |
| [`app.daily_agg.futuros_podados`](impacto/app-daily_agg.md) | `app/daily_agg.py:285` | 0 | **0** | 28 ↑ | **0** |
| [`app.daily_agg.rehace_spot_de_sesion`](impacto/app-daily_agg.md) | `app/daily_agg.py:609` | 0 | **0** | 28 ↑ | **0** |
| [`app.db.piezas_enteras`](impacto/app-db.md) | `app/db.py:537` | 0 | **0** | 28 ↑ | **0** |
| [`app.metrics.liquidation_history_observation`](impacto/app-metrics.md) | `app/metrics.py:350` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector._declara_perdidas`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:543` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector.all_expected_fresh`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:611` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector.aviso_certificacion`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1566` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector.corta_binance_mudo`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1775` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector.monitor`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1694` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector.persist_liquidation_health_snapshot`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:514` | 0 | **0** | 28 ↑ | **0** |
| [`app.scalp_collector.vigila_canal_mudo`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1794` | 0 | **0** | 28 ↑ | **0** |
| [`app.datos.market_feed_health.latido_shard`](impacto/app-datos-market_feed_health.md) | `app/datos/market_feed_health.py:175` | 0 | **0** | 27 ↑ | **0** |
| [`app.db.mark_feed_shard_connected`](impacto/app-db.md) | `app/db.py:790` | 0 | **0** | 27 ↑ | **0** |
| [`app.scalp_collector._write_trade_rows`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:722` | 0 | **0** | 26 ↑ | **0** |
| [`app.scalp_collector.flush_trades`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:619` | 0 | **0** | 26 ↑ | **0** |
| [`app.signal_outcomes.materialize_due_signal_outcomes`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:458` | 0 | **0** | 26 ↑ | **0** |
| [`app.signal_visibility.run_certification_cycle`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:782` | 0 | **0** | 26 ↑ | **0** |
| [`app.escucha.mensajes`](impacto/app-escucha.md) | `app/escucha.py:667` | 0 | **0** | 25 ↑ | **0** |
| [`app.relevo._declara`](impacto/app-relevo.md) | `app/relevo.py:76` | 0 | **0** | 25 ↑ | **0** |
| [`app.relevo.cierra`](impacto/app-relevo.md) | `app/relevo.py:106` | 0 | **0** | 25 ↑ | **0** |
| [`app.relevo.declara`](impacto/app-relevo.md) | `app/relevo.py:83` | 0 | **0** | 25 ↑ | **0** |
| [`app.relevo.relevados`](impacto/app-relevo.md) | `app/relevo.py:57` | 0 | **0** | 25 ↑ | **0** |
| [`app.scalp_collector._write_liquidation_health`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:444` | 0 | **0** | 25 ↑ | **0** |
| [`app.ws_collector.heartbeat_loop`](impacto/app-ws_collector.md) | `app/ws_collector.py:666` | 0 | **0** | 24 ↑ | **0** |
| [`app.ws_collector._base_contesta`](impacto/app-ws_collector.md) | `app/ws_collector.py:388` | 0 | **0** | 23 ↑ | **0** |
| [`app.ws_collector.drain_closed_minutes`](impacto/app-ws_collector.md) | `app/ws_collector.py:422` | 0 | **0** | 23 ↑ | **0** |
| [`app.ws_collector.flush_minute`](impacto/app-ws_collector.md) | `app/ws_collector.py:398` | 0 | **0** | 23 ↑ | **0** |
| [`app.scalp_collector._binance_ws`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1136` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector._corre`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1900` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.binance_libro_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1127` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.binance_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1103` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.binance_market_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1272` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.bybit_loop`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1326` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.cleanup`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1870` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.drenar_minutos`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:693` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.handle_binance`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1195` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.handle_bybit`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1421` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.mark_exchange_disconnected`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:606` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.minutos_enteros`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:886` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.persist_liquidation_event_loss`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:551` | 0 | **0** | 21 ↑ | **0** |
| [`app.scalp_collector.persist_liquidation_feed_state`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:485` | 0 | **0** | 21 ↑ | **0** |
| [`app.derivados._corre`](impacto/app-derivados.md) | `app/derivados.py:891` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados._hasta`](impacto/app-derivados.md) | `app/derivados.py:742` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados._ts`](impacto/app-derivados.md) | `app/derivados.py:692` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.cortador`](impacto/app-derivados.md) | `app/derivados.py:755` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.escritor`](impacto/app-derivados.md) | `app/derivados.py:760` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.estado`](impacto/app-derivados.md) | `app/derivados.py:791` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.estado_trimestrales`](impacto/app-derivados.md) | `app/derivados.py:802` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.guarda_trimestrales`](impacto/app-derivados.md) | `app/derivados.py:733` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.latido`](impacto/app-derivados.md) | `app/derivados.py:847` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.poda`](impacto/app-derivados.md) | `app/derivados.py:860` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.relevo`](impacto/app-derivados.md) | `app/derivados.py:776` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.sondeo`](impacto/app-derivados.md) | `app/derivados.py:749` | 0 | **0** | 20 ↑ | **0** |
| [`app.derivados.trimestrales`](impacto/app-derivados.md) | `app/derivados.py:824` | 0 | **0** | 20 ↑ | **0** |
| [`app.scalp_collector.segundos_cubiertos`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:673` | 0 | **0** | 20 ↑ | **0** |
| [`app.data_gaps.DataGap.from_record`](impacto/app-data_gaps.md) | `app/data_gaps.py:1169` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps._buckets`](impacto/app-data_gaps.md) | `app/data_gaps.py:1538` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps._candidatas_captura`](impacto/app-data_gaps.md) | `app/data_gaps.py:1623` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps._cubierto_por_otro_detector`](impacto/app-data_gaps.md) | `app/data_gaps.py:438` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps._filas`](impacto/app-data_gaps.md) | `app/data_gaps.py:804` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps._load_gap`](impacto/app-data_gaps.md) | `app/data_gaps.py:1249` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps._tramos`](impacto/app-data_gaps.md) | `app/data_gaps.py:1527` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps.missing_cadence_windows`](impacto/app-data_gaps.md) | `app/data_gaps.py:377` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps.partition_gap_by_source_coverage`](impacto/app-data_gaps.md) | `app/data_gaps.py:1010` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps.partition_runs`](impacto/app-data_gaps.md) | `app/data_gaps.py:965` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps.recover_unresolved_gaps`](impacto/app-data_gaps.md) | `app/data_gaps.py:1342` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps.rellena_buckets`](impacto/app-data_gaps.md) | `app/data_gaps.py:1734` | 0 | **0** | 19 ↑ | **0** |
| [`app.data_gaps.validate_recovery`](impacto/app-data_gaps.md) | `app/data_gaps.py:1205` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro._evidencia`](impacto/app-libro.md) | `app/libro.py:1396` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro._hasta`](impacto/app-libro.md) | `app/libro.py:1270` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro._olvida`](impacto/app-libro.md) | `app/libro.py:1520` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro._segundos`](impacto/app-libro.md) | `app/libro.py:1275` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro._ts`](impacto/app-libro.md) | `app/libro.py:1367` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro._ya_entero`](impacto/app-libro.md) | `app/libro.py:1448` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.con_fotos`](impacto/app-libro.md) | `app/libro.py:1283` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.declara_cortos`](impacto/app-libro.md) | `app/libro.py:1471` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.declara_parada_anterior`](impacto/app-libro.md) | `app/libro.py:1594` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.del_dato`](impacto/app-libro.md) | `app/libro.py:1462` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.escribe_minuto`](impacto/app-libro.md) | `app/libro.py:1405` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.recoge_reposicion`](impacto/app-libro.md) | `app/libro.py:1500` | 0 | **0** | 19 ↑ | **0** |
| [`app.libro.vuelca`](impacto/app-libro.md) | `app/libro.py:1536` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow._conexion`](impacto/app-orderflow.md) | `app/orderflow.py:864` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow._lotes`](impacto/app-orderflow.md) | `app/orderflow.py:1143` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow._trozos`](impacto/app-orderflow.md) | `app/orderflow.py:859` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow.declara_parada_anterior`](impacto/app-orderflow.md) | `app/orderflow.py:1175` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow.declara_sin_fila`](impacto/app-orderflow.md) | `app/orderflow.py:850` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow.escribe_minutos`](impacto/app-orderflow.md) | `app/orderflow.py:747` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow.vuelca`](impacto/app-orderflow.md) | `app/orderflow.py:878` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow_cobertura._escritos`](impacto/app-orderflow_cobertura.md) | `app/orderflow_cobertura.py:846` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow_cobertura._grupos`](impacto/app-orderflow_cobertura.md) | `app/orderflow_cobertura.py:826` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow_cobertura._ts`](impacto/app-orderflow_cobertura.md) | `app/orderflow_cobertura.py:170` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow_cobertura.de_las_dudosas`](impacto/app-orderflow_cobertura.md) | `app/orderflow_cobertura.py:812` | 0 | **0** | 19 ↑ | **0** |
| [`app.orderflow_cobertura.entro`](impacto/app-orderflow_cobertura.md) | `app/orderflow_cobertura.py:796` | 0 | **0** | 19 ↑ | **0** |
| [`app.entradas.servicio._latido_suelto`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:109` | 0 | **0** | 16 ↑ | **0** |
| [`app.entradas.servicio._pasada_async`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:252` | 0 | **0** | 16 ↑ | **0** |
| [`app.entradas.servicio.plan_de_marcha`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:93` | 0 | **0** | 16 ↑ | **0** |
| [`app.escucha.reloj_de`](impacto/app-escucha.md) | `app/escucha.py:105` | 0 | **0** | 16 ↑ | **0** |
| [`app.sharding.assigned_symbols`](impacto/app-sharding.md) | `app/sharding.py:13` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector._corre`](impacto/app-ws_collector.md) | `app/ws_collector.py:744` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector.binance_consumer`](impacto/app-ws_collector.md) | `app/ws_collector.py:536` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector.binance_url`](impacto/app-ws_collector.md) | `app/ws_collector.py:305` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector.bybit_consumer`](impacto/app-ws_collector.md) | `app/ws_collector.py:593` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector.minutos_enteros`](impacto/app-ws_collector.md) | `app/ws_collector.py:381` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector.spot_pairs`](impacto/app-ws_collector.md) | `app/ws_collector.py:301` | 0 | **0** | 16 ↑ | **0** |
| [`app.ws_collector.valid_trade`](impacto/app-ws_collector.md) | `app/ws_collector.py:310` | 0 | **0** | 16 ↑ | **0** |
| [`app.daily_agg._basal_1min`](impacto/app-daily_agg.md) | `app/daily_agg.py:1415` | 0 | **0** | 15 ↑ | **0** |
| [`app.api._anota_la_senal`](impacto/app-api.md) | `app/api.py:66` | 0 | **0** | 14 ↑ | **0** |
| [`app.api._asienta_resultados`](impacto/app-api.md) | `app/api.py:45` | 0 | **0** | 14 ↑ | **0** |
| [`app.api._para`](impacto/app-api.md) | `app/api.py:92` | 0 | **0** | 14 ↑ | **0** |
| [`app.api.lifespan`](impacto/app-api.md) | `app/api.py:108` | 0 | **0** | 14 ↑ | **0** |
| [`app.coinalyze.validate_rate_budget`](impacto/app-coinalyze.md) | `app/coinalyze.py:144` | 0 | **0** | 14 ↑ | **0** |
| [`app.entradas.resultados.asentar_pendientes`](impacto/app-entradas-resultados.md) | `app/entradas/resultados.py:231` | 0 | **0** | 14 ↑ | **0** |
| [`app.entradas.servicio.pasada`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:121` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest._corre`](impacto/app-ingest.md) | `app/ingest.py:1631` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.marca_error`](impacto/app-ingest.md) | `app/ingest.py:1596` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.opciones_por_hora`](impacto/app-ingest.md) | `app/ingest.py:1584` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.run_aligned_feed`](impacto/app-ingest.md) | `app/ingest.py:1558` | 0 | **0** | 14 ↑ | **0** |
| [`app.ingest.seconds_until_aligned_run`](impacto/app-ingest.md) | `app/ingest.py:1549` | 0 | **0** | 14 ↑ | **0** |
| [`app.liq_canal_mudo.vuelta`](impacto/app-liq_canal_mudo.md) | `app/liq_canal_mudo.py:244` | 0 | **0** | 14 ↑ | **0** |
| [`app.opciones_oi.al_arrancar`](impacto/app-opciones_oi.md) | `app/opciones_oi.py:257` | 0 | **0** | 14 ↑ | **0** |
| [`app.opciones_oi.vuelta`](impacto/app-opciones_oi.md) | `app/opciones_oi.py:304` | 0 | **0** | 14 ↑ | **0** |
| [`app.ratio_posiciones.vuelta`](impacto/app-ratio_posiciones.md) | `app/ratio_posiciones.py:207` | 0 | **0** | 14 ↑ | **0** |
| [`app.ratio_posiciones.vuelta_segura`](impacto/app-ratio_posiciones.md) | `app/ratio_posiciones.py:303` | 0 | **0** | 14 ↑ | **0** |
| [`app.rutas.contexto.calcula_tasa_base`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:749` | 0 | **0** | 14 ↑ | **0** |
| [`app.rutas.contexto.vigila_tasa_base`](impacto/app-rutas-contexto.md) | `app/rutas/contexto.py:763` | 0 | **0** | 14 ↑ | **0** |
| [`app.rutas_marcadas._perdido`](impacto/app-rutas_marcadas.md) | `app/rutas_marcadas.py:97` | 0 | **0** | 14 ↑ | **0** |
| [`app.rutas_marcadas._termina`](impacto/app-rutas_marcadas.md) | `app/rutas_marcadas.py:139` | 0 | **0** | 14 ↑ | **0** |
| [`app.rutas_marcadas.vigila`](impacto/app-rutas_marcadas.md) | `app/rutas_marcadas.py:149` | 0 | **0** | 14 ↑ | **0** |
| [`app.rutas_marcadas.vuelca`](impacto/app-rutas_marcadas.md) | `app/rutas_marcadas.py:109` | 0 | **0** | 14 ↑ | **0** |
| [`app.scalp_collector.reconecta_liquidaciones`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:1820` | 0 | **0** | 14 ↑ | **0** |
| [`app.signal_visibility.aviso_de_atraso`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:255` | 0 | **0** | 14 ↑ | **0** |
| [`app.vela_contraste.Contraste.late`](impacto/app-vela_contraste.md) | `app/vela_contraste.py:603` | 0 | **0** | 14 ↑ | **0** |
| [`app.vela_contraste.despide`](impacto/app-vela_contraste.md) | `app/vela_contraste.py:624` | 0 | **0** | 14 ↑ | **0** |
| [`app.datos.market_feed_health.shard`](impacto/app-datos-market_feed_health.md) | `app/datos/market_feed_health.py:156` | 0 | **0** | 13 ↑ | **0** |
| [`app.datos.spot_trades_agg._con_callados`](impacto/app-datos-spot_trades_agg.md) | `app/datos/spot_trades_agg.py:141` | 0 | **0** | 13 ↑ | **0** |
| [`app.db.mark_feed_degraded`](impacto/app-db.md) | `app/db.py:745` | 0 | **0** | 13 ↑ | **0** |
| [`app.db.mark_feed_error`](impacto/app-db.md) | `app/db.py:755` | 0 | **0** | 13 ↑ | **0** |
| [`app.db.mark_feed_shard_error`](impacto/app-db.md) | `app/db.py:839` | 0 | **0** | 13 ↑ | **0** |
| [`app.escucha.segundos_cubiertos`](impacto/app-escucha.md) | `app/escucha.py:584` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector._cortes`](impacto/app-ws_collector.md) | `app/ws_collector.py:326` | 0 | **0** | 13 ↑ | **0** |
| [`app.ws_collector.segundos_cubiertos`](impacto/app-ws_collector.md) | `app/ws_collector.py:56` | 0 | **0** | 13 ↑ | **0** |
| [`app.signal_execution.load_signal_execution_inputs`](impacto/app-signal_execution.md) | `app/signal_execution.py:441` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger._validated_required_fields`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:201` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger.decision_fingerprint`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:179` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger.select_reference_price`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:95` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_ledger.serialize_signal_evidence`](impacto/app-signal_ledger.md) | `app/signal_ledger.py:166` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes._aware_utc`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:73` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes._finite_positive`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:79` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes.compute_path_metrics`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:265` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_outcomes.expected_bar_timestamps`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:258` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_replay.replay_context_as_of`](impacto/app-signal_replay.md) | `app/signal_replay.py:129` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_visibility.certify_final_outcomes`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:760` | 0 | **0** | 11 ↑ | **0** |
| [`app.signal_visibility.certify_research_bundles`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:734` | 0 | **0** | 11 ↑ | **0** |
| [`app.metrics._liquidation_history_observed`](impacto/app-metrics.md) | `app/metrics.py:379` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.compute_regime`](impacto/app-metrics.md) | `app/metrics.py:220` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.compute_snapshot`](impacto/app-metrics.md) | `app/metrics.py:594` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.normalized_cvd_imbalance`](impacto/app-metrics.md) | `app/metrics.py:200` | 0 | **0** | 9 ↑ | **0** |
| [`app.metrics.whale_classification`](impacto/app-metrics.md) | `app/metrics.py:120` | 0 | **0** | 9 ↑ | **0** |
| [`app.scalp_collector._combina_enteros`](impacto/app-scalp_collector.md) | `app/scalp_collector.py:882` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_execution._canonical_json`](impacto/app-signal_execution.md) | `app/signal_execution.py:151` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_execution.execution_snapshot_record`](impacto/app-signal_execution.md) | `app/signal_execution.py:275` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_outcomes.outcome_window`](impacto/app-signal_outcomes.md) | `app/signal_outcomes.py:210` | 0 | **0** | 7 ↑ | **0** |
| [`app.signal_replay.canonical_json_object`](impacto/app-signal_replay.md) | `app/signal_replay.py:102` | 0 | **0** | 7 ↑ | **0** |
| [`app.external_macro._a_otra_hora`](impacto/app-external_macro.md) | `app/external_macro.py:631` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._anios_fomc`](impacto/app-external_macro.md) | `app/external_macro.py:514` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._avisa_retiradas`](impacto/app-external_macro.md) | `app/external_macro.py:347` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._bloques_ics`](impacto/app-external_macro.md) | `app/external_macro.py:188` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._en_su_sitio`](impacto/app-external_macro.md) | `app/external_macro.py:377` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._es_la_publicacion`](impacto/app-external_macro.md) | `app/external_macro.py:183` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._huecos_fomc`](impacto/app-external_macro.md) | `app/external_macro.py:561` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._ics_alcanza`](impacto/app-external_macro.md) | `app/external_macro.py:357` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._ics_cubre`](impacto/app-external_macro.md) | `app/external_macro.py:623` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._instante_ics`](impacto/app-external_macro.md) | `app/external_macro.py:163` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._misma_publicacion`](impacto/app-external_macro.md) | `app/external_macro.py:331` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._nombre_bls`](impacto/app-external_macro.md) | `app/external_macro.py:179` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._pasadas_sin_listar`](impacto/app-external_macro.md) | `app/external_macro.py:639` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._plain_html`](impacto/app-external_macro.md) | `app/external_macro.py:475` | 0 | **0** | 3 ↑ | **0** |
| [`app.external_macro._unfold_ics`](impacto/app-external_macro.md) | `app/external_macro.py:149` | 0 | **0** | 3 ↑ | **0** |
| [`app.bot.bybit.aperturas`](impacto/app-bot-bybit.md) | `app/bot/bybit.py:200` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.bybit.posiciones_publicas`](impacto/app-bot-bybit.md) | `app/bot/bybit.py:211` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.errores.limpia`](impacto/app-bot-errores.md) | `app/bot/errores.py:27` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.errores.nombra`](impacto/app-bot-errores.md) | `app/bot/errores.py:47` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.errores.texto_error`](impacto/app-bot-errores.md) | `app/bot/errores.py:35` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.informativas.hora_cdmx`](impacto/app-bot-informativas.md) | `app/bot/informativas.py:96` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.informativas.lee_fuentes`](impacto/app-bot-informativas.md) | `app/bot/informativas.py:45` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.informativas.nombra_series`](impacto/app-bot-informativas.md) | `app/bot/informativas.py:102` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio._sin_nul`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:156` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.cierres_abiertos`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:316` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.errores_vigentes`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:297` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.js`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:166` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.servicio.semana_iso`](impacto/app-bot-servicio.md) | `app/bot/servicio.py:282` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._cinta`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:435` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._cinta_de_ahora`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:429` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._desde`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:260` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._disco`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:490` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._dura`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1082` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._entero`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:227` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._guarda`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1293` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._hora`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:623` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._memoria`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:983` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._muestras`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:235` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._nodo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:576` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._ojos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:322` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._racha_proveedor`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:266` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._recupera`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:413` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia._systemctl_show`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:734` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.apunta_disco`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:466` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.avisos_fuentes`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1087` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.desde_fuentes`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:996` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.disco_raiz`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:849` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.en_la_base`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1301` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.escribe_estado`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:727` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.inciertos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:400` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.juicio_respaldo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:630` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_arranque`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:964` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_cinta`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:827` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_despliegue`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:895` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_estado`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:715` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_meminfo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:884` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_nodo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:752` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_ojos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:909` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_recupera`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:817` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.lee_serie`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:783` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.linea_diario`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1327` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.mensajes`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:703` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.mide_disco`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:801` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.mira_fuentes`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1137` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.pregunta_api`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:858` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.principal`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1313` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.problemas`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:154` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.recuerda`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:284` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.recuerda_nodo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:507` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.reparte_externo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:521` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.repite`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:405` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sigue_fuentes`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1001` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sin_juzgar`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:674` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sin_leer`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:648` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.sin_leer_ojos`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:374` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.tapados_por`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:1129` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.transicion`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:688` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.unidad_bot`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:743` | 0 | **0** | 2 ↑ | **0** |
| [`app.bot.vigia.unidad_respaldo`](impacto/app-bot-vigia.md) | `app/bot/vigia.py:747` | 0 | **0** | 2 ↑ | **0** |
| [`app.datos.bot.evento_vigia`](impacto/app-datos-bot.md) | `app/datos/bot.py:58` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.codigo.contenido`](impacto/app-entradas-codigo.md) | `app/entradas/codigo.py:54` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.codigo.piezas`](impacto/app-entradas-codigo.md) | `app/entradas/codigo.py:36` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.codigo.registradas`](impacto/app-entradas-codigo.md) | `app/entradas/codigo.py:62` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos._f`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:99` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.barras`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:141` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.cargar`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:222` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.flujos`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:186` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.libro`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:202` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.listos`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:302` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.vela_de_T_completa`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:295` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.velas_perfil`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:115` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.insumos.ventana_velas`](impacto/app-entradas-insumos.md) | `app/entradas/insumos.py:106` | 0 | **0** | 2 ↑ | **0** |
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
| [`app.entradas.servicio._alineada`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:170` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._conexion_kw`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:69` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._hasta`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:188` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio._pendientes`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:174` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio.evaluar_vela`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:195` | 0 | **0** | 2 ↑ | **0** |
| [`app.entradas.servicio.sin_confirmar`](impacto/app-entradas-servicio.md) | `app/entradas/servicio.py:82` | 0 | **0** | 2 ↑ | **0** |
| [`app.signal_execution._aware_utc`](impacto/app-signal_execution.md) | `app/signal_execution.py:139` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._cost_curve`](impacto/app-signal_execution.md) | `app/signal_execution.py:257` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._decode_depth_levels`](impacto/app-signal_execution.md) | `app/signal_execution.py:180` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._hash_book_payload`](impacto/app-signal_execution.md) | `app/signal_execution.py:162` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_execution._ordered_depth`](impacto/app-signal_execution.md) | `app/signal_execution.py:201` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._avanza`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:264` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._aware_utc`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:274` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._por_tramos`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:429` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._primera_pendiente`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:297` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._sigue`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:292` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._ultima_vieja`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:285` | 0 | **0** | 1 ↑ | **0** |
| [`app.signal_visibility._validate_batch_size`](impacto/app-signal_visibility.md) | `app/signal_visibility.py:280` | 0 | **0** | 1 ↑ | **0** |

La flecha ↑ marca las funciones cuya cota es mas ancha que su dato exacto: ahi el
numero de la cota **es un techo**, no una lista de afectadas.

## C · los tres controles de respuesta conocida

Un grafo de impacto es facil de mirar y dificil de creer: sale un numero y no hay con
que contrastarlo. Estos tres tienen respuesta conocida de antes, y los mide el propio
generador en cada corrida, asi que K88 los compara sin que nadie se acuerde de nada.

| control | esperado | cuadra |
|---|---|---|
| `compute_snapshot` | por_llamada vacio; por_tabla == las lectoras de metrics_snapshot | **si** |
| `spot_trades_agg` | 4 INSERT, 2 UPDATE y 2 DELETE, los ocho en app/datos/spot_trades_agg.py | **si** |
| `liquidations_realtime` | 2 escritores en app/datos/liquidations_realtime.py: INSERT de la constante INSERTA_SQL (el colector) y de RESTAURA_SQL (restaura_liq); y alguna ruta lectora | **si** |

Los tres cuadran: **True**.

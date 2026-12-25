# `GET /api/desk/state`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `desk_state` · `app/rutas/contexto.py:131` (cuerpo hasta la 239) · decorador en la linea 130.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `profile` | `str` | `'intradia'` | no |
| `direction` | `str | None` | `None` | no |
| `setup` | `str` | `'ninguno'` | no |

## Campos que publica

26 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/contexto.py:213 |
| `components` | literal en app/rutas/contexto.py:217 |
| `components.data_quality` | literal en app/rutas/contexto.py:198 |
| `components.delta_matrix` | literal en app/rutas/contexto.py:194 |
| `components.hypothesis` | literal en app/rutas/contexto.py:196 |
| `components.profile` | literal en app/rutas/contexto.py:195 |
| `components.reference_levels` | literal en app/rutas/contexto.py:203 |
| `components.scalp` | literal en app/rutas/contexto.py:197 |
| `components.trend_matrix` | literal en app/rutas/contexto.py:193 |
| `direction` | literal en app/rutas/contexto.py:215 |
| `note` | literal en app/rutas/contexto.py:234 |
| `partial` | literal en app/rutas/contexto.py:228 |
| `partial.profile_coverage_pct` | literal en app/rutas/contexto.py:232 |
| `partial.profile_missing_data` | literal en app/rutas/contexto.py:230 |
| `partial.scalp_coverage_pct` | literal en app/rutas/contexto.py:231 |
| `partial.scalp_missing_components` | literal en app/rutas/contexto.py:229 |
| `profile` | literal en app/rutas/contexto.py:214 |
| `setup` | literal en app/rutas/contexto.py:216 |
| `source_timestamps` | literal en app/rutas/contexto.py:218 |
| `source_timestamps.basis_status` | literal en app/rutas/contexto.py:221 |
| `source_timestamps.book_lag_seconds` | literal en app/rutas/contexto.py:219 |
| `source_timestamps.book_status` | literal en app/rutas/contexto.py:220 |
| `source_timestamps.collectors` | literal en app/rutas/contexto.py:223 |
| `source_timestamps.liquidations_last_event_age_s` | literal en app/rutas/contexto.py:224 |
| `source_timestamps.liquidations_measured` | literal en app/rutas/contexto.py:222 |
| `symbol` | literal en app/rutas/contexto.py:212 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1178`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:371`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:554`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:593`
- `data_gap` — `sql/schema.sql:1623`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:115`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:133`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:141`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:148`
  - la llena `app.datos.data_gap.apunta_intento_fichero` (UPDATE) — `app/datos/data_gap.py:159`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:168`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:194`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:223`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:245`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:253`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:264`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:274`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:283`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:293`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:304`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:350`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:350`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:383`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:383`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:452`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:464`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:482`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:496`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:503`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:541`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:549`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:556`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:566`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:573`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:583`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:592`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:593`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:614`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`
- `futures_trades_agg` — `sql/schema.sql:374`, 11 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1810`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:846`
  - la llena `app.scalp_collector._write_enteros` (INSERT) — `app/scalp_collector.py:875`
- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:813`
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
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:546`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:602`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:675`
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

121 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:690`
- `app.scalp_logic.data_quality` — `app/scalp_logic.py:3990`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4177`
- `app.scalp_logic.hypothesis_evidence` — `app/scalp_logic.py:4580`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1355`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4385`
- `app.scalp_logic.reference_levels` — `app/scalp_logic.py:3200`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2371`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:358`
- `app.scalp_logic.setup_confirmation_bundle` — `app/scalp_logic.py:2297`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2207`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:5856`
- `app.setups.build_setup_context` — `app/setups.py:1212`

<details><summary>Alcanzables de forma indirecta (107)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:184`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:217`
- `app.db.estado_de_latido` — `app/db.py:171`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
- `app.direccion.cierre_de_la_ultima` — `app/direccion.py:73`
- `app.direccion.esta_rota` — `app/direccion.py:78`
- `app.direccion.quita_la_cruzada` — `app/direccion.py:84`
- `app.direccion.reparto_por_ancla` — `app/direccion.py:62`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.precio_actual` — `app/edad.py:22`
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
- `app.giros._de_un_lado` — `app/giros.py:23`
- `app.giros.giros` — `app/giros.py:36`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:1123`
- `app.interpretation._barrier_zones` — `app/interpretation.py:1218`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:1316`
- `app.medidas_precio._entera` — `app/medidas_precio.py:53`
- `app.medidas_precio._inicio` — `app/medidas_precio.py:47`
- `app.medidas_precio._media` — `app/medidas_precio.py:71`
- `app.medidas_precio._numero` — `app/medidas_precio.py:40`
- `app.medidas_precio.atr` — `app/medidas_precio.py:77`
- `app.medidas_precio.rangos_verdaderos` — `app/medidas_precio.py:58`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:56`
- `app.metrics.current_nyse_start` — `app/metrics.py:64`
- `app.metrics.optional_finite` — `app/metrics.py:102`
- `app.metrics.segundos_cubiertos_sql` — `app/metrics.py:47`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_ventana` — `app/oi_monedas.py:79`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.cambio_pct_sql` — `app/oi_monedas.py:69`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.monedas_sql` — `app/oi_monedas.py:63`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.presion.presion_viva` — `app/presion.py:34`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:1028`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:605`
- `app.scalp_logic._banda` — `app/scalp_logic.py:4917`
- `app.scalp_logic._bps` — `app/scalp_logic.py:4843`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:144`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:652`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1009`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:628`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2202`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2365`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:564`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4372`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2398`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2383`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2391`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2431`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:576`
- `app.scalp_logic._marcos_en_conflicto` — `app/scalp_logic.py:4365`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:620`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4166`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:5840`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4087`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1278`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2160`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:118`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:987`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1349`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:183`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:264`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:226`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:4850`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:4926`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4298`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2687`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:207`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4043`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:325`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:350`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2662`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2642`
- `app.setups._apertura` — `app/setups.py:835`
- `app.setups._bars_closed_beyond` — `app/setups.py:897`
- `app.setups._breakout_frontier` — `app/setups.py:778`
- `app.setups._gap_in` — `app/setups.py:890`
- `app.setups._last_pivots` — `app/setups.py:1016`
- `app.setups._level_defended` — `app/setups.py:1099`
- `app.setups._norm_bars` — `app/setups.py:814`
- `app.setups._obs` — `app/setups.py:753`
- `app.setups._pullback` — `app/setups.py:1023`
- `app.setups._retest_done` — `app/setups.py:980`
- `app.setups._returned_inside` — `app/setups.py:936`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups._structure_event` — `app/setups.py:687`
- `app.setups._tolerance` — `app/setups.py:799`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.episodio` — `app/setups.py:863`
- `app.setups.evaluate_setup` — `app/setups.py:1350`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.setups.setup_observables` — `app/setups.py:1168`
- `app.setups.split_hypothesis` — `app/setups.py:88`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (9)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `as_of.isoformat`
- `componentes.values`
- `isinstance`
- `quality.get`
- `request.app.state.pool.acquire`
- `scalp.get`
- `view.get`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | — | `app/rutas/contexto.py:152` | el propio handler |
| 422 | — | `app/rutas/contexto.py:156` | el propio handler |
| 422 | — | `app/rutas/contexto.py:160` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:165` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:368` | — |
| **tests** | `tests/test_rutas_mercado.py:304`, `tests/test_v150_desk_snapshot.py:142` | `tests/test_l33r_hipotesis_coste.py:187`, `tests/test_l33r_hipotesis_coste.py:281`, `tests/test_pr22_cvd_semantics.py:188`, `tests/test_pr22_cvd_semantics.py:736` _(+2)_ |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['direction', 'profile', 'setup', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `source_timestamps.book_lag_seconds`
- `source_timestamps.liquidations_last_event_age_s`

## Capa DECLARADA

**Declarada** en [`declarada/api-desk-state.md`](../declarada/api-desk-state.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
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
| `app.flujo_ventana._principios` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.evento_hasta` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 97 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

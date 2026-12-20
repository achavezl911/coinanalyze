# `GET /api/mesa/decide`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `mesa_decide` · `app/rutas/operacion.py:433` (cuerpo hasta la 468) · decorador en la linea 432.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `frame` | `str` | `'scalp'` | no |

## Campos que publica

3 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `build_finished_at` | asignado en app/ai_context.py:1918 |
| `build_started_at` | asignado en app/ai_context.py:1917 |
| `lectura_scalp` | asignado en app/ai_context.py:1897 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- devuelve la variable 'payload', cuyo contenido no se resuelve estaticamente

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:221`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:758`
- `futures_trades_agg` — `sql/schema.sql:374`, 9 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1723`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:921`
- `futures_trades_realtime` — `sql/schema.sql:357`, 10 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:892`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1516`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1460`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:894`
- `metrics_snapshot` — `sql/schema.sql:1145`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:114`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:115`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:98`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:26`
- `orderbook_snapshot` — `sql/schema.sql:388`, 18 columnas
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1020`
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:964`
- `pipeline_heartbeat` — `sql/schema.sql:1479`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:475`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:531`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:604`
- `scalp_signal_snapshot` — `sql/schema.sql:487`, 16 columnas
  - la llena `app.scalp_collector.persist_scalp_signals` (INSERT) — `app/scalp_collector.py:1545`
- `signal_observation` — `sql/schema.sql:521`, 34 columnas
  - la llena `app.signal_ledger.persist_signal_observations` (INSERT) — `app/signal_ledger.py:371`
- `spot_trades_agg` — `sql/schema.sql:299`, 13 columnas
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:17`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:37`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:66`
- `spot_trades_realtime` — `sql/schema.sql:329`, 10 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:380`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:397`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `m`
- `now`
- `r`

## Funciones que la componen

60 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.ai_context.build_mesa_decide` — `app/ai_context.py:1567`
- `app.rutas.comun.scalp_persistence` — `app/rutas/comun.py:439`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Alcanzables de forma indirecta (57)</summary>

- `app.ai_context._corte_unico` — `app/ai_context.py:851`
- `app.ai_context._dura` — `app/ai_context.py:1427`
- `app.ai_context._hora` — `app/ai_context.py:1423`
- `app.ai_context._round_number` — `app/ai_context.py:227`
- `app.ai_context._sin_lado` — `app/ai_context.py:1321`
- `app.ai_context.build_operator_read` — `app/ai_context.py:743`
- `app.ai_context.campo_mesa` — `app/ai_context.py:1281`
- `app.ai_context.compact_dict` — `app/ai_context.py:254`
- `app.ai_context.compact_value` — `app/ai_context.py:238`
- `app.ai_context.data_confidence_row` — `app/ai_context.py:532`
- `app.ai_context.frase_del_instante` — `app/ai_context.py:1435`
- `app.ai_context.latest_snapshot` — `app/ai_context.py:299`
- `app.ai_context.palabra_de_la_decision` — `app/ai_context.py:1212`
- `app.ai_context.palabra_registrada` — `app/ai_context.py:1416`
- `app.ai_context.palabra_sostenida` — `app/ai_context.py:1442`
- `app.ai_context.quality_score` — `app/ai_context.py:615`
- `app.db._ingest_required_max_ages` — `app/db.py:48`
- `app.db.ai_context_required_max_ages` — `app/db.py:64`
- `app.db.required_heartbeat_failures` — `app/db.py:167`
- `app.frescura_realtime.basis_quality` — `app/frescura_realtime.py:39`
- `app.frescura_realtime.realtime_leg_fresh` — `app/frescura_realtime.py:28`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:684`
- `app.interpretation._barrier_zones` — `app/interpretation.py:779`
- `app.interpretation.number` — `app/interpretation.py:10`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:877`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:488`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:110`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:535`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:950`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:511`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2400`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2565`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:447`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:459`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:503`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1208`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2351`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2337`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:84`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:900`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1277`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:150`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:192`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:573`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:174`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1283`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2571`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:230`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:263`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:255`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2408`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`
- `app.signal_ledger._finite` — `app/signal_ledger.py:52`
- `app.signal_ledger.classify_signal_observation` — `app/signal_ledger.py:62`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `persistencia.get`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/operacion.py:444` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K102-decide-lo-primero.sh:84`, `harness/checks/K102-decide-lo-primero.sh:108`, `harness/checks/K102-decide-lo-primero.sh:110`, `harness/checks/K102-decide-lo-primero.sh:115` _(+10)_ | `harness/checks/K102-decide-lo-primero.sh:38`, `harness/checks/K102-mesa.py:667`, `harness/checks/K102-mesa.py:677`, `harness/checks/K102-mesa.py:881` _(+2)_ |
| **readme** | — | `README.md:76` |
| **tests** | `tests/js/mesa_decide.test.js:275`, `tests/js/mesa_f12a.test.js:95`, `tests/js/mesa_f12a.test.js:232`, `tests/js/mesa_f12a.test.js:307` _(+5)_ | `tests/js/mesa_decide.test.js:30`, `tests/test_rutas_operacion.py:4`, `tests/test_rutas_operacion.py:86`, `tests/test_rutas_operacion.py:237` _(+1)_ |

**No la llama el panel**, pero si 23 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['frame', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `build_finished_at`
- `build_started_at`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-mesa-decide.md`.

Que pregunta del trader contesta, a que familia de ventana pertenece y que
promete NO se derivan del codigo: se escriben a mano. Mientras no esten, esta
ruta esta descrita pero **no declarada**, y K88 la cuenta.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 67 | **0** | 0 | **67** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.current_nyse_start` | 16 | **0** | 15 ↑ | **16** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 25 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 25 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.frescura_realtime.basis_quality` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-frescura_realtime.md) |
| `app.scalp_logic.classify_absorption` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.frescura_realtime.realtime_leg_fresh` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-frescura_realtime.md) |
| `app.scalp_logic._closed_5m_oi_bounds` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._closed_window_move_pct` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._first_present` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._liquidation_window_measured` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._measured_event_sum` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_bias_label` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.score_component` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups.classify_oi` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.setups.oi_price_reading` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.db._ingest_required_max_ages` | 5 | **0** | 14 ↑ | **5** | [impacto](../impacto/app-db.md) |
| `app.db.required_heartbeat_failures` | 5 | **0** | 14 ↑ | **5** | [impacto](../impacto/app-db.md) |
| _… y 36 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

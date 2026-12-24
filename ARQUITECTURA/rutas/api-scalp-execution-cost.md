# `GET /api/scalp/execution-cost`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `scalp_execution_cost` · `app/rutas/scalp.py:87` (cuerpo hasta la 153) · decorador en la linea 86.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `sizes` | `str` | `'1000,5000,10000,25000,50000'` | no |
| `profile` | `str` | `'intradia'` | no |
| `entry` | `float | None` | `None` | no |
| `target` | `float | None` | `None` | no |
| `stop` | `float | None` | `None` | no |
| `size_usd` | `float | str | None` | `None` | no |
| `fee_bps_per_side` | `float | None` | `None` | no |
| `order_type` | `str | None` | `None` | no |
| `exchange` | `str | None` | `None` | no |
| `funding_bps` | `float | None` | `None` | no |

## Campos que publica

10 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:5628 |
| `assessment` | asignado en app/rutas/scalp.py:139 |
| `note` | literal en app/scalp_logic.py:5630 |
| `profiles` | asignado en app/rutas/scalp.py:152 |
| `sizes_usd` | literal en app/scalp_logic.py:5627 |
| `stale_after_seconds` | literal en app/scalp_logic.py:5629 |
| `status` | literal en app/scalp_logic.py:5632 |
| `symbol` | literal en app/scalp_logic.py:5625 |
| `unit` | literal en app/scalp_logic.py:5626 |
| `venues` | literal en app/scalp_logic.py:5631 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:972`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1224`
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
- `orderbook_depth` — `sql/schema.sql:430`, 6 columnas
  - la llena `app.scalp_collector._write_ladders` (INSERT) — `app/scalp_collector.py:1078`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:1046`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1110`
- `spot_trades_realtime` — `sql/schema.sql:329`, 11 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:429`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:449`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`

## Funciones que la componen

36 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.scalp._slippage_para` — `app/rutas/scalp.py:205`
- `app.rutas.scalp._spread_para` — `app/rutas/scalp.py:193`
- `app.rutas.scalp.orden_con_sentido` — `app/rutas/scalp.py:156`
- `app.rutas.scalp.tamano_pedido` — `app/rutas/scalp.py:171`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:928`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:629`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:5431`
- `app.scalp_logic.execution_cost` — `app/scalp_logic.py:5574`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:325`

<details><summary>Alcanzables de forma indirecta (26)</summary>

- `app.config.realtime_leg_fresh` — `app/config.py:206`
- `app.metrics.current_nyse_start` — `app/metrics.py:63`
- `app.rutas.scalp._foto_de` — `app/rutas/scalp.py:184`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:544`
- `app.scalp_logic._banda` — `app/scalp_logic.py:5422`
- `app.scalp_logic._bps` — `app/scalp_logic.py:5348`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:110`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:591`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:567`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:503`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:515`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:559`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:84`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:150`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:231`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:193`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:5355`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:174`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:292`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:317`
- `app.scalp_logic.walk_book` — `app/scalp_logic.py:5270`
- `app.setups._sign` — `app/setups.py:95`
- `app.setups.classify_oi` — `app/setups.py:162`
- `app.setups.oi_price_reading` — `app/setups.py:228`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (9)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `any`
- `float`
- `len`
- `part.strip`
- `request.app.state.pool.acquire`
- `sizes.split`
- `summary.get`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/scalp.py:117` | el propio handler |
| 422 | — | `app/rutas/scalp.py:120` | el propio handler |
| 422 | sizes debe ser una lista de numeros | `app/rutas/scalp.py:126` | el propio handler |
| 422 | hasta 8 tamanios, cada uno entre 0 y 5.000.000 USD | `app/rutas/scalp.py:128` | el propio handler |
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
| **checks** | `harness/checks/K43-foto-unica.sh:165`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:82`, `harness/checks/K79-el-coste-calla-lo-que-le-falta.sh:96` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:441` | — |
| **tests** | `tests/test_l33n_coste_no_finito.py:128`, `tests/test_l33r_hipotesis_coste.py:295`, `tests/test_l33r_hipotesis_coste.py:310` | `tests/test_l33_coste_ejecucion.py:1`, `tests/test_l33n_coste_no_finito.py:3`, `tests/test_l33r_hipotesis_coste.py:1` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['entry', 'exchange', 'fee_bps_per_side', 'funding_bps', 'order_type', 'profile', 'size_usd', 'sizes', 'stop', 'symbol', 'target']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `stale_after_seconds`

## Capa DECLARADA

**Declarada** en [`declarada/api-scalp-execution-cost.md`](../declarada/api-scalp-execution-cost.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.compute_scalp_summary` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_context` | 10 | **0** | 26 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.basis_quality` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.classify_absorption` | 11 | **0** | 11 ↑ | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.config.realtime_leg_fresh` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-config.md) |
| `app.scalp_logic._closed_5m_oi_bounds` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._closed_window_move_pct` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._first_present` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._liquidation_window_measured` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._measured_event_sum` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.scalp_bias_label` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.score_component` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups.classify_oi` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.setups.oi_price_reading` | 10 | **0** | 11 ↑ | **10** | [impacto](../impacto/app-setups.md) |
| `app.scalp_logic._as_utc_datetime` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._coverage_status` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._utc_now` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups._sign` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-setups.md) |
| _… y 12 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

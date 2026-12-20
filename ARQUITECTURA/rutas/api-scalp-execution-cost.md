# `GET /api/scalp/execution-cost`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `scalp_execution_cost` · `app/rutas/scalp.py:80` (cuerpo hasta la 134) · decorador en la linea 79.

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
| `size_usd` | `float | None` | `None` | no |
| `fee_bps_per_side` | `float | None` | `None` | no |
| `order_type` | `str | None` | `None` | no |
| `exchange` | `str | None` | `None` | no |
| `funding_bps` | `float | None` | `None` | no |

## Campos que publica

10 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:5601 |
| `assessment` | asignado en app/rutas/scalp.py:120 |
| `note` | literal en app/scalp_logic.py:5603 |
| `profiles` | asignado en app/rutas/scalp.py:133 |
| `sizes_usd` | literal en app/scalp_logic.py:5600 |
| `stale_after_seconds` | literal en app/scalp_logic.py:5602 |
| `status` | literal en app/scalp_logic.py:5605 |
| `symbol` | literal en app/scalp_logic.py:5598 |
| `unit` | literal en app/scalp_logic.py:5599 |
| `venues` | literal en app/scalp_logic.py:5604 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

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
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:114`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:115`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:98`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:26`
- `orderbook_depth` — `sql/schema.sql:430`, 6 columnas
  - la llena `app.scalp_collector._write_ladders` (INSERT) — `app/scalp_collector.py:996`
- `orderbook_snapshot` — `sql/schema.sql:388`, 18 columnas
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:1020`
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:964`
- `spot_trades_realtime` — `sql/schema.sql:329`, 10 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:380`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:397`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`

## Funciones que la componen

32 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.scalp._slippage_para` — `app/rutas/scalp.py:137`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:900`
- `app.scalp_logic.compute_scalp_summary` — `app/scalp_logic.py:573`
- `app.scalp_logic.execution_assessment` — `app/scalp_logic.py:5404`
- `app.scalp_logic.execution_cost` — `app/scalp_logic.py:5547`
- `app.scalp_logic.scalp_context` — `app/scalp_logic.py:263`

<details><summary>Alcanzables de forma indirecta (25)</summary>

- `app.frescura_realtime.basis_quality` — `app/frescura_realtime.py:39`
- `app.frescura_realtime.realtime_leg_fresh` — `app/frescura_realtime.py:28`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:488`
- `app.scalp_logic._banda` — `app/scalp_logic.py:5395`
- `app.scalp_logic._bps` — `app/scalp_logic.py:5321`
- `app.scalp_logic._closed_5m_oi_bounds` — `app/scalp_logic.py:110`
- `app.scalp_logic._closed_window_move_pct` — `app/scalp_logic.py:535`
- `app.scalp_logic._coverage_status` — `app/scalp_logic.py:511`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2565`
- `app.scalp_logic._first_present` — `app/scalp_logic.py:447`
- `app.scalp_logic._liquidation_window_measured` — `app/scalp_logic.py:459`
- `app.scalp_logic._measured_event_sum` — `app/scalp_logic.py:503`
- `app.scalp_logic._utc_now` — `app/scalp_logic.py:84`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:150`
- `app.scalp_logic.classify_absorption` — `app/scalp_logic.py:192`
- `app.scalp_logic.coherencia_del_plan` — `app/scalp_logic.py:5328`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:174`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2571`
- `app.scalp_logic.scalp_bias_label` — `app/scalp_logic.py:230`
- `app.scalp_logic.score_component` — `app/scalp_logic.py:255`
- `app.scalp_logic.walk_book` — `app/scalp_logic.py:5243`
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
| 422 | — | `app/rutas/scalp.py:102` | el propio handler |
| 422 | sizes debe ser una lista de numeros | `app/rutas/scalp.py:108` | el propio handler |
| 422 | hasta 8 tamanios, cada uno entre 0 y 5.000.000 USD | `app/rutas/scalp.py:110` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:165` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:342` | — |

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
| `app.scalp_logic._as_utc_datetime` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._coverage_status` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._utc_now` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.setups._sign` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-setups.md) |
| _… y 8 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

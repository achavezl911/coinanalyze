# `GET /api/liquidations`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `liquidation_series` · `app/rutas/series.py:1336` (cuerpo hasta la 1389) · decorador en la linea 1335.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'1hour'` | no |
| `limit` | `Annotated[int, Query(ge=10, le=1000)]` | `336` | no |

## Campos que publica

19 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/rutas/series.py:589 |
| `coverage.served_window` | literal en app/rutas/series.py:589 |
| `coverage.unit` | literal en app/rutas/series.py:526 |
| `data_gaps` | literal en app/rutas/series.py:590 |
| `data_gaps.age_seconds` | literal en app/rutas/series.py:601 |
| `data_gaps.as_of` | literal en app/rutas/series.py:600 |
| `data_gaps.declared` | literal en app/rutas/series.py:598 |
| `data_gaps.exchanges` | literal en app/rutas/series.py:592 |
| `data_gaps.feed` | literal en app/rutas/series.py:591 |
| `data_gaps.market` | literal en app/rutas/series.py:593 |
| `data_gaps.requested_window` | literal en app/rutas/series.py:602 |
| `data_gaps.status` | literal en app/rutas/series.py:597 |
| `data_gaps.symbol` | literal en app/rutas/series.py:594 |
| `data_gaps.undeclared_buckets` | literal en app/rutas/series.py:599 |
| `data_gaps.window_end` | literal en app/rutas/series.py:596 |
| `data_gaps.window_start` | literal en app/rutas/series.py:595 |
| `interval` | literal en app/rutas/series.py:587 |
| `rows` | literal en app/rutas/series.py:588 |
| `symbol` | literal en app/rutas/series.py:586 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1288`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:399`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:602`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:641`
- `liquidations` — `sql/schema.sql:275`, 5 columnas
  - la llena `app.datos.liquidations.upsert` (INSERT) — `app/datos/liquidations.py:16`
  - la llena `app.datos.liquidations.retencion` (DELETE) — `app/datos/liquidations.py:23`
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:558`
  - la llena `app.db.retira_latido` (DELETE) — `app/db.py:575`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:619`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:692`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `r`

## Funciones que la componen

22 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.series.declared_series_response` — `app/rutas/series.py:440`
- `app.rutas.series.historical_interval_value` — `app/rutas/series.py:54`

<details><summary>Alcanzables de forma indirecta (18)</summary>

- `app.cutoffs.tramo_certificado` — `app/cutoffs.py:50`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.metrics.barrido_de_liquidaciones` — `app/metrics.py:306`
- `app.orderflow_lectura._barrido_liquidaciones` — `app/orderflow_lectura.py:1158`
- `app.orderflow_lectura.barrido_del_simbolo` — `app/orderflow_lectura.py:1175`
- `app.rutas.series.anula_sin_barrido` — `app/rutas/series.py:302`
- `app.rutas.series.barridos_de_sesion` — `app/rutas/series.py:280`
- `app.rutas.series.cubierto` — `app/rutas/series.py:275`
- `app.rutas.series.cubos_sin_fila` — `app/rutas/series.py:333`
- `app.rutas.series.cubos_tolerados` — `app/rutas/series.py:216`
- `app.rutas.series.lo_pedido` — `app/rutas/series.py:368`
- `app.rutas.series.minutos_de_las_filas` — `app/rutas/series.py:224`
- `app.rutas.series.une_tramos` — `app/rutas/series.py:264`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `conn.fetch`
- `request.app.state.pool.acquire`
- `row.pop`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | Invalid interval for historical endpoint | `app/rutas/series.py:57` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:46` | `harness/checks/K31-cubos.py:41` |
| **tests** | `tests/test_ojo3_02.py:51`, `tests/test_rutas_mercado.py:42` | `tests/test_l34_series.py:549`, `tests/test_l34c_series.py:267`, `tests/test_lr3_liquidaciones.py:3`, `tests/test_lr3_liquidaciones.py:66` _(+3)_ |

**No la llama el panel**, pero si 4 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['interval', 'limit']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `coverage.served_window`
- `data_gaps.requested_window`
- `data_gaps.window_end`
- `data_gaps.window_start`

## Capa DECLARADA

**Declarada** en [`declarada/api-liquidations.md`](../declarada/api-liquidations.md) — pregunta del trader,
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
| `app.data_gaps._validated_window` | 17 | **0** | 37 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.metrics.barrido_de_liquidaciones` | 6 | **0** | 28 ↑ | **6** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 17 | **0** | 0 | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.declared_gap_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.cutoffs.tramo_certificado` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-cutoffs.md) |
| `app.rutas.series.cubierto` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_sin_fila` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_tolerados` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.historical_interval_value` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.lo_pedido` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.orderflow_lectura._barrido_liquidaciones` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-orderflow_lectura.md) |
| `app.orderflow_lectura.barrido_del_simbolo` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-orderflow_lectura.md) |
| `app.rutas.series.anula_sin_barrido` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.barridos_de_sesion` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.declared_series_response` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.minutos_de_las_filas` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.une_tramos` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.liquidation_series` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

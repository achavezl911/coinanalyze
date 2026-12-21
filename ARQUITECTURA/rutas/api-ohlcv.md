# `GET /api/ohlcv`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `ohlcv` · `app/rutas/series.py:407` (cuerpo hasta la 480) · decorador en la linea 406.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'5min'` | no |
| `limit` | `Annotated[int, Query(ge=10, le=2000)]` | `288` | no |

## Campos que publica

19 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/rutas/series.py:388 |
| `coverage.served_window` | literal en app/rutas/series.py:388 |
| `coverage.unit` | literal en app/rutas/series.py:325 |
| `data_gaps` | literal en app/rutas/series.py:389 |
| `data_gaps.age_seconds` | literal en app/rutas/series.py:400 |
| `data_gaps.as_of` | literal en app/rutas/series.py:399 |
| `data_gaps.declared` | literal en app/rutas/series.py:397 |
| `data_gaps.exchanges` | literal en app/rutas/series.py:391 |
| `data_gaps.feed` | literal en app/rutas/series.py:390 |
| `data_gaps.market` | literal en app/rutas/series.py:392 |
| `data_gaps.requested_window` | literal en app/rutas/series.py:401 |
| `data_gaps.status` | literal en app/rutas/series.py:396 |
| `data_gaps.symbol` | literal en app/rutas/series.py:393 |
| `data_gaps.undeclared_buckets` | literal en app/rutas/series.py:398 |
| `data_gaps.window_end` | literal en app/rutas/series.py:395 |
| `data_gaps.window_start` | literal en app/rutas/series.py:394 |
| `interval` | literal en app/rutas/series.py:386 |
| `rows` | literal en app/rutas/series.py:387 |
| `symbol` | literal en app/rutas/series.py:385 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `data_gap` — `sql/schema.sql:1610`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:114`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:132`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:140`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:147`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:157`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:172`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:190`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:209`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:217`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:226`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:272`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:272`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:30`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:305`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:305`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:42`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:49`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:67`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:87`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:114`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:115`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:98`
- `pipeline_heartbeat` — `sql/schema.sql:1479`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:475`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:531`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:604`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `r`
- `required`

## Funciones que la componen

19 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.mask_gapped_series_rows` — `app/rutas/comun.py:39`
- `app.rutas.comun.records` — `app/rutas/comun.py:35`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.series.declared_series_response` — `app/rutas/series.py:261`
- `app.rutas.series.historical_interval_value` — `app/rutas/series.py:45`
- `app.rutas.series.unpriced_candles_are_not_covered` — `app/rutas/series.py:55`

<details><summary>Alcanzables de forma indirecta (13)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:61`
- `app.data_gaps._validated_window` — `app/data_gaps.py:67`
- `app.data_gaps.align_down` — `app/data_gaps.py:236`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:112`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:257`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:201`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:249`
- `app.orderflow_lectura._barrido_liquidaciones` — `app/orderflow_lectura.py:1029`
- `app.rutas.series.cubos_sin_fila` — `app/rutas/series.py:158`
- `app.rutas.series.cubos_tolerados` — `app/rutas/series.py:103`
- `app.rutas.series.lo_pedido` — `app/rutas/series.py:193`
- `app.rutas.series.minutos_de_las_filas` — `app/rutas/series.py:111`
- `app.rutas.series.tramo_certificado` — `app/rutas/series.py:151`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (5)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `bucket.total_seconds`
- `conn.fetch`
- `int`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | Invalid interval for historical endpoint | `app/rutas/series.py:48` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:46`, `harness/checks/K20-cincoxx.sh:100`, `harness/checks/K20-cincoxx.sh:115` _(+8)_ | `harness/checks/K02-cobertura-hueco.sh:80`, `harness/checks/K03-hueco-declarado.sh:7`, `harness/checks/K20-control.bash:12`, `harness/checks/K20-control.bash:14` _(+2)_ |
| **panel** | `static/js/07-decision-y-ciclos.js:258` | — |
| **tests** | `tests/test_compara_rutas.py:61`, `tests/test_compara_rutas.py:63`, `tests/test_rutas_mercado.py:42`, `tests/test_rutas_mercado.py:253` _(+1)_ | `tests/test_compara_rutas.py:337`, `tests/test_contrato_rutas.py:25`, `tests/test_huecos_r1_apagon_postgres.py:38`, `tests/test_huecos_r1_apagon_postgres.py:152` _(+8)_ |

**La llama el panel: es superficie de producto.**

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

**Declarada** en [`declarada/api-ohlcv.md`](../declarada/api-ohlcv.md) — pregunta del trader,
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
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._aware_utc` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 21 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.declared_gap_windows` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.mask_gapped_series_rows` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.series.historical_interval_value` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.orderflow_lectura._barrido_liquidaciones` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-orderflow_lectura.md) |
| `app.rutas.series.cubos_sin_fila` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_tolerados` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.declared_series_response` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.lo_pedido` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.minutos_de_las_filas` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.tramo_certificado` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.ohlcv` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.unpriced_candles_are_not_covered` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

# `GET /api/oi`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `oi` · `app/rutas/series.py:1270` (cuerpo hasta la 1332) · decorador en la linea 1269.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'15min'` | no |
| `limit` | `Annotated[int, Query(ge=10, le=2000)]` | `384` | no |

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
- `data_gap` — `sql/schema.sql:1623`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:115`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:133`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:141`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:148`
  - la llena `app.datos.data_gap.apunta_intento_fichero` (UPDATE) — `app/datos/data_gap.py:159`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:170`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:203`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:232`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:254`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:262`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:273`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:283`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:292`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:302`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:313`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:461`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:473`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:491`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:505`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:512`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:550`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:558`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:565`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:575`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:582`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:592`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:601`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:602`
  - la llena `app.datos.data_gap.declara_libro_parado` (INSERT) — `app/datos/data_gap.py:626`
  - la llena `app.datos.data_gap.adjunta_prueba` (UPDATE) — `app/datos/data_gap.py:638`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:645`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:558`
  - la llena `app.db.retira_latido` (DELETE) — `app/db.py:575`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:619`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:692`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `r`
- `required`

## Funciones que la componen

24 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.mask_gapped_series_rows` — `app/rutas/comun.py:42`
- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.series.declared_series_response` — `app/rutas/series.py:440`
- `app.rutas.series.historical_interval_value` — `app/rutas/series.py:54`

<details><summary>Alcanzables de forma indirecta (19)</summary>

- `app.cutoffs.tramo_certificado` — `app/cutoffs.py:50`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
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
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:46`, `harness/checks/K43-foto-unica.sh:161`, `harness/checks/K72-campos.js:64` | `harness/checks/K43-control.bash:246`, `harness/checks/K43-foto-unica.sh:45`, `harness/checks/K43-foto-unica.sh:128` |
| **panel** | `static/js/07-decision-y-ciclos.js:463`, `static/js/07-decision-y-ciclos.js:522`, `static/js/09-ejecucion-y-calidad.js:119`, `static/js/09-ejecucion-y-calidad.js:120` | `static/js/07-decision-y-ciclos.js:531`, `static/js/09-ejecucion-y-calidad.js:104` |
| **panel-html** | — | `static/index.html:494` |
| **tests** | `tests/test_rutas_mercado.py:42` | `tests/test_l34_series.py:625`, `tests/test_l34c_series.py:267` |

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

**Declarada** en [`declarada/api-oi.md`](../declarada/api-oi.md) — pregunta del trader,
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
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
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
| `app.rutas.comun.mask_gapped_series_rows` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.series.oi` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

# `GET /api/verdicts`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `verdicts` · `app/rutas/estructura.py:437` (cuerpo hasta la 545) · decorador en la linea 436.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `limit` | `Annotated[int, Query(ge=1, le=730)]` | `90` | no |
| `logic_version` | `Annotated[str | None, Query(min_length=1, max_length=80)]` | `None` | no |

## Campos que publica

13 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/rutas/estructura.py:543 |
| `coverage.served_window` | literal en app/rutas/estructura.py:543 |
| `coverage.served_window.complete` | literal en app/data_gaps.py:288 |
| `coverage.served_window.expected_buckets` | literal en app/data_gaps.py:286 |
| `coverage.served_window.observed_buckets` | literal en app/data_gaps.py:287 |
| `coverage.served_window.sources` | literal en app/data_gaps.py:289 |
| `coverage.served_window.window_end` | literal en app/data_gaps.py:285 |
| `coverage.served_window.window_start` | literal en app/data_gaps.py:284 |
| `logic_version` | literal en app/rutas/estructura.py:540 |
| `note` | literal en app/rutas/estructura.py:544 |
| `rows` | literal en app/rutas/estructura.py:542 |
| `sessions_by_logic_version` | literal en app/rutas/estructura.py:541 |
| `symbol` | literal en app/rutas/estructura.py:539 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_verdict_outcome` — `sql/schema.sql:2633`, 10 columnas
  - la llena `app.daily_agg.materialize_daily_verdict_outcomes` (INSERT) — `app/daily_agg.py:940`
- `daily_verdict_snapshot` — `sql/schema.sql:1304`, 26 columnas
  - la llena `app.daily_agg.persist_verdicts` (INSERT) — `app/daily_agg.py:783`

## Funciones que la componen

9 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.daily_agg.sesiones_por_version` — `app/daily_agg.py:114`
- `app.daily_agg.versiones_de_veredicto` — `app/daily_agg.py:103`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.rutas.comun.records` — `app/rutas/comun.py:36`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.rutas.estructura._session_window` — `app/rutas/estructura.py:99`

<details><summary>Alcanzables de forma indirecta (3)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.ventana_de_sesion` — `app/data_gaps.py:1904`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (14)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `DAILY_VERDICT_LOGIC_VERSION.rpartition`
- `HTTPException`
- `Query`
- `conn.fetch`
- `date.fromisoformat`
- `fila.get`
- `int`
- `len`
- `max`
- `min`
- `range`
- `request.app.state.pool.acquire`
- `str`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | — | `app/rutas/estructura.py:454` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:161` | — |
| **herramientas** | `tools/dato_sintetico.py:65`, `tools/dato_sintetico.py:66` | `tools/dato_sintetico.py:283` |
| **panel** | `static/js/07-decision-y-ciclos.js:555` | — |
| **tests** | `tests/test_compara_rutas.py:55`, `tests/test_compara_rutas.py:121`, `tests/test_compara_rutas.py:165`, `tests/test_compara_rutas.py:177` _(+1)_ | `tests/test_pr21_point_in_time.py:15`, `tests/test_rutas_estructura.py:93` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['limit']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `coverage.served_window`
- `coverage.served_window.window_end`
- `coverage.served_window.window_start`

## Capa DECLARADA

**Declarada** en [`declarada/api-verdicts.md`](../declarada/api-verdicts.md) — pregunta del trader,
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
| `app.data_gaps._validated_window` | 15 | **0** | 37 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._aware_utc` | 20 | **0** | 19 ↑ | **20** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.ventana_de_sesion` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-data_gaps.md) |
| `app.daily_agg.sesiones_por_version` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-daily_agg.md) |
| `app.daily_agg.versiones_de_veredicto` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-daily_agg.md) |
| `app.rutas.estructura._session_window` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.rutas.estructura.verdicts` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

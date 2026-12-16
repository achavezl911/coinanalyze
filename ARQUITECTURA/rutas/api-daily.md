# `GET /api/daily`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `daily` · `app/rutas/estructura.py:502` (cuerpo hasta la 584) · decorador en la linea 501.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `days` | `Annotated[int, Query(ge=2, le=730)]` | `60` | no |
| `through_session_date` | `date | None` | `None` | no |
| `as_of` | `Annotated[date | None, Query(deprecated=True)]` | `None` | no |

## Campos que publica

12 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage_note` | literal en app/rutas/comun.py:308 |
| `data_gaps` | asignado en app/rutas/estructura.py:567 |
| `knowledge_time_replay` | literal en app/rutas/comun.py:305 |
| `projection_latest_session_date` | literal en app/rutas/comun.py:301 |
| `quick_read` | literal en app/rutas/comun.py:306 |
| `rows` | literal en app/rutas/comun.py:297 |
| `sources` | literal en app/rutas/comun.py:307 |
| `streak` | literal en app/rutas/comun.py:295 |
| `streak_source` | literal en app/rutas/comun.py:296 |
| `symbol` | literal en app/rutas/comun.py:294 |
| `temporal_semantics` | literal en app/rutas/comun.py:304 |
| `through_session_date` | literal en app/rutas/comun.py:298 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1123`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:208`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:690`
- `data_gap` — `sql/schema.sql:1501`, 22 columnas
  - la llena `app.data_gaps.close_partitioned_gap` (UPDATE) — `app/data_gaps.py:1109`
  - la llena `app.data_gaps._mark_unrecoverable` (UPDATE) — `app/data_gaps.py:1260`
  - la llena `app.data_gaps._record_recovery_failure` (UPDATE) — `app/data_gaps.py:1279`
  - la llena `app.data_gaps.recover_gap` (UPDATE) — `app/data_gaps.py:1334`
  - la llena `app.data_gaps.record_data_gap` (INSERT) — `app/data_gaps.py:337`
  - la llena `app.data_gaps.reconcile_cadence_coverage` (UPDATE) — `app/data_gaps.py:599`
  - la llena `app.data_gaps.reconcile_cadence_coverage` (UPDATE) — `app/data_gaps.py:678`
  - la llena `app.data_gaps.reconcile_cadence_coverage` (UPDATE) — `app/data_gaps.py:702`
  - la llena `app.data_gaps.archive_beyond_source_horizon` (UPDATE) — `app/data_gaps.py:779`
  - la llena `app.data_gaps.archive_beyond_source_horizon` (UPDATE) — `app/data_gaps.py:779`
  - la llena `app.data_gaps.archive_source_response_absence` (UPDATE) — `app/data_gaps.py:877`
  - la llena `app.data_gaps.archive_source_response_absence` (UPDATE) — `app/data_gaps.py:877`
  - la llena `app.derivados.declara_parada_anterior` (UPDATE) — `app/derivados.py:312`
  - la llena `app.derivados.escribe` (UPDATE) — `app/derivados.py:312`
  - la llena `app.libro.declara_hueco` (UPDATE) — `app/libro.py:802`
  - la llena `app.orderflow.declara_hueco` (UPDATE) — `app/orderflow.py:766`
  - la llena `app.scalp_collector.declare_liquidation_silence` (UPDATE) — `app/scalp_collector.py:516`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `required`

## Funciones que la componen

13 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:212`
- `app.rutas.comun.daily_data` — `app/rutas/comun.py:202`
- `app.rutas.comun.mask_gapped_series_rows` — `app/rutas/comun.py:35`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:25`
- `app.rutas.estructura._session_window` — `app/rutas/estructura.py:66`

<details><summary>Alcanzables de forma indirecta (8)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:72`
- `app.data_gaps._validated_window` — `app/data_gaps.py:78`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:123`
- `app.interpretation.daily_flow_read` — `app/interpretation.py:208`
- `app.interpretation.number` — `app/interpretation.py:10`
- `app.metrics.session_bounds` — `app/metrics.py:63`
- `app.rutas.comun.records` — `app/rutas/comun.py:31`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:925`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (9)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Query`
- `fin.astimezone`
- `inicio.astimezone`
- `max`
- `min`
- `request.app.state.pool.acquire`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 400 | PIT replay is not supported by /api/daily; use through_session_date to limit the current mutable projection | `app/rutas/estructura.py:510` | el propio handler |
| 404 | Unknown symbol | `app/rutas/comun.py:27` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:161`, `harness/checks/K03-hueco-declarado.sh:164`, `harness/checks/K43-foto-unica.sh:160` _(+1)_ | `harness/checks/K03-hueco-declarado.sh:8`, `harness/checks/K03-hueco-declarado.sh:15`, `harness/checks/K03-hueco-declarado.sh:153`, `harness/checks/K03-hueco-declarado.sh:165` _(+2)_ |
| **herramientas** | `tools/dato_sintetico.py:63`, `tools/dato_sintetico.py:87` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:219`, `static/js/07-decision-y-ciclos.js:321`, `static/js/07-decision-y-ciclos.js:431` | — |
| **tests** | `tests/test_compara_rutas.py:54`, `tests/test_compara_rutas.py:123`, `tests/test_compara_rutas.py:163`, `tests/test_dashboard_presentation.py:87` | `tests/test_data_gaps.py:129`, `tests/test_rutas_estructura.py:206`, `tests/test_rutas_estructura.py:207` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **3** — pide ['as_of']: el operador elige el momento.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `knowledge_time_replay`
- `projection_latest_session_date`
- `through_session_date`

## Capa DECLARADA

**Declarada** en [`declarada/api-daily.md`](../declarada/api-daily.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 66 | **0** | 0 | **66** | [impacto](../impacto/app-rutas-comun.md) |
| `app.metrics.session_bounds` | 2 | **0** | 53 ↑ | **2** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._aware_utc` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.data_gaps.declared_gap_windows` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.mask_gapped_series_rows` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-comun.md) |
| `app.interpretation.daily_flow_read` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.rutas.comun.daily_data` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.estructura._session_window` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.rutas.estructura.daily` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

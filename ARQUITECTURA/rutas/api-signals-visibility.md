# `GET /api/signals/visibility`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `signals_visibility` · `app/rutas/senales.py:521` (cuerpo hasta la 600) · decorador en la linea 520.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `since` | `str | None` | `None` | no |
| `until` | `str | None` | `None` | no |
| `status` | `str | None` | `None` | no |
| `limit` | `Annotated[int, Query(ge=1, le=5000)]` | `1000` | no |

## Campos que publica

10 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/senales.py:594 |
| `certificates` | literal en app/rutas/senales.py:599 |
| `count` | literal en app/rutas/senales.py:597 |
| `limit` | literal en app/rutas/senales.py:596 |
| `since` | literal en app/rutas/senales.py:591 |
| `status` | literal en app/rutas/senales.py:595 |
| `symbol` | literal en app/rutas/senales.py:590 |
| `truncated` | literal en app/rutas/senales.py:598 |
| `until` | literal en app/rutas/senales.py:592 |
| `ventana_maxima_h` | literal en app/rutas/senales.py:593 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `signal_observation` — `sql/schema.sql:521`, 34 columnas
  - la llena `app.signal_ledger.persist_signal_observations` (INSERT) — `app/signal_ledger.py:371`
- `signal_outcome` — `sql/schema.sql:750`, 27 columnas
  - la llena `app.signal_outcomes.schedule_signal_outcomes` (INSERT) — `app/signal_outcomes.py:169`
  - la llena `app.signal_outcomes._finalize_not_evaluable` (UPDATE) — `app/signal_outcomes.py:199`
  - la llena `app.signal_outcomes._defer_missing_path` (UPDATE) — `app/signal_outcomes.py:226`
  - la llena `app.signal_outcomes._finalize_evaluated` (UPDATE) — `app/signal_outcomes.py:252`
- `signal_outcome_final_visibility` — `sql/schema.sql:2684`, 8 columnas
  - la llena `app.signal_visibility._certify_final_outcomes_once` (INSERT) — `app/signal_visibility.py:420`

## Funciones que la componen

4 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:140`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:147`
- `app.rutas.comun.records` — `app/rutas/comun.py:32`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Llamadas que salen del arbol o no se resuelven (10)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `LEDGER_MAX_WINDOW.total_seconds`
- `Query`
- `conn.fetch`
- `datetime.fromisoformat`
- `datetime.now`
- `int`
- `len`
- `request.app.state.pool.acquire`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:28` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:156` | una funcion de su cierre |
| 422 | status tiene que ser evaluated o not_evaluable | `app/rutas/senales.py:546` | el propio handler |
| 422 | — | `app/rutas/senales.py:554` | el propio handler |
| 422 | since/until necesitan zona horaria explicita | `app/rutas/senales.py:556` | el propio handler |
| 422 | until tiene que ser posterior a since | `app/rutas/senales.py:558` | el propio handler |
| 422 | — | `app/rutas/senales.py:560` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K25-visibilidad-de-lo-final.sh:110`, `harness/checks/K43-control.bash:93`, `harness/checks/K43-foto-unica.sh:164` | — |
| **herramientas** | `tools/dato_sintetico.py:45`, `tools/dato_sintetico.py:58`, `tools/dato_sintetico.py:61` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:422` | — |
| **tests** | `tests/test_compara_rutas.py:54`, `tests/test_compara_rutas.py:113`, `tests/test_compara_rutas.py:154`, `tests/test_compara_rutas.py:160` _(+1)_ | `tests/test_signals_visibility.py:1` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **3** — pide ['since']: el operador elige el momento.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `since`
- `until`

## Capa DECLARADA

**Declarada** en [`declarada/api-signals-visibility.md`](../declarada/api-signals-visibility.md) — pregunta del trader,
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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.senales.signals_visibility` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-senales.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

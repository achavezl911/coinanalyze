# `GET /api/signals/replay`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `signals_replay` · `app/rutas/senales.py:437` (cuerpo hasta la 509) · decorador en la linea 436.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `since` | `str | None` | `None` | no |
| `until` | `str | None` | `None` | no |
| `limit` | `Annotated[int, Query(ge=1, le=1000)]` | `200` | no |

## Campos que publica

9 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/senales.py:504 |
| `count` | literal en app/rutas/senales.py:506 |
| `frames` | literal en app/rutas/senales.py:508 |
| `limit` | literal en app/rutas/senales.py:505 |
| `since` | literal en app/rutas/senales.py:501 |
| `symbol` | literal en app/rutas/senales.py:500 |
| `truncated` | literal en app/rutas/senales.py:507 |
| `until` | literal en app/rutas/senales.py:502 |
| `ventana_maxima_h` | literal en app/rutas/senales.py:503 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `signal_observation` — `sql/schema.sql:521`, 34 columnas
  - la llena `app.signal_ledger.persist_signal_observations` (INSERT) — `app/signal_ledger.py:371`
- `signal_replay_frame` — `sql/schema.sql:945`, 7 columnas
  - la llena `app.signal_replay.persist_signal_replay_frame` (INSERT) — `app/signal_replay.py:113`

## Funciones que la componen

4 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:143`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.records` — `app/rutas/comun.py:35`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Llamadas que salen del arbol o no se resuelven (12)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `LEDGER_MAX_WINDOW.total_seconds`
- `Query`
- `conn.fetch`
- `datetime.fromisoformat`
- `datetime.now`
- `int`
- `isinstance`
- `json.loads`
- `len`
- `request.app.state.pool.acquire`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | — | `app/rutas/senales.py:461` | el propio handler |
| 422 | since/until necesitan zona horaria explicita | `app/rutas/senales.py:463` | el propio handler |
| 422 | until tiene que ser posterior a since | `app/rutas/senales.py:465` | el propio handler |
| 422 | — | `app/rutas/senales.py:467` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K24-replay-del-contexto.sh:87`, `harness/checks/K43-control.bash:93`, `harness/checks/K43-foto-unica.sh:163` | — |
| **herramientas** | `tools/dato_sintetico.py:44`, `tools/dato_sintetico.py:60` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:519` | — |
| **tests** | `tests/js/mesa_f12a.test.js:137`, `tests/test_compara_rutas.py:53`, `tests/test_compara_rutas.py:110`, `tests/test_compara_rutas.py:153` _(+1)_ | `tests/test_signals_replay.py:1` |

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

**Declarada** en [`declarada/api-signals-replay.md`](../declarada/api-signals-replay.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 69 | **0** | 0 | **69** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 36 | **0** | 0 | **36** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.senales.signals_replay` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-senales.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

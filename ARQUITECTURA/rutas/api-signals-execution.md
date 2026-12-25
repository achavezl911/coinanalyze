# `GET /api/signals/execution`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `signals_execution` · `app/rutas/senales.py:349` (cuerpo hasta la 423) · decorador en la linea 348.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `since` | `str | None` | `None` | no |
| `until` | `str | None` | `None` | no |
| `exchange` | `str | None` | `None` | no |
| `limit` | `Annotated[int, Query(ge=1, le=5000)]` | `1000` | no |

## Campos que publica

10 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/senales.py:417 |
| `count` | literal en app/rutas/senales.py:420 |
| `exchange` | literal en app/rutas/senales.py:418 |
| `limit` | literal en app/rutas/senales.py:419 |
| `since` | literal en app/rutas/senales.py:414 |
| `snapshots` | literal en app/rutas/senales.py:422 |
| `symbol` | literal en app/rutas/senales.py:413 |
| `truncated` | literal en app/rutas/senales.py:421 |
| `until` | literal en app/rutas/senales.py:415 |
| `ventana_maxima_h` | literal en app/rutas/senales.py:416 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `signal_execution_snapshot` — `sql/schema.sql:992`, 21 columnas
  - la llena `app.signal_execution.persist_signal_execution_snapshots` (INSERT) — `app/signal_execution.py:483`
- `signal_observation` — `sql/schema.sql:521`, 34 columnas
  - la llena `app.signal_ledger.persist_signal_observations` (INSERT) — `app/signal_ledger.py:371`

## Funciones que la componen

4 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:144`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:151`
- `app.rutas.comun.records` — `app/rutas/comun.py:36`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`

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
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:160` | una funcion de su cierre |
| 422 | exchange tiene que ser binance o bybit | `app/rutas/senales.py:370` | el propio handler |
| 422 | — | `app/rutas/senales.py:375` | el propio handler |
| 422 | since/until necesitan zona horaria explicita | `app/rutas/senales.py:377` | el propio handler |
| 422 | until tiene que ser posterior a since | `app/rutas/senales.py:379` | el propio handler |
| 422 | — | `app/rutas/senales.py:381` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K23-coste-de-ejecucion.sh:42`, `harness/checks/K43-control.bash:93`, `harness/checks/K43-foto-unica.sh:163` | `harness/checks/K96-la-auditoria-no-inventa.sh:4` |
| **herramientas** | `tools/dato_sintetico.py:44`, `tools/dato_sintetico.py:59` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:558` | — |
| **tests** | `tests/test_compara_rutas.py:54`, `tests/test_compara_rutas.py:108`, `tests/test_compara_rutas.py:154`, `tests/test_compara_rutas.py:162` _(+1)_ | `tests/test_signals_execution.py:1` |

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

**Declarada** en [`declarada/api-signals-execution.md`](../declarada/api-signals-execution.md) — pregunta del trader,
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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.senales.signals_execution` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-senales.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

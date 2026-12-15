# `GET /api/signals/execution`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `signals_execution` · `app/api.py:3004` (cuerpo hasta la 3078) · decorador en la linea 3003.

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
| `as_of` | literal en app/api.py:3072 |
| `count` | literal en app/api.py:3075 |
| `exchange` | literal en app/api.py:3073 |
| `limit` | literal en app/api.py:3074 |
| `since` | literal en app/api.py:3069 |
| `snapshots` | literal en app/api.py:3077 |
| `symbol` | literal en app/api.py:3068 |
| `truncated` | literal en app/api.py:3076 |
| `until` | literal en app/api.py:3070 |
| `ventana_maxima_h` | literal en app/api.py:3071 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `signal_execution_snapshot` — `sql/schema.sql:892`, 21 columnas
  - la llena `app.signal_execution.persist_signal_execution_snapshots` (INSERT) — `app/signal_execution.py:452`
- `signal_observation` — `sql/schema.sql:521`, 34 columnas
  - la llena `app.signal_ledger.persist_signal_observations` (INSERT) — `app/signal_ledger.py:371`

## Funciones que la componen

4 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.api._utc_iso` — `app/api.py:2651`
- `app.api.rechaza_parametros_desconocidos` — `app/api.py:2771`
- `app.api.records` — `app/api.py:274`
- `app.api.validate_symbol` — `app/api.py:261`

<details><summary>Llamadas que salen del arbol o no se resuelven (12)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `LEDGER_MAX_WINDOW.total_seconds`
- `Query`
- `app.state.pool.acquire`
- `conn.fetch`
- `datetime.fromisoformat`
- `datetime.now`
- `int`
- `isinstance`
- `json.loads`
- `len`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/api.py:263` | una funcion de su cierre |
| 422 | — | `app/api.py:2780` | una funcion de su cierre |
| 422 | exchange tiene que ser binance o bybit | `app/api.py:3025` | el propio handler |
| 422 | — | `app/api.py:3030` | el propio handler |
| 422 | since/until necesitan zona horaria explicita | `app/api.py:3032` | el propio handler |
| 422 | until tiene que ser posterior a since | `app/api.py:3034` | el propio handler |
| 422 | — | `app/api.py:3036` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K23-coste-de-ejecucion.sh:42`, `harness/checks/K43-control.bash:93`, `harness/checks/K43-foto-unica.sh:163` | `harness/checks/K96-la-auditoria-no-inventa.sh:4` |
| **herramientas** | `tools/dato_sintetico.py:44`, `tools/dato_sintetico.py:56` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:421` | — |
| **tests** | `tests/test_compara_rutas.py:53`, `tests/test_compara_rutas.py:105`, `tests/test_compara_rutas.py:150`, `tests/test_compara_rutas.py:158` | `tests/test_signals_execution.py:1` |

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
| `app.api.validate_symbol` | 66 | **0** | 0 | **66** | [impacto](../impacto/app-api.md) |
| `app.api.rechaza_parametros_desconocidos` | 33 | **0** | 0 | **33** | [impacto](../impacto/app-api.md) |
| `app.api._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-api.md) |
| `app.api.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-api.md) |
| `app.api.signals_execution` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-api.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

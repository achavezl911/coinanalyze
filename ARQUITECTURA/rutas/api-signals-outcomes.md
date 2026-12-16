# `GET /api/signals/outcomes`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `signals_outcomes` · `app/rutas/senales.py:263` (cuerpo hasta la 335) · decorador en la linea 262.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `since` | `str | None` | `None` | no |
| `until` | `str | None` | `None` | no |
| `horizon` | `Annotated[int | None, Query()]` | `None` | no |
| `limit` | `Annotated[int, Query(ge=1, le=5000)]` | `1000` | no |

## Campos que publica

8 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `count` | literal en app/rutas/senales.py:332 |
| `horizon` | literal en app/rutas/senales.py:330 |
| `limit` | literal en app/rutas/senales.py:331 |
| `outcomes` | literal en app/rutas/senales.py:334 |
| `since` | literal en app/rutas/senales.py:328 |
| `symbol` | literal en app/rutas/senales.py:327 |
| `truncated` | literal en app/rutas/senales.py:333 |
| `until` | literal en app/rutas/senales.py:329 |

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

## Funciones que la componen

4 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:140`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:147`
- `app.rutas.comun.records` — `app/rutas/comun.py:32`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Llamadas que salen del arbol o no se resuelven (11)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `LEDGER_MAX_WINDOW.total_seconds`
- `Query`
- `conn.fetch`
- `datetime.fromisoformat`
- `datetime.now`
- `int`
- `len`
- `list`
- `request.app.state.pool.acquire`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:28` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:156` | una funcion de su cierre |
| 422 | — | `app/rutas/senales.py:284` | el propio handler |
| 422 | — | `app/rutas/senales.py:292` | el propio handler |
| 422 | since/until necesitan zona horaria explicita | `app/rutas/senales.py:294` | el propio handler |
| 422 | until tiene que ser posterior a since | `app/rutas/senales.py:296` | el propio handler |
| 422 | — | `app/rutas/senales.py:298` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K22-resultado-por-horizonte.sh:29` | `harness/checks/K31-cubos.py:150` |
| **herramientas** | `tools/dato_sintetico.py:44`, `tools/dato_sintetico.py:58` | — |
| **tests** | `tests/test_compara_rutas.py:53`, `tests/test_compara_rutas.py:104`, `tests/test_compara_rutas.py:153`, `tests/test_compara_rutas.py:160` | `tests/test_dashboard_layout.py:241`, `tests/test_familia_demanda.py:129`, `tests/test_signals_outcomes.py:1` |

**No la llama el panel**, pero si 7 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **3** — pide ['since']: el operador elige el momento.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `since`
- `until`

## Capa DECLARADA

**Declarada** en [`declarada/api-signals-outcomes.md`](../declarada/api-signals-outcomes.md) — pregunta del trader,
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
| `app.rutas.senales.signals_outcomes` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-senales.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

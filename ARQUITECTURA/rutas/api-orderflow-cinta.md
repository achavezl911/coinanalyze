# `GET /api/orderflow/cinta`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `orderflow_cinta` · `app/rutas/orderflow.py:66` (cuerpo hasta la 77) · decorador en la linea 65.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `venues` | `str | None` | `None` | no |
| `min_usd` | `str | None` | `None` | no |
| `minutos` | `Annotated[int, Query(ge=1, le=2880)]` | `60` | no |
| `limit` | `Annotated[int, Query(ge=1, le=1000)]` | `200` | no |

## Campos que publica

1 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/comun.py:181 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **respuesta, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

_ninguna consulta SQL literal en el cierre de esta ruta._

## Funciones que la componen

4 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._orderflow` — `app/rutas/comun.py:170`

<details><summary>Alcanzables de forma indirecta (3)</summary>

- `app.config.activo_pedido` — `app/config.py:154`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:146`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:153`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:162` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:180` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K112-banco.py:146`, `harness/checks/K113-raton.py:417`, `harness/checks/K113-raton.py:454`, `harness/checks/K113-raton.py:1014` _(+1)_ | `harness/checks/K111-banco.py:255`, `harness/checks/K113-raton.py:415` |
| **tests** | `tests/js/terminal_escalera.test.js:38`, `tests/js/terminal_escalera.test.js:133`, `tests/js/terminal_escalera.test.js:248`, `tests/test_k113_carrera_del_vivo.py:35` _(+2)_ | — |

**No la llama el panel**, pero si 11 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['limit']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-orderflow-cinta.md`.

Que pregunta del trader contesta, a que familia de ventana pertenece y que
promete NO se derivan del codigo: se escriben a mano. Mientras no esten, esta
ruta esta descrita pero **no declarada**, y K88 la cuenta.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.config.activo_pedido` | 24 | **0** | 0 | **24** | [impacto](../impacto/app-config.md) |
| `app.rutas.comun._orderflow` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.orderflow.orderflow_cinta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-orderflow.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

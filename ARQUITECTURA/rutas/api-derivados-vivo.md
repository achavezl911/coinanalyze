# `GET /api/derivados/vivo`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `derivados_vivo` · `app/derivados_lectura.py:43` (cuerpo hasta la 52) · decorador en la linea 42.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

6 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `symbol` | literal en app/derivados_lectura.py:52 |
| `venues` | literal en app/derivados_lectura.py:52 |
| `venues.edad_s` | literal en app/derivados_lectura.py:38 |
| `venues.estado` | literal en app/derivados_lectura.py:38 |
| `venues.venue` | literal en app/derivados_lectura.py:38 |
| `viejo_s` | literal en app/derivados_lectura.py:52 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `derivados_vivo` — `sql/schema.sql:3612`, 10 columnas
  - la llena `app.derivados.escribe` (INSERT) — `app/derivados.py:643`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`

## Funciones que la componen

3 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.config.activo_pedido` — `app/config.py:154`
- `app.derivados_lectura.venue` — `app/derivados_lectura.py:35`

<details><summary>Alcanzables de forma indirecta (1)</summary>

- `app.derivados_lectura._texto` — `app/derivados_lectura.py:27`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (7)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `conn.fetch`
- `list`
- `request.app.state.pool.acquire`
- `set`
- `sorted`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/derivados_lectura.py:46` | el propio handler |
| 422 | — | `app/derivados_lectura.py:49` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | — | `harness/checks/K20-cincoxx.sh:65`, `harness/checks/K20-rellena.py:99` |
| **herramientas** | `tools/compara_rutas.py:113`, `tools/dato_sintetico.py:91` | — |
| **tests** | `tests/test_compara_rutas.py:59`, `tests/test_derivados_vivo.py:322`, `tests/test_derivados_vivo.py:330`, `tests/test_derivados_vivo.py:335` _(+1)_ | `tests/test_k20_barrido.py:8` |

**No la llama el panel**, pero si 7 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-derivados-vivo.md`.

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
| `app.config.activo_pedido` | 24 | **0** | 0 | **24** | [impacto](../impacto/app-config.md) |
| `app.derivados_lectura._texto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-derivados_lectura.md) |
| `app.derivados_lectura.derivados_vivo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-derivados_lectura.md) |
| `app.derivados_lectura.venue` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-derivados_lectura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

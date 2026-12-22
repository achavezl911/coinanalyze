# `GET /api/registro`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `registro_de_operaciones` · `app/rutas/registro.py:18` (cuerpo hasta la 27) · decorador en la linea 17.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str | None` | `None` | no |
| `limite` | `Annotated[int, Query(ge=1, le=500)]` | `100` | no |

## Campos que publica

7 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `aviso` | literal en app/registro/analitica.py:117 |
| `clase` | literal en app/registro/analitica.py:116 |
| `fuente` | literal en app/registro/analitica.py:115 |
| `hora` | literal en app/registro/analitica.py:115 |
| `n` | literal en app/registro/analitica.py:115 |
| `operaciones` | literal en app/registro/analitica.py:118 |
| `total` | literal en app/registro/analitica.py:116 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `bot_evaluacion` — `sql/schema.sql:3968`, 9 columnas
  - la llena `app.bot.servicio.Bot.evalua` (INSERT) — `app/bot/servicio.py:1302`
  - la llena `app.bot.servicio.Bot.cierre` (INSERT) — `app/bot/servicio.py:1360`
  - la llena `app.bot.servicio.Bot.correccion` (INSERT) — `app/bot/servicio.py:1413`
- `operacion_cierre` — `sql/schema.sql:4283`, 12 columnas
  - la llena `app.registro.escritor.Registro._cierre` (INSERT) — `app/registro/escritor.py:48`
- `operacion_contexto` — `sql/schema.sql:4272`, 7 columnas
  - la llena `app.registro.escritor.Registro._contexto` (INSERT) — `app/registro/escritor.py:45`

## Funciones que la componen

9 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.registro.analitica.registro` — `app/registro/analitica.py:113`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Alcanzables de forma indirecta (6)</summary>

- `app.registro.analitica._cifra` — `app/registro/analitica.py:77`
- `app.registro.analitica._coma` — `app/registro/analitica.py:73`
- `app.registro.analitica._excursion` — `app/registro/analitica.py:88`
- `app.registro.analitica._json` — `app/registro/analitica.py:69`
- `app.registro.analitica._operacion` — `app/registro/analitica.py:97`
- `app.registro.contexto.iso` — `app/registro/contexto.py:125`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `conn.fetchval`
- `next`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | `tests/test_rutas_mercado.py:57`, `tests/test_t51_rutas.py:21` | `tests/test_duenos_tabla_2_r1.py:143`, `tests/test_t51_rutas.py:1` |

**No la llama el panel**, pero si 2 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['limite', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-registro.md`.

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
| `app.rutas.comun.validate_symbol` | 69 | **0** | 0 | **69** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 36 | **0** | 0 | **36** | [impacto](../impacto/app-rutas-comun.md) |
| `app.registro.analitica._cifra` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._json` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.contexto.iso` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-registro-contexto.md) |
| `app.registro.analitica._coma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._excursion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._operacion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.registro` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.rutas.registro.registro_de_operaciones` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-registro.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

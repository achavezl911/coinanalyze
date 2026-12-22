# `GET /api/registro/analitica`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `registro_analitica` · `app/rutas/registro.py:31` (cuerpo hasta la 37) · decorador en la linea 30.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `corte` | `str` | `'tendencia'` | no |

## Campos que publica

20 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `celdas` | literal en app/registro/analitica.py:221 |
| `clase` | literal en app/registro/analitica.py:218 |
| `contexto_tardio` | literal en app/registro/analitica.py:220 |
| `control` | literal en app/registro/analitica.py:222 |
| `control.fuente` | literal en app/registro/analitica.py:222 |
| `control.regla` | literal en app/registro/analitica.py:223 |
| `corte` | literal en app/registro/analitica.py:216 |
| `cortes` | literal en app/registro/analitica.py:216 |
| `faltan_para_30` | literal en app/registro/analitica.py:218 |
| `fuente` | literal en app/registro/analitica.py:217 |
| `fuera` | literal en app/registro/analitica.py:219 |
| `fuera.por_estado` | literal en app/registro/analitica.py:219 |
| `fuera.sin_cierre` | literal en app/registro/analitica.py:219 |
| `fuera.sin_cifra` | literal en app/registro/analitica.py:219 |
| `fuera.sin_dato` | literal en app/registro/analitica.py:219 |
| `hora` | literal en app/registro/analitica.py:216 |
| `n` | literal en app/registro/analitica.py:218 |
| `por_celda_para_25_pb` | literal en app/registro/analitica.py:224 |
| `texto` | literal en app/registro/analitica.py:225 |
| `total` | literal en app/registro/analitica.py:218 |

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

11 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.registro.analitica.analitica` — `app/registro/analitica.py:190`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (9)</summary>

- `app.registro.analitica._celda` — `app/registro/analitica.py:161`
- `app.registro.analitica._cifra` — `app/registro/analitica.py:77`
- `app.registro.analitica._clase` — `app/registro/analitica.py:145`
- `app.registro.analitica._control` — `app/registro/analitica.py:151`
- `app.registro.analitica._json` — `app/registro/analitica.py:69`
- `app.registro.analitica._media` — `app/registro/analitica.py:121`
- `app.registro.analitica.intervalo` — `app/registro/analitica.py:125`
- `app.registro.analitica.por_celda` — `app/registro/analitica.py:138`
- `app.registro.contexto.iso` — `app/registro/contexto.py:125`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `conn.fetchval`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | — | `app/rutas/registro.py:35` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | `tests/test_rutas_mercado.py:57`, `tests/test_t51_rutas.py:21` | `tests/test_t51_rutas.py:1` |

**No la llama el panel**, pero si 2 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['corte']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-registro-analitica.md`.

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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 36 | **0** | 0 | **36** | [impacto](../impacto/app-rutas-comun.md) |
| `app.registro.analitica._cifra` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._json` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.contexto.iso` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-registro-contexto.md) |
| `app.registro.analitica._celda` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._clase` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._control` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._media` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.analitica` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.intervalo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.por_celda` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.rutas.registro.registro_analitica` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-registro.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

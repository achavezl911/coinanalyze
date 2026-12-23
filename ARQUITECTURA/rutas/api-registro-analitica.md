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

25 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `celdas` | literal en app/registro/analitica.py:352 |
| `clase` | literal en app/registro/analitica.py:348 |
| `contexto_tardio` | literal en app/registro/analitica.py:351 |
| `control` | literal en app/registro/analitica.py:353 |
| `control.fuente` | literal en app/registro/analitica.py:353 |
| `control.regla` | literal en app/registro/analitica.py:354 |
| `corte` | literal en app/registro/analitica.py:346 |
| `cortes` | literal en app/registro/analitica.py:346 |
| `faltan_para_30` | literal en app/registro/analitica.py:348 |
| `fuente` | literal en app/registro/analitica.py:347 |
| `fuera` | literal en app/registro/analitica.py:350 |
| `fuera.apertura_no_vista` | literal en app/registro/analitica.py:350 |
| `fuera.por_estado` | literal en app/registro/analitica.py:350 |
| `fuera.sin_cierre` | literal en app/registro/analitica.py:350 |
| `fuera.sin_cifra` | literal en app/registro/analitica.py:350 |
| `fuera.sin_dato` | literal en app/registro/analitica.py:350 |
| `hora` | literal en app/registro/analitica.py:346 |
| `n` | literal en app/registro/analitica.py:348 |
| `por_celda_para_25_pb` | literal en app/registro/analitica.py:355 |
| `sin_apuntar_por_viejas` | literal en app/registro/analitica.py:349 |
| `sin_apuntar_por_viejas.n` | literal en app/registro/analitica.py:198 |
| `sin_apuntar_por_viejas.texto` | literal en app/registro/analitica.py:198 |
| `texto` | literal en app/registro/analitica.py:356 |
| `total` | literal en app/registro/analitica.py:348 |
| `versiones` | literal en app/registro/analitica.py:349 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `bot_evaluacion` — `sql/schema.sql:3968`, 9 columnas
  - la llena `app.bot.servicio.Bot.evalua` (INSERT) — `app/bot/servicio.py:1302`
  - la llena `app.bot.servicio.Bot.cierre` (INSERT) — `app/bot/servicio.py:1360`
  - la llena `app.bot.servicio.Bot.correccion` (INSERT) — `app/bot/servicio.py:1413`
- `operacion_cierre` — `sql/schema.sql:4287`, 12 columnas
  - la llena `app.registro.escritor.Registro._cierre` (INSERT) — `app/registro/escritor.py:58`
- `operacion_contexto` — `sql/schema.sql:4273`, 9 columnas
  - la llena `app.registro.escritor.Registro._contexto` (INSERT) — `app/registro/escritor.py:55`

## Funciones que la componen

16 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.registro.analitica.analitica` — `app/registro/analitica.py:314`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (14)</summary>

- `app.registro.analitica._celda` — `app/registro/analitica.py:285`
- `app.registro.analitica._cifra` — `app/registro/analitica.py:120`
- `app.registro.analitica._clase` — `app/registro/analitica.py:242`
- `app.registro.analitica._control` — `app/registro/analitica.py:248`
- `app.registro.analitica._de_celda` — `app/registro/analitica.py:273`
- `app.registro.analitica._json` — `app/registro/analitica.py:112`
- `app.registro.analitica._media` — `app/registro/analitica.py:218`
- `app.registro.analitica._por_sigma` — `app/registro/analitica.py:258`
- `app.registro.analitica._viejas` — `app/registro/analitica.py:196`
- `app.registro.analitica.intervalo` — `app/registro/analitica.py:222`
- `app.registro.analitica.por_celda` — `app/registro/analitica.py:235`
- `app.registro.contexto.iso` — `app/registro/contexto.py:133`
- `app.registro.contexto.lee` — `app/registro/contexto.py:429`
- `app.registro.contexto.sin_dato` — `app/registro/contexto.py:160`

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
| **tests** | `tests/test_rutas_mercado.py:57`, `tests/test_t51_rutas.py:21`, `tests/test_t51r_lectura.py:93`, `tests/test_t51r_lectura.py:110` _(+2)_ | `tests/test_t51_rutas.py:1` |

**No la llama el panel**, pero si 6 linea(s) de codigo fuera de el.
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
| `app.registro.analitica._viejas` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.contexto.iso` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-registro-contexto.md) |
| `app.registro.contexto.lee` | 1 | **0** | 2 ↑ | **1** | [impacto](../impacto/app-registro-contexto.md) |
| `app.registro.contexto.sin_dato` | 1 | **0** | 2 ↑ | **1** | [impacto](../impacto/app-registro-contexto.md) |
| `app.registro.analitica._celda` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._clase` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._control` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._de_celda` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._media` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._por_sigma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.analitica` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.intervalo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.por_celda` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.rutas.registro.registro_analitica` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-registro.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

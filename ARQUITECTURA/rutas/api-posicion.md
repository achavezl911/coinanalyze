# `GET /api/posicion`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `posicion_abierta` · `app/rutas/operacion.py:300` (cuerpo hasta la 303) · decorador en la linea 299.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |

## Campos que publica

5 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `edad_s` | literal en app/posicion.py:221 |
| `estado` | literal en app/posicion.py:221 |
| `leida` | literal en app/posicion.py:221 |
| `motivo` | literal en app/posicion.py:221 |
| `posiciones` | literal en app/posicion.py:221 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el valor devuelto es un BinOp, que no se analiza estaticamente

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `bot_estado` — `sql/schema.sql:3824`, 3 columnas
  - la llena `app.datos.bot.latido` (INSERT) — `app/datos/bot.py:23`
  - la llena `app.datos.bot.estado_vigia` (INSERT) — `app/datos/bot.py:36`
- `funding_rate` — `sql/schema.sql:247`, 7 columnas
  - la llena `app.datos.funding_rate.upsert` (INSERT) — `app/datos/funding_rate.py:16`
  - la llena `app.datos.funding_rate.retencion` (DELETE) — `app/datos/funding_rate.py:26`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`

## Funciones que la componen

13 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.posicion.posicion` — `app/posicion.py:193`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:153`

<details><summary>Alcanzables de forma indirecta (11)</summary>

- `app.posicion._de_ms` — `app/posicion.py:88`
- `app.posicion._fecha` — `app/posicion.py:55`
- `app.posicion._iso` — `app/posicion.py:51`
- `app.posicion._ms` — `app/posicion.py:84`
- `app.posicion._num` — `app/posicion.py:65`
- `app.posicion.agregado` — `app/posicion.py:69`
- `app.posicion.excursion` — `app/posicion.py:123`
- `app.posicion.funding` — `app/posicion.py:162`
- `app.posicion.liquidaciones` — `app/posicion.py:74`
- `app.posicion.tramos` — `app/posicion.py:92`
- `app.posicion.vigente` — `app/posicion.py:118`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:162` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **herramientas** | `tools/dato_sintetico.py:92` | `tools/dato_sintetico.py:670` |
| **tests** | `tests/test_bot1_posicion.py:135`, `tests/test_compara_rutas.py:59`, `tests/test_posicion.py:27`, `tests/test_rutas_mercado.py:54` | `tests/test_bot1_posicion.py:1`, `tests/test_ojo5_09.py:1`, `tests/test_posicion.py:1`, `tests/test_rutas_operacion.py:4` |

**No la llama el panel**, pero si 5 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `edad_s`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-posicion.md`.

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
| `app.posicion._de_ms` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion._fecha` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion._iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion._ms` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion._num` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.agregado` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.excursion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.funding` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.liquidaciones` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.posicion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.tramos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.posicion.vigente` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-posicion.md) |
| `app.rutas.operacion.posicion_abierta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-operacion.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

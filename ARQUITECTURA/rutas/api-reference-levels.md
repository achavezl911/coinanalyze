# `GET /api/reference-levels`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `reference_levels_endpoint` · `app/rutas/estructura.py:395` (cuerpo hasta la 398) · decorador en la linea 394.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

22 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `current_day` | literal en app/scalp_logic.py:3271 |
| `current_day.duracion_min` | literal en app/scalp_logic.py:3273 |
| `current_day.en_curso` | literal en app/scalp_logic.py:3273 |
| `current_day.high` | literal en app/scalp_logic.py:3271 |
| `current_day.low` | literal en app/scalp_logic.py:3271 |
| `current_day.open` | literal en app/scalp_logic.py:3271 |
| `current_day.velas` | literal en app/scalp_logic.py:3272 |
| `current_day.velas_posibles` | literal en app/scalp_logic.py:3272 |
| `note` | literal en app/scalp_logic.py:3285 |
| `opens` | literal en app/scalp_logic.py:3274 |
| `opens.daily` | literal en app/scalp_logic.py:3275 |
| `opens.monthly` | literal en app/scalp_logic.py:3277 |
| `opens.weekly` | literal en app/scalp_logic.py:3276 |
| `previous_day` | literal en app/scalp_logic.py:3269 |
| `previous_day.close` | literal en app/scalp_logic.py:3269 |
| `previous_day.en_curso` | literal en app/scalp_logic.py:3270 |
| `previous_day.high` | literal en app/scalp_logic.py:3269 |
| `previous_day.low` | literal en app/scalp_logic.py:3269 |
| `previous_day.velas` | literal en app/scalp_logic.py:3270 |
| `previous_day.velas_posibles` | literal en app/scalp_logic.py:3270 |
| `sessions_today_utc` | literal en app/scalp_logic.py:3279 |
| `symbol` | literal en app/scalp_logic.py:3268 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`

## Funciones que la componen

5 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.reference_levels` — `app/scalp_logic.py:3201`

<details><summary>Alcanzables de forma indirecta (3)</summary>

- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`
- `app.sesiones_plaza.de_hoy` — `app/sesiones_plaza.py:24`
- `app.sesiones_plaza.en_utc` — `app/sesiones_plaza.py:18`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **panel** | — | `static/js/09-ejecucion-y-calidad.js:262` |
| **tests** | — | `tests/test_cab1_sesiones.py:1` |

**Nadie la llama.** Sus 2 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `current_day`
- `previous_day`

## Capa DECLARADA

**Declarada** en [`declarada/api-reference-levels.md`](../declarada/api-reference-levels.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.reference_levels` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-scalp_logic.md) |
| `app.sesiones_plaza.de_hoy` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-sesiones_plaza.md) |
| `app.sesiones_plaza.en_utc` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-sesiones_plaza.md) |
| `app.rutas.estructura.reference_levels_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

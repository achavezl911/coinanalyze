# `GET /api/market-memory`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `market_memory_endpoint` · `app/rutas/estructura.py:430` (cuerpo hasta la 433) · decorador en la linea 429.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

13 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `analog_summary` | literal en app/interpretation.py:681 |
| `analogs` | literal en app/interpretation.py:680 |
| `available` | literal en app/interpretation.py:664 |
| `coverage` | literal en app/interpretation.py:665 |
| `current` | literal en app/interpretation.py:673 |
| `historical_tilt` | literal en app/interpretation.py:672 |
| `method` | literal en app/interpretation.py:688 |
| `phase` | literal en app/interpretation.py:671 |
| `reason` | literal en app/interpretation.py:585 |
| `sessions` | literal en app/interpretation.py:584 |
| `source` | literal en app/interpretation.py:689 |
| `symbol` | literal en app/scalp_logic.py:1735 |
| `warning` | literal en app/interpretation.py:690 |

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

12 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.market_memory` — `app/scalp_logic.py:1719`

<details><summary>Alcanzables de forma indirecta (10)</summary>

- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.interpretation._memory_absent` — `app/interpretation.py:546`
- `app.interpretation._memory_days` — `app/interpretation.py:498`
- `app.interpretation._memory_features` — `app/interpretation.py:509`
- `app.interpretation._memory_reason` — `app/interpretation.py:562`
- `app.interpretation._session_days` — `app/interpretation.py:695`
- `app.interpretation.market_memory_read` — `app/interpretation.py:573`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`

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
| **checks** | `harness/checks/K76-la-ventana-que-pides.sh:161` | — |

**No la llama el panel**, pero si 1 linea(s) de codigo fuera de el.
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

**Declarada** en [`declarada/api-market-memory.md`](../declarada/api-market-memory.md) — pregunta del trader,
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
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.optional_finite` | 25 | **0** | 9 ↑ | **25** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.cobertura_suficiente` | 22 | **0** | 9 ↑ | **22** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._session_days` | 6 | **0** | 3 ↑ | **6** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._memory_absent` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._memory_days` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._memory_features` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._memory_reason` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.market_memory_read` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.scalp_logic.market_memory` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.estructura.market_memory_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

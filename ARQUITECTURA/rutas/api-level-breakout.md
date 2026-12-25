# `GET /api/level/breakout`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `level_breakout_endpoint` · `app/rutas/estructura.py:343` (cuerpo hasta la 356) · decorador en la linea 342.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `level` | `Annotated[float, Query(gt=0)]` | — | si |
| `direction` | `str` | `'up'` | no |

## Campos que publica

1 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | asignado en app/rutas/estructura.py:275 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- devuelve la variable 'payload', cuyo contenido no se resuelve estaticamente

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

17 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.estructura.sella_respuesta` — `app/rutas/estructura.py:263`
- `app.scalp_logic.level_breakout` — `app/scalp_logic.py:1692`

<details><summary>Alcanzables de forma indirecta (14)</summary>

- `app.breakout._atr` — `app/breakout.py:67`
- `app.breakout._by_time` — `app/breakout.py:61`
- `app.breakout._confirmation_checks` — `app/breakout.py:350`
- `app.breakout._delta_usd` — `app/breakout.py:86`
- `app.breakout._rate` — `app/breakout.py:203`
- `app.breakout.attempt_features` — `app/breakout.py:164`
- `app.breakout.breakout_read` — `app/breakout.py:231`
- `app.breakout.build_corpus` — `app/breakout.py:188`
- `app.breakout.classify_outcome` — `app/breakout.py:134`
- `app.breakout.find_attempts` — `app/breakout.py:99`
- `app.breakout.wilson_ci` — `app/breakout.py:49`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:146`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `Query`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | direction must be 'up' or 'down' | `app/rutas/estructura.py:352` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K31-eslabon5.sh:66`, `harness/checks/K43-foto-unica.sh:162`, `harness/checks/K43-foto-unica.sh:456` | `harness/checks/K43-foto-unica.sh:106` |
| **herramientas** | `tools/dato_sintetico.py:76` | `tools/dato_sintetico.py:36` |
| **panel** | `static/js/10-contexto-y-estructura.js:877` | — |
| **tests** | `tests/test_compara_rutas.py:57`, `tests/test_compara_rutas.py:143`, `tests/test_compara_rutas.py:158`, `tests/test_compara_rutas.py:651` | `tests/test_l39_breakout_por_tiempo.py:1`, `tests/test_slcr_breakout.py:1` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['direction', 'level', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**Declarada** en [`declarada/api-level-breakout.md`](../declarada/api-level-breakout.md) — pregunta del trader,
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
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.rutas.estructura.sella_respuesta` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.breakout._atr` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout._by_time` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout._confirmation_checks` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout._delta_usd` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout._rate` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout.attempt_features` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout.breakout_read` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout.build_corpus` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout.classify_outcome` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout.find_attempts` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.breakout.wilson_ci` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-breakout.md) |
| `app.rutas.estructura.level_breakout_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.scalp_logic.level_breakout` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-scalp_logic.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

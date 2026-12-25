# `GET /api/volume-profile`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `volume_profile_endpoint` · `app/rutas/estructura.py:219` (cuerpo hasta la 222) · decorador en la linea 218.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

18 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:3601 |
| `available` | literal en app/scalp_logic.py:3602 |
| `note` | literal en app/scalp_logic.py:3614 |
| `session` | literal en app/scalp_logic.py:3604 |
| `session.hvn` | literal en app/medidas_precio.py:179 |
| `session.lvn` | literal en app/medidas_precio.py:180 |
| `session.poc` | literal en app/medidas_precio.py:176 |
| `session.vah` | literal en app/medidas_precio.py:177 |
| `session.val` | literal en app/medidas_precio.py:178 |
| `symbol` | literal en app/scalp_logic.py:3600 |
| `vwap` | literal en app/scalp_logic.py:3605 |
| `vwap.bands` | literal en app/scalp_logic.py:3609 |
| `vwap.distinct_from` | literal en app/scalp_logic.py:3612 |
| `vwap.market` | literal en app/scalp_logic.py:3610 |
| `vwap.session_convention` | literal en app/scalp_logic.py:3611 |
| `vwap.utc_day` | literal en app/scalp_logic.py:3606 |
| `vwap.weekly` | literal en app/scalp_logic.py:3607 |
| `vwap.weekly_coverage` | literal en app/scalp_logic.py:3608 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **dia, que no se resuelve en el arbol: sus campos no se pueden derivar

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
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3558`

<details><summary>Alcanzables de forma indirecta (10)</summary>

- `app.llegada.minutos` — `app/llegada.py:46`
- `app.llegada.tope_minutos` — `app/llegada.py:41`
- `app.llegada.ultima_escrita` — `app/llegada.py:24`
- `app.medidas_precio.perfil` — `app/medidas_precio.py:158`
- `app.medidas_precio.value_area` — `app/medidas_precio.py:135`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2367`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2373`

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
| **tests** | `tests/js/mesa_f12a.test.js:153` | — |

**No la llama el panel**, pero si 1 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `vwap.distinct_from`
- `vwap.utc_day`

## Capa DECLARADA

**Declarada** en [`declarada/api-volume-profile.md`](../declarada/api-volume-profile.md) — pregunta del trader,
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
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.llegada.minutos` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-llegada.md) |
| `app.llegada.tope_minutos` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-llegada.md) |
| `app.llegada.ultima_escrita` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-llegada.md) |
| `app.medidas_precio.value_area` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.perfil` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-medidas_precio.md) |
| `app.scalp_logic.volume_profile` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.estructura.volume_profile_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

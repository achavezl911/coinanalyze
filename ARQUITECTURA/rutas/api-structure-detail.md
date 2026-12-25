# `GET /api/structure-detail`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `structure_detail_endpoint` · `app/rutas/estructura.py:416` (cuerpo hasta la 419) · decorador en la linea 415.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

7 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:2258 |
| `canonical_for` | literal en app/scalp_logic.py:2286 |
| `closed_bar_rule` | literal en app/scalp_logic.py:2269 |
| `distinct_from` | literal en app/scalp_logic.py:2277 |
| `horizons` | literal en app/scalp_logic.py:2259 |
| `state_method` | literal en app/scalp_logic.py:2263 |
| `symbol` | literal en app/scalp_logic.py:2257 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1288`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:399`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:602`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:641`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `r`

## Funciones que la componen

20 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2209`

<details><summary>Alcanzables de forma indirecta (18)</summary>

- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
- `app.direccion.cierre_de_la_ultima` — `app/direccion.py:73`
- `app.direccion.esta_rota` — `app/direccion.py:78`
- `app.direccion.quita_la_cruzada` — `app/direccion.py:84`
- `app.direccion.reparto_por_ancla` — `app/direccion.py:62`
- `app.giros._de_un_lado` — `app/giros.py:23`
- `app.giros.giros` — `app/giros.py:36`
- `app.metrics.current_nyse_start` — `app/metrics.py:66`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2204`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2367`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1283`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2162`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1354`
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
| **checks** | `harness/checks/K43-foto-unica.sh:155`, `harness/checks/K43-foto-unica.sh:218` | `harness/checks/K31-eslabon5.sh:29` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:359`, `static/js/07-decision-y-ciclos.js:501` | — |
| **tests** | `tests/js/mesa_f12a.test.js:161` | — |

**La llama el panel: es superficie de producto.**

**Pero NO con una peticion propia:** su dato llega dentro de `/api/ai/context`,
en la clave que `K43` le declara en su tabla `PAREJAS`. Al depurar eso importa:
**no busques una peticion suya en el log de nginx**, no la hay -la del sobre las
trae todas-, y su instante es el `generated_at` del sobre y no uno propio.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `distinct_from`

## Capa DECLARADA

**Declarada** en [`declarada/api-structure-detail.md`](../declarada/api-structure-detail.md) — pregunta del trader,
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
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 52 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.direccion.barras_de_sesiones` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-direccion.md) |
| `app.giros._de_un_lado` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-giros.md) |
| `app.giros.giros` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-giros.md) |
| `app.scalp_logic._estructura_de_barras` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._structure_from_swings` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.structure_detail` | 8 | **0** | 3 ↑ | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.direccion.cierre_de_la_ultima` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-direccion.md) |
| `app.direccion.esta_rota` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-direccion.md) |
| `app.direccion.quita_la_cruzada` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-direccion.md) |
| `app.direccion.reparto_por_ancla` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-direccion.md) |
| `app.scalp_logic.bars_incomplete_inside` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.estructura.structure_detail_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

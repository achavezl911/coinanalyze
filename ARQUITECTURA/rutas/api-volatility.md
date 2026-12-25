# `GET /api/volatility`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `volatility_endpoint` · `app/rutas/contexto.py:327` (cuerpo hasta la 330) · decorador en la linea 326.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

9 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `atr` | literal en app/scalp_logic.py:3186 |
| `compression_score` | literal en app/scalp_logic.py:3189 |
| `daily_range_percentile_1y` | literal en app/scalp_logic.py:3188 |
| `note` | literal en app/scalp_logic.py:3192 |
| `null_reasons` | literal en app/scalp_logic.py:3191 |
| `null_reasons.compression` | asignado en app/scalp_logic.py:3154 |
| `range_expansion` | literal en app/scalp_logic.py:3190 |
| `realized_vol_annualized_pct` | literal en app/scalp_logic.py:3187 |
| `symbol` | literal en app/scalp_logic.py:3185 |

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
- `app.scalp_logic.volatility_context` — `app/scalp_logic.py:3128`

<details><summary>Alcanzables de forma indirecta (18)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.medidas_precio._entera` — `app/medidas_precio.py:53`
- `app.medidas_precio._inicio` — `app/medidas_precio.py:47`
- `app.medidas_precio._media` — `app/medidas_precio.py:71`
- `app.medidas_precio._numero` — `app/medidas_precio.py:40`
- `app.medidas_precio.atr` — `app/medidas_precio.py:77`
- `app.medidas_precio.compresion` — `app/medidas_precio.py:81`
- `app.medidas_precio.falta_vol` — `app/medidas_precio.py:105`
- `app.medidas_precio.rangos_verdaderos` — `app/medidas_precio.py:58`
- `app.medidas_precio.vol_realizada` — `app/medidas_precio.py:90`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1841`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1278`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:987`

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
| **checks** | — | `harness/checks/K88-control.bash:177`, `harness/checks/K88-control.bash:489`, `harness/checks/K88-control.bash:510` |
| **tests** | `tests/test_rutas_marcadas.py:139` | — |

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

**Declarada** en [`declarada/api-volatility.md`](../declarada/api-volatility.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.optional_finite` | 23 | **0** | 9 ↑ | **23** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.cobertura_suficiente` | 20 | **0** | 9 ↑ | **20** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps.align_down` | 17 | **0** | 0 | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.medidas_precio._entera` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio._inicio` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio._media` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio._numero` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.atr` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.rangos_verdaderos` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.scalp_logic._pct_rank` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-scalp_logic.md) |
| `app.medidas_precio.compresion` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.falta_vol` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.vol_realizada` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-medidas_precio.md) |
| `app.scalp_logic.volatility_context` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.contexto.volatility_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

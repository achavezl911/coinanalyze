# `GET /api/divergences`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `divergences_endpoint` · `app/rutas/estructura.py:423` (cuerpo hasta la 426) · decorador en la linea 422.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

15 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `available` | literal en app/scalp_logic.py:2126 |
| `distinct_from` | literal en app/scalp_logic.py:2152 |
| `divergence_method` | literal en app/scalp_logic.py:2148 |
| `intraday` | literal en app/scalp_logic.py:2132 |
| `intraday.available` | literal en app/scalp_logic.py:2017 |
| `intraday.omitted` | literal en app/scalp_logic.py:2017 |
| `intraday.windows` | literal en app/scalp_logic.py:2017 |
| `note` | literal en app/scalp_logic.py:2133 |
| `sessions` | literal en app/scalp_logic.py:2127 |
| `summary` | literal en app/scalp_logic.py:2129 |
| `sustained_windows_evaluated` | literal en app/scalp_logic.py:2131 |
| `symbol` | literal en app/scalp_logic.py:2125 |
| `window_label_note` | literal en app/scalp_logic.py:2144 |
| `windows` | literal en app/scalp_logic.py:2128 |
| `windows_confirming` | literal en app/scalp_logic.py:2130 |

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
- `spot_trades_agg` — `sql/schema.sql:299`, 15 columnas
  - la llena `app.datos.spot_trades_agg.repone_cortos_de_60` (UPDATE) — `app/datos/spot_trades_agg.py:109`
  - la llena `app.datos.spot_trades_agg.da_por_enteros` (UPDATE) — `app/datos/spot_trades_agg.py:123`
  - la llena `app.datos.spot_trades_agg.devuelve` (DELETE) — `app/datos/spot_trades_agg.py:130`
  - la llena `app.datos.spot_trades_agg.devuelve` (INSERT) — `app/datos/spot_trades_agg.py:132`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:135`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:22`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:86`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`

## Funciones que la componen

10 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.divergence_scan` — `app/scalp_logic.py:2004`

<details><summary>Alcanzables de forma indirecta (8)</summary>

- `app.divergencias._ventana` — `app/divergencias.py:70`
- `app.divergencias.intraday_divergences` — `app/divergencias.py:135`
- `app.divergencias.return_stdev_pct` — `app/divergencias.py:60`
- `app.divergencias.slope_pct` — `app/divergencias.py:43`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1014`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`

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
| **checks** | `harness/checks/K43-foto-unica.sh:151`, `harness/checks/K43-foto-unica.sh:208` | — |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:578` | — |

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

- `distinct_from`
- `window_label_note`

## Capa DECLARADA

**Declarada** en [`declarada/api-divergences.md`](../declarada/api-divergences.md) — pregunta del trader,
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
| `app.metrics.cobertura_suficiente` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._complete_tail_values` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.divergencias._ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-divergencias.md) |
| `app.divergencias.intraday_divergences` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-divergencias.md) |
| `app.divergencias.return_stdev_pct` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-divergencias.md) |
| `app.divergencias.slope_pct` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-divergencias.md) |
| `app.scalp_logic.divergence_scan` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.estructura.divergences_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

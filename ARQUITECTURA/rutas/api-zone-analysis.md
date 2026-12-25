# `GET /api/zone/analysis`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `zone_analysis_endpoint` · `app/rutas/estructura.py:280` (cuerpo hasta la 304) · decorador en la linea 279.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `low` | `Annotated[float, Query(gt=0)]` | — | si |
| `high` | `Annotated[float, Query(gt=0)]` | — | si |
| `days` | `Annotated[int, Query(ge=7, le=365)]` | `365` | no |
| `desde` | `str | None` | `None` | no |
| `hasta` | `str | None` | `None` | no |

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

## Funciones que la componen

23 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.declara_ventana` — `app/rutas/comun.py:408`
- `app.rutas.comun.fin_servido` — `app/rutas/comun.py:398`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.comun.ventana_pedida` — `app/rutas/comun.py:365`
- `app.rutas.estructura.sella_respuesta` — `app/rutas/estructura.py:263`
- `app.scalp_logic.zone_analysis` — `app/scalp_logic.py:1430`

<details><summary>Alcanzables de forma indirecta (17)</summary>

- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.metrics.current_nyse_start` — `app/metrics.py:66`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas_sql` — `app/oi_monedas.py:63`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:146`
- `app.scalp_logic._mediana_sql` — `app/scalp_logic.py:1424`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:987`
- `app.zones._atr_pct` — `app/zones.py:105`
- `app.zones._clamp` — `app/zones.py:101`
- `app.zones._effort_result` — `app/zones.py:129`
- `app.zones._narrative` — `app/zones.py:421`
- `app.zones._oi_behaviour` — `app/zones.py:209`
- `app.zones._percentile` — `app/zones.py:122`
- `app.zones._rejection` — `app/zones.py:195`
- `app.zones.zone_character_read` — `app/zones.py:221`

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
| 422 | hace falta «desde» | `app/rutas/comun.py:382` | una funcion de su cierre |
| 422 | «hasta» sin «desde» no acota nada | `app/rutas/comun.py:385` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:390` | una funcion de su cierre |
| 422 | desde/hasta necesitan zona horaria explicita | `app/rutas/comun.py:392` | una funcion de su cierre |
| 422 | hasta tiene que ser posterior a desde | `app/rutas/comun.py:394` | una funcion de su cierre |
| 422 | low must be below high | `app/rutas/estructura.py:296` | el propio handler |
| 422 | zone spans more than 3x; narrow it | `app/rutas/estructura.py:298` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K31-eslabon5.sh:66`, `harness/checks/K43-control.bash:138`, `harness/checks/K43-foto-unica.sh:162`, `harness/checks/K43-foto-unica.sh:458` | `harness/checks/K43-foto-unica.sh:106` |
| **panel** | `static/js/10-contexto-y-estructura.js:320` | — |
| **tests** | — | `tests/test_l35_fin_de_ventana.py:4`, `tests/test_p0_data_integrity.py:118` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['days']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**Declarada** en [`declarada/api-zone-analysis.md`](../declarada/api-zone-analysis.md) — pregunta del trader,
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
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.oi_monedas.monedas_sql` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-oi_monedas.md) |
| `app.rutas.comun.ventana_pedida` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.declara_ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.fin_servido` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.estructura.sella_respuesta` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.rutas.estructura.zone_analysis_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.scalp_logic._mediana_sql` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.zone_analysis` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-scalp_logic.md) |
| `app.zones._atr_pct` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones._clamp` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones._effort_result` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones._narrative` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones._oi_behaviour` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones._percentile` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones._rejection` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |
| `app.zones.zone_character_read` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-zones.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

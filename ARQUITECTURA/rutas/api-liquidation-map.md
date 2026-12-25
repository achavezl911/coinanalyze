# `GET /api/liquidation-map`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `liquidation_map_endpoint` · `app/rutas/contexto.py:299` (cuerpo hasta la 302) · decorador en la linea 298.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

20 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:3534 |
| `atr_1h` | literal en app/scalp_logic.py:3533 |
| `available` | literal en app/scalp_logic.py:3529 |
| `bucket_size` | literal en app/scalp_logic.py:3538 |
| `buckets_total` | literal en app/scalp_logic.py:3543 |
| `cumulative_within_band` | literal en app/scalp_logic.py:3551 |
| `current_price` | literal en app/scalp_logic.py:3531 |
| `current_price_ts` | literal en app/scalp_logic.py:3532 |
| `feed_alive` | literal en app/scalp_logic.py:3547 |
| `feed_reason` | literal en app/scalp_logic.py:3549 |
| `feed_status` | literal en app/scalp_logic.py:3548 |
| `levels` | literal en app/scalp_logic.py:3550 |
| `levels_shown` | literal en app/scalp_logic.py:3544 |
| `note` | literal en app/scalp_logic.py:3552 |
| `symbol` | literal en app/scalp_logic.py:3528 |
| `type` | literal en app/scalp_logic.py:3530 |
| `window_end` | literal en app/scalp_logic.py:3536 |
| `window_minutes` | literal en app/scalp_logic.py:3537 |
| `window_notional` | literal en app/scalp_logic.py:3545 |
| `window_start` | literal en app/scalp_logic.py:3535 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`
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

28 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.liquidation_map` — `app/scalp_logic.py:3457`

<details><summary>Alcanzables de forma indirecta (26)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.edad._vela` — `app/edad.py:35`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.vela_actual` — `app/edad.py:22`
- `app.liq_escucha._lectura` — `app/liq_escucha.py:90`
- `app.liq_escucha._silencios` — `app/liq_escucha.py:29`
- `app.liq_escucha._tramos` — `app/liq_escucha.py:113`
- `app.liq_escucha._une` — `app/liq_escucha.py:78`
- `app.liq_escucha.motivo` — `app/liq_escucha.py:146`
- `app.liq_escucha.por_ventana` — `app/liq_escucha.py:139`
- `app.medidas_precio._entera` — `app/medidas_precio.py:53`
- `app.medidas_precio._inicio` — `app/medidas_precio.py:47`
- `app.medidas_precio._media` — `app/medidas_precio.py:71`
- `app.medidas_precio._numero` — `app/medidas_precio.py:40`
- `app.medidas_precio.atr` — `app/medidas_precio.py:77`
- `app.medidas_precio.rangos_verdaderos` — `app/medidas_precio.py:58`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.scalp_logic._as_utc_datetime` — `app/scalp_logic.py:609`
- `app.scalp_logic._liquidation_feed_quality_status` — `app/scalp_logic.py:3836`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1283`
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
| **checks** | `harness/checks/K42-mapa-liquidaciones-cuadra.sh:43`, `harness/checks/K42-mapa-liquidaciones-cuadra.sh:44`, `harness/checks/K43-foto-unica.sh:166`, `harness/checks/K43-foto-unica.sh:224` | `harness/checks/K42-mapa-liquidaciones-cuadra.sh:8`, `harness/checks/K43-foto-unica.sh:81`, `harness/checks/K80-la-matriz-cambia-de-universo.sh:31` |
| **panel** | — | `static/js/10-contexto-y-estructura.js:502` |
| **panel-html** | — | `static/index.html:245` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:453` | — |
| **tests** | `tests/js/mesa_f12a.test.js:146` | `tests/test_liquidation_map_ventana.py:1` |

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
- `current_price_ts`
- `window_end`
- `window_minutes`
- `window_notional`
- `window_start`

## Capa DECLARADA

**Declarada** en [`declarada/api-liquidation-map.md`](../declarada/api-liquidation-map.md) — pregunta del trader,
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
| `app.data_gaps._validated_window` | 17 | **0** | 37 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.cobertura_suficiente` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.edad.es_actual` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-edad.md) |
| `app.edad._vela` | 13 | **0** | 0 | **13** | [impacto](../impacto/app-edad.md) |
| `app.data_gaps.declared_gap_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic._as_utc_datetime` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.medidas_precio._entera` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio._inicio` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio._media` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio._numero` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.atr` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.rangos_verdaderos` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-medidas_precio.md) |
| `app.edad.vela_actual` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-edad.md) |
| `app.liq_escucha._lectura` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._silencios` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._tramos` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._une` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha.por_ventana` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-liq_escucha.md) |
| _… y 4 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

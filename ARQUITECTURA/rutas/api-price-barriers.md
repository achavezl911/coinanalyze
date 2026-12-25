# `GET /api/price-barriers`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `price_barriers_endpoint` · `app/rutas/estructura.py:257` (cuerpo hasta la 260) · decorador en la linea 256.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

15 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `active_zone` | literal en app/interpretation.py:1454 |
| `available` | literal en app/interpretation.py:1451 |
| `current_price` | literal en app/interpretation.py:1452 |
| `decision` | literal en app/interpretation.py:1453 |
| `intraday_source_interval` | literal en app/scalp_logic.py:1418 |
| `live_pressure` | literal en app/interpretation.py:1457 |
| `long_case` | literal en app/interpretation.py:1478 |
| `method` | literal en app/interpretation.py:1492 |
| `nearest_resistance` | literal en app/interpretation.py:1456 |
| `nearest_support` | literal en app/interpretation.py:1455 |
| `reason` | literal en app/interpretation.py:1338 |
| `short_case` | literal en app/interpretation.py:1485 |
| `symbol` | literal en app/scalp_logic.py:1417 |
| `warning` | literal en app/interpretation.py:1514 |
| `warnings` | literal en app/interpretation.py:1505 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1238`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:372`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:555`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:594`
- `futures_trades_agg` — `sql/schema.sql:374`, 11 columnas
  - la llena `app.scalp_collector.cleanup_expired_rows` (DELETE) — `app/scalp_collector.py:1849`
  - la llena `app.scalp_collector._write_combined_minute` (INSERT) — `app/scalp_collector.py:838`
  - la llena `app.scalp_collector._write_enteros` (INSERT) — `app/scalp_collector.py:867`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:116`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:252`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:262`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:290`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:291`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:918`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:982`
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

- `baseline`
- `r`
- `recent`
- `tramo`

## Funciones que la componen

17 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:28`
- `app.scalp_logic.price_barriers` — `app/scalp_logic.py:1357`

<details><summary>Alcanzables de forma indirecta (15)</summary>

- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:184`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:217`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.vela_actual` — `app/edad.py:22`
- `app.interpretation._barrier_candidates` — `app/interpretation.py:1128`
- `app.interpretation._barrier_zones` — `app/interpretation.py:1223`
- `app.interpretation._por_rechazo` — `app/interpretation.py:1321`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.price_barrier_read` — `app/interpretation.py:1328`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:56`
- `app.metrics.optional_finite` — `app/metrics.py:102`
- `app.metrics.segundos_cubiertos_sql` — `app/metrics.py:47`
- `app.presion.presion_viva` — `app/presion.py:34`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1280`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:989`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:33` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

**NINGUN rastro**, ni llamada ni mencion, en `static/app.js`, `static/index.html`,
`harness/checks`, `tests`, `tools` ni `README.md`.

No prueba que este muerta -puede llamarla algo fuera del repo, o una IA por su
nombre-, pero es la forma exacta del patron que en esta casa se ha repetido nueve
veces. **Merece una mirada, no una conclusion.**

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

**Declarada** en [`declarada/api-price-barriers.md`](../declarada/api-price-barriers.md) — pregunta del trader,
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
| `app.metrics.optional_finite` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.cobertura_suficiente` | 23 | **0** | 9 ↑ | **23** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.edad.es_actual` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-edad.md) |
| `app.edad.vela_actual` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-edad.md) |
| `app.metrics.segundos_cubiertos_sql` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation._barrier_candidates` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._barrier_zones` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._por_rechazo` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.price_barrier_read` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-interpretation.md) |
| `app.presion.presion_viva` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-presion.md) |
| `app.scalp_logic.price_barriers` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.estructura.price_barriers_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

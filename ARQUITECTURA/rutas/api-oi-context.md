# `GET /api/oi-context`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `oi_context_endpoint` · `app/rutas/contexto.py:320` (cuerpo hasta la 323) · decorador en la linea 319.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

17 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `available` | literal en app/scalp_logic.py:3102 |
| `by_venue` | literal en app/scalp_logic.py:3114 |
| `by_venue.binance_oi_usd` | literal en app/scalp_logic.py:3115 |
| `by_venue.bybit_oi_usd` | literal en app/scalp_logic.py:3116 |
| `by_venue.bybit_share_of_two_venues_pct` | literal en app/scalp_logic.py:3119 |
| `by_venue.note` | literal en app/scalp_logic.py:3120 |
| `by_venue.two_venue_total_usd` | literal en app/scalp_logic.py:3118 |
| `coverage` | literal en app/scalp_logic.py:3111 |
| `freshness` | literal en app/scalp_logic.py:3109 |
| `oi_latest_ts` | literal en app/scalp_logic.py:3107 |
| `oi_total_usd` | literal en app/scalp_logic.py:3103 |
| `percentile_1y` | literal en app/scalp_logic.py:3112 |
| `price_latest_ts` | literal en app/scalp_logic.py:3108 |
| `quadrant_note` | literal en app/scalp_logic.py:3124 |
| `symbol` | literal en app/scalp_logic.py:3101 |
| `windows` | literal en app/scalp_logic.py:3110 |
| `zscore_1y` | literal en app/scalp_logic.py:3113 |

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
- `oi_bybit` — `sql/schema.sql:198`, 7 columnas
  - la llena `app.datos.oi_bybit.upsert` (INSERT) — `app/datos/oi_bybit.py:16`
  - la llena `app.datos.oi_bybit.repone` (INSERT) — `app/datos/oi_bybit.py:27`
  - la llena `app.datos.oi_bybit.quita` (DELETE) — `app/datos/oi_bybit.py:35`
  - la llena `app.datos.oi_bybit.retencion` (DELETE) — `app/datos/oi_bybit.py:43`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`

## Funciones que la componen

17 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.oi_context` — `app/scalp_logic.py:2993`

<details><summary>Alcanzables de forma indirecta (15)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.medidas_precio.cuadrante_oi` — `app/medidas_precio.py:128`
- `app.medidas_precio.signo_publicado` — `app/medidas_precio.py:122`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.scalp_logic._buckets_observados` — `app/scalp_logic.py:2962`
- `app.scalp_logic._oi_coverage` — `app/scalp_logic.py:2974`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1841`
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
| **checks** | `harness/checks/K03-hueco-declarado.sh:47`, `harness/checks/K38-referencia-por-tiempo.sh:33`, `harness/checks/K38-referencia-por-tiempo.sh:34` | `harness/checks/K03-hueco-declarado.sh:30`, `harness/checks/K38-referencia-por-tiempo.sh:7`, `harness/checks/K43-control.bash:246` |
| **tests** | `tests/js/mesa_f12a.test.js:165` | `tests/js/oi_reparto_sin_dato.test.js:30`, `tests/test_l6oc_oi_context_edad.py:1`, `tests/test_mot1_oi_precio.py:1`, `tests/test_oi_context_referencia.py:1` |

**No la llama el panel**, pero si 4 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `oi_latest_ts`
- `price_latest_ts`

## Capa DECLARADA

**Declarada** en [`declarada/api-oi-context.md`](../declarada/api-oi-context.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps._validated_window` | 17 | **0** | 37 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.align_down` | 17 | **0** | 0 | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.oi_monedas.precio_de_barra_sql` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic._pct_rank` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-scalp_logic.md) |
| `app.medidas_precio.cuadrante_oi` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-medidas_precio.md) |
| `app.medidas_precio.signo_publicado` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-medidas_precio.md) |
| `app.scalp_logic._buckets_observados` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._oi_coverage` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.oi_context` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.contexto.oi_context_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

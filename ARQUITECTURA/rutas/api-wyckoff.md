# `GET /api/wyckoff`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `wyckoff_endpoint` · `app/rutas/estructura.py:360` (cuerpo hasta la 364) · decorador en la linea 359.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

10 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `available` | literal en app/wyckoff.py:498 |
| `bias` | literal en app/wyckoff.py:500 |
| `chart_bars` | literal en app/wyckoff.py:522 |
| `current` | literal en app/wyckoff.py:503 |
| `events` | literal en app/wyckoff.py:502 |
| `method` | literal en app/wyckoff.py:523 |
| `phase` | literal en app/wyckoff.py:501 |
| `range` | literal en app/wyckoff.py:499 |
| `symbol` | literal en app/scalp_logic.py:1689 |
| `trade_map` | literal en app/wyckoff.py:508 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- por **wyckoff_auto_read: el objeto se expande con **expresion, que no se resuelve en el arbol: sus campos no se pueden derivar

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

## Funciones que la componen

27 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.wyckoff_context` — `app/scalp_logic.py:1667`

<details><summary>Alcanzables de forma indirecta (25)</summary>

- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.wyckoff._atr_abs` — `app/wyckoff.py:189`
- `app.wyckoff._bar_date` — `app/wyckoff.py:48`
- `app.wyckoff._bias_read` — `app/wyckoff.py:272`
- `app.wyckoff._candidate_rank` — `app/wyckoff.py:89`
- `app.wyckoff._clamp` — `app/wyckoff.py:31`
- `app.wyckoff._clean_bars` — `app/wyckoff.py:60`
- `app.wyckoff._events` — `app/wyckoff.py:203`
- `app.wyckoff._phase` — `app/wyckoff.py:411`
- `app.wyckoff._quantile` — `app/wyckoff.py:35`
- `app.wyckoff._range_bounds` — `app/wyckoff.py:72`
- `app.wyckoff._session_date` — `app/wyckoff.py:260`
- `app.wyckoff._signed_balance` — `app/wyckoff.py:184`
- `app.wyckoff.detect_latest_range` — `app/wyckoff.py:105`
- `app.wyckoff.wyckoff_auto_read` — `app/wyckoff.py:464`
- `app.zones._atr_abs` — `app/zones.py:546`
- `app.zones._edge_episodes` — `app/zones.py:526`
- `app.zones._ols_slope` — `app/zones.py:498`
- `app.zones._precio` — `app/zones.py:562`
- `app.zones._rotations` — `app/zones.py:510`
- `app.zones.range_validate_read` — `app/zones.py:569`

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
| **checks** | `harness/checks/K43-control.bash:187`, `harness/checks/K43-foto-unica.sh:159`, `harness/checks/K43-foto-unica.sh:223`, `harness/checks/K44-control.bash:259` _(+9)_ | `harness/checks/K44-control.bash:256`, `harness/checks/K44-control.bash:586` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:360`, `static/js/07-decision-y-ciclos.js:500` | — |
| **tests** | `tests/js/mesa_f12a.test.js:170`, `tests/test_wyckoff.py:112` | `tests/test_l40_wyckoff_dos_bordes.py:1`, `tests/test_wyc1_aviso_wyckoff.py:4` |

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

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**Declarada** en [`declarada/api-wyckoff.md`](../declarada/api-wyckoff.md) — pregunta del trader,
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
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.zones._atr_abs` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-zones.md) |
| `app.zones._edge_episodes` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-zones.md) |
| `app.zones._ols_slope` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-zones.md) |
| `app.zones._precio` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-zones.md) |
| `app.zones._rotations` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-zones.md) |
| `app.zones.range_validate_read` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-zones.md) |
| `app.scalp_logic.wyckoff_context` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.wyckoff._atr_abs` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._bar_date` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._bias_read` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._candidate_rank` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._clamp` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._clean_bars` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._events` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._phase` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._quantile` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._range_bounds` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._session_date` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| `app.wyckoff._signed_balance` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-wyckoff.md) |
| _… y 3 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

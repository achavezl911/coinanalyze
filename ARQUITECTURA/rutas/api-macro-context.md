# `GET /api/macro-context`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `macro_context_endpoint` · `app/rutas/contexto.py:348` (cuerpo hasta la 351) · decorador en la linea 347.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

7 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:2046 |
| `conditional_note` | literal en app/scalp_logic.py:2051 |
| `metrics` | literal en app/scalp_logic.py:2049 |
| `session_date` | literal en app/scalp_logic.py:2048 |
| `sessions` | literal en app/scalp_logic.py:2047 |
| `symbol` | literal en app/scalp_logic.py:2045 |
| `tension` | literal en app/scalp_logic.py:2050 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1178`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:371`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:554`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:593`

## Funciones que la componen

14 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:2000`

<details><summary>Alcanzables de forma indirecta (12)</summary>

- `app.metrics.current_nyse_start` — `app/metrics.py:64`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_sesion` — `app/oi_monedas.py:51`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1960`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2638`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1950`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1922`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1931`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:982`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2644`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:152`, `harness/checks/K43-foto-unica.sh:211` | — |
| **herramientas** | `tools/dato_sintetico.py:63` | — |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:490`, `static/js/07-decision-y-ciclos.js:569` | — |
| **tests** | `tests/test_compara_rutas.py:55`, `tests/test_compara_rutas.py:126`, `tests/test_compara_rutas.py:164` | — |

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
- `session_date`

## Capa DECLARADA

**Declarada** en [`declarada/api-macro-context.md`](../declarada/api-macro-context.md) — pregunta del trader,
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
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic._pct_rank` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_de_sesion` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic.macro_context` | 5 | **0** | 3 ↑ | **5** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._conditional_outcome` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._forward_returns` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._regime` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.contexto.macro_context_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

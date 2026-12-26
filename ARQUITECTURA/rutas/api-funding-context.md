# `GET /api/funding-context`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `funding_context_endpoint` · `app/rutas/contexto.py:292` (cuerpo hasta la 295) · decorador en la linea 291.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

12 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `annualized_pct` | literal en app/scalp_logic.py:3447 |
| `coverage` | literal en app/scalp_logic.py:3449 |
| `current_pct` | literal en app/scalp_logic.py:3440 |
| `current_ts` | literal en app/scalp_logic.py:3441 |
| `divergence_pred_minus_current` | literal en app/scalp_logic.py:3444 |
| `history_avg_pct` | literal en app/scalp_logic.py:3448 |
| `next_funding_time_utc` | literal en app/scalp_logic.py:3450 |
| `note` | literal en app/scalp_logic.py:3452 |
| `predicted_pct` | literal en app/scalp_logic.py:3442 |
| `predicted_ts` | literal en app/scalp_logic.py:3443 |
| `regime` | literal en app/scalp_logic.py:3451 |
| `symbol` | literal en app/scalp_logic.py:3439 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `funding_rate` — `sql/schema.sql:247`, 7 columnas
  - la llena `app.datos.funding_rate.upsert` (INSERT) — `app/datos/funding_rate.py:16`
  - la llena `app.datos.funding_rate.retencion` (DELETE) — `app/datos/funding_rate.py:26`
- `predicted_funding_rate` — `sql/schema.sql:261`, 7 columnas
  - la llena `app.datos.predicted_funding_rate.upsert` (INSERT) — `app/datos/predicted_funding_rate.py:16`
  - la llena `app.datos.predicted_funding_rate.retencion` (DELETE) — `app/datos/predicted_funding_rate.py:26`

## Funciones que la componen

14 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.funding_context` — `app/scalp_logic.py:3397`

<details><summary>Alcanzables de forma indirecta (12)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.direccion.lectura_funding` — `app/direccion.py:153`
- `app.edad._tasa` — `app/edad.py:64`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.funding_actual` — `app/edad.py:52`
- `app.edad.funding_previsto` — `app/edad.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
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
| **checks** | `harness/checks/K03-hueco-declarado.sh:47`, `harness/checks/K43-foto-unica.sh:152`, `harness/checks/K43-foto-unica.sh:210` | `harness/checks/K03-hueco-declarado.sh:29` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:529` | — |
| **tests** | `tests/test_funding_una_sola_escala.py:89` | `tests/test_funding_una_sola_escala.py:12` |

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

- `current_ts`
- `next_funding_time_utc`
- `predicted_ts`

## Capa DECLARADA

**Declarada** en [`declarada/api-funding-context.md`](../declarada/api-funding-context.md) — pregunta del trader,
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
| `app.data_gaps._validated_window` | 17 | **0** | 37 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 17 | **0** | 0 | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.edad.es_actual` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-edad.md) |
| `app.direccion.lectura_funding` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-direccion.md) |
| `app.edad._tasa` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-edad.md) |
| `app.edad.funding_actual` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-edad.md) |
| `app.edad.funding_previsto` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-edad.md) |
| `app.scalp_logic.funding_context` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.contexto.funding_context_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

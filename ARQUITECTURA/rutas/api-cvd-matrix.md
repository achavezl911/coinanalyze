# `GET /api/cvd-matrix`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cvd_matrix_endpoint` · `app/rutas/contexto.py:330` (cuerpo hasta la 334) · decorador en la linea 329.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

18 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:3213 |
| `symbol` | literal en app/scalp_logic.py:3212 |
| `window_meta` | literal en app/scalp_logic.py:3215 |
| `window_meta.acceleration_measured` | literal en app/scalp_logic.py:3220 |
| `window_meta.as_of` | literal en app/scalp_logic.py:3216 |
| `window_meta.as_of_semantics` | literal en app/scalp_logic.py:3229 |
| `window_meta.definition` | literal en app/scalp_logic.py:3223 |
| `window_meta.freshness_rule` | literal en app/scalp_logic.py:3227 |
| `window_meta.futures_agg_retention_hours` | literal en app/scalp_logic.py:3226 |
| `window_meta.futures_realtime_retention_hours` | literal en app/scalp_logic.py:3225 |
| `window_meta.independent_confirmations` | literal en app/scalp_logic.py:3219 |
| `window_meta.null_reasons` | literal en app/scalp_logic.py:3228 |
| `window_meta.reset_timezone` | literal en app/scalp_logic.py:3221 |
| `window_meta.sources` | literal en app/scalp_logic.py:3224 |
| `window_meta.venues` | literal en app/scalp_logic.py:3222 |
| `window_meta.window_type` | literal en app/scalp_logic.py:3217 |
| `window_meta.windows_are_nested` | literal en app/scalp_logic.py:3218 |
| `windows` | literal en app/scalp_logic.py:3214 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `data_gap` — `sql/schema.sql:1501`, 22 columnas
  - la llena `app.data_gaps.close_partitioned_gap` (UPDATE) — `app/data_gaps.py:1109`
  - la llena `app.data_gaps._mark_unrecoverable` (UPDATE) — `app/data_gaps.py:1260`
  - la llena `app.data_gaps._record_recovery_failure` (UPDATE) — `app/data_gaps.py:1279`
  - la llena `app.data_gaps.recover_gap` (UPDATE) — `app/data_gaps.py:1334`
  - la llena `app.data_gaps.record_data_gap` (INSERT) — `app/data_gaps.py:337`
  - la llena `app.data_gaps.reconcile_cadence_coverage` (UPDATE) — `app/data_gaps.py:599`
  - la llena `app.data_gaps.reconcile_cadence_coverage` (UPDATE) — `app/data_gaps.py:678`
  - la llena `app.data_gaps.reconcile_cadence_coverage` (UPDATE) — `app/data_gaps.py:702`
  - la llena `app.data_gaps.archive_beyond_source_horizon` (UPDATE) — `app/data_gaps.py:779`
  - la llena `app.data_gaps.archive_beyond_source_horizon` (UPDATE) — `app/data_gaps.py:779`
  - la llena `app.data_gaps.archive_source_response_absence` (UPDATE) — `app/data_gaps.py:877`
  - la llena `app.data_gaps.archive_source_response_absence` (UPDATE) — `app/data_gaps.py:877`
  - la llena `app.derivados.declara_parada_anterior` (UPDATE) — `app/derivados.py:312`
  - la llena `app.derivados.escribe` (UPDATE) — `app/derivados.py:312`
  - la llena `app.libro.declara_hueco` (UPDATE) — `app/libro.py:802`
  - la llena `app.orderflow.declara_hueco` (UPDATE) — `app/orderflow.py:766`
  - la llena `app.scalp_collector.declare_liquidation_silence` (UPDATE) — `app/scalp_collector.py:516`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `agg_cov`
- `agg_span`
- `c0.agg_hi`
- `choice`
- `choice1`
- `edges`
- `exchanges`
- `parts`
- `requested`
- `required`
- `rt_span`
- `ts`

## Funciones que la componen

20 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:25`
- `app.scalp_logic.cvd_matrix` — `app/scalp_logic.py:3010`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`

<details><summary>Alcanzables de forma indirecta (17)</summary>

- `app.config.get_settings` — `app/config.py:342`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:123`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:44`
- `app.metrics.optional_finite` — `app/metrics.py:82`
- `app.scalp_logic._cvd_src` — `app/scalp_logic.py:2951`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2624`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2609`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2617`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2654`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4461`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4431`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4443`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:925`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2932`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2871`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2861`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:27` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K83-la-ventana-pide-la-fuente-que-no-tiene-el-dato.sh:170`, `harness/checks/K83-la-ventana-pide-la-fuente-que-no-tiene-el-dato.sh:171` | `harness/checks/K84-dos-matrices-una-cifra.sh:5` |

**No la llama el panel**, pero si 2 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `window_meta`
- `window_meta.acceleration_measured`
- `window_meta.as_of`
- `window_meta.as_of_semantics`
- `window_meta.definition`
- `window_meta.freshness_rule`
- `window_meta.futures_agg_retention_hours`
- `window_meta.futures_realtime_retention_hours`
- `window_meta.independent_confirmations`
- `window_meta.null_reasons`
- `window_meta.reset_timezone`
- `window_meta.sources`
- `window_meta.venues`
- `window_meta.window_type`
- `window_meta.windows_are_nested`

## Capa DECLARADA

**Declarada** en [`declarada/api-cvd-matrix.md`](../declarada/api-cvd-matrix.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 66 | **0** | 0 | **66** | [impacto](../impacto/app-rutas-comun.md) |
| `app.config.get_settings` | 3 | **0** | 53 ↑ | **3** | [impacto](../impacto/app-config.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 24 | **0** | 12 ↑ | **24** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._explicit_as_of` | 25 | **0** | 0 | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._flow_coverage_reason` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_and_baseline` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_threshold_seconds` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_too_large` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.spot_flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_imbalance` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_rate` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.futures_flow_windows` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.spot_con_guarda` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._cvd_src` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.cvd_matrix` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.contexto.cvd_matrix_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

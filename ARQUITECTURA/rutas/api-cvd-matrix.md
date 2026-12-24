# `GET /api/cvd-matrix`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cvd_matrix_endpoint` · `app/rutas/contexto.py:340` (cuerpo hasta la 344) · decorador en la linea 339.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

18 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:3211 |
| `symbol` | literal en app/scalp_logic.py:3210 |
| `window_meta` | literal en app/scalp_logic.py:3213 |
| `window_meta.acceleration_measured` | literal en app/scalp_logic.py:3218 |
| `window_meta.as_of` | literal en app/scalp_logic.py:3214 |
| `window_meta.as_of_semantics` | literal en app/scalp_logic.py:3227 |
| `window_meta.definition` | literal en app/scalp_logic.py:3221 |
| `window_meta.freshness_rule` | literal en app/scalp_logic.py:3225 |
| `window_meta.futures_agg_retention_hours` | literal en app/scalp_logic.py:3224 |
| `window_meta.futures_realtime_retention_hours` | literal en app/scalp_logic.py:3223 |
| `window_meta.independent_confirmations` | literal en app/scalp_logic.py:3217 |
| `window_meta.null_reasons` | literal en app/scalp_logic.py:3226 |
| `window_meta.reset_timezone` | literal en app/scalp_logic.py:3219 |
| `window_meta.sources` | literal en app/scalp_logic.py:3222 |
| `window_meta.venues` | literal en app/scalp_logic.py:3220 |
| `window_meta.window_type` | literal en app/scalp_logic.py:3215 |
| `window_meta.windows_are_nested` | literal en app/scalp_logic.py:3216 |
| `windows` | literal en app/scalp_logic.py:3212 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `data_gap` — `sql/schema.sql:1623`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:115`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:133`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:141`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:148`
  - la llena `app.datos.data_gap.apunta_intento_fichero` (UPDATE) — `app/datos/data_gap.py:159`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:168`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:194`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:223`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:245`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:253`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:264`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:274`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:283`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:293`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:304`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:350`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:350`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:383`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:383`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:452`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:464`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:482`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:496`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:503`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:541`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:549`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:556`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:566`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:573`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:583`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:592`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:593`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:614`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `agg_cov`
- `agg_span`
- `c0.agg_hi`
- `cerrado`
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

22 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.scalp_logic.cvd_matrix` — `app/scalp_logic.py:3008`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`

<details><summary>Alcanzables de forma indirecta (19)</summary>

- `app.config.get_settings` — `app/config.py:456`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:55`
- `app.metrics.optional_finite` — `app/metrics.py:101`
- `app.scalp_logic._cvd_src` — `app/scalp_logic.py:2957`
- `app.scalp_logic._evento_hasta` — `app/scalp_logic.py:4464`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2624`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2609`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2617`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2661`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4470`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4434`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4446`
- `app.scalp_logic._ultimo_cubo` — `app/scalp_logic.py:2654`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:929`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2946`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2887`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2867`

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
| **checks** | `harness/checks/K83-la-ventana-pide-la-fuente-que-no-tiene-el-dato.sh:221`, `harness/checks/K83-la-ventana-pide-la-fuente-que-no-tiene-el-dato.sh:222` | `harness/checks/K84-dos-matrices-una-cifra.sh:5` |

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
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.config.get_settings` | 3 | **0** | 54 ↑ | **3** | [impacto](../impacto/app-config.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._evento_hasta` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_coverage_reason` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_and_baseline` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_threshold_seconds` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_too_large` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._ultimo_cubo` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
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

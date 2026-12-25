# `GET /api/cvd-matrix`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cvd_matrix_endpoint` · `app/rutas/contexto.py:342` (cuerpo hasta la 346) · decorador en la linea 341.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

18 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:2914 |
| `symbol` | literal en app/scalp_logic.py:2913 |
| `window_meta` | literal en app/scalp_logic.py:2916 |
| `window_meta.acceleration_measured` | literal en app/scalp_logic.py:2921 |
| `window_meta.as_of` | literal en app/scalp_logic.py:2917 |
| `window_meta.as_of_semantics` | literal en app/scalp_logic.py:2930 |
| `window_meta.definition` | literal en app/scalp_logic.py:2924 |
| `window_meta.freshness_rule` | literal en app/scalp_logic.py:2928 |
| `window_meta.futures_agg_retention_hours` | literal en app/scalp_logic.py:2927 |
| `window_meta.futures_realtime_retention_hours` | literal en app/scalp_logic.py:2926 |
| `window_meta.independent_confirmations` | literal en app/scalp_logic.py:2920 |
| `window_meta.null_reasons` | literal en app/scalp_logic.py:2929 |
| `window_meta.reset_timezone` | literal en app/scalp_logic.py:2922 |
| `window_meta.sources` | literal en app/scalp_logic.py:2925 |
| `window_meta.venues` | literal en app/scalp_logic.py:2923 |
| `window_meta.window_type` | literal en app/scalp_logic.py:2918 |
| `window_meta.windows_are_nested` | literal en app/scalp_logic.py:2919 |
| `windows` | literal en app/scalp_logic.py:2915 |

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
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:170`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:203`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:232`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:254`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:262`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:273`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:283`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:292`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:302`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:313`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:461`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:473`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:491`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:505`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:512`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:550`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:558`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:565`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:575`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:582`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:592`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:601`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:602`
  - la llena `app.datos.data_gap.declara_libro_parado` (INSERT) — `app/datos/data_gap.py:626`
  - la llena `app.datos.data_gap.adjunta_prueba` (UPDATE) — `app/datos/data_gap.py:638`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:645`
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
- `filas`
- `h.ts`
- `minutos`
- `parts`
- `requested`
- `required`
- `rt_span`
- `ts`

## Funciones que la componen

28 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.cvd_matrix` — `app/scalp_logic.py:2748`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2370`

<details><summary>Alcanzables de forma indirecta (25)</summary>

- `app.config.get_settings` — `app/config.py:456`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.flujo_ventana._al_minuto` — `app/flujo_ventana.py:93`
- `app.flujo_ventana._cubos` — `app/flujo_ventana.py:234`
- `app.flujo_ventana._lee` — `app/flujo_ventana.py:277`
- `app.flujo_ventana._por_bolsa` — `app/flujo_ventana.py:392`
- `app.flujo_ventana._principios` — `app/flujo_ventana.py:326`
- `app.flujo_ventana.desde_minuto` — `app/flujo_ventana.py:266`
- `app.flujo_ventana.evento_hasta` — `app/flujo_ventana.py:58`
- `app.flujo_ventana.juzga` — `app/flujo_ventana.py:345`
- `app.flujo_ventana.suma` — `app/flujo_ventana.py:420`
- `app.flujo_ventana.ultimo_cubo` — `app/flujo_ventana.py:65`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.scalp_logic._cvd_src` — `app/scalp_logic.py:2697`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2364`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2397`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2382`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2390`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2430`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:989`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2686`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4041`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2661`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2641`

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
| `app.config.get_settings` | 3 | **0** | 60 ↑ | **3** | [impacto](../impacto/app-config.md) |
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.optional_finite` | 25 | **0** | 9 ↑ | **25** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.cobertura_suficiente` | 22 | **0** | 9 ↑ | **22** | [impacto](../impacto/app-metrics.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._principios` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.evento_hasta` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.suma` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.ultimo_cubo` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._flow_coverage_reason` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.spot_flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_imbalance` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_rate` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.futures_flow_windows` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.max_internal_gap` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-scalp_logic.md) |
| _… y 4 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

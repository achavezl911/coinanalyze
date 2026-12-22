# `GET /api/profile`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `trading_profile` · `app/rutas/estructura.py:244` (cuerpo hasta la 260) · decorador en la linea 243.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `profile` | `str` | `'intradia'` | no |

## Campos que publica

14 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/estructura.py:258 |
| `bias` | literal en app/scalp_logic.py:5046 |
| `confidence` | literal en app/scalp_logic.py:5048 |
| `contradictions` | literal en app/scalp_logic.py:5052 |
| `coverage_pct` | literal en app/scalp_logic.py:5049 |
| `invalidation` | literal en app/scalp_logic.py:5058 |
| `layers` | literal en app/scalp_logic.py:5050 |
| `missing_data` | literal en app/scalp_logic.py:5053 |
| `net_score` | literal en app/scalp_logic.py:5047 |
| `profile` | literal en app/scalp_logic.py:5044 |
| `profile_label` | literal en app/scalp_logic.py:5045 |
| `reference_only` | literal en app/scalp_logic.py:5051 |
| `symbol` | literal en app/rutas/estructura.py:257 |
| `weights_note` | literal en app/scalp_logic.py:5054 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:267`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:978`
- `data_gap` — `sql/schema.sql:1618`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:114`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:132`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:140`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:147`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:157`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:177`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:202`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:221`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:229`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:238`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:284`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:284`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:30`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:317`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:317`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:398`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:408`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:42`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:49`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:67`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:87`
- `metric_baseline` — `sql/schema.sql:1460`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1114`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:119`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:120`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:26`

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
- `r`
- `requested`
- `required`
- `rt_span`
- `source`
- `ts`

## Funciones que la componen

35 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4676`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4891`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2598`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6342`

<details><summary>Alcanzables de forma indirecta (30)</summary>

- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:112`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:45`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.metrics.optional_finite` — `app/metrics.py:83`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:994`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:965`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:975`
- `app.scalp_logic._evento_hasta` — `app/scalp_logic.py:4465`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2592`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4878`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2625`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2610`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2618`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2655`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4471`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4435`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4447`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4648`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:6327`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4568`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1248`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2385`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2371`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:925`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:147`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4812`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2941`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:171`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2882`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2862`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `as_of.isoformat`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/estructura.py:248` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | — | `harness/checks/K31-cubos.py:65`, `harness/checks/K43-foto-unica.sh:44`, `harness/checks/K43-foto-unica.sh:118`, `harness/checks/K43-foto-unica.sh:251` _(+2)_ |
| **panel** | — | `static/js/04-flujo-y-libro.js:111` |
| **tests** | `tests/test_v150_desk_snapshot.py:140` | `tests/test_pr22_cvd_semantics.py:746` |

**No la llama el panel**, pero si 1 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['profile', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**Declarada** en [`declarada/api-profile.md`](../declarada/api-profile.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 39 | **0** | 11 ↑ | **39** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._evento_hasta` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_coverage_reason` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_and_baseline` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_threshold_seconds` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._gap_too_large` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.spot_flow_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._contiguous_measured_suffix` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._oi_change_pct` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._realtime_flow` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._complete_tail_values` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._structure_from_swings` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._swings` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.flow_confirmation` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| _… y 11 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

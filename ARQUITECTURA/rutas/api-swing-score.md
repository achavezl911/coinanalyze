# `GET /api/swing-score`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `swing_score_endpoint` · `app/rutas/estructura.py:370` (cuerpo hasta la 373) · decorador en la linea 369.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

16 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:6650 |
| `as_of_semantics` | literal en app/scalp_logic.py:6651 |
| `bias` | literal en app/scalp_logic.py:6615 |
| `components` | literal en app/scalp_logic.py:6625 |
| `conflicts` | literal en app/scalp_logic.py:6624 |
| `conviction` | literal en app/scalp_logic.py:6617 |
| `evidence_coverage_pct` | literal en app/scalp_logic.py:6621 |
| `horizon` | literal en app/scalp_logic.py:6626 |
| `long_share_pct` | literal en app/scalp_logic.py:6618 |
| `measured_weight` | literal en app/scalp_logic.py:6622 |
| `neutral_share_pct` | literal en app/scalp_logic.py:6620 |
| `note` | literal en app/scalp_logic.py:6627 |
| `score` | literal en app/scalp_logic.py:6616 |
| `short_share_pct` | literal en app/scalp_logic.py:6619 |
| `symbol` | literal en app/scalp_logic.py:6649 |
| `total_weight` | literal en app/scalp_logic.py:6623 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:221`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:758`
- `data_gap` — `sql/schema.sql:1610`, 22 columnas
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:102`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:110`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:117`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:127`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:142`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:160`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:179`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:187`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:196`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:234`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:234`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:267`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:267`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:30`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:42`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:49`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:67`
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:84`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:114`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:115`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:98`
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

44 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.swing_score` — `app/scalp_logic.py:6635`

<details><summary>Alcanzables de forma indirecta (42)</summary>

- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:112`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:45`
- `app.metrics.current_nyse_start` — `app/metrics.py:53`
- `app.metrics.optional_finite` — `app/metrics.py:83`
- `app.scalp_logic._atr` — `app/scalp_logic.py:3230`
- `app.scalp_logic._beta` — `app/scalp_logic.py:3610`
- `app.scalp_logic._binned` — `app/scalp_logic.py:3624`
- `app.scalp_logic._classify_passive` — `app/scalp_logic.py:6149`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:940`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1873`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:950`
- `app.scalp_logic._dsr` — `app/scalp_logic.py:2400`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2565`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2598`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2628`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1863`
- `app.scalp_logic._gap_and_baseline` — `app/scalp_logic.py:4435`
- `app.scalp_logic._gap_threshold_seconds` — `app/scalp_logic.py:4405`
- `app.scalp_logic._gap_too_large` — `app/scalp_logic.py:4417`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4616`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1835`
- `app.scalp_logic._pearson` — `app/scalp_logic.py:3597`
- `app.scalp_logic._profile` — `app/scalp_logic.py:3866`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4532`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1844`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1208`
- `app.scalp_logic._returns` — `app/scalp_logic.py:3589`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2351`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2337`
- `app.scalp_logic._tr_series` — `app/scalp_logic.py:3219`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:900`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1277`
- `app.scalp_logic.compute_swing_score` — `app/scalp_logic.py:6484`
- `app.scalp_logic.cross_asset` — `app/scalp_logic.py:3645`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4784`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:1913`
- `app.scalp_logic.passive_flow` — `app/scalp_logic.py:6182`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2571`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2835`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2408`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6310`
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3903`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:156`, `harness/checks/K43-foto-unica.sh:219` | — |
| **herramientas** | — | `tools/dato_sintetico.py:46` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:216`, `static/js/07-decision-y-ciclos.js:356` | — |
| **tests** | `tests/test_compara_rutas.py:55`, `tests/test_compara_rutas.py:130`, `tests/test_compara_rutas.py:155` | — |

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
- `as_of_semantics`

## Capa DECLARADA

**Declarada** en [`declarada/api-swing-score.md`](../declarada/api-swing-score.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 67 | **0** | 0 | **67** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.swing_score` | 2 | **0** | 50 ↑ | **2** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.current_nyse_start` | 16 | **0** | 15 ↑ | **16** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.cobertura_suficiente` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.optional_finite` | 12 | **0** | 9 ↑ | **12** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic._resample_highs_lows` | 15 | **0** | 0 | **15** | [impacto](../impacto/app-scalp_logic.md) |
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
| `app.scalp_logic._atr` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._tr_series` | 9 | **0** | 0 | **9** | [impacto](../impacto/app-scalp_logic.md) |
| _… y 20 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

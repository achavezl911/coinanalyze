# `GET /api/swing-score`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `swing_score_endpoint` · `app/rutas/estructura.py:402` (cuerpo hasta la 405) · decorador en la linea 401.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

16 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/scalp_logic.py:6434 |
| `as_of_semantics` | literal en app/scalp_logic.py:6435 |
| `bias` | literal en app/scalp_logic.py:6398 |
| `components` | literal en app/scalp_logic.py:6408 |
| `conflicts` | literal en app/scalp_logic.py:6407 |
| `conviction` | literal en app/scalp_logic.py:6400 |
| `evidence_coverage_pct` | literal en app/scalp_logic.py:6404 |
| `horizon` | literal en app/scalp_logic.py:6409 |
| `long_share_pct` | literal en app/scalp_logic.py:6401 |
| `measured_weight` | literal en app/scalp_logic.py:6405 |
| `neutral_share_pct` | literal en app/scalp_logic.py:6403 |
| `note` | literal en app/scalp_logic.py:6410 |
| `score` | literal en app/scalp_logic.py:6399 |
| `short_share_pct` | literal en app/scalp_logic.py:6402 |
| `symbol` | literal en app/scalp_logic.py:6433 |
| `total_weight` | literal en app/scalp_logic.py:6406 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1178`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:371`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:554`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:593`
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
  - la llena `app.datos.data_gap.declara_libro_parado` (INSERT) — `app/datos/data_gap.py:617`
  - la llena `app.datos.data_gap.adjunta_prueba` (UPDATE) — `app/datos/data_gap.py:629`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:636`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:116`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:252`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:262`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:290`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:291`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `agg_cov`
- `agg_span`
- `c0.agg_hi`
- `cerrado`
- `choice`
- `choice1`
- `exchanges`
- `filas`
- `h.ts`
- `minutos`
- `parts`
- `r`
- `requested`
- `required`
- `rt_span`
- `source`
- `ts`

## Funciones que la componen

79 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.scalp_logic.swing_score` — `app/scalp_logic.py:6419`

<details><summary>Alcanzables de forma indirecta (77)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:184`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:217`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
- `app.direccion.cierre_de_la_ultima` — `app/direccion.py:73`
- `app.direccion.esta_rota` — `app/direccion.py:78`
- `app.direccion.motivo_sin_invalidacion` — `app/direccion.py:119`
- `app.direccion.por_que_estructura` — `app/direccion.py:102`
- `app.direccion.quita_la_cruzada` — `app/direccion.py:84`
- `app.direccion.reparto_por_ancla` — `app/direccion.py:62`
- `app.direccion.voto_estructura` — `app/direccion.py:92`
- `app.direccion.voto_funding` — `app/direccion.py:130`
- `app.flujo_ventana._al_minuto` — `app/flujo_ventana.py:92`
- `app.flujo_ventana._cubos` — `app/flujo_ventana.py:233`
- `app.flujo_ventana._lee` — `app/flujo_ventana.py:276`
- `app.flujo_ventana._por_bolsa` — `app/flujo_ventana.py:377`
- `app.flujo_ventana._principios` — `app/flujo_ventana.py:325`
- `app.flujo_ventana.desde_minuto` — `app/flujo_ventana.py:265`
- `app.flujo_ventana.evento_hasta` — `app/flujo_ventana.py:58`
- `app.flujo_ventana.juzga` — `app/flujo_ventana.py:334`
- `app.flujo_ventana.suma` — `app/flujo_ventana.py:405`
- `app.flujo_ventana.ultimo_cubo` — `app/flujo_ventana.py:65`
- `app.medidas_precio._entera` — `app/medidas_precio.py:53`
- `app.medidas_precio._inicio` — `app/medidas_precio.py:47`
- `app.medidas_precio._media` — `app/medidas_precio.py:71`
- `app.medidas_precio._numero` — `app/medidas_precio.py:40`
- `app.medidas_precio.atr` — `app/medidas_precio.py:77`
- `app.medidas_precio.perfil` — `app/medidas_precio.py:158`
- `app.medidas_precio.rangos_verdaderos` — `app/medidas_precio.py:58`
- `app.medidas_precio.value_area` — `app/medidas_precio.py:135`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:56`
- `app.metrics.current_nyse_start` — `app/metrics.py:64`
- `app.metrics.optional_finite` — `app/metrics.py:102`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_sesion` — `app/oi_monedas.py:51`
- `app.oi_monedas.cambio_de_ventana` — `app/oi_monedas.py:79`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.cambio_pct_sql` — `app/oi_monedas.py:69`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.monedas_sql` — `app/oi_monedas.py:63`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:1051`
- `app.scalp_logic._beta` — `app/scalp_logic.py:3588`
- `app.scalp_logic._binned` — `app/scalp_logic.py:3600`
- `app.scalp_logic._classify_passive` — `app/scalp_logic.py:5951`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1022`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1960`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:1032`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2475`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2638`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2671`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2704`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1950`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4451`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1922`
- `app.scalp_logic._pearson` — `app/scalp_logic.py:3575`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:6108`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4372`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1931`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1300`
- `app.scalp_logic._returns` — `app/scalp_logic.py:3567`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2433`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2419`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:982`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1371`
- `app.scalp_logic.compute_swing_score` — `app/scalp_logic.py:6277`
- `app.scalp_logic.cross_asset` — `app/scalp_logic.py:3621`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4583`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:2000`
- `app.scalp_logic.passive_flow` — `app/scalp_logic.py:5987`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2644`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2915`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2480`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6123`
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3840`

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
| **checks** | `harness/checks/K43-foto-unica.sh:156`, `harness/checks/K43-foto-unica.sh:219` | — |
| **herramientas** | — | `tools/dato_sintetico.py:46` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:353`, `static/js/07-decision-y-ciclos.js:493` | — |
| **tests** | `tests/test_compara_rutas.py:56`, `tests/test_compara_rutas.py:131`, `tests/test_compara_rutas.py:156` | — |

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
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 52 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.swing_score` | 2 | **0** | 52 ↑ | **2** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps._aware_utc` | 20 | **0** | 19 ↑ | **20** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.optional_finite` | 18 | **0** | 9 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.cobertura_suficiente` | 15 | **0** | 9 ↑ | **15** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._principios` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.evento_hasta` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.suma` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.ultimo_cubo` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 55 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

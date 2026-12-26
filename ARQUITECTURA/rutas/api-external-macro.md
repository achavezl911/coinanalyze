# `GET /api/external-macro`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `external_macro_endpoint` · `app/rutas/contexto.py:356` (cuerpo hasta la 362) · decorador en la linea 355.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

1 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `alignment` | asignado en app/external_macro.py:1232 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- la respuesta pasa por dict(), que no se puede seguir
- devuelve la variable 'context', cuyo contenido no se resuelve estaticamente

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1288`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:399`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:602`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:641`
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
- `external_macro_observation` — `sql/schema.sql:1434`, 5 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:1408`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:1429`
- `macro_event` — `sql/schema.sql:1445`, 6 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:1419`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:1432`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`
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

105 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.external_macro.align_with_internal` — `app/external_macro.py:1209`
- `app.external_macro.external_macro_context` — `app/external_macro.py:1236`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.scalp_logic.swing_score` — `app/scalp_logic.py:6074`

<details><summary>Alcanzables de forma indirecta (101)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
- `app.direccion.cierre_de_la_ultima` — `app/direccion.py:73`
- `app.direccion.esta_rota` — `app/direccion.py:78`
- `app.direccion.motivo_sin_invalidacion` — `app/direccion.py:119`
- `app.direccion.por_que_estructura` — `app/direccion.py:102`
- `app.direccion.quita_la_cruzada` — `app/direccion.py:84`
- `app.direccion.reparto_por_ancla` — `app/direccion.py:62`
- `app.direccion.voto_estructura` — `app/direccion.py:92`
- `app.direccion.voto_funding` — `app/direccion.py:130`
- `app.edad._vela` — `app/edad.py:35`
- `app.edad.es_actual` — `app/edad.py:18`
- `app.edad.sin_precio` — `app/edad.py:39`
- `app.edad.vela_cerrada` — `app/edad.py:28`
- `app.external_macro._acaban_antes` — `app/external_macro.py:752`
- `app.external_macro._btc_return_5d` — `app/external_macro.py:785`
- `app.external_macro._calendario_hasta` — `app/external_macro.py:741`
- `app.external_macro._direction` — `app/external_macro.py:881`
- `app.external_macro._flujo_de` — `app/external_macro.py:843`
- `app.external_macro._metric` — `app/external_macro.py:899`
- `app.external_macro._pct_change` — `app/external_macro.py:779`
- `app.external_macro._pillar` — `app/external_macro.py:946`
- `app.external_macro._sesiones_hasta` — `app/external_macro.py:833`
- `app.external_macro._state` — `app/external_macro.py:888`
- `app.external_macro.build_external_macro_context` — `app/external_macro.py:955`
- `app.external_macro.cierre_de_bolsa` — `app/external_macro.py:850`
- `app.external_macro.cierres_del_flujo` — `app/external_macro.py:870`
- `app.external_macro.es_sesion_de_bolsa` — `app/external_macro.py:829`
- `app.external_macro.festivos_bolsa` — `app/external_macro.py:805`
- `app.external_macro.tramo_del_flujo` — `app/external_macro.py:857`
- `app.external_macro.ultima_del_flujo` — `app/external_macro.py:864`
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
- `app.giros._de_un_lado` — `app/giros.py:23`
- `app.giros.giros` — `app/giros.py:36`
- `app.llegada.minutos` — `app/llegada.py:46`
- `app.llegada.tope_minutos` — `app/llegada.py:41`
- `app.llegada.ultima_escrita` — `app/llegada.py:24`
- `app.medidas_precio._entera` — `app/medidas_precio.py:53`
- `app.medidas_precio._inicio` — `app/medidas_precio.py:47`
- `app.medidas_precio._media` — `app/medidas_precio.py:71`
- `app.medidas_precio._numero` — `app/medidas_precio.py:40`
- `app.medidas_precio.atr` — `app/medidas_precio.py:77`
- `app.medidas_precio.perfil` — `app/medidas_precio.py:158`
- `app.medidas_precio.rangos_verdaderos` — `app/medidas_precio.py:58`
- `app.medidas_precio.value_area` — `app/medidas_precio.py:135`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.current_nyse_start` — `app/metrics.py:66`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_sesion` — `app/oi_monedas.py:51`
- `app.oi_monedas.cambio_de_ventana` — `app/oi_monedas.py:79`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.cambio_pct_sql` — `app/oi_monedas.py:69`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.monedas_sql` — `app/oi_monedas.py:63`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:1033`
- `app.scalp_logic._beta` — `app/scalp_logic.py:3317`
- `app.scalp_logic._binned` — `app/scalp_logic.py:3329`
- `app.scalp_logic._classify_passive` — `app/scalp_logic.py:5617`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1014`
- `app.scalp_logic._conditional_outcome` — `app/scalp_logic.py:1879`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2204`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2367`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2400`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2433`
- `app.scalp_logic._forward_returns` — `app/scalp_logic.py:1871`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4171`
- `app.scalp_logic._pct_rank` — `app/scalp_logic.py:1843`
- `app.scalp_logic._pearson` — `app/scalp_logic.py:3304`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:5769`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4092`
- `app.scalp_logic._regime` — `app/scalp_logic.py:1852`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1283`
- `app.scalp_logic._returns` — `app/scalp_logic.py:3296`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2162`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`
- `app.scalp_logic.bars_incomplete_inside` — `app/scalp_logic.py:1354`
- `app.scalp_logic.compute_swing_score` — `app/scalp_logic.py:5932`
- `app.scalp_logic.cross_asset` — `app/scalp_logic.py:3350`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4303`
- `app.scalp_logic.macro_context` — `app/scalp_logic.py:1919`
- `app.scalp_logic.passive_flow` — `app/scalp_logic.py:5653`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2373`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2644`
- `app.scalp_logic.structure_detail` — `app/scalp_logic.py:2209`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:5785`
- `app.scalp_logic.volume_profile` — `app/scalp_logic.py:3558`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (2)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `bool`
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
| **checks** | `harness/checks/K43-foto-unica.sh:151`, `harness/checks/K43-foto-unica.sh:209` | `harness/checks/K20-cincoxx.sh:2` |
| **herramientas** | `tools/dato_sintetico.py:70`, `tools/dato_sintetico.py:71` | `tools/dato_sintetico.py:46` |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:362`, `static/js/07-decision-y-ciclos.js:577` | — |
| **tests** | `tests/js/mesa_f12a.test.js:174`, `tests/test_compara_rutas.py:56`, `tests/test_compara_rutas.py:128`, `tests/test_compara_rutas.py:156` _(+5)_ | `tests/test_dashboard_layout.py:130` |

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

**Declarada** en [`declarada/api-external-macro.md`](../declarada/api-external-macro.md) — pregunta del trader,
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
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.external_macro._acaban_antes` | 3 | **0** | 37 ↑ | **3** | [impacto](../impacto/app-external_macro.md) |
| `app.external_macro._calendario_hasta` | 3 | **0** | 37 ↑ | **3** | [impacto](../impacto/app-external_macro.md) |
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.metrics.cobertura_suficiente` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.llegada.minutos` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-llegada.md) |
| `app.llegada.tope_minutos` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-llegada.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 81 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

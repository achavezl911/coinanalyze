# `GET /api/profile`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `trading_profile` · `app/rutas/estructura.py:199` (cuerpo hasta la 215) · decorador en la linea 198.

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
| `as_of` | literal en app/rutas/estructura.py:213 |
| `bias` | literal en app/scalp_logic.py:4817 |
| `confidence` | literal en app/scalp_logic.py:4819 |
| `contradictions` | literal en app/scalp_logic.py:4823 |
| `coverage_pct` | literal en app/scalp_logic.py:4820 |
| `invalidation` | literal en app/scalp_logic.py:4829 |
| `layers` | literal en app/scalp_logic.py:4821 |
| `missing_data` | literal en app/scalp_logic.py:4824 |
| `net_score` | literal en app/scalp_logic.py:4818 |
| `profile` | literal en app/scalp_logic.py:4815 |
| `profile_label` | literal en app/scalp_logic.py:4816 |
| `reference_only` | literal en app/scalp_logic.py:4822 |
| `symbol` | literal en app/rutas/estructura.py:212 |
| `weights_note` | literal en app/scalp_logic.py:4825 |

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
- `metric_baseline` — `sql/schema.sql:1465`, 14 columnas
  - la llena `app.daily_agg._store_baseline` (INSERT) — `app/daily_agg.py:1357`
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
- `edges`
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

53 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.scalp_logic.delta_matrix` — `app/scalp_logic.py:4462`
- `app.scalp_logic.profile_view` — `app/scalp_logic.py:4662`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2644`
- `app.scalp_logic.trend_matrix` — `app/scalp_logic.py:6123`

<details><summary>Alcanzables de forma indirecta (48)</summary>

- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:184`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:217`
- `app.direccion.barras_de_sesiones` — `app/direccion.py:27`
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
- `app.metrics.cobertura_suficiente` — `app/metrics.py:56`
- `app.metrics.current_nyse_start` — `app/metrics.py:64`
- `app.metrics.optional_finite` — `app/metrics.py:102`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_ventana` — `app/oi_monedas.py:79`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.cambio_pct_sql` — `app/oi_monedas.py:69`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.monedas_sql` — `app/oi_monedas.py:63`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.scalp_logic._acuerdo` — `app/scalp_logic.py:1051`
- `app.scalp_logic._complete_tail_values` — `app/scalp_logic.py:1022`
- `app.scalp_logic._contiguous_measured_suffix` — `app/scalp_logic.py:1032`
- `app.scalp_logic._estructura_de_barras` — `app/scalp_logic.py:2475`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2638`
- `app.scalp_logic._flow_bias` — `app/scalp_logic.py:4649`
- `app.scalp_logic._flow_coverage_reason` — `app/scalp_logic.py:2671`
- `app.scalp_logic._flow_imbalance` — `app/scalp_logic.py:2656`
- `app.scalp_logic._flow_rate` — `app/scalp_logic.py:2664`
- `app.scalp_logic._flow_windows` — `app/scalp_logic.py:2704`
- `app.scalp_logic._oi_change_pct` — `app/scalp_logic.py:4451`
- `app.scalp_logic._precio_al_empezar` — `app/scalp_logic.py:6108`
- `app.scalp_logic._realtime_flow` — `app/scalp_logic.py:4372`
- `app.scalp_logic._resample_highs_lows` — `app/scalp_logic.py:1300`
- `app.scalp_logic._structure_from_swings` — `app/scalp_logic.py:2433`
- `app.scalp_logic._swings` — `app/scalp_logic.py:2419`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:982`
- `app.scalp_logic.baseline_band` — `app/scalp_logic.py:178`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4583`
- `app.scalp_logic.futures_flow_windows` — `app/scalp_logic.py:2960`
- `app.scalp_logic.load_baselines` — `app/scalp_logic.py:202`
- `app.scalp_logic.max_internal_gap` — `app/scalp_logic.py:4328`
- `app.scalp_logic.spot_con_guarda` — `app/scalp_logic.py:2935`
- `app.scalp_logic.spot_flow_windows` — `app/scalp_logic.py:2915`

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
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | — | `app/rutas/estructura.py:203` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | — | `harness/checks/K31-cubos.py:65`, `harness/checks/K43-foto-unica.sh:44`, `harness/checks/K43-foto-unica.sh:118`, `harness/checks/K43-foto-unica.sh:251` _(+2)_ |
| **panel** | — | `static/js/04-flujo-y-libro.js:111` |
| **tests** | `tests/test_v150_desk_snapshot.py:140` | `tests/test_pr22_cvd_semantics.py:738` |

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
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 52 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.as_float` | 38 | **0** | 11 ↑ | **38** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 25 | **0** | 12 ↑ | **25** | [impacto](../impacto/app-scalp_logic.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.metrics.current_nyse_start` | 18 | **0** | 15 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.flujo_ventana.desde_minuto` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.juzga` | 19 | **0** | 11 ↑ | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.scalp_logic._explicit_as_of` | 26 | **0** | 0 | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.metrics.optional_finite` | 18 | **0** | 9 ↑ | **18** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.cobertura_suficiente` | 15 | **0** | 9 ↑ | **15** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.scalp_logic.load_baselines` | 15 | **0** | 11 ↑ | **15** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic.baseline_band` | 14 | **0** | 11 ↑ | **14** | [impacto](../impacto/app-scalp_logic.md) |
| `app.flujo_ventana._al_minuto` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._cubos` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._lee` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._por_bolsa` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana._principios` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.evento_hasta` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.suma` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| `app.flujo_ventana.ultimo_cubo` | 19 | **0** | 0 | **19** | [impacto](../impacto/app-flujo_ventana.md) |
| _… y 29 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

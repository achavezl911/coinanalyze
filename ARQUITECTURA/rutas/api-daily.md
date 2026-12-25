# `GET /api/daily`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `daily` · `app/rutas/estructura.py:556` (cuerpo hasta la 628) · decorador en la linea 555.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `days` | `Annotated[int, Query(ge=2, le=730)]` | `60` | no |
| `through_session_date` | `date | None` | `None` | no |
| `as_of` | `Annotated[date | None, Query(deprecated=True)]` | `None` | no |

## Campos que publica

12 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage_note` | literal en app/rutas/comun.py:346 |
| `data_gaps` | asignado en app/rutas/estructura.py:611 |
| `knowledge_time_replay` | literal en app/rutas/comun.py:343 |
| `projection_latest_session_date` | literal en app/rutas/comun.py:339 |
| `quick_read` | literal en app/rutas/comun.py:344 |
| `rows` | literal en app/rutas/comun.py:335 |
| `sources` | literal en app/rutas/comun.py:345 |
| `streak` | literal en app/rutas/comun.py:333 |
| `streak_source` | literal en app/rutas/comun.py:334 |
| `symbol` | literal en app/rutas/comun.py:332 |
| `temporal_semantics` | literal en app/rutas/comun.py:342 |
| `through_session_date` | literal en app/rutas/comun.py:336 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1288`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:399`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:602`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:641`
- `liquidations` — `sql/schema.sql:275`, 5 columnas
  - la llena `app.datos.liquidations.upsert` (INSERT) — `app/datos/liquidations.py:16`
  - la llena `app.datos.liquidations.retencion` (DELETE) — `app/datos/liquidations.py:23`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`
- `spot_trades_agg` — `sql/schema.sql:299`, 15 columnas
  - la llena `app.datos.spot_trades_agg.repone_cortos_de_60` (UPDATE) — `app/datos/spot_trades_agg.py:109`
  - la llena `app.datos.spot_trades_agg.da_por_enteros` (UPDATE) — `app/datos/spot_trades_agg.py:123`
  - la llena `app.datos.spot_trades_agg.devuelve` (DELETE) — `app/datos/spot_trades_agg.py:130`
  - la llena `app.datos.spot_trades_agg.devuelve` (INSERT) — `app/datos/spot_trades_agg.py:132`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:135`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:22`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:86`

## Funciones que la componen

32 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.data_gaps.enmascara_diario` — `app/data_gaps.py:1925`
- `app.interpretation.cvd_lo_que_falta` — `app/interpretation.py:940`
- `app.metrics.cobertura_para_leer` — `app/metrics.py:1076`
- `app.rutas.comun.daily_data` — `app/rutas/comun.py:224`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.estructura._hueco_declarado` — `app/rutas/estructura.py:82`

<details><summary>Alcanzables de forma indirecta (26)</summary>

- `app.daily_agg.liquidaciones_que_faltan` — `app/daily_agg.py:304`
- `app.data_gaps._anula_diario` — `app/data_gaps.py:1883`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._huecos_diarios` — `app/data_gaps.py:1867`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.ventana_de_sesion` — `app/data_gaps.py:1904`
- `app.interpretation._consecutive_run` — `app/interpretation.py:707`
- `app.interpretation._cvd_calendar` — `app/interpretation.py:732`
- `app.interpretation._minutos` — `app/interpretation.py:871`
- `app.interpretation._rango_spot` — `app/interpretation.py:321`
- `app.interpretation._session_days` — `app/interpretation.py:695`
- `app.interpretation._since` — `app/interpretation.py:1007`
- `app.interpretation.daily_flow_read` — `app/interpretation.py:327`
- `app.interpretation.motivo_sin_racha` — `app/interpretation.py:155`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.racha_diaria` — `app/interpretation.py:191`
- `app.metrics._cuanto_falta` — `app/metrics.py:1143`
- `app.metrics._de_un_feed` — `app/metrics.py:1040`
- `app.metrics._minutos_tocados` — `app/metrics.py:1053`
- `app.metrics._recordado` — `app/metrics.py:1071`
- `app.metrics._recuerda` — `app/metrics.py:1065`
- `app.metrics.minutos_que_pueden_faltar` — `app/metrics.py:1048`
- `app.metrics.sesiones_con_hueco` — `app/metrics.py:908`
- `app.metrics.session_bounds` — `app/metrics.py:77`
- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (11)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Query`
- `dict`
- `enumerate`
- `fin.astimezone`
- `inicio.astimezone`
- `len`
- `max`
- `min`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 400 | PIT replay is not supported by /api/daily; use through_session_date to limit the current mutable projection | `app/rutas/estructura.py:564` | el propio handler |
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:161`, `harness/checks/K03-hueco-declarado.sh:164`, `harness/checks/K43-foto-unica.sh:160` _(+1)_ | `harness/checks/K03-hueco-declarado.sh:8`, `harness/checks/K03-hueco-declarado.sh:15`, `harness/checks/K03-hueco-declarado.sh:153`, `harness/checks/K03-hueco-declarado.sh:165` _(+1)_ |
| **herramientas** | `tools/dato_sintetico.py:63`, `tools/dato_sintetico.py:88` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:361`, `static/js/07-decision-y-ciclos.js:465`, `static/js/07-decision-y-ciclos.js:575` | — |
| **tests** | `tests/js/racha_sin_dato.test.js:33`, `tests/pool1_carga.py:35`, `tests/test_compara_rutas.py:55`, `tests/test_compara_rutas.py:124` _(+3)_ | `tests/js/racha_sin_dato.test.js:2`, `tests/test_cab2_huecos_flujo.py:1`, `tests/test_data_gaps.py:129`, `tests/test_l35_diario_mascara.py:1` _(+16)_ |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **3** — pide ['as_of']: el operador elige el momento.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `knowledge_time_replay`
- `projection_latest_session_date`
- `through_session_date`

## Capa DECLARADA

**Declarada** en [`declarada/api-daily.md`](../declarada/api-daily.md) — pregunta del trader,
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
| `app.metrics.session_bounds` | 6 | **0** | 55 ↑ | **6** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps.align_down` | 17 | **0** | 0 | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._session_days` | 6 | **0** | 3 ↑ | **6** | [impacto](../impacto/app-interpretation.md) |
| `app.data_gaps.ventana_de_sesion` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-data_gaps.md) |
| `app.interpretation._consecutive_run` | 5 | **0** | 3 ↑ | **5** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.racha_diaria` | 5 | **0** | 3 ↑ | **5** | [impacto](../impacto/app-interpretation.md) |
| `app.daily_agg.liquidaciones_que_faltan` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-daily_agg.md) |
| `app.data_gaps._anula_diario` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._huecos_diarios` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.enmascara_diario` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-data_gaps.md) |
| `app.interpretation._cvd_calendar` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-interpretation.md) |
| `app.metrics.sesiones_con_hueco` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation._minutos` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._since` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.cvd_lo_que_falta` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._rango_spot` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.daily_flow_read` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.motivo_sin_racha` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.metrics._cuanto_falta` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-metrics.md) |
| `app.metrics._de_un_feed` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-metrics.md) |
| _… y 8 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

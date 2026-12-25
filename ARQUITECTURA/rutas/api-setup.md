# `GET /api/setup`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `setup` · `app/rutas/estructura.py:632` (cuerpo hasta la 644) · decorador en la linea 631.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

8 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `daily_flow_source` | literal en app/interpretation.py:265 |
| `daily_slope` | literal en app/interpretation.py:264 |
| `daily_streak` | literal en app/interpretation.py:263 |
| `primary` | literal en app/interpretation.py:267 |
| `setups` | literal en app/interpretation.py:268 |
| `snapshot_ts` | literal en app/rutas/estructura.py:642 |
| `symbol` | literal en app/rutas/estructura.py:641 |
| `warning` | literal en app/interpretation.py:269 |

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
- `metrics_snapshot` — `sql/schema.sql:1150`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`

## Funciones que la componen

23 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.interpretation.evaluate_setups` — `app/interpretation.py:206`
- `app.rutas.comun.daily_data` — `app/rutas/comun.py:224`
- `app.rutas.comun.latest_snapshot` — `app/rutas/comun.py:197`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`

<details><summary>Alcanzables de forma indirecta (19)</summary>

- `app.daily_agg.liquidaciones_que_faltan` — `app/daily_agg.py:304`
- `app.data_gaps._anula_diario` — `app/data_gaps.py:1883`
- `app.data_gaps._huecos_diarios` — `app/data_gaps.py:1867`
- `app.data_gaps.enmascara_diario` — `app/data_gaps.py:1925`
- `app.data_gaps.ventana_de_sesion` — `app/data_gaps.py:1904`
- `app.interpretation._consecutive_run` — `app/interpretation.py:707`
- `app.interpretation._cvd_calendar` — `app/interpretation.py:732`
- `app.interpretation._flujo_sin_medir` — `app/interpretation.py:162`
- `app.interpretation._pendiente_corta` — `app/interpretation.py:177`
- `app.interpretation._rango_spot` — `app/interpretation.py:321`
- `app.interpretation._session_days` — `app/interpretation.py:695`
- `app.interpretation.daily_flow_read` — `app/interpretation.py:327`
- `app.interpretation.motivo_sin_racha` — `app/interpretation.py:155`
- `app.interpretation.number` — `app/interpretation.py:14`
- `app.interpretation.racha_diaria` — `app/interpretation.py:191`
- `app.metrics.sesiones_con_hueco` — `app/metrics.py:908`
- `app.metrics.session_bounds` — `app/metrics.py:77`
- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `enmascara_para_leer`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 404 | No data | `app/rutas/estructura.py:637` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | — | `harness/checks/K44-control.bash:863`, `harness/checks/K88-control.bash:175`, `harness/checks/K88-control.bash:176`, `harness/checks/K88-control.bash:511` |
| **tests** | `tests/js/mesa_f12a.test.js:136` | `tests/test_k20_barrido.py:143`, `tests/test_l35_diario_mascara.py:315`, `tests/test_lr5_diario.py:1`, `tests/test_t19_convenio_simbolo.py:128` |

**No la llama el panel**, pero si 1 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `snapshot_ts`

## Capa DECLARADA

**Declarada** en [`declarada/api-setup.md`](../declarada/api-setup.md) — pregunta del trader,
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
| `app.interpretation.evaluate_setups` | 4 | **0** | 52 ↑ | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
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
| `app.interpretation._flujo_sin_medir` | 4 | **0** | 3 ↑ | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation._pendiente_corta` | 4 | **0** | 3 ↑ | **4** | [impacto](../impacto/app-interpretation.md) |
| `app.metrics.sesiones_con_hueco` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-metrics.md) |
| `app.interpretation._rango_spot` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.daily_flow_read` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.interpretation.motivo_sin_racha` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.rutas.comun.daily_data` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.latest_snapshot` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.estructura.setup` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

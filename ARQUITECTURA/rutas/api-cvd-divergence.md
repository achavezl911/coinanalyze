# `GET /api/cvd/divergence`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cvd_divergence` · `app/rutas/series.py:1123` (cuerpo hasta la 1266) · decorador en la linea 1122.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'5min'` | no |
| `limit` | `Annotated[int, Query(ge=10, le=3000)]` | `576` | no |

## Campos que publica

14 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/rutas/series.py:1264 |
| `coverage.served_window` | literal en app/rutas/series.py:1264 |
| `coverage.served_window.complete` | literal en app/data_gaps.py:288 |
| `coverage.served_window.expected_buckets` | literal en app/data_gaps.py:286 |
| `coverage.served_window.observed_buckets` | literal en app/data_gaps.py:287 |
| `coverage.served_window.sources` | literal en app/data_gaps.py:289 |
| `coverage.served_window.window_end` | literal en app/data_gaps.py:285 |
| `coverage.served_window.window_start` | literal en app/data_gaps.py:284 |
| `coverage.status` | literal en app/rutas/series.py:1264 |
| `data_gaps` | literal en app/rutas/series.py:1265 |
| `interval` | literal en app/rutas/series.py:1261 |
| `rows` | literal en app/rutas/series.py:1262 |
| `symbol` | literal en app/rutas/series.py:1260 |
| `tramos` | literal en app/rutas/series.py:1263 |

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

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `comun`
- `comun.bucket`
- `lados`
- `required`

## Funciones que la componen

22 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.series._reloj` — `app/rutas/series.py:1039`
- `app.rutas.series.divergencia_por_tramos` — `app/rutas/series.py:987`
- `app.rutas.series.historical_interval_value` — `app/rutas/series.py:54`
- `app.rutas.series.patas_hasta_ahora` — `app/rutas/series.py:1064`

<details><summary>Alcanzables de forma indirecta (11)</summary>

- `app.cutoffs.tramo_certificado` — `app/cutoffs.py:50`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.rutas.series.cubierto` — `app/rutas/series.py:275`
- `app.rutas.series.cubos_sin_fila` — `app/rutas/series.py:333`
- `app.rutas.series.cubos_tolerados` — `app/rutas/series.py:216`
- `app.rutas.series.lo_pedido` — `app/rutas/series.py:368`
- `app.rutas.series.minutos_que_faltan` — `app/rutas/series.py:911`
- `app.rutas.series.suma_por_tramos` — `app/rutas/series.py:933`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (8)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `GapRequirement`
- `Query`
- `any`
- `bucket.total_seconds`
- `conn.fetch`
- `datetime.fromisoformat`
- `request.app.state.pool.acquire`
- `sum`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | Invalid interval for historical endpoint | `app/rutas/series.py:57` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:160` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:462` | — |
| **tests** | `tests/test_rutas_mercado.py:42` | `tests/test_cab1_oido.py:26`, `tests/test_fin1_divergencia.py:1`, `tests/test_l34_series.py:106`, `tests/test_ojo11_02.py:1` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['interval', 'limit']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `coverage.served_window`
- `coverage.served_window.window_end`
- `coverage.served_window.window_start`

## Capa DECLARADA

**Declarada** en [`declarada/api-cvd-divergence.md`](../declarada/api-cvd-divergence.md) — pregunta del trader,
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
| `app.data_gaps._validated_window` | 17 | **0** | 37 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.optional_finite` | 29 | **0** | 9 ↑ | **29** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.metrics.cobertura_suficiente` | 26 | **0** | 9 ↑ | **26** | [impacto](../impacto/app-metrics.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 17 | **0** | 0 | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.declared_gap_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.cutoffs.tramo_certificado` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-cutoffs.md) |
| `app.rutas.series.cubierto` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_sin_fila` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_tolerados` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.historical_interval_value` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.lo_pedido` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.minutos_que_faltan` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.suma_por_tramos` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series._reloj` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cvd_divergence` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.divergencia_por_tramos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.patas_hasta_ahora` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-series.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

# `GET /api/cvd/spot`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cvd_spot` · `app/rutas/series.py:780` (cuerpo hasta la 901) · decorador en la linea 779.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'5min'` | no |
| `limit` | `Annotated[int, Query(ge=10, le=3000)]` | `576` | no |

## Campos que publica

6 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/rutas/series.py:585 |
| `data_gaps` | literal en app/rutas/series.py:586 |
| `interval` | literal en app/rutas/series.py:583 |
| `rows` | literal en app/rutas/series.py:584 |
| `symbol` | literal en app/rutas/series.py:582 |
| `tramos` | asignado en app/rutas/series.py:900 |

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
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:546`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:602`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:675`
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

- `required`

## Funciones que la componen

26 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.mask_gapped_series_rows` — `app/rutas/comun.py:40`
- `app.rutas.comun.records` — `app/rutas/comun.py:36`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.rutas.series.acumula_por_tramos` — `app/rutas/series.py:1012`
- `app.rutas.series.cubos_sin_dato` — `app/rutas/series.py:1007`
- `app.rutas.series.declared_series_response` — `app/rutas/series.py:438`
- `app.rutas.series.historical_interval_value` — `app/rutas/series.py:54`

<details><summary>Alcanzables de forma indirecta (19)</summary>

- `app.cutoffs.tramo_certificado` — `app/cutoffs.py:50`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:117`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.orderflow_lectura._barrido_liquidaciones` — `app/orderflow_lectura.py:1136`
- `app.rutas.series.anula_sin_barrido` — `app/rutas/series.py:302`
- `app.rutas.series.barridos_de_sesion` — `app/rutas/series.py:280`
- `app.rutas.series.cubierto` — `app/rutas/series.py:275`
- `app.rutas.series.cubos_sin_fila` — `app/rutas/series.py:333`
- `app.rutas.series.cubos_tolerados` — `app/rutas/series.py:216`
- `app.rutas.series.lo_pedido` — `app/rutas/series.py:368`
- `app.rutas.series.minutos_de_las_filas` — `app/rutas/series.py:224`
- `app.rutas.series.minutos_que_faltan` — `app/rutas/series.py:907`
- `app.rutas.series.suma_por_tramos` — `app/rutas/series.py:929`
- `app.rutas.series.une_tramos` — `app/rutas/series.py:264`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `conn.fetch`
- `request.app.state.pool.acquire`
- `row.pop`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | Invalid interval for historical endpoint | `app/rutas/series.py:57` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:46` | `harness/checks/K02-cobertura-hueco.sh:56`, `harness/checks/K31-cubos.py:40`, `harness/checks/K88-control.bash:470`, `harness/checks/K88-control.bash:512` |
| **tests** | `tests/test_duenos_tabla_2.py:275`, `tests/test_rutas_mercado.py:42`, `tests/test_whale_delta_minutes_postgres.py:294` | `tests/test_l34c_series.py:1`, `tests/test_whale_delta_minutes_postgres.py:202`, `tests/test_whale_delta_minutes_postgres.py:276` |

**No la llama el panel**, pero si 5 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['interval', 'limit']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**Declarada** en [`declarada/api-cvd-spot.md`](../declarada/api-cvd-spot.md) — pregunta del trader,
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
| `app.data_gaps._aware_utc` | 20 | **0** | 19 ↑ | **20** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.blocking_requirement_keys` | 17 | **0** | 15 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 19 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 16 | **0** | 0 | **16** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.declared_gap_windows` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.series.historical_interval_value` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-rutas-series.md) |
| `app.cutoffs.tramo_certificado` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-cutoffs.md) |
| `app.orderflow_lectura._barrido_liquidaciones` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-orderflow_lectura.md) |
| `app.rutas.series.anula_sin_barrido` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.barridos_de_sesion` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubierto` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_sin_fila` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.cubos_tolerados` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.declared_series_response` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.lo_pedido` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.minutos_de_las_filas` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.une_tramos` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.comun.mask_gapped_series_rows` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.series.minutos_que_faltan` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.suma_por_tramos` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-series.md) |
| `app.rutas.series.acumula_por_tramos` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-rutas-series.md) |
| _… y 2 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

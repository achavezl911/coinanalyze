# `GET /api/whale/delta`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `whale_delta` · `app/api.py:1387` (cuerpo hasta la 1478) · decorador en la linea 1386.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `symbol` | `str` | — | si |
| `interval` | `str` | `'15min'` | no |
| `limit` | `Annotated[int, Query(ge=10, le=2000)]` | `384` | no |

## Campos que publica

5 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/api.py:678 |
| `data_gaps` | literal en app/api.py:679 |
| `interval` | literal en app/api.py:676 |
| `rows` | literal en app/api.py:677 |
| `symbol` | literal en app/api.py:675 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `pipeline_heartbeat` — `sql/schema.sql:1370`, 4 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:437`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:491`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:561`
- `spot_trades_agg` — `sql/schema.sql:299`, 13 columnas
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:17`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:37`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:66`

## Funciones que la componen

15 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.api.declarar_tramo_no_medible` — `app/api.py:1334`
- `app.api.declared_series_response` — `app/api.py:557`
- `app.api.historical_interval_value` — `app/api.py:266`
- `app.api.records` — `app/api.py:273`
- `app.api.validate_symbol` — `app/api.py:260`

<details><summary>Alcanzables de forma indirecta (10)</summary>

- `app.api.cubos_tolerados` — `app/api.py:428`
- `app.api.lo_pedido` — `app/api.py:476`
- `app.api.minutos_de_las_filas` — `app/api.py:436`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:61`
- `app.data_gaps._validated_window` — `app/data_gaps.py:67`
- `app.data_gaps.align_down` — `app/data_gaps.py:236`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:257`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:201`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:249`
- `app.orderflow_lectura._barrido_liquidaciones` — `app/orderflow_lectura.py:1015`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `app.state.pool.acquire`
- `conn.fetch`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/api.py:262` | una funcion de su cierre |
| 422 | Invalid interval for historical endpoint | `app/api.py:269` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:81`, `harness/checks/K03-hueco-declarado.sh:46`, `harness/checks/K43-foto-unica.sh:161`, `harness/checks/K52b-la-ruta-no-falla-abierta.sh:57` | `harness/checks/K52b-la-ruta-no-falla-abierta.sh:6`, `harness/checks/K59-whale-vota-cero.sh:15` |
| **panel** | `static/js/07-decision-y-ciclos.js:320` | — |
| **tests** | — | `tests/test_data_gaps.py:325`, `tests/test_sobre_unidad_bucket.py:3`, `tests/test_sobre_unidad_bucket.py:9` |

**La llama el panel: es superficie de producto.**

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

**Declarada** en [`declarada/api-whale-delta.md`](../declarada/api-whale-delta.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.api.validate_symbol` | 66 | **0** | 0 | **66** | [impacto](../impacto/app-api.md) |
| `app.api.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-api.md) |
| `app.data_gaps._aware_utc` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 21 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-data_gaps.md) |
| `app.api.historical_interval_value` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-api.md) |
| `app.data_gaps.declared_gap_windows` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-data_gaps.md) |
| `app.api.cubos_tolerados` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-api.md) |
| `app.api.declared_series_response` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-api.md) |
| `app.api.lo_pedido` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-api.md) |
| `app.api.minutos_de_las_filas` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-api.md) |
| `app.orderflow_lectura._barrido_liquidaciones` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-orderflow_lectura.md) |
| `app.api.declarar_tramo_no_medible` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-api.md) |
| `app.api.whale_delta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-api.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

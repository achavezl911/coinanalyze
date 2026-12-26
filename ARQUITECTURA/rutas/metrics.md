# `GET /metrics`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `prometheus_metrics` · `app/rutas/operacion.py:213` (cuerpo hasta la 294) · decorador en la linea 212.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |

## Campos que publica

**PENDIENTE · no se ha podido derivar ni un campo.**

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- la respuesta pasa por Response(), que no se puede seguir
- el valor devuelto es un BinOp, que no se analiza estaticamente

Tipo declarado en la firma: `Response`.

## Tablas que toca

LEE:

- `futures_trades_realtime` — `sql/schema.sql:357`, 11 columnas
  - la llena `app.scalp_collector._write_combined_realtime` (INSERT) — `app/scalp_collector.py:805`
- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `metrics_snapshot` — `sql/schema.sql:1150`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
- `orderbook_snapshot` — `sql/schema.sql:388`, 20 columnas
  - la llena `app.scalp_collector.flush_books` (INSERT) — `app/scalp_collector.py:918`
  - la llena `app.scalp_collector._write_combined_books` (INSERT) — `app/scalp_collector.py:982`
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:558`
  - la llena `app.db.retira_latido` (DELETE) — `app/db.py:575`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:619`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:692`
- `scalp_signal_snapshot` — `sql/schema.sql:487`, 16 columnas
  - la llena `app.scalp_collector.persist_scalp_signals` (INSERT) — `app/scalp_collector.py:1646`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`

## Funciones que la componen

6 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.db.healthz_required_max_ages` — `app/db.py:54`
- `app.db.heartbeat_max_age` — `app/db.py:152`
- `app.db.required_heartbeat_failures` — `app/db.py:186`
- `app.rutas.operacion._parse_heartbeat_detail` — `app/rutas/operacion.py:194`

<details><summary>Alcanzables de forma indirecta (2)</summary>

- `app.db._ingest_required_max_ages` — `app/db.py:47`
- `app.db.estado_de_latido` — `app/db.py:171`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (11)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Response`
- `conn.fetch`
- `float`
- `int`
- `lines.append`
- `lines.extend`
- `metric_keys.items`
- `next`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Metrics disabled | `app/rutas/operacion.py:215` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **herramientas** | — | `tools/compara_rutas.py:221` |
| **tests** | `tests/test_contrato_rutas.py:98`, `tests/test_espacio_cabeceras.py:66`, `tests/test_metrics_endpoint.py:260`, `tests/test_ojo11_05.py:70` _(+5)_ | `tests/test_compara_rutas.py:349`, `tests/test_contrato_rutas.py:94`, `tests/test_fin1_latido.py:1`, `tests/test_fin1_service_ok.py:1` _(+5)_ |

**No la llama el panel**, pero si 9 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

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

**Declarada** en [`declarada/metrics.md`](../declarada/metrics.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.db._ingest_required_max_ages` | 6 | **0** | 14 ↑ | **6** | [impacto](../impacto/app-db.md) |
| `app.db.estado_de_latido` | 8 | **0** | 14 ↑ | **8** | [impacto](../impacto/app-db.md) |
| `app.db.healthz_required_max_ages` | 2 | **0** | 14 ↑ | **2** | [impacto](../impacto/app-db.md) |
| `app.db.heartbeat_max_age` | 2 | **0** | 14 ↑ | **2** | [impacto](../impacto/app-db.md) |
| `app.db.required_heartbeat_failures` | 6 | **0** | 14 ↑ | **6** | [impacto](../impacto/app-db.md) |
| `app.rutas.operacion._parse_heartbeat_detail` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-operacion.md) |
| `app.rutas.operacion.prometheus_metrics` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-operacion.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

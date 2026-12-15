# `GET /api/healthz`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `health` · `app/api.py:4298` (cuerpo hasta la 4364) · decorador en la linea 4297.

## Parametros de entrada

_ninguno_

## Campos que publica

9 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `database` | literal en app/api.py:4346 |
| `governed_services` | literal en app/api.py:4349 |
| `informative_services` | literal en app/api.py:4350 |
| `missing_services` | literal en app/api.py:4347 |
| `missing_symbols` | literal en app/api.py:4348 |
| `releases` | literal en app/api.py:4362 |
| `services` | literal en app/api.py:4361 |
| `status` | literal en app/api.py:4341 |
| `symbols` | literal en app/api.py:4363 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `bot_estado` — `sql/schema.sql:3829`, 3 columnas
  - la llena `app.bot.servicio.Bot.latido` (INSERT) — `app/bot/servicio.py:618`
  - la llena `app.bot.vigia.pasada` (INSERT) — `app/bot/vigia.py:788`
- `metrics_snapshot` — `sql/schema.sql:1145`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
- `pipeline_heartbeat` — `sql/schema.sql:1479`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:474`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:530`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:603`

**ESCRIBE** (una ruta de lectura que escribe merece mirarse):

- `pipeline_heartbeat` — `sql/schema.sql:1479`, 5 columnas

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`
- `set`

## Funciones que la componen

8 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.api.latido_vigia` — `app/api.py:4283`
- `app.api.records` — `app/api.py:281`
- `app.db.db_identity` — `app/db.py:120`
- `app.db.healthz_required_max_ages` — `app/db.py:54`
- `app.db.heartbeat` — `app/db.py:465`
- `app.db.heartbeat_max_age` — `app/db.py:151`
- `app.db.required_heartbeat_failures` — `app/db.py:166`

<details><summary>Alcanzables de forma indirecta (1)</summary>

- `app.db._ingest_required_max_ages` — `app/db.py:47`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (15)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `any`
- `app.state.pool.acquire`
- `bool`
- `conn.fetch`
- `conn.fetchval`
- `float`
- `releases.setdefault`
- `row.pop`
- `s.split`
- `set`
- `sorted`
- `str`
- `thresholds.items`
- `thresholds.update`

</details>

## Fallos que puede devolver

_no levanta HTTPException en su cierre. Un fallo aqui sale como 500 del framework._

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K03-hueco-declarado.sh:55`, `harness/checks/K05-control.bash:307`, `harness/checks/K05-latidos.sh:127`, `harness/checks/K05-latidos.sh:388` _(+7)_ | `harness/checks/K05-latidos.sh:2`, `harness/checks/K08-control.bash:6`, `harness/checks/K08-control.bash:40`, `harness/checks/K08-que-base.sh:6` _(+3)_ |
| **herramientas** | `tools/arranque/mide.sh:43` | `tools/vigia143.py:7` |
| **panel** | `static/js/07-decision-y-ciclos.js:245`, `static/js/07-decision-y-ciclos.js:406` | — |
| **tests** | `tests/test_bot_r3.py:343`, `tests/test_deploy_health_gate.py:374`, `tests/test_deploy_wrapper.py:302`, `tests/test_deploy_wrapper.py:497` _(+2)_ | `tests/test_bot_r3.py:342`, `tests/test_bot_r3.py:344`, `tests/test_cobertura_proveedor.py:7`, `tests/test_deploy_health_gate.py:40` _(+6)_ |

**La llama el panel: es superficie de producto.**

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

**Declarada** en [`declarada/api-healthz.md`](../declarada/api-healthz.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.db.heartbeat` | 1 | **14** | 55 ↑ | **14** | [impacto](../impacto/app-db.md) |
| `app.api.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-api.md) |
| `app.api.health` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-api.md) |
| `app.api.latido_vigia` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-api.md) |
| `app.db._ingest_required_max_ages` | 5 | **0** | 14 ↑ | **5** | [impacto](../impacto/app-db.md) |
| `app.db.db_identity` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-db.md) |
| `app.db.healthz_required_max_ages` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-db.md) |
| `app.db.heartbeat_max_age` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-db.md) |
| `app.db.required_heartbeat_failures` | 5 | **0** | 14 ↑ | **5** | [impacto](../impacto/app-db.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

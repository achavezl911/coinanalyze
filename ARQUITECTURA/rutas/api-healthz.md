# `GET /api/healthz`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `health` · `app/rutas/operacion.py:331` (cuerpo hasta la 406) · decorador en la linea 330.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |

## Campos que publica

9 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `database` | literal en app/rutas/operacion.py:388 |
| `governed_services` | literal en app/rutas/operacion.py:391 |
| `informative_services` | literal en app/rutas/operacion.py:392 |
| `missing_services` | literal en app/rutas/operacion.py:389 |
| `missing_symbols` | literal en app/rutas/operacion.py:390 |
| `releases` | literal en app/rutas/operacion.py:404 |
| `services` | literal en app/rutas/operacion.py:403 |
| `status` | literal en app/rutas/operacion.py:383 |
| `symbols` | literal en app/rutas/operacion.py:405 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `bot_estado` — `sql/schema.sql:3824`, 3 columnas
  - la llena `app.datos.bot.latido` (INSERT) — `app/datos/bot.py:23`
  - la llena `app.datos.bot.estado_vigia` (INSERT) — `app/datos/bot.py:36`
- `metrics_snapshot` — `sql/schema.sql:1150`, 35 columnas
  - la llena `app.datos.metrics_snapshot.inserta` (INSERT) — `app/datos/metrics_snapshot.py:18`
  - la llena `app.datos.metrics_snapshot.retencion` (DELETE) — `app/datos/metrics_snapshot.py:34`
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:558`
  - la llena `app.db.retira_latido` (DELETE) — `app/db.py:575`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:619`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:692`

**ESCRIBE** (una ruta de lectura que escribe merece mirarse):

- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `now`
- `set`

## Funciones que la componen

10 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.conexiones.plazas_dichas` — `app/conexiones.py:132`
- `app.db.db_identity` — `app/db.py:121`
- `app.db.healthz_required_max_ages` — `app/db.py:54`
- `app.db.heartbeat` — `app/db.py:549`
- `app.db.heartbeat_max_age` — `app/db.py:152`
- `app.db.required_heartbeat_failures` — `app/db.py:186`
- `app.rutas.comun.records` — `app/rutas/comun.py:38`
- `app.rutas.operacion.latido_vigia` — `app/rutas/operacion.py:316`

<details><summary>Alcanzables de forma indirecta (2)</summary>

- `app.db._ingest_required_max_ages` — `app/db.py:47`
- `app.db.estado_de_latido` — `app/db.py:171`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (15)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `any`
- `bool`
- `conn.fetch`
- `conn.fetchval`
- `float`
- `releases.setdefault`
- `request.app.state.pool.acquire`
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
| **checks** | `harness/checks/K03-hueco-declarado.sh:55`, `harness/checks/K05-control.bash:307`, `harness/checks/K05-latidos.sh:128`, `harness/checks/K05-latidos.sh:389` _(+7)_ | `harness/checks/K05-latidos.sh:2`, `harness/checks/K08-control.bash:6`, `harness/checks/K08-control.bash:40`, `harness/checks/K08-que-base.sh:6` _(+3)_ |
| **herramientas** | `tools/arranque/mide.sh:43` | `tools/vigia143.py:7` |
| **panel** | `static/js/07-decision-y-ciclos.js:387`, `static/js/07-decision-y-ciclos.js:438`, `static/js/07-decision-y-ciclos.js:550` | `static/js/05-mercado-y-precio.js:521` |
| **tests** | `tests/canales_que_fallan.py:185`, `tests/js/cab1_plazo.test.js:87`, `tests/js/vivo1_conexion.test.js:91`, `tests/nginx_casos.py:22` _(+31)_ | `tests/test_bot_r3.py:343`, `tests/test_bot_r3.py:345`, `tests/test_cobertura_proveedor.py:7`, `tests/test_deploy_health_gate.py:42` _(+12)_ |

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
| `app.db.heartbeat` | 1 | **14** | 62 ↑ | **14** | [impacto](../impacto/app-db.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.conexiones.plazas_dichas` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-conexiones.md) |
| `app.db._ingest_required_max_ages` | 6 | **0** | 14 ↑ | **6** | [impacto](../impacto/app-db.md) |
| `app.db.db_identity` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-db.md) |
| `app.db.estado_de_latido` | 8 | **0** | 14 ↑ | **8** | [impacto](../impacto/app-db.md) |
| `app.db.healthz_required_max_ages` | 2 | **0** | 14 ↑ | **2** | [impacto](../impacto/app-db.md) |
| `app.db.heartbeat_max_age` | 2 | **0** | 14 ↑ | **2** | [impacto](../impacto/app-db.md) |
| `app.db.required_heartbeat_failures` | 6 | **0** | 14 ↑ | **6** | [impacto](../impacto/app-db.md) |
| `app.rutas.operacion.health` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-rutas-operacion.md) |
| `app.rutas.operacion.latido_vigia` | 1 | **0** | 14 ↑ | **1** | [impacto](../impacto/app-rutas-operacion.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

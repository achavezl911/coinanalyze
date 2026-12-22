# `GET /api/cambios`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cambios_endpoint` · `app/rutas/cambios.py:92` (cuerpo hasta la 104) · decorador en la linea 91.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `desde` | `datetime | None` | `None` | no |
| `clases` | `str | None` | `None` | no |

## Campos que publica

17 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `ahora` | literal en app/rutas/cambios.py:83 |
| `cambios` | literal en app/rutas/cambios.py:83 |
| `clases` | literal en app/rutas/cambios.py:83 |
| `desde` | literal en app/rutas/cambios.py:83 |
| `mas` | literal en app/rutas/cambios.py:84 |
| `retirados` | literal en app/rutas/cambios.py:85 |
| `retirados.clase` | literal en app/rutas/cambios.py:85 |
| `retirados.escrito_en` | literal en app/rutas/cambios.py:85 |
| `retirados.hora` | literal en app/rutas/cambios.py:85 |
| `retirados.id` | literal en app/rutas/cambios.py:85 |
| `retirados.motivo` | literal en app/rutas/cambios.py:86 |
| `sin_mirar` | literal en app/rutas/cambios.py:87 |
| `sin_mirar.clase` | literal en app/rutas/cambios.py:57 |
| `sin_mirar.desde` | literal en app/rutas/cambios.py:57 |
| `sin_mirar.motivo` | literal en app/rutas/cambios.py:57 |
| `symbol` | literal en app/rutas/cambios.py:83 |
| `tope_por_hora` | literal en app/rutas/cambios.py:83 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `cambio` — `sql/schema.sql:4262`, 12 columnas
  - la llena `app.cambios_pasada.Pasada._moneda` (INSERT) — `app/cambios_pasada.py:118`
- `pipeline_heartbeat` — `sql/schema.sql:1484`, 5 columnas
  - la llena `app.db.heartbeat` (INSERT) — `app/db.py:526`
  - la llena `app.db.heartbeat_component` (INSERT) — `app/db.py:582`
  - la llena `app.db.heartbeat_shard` (INSERT) — `app/db.py:655`

## Funciones que la componen

18 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.cambios.clases_pedidas` — `app/rutas/cambios.py:36`
- `app.rutas.cambios.leer` — `app/rutas/cambios.py:61`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`

<details><summary>Alcanzables de forma indirecta (13)</summary>

- `app.cambios.contradicciones` — `app/cambios.py:886`
- `app.cambios.en_contra` — `app/cambios.py:873`
- `app.cambios.hhmm` — `app/cambios.py:798`
- `app.cambios.iso` — `app/cambios.py:236`
- `app.cambios.medido` — `app/cambios.py:865`
- `app.cambios.numero` — `app/cambios.py:802`
- `app.cambios.precio` — `app/cambios.py:807`
- `app.cambios.reparte` — `app/cambios.py:897`
- `app.cambios.texto` — `app/cambios.py:811`
- `app.cambios_pasada.lee_detalle` — `app/cambios_pasada.py:209`
- `app.rutas.cambios._hora` — `app/rutas/cambios.py:32`
- `app.rutas.cambios.sin_mirar` — `app/rutas/cambios.py:49`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (6)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `datetime.fromtimestamp`
- `inicio.timestamp`
- `int`
- `request.app.state.pool.acquire`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/cambios.py:101` | el propio handler |
| 422 | — | `app/rutas/cambios.py:44` | una funcion de su cierre |
| 422 | desde: falta la zona horaria (por ejemplo, 2026-12-22T00:00:00Z) | `app/rutas/cambios.py:96` | el propio handler |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | `tests/test_duenos_tabla_2_r1.py:53` | `tests/test_cambios_pasada.py:1` |

**No la llama el panel**, pero si 1 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['clases', 'desde', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-cambios.md`.

Que pregunta del trader contesta, a que familia de ventana pertenece y que
promete NO se derivan del codigo: se escriben a mano. Mientras no esten, esta
ruta esta descrita pero **no declarada**, y K88 la cuenta.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 69 | **0** | 0 | **69** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 35 | **0** | 0 | **35** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 26 | **0** | 12 ↑ | **26** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._explicit_as_of` | 27 | **0** | 0 | **27** | [impacto](../impacto/app-scalp_logic.md) |
| `app.cambios.iso` | 1 | **0** | 15 ↑ | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.contradicciones` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.en_contra` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.hhmm` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.medido` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.numero` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.precio` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.reparte` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.texto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios_pasada.lee_detalle` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios_pasada.md) |
| `app.rutas.cambios._hora` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| `app.rutas.cambios.cambios_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| `app.rutas.cambios.clases_pedidas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| `app.rutas.cambios.leer` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| `app.rutas.cambios.sin_mirar` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

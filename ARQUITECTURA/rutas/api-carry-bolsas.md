# `GET /api/carry/bolsas`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `carry_por_bolsa` · `app/rutas/funding.py:41` (cuerpo hasta la 48) · decorador en la linea 40.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `dias` | `Annotated[int, Query(ge=1, le=90)]` | `7` | no |

## Campos que publica

25 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `bolsas` | literal en app/funding_bolsas.py:434 |
| `clase` | literal en app/funding_bolsas.py:434 |
| `coste` | literal en app/funding_bolsas.py:435 |
| `coste.partes` | literal en app/funding_bolsas.py:435 |
| `coste.total_pb` | literal en app/funding_bolsas.py:435 |
| `dias` | literal en app/funding_bolsas.py:434 |
| `estudio` | literal en app/funding_bolsas.py:438 |
| `estudio.episodios` | literal en app/funding_bolsas.py:438 |
| `estudio.fuente` | literal en app/funding_bolsas.py:440 |
| `estudio.hacen_falta` | literal en app/funding_bolsas.py:439 |
| `estudio.ic95_pb` | literal en app/funding_bolsas.py:439 |
| `estudio.muestra` | literal en app/funding_bolsas.py:438 |
| `estudio.neto_7d_pb` | literal en app/funding_bolsas.py:438 |
| `estudio.sin_los_dos_mejores_pb` | literal en app/funding_bolsas.py:439 |
| `estudio.ventanas` | literal en app/funding_bolsas.py:438 |
| `frase` | literal en app/funding_bolsas.py:434 |
| `fuente` | literal en app/funding_bolsas.py:442 |
| `hora` | literal en app/funding_bolsas.py:442 |
| `no_incluye` | literal en app/funding_bolsas.py:441 |
| `regla` | literal en app/funding_bolsas.py:436 |
| `regla.origen` | literal en app/funding_bolsas.py:437 |
| `regla.que` | literal en app/funding_bolsas.py:436 |
| `regla.ventana_dias` | literal en app/funding_bolsas.py:436 |
| `sin_dato` | literal en app/funding_bolsas.py:434 |
| `symbol` | literal en app/funding_bolsas.py:434 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **cambiados, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `funding_pago` — `sql/schema.sql:4264`, 6 columnas
  - la llena `app.funding_pago.guarda` (INSERT) — `app/funding_pago.py:248`
- `funding_pago_correccion` — `sql/schema.sql:4279`, 6 columnas
  - la llena `app.funding_pago.guarda` (INSERT) — `app/funding_pago.py:256`

## Funciones que la componen

17 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.config.activo_pedido` — `app/config.py:154`
- `app.funding_bolsas.carry_bolsas` — `app/funding_bolsas.py:402`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (14)</summary>

- `app.funding_bolsas._cuenta` — `app/funding_bolsas.py:127`
- `app.funding_bolsas._dos` — `app/funding_bolsas.py:188`
- `app.funding_bolsas._es` — `app/funding_bolsas.py:184`
- `app.funding_bolsas._historia` — `app/funding_bolsas.py:290`
- `app.funding_bolsas._hora` — `app/funding_bolsas.py:176`
- `app.funding_bolsas._r` — `app/funding_bolsas.py:180`
- `app.funding_bolsas.atrasado` — `app/funding_bolsas.py:75`
- `app.funding_bolsas.corregidos` — `app/funding_bolsas.py:256`
- `app.funding_bolsas.historia_por_bolsa` — `app/funding_bolsas.py:316`
- `app.funding_bolsas.media_8h` — `app/funding_bolsas.py:94`
- `app.funding_bolsas.regla` — `app/funding_bolsas.py:111`
- `app.funding_bolsas.tocaba` — `app/funding_bolsas.py:69`
- `app.funding_bolsas.ventana` — `app/funding_bolsas.py:82`
- `app.funding_pago.intervalos` — `app/funding_pago.py:145`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (5)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Query`
- `conn.fetchval`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | — | `app/rutas/funding.py:46` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **herramientas** | `tools/dato_sintetico.py:93` | `tools/compara_rutas.py:114` |
| **tests** | `tests/test_compara_rutas.py:59`, `tests/test_duenos_tabla_2_r1.py:55`, `tests/test_duenos_tabla_2_r1.py:56`, `tests/test_rutas_mercado.py:57` | — |

**No la llama el panel**, pero si 5 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['dias', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-carry-bolsas.md`.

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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 37 | **0** | 0 | **37** | [impacto](../impacto/app-rutas-comun.md) |
| `app.config.activo_pedido` | 27 | **0** | 0 | **27** | [impacto](../impacto/app-config.md) |
| `app.funding_pago.intervalos` | 3 | **0** | 23 ↑ | **3** | [impacto](../impacto/app-funding_pago.md) |
| `app.funding_bolsas._dos` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._es` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._hora` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._r` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.atrasado` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.corregidos` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.media_8h` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.tocaba` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._cuenta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._historia` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.carry_bolsas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.historia_por_bolsa` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.regla` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.rutas.funding.carry_por_bolsa` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-funding.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

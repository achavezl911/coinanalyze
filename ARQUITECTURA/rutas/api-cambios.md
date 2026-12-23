# `GET /api/cambios`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `cambios_endpoint` · `app/rutas/cambios.py:132` (cuerpo hasta la 144) · decorador en la linea 131.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `desde` | `datetime | None` | `None` | no |
| `clases` | `str | None` | `None` | no |

## Campos que publica

18 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `ahora` | literal en app/rutas/cambios.py:123 |
| `cambios` | literal en app/rutas/cambios.py:123 |
| `clases` | literal en app/rutas/cambios.py:123 |
| `desde` | literal en app/rutas/cambios.py:123 |
| `mas` | literal en app/rutas/cambios.py:124 |
| `retirados` | literal en app/rutas/cambios.py:125 |
| `retirados.clase` | literal en app/rutas/cambios.py:125 |
| `retirados.escrito_en` | literal en app/rutas/cambios.py:125 |
| `retirados.hora` | literal en app/rutas/cambios.py:125 |
| `retirados.id` | literal en app/rutas/cambios.py:125 |
| `retirados.motivo` | literal en app/rutas/cambios.py:126 |
| `sin_mirar` | literal en app/rutas/cambios.py:127 |
| `sin_mirar.clase` | literal en app/rutas/cambios.py:77 |
| `sin_mirar.desde` | literal en app/rutas/cambios.py:77 |
| `sin_mirar.hasta` | literal en app/rutas/cambios.py:77 |
| `sin_mirar.motivo` | literal en app/rutas/cambios.py:78 |
| `symbol` | literal en app/rutas/cambios.py:123 |
| `tope_por_hora` | literal en app/rutas/cambios.py:123 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `cambio` — `sql/schema.sql:4262`, 12 columnas
  - la llena `app.cambios_pasada.Pasada._moneda` (INSERT) — `app/cambios_pasada.py:132`
- `cambio_estado` — `sql/schema.sql:4290`, 6 columnas
  - la llena `app.cambios_pasada.Pasada._moneda` (INSERT) — `app/cambios_pasada.py:140`
  - la llena `app.cambios_pasada.Pasada.vuelta_segura` (INSERT) — `app/cambios_pasada.py:145`
- `orderflow_cobertura` — `sql/schema.sql:3341`, 10 columnas
  - la llena `app.orderflow.repone_minuto` (INSERT) — `app/orderflow.py:1003`
  - la llena `app.orderflow.deshace_minutos` (UPDATE) — `app/orderflow.py:1040`
  - la llena `app.orderflow.deshace_minutos` (DELETE) — `app/orderflow.py:1047`
  - la llena `app.orderflow.declara_parada_anterior` (UPDATE) — `app/orderflow.py:1110`
  - la llena `app.orderflow._poda_vuelta` (DELETE) — `app/orderflow.py:1470`
  - la llena `app.orderflow.escribe_minutos` (INSERT) — `app/orderflow.py:899`
  - la llena `app.orderflow.vuelca` (UPDATE) — `app/orderflow.py:970`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `g.desde`
- `g.hasta`

## Funciones que la componen

27 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.cambios.clases_pedidas` — `app/rutas/cambios.py:52`
- `app.rutas.cambios.leer` — `app/rutas/cambios.py:100`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`

<details><summary>Alcanzables de forma indirecta (22)</summary>

- `app.cambios.bolsas` — `app/cambios.py:985`
- `app.cambios.contradicciones` — `app/cambios.py:1112`
- `app.cambios.cuanto` — `app/cambios.py:970`
- `app.cambios.el_dia` — `app/cambios.py:977`
- `app.cambios.en_contra` — `app/cambios.py:1099`
- `app.cambios.epoch` — `app/cambios.py:288`
- `app.cambios.hhmm` — `app/cambios.py:957`
- `app.cambios.horas` — `app/cambios.py:1061`
- `app.cambios.iso` — `app/cambios.py:284`
- `app.cambios.junta_silencios` — `app/cambios.py:1140`
- `app.cambios.lista` — `app/cambios.py:981`
- `app.cambios.medido` — `app/cambios.py:1091`
- `app.cambios.numero` — `app/cambios.py:961`
- `app.cambios.periodo` — `app/cambios.py:992`
- `app.cambios.precio` — `app/cambios.py:966`
- `app.cambios.que_paso_despues` — `app/cambios.py:1065`
- `app.cambios.reparte` — `app/cambios.py:1123`
- `app.cambios.texto` — `app/cambios.py:997`
- `app.rutas.cambios._hora` — `app/rutas/cambios.py:48`
- `app.rutas.cambios.despues` — `app/rutas/cambios.py:81`
- `app.rutas.cambios.sin_mirar` — `app/rutas/cambios.py:65`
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
| 422 | desde: falta la zona horaria (por ejemplo, 2026-12-22T00:00:00Z) | `app/rutas/cambios.py:136` | el propio handler |
| 422 | — | `app/rutas/cambios.py:141` | el propio handler |
| 422 | — | `app/rutas/cambios.py:60` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | `tests/test_duenos_tabla_2_r1.py:52`, `tests/test_duenos_tabla_2_r1.py:142` | `tests/test_cambios_pasada.py:1`, `tests/test_duenos_tabla_2_r1.py:48`, `tests/test_duenos_tabla_2_r1.py:140` |

**No la llama el panel**, pero si 2 linea(s) de codigo fuera de el.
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
| `app.cambios.bolsas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.contradicciones` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.cuanto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.el_dia` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.en_contra` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.epoch` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.hhmm` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.horas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.iso` | 1 | **0** | 1 ↑ | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.junta_silencios` | 1 | **0** | 1 ↑ | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.lista` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.medido` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.numero` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.periodo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.precio` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.que_paso_despues` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.reparte` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.cambios.texto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-cambios.md) |
| `app.rutas.cambios._hora` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| `app.rutas.cambios.cambios_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| `app.rutas.cambios.clases_pedidas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-cambios.md) |
| _… y 3 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

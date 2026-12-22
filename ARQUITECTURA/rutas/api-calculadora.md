# `GET /api/calculadora`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `calculadora` · `app/rutas/calculadora.py:61` (cuerpo hasta la 87) · decorador en la linea 60.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `lado` | `str` | — | si |
| `entrada` | `str` | — | si |
| `stop` | `str` | — | si |
| `riesgo` | `str` | — | si |
| `apalancamiento` | `str` | — | si |
| `horas` | `str` | — | si |
| `tamano` | `str | None` | `None` | no |

## Campos que publica

**PENDIENTE · no se ha podido derivar ni un campo.**

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- devuelve la variable 'v', cuyo contenido no se resuelve estaticamente
- el valor devuelto es un DictComp, que no se analiza estaticamente
- la respuesta pasa por a_json(), que no se puede seguir
- devuelve la variable 'x', cuyo contenido no se resuelve estaticamente
- la respuesta pasa por float(), que no se puede seguir
- el valor devuelto es un JoinedStr, que no se analiza estaticamente
- la respuesta la construye una llamada(), que no se resuelve en el arbol

Forma de la respuesta segun el AST: lista, lista de objetos.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `derivados_vivo` — `sql/schema.sql:3607`, 10 columnas
  - la llena `app.derivados.escribe` (INSERT) — `app/derivados.py:600`

## Funciones que la componen

16 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.calculadora.a_json` — `app/calculadora.py:476`
- `app.calculadora.calcula` — `app/calculadora.py:373`
- `app.config.activo_pedido` — `app/config.py:154`
- `app.rutas.calculadora.funding_de` — `app/rutas/calculadora.py:41`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (11)</summary>

- `app.calculadora._aviso_liquidacion` — `app/calculadora.py:318`
- `app.calculadora._dice_pasada` — `app/calculadora.py:310`
- `app.calculadora._es` — `app/calculadora.py:131`
- `app.calculadora._funding` — `app/calculadora.py:354`
- `app.calculadora._sigmas` — `app/calculadora.py:346`
- `app.calculadora.intervalo_medido` — `app/calculadora.py:190`
- `app.calculadora.lado_pedido` — `app/calculadora.py:156`
- `app.calculadora.numero` — `app/calculadora.py:139`
- `app.calculadora.origenes` — `app/calculadora.py:453`
- `app.calculadora.pagos_dentro` — `app/calculadora.py:179`
- `app.calculadora.tramo_de` — `app/calculadora.py:164`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (11)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `LOGGER.warning`
- `asyncio.timeout`
- `datetime.now`
- `len`
- `request.app.state.pool.acquire`
- `request.query_params.getlist`
- `sorted`
- `str`
- `type`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/calculadora.py:69` | el propio handler |
| 422 | — | `app/rutas/calculadora.py:72` | el propio handler |
| 422 | — | `app/rutas/calculadora.py:78` | el propio handler |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | — | `harness/checks/K20-cincoxx.sh:123` |
| **herramientas** | — | `tools/compara_rutas.py:84` |

**Nadie la llama.** Sus 2 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['apalancamiento', 'entrada', 'horas', 'lado', 'riesgo', 'stop', 'symbol', 'tamano']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-calculadora.md`.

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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 35 | **0** | 0 | **35** | [impacto](../impacto/app-rutas-comun.md) |
| `app.config.activo_pedido` | 25 | **0** | 0 | **25** | [impacto](../impacto/app-config.md) |
| `app.calculadora._aviso_liquidacion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora._dice_pasada` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora._es` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora._funding` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora._sigmas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.a_json` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.calcula` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.intervalo_medido` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.lado_pedido` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.numero` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.origenes` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.pagos_dentro` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.calculadora.tramo_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-calculadora.md) |
| `app.rutas.calculadora.calculadora` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-calculadora.md) |
| `app.rutas.calculadora.funding_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-calculadora.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

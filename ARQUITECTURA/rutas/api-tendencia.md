# `GET /api/tendencia`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `tendencia_endpoint` · `app/rutas/estructura.py:651` (cuerpo hasta la 656) · decorador en la linea 650.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `marcos` | `str` | `'3m,9m,15m,1h,4h,8h,1d,3d,9d'` | no |

## Campos que publica

9 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `aviso` | literal en app/tendencia.py:567 |
| `definiciones` | literal en app/tendencia.py:569 |
| `generado` | literal en app/tendencia.py:566 |
| `marcos` | literal en app/tendencia.py:571 |
| `medido_fuente` | literal en app/tendencia.py:570 |
| `medido_fuente.monedas` | literal en app/tendencia.py:570 |
| `medido_fuente.tablas` | literal en app/tendencia.py:570 |
| `metodo_lectura` | literal en app/tendencia.py:568 |
| `symbol` | literal en app/tendencia.py:565 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `tendencia_giro` — `sql/schema.sql:4261`, 14 columnas
  - la llena `app.tendencia_registro.Registro.vuelta` (INSERT) — `app/tendencia_registro.py:64`

## Funciones que la componen

13 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`
- `app.tendencia.leer` — `app/tendencia.py:547`

<details><summary>Alcanzables de forma indirecta (9)</summary>

- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`
- `app.tendencia._cuenta` — `app/tendencia.py:502`
- `app.tendencia._definicion` — `app/tendencia.py:517`
- `app.tendencia._iso` — `app/tendencia.py:466`
- `app.tendencia._recorrido` — `app/tendencia.py:470`
- `app.tendencia._ultimo_cambio` — `app/tendencia.py:477`
- `app.tendencia._vela` — `app/tendencia.py:496`
- `app.tendencia.marcos_pedidos` — `app/tendencia.py:537`
- `app.tendencia.piezas_de` — `app/tendencia.py:130`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | — | `app/tendencia.py:540` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **herramientas** | — | `tools/genera_tendencia_medido.py:2` |

**Nadie la llama.** Sus 1 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['marcos', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-tendencia.md`.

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
| `app.rutas.estructura.tendencia_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.tendencia._cuenta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia._definicion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia._iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia._recorrido` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia._ultimo_cambio` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia._vela` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia.leer` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia.marcos_pedidos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |
| `app.tendencia.piezas_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-tendencia.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

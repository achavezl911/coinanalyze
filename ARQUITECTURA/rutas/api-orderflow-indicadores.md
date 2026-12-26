# `GET /api/orderflow/indicadores`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `orderflow_indicadores` · `app/rutas/orderflow.py:169` (cuerpo hasta la 180) · decorador en la linea 168.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `desde` | `str | None` | `None` | no |
| `hasta` | `str | None` | `None` | no |
| `marco` | `str` | `'1m'` | no |

## Campos que publica

1 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/comun.py:181 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **respuesta, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

_ninguna consulta SQL literal en el cierre de esta ruta._

## Funciones que la componen

5 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._orderflow` — `app/rutas/comun.py:170`
- `app.rutas.comun.ventana_por_defecto` — `app/rutas/comun.py:187`

<details><summary>Alcanzables de forma indirecta (3)</summary>

- `app.config.activo_pedido` — `app/config.py:154`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:146`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:153`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:162` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:180` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K108-orderflow.py:1078`, `harness/checks/K112-banco.py:138`, `harness/checks/K112-control.bash:178`, `harness/checks/K112-control.bash:251` _(+6)_ | `harness/checks/K120-banco.py:20`, `harness/checks/K120-las-liquidaciones-en-el-precio.sh:7`, `harness/checks/K120-liq.py:4` |
| **herramientas** | `tools/compara_rutas.py:97` | — |
| **tests** | `tests/js/flujo_ind_refresco.test.js:16`, `tests/js/pag1_01.test.js:20`, `tests/test_fin1_bancos.py:95`, `tests/test_fin1_bancos.py:162` | `tests/test_hue1_liquidaciones.py:68`, `tests/test_lr7_barrido.py:2`, `tests/test_orderflow_l41r_corte.py:2`, `tests/test_orderflow_l41r_jueces.py:1` _(+2)_ |

**No la llama el panel**, pero si 15 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['desde', 'hasta', 'marco', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-orderflow-indicadores.md`.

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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 32 | **0** | 0 | **32** | [impacto](../impacto/app-rutas-comun.md) |
| `app.config.activo_pedido` | 24 | **0** | 0 | **24** | [impacto](../impacto/app-config.md) |
| `app.rutas.comun._orderflow` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.ventana_por_defecto` | 13 | **0** | 0 | **13** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.orderflow.orderflow_indicadores` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-orderflow.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

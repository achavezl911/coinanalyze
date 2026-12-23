# `GET /api/base/trimestrales`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `base_de_trimestrales` · `app/rutas/funding.py:30` (cuerpo hasta la 37) · decorador en la linea 29.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

24 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `clase` | literal en app/funding_bolsas.py:533 |
| `contratos` | literal en app/funding_bolsas.py:531 |
| `desde` | literal en app/funding_bolsas.py:533 |
| `desvios_del_perpetuo` | literal en app/funding_bolsas.py:532 |
| `desvios_del_perpetuo.bolsas` | literal en app/funding_bolsas.py:456 |
| `desvios_del_perpetuo.clase` | literal en app/funding_bolsas.py:458 |
| `desvios_del_perpetuo.fuente` | literal en app/funding_bolsas.py:460 |
| `desvios_del_perpetuo.motivo` | literal en app/funding_bolsas.py:457 |
| `desvios_del_perpetuo.muestra` | literal en app/funding_bolsas.py:458 |
| `desvios_del_perpetuo.nota` | literal en app/funding_bolsas.py:459 |
| `desvios_del_perpetuo.que` | literal en app/funding_bolsas.py:455 |
| `frase` | literal en app/funding_bolsas.py:533 |
| `fuente` | literal en app/funding_bolsas.py:534 |
| `funding_anual_pct` | literal en app/funding_bolsas.py:531 |
| `hora` | literal en app/funding_bolsas.py:538 |
| `n_dias` | literal en app/funding_bolsas.py:533 |
| `perpetuo` | literal en app/funding_bolsas.py:532 |
| `perpetuo.base_contado_pct` | asignado en app/funding_bolsas.py:482 |
| `perpetuo.base_indice_pct` | asignado en app/funding_bolsas.py:474 |
| `perpetuo.contado_edad_s` | asignado en app/funding_bolsas.py:479 |
| `perpetuo.motivos` | literal en app/funding_bolsas.py:470 |
| `sin_dato` | literal en app/funding_bolsas.py:533 |
| `symbol` | literal en app/funding_bolsas.py:531 |
| `unidades` | literal en app/funding_bolsas.py:536 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **cambiados, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `derivados_vivo` — `sql/schema.sql:3609`, 10 columnas
  - la llena `app.derivados.escribe` (INSERT) — `app/derivados.py:658`
- `funding_pago` — `sql/schema.sql:4264`, 6 columnas
  - la llena `app.funding_pago.guarda` (INSERT) — `app/funding_pago.py:248`
- `funding_pago_correccion` — `sql/schema.sql:4279`, 6 columnas
  - la llena `app.funding_pago.guarda` (INSERT) — `app/funding_pago.py:256`
- `spot_trades_realtime` — `sql/schema.sql:329`, 11 columnas
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:429`
  - la llena `app.ws_collector.flush_realtime` (INSERT) — `app/ws_collector.py:449`

## Funciones que la componen

20 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.config.activo_pedido` — `app/config.py:154`
- `app.funding_bolsas.base_trimestrales` — `app/funding_bolsas.py:486`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (17)</summary>

- `app.funding_bolsas._desvios` — `app/funding_bolsas.py:452`
- `app.funding_bolsas._dos` — `app/funding_bolsas.py:188`
- `app.funding_bolsas._es` — `app/funding_bolsas.py:184`
- `app.funding_bolsas._hora` — `app/funding_bolsas.py:176`
- `app.funding_bolsas._junta` — `app/funding_bolsas.py:194`
- `app.funding_bolsas._perpetuo` — `app/funding_bolsas.py:464`
- `app.funding_bolsas._r` — `app/funding_bolsas.py:180`
- `app.funding_bolsas.atrasado` — `app/funding_bolsas.py:75`
- `app.funding_bolsas.completa` — `app/funding_bolsas.py:61`
- `app.funding_bolsas.corregidos` — `app/funding_bolsas.py:256`
- `app.funding_bolsas.media_8h` — `app/funding_bolsas.py:94`
- `app.funding_bolsas.pagos_por_bolsa` — `app/funding_bolsas.py:249`
- `app.funding_bolsas.tocaba` — `app/funding_bolsas.py:69`
- `app.funding_bolsas.vencimiento` — `app/funding_bolsas.py:155`
- `app.funding_bolsas.ventana` — `app/funding_bolsas.py:82`
- `app.funding_pago.intervalos` — `app/funding_pago.py:145`
- `app.scalp_logic.basis_quality` — `app/scalp_logic.py:231`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `conn.fetchval`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | — | `app/rutas/funding.py:35` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **herramientas** | `tools/dato_sintetico.py:92`, `tools/dato_sintetico.py:93` | `tools/compara_rutas.py:114` |
| **tests** | `tests/test_compara_rutas.py:59`, `tests/test_duenos_tabla_2_r1.py:53`, `tests/test_duenos_tabla_2_r1.py:54`, `tests/test_duenos_tabla_2_r1.py:55` _(+2)_ | — |

**No la llama el panel**, pero si 8 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `perpetuo.contado_edad_s`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-base-trimestrales.md`.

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
| `app.scalp_logic.basis_quality` | 12 | **0** | 11 ↑ | **12** | [impacto](../impacto/app-scalp_logic.md) |
| `app.funding_bolsas._dos` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._es` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._hora` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._r` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.atrasado` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.corregidos` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.media_8h` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.tocaba` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._junta` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.completa` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.pagos_por_bolsa` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._desvios` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas._perpetuo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.base_trimestrales` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.funding_bolsas.vencimiento` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-funding_bolsas.md) |
| `app.rutas.funding.base_de_trimestrales` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-funding.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

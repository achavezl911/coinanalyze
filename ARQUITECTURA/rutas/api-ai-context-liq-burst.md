# `GET /api/ai/context/liq-burst`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `ai_context_liq_burst` · `app/rutas/operacion.py:152` (cuerpo hasta la 162) · decorador en la linea 151.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbols` | `str | None` | `None` | no |

## Campos que publica

4 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `generated_at` | literal en app/rutas/operacion.py:162 |
| `symbols` | literal en app/rutas/operacion.py:162 |
| `symbols.liq_burst` | literal en app/rutas/operacion.py:161 |
| `symbols.symbol` | literal en app/rutas/operacion.py:161 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `liquidations_realtime` — `sql/schema.sql:440`, 9 columnas
  - la llena `app.datos.liquidations_realtime.inserta` (INSERT) — `app/datos/liquidations_realtime.py:17`
  - la llena `app.datos.liquidations_realtime.restaura` (INSERT) — `app/datos/liquidations_realtime.py:26`
- `market_feed_health` — `sql/schema.sql:1521`, 7 columnas
  - la llena `app.datos.market_feed_health.latido_agregado` (UPDATE) — `app/datos/market_feed_health.py:139`
  - la llena `app.datos.market_feed_health.conectado` (INSERT) — `app/datos/market_feed_health.py:17`
  - la llena `app.datos.market_feed_health.no_sano` (INSERT) — `app/datos/market_feed_health.py:33`
  - la llena `app.datos.market_feed_health.agregado` (INSERT) — `app/datos/market_feed_health.py:75`

## Funciones que la componen

12 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.scalp_logic.liquidation_burst` — `app/scalp_logic.py:1796`

<details><summary>Alcanzables de forma indirecta (10)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.align_down` — `app/data_gaps.py:241`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.liq_escucha._lectura` — `app/liq_escucha.py:90`
- `app.liq_escucha._silencios` — `app/liq_escucha.py:29`
- `app.liq_escucha._tramos` — `app/liq_escucha.py:113`
- `app.liq_escucha._une` — `app/liq_escucha.py:78`
- `app.liq_escucha.rafaga` — `app/liq_escucha.py:119`
- `app.liq_escucha.sin_oir` — `app/liq_escucha.py:108`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (9)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `conn.fetch`
- `conn.transaction`
- `datetime.now`
- `dict.fromkeys`
- `list`
- `request.app.state.pool.acquire`
- `s.strip`
- `symbols.split`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | `tests/test_bot_avliq.py:126`, `tests/test_bot_avliq.py:144`, `tests/test_bot_avliq.py:264`, `tests/test_bot_avliq.py:290` _(+1)_ | `tests/test_rutas_mercado.py:56` |

**No la llama el panel**, pero si 5 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['symbols']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `generated_at`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-ai-context-liq-burst.md`.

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
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._aware_utc` | 21 | **0** | 19 ↑ | **21** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 16 | **0** | 19 ↑ | **16** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.align_down` | 16 | **0** | 0 | **16** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.declared_gap_windows` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-data_gaps.md) |
| `app.liq_escucha._lectura` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._silencios` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._tramos` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._une` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha.rafaga` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha.sin_oir` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-liq_escucha.md) |
| `app.scalp_logic.liquidation_burst` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.operacion.ai_context_liq_burst` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-operacion.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

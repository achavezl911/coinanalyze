# `GET /api/scalp/liquidations`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `scalp_liquidations` · `app/rutas/scalp.py:254` (cuerpo hasta la 257) · decorador en la linea 253.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

3 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `matrix` | literal en app/scalp_logic.py:5349 |
| `recent` | literal en app/scalp_logic.py:5349 |
| `symbol` | literal en app/scalp_logic.py:5349 |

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

11 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:28`
- `app.scalp_logic.scalp_liquidations` — `app/scalp_logic.py:5292`

<details><summary>Alcanzables de forma indirecta (9)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:206`
- `app.liq_escucha._lectura` — `app/liq_escucha.py:90`
- `app.liq_escucha._silencios` — `app/liq_escucha.py:29`
- `app.liq_escucha._tramos` — `app/liq_escucha.py:113`
- `app.liq_escucha._une` — `app/liq_escucha.py:78`
- `app.liq_escucha.por_ventana` — `app/liq_escucha.py:139`
- `app.liq_escucha.ventana` — `app/liq_escucha.py:152`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:33` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:158`, `harness/checks/K43-foto-unica.sh:227`, `harness/checks/K80-la-matriz-cambia-de-universo.sh:171`, `harness/checks/K80-la-matriz-cambia-de-universo.sh:172` _(+1)_ | — |
| **panel-sobre** | `static/js/07-decision-y-ciclos.js:522` | — |
| **tests** | `tests/canales_que_fallan.py:185`, `tests/pool1_carga.py:35` | — |

**La llama el panel: es superficie de producto.**

**Pero NO con una peticion propia:** su dato llega dentro de `/api/ai/context`,
en la clave que `K43` le declara en su tabla `PAREJAS`. Al depurar eso importa:
**no busques una peticion suya en el log de nginx**, no la hay -la del sobre las
trae todas-, y su instante es el `generated_at` del sobre y no uno propio.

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

**Declarada** en [`declarada/api-scalp-liquidations.md`](../declarada/api-scalp-liquidations.md) — pregunta del trader,
familia de ventana decidida, promesa y superficie, cada una con su cita.

## Radio de impacto

El radio por tabla va con **dos numeros**: `k=0` es lo que la funcion escribe ella
misma (**exacto**) y `k<=2` sube por los llamadores (**cota superior declarada**;
lo que este mas arriba no se afirma).

Las funciones de esta ruta, y a cuantas rutas MAS llega cada una. Un numero alto
significa que ese arreglo de dos lineas no es de dos lineas:

| funcion | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto | detalle |
|---|---|---|---|---|---|
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._validated_window` | 17 | **0** | 37 ↑ | **17** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._aware_utc` | 22 | **0** | 19 ↑ | **22** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.declared_gap_windows` | 12 | **0** | 0 | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.liq_escucha._lectura` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._silencios` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._tramos` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha._une` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha.por_ventana` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-liq_escucha.md) |
| `app.liq_escucha.ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-liq_escucha.md) |
| `app.scalp_logic.scalp_liquidations` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.scalp.scalp_liquidations` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-scalp.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

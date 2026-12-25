# `GET /api/flow/spot-vs-perp`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `flow_spot_vs_perp` · `app/rutas/contexto.py:264` (cuerpo hasta la 288) · decorador en la linea 263.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'4hour'` | no |
| `days` | `Annotated[int, Query(ge=1, le=730)]` | `90` | no |
| `desde` | `str | None` | `None` | no |
| `hasta` | `str | None` | `None` | no |

## Campos que publica

12 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `buckets` | literal en app/scalp_logic.py:5608 |
| `buckets_with_both_legs` | literal en app/scalp_logic.py:5609 |
| `coverage_pct` | literal en app/scalp_logic.py:5610 |
| `interval` | literal en app/scalp_logic.py:5606 |
| `reason` | literal en app/scalp_logic.py:5534 |
| `rows` | literal en app/scalp_logic.py:5613 |
| `spot_symbol` | literal en app/scalp_logic.py:5604 |
| `state_counts` | literal en app/scalp_logic.py:5612 |
| `status` | literal en app/scalp_logic.py:5611 |
| `symbol` | literal en app/scalp_logic.py:5603 |
| `unit` | literal en app/scalp_logic.py:5607 |
| `venue` | literal en app/scalp_logic.py:5605 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`

## Funciones que la componen

9 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun.declara_ventana` — `app/rutas/comun.py:408`
- `app.rutas.comun.fin_servido` — `app/rutas/comun.py:398`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.comun.ventana_pedida` — `app/rutas/comun.py:365`
- `app.scalp_logic.spot_perp_flow` — `app/scalp_logic.py:5513`

<details><summary>Alcanzables de forma indirecta (4)</summary>

- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:992`
- `app.scalp_logic.flow_confirmation` — `app/scalp_logic.py:4303`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `Query`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | hace falta «desde» | `app/rutas/comun.py:382` | una funcion de su cierre |
| 422 | «hasta» sin «desde» no acota nada | `app/rutas/comun.py:385` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:390` | una funcion de su cierre |
| 422 | desde/hasta necesitan zona horaria explicita | `app/rutas/comun.py:392` | una funcion de su cierre |
| 422 | hasta tiene que ser posterior a desde | `app/rutas/comun.py:394` | una funcion de su cierre |
| 422 | interval debe ser 4hour o daily: son los que Coinalyze sirve con historia | `app/rutas/contexto.py:279` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | — | `tests/test_l35_fin_de_ventana.py:5`, `tests/test_p0_data_integrity.py:118` |

**Nadie la llama.** Sus 2 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **2** — pide ['days', 'interval']: coverage de su propia serie.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**Declarada** en [`declarada/api-flow-spot-vs-perp.md`](../declarada/api-flow-spot-vs-perp.md) — pregunta del trader,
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
| `app.datos.ohlcv.tabla_finales` | 18 | **0** | 52 ↑ | **18** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.as_float` | 37 | **0** | 11 ↑ | **37** | [impacto](../impacto/app-scalp_logic.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.scalp_logic.flow_confirmation` | 10 | **0** | 0 | **10** | [impacto](../impacto/app-scalp_logic.md) |
| `app.rutas.comun.ventana_pedida` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.declara_ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.fin_servido` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.contexto.flow_spot_vs_perp` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |
| `app.scalp_logic.spot_perp_flow` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-scalp_logic.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

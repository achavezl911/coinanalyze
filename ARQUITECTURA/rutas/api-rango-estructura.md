# `GET /api/rango/estructura`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `rango_estructura` · `app/rutas/estructura.py:368` (cuerpo hasta la 391) · decorador en la linea 367.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `desde` | `str` | — | si |
| `hasta` | `str | None` | `None` | no |

## Campos que publica

13 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rango.py:426 |
| `control` | literal en app/rango.py:422 |
| `fin_abierto` | literal en app/rango.py:423 |
| `pruebas` | literal en app/rango.py:424 |
| `symbol` | literal en app/rango.py:420 |
| `ventana` | literal en app/rango.py:421 |
| `veredicto` | literal en app/rango.py:425 |
| `veredicto.estructura` | literal en app/rango.py:395 |
| `veredicto.no_es_prediccion` | literal en app/rango.py:402 |
| `veredicto.porque` | literal en app/rango.py:396 |
| `veredicto.pruebas_que_votan` | literal en app/rango.py:397 |
| `veredicto.pruebas_totales` | literal en app/rango.py:398 |
| `veredicto.reparto` | literal en app/rango.py:399 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `funding_rate` — `sql/schema.sql:247`, 7 columnas
  - la llena `app.datos.funding_rate.upsert` (INSERT) — `app/datos/funding_rate.py:16`
  - la llena `app.datos.funding_rate.retencion` (DELETE) — `app/datos/funding_rate.py:26`
- `liquidations` — `sql/schema.sql:275`, 5 columnas
  - la llena `app.datos.liquidations.upsert` (INSERT) — `app/datos/liquidations.py:16`
  - la llena `app.datos.liquidations.retencion` (DELETE) — `app/datos/liquidations.py:23`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`
- `open_interest` — `sql/schema.sql:184`, 7 columnas
  - la llena `app.datos.open_interest.upsert` (INSERT) — `app/datos/open_interest.py:16`
  - la llena `app.datos.open_interest.repone` (INSERT) — `app/datos/open_interest.py:27`
  - la llena `app.datos.open_interest.quita` (DELETE) — `app/datos/open_interest.py:35`
  - la llena `app.datos.open_interest.retencion` (DELETE) — `app/datos/open_interest.py:43`
- `spot_trades_agg` — `sql/schema.sql:299`, 15 columnas
  - la llena `app.datos.spot_trades_agg.repone_cortos_de_60` (UPDATE) — `app/datos/spot_trades_agg.py:109`
  - la llena `app.datos.spot_trades_agg.da_por_enteros` (UPDATE) — `app/datos/spot_trades_agg.py:123`
  - la llena `app.datos.spot_trades_agg.devuelve` (DELETE) — `app/datos/spot_trades_agg.py:130`
  - la llena `app.datos.spot_trades_agg.devuelve` (INSERT) — `app/datos/spot_trades_agg.py:132`
  - la llena `app.datos.spot_trades_agg.retencion` (DELETE) — `app/datos/spot_trades_agg.py:135`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:22`
  - la llena `app.datos.spot_trades_agg.escribe_minuto` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:50`
  - la llena `app.datos.spot_trades_agg.repone` (INSERT) — `app/datos/spot_trades_agg.py:86`

## Funciones que la componen

21 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rango.estructura_de_rango` — `app/rango.py:407`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:153`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`
- `app.rutas.comun.ventana_pedida` — `app/rutas/comun.py:365`

<details><summary>Alcanzables de forma indirecta (17)</summary>

- `app.metrics.cobertura_suficiente` — `app/metrics.py:58`
- `app.metrics.optional_finite` — `app/metrics.py:104`
- `app.metrics.segundos_cubiertos_sql` — `app/metrics.py:49`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`
- `app.oi_monedas.precio_de_barra_sql` — `app/oi_monedas.py:74`
- `app.rango._hechos` — `app/rango.py:331`
- `app.rango._minutos` — `app/rango.py:105`
- `app.rango._minutos_esperados` — `app/rango.py:64`
- `app.rango._oido` — `app/rango.py:79`
- `app.rango._prueba` — `app/rango.py:185`
- `app.rango._pruebas` — `app/rango.py:189`
- `app.rango._redondea` — `app/rango.py:85`
- `app.rango._sobre_minutos` — `app/rango.py:71`
- `app.rango._ventana` — `app/rango.py:110`
- `app.rango._veredicto` — `app/rango.py:352`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `WS_SYMBOL_MAP.get`
- `request.app.state.pool.acquire`
- `selected.split`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:162` | una funcion de su cierre |
| 422 | hace falta «desde» | `app/rutas/comun.py:382` | una funcion de su cierre |
| 422 | «hasta» sin «desde» no acota nada | `app/rutas/comun.py:385` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:390` | una funcion de su cierre |
| 422 | desde/hasta necesitan zona horaria explicita | `app/rutas/comun.py:392` | una funcion de su cierre |
| 422 | hasta tiene que ser posterior a desde | `app/rutas/comun.py:394` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K20-control.bash:70`, `harness/checks/K43-foto-unica.sh:168`, `harness/checks/K43-foto-unica.sh:462` | `harness/checks/K20-control.bash:5`, `harness/checks/K20-rellena.py:7`, `harness/checks/K43-foto-unica.sh:98` |
| **panel** | `static/js/07-decision-y-ciclos.js:368`, `static/js/10-contexto-y-estructura.js:718` | — |
| **tests** | `tests/test_funding_una_sola_escala.py:89` | `tests/test_cab1_oido.py:50`, `tests/test_funding_una_sola_escala.py:13`, `tests/test_l35_fin_de_ventana.py:5`, `tests/test_l35_fin_de_ventana.py:154` _(+2)_ |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['desde', 'hasta', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-rango-estructura.md`.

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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.metrics.optional_finite` | 25 | **0** | 9 ↑ | **25** | [impacto](../impacto/app-metrics.md) |
| `app.metrics.cobertura_suficiente` | 22 | **0** | 9 ↑ | **22** | [impacto](../impacto/app-metrics.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.precio_de_barra_sql` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-oi_monedas.md) |
| `app.metrics.segundos_cubiertos_sql` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-metrics.md) |
| `app.rutas.comun.ventana_pedida` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rango._hechos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._minutos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._minutos_esperados` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._oido` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._prueba` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._pruebas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._redondea` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._sobre_minutos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._ventana` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango._veredicto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rango.estructura_de_rango` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rango.md) |
| `app.rutas.estructura.rango_estructura` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

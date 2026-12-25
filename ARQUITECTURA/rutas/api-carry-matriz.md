# `GET /api/carry/matriz`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `carry_matriz` · `app/rutas/contexto.py:96` (cuerpo hasta la 111) · decorador en la linea 95.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `dias` | `Annotated[int, Query(ge=2, le=90)]` | `15` | no |

## Campos que publica

18 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/carry.py:246 |
| `cobertura` | literal en app/carry.py:232 |
| `cobertura.celdas_esperadas` | literal en app/carry.py:233 |
| `cobertura.celdas_sin_funding` | literal en app/carry.py:234 |
| `cobertura.celdas_sin_oi` | literal en app/carry.py:235 |
| `cobertura.nota` | literal en app/carry.py:238 |
| `coste` | literal en app/carry.py:213 |
| `coverage` | literal en app/carry.py:222 |
| `coverage.served_window` | literal en app/carry.py:223 |
| `desde` | literal en app/carry.py:211 |
| `dias_pedidos` | literal en app/carry.py:209 |
| `dias_servidos` | literal en app/carry.py:210 |
| `funding_por_dia` | literal en app/carry.py:214 |
| `hasta` | literal en app/carry.py:212 |
| `oi_por_dia` | literal en app/carry.py:215 |
| `simbolos` | literal en app/carry.py:208 |
| `sin_dato` | literal en app/carry.py:216 |
| `unidades` | literal en app/carry.py:245 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 38 columnas
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:1228`
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:398`
  - la llena `app.daily_agg.pon_spot_de_sesion` (UPDATE) — `app/daily_agg.py:601`
  - la llena `app.daily_agg.pon_sesion` (UPDATE) — `app/daily_agg.py:640`

## Funciones que la componen

16 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.carry.matriz_de_carry` — `app/carry.py:101`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:151`

<details><summary>Alcanzables de forma indirecta (14)</summary>

- `app.carry._iso` — `app/carry.py:69`
- `app.carry._pct` — `app/carry.py:65`
- `app.carry.coste_de_carry` — `app/carry.py:73`
- `app.carry.quien_paga` — `app/carry.py:90`
- `app.daily_agg._coverage_complete` — `app/daily_agg.py:128`
- `app.daily_agg._expected_session_samples` — `app/daily_agg.py:119`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.metrics.session_bounds` — `app/metrics.py:75`
- `app.oi_monedas._finito` — `app/oi_monedas.py:26`
- `app.oi_monedas.cambio_de_sesion` — `app/oi_monedas.py:51`
- `app.oi_monedas.cambio_pct` — `app/oi_monedas.py:44`
- `app.oi_monedas.monedas` — `app/oi_monedas.py:36`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `list`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:160` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-control.bash:147`, `harness/checks/K43-foto-unica.sh:167`, `harness/checks/K43-foto-unica.sh:470` | `harness/checks/K43-control.bash:142`, `harness/checks/K43-foto-unica.sh:88`, `harness/checks/K43-foto-unica.sh:467` |
| **herramientas** | `tools/compara_rutas.py:112`, `tools/dato_sintetico.py:64` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:362` | `static/js/10-contexto-y-estructura.js:375` |
| **panel-html** | — | `static/index.html:243` |
| **tests** | `tests/test_compara_rutas.py:56`, `tests/test_compara_rutas.py:137`, `tests/test_compara_rutas.py:164`, `tests/test_contrato_rutas.py:74` _(+2)_ | `tests/js/heatmap_celda.test.js:25`, `tests/test_compara_rutas.py:309`, `tests/test_contrato_rutas.py:22` |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['dias']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`
- `coverage.served_window`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-carry-matriz.md`.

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
| `app.metrics.session_bounds` | 6 | **0** | 55 ↑ | **6** | [impacto](../impacto/app-metrics.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.oi_monedas.cambio_pct` | 21 | **0** | 15 ↑ | **21** | [impacto](../impacto/app-oi_monedas.md) |
| `app.oi_monedas.monedas` | 20 | **0** | 15 ↑ | **20** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps._aware_utc` | 20 | **0** | 19 ↑ | **20** | [impacto](../impacto/app-data_gaps.md) |
| `app.daily_agg._coverage_complete` | 1 | **0** | 28 ↑ | **1** | [impacto](../impacto/app-daily_agg.md) |
| `app.daily_agg._expected_session_samples` | 1 | **0** | 28 ↑ | **1** | [impacto](../impacto/app-daily_agg.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 19 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.oi_monedas._finito` | 22 | **0** | 0 | **22** | [impacto](../impacto/app-oi_monedas.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.oi_monedas.cambio_de_sesion` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-oi_monedas.md) |
| `app.carry._iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry._pct` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.coste_de_carry` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.matriz_de_carry` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.quien_paga` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.rutas.contexto.carry_matriz` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

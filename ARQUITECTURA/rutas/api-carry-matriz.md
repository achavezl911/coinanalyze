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
| `as_of` | literal en app/carry.py:250 |
| `cobertura` | literal en app/carry.py:236 |
| `cobertura.celdas_esperadas` | literal en app/carry.py:237 |
| `cobertura.celdas_sin_funding` | literal en app/carry.py:238 |
| `cobertura.celdas_sin_oi` | literal en app/carry.py:239 |
| `cobertura.nota` | literal en app/carry.py:242 |
| `coste` | literal en app/carry.py:217 |
| `coverage` | literal en app/carry.py:226 |
| `coverage.served_window` | literal en app/carry.py:227 |
| `desde` | literal en app/carry.py:215 |
| `dias_pedidos` | literal en app/carry.py:213 |
| `dias_servidos` | literal en app/carry.py:214 |
| `funding_por_dia` | literal en app/carry.py:218 |
| `hasta` | literal en app/carry.py:216 |
| `oi_por_dia` | literal en app/carry.py:219 |
| `simbolos` | literal en app/carry.py:212 |
| `sin_dato` | literal en app/carry.py:220 |
| `unidades` | literal en app/carry.py:249 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1237`, 37 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:267`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:978`
- `funding_pago` — `sql/schema.sql:4262`, 6 columnas
  - la llena `app.funding_pago.guarda` (INSERT) — `app/funding_pago.py:237`

## Funciones que la componen

13 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.carry.matriz_de_carry` — `app/carry.py:106`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (11)</summary>

- `app.carry._iso` — `app/carry.py:69`
- `app.carry._pct` — `app/carry.py:65`
- `app.carry.a_8h` — `app/carry.py:90`
- `app.carry.coste_de_carry` — `app/carry.py:73`
- `app.carry.quien_paga` — `app/carry.py:95`
- `app.daily_agg._coverage_complete` — `app/daily_agg.py:118`
- `app.daily_agg._expected_session_samples` — `app/daily_agg.py:109`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:65`
- `app.data_gaps._validated_window` — `app/data_gaps.py:71`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:261`
- `app.metrics.session_bounds` — `app/metrics.py:64`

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
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-control.bash:147`, `harness/checks/K43-foto-unica.sh:167`, `harness/checks/K43-foto-unica.sh:470` | `harness/checks/K43-control.bash:142`, `harness/checks/K43-foto-unica.sh:88`, `harness/checks/K43-foto-unica.sh:467` |
| **herramientas** | `tools/compara_rutas.py:112`, `tools/dato_sintetico.py:64` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:324` | `static/js/10-contexto-y-estructura.js:374` |
| **panel-html** | — | `static/index.html:243` |
| **tests** | `tests/test_compara_rutas.py:55`, `tests/test_compara_rutas.py:137`, `tests/test_compara_rutas.py:164`, `tests/test_contrato_rutas.py:74` _(+3)_ | `tests/js/heatmap_celda.test.js:25`, `tests/test_contrato_rutas.py:22` |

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
| `app.metrics.session_bounds` | 1 | **0** | 54 ↑ | **1** | [impacto](../impacto/app-metrics.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 37 | **0** | 0 | **37** | [impacto](../impacto/app-rutas-comun.md) |
| `app.daily_agg._coverage_complete` | 1 | **0** | 28 ↑ | **1** | [impacto](../impacto/app-daily_agg.md) |
| `app.daily_agg._expected_session_samples` | 1 | **0** | 28 ↑ | **1** | [impacto](../impacto/app-daily_agg.md) |
| `app.data_gaps._aware_utc` | 18 | **0** | 19 ↑ | **18** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 19 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.carry._iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry._pct` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.a_8h` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.coste_de_carry` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.matriz_de_carry` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.carry.quien_paga` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-carry.md) |
| `app.rutas.contexto.carry_matriz` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

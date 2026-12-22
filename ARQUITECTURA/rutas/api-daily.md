# `GET /api/daily`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `daily` · `app/rutas/estructura.py:601` (cuerpo hasta la 690) · decorador en la linea 600.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `days` | `Annotated[int, Query(ge=2, le=730)]` | `60` | no |
| `through_session_date` | `date | None` | `None` | no |
| `as_of` | `Annotated[date | None, Query(deprecated=True)]` | `None` | no |

## Campos que publica

12 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage_note` | literal en app/rutas/comun.py:340 |
| `data_gaps` | asignado en app/rutas/estructura.py:673 |
| `knowledge_time_replay` | literal en app/rutas/comun.py:337 |
| `projection_latest_session_date` | literal en app/rutas/comun.py:333 |
| `quick_read` | literal en app/rutas/comun.py:338 |
| `rows` | literal en app/rutas/comun.py:329 |
| `sources` | literal en app/rutas/comun.py:339 |
| `streak` | literal en app/rutas/comun.py:327 |
| `streak_source` | literal en app/rutas/comun.py:328 |
| `symbol` | literal en app/rutas/comun.py:326 |
| `temporal_semantics` | literal en app/rutas/comun.py:336 |
| `through_session_date` | literal en app/rutas/comun.py:330 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `daily_session_agg` — `sql/schema.sql:1232`, 14 columnas
  - la llena `app.daily_agg.compute_session` (INSERT) — `app/daily_agg.py:267`
  - la llena `app.daily_agg.apply_retention` (DELETE) — `app/daily_agg.py:978`
- `data_gap` — `sql/schema.sql:1618`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:114`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:132`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:140`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:147`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:157`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:177`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:202`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:221`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:229`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:238`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:284`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:284`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:30`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:317`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:317`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:398`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:408`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:42`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:49`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:67`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:87`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `required`

## Funciones que la componen

14 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:201`
- `app.rutas.comun.daily_data` — `app/rutas/comun.py:221`
- `app.rutas.comun.mask_gapped_series_rows` — `app/rutas/comun.py:39`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.estructura._campos_diarios` — `app/rutas/estructura.py:120`
- `app.rutas.estructura._session_window` — `app/rutas/estructura.py:129`

<details><summary>Alcanzables de forma indirecta (8)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:61`
- `app.data_gaps._validated_window` — `app/data_gaps.py:67`
- `app.data_gaps.blocking_requirement_keys` — `app/data_gaps.py:112`
- `app.interpretation.daily_flow_read` — `app/interpretation.py:210`
- `app.interpretation.number` — `app/interpretation.py:12`
- `app.metrics.session_bounds` — `app/metrics.py:64`
- `app.rutas.comun.records` — `app/rutas/comun.py:35`
- `app.scalp_logic.as_float` — `app/scalp_logic.py:925`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (9)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Query`
- `fin.astimezone`
- `inicio.astimezone`
- `max`
- `min`
- `request.app.state.pool.acquire`
- `timedelta`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 400 | PIT replay is not supported by /api/daily; use through_session_date to limit the current mutable projection | `app/rutas/estructura.py:609` | el propio handler |
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K02-cobertura-hueco.sh:83`, `harness/checks/K03-hueco-declarado.sh:161`, `harness/checks/K03-hueco-declarado.sh:164`, `harness/checks/K43-foto-unica.sh:160` _(+1)_ | `harness/checks/K03-hueco-declarado.sh:8`, `harness/checks/K03-hueco-declarado.sh:15`, `harness/checks/K03-hueco-declarado.sh:153`, `harness/checks/K03-hueco-declarado.sh:165` _(+1)_ |
| **herramientas** | `tools/dato_sintetico.py:63`, `tools/dato_sintetico.py:88` | — |
| **panel** | `static/js/07-decision-y-ciclos.js:308`, `static/js/07-decision-y-ciclos.js:410`, `static/js/07-decision-y-ciclos.js:520` | — |
| **tests** | `tests/test_compara_rutas.py:54`, `tests/test_compara_rutas.py:123`, `tests/test_compara_rutas.py:163`, `tests/test_dashboard_presentation.py:87` | `tests/test_data_gaps.py:129`, `tests/test_l35_diario_mascara.py:1`, `tests/test_l35m_diario_oi_funding.py:1`, `tests/test_l35m_texto_cobertura.py:1` _(+2)_ |

**La llama el panel: es superficie de producto.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **3** — pide ['as_of']: el operador elige el momento.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `knowledge_time_replay`
- `projection_latest_session_date`
- `through_session_date`

## Capa DECLARADA

**Declarada** en [`declarada/api-daily.md`](../declarada/api-daily.md) — pregunta del trader,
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
| `app.metrics.session_bounds` | 3 | **0** | 54 ↑ | **3** | [impacto](../impacto/app-metrics.md) |
| `app.scalp_logic.as_float` | 39 | **0** | 11 ↑ | **39** | [impacto](../impacto/app-scalp_logic.md) |
| `app.data_gaps.blocking_requirement_keys` | 19 | **0** | 15 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.records` | 22 | **0** | 14 ↑ | **22** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._aware_utc` | 18 | **0** | 21 ↑ | **18** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 21 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.interpretation.number` | 14 | **0** | 3 ↑ | **14** | [impacto](../impacto/app-interpretation.md) |
| `app.data_gaps.declared_gap_windows` | 8 | **0** | 0 | **8** | [impacto](../impacto/app-data_gaps.md) |
| `app.rutas.comun.mask_gapped_series_rows` | 6 | **0** | 0 | **6** | [impacto](../impacto/app-rutas-comun.md) |
| `app.interpretation.daily_flow_read` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-interpretation.md) |
| `app.rutas.comun.daily_data` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.estructura._session_window` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.rutas.estructura._campos_diarios` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |
| `app.rutas.estructura.daily` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

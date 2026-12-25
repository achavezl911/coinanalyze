# `GET /api/delta-profile`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `delta_profile_endpoint` · `app/rutas/estructura.py:226` (cuerpo hasta la 253) · decorador en la linea 225.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `interval` | `str` | `'4hour'` | no |
| `days` | `Annotated[int, Query(ge=1, le=400)]` | `90` | no |
| `price` | `Annotated[float | None, Query(gt=0)]` | `None` | no |
| `desde` | `str | None` | `None` | no |
| `hasta` | `str | None` | `None` | no |

## Campos que publica

3 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `coverage` | literal en app/delta_profile.py:253 |
| `requested_days` | literal en app/delta_profile.py:252 |
| `symbol` | literal en app/delta_profile.py:251 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **result, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:290`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:300`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:328`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:329`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`

## Funciones que la componen

16 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.delta_profile.delta_profile` — `app/delta_profile.py:199`
- `app.rutas.comun.declara_ventana` — `app/rutas/comun.py:405`
- `app.rutas.comun.fin_servido` — `app/rutas/comun.py:395`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:27`
- `app.rutas.comun.ventana_pedida` — `app/rutas/comun.py:362`

<details><summary>Alcanzables de forma indirecta (11)</summary>

- `app.data_gaps._aware_utc` — `app/data_gaps.py:66`
- `app.data_gaps._validated_window` — `app/data_gaps.py:72`
- `app.data_gaps.coverage_entry` — `app/data_gaps.py:262`
- `app.data_gaps.expected_buckets` — `app/data_gaps.py:254`
- `app.datos.ohlcv.finales` — `app/datos/ohlcv.py:205`
- `app.datos.ohlcv.tabla_finales` — `app/datos/ohlcv.py:238`
- `app.delta_profile._floor_log10` — `app/delta_profile.py:79`
- `app.delta_profile.bucket_index` — `app/delta_profile.py:69`
- `app.delta_profile.bucket_size` — `app/delta_profile.py:56`
- `app.delta_profile.profile_read` — `app/delta_profile.py:92`
- `app.medidas_precio.value_area` — `app/medidas_precio.py:135`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `Query`
- `request.app.state.pool.acquire`
- `sorted`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:32` | una funcion de su cierre |
| 422 | hace falta «desde» | `app/rutas/comun.py:379` | una funcion de su cierre |
| 422 | «hasta» sin «desde» no acota nada | `app/rutas/comun.py:382` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:387` | una funcion de su cierre |
| 422 | desde/hasta necesitan zona horaria explicita | `app/rutas/comun.py:389` | una funcion de su cierre |
| 422 | hasta tiene que ser posterior a desde | `app/rutas/comun.py:391` | una funcion de su cierre |
| 422 | — | `app/rutas/estructura.py:244` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K43-foto-unica.sh:161` | — |
| **panel** | `static/js/06-perfiles-y-niveles.js:114` | — |
| **tests** | `tests/test_dashboard_presentation.py:126` | `tests/test_l35_fin_de_ventana.py:4` |

**La llama el panel: es superficie de producto.**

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

**Declarada** en [`declarada/api-delta-profile.md`](../declarada/api-delta-profile.md) — pregunta del trader,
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
| `app.data_gaps._aware_utc` | 20 | **0** | 19 ↑ | **20** | [impacto](../impacto/app-data_gaps.md) |
| `app.datos.ohlcv.finales` | 22 | **0** | 15 ↑ | **22** | [impacto](../impacto/app-datos-ohlcv.md) |
| `app.data_gaps._validated_window` | 15 | **0** | 19 ↑ | **15** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.expected_buckets` | 12 | **0** | 19 ↑ | **12** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps.coverage_entry` | 14 | **0** | 0 | **14** | [impacto](../impacto/app-data_gaps.md) |
| `app.medidas_precio.value_area` | 7 | **0** | 0 | **7** | [impacto](../impacto/app-medidas_precio.md) |
| `app.rutas.comun.ventana_pedida` | 4 | **0** | 0 | **4** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.declara_ventana` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.fin_servido` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-comun.md) |
| `app.delta_profile._floor_log10` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-delta_profile.md) |
| `app.delta_profile.bucket_index` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-delta_profile.md) |
| `app.delta_profile.bucket_size` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-delta_profile.md) |
| `app.delta_profile.delta_profile` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-delta_profile.md) |
| `app.delta_profile.profile_read` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-delta_profile.md) |
| `app.rutas.estructura.delta_profile_endpoint` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-estructura.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

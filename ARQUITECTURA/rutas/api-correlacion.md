# `GET /api/correlacion`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `correlacion_ruta` · `app/rutas/contexto_panel.py:26` (cuerpo hasta la 33) · decorador en la linea 25.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

17 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `clase` | literal en app/correlacion.py:252 |
| `corte` | literal en app/correlacion.py:252 |
| `dia` | literal en app/correlacion.py:252 |
| `externas` | literal en app/correlacion.py:255 |
| `fuente` | literal en app/correlacion.py:252 |
| `pares` | literal en app/correlacion.py:254 |
| `pares.beta` | literal en app/correlacion.py:127 |
| `pares.del_simbolo` | literal en app/correlacion.py:120 |
| `pares.distancia_semana` | literal en app/correlacion.py:126 |
| `pares.hoy` | literal en app/correlacion.py:121 |
| `pares.media30` | literal en app/correlacion.py:123 |
| `pares.par` | literal en app/correlacion.py:120 |
| `pares.percentil` | literal en app/correlacion.py:129 |
| `pares.texto` | literal en app/correlacion.py:131 |
| `que` | literal en app/correlacion.py:253 |
| `symbol` | literal en app/correlacion.py:252 |
| `version` | literal en app/correlacion.py:252 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `correlacion_dia` — `sql/schema.sql:4296`, 7 columnas
  - la llena `app.datos.correlacion_dia.guarda` (INSERT) — `app/datos/correlacion_dia.py:53`
  - la llena `app.datos.correlacion_dia.poda` (DELETE) — `app/datos/correlacion_dia.py:57`
- `external_macro_observation` — `sql/schema.sql:1434`, 5 columnas
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:976`
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:997`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`

## Funciones que la componen

26 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.correlacion.respuesta` — `app/correlacion.py:239`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.contexto_panel._foto` — `app/rutas/contexto_panel.py:21`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`

<details><summary>Alcanzables de forma indirecta (21)</summary>

- `app.contexto_congelado.congelado` — `app/contexto_congelado.py:15`
- `app.correlacion._coma` — `app/correlacion.py:43`
- `app.correlacion._externa` — `app/correlacion.py:160`
- `app.correlacion._iso` — `app/correlacion.py:39`
- `app.correlacion._log` — `app/correlacion.py:191`
- `app.correlacion.conocido_en` — `app/correlacion.py:146`
- `app.correlacion.esperados_hoy` — `app/correlacion.py:85`
- `app.correlacion.externas` — `app/correlacion.py:212`
- `app.correlacion.fijado_en` — `app/correlacion.py:155`
- `app.correlacion.intervalo` — `app/correlacion.py:73`
- `app.correlacion.lunes_festivo` — `app/correlacion.py:136`
- `app.correlacion.media_fisher` — `app/correlacion.py:57`
- `app.correlacion.medianoche` — `app/correlacion.py:47`
- `app.correlacion.par` — `app/correlacion.py:92`
- `app.correlacion.pearson` — `app/correlacion.py:61`
- `app.correlacion.percentil` — `app/correlacion.py:79`
- `app.correlacion.tramos` — `app/correlacion.py:195`
- `app.correlacion.z_de` — `app/correlacion.py:52`
- `app.datos.correlacion_dia.de_las_velas` — `app/datos/correlacion_dia.py:61`
- `app.datos.correlacion_dia.lee` — `app/datos/correlacion_dia.py:77`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (1)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | — | `tests/contexto_panel_cuenta.py:1`, `tests/test_contexto_panel.py:1`, `tests/test_contexto_panel_postgres.py:1` |

**Nadie la llama.** Sus 3 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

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

**PENDIENTE de declaracion.** No existe `declarada/api-correlacion.md`.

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
| `app.rutas.comun.validate_symbol` | 70 | **0** | 0 | **70** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 36 | **0** | 0 | **36** | [impacto](../impacto/app-rutas-comun.md) |
| `app.scalp_logic.resolve_matrix_as_of` | 27 | **0** | 12 ↑ | **27** | [impacto](../impacto/app-scalp_logic.md) |
| `app.scalp_logic._explicit_as_of` | 28 | **0** | 0 | **28** | [impacto](../impacto/app-scalp_logic.md) |
| `app.contexto_congelado.congelado` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-contexto_congelado.md) |
| `app.rutas.contexto_panel._foto` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-rutas-contexto_panel.md) |
| `app.correlacion._coma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion._externa` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion._iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion._log` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.conocido_en` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.esperados_hoy` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.externas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.fijado_en` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.intervalo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.lunes_festivo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.media_fisher` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.medianoche` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.par` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.pearson` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.percentil` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.respuesta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.tramos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.correlacion.z_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-correlacion.md) |
| `app.datos.correlacion_dia.de_las_velas` | 1 | **0** | 1 ↑ | **1** | [impacto](../impacto/app-datos-correlacion_dia.md) |
| _… y 2 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

# `GET /api/estacional`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `estacional_ruta` · `app/rutas/contexto_panel.py:37` (cuerpo hasta la 47) · decorador en la linea 36.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `variable` | `Literal['volumen', 'volatilidad']` | `'volumen'` | no |
| `fecha` | `Annotated[date | None, Query(description='día UTC del que se piden el tipo de día y la apertura de Nueva York')]` | `None` | no |

## Campos que publica

29 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `ahora` | literal en app/estacional.py:229 |
| `ahora.motivo` | asignado en app/estacional.py:139 |
| `ahora.n` | asignado en app/estacional.py:134 |
| `apertura_ny` | literal en app/estacional.py:229 |
| `apertura_ny.fecha` | literal en app/estacional.py:176 |
| `apertura_ny.hora_utc` | literal en app/estacional.py:176 |
| `apertura_ny.motivo` | literal en app/estacional.py:176 |
| `apertura_ny.utc` | literal en app/estacional.py:176 |
| `clase` | literal en app/estacional.py:226 |
| `corte` | literal en app/estacional.py:226 |
| `estudio` | literal en app/estacional.py:230 |
| `estudio.congelado_de_2025` | literal en app/estacional.py:231 |
| `estudio.desde` | literal en app/estacional.py:230 |
| `estudio.hasta` | literal en app/estacional.py:230 |
| `estudio.horas` | literal en app/estacional.py:230 |
| `estudio.version` | literal en app/estacional.py:230 |
| `fuente` | literal en app/estacional.py:226 |
| `perfiles` | literal en app/estacional.py:229 |
| `que` | literal en app/estacional.py:226 |
| `symbol` | literal en app/estacional.py:226 |
| `texto` | literal en app/estacional.py:232 |
| `tipo_de_dia` | literal en app/estacional.py:229 |
| `unidad` | literal en app/estacional.py:227 |
| `variable` | literal en app/estacional.py:226 |
| `ventana` | literal en app/estacional.py:228 |
| `ventana.desde` | literal en app/estacional.py:228 |
| `ventana.dias` | literal en app/estacional.py:228 |
| `ventana.hasta` | literal en app/estacional.py:228 |
| `ventana.primera_hora_guardada` | literal en app/estacional.py:228 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`

## Funciones que la componen

21 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.estacional.respuesta` — `app/estacional.py:200`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.contexto_panel._foto` — `app/rutas/contexto_panel.py:21`
- `app.scalp_logic.resolve_matrix_as_of` — `app/scalp_logic.py:2597`

<details><summary>Alcanzables de forma indirecta (16)</summary>

- `app.contexto_congelado.congelado` — `app/contexto_congelado.py:15`
- `app.estacional._iso` — `app/estacional.py:36`
- `app.estacional._suma` — `app/estacional.py:106`
- `app.estacional._veces` — `app/estacional.py:236`
- `app.estacional._viernes_santo` — `app/estacional.py:147`
- `app.estacional.ahora` — `app/estacional.py:116`
- `app.estacional.apertura_ny` — `app/estacional.py:170`
- `app.estacional.casilla` — `app/estacional.py:78`
- `app.estacional.cuantil` — `app/estacional.py:53`
- `app.estacional.festivo_ny` — `app/estacional.py:157`
- `app.estacional.medianoche` — `app/estacional.py:40`
- `app.estacional.perfiles` — `app/estacional.py:96`
- `app.estacional.relativas` — `app/estacional.py:60`
- `app.estacional.t975` — `app/estacional.py:48`
- `app.estacional.tipo_de` — `app/estacional.py:44`
- `app.scalp_logic._explicit_as_of` — `app/scalp_logic.py:2591`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (2)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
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

Familia **candidata** de K43: **sin decidir** — parametros ['fecha', 'symbol', 'variable']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-estacional.md`.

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
| `app.estacional._iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional._suma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional._veces` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional._viernes_santo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.ahora` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.apertura_ny` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.casilla` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.cuantil` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.festivo_ny` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.medianoche` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.perfiles` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.relativas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.respuesta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.t975` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.estacional.tipo_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-estacional.md) |
| `app.rutas.contexto_panel.estacional_ruta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-contexto_panel.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

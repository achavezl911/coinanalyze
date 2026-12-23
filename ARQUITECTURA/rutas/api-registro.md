# `GET /api/registro`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `registro_de_operaciones` · `app/rutas/registro.py:18` (cuerpo hasta la 27) · decorador en la linea 17.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str | None` | `None` | no |
| `limite` | `Annotated[int, Query(ge=1, le=500)]` | `100` | no |

## Campos que publica

10 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `aviso` | literal en app/registro/analitica.py:213 |
| `clase` | literal en app/registro/analitica.py:212 |
| `fuente` | literal en app/registro/analitica.py:211 |
| `hora` | literal en app/registro/analitica.py:211 |
| `n` | literal en app/registro/analitica.py:211 |
| `operaciones` | literal en app/registro/analitica.py:215 |
| `sin_apuntar_por_viejas` | literal en app/registro/analitica.py:214 |
| `sin_apuntar_por_viejas.n` | literal en app/registro/analitica.py:198 |
| `sin_apuntar_por_viejas.texto` | literal en app/registro/analitica.py:198 |
| `total` | literal en app/registro/analitica.py:212 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `bot_evaluacion` — `sql/schema.sql:3968`, 9 columnas
  - la llena `app.bot.servicio.Bot.evalua` (INSERT) — `app/bot/servicio.py:1302`
  - la llena `app.bot.servicio.Bot.cierre` (INSERT) — `app/bot/servicio.py:1360`
  - la llena `app.bot.servicio.Bot.correccion` (INSERT) — `app/bot/servicio.py:1413`
- `bot_operacion` — `sql/schema.sql:3996`, 12 columnas
  - la llena `app.bot.servicio.Bot._registra_cierres` (INSERT) — `app/bot/servicio.py:1206`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`
- `operacion_cierre` — `sql/schema.sql:4287`, 12 columnas
  - la llena `app.registro.escritor.Registro._cierre` (INSERT) — `app/registro/escritor.py:58`
- `operacion_contexto` — `sql/schema.sql:4273`, 9 columnas
  - la llena `app.registro.escritor.Registro._contexto` (INSERT) — `app/registro/escritor.py:55`

## Funciones que la componen

15 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.registro.analitica.registro` — `app/registro/analitica.py:201`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Alcanzables de forma indirecta (12)</summary>

- `app.registro.analitica._cifra` — `app/registro/analitica.py:120`
- `app.registro.analitica._coma` — `app/registro/analitica.py:116`
- `app.registro.analitica._excursion` — `app/registro/analitica.py:132`
- `app.registro.analitica._json` — `app/registro/analitica.py:112`
- `app.registro.analitica._operacion` — `app/registro/analitica.py:179`
- `app.registro.analitica._tramos` — `app/registro/analitica.py:142`
- `app.registro.analitica._viejas` — `app/registro/analitica.py:196`
- `app.registro.analitica.espera` — `app/registro/analitica.py:153`
- `app.registro.cierre.dura` — `app/registro/cierre.py:51`
- `app.registro.cierre.enteros` — `app/registro/cierre.py:65`
- `app.registro.cierre.lista_en` — `app/registro/cierre.py:57`
- `app.registro.contexto.iso` — `app/registro/contexto.py:133`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `Query`
- `conn.fetchval`
- `next`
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
| **tests** | `tests/test_duenos_tabla_2_r1.py:52`, `tests/test_rutas_mercado.py:57`, `tests/test_t51_rutas.py:21`, `tests/test_t51r_lectura.py:89` _(+1)_ | `tests/test_duenos_tabla_2_r1.py:48`, `tests/test_duenos_tabla_2_r1.py:144`, `tests/test_duenos_tabla_2_r1.py:147`, `tests/test_t51_rutas.py:1` |

**No la llama el panel**, pero si 5 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['limite', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-registro.md`.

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
| `app.rutas.comun.validate_symbol` | 69 | **0** | 0 | **69** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 36 | **0** | 0 | **36** | [impacto](../impacto/app-rutas-comun.md) |
| `app.registro.analitica._cifra` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._json` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._viejas` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.cierre.dura` | 1 | **0** | 2 ↑ | **1** | [impacto](../impacto/app-registro-cierre.md) |
| `app.registro.cierre.enteros` | 1 | **0** | 2 ↑ | **1** | [impacto](../impacto/app-registro-cierre.md) |
| `app.registro.cierre.lista_en` | 1 | **0** | 2 ↑ | **1** | [impacto](../impacto/app-registro-cierre.md) |
| `app.registro.contexto.iso` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-registro-contexto.md) |
| `app.registro.analitica._coma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._excursion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._operacion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica._tramos` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.espera` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.registro.analitica.registro` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-registro-analitica.md) |
| `app.rutas.registro.registro_de_operaciones` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-registro.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

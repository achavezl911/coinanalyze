# `GET /api/eventos`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `eventos_del_calendario` · `app/rutas/eventos.py:19` (cuerpo hasta la 31) · decorador en la linea 18.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `desde` | `str | None` | `None` | no |
| `hasta` | `str | None` | `None` | no |

## Campos que publica

9 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/eventos.py:369 |
| `calendario` | literal en app/eventos.py:369 |
| `desde` | literal en app/eventos.py:369 |
| `eventos` | literal en app/eventos.py:370 |
| `fuente_velas` | literal en app/eventos.py:369 |
| `hasta` | literal en app/eventos.py:369 |
| `notas` | literal en app/eventos.py:370 |
| `referencia` | literal en app/eventos.py:369 |
| `symbol` | literal en app/eventos.py:369 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `macro_event` — `sql/schema.sql:1445`, 6 columnas
  - la llena `app.external_macro.refresh_external_macro` (DELETE) — `app/external_macro.py:1000`
  - la llena `app.external_macro.refresh_external_macro` (INSERT) — `app/external_macro.py:987`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`

## Funciones que la componen

33 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.eventos.lee` — `app/eventos.py:373`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.comun.ventana_pedida` — `app/rutas/comun.py:360`

<details><summary>Alcanzables de forma indirecta (29)</summary>

- `app.eventos._cuarto` — `app/eventos.py:163`
- `app.eventos._por_medio` — `app/eventos.py:195`
- `app.eventos._primer_cierre_fuera` — `app/eventos.py:228`
- `app.eventos._rango` — `app/eventos.py:220`
- `app.eventos._reaccion` — `app/eventos.py:199`
- `app.eventos._referencia_de` — `app/eventos.py:323`
- `app.eventos._referencia_servida` — `app/eventos.py:309`
- `app.eventos._ruptura` — `app/eventos.py:259`
- `app.eventos._todavia` — `app/eventos.py:191`
- `app.eventos._veces` — `app/eventos.py:175`
- `app.eventos._vuelta` — `app/eventos.py:246`
- `app.eventos.arma_velas` — `app/eventos.py:340`
- `app.eventos.del_calendario` — `app/eventos.py:91`
- `app.eventos.dudas` — `app/eventos.py:102`
- `app.eventos.hm` — `app/eventos.py:69`
- `app.eventos.hora` — `app/eventos.py:125`
- `app.eventos.iso` — `app/eventos.py:65`
- `app.eventos.lectura_evento` — `app/eventos.py:286`
- `app.eventos.minuto` — `app/eventos.py:121`
- `app.eventos.normales_de` — `app/eventos.py:182`
- `app.eventos.referencia` — `app/eventos.py:297`
- `app.eventos.respuesta` — `app/eventos.py:349`
- `app.eventos.tipo_de` — `app/eventos.py:87`
- `app.eventos.ventanas` — `app/eventos.py:329`
- `app.eventos_controles.candidatas` — `app/eventos_controles.py:34`
- `app.eventos_controles.controles` — `app/eventos_controles.py:48`
- `app.eventos_controles.dia_ny` — `app/eventos_controles.py:30`
- `app.eventos_controles.estorba` — `app/eventos_controles.py:53`
- `app.eventos_controles.vale` — `app/eventos_controles.py:42`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `datetime.now`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | hace falta «desde» | `app/rutas/comun.py:377` | una funcion de su cierre |
| 422 | «hasta» sin «desde» no acota nada | `app/rutas/comun.py:380` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:385` | una funcion de su cierre |
| 422 | desde/hasta necesitan zona horaria explicita | `app/rutas/comun.py:387` | una funcion de su cierre |
| 422 | hasta tiene que ser posterior a desde | `app/rutas/comun.py:389` | una funcion de su cierre |
| 422 | «desde» cae después del último día que se enseña: hace falta «hasta» | `app/rutas/eventos.py:27` | el propio handler |
| 422 | — | `app/rutas/eventos.py:29` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | — | `tests/test_eventos_ruta.py:1` |

**Nadie la llama.** Sus 1 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['desde', 'hasta', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-eventos.md`.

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
| `app.rutas.comun.rechaza_parametros_desconocidos` | 35 | **0** | 0 | **35** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.ventana_pedida` | 5 | **0** | 0 | **5** | [impacto](../impacto/app-rutas-comun.md) |
| `app.eventos._cuarto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._por_medio` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._primer_cierre_fuera` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._rango` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._reaccion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._referencia_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._referencia_servida` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._ruptura` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._todavia` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._veces` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos._vuelta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.arma_velas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.del_calendario` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.dudas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.hm` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.hora` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.iso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.lectura_evento` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.lee` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.minuto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.normales_de` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| `app.eventos.referencia` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-eventos.md) |
| _… y 9 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

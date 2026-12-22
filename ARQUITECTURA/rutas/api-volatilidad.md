# `GET /api/volatilidad`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `volatilidad` · `app/rutas/volatilidad.py:86` (cuerpo hasta la 93) · decorador en la linea 85.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str | None` | `None` | no |

## Campos que publica

17 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `activos` | literal en app/rutas/volatilidad.py:93 |
| `activos.activo` | literal en app/rutas/volatilidad.py:72 |
| `activos.dia` | literal en app/rutas/volatilidad.py:72 |
| `activos.en_vivo` | literal en app/rutas/volatilidad.py:81 |
| `activos.entrada` | literal en app/rutas/volatilidad.py:79 |
| `activos.escrito` | literal en app/rutas/volatilidad.py:76 |
| `activos.estado` | literal en app/rutas/volatilidad.py:73 |
| `activos.estudio` | literal en app/rutas/volatilidad.py:80 |
| `activos.motivo` | literal en app/rutas/volatilidad.py:74 |
| `activos.sigma_pct` | literal en app/rutas/volatilidad.py:75 |
| `activos.symbol` | literal en app/rutas/volatilidad.py:72 |
| `activos.tarde` | literal en app/rutas/volatilidad.py:77 |
| `activos.version` | literal en app/rutas/volatilidad.py:78 |
| `as_of` | literal en app/rutas/volatilidad.py:92 |
| `dia_utc` | literal en app/rutas/volatilidad.py:92 |
| `fuente` | literal en app/rutas/volatilidad.py:93 |
| `nota` | literal en app/rutas/volatilidad.py:92 |

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `volatilidad_dia` — `sql/schema.sql:4240`, 5 columnas
  - la llena `app.datos.volatilidad.guarda_dias` (INSERT) — `app/datos/volatilidad.py:35`
- `volatilidad_pronostico` — `sql/schema.sql:4249`, 10 columnas
  - la llena `app.datos.volatilidad.guarda_pronostico` (INSERT) — `app/datos/volatilidad.py:45`

## Funciones que la componen

15 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:143`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`
- `app.rutas.volatilidad._activo` — `app/rutas/volatilidad.py:61`

<details><summary>Alcanzables de forma indirecta (11)</summary>

- `app.datos.volatilidad.del_dia` — `app/datos/volatilidad.py:99`
- `app.datos.volatilidad.entrada` — `app/datos/volatilidad.py:86`
- `app.datos.volatilidad.puntuables` — `app/datos/volatilidad.py:103`
- `app.rutas.volatilidad._en_vivo` — `app/rutas/volatilidad.py:54`
- `app.rutas.volatilidad._entrada` — `app/rutas/volatilidad.py:26`
- `app.rutas.volatilidad._por_que_no` — `app/rutas/volatilidad.py:38`
- `app.volatilidad.calibracion` — `app/volatilidad.py:139`
- `app.volatilidad.coeficientes` — `app/volatilidad.py:127`
- `app.volatilidad.medianoche` — `app/volatilidad.py:52`
- `app.volatilidad.qlike` — `app/volatilidad.py:120`
- `app.volatilidad.sigma` — `app/volatilidad.py:114`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (5)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `ahora.date`
- `datetime.now`
- `list`
- `request.app.state.pool.acquire`
- `str`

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
| **tests** | — | `tests/test_volatilidad_postgres.py:1`, `tests/test_volatilidad_postgres.py:381` |

**Nadie la llama.** Sus 2 rastros son todos MENCION -comentario,
docstring o documento-. Es la forma del patron que en esta casa se ha repetido
nueve veces: algo de lo que se habla y nadie ejecuta. **Merece una mirada.**

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-volatilidad.md`.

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
| `app.rutas.comun._utc_iso` | 33 | **0** | 0 | **33** | [impacto](../impacto/app-rutas-comun.md) |
| `app.datos.volatilidad.del_dia` | 1 | **0** | 1 ↑ | **1** | [impacto](../impacto/app-datos-volatilidad.md) |
| `app.datos.volatilidad.entrada` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-datos-volatilidad.md) |
| `app.datos.volatilidad.puntuables` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-datos-volatilidad.md) |
| `app.rutas.volatilidad._activo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad._en_vivo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad._entrada` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad._por_que_no` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad.volatilidad` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.volatilidad.calibracion` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.coeficientes` | 1 | **0** | 1 ↑ | **1** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.medianoche` | 1 | **0** | 1 ↑ | **1** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.qlike` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.sigma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-volatilidad.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

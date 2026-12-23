# `GET /api/colas`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `colas` · `app/rutas/colas.py:78` (cuerpo hasta la 101) · decorador en la linea 77.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

13 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `horizontes` | literal en app/rutas/colas.py:98 |
| `horizontes.desde` | literal en app/rutas/colas.py:98 |
| `horizontes.hasta` | literal en app/rutas/colas.py:98 |
| `maximo` | literal en app/rutas/colas.py:99 |
| `nota` | literal en app/rutas/colas.py:100 |
| `perfil` | literal en app/rutas/colas.py:95 |
| `perfil.desde` | literal en app/rutas/colas.py:96 |
| `perfil.dias` | literal en app/rutas/colas.py:96 |
| `perfil.fuente` | literal en app/rutas/colas.py:97 |
| `perfil.hasta` | literal en app/rutas/colas.py:96 |
| `perfil.horas` | literal en app/rutas/colas.py:97 |
| `perfil.horas_enteras` | literal en app/rutas/colas.py:97 |
| `perfil.motivo` | literal en app/rutas/colas.py:97 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **cabeza, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`
- `volatilidad_dia` — `sql/schema.sql:4240`, 5 columnas
  - la llena `app.datos.volatilidad.guarda_dias` (INSERT) — `app/datos/volatilidad.py:35`
- `volatilidad_pronostico` — `sql/schema.sql:4249`, 10 columnas
  - la llena `app.datos.volatilidad.guarda_pronostico` (INSERT) — `app/datos/volatilidad.py:45`

Identificadores detras de FROM/JOIN que **no** estan en `sql/schema.sql` y que por
tanto NO se afirman como tabla (pueden ser CTE, alias, funcion o particion):

- `h.hora`

## Funciones que la componen

41 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.colas.horizontes` — `app/colas.py:215`
- `app.colas.maximo` — `app/colas.py:235`
- `app.colas.perfil` — `app/colas.py:134`
- `app.datos.colas.horas` — `app/datos/colas.py:32`
- `app.rutas.colas._hoy` — `app/rutas/colas.py:53`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:143`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Alcanzables de forma indirecta (33)</summary>

- `app.colas._celda` — `app/colas.py:199`
- `app.colas._cuantiles` — `app/colas.py:207`
- `app.colas._de_cada_100` — `app/colas.py:166`
- `app.colas._es` — `app/colas.py:158`
- `app.colas._etiqueta` — `app/colas.py:195`
- `app.colas._plazo` — `app/colas.py:172`
- `app.colas._x` — `app/colas.py:162`
- `app.colas.factor` — `app/colas.py:146`
- `app.colas.grupo` — `app/colas.py:120`
- `app.colas.nodos` — `app/colas.py:88`
- `app.colas.parte` — `app/colas.py:100`
- `app.colas.puesto` — `app/colas.py:95`
- `app.colas.sigma_plazo` — `app/colas.py:153`
- `app.colas.tabla` — `app/colas.py:64`
- `app.colas.tercil` — `app/colas.py:125`
- `app.colas.texto_cuantiles` — `app/colas.py:186`
- `app.colas.texto_probabilidad` — `app/colas.py:176`
- `app.colas.valor` — `app/colas.py:115`
- `app.datos.colas.sigmas` — `app/datos/colas.py:37`
- `app.datos.volatilidad.del_dia` — `app/datos/volatilidad.py:99`
- `app.datos.volatilidad.entrada` — `app/datos/volatilidad.py:86`
- `app.datos.volatilidad.puntuables` — `app/datos/volatilidad.py:103`
- `app.rutas.colas._desde` — `app/rutas/colas.py:39`
- `app.rutas.colas._tabla` — `app/rutas/colas.py:28`
- `app.rutas.volatilidad._activo` — `app/rutas/volatilidad.py:61`
- `app.rutas.volatilidad._en_vivo` — `app/rutas/volatilidad.py:54`
- `app.rutas.volatilidad._entrada` — `app/rutas/volatilidad.py:26`
- `app.rutas.volatilidad._por_que_no` — `app/rutas/volatilidad.py:38`
- `app.volatilidad.calibracion` — `app/volatilidad.py:139`
- `app.volatilidad.coeficientes` — `app/volatilidad.py:127`
- `app.volatilidad.medianoche` — `app/volatilidad.py:52`
- `app.volatilidad.qlike` — `app/volatilidad.py:120`
- `app.volatilidad.sigma` — `app/volatilidad.py:114`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (8)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `ahora.date`
- `ahora.replace`
- `datetime.now`
- `horas.values`
- `request.app.state.pool.acquire`
- `str`
- `sum`
- `timedelta`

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
| **tests** | — | `tests/test_colas_postgres.py:1` |

**Nadie la llama.** Sus 1 rastros son todos MENCION -comentario,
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

**PENDIENTE de declaracion.** No existe `declarada/api-colas.md`.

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
| `app.rutas.comun.validate_symbol` | 71 | **0** | 0 | **71** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 37 | **0** | 0 | **37** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 35 | **0** | 0 | **35** | [impacto](../impacto/app-rutas-comun.md) |
| `app.datos.volatilidad.del_dia` | 3 | **0** | 3 ↑ | **3** | [impacto](../impacto/app-datos-volatilidad.md) |
| `app.datos.volatilidad.entrada` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-datos-volatilidad.md) |
| `app.datos.volatilidad.puntuables` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-datos-volatilidad.md) |
| `app.rutas.volatilidad._activo` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad._en_vivo` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad._entrada` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.rutas.volatilidad._por_que_no` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-rutas-volatilidad.md) |
| `app.volatilidad.calibracion` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.coeficientes` | 3 | **0** | 3 ↑ | **3** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.medianoche` | 3 | **0** | 3 ↑ | **3** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.qlike` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-volatilidad.md) |
| `app.volatilidad.sigma` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-volatilidad.md) |
| `app.colas._cuantiles` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._de_cada_100` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._es` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._etiqueta` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._x` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas.nodos` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas.parte` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas.puesto` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas.tabla` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas.tercil` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| _… y 17 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

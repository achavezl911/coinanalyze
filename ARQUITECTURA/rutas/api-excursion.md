# `GET /api/excursion`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `excursion` · `app/rutas/colas.py:162` (cuerpo hasta la 188) · decorador en la linea 161.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |
| `lado` | `str` | — | si |
| `horas` | `Annotated[float, Query(gt=0, allow_inf_nan=False)]` | — | si |
| `pregunta` | `str | None` | `None` | no |
| `contra_pct` | `Annotated[float | None, Query(gt=0, le=100, allow_inf_nan=False)]` | `None` | no |

## Campos que publica

11 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `aviso` | literal en app/rutas/colas.py:188 |
| `contra_pct` | literal en app/rutas/colas.py:187 |
| `edades` | literal en app/rutas/colas.py:188 |
| `edades.entrada` | literal en app/rutas/colas.py:188 |
| `edades_medidas_h` | literal en app/rutas/colas.py:188 |
| `horas` | literal en app/rutas/colas.py:187 |
| `lado` | literal en app/rutas/colas.py:187 |
| `medido` | literal en app/rutas/colas.py:186 |
| `nota` | literal en app/rutas/colas.py:188 |
| `pregunta` | literal en app/rutas/colas.py:187 |
| `que_pregunta` | literal en app/rutas/colas.py:187 |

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

## Funciones que la componen

51 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.colas.a_su_edad` — `app/colas.py:435`
- `app.colas.edades` — `app/colas.py:412`
- `app.colas.entrada` — `app/colas.py:423`
- `app.colas.que_es_medido` — `app/colas.py:298`
- `app.colas.tabla` — `app/colas.py:86`
- `app.rutas.colas._hoy` — `app/rutas/colas.py:105`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:143`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:26`

<details><summary>Alcanzables de forma indirecta (42)</summary>

- `app.colas._cien` — `app/colas.py:236`
- `app.colas._con_ritmo` — `app/colas.py:343`
- `app.colas._cuantiles` — `app/colas.py:366`
- `app.colas._es` — `app/colas.py:211`
- `app.colas._etiqueta` — `app/colas.py:339`
- `app.colas._etiqueta_parte` — `app/colas.py:428`
- `app.colas._mayuscula` — `app/colas.py:223`
- `app.colas._n` — `app/colas.py:219`
- `app.colas._veces` — `app/colas.py:227`
- `app.colas._x` — `app/colas.py:215`
- `app.colas._y` — `app/colas.py:270`
- `app.colas.cociente` — `app/colas.py:192`
- `app.colas.factor` — `app/colas.py:175`
- `app.colas.grupo_cociente` — `app/colas.py:187`
- `app.colas.grupo_hora` — `app/colas.py:205`
- `app.colas.nodos` — `app/colas.py:117`
- `app.colas.parte` — `app/colas.py:129`
- `app.colas.perfil` — `app/colas.py:163`
- `app.colas.prevista` — `app/colas.py:250`
- `app.colas.puesto` — `app/colas.py:124`
- `app.colas.sigma_plazo` — `app/colas.py:182`
- `app.colas.tercil` — `app/colas.py:154`
- `app.colas.texto_cuantiles` — `app/colas.py:274`
- `app.colas.valor` — `app/colas.py:144`
- `app.colas.varianza` — `app/colas.py:198`
- `app.datos.colas.cierres` — `app/datos/colas.py:42`
- `app.datos.colas.sigmas` — `app/datos/colas.py:47`
- `app.datos.volatilidad.del_dia` — `app/datos/volatilidad.py:99`
- `app.datos.volatilidad.entrada` — `app/datos/volatilidad.py:86`
- `app.datos.volatilidad.puntuables` — `app/datos/volatilidad.py:103`
- `app.rutas.colas._desde` — `app/rutas/colas.py:75`
- `app.rutas.colas._ritmo` — `app/rutas/colas.py:89`
- `app.rutas.colas._tabla` — `app/rutas/colas.py:64`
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

<details><summary>Llamadas que salen del arbol o no se resuelven (7)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Query`
- `c.PREGUNTAS.items`
- `datetime.now`
- `len`
- `list`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:31` | una funcion de su cierre |
| 422 | — | `app/rutas/colas.py:169` | el propio handler |
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K20-cincoxx.sh:120`, `harness/checks/K20-cincoxx.sh:142` | — |
| **herramientas** | `tools/compara_rutas.py:114` | — |
| **tests** | — | `tests/test_colas_postgres.py:1` |

**No la llama el panel**, pero si 3 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['contra_pct', 'horas', 'lado', 'pregunta', 'symbol']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-excursion.md`.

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
| `app.colas._cien` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._con_ritmo` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._cuantiles` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._es` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._etiqueta` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._mayuscula` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._n` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._veces` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._x` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| `app.colas._y` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-colas.md) |
| _… y 27 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

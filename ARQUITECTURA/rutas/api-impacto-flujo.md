# `GET /api/impacto-flujo`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `impacto_flujo_ruta` · `app/rutas/contexto.py:783` (cuerpo hasta la 790) · decorador en la linea 782.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `symbol` | `str` | — | si |

## Campos que publica

1 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `as_of` | literal en app/rutas/contexto.py:790 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **respuesta, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:103`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:17`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:181`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:182`
- `orderflow_cobertura` — `sql/schema.sql:3341`, 10 columnas
  - la llena `app.orderflow.repone_minuto` (INSERT) — `app/orderflow.py:1003`
  - la llena `app.orderflow.deshace_minutos` (UPDATE) — `app/orderflow.py:1040`
  - la llena `app.orderflow.deshace_minutos` (DELETE) — `app/orderflow.py:1047`
  - la llena `app.orderflow.declara_parada_anterior` (UPDATE) — `app/orderflow.py:1110`
  - la llena `app.orderflow._poda_vuelta` (DELETE) — `app/orderflow.py:1470`
  - la llena `app.orderflow.escribe_minutos` (INSERT) — `app/orderflow.py:899`
  - la llena `app.orderflow.vuelca` (UPDATE) — `app/orderflow.py:970`
- `orderflow_minuto` — `sql/schema.sql:3397`, 14 columnas
  - la llena `app.orderflow.suma_minutos` (DELETE) — `app/orderflow.py:1535`
- `orderflow_minuto_hecha` — `sql/schema.sql:3417`, 4 columnas
  - la llena `app.orderflow._poda_vuelta` (DELETE) — `app/orderflow.py:1479`
  - la llena `app.orderflow.suma_minutos` (INSERT) — `app/orderflow.py:199`

## Funciones que la componen

42 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.config.activo_pedido` — `app/config.py:154`
- `app.impacto_flujo.impacto` — `app/impacto_flujo.py:528`
- `app.rutas.comun._utc_iso` — `app/rutas/comun.py:143`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:150`

<details><summary>Alcanzables de forma indirecta (38)</summary>

- `app.config.get_settings` — `app/config.py:452`
- `app.data_gaps._aware_utc` — `app/data_gaps.py:65`
- `app.data_gaps._validated_window` — `app/data_gaps.py:71`
- `app.data_gaps.declared_gap_windows` — `app/data_gaps.py:205`
- `app.impacto_flujo._aviso` — `app/impacto_flujo.py:241`
- `app.impacto_flujo._calcula` — `app/impacto_flujo.py:549`
- `app.impacto_flujo._centra` — `app/impacto_flujo.py:130`
- `app.impacto_flujo._coeficiente` — `app/impacto_flujo.py:209`
- `app.impacto_flujo._coma` — `app/impacto_flujo.py:198`
- `app.impacto_flujo._compartida` — `app/impacto_flujo.py:418`
- `app.impacto_flujo._del_reves` — `app/impacto_flujo.py:255`
- `app.impacto_flujo._en_memoria` — `app/impacto_flujo.py:475`
- `app.impacto_flujo._foto` — `app/impacto_flujo.py:468`
- `app.impacto_flujo._frase` — `app/impacto_flujo.py:326`
- `app.impacto_flujo._giro` — `app/impacto_flujo.py:260`
- `app.impacto_flujo._intervalo` — `app/impacto_flujo.py:230`
- `app.impacto_flujo._lectura` — `app/impacto_flujo.py:234`
- `app.impacto_flujo._lectura_conjunta` — `app/impacto_flujo.py:271`
- `app.impacto_flujo._lee` — `app/impacto_flujo.py:389`
- `app.impacto_flujo._lee_previas` — `app/impacto_flujo.py:480`
- `app.impacto_flujo._previas` — `app/impacto_flujo.py:485`
- `app.impacto_flujo._r` — `app/impacto_flujo.py:194`
- `app.impacto_flujo._sin_atarse` — `app/impacto_flujo.py:454`
- `app.impacto_flujo._ultimo_dia` — `app/impacto_flujo.py:539`
- `app.impacto_flujo.absorcion` — `app/impacto_flujo.py:334`
- `app.impacto_flujo.ajusta` — `app/impacto_flujo.py:136`
- `app.impacto_flujo.basta` — `app/impacto_flujo.py:126`
- `app.impacto_flujo.bloques_validos` — `app/impacto_flujo.py:93`
- `app.impacto_flujo.comparacion` — `app/impacto_flujo.py:376`
- `app.impacto_flujo.correlacion` — `app/impacto_flujo.py:286`
- `app.impacto_flujo.error_robusto` — `app/impacto_flujo.py:181`
- `app.impacto_flujo.lambdas` — `app/impacto_flujo.py:297`
- `app.impacto_flujo.pendientes_por_dia` — `app/impacto_flujo.py:360`
- `app.impacto_flujo.pesa_mucho` — `app/impacto_flujo.py:203`
- `app.impacto_flujo.retardos` — `app/impacto_flujo.py:176`
- `app.orderflow_lectura._instantanea` — `app/orderflow_lectura.py:333`
- `app.orderflow_lectura.activo_de` — `app/orderflow_lectura.py:75`
- `app.orderflow_lectura.iso` — `app/orderflow_lectura.py:59`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (3)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `HTTPException`
- `datetime.now`
- `str`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 422 | — | `app/rutas/comun.py:159` | una funcion de su cierre |
| 422 | — | `app/rutas/contexto.py:789` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **tests** | `tests/test_duenos_tabla_2_r1.py:54`, `tests/test_duenos_tabla_2_r1.py:139`, `tests/test_duenos_tabla_2_r1.py:140`, `tests/test_duenos_tabla_2_r1.py:143` | `tests/test_duenos_tabla_2_r1.py:52`, `tests/test_rutas_mercado.py:57` |

**No la llama el panel**, pero si 4 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **1** — solo pide symbol (o nada): estado ambiente.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

Claves temporales entre los campos que publica:

- `as_of`

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-impacto-flujo.md`.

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
| `app.config.get_settings` | 4 | **0** | 54 ↑ | **4** | [impacto](../impacto/app-config.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 35 | **0** | 0 | **35** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun._utc_iso` | 33 | **0** | 0 | **33** | [impacto](../impacto/app-rutas-comun.md) |
| `app.data_gaps._aware_utc` | 19 | **0** | 19 ↑ | **19** | [impacto](../impacto/app-data_gaps.md) |
| `app.data_gaps._validated_window` | 16 | **0** | 19 ↑ | **16** | [impacto](../impacto/app-data_gaps.md) |
| `app.config.activo_pedido` | 25 | **0** | 0 | **25** | [impacto](../impacto/app-config.md) |
| `app.data_gaps.declared_gap_windows` | 11 | **0** | 0 | **11** | [impacto](../impacto/app-data_gaps.md) |
| `app.orderflow_lectura.activo_de` | 3 | **0** | 0 | **3** | [impacto](../impacto/app-orderflow_lectura.md) |
| `app.impacto_flujo._aviso` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._calcula` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._centra` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._coeficiente` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._coma` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._compartida` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._del_reves` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._en_memoria` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._foto` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._frase` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._giro` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._intervalo` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._lectura` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._lectura_conjunta` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._lee` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._lee_previas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| `app.impacto_flujo._previas` | 1 | **0** | 0 | **1** | [impacto](../impacto/app-impacto_flujo.md) |
| _… y 18 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

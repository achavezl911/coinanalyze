# `GET /api/entradas`

> CAPA DERIVADA · **generada** por `harness/bin/arquitectura` desde el AST. No editar a mano:
> el proximo `arquitectura` lo pisa y K88 se pone ROJO. Lo que falte aqui se arregla
> en el generador, no en el fichero.

Handler `entradas` · `app/rutas/operacion.py:60` (cuerpo hasta la 93) · decorador en la linea 59.

## Parametros de entrada

| nombre | tipo | por defecto | obligatorio |
|---|---|---|---|
| `request` | `Request` | — | lo pone el framework |
| `lado` | `Annotated[str, Query(pattern='^(ambos|largo|corto)$')]` | `'ambos'` | no |
| `desde` | `datetime | None` | `None` | no |
| `hasta` | `datetime | None` | `None` | no |
| `version` | `Annotated[str | None, Query(max_length=64)]` | `None` | no |
| `symbol` | `str | None` | `None` | no |
| `limite` | `Annotated[int, Query(ge=1, le=1000)]` | `200` | no |
| `foto` | `bool` | `False` | no |

## Campos que publica

19 campos derivados. La procedencia dice de donde sale cada uno.

| campo | de donde sale |
|---|---|
| `cuentas` | literal en app/entradas/ruta.py:357 |
| `disponible` | literal en app/entradas/ruta.py:350 |
| `generador` | literal en app/entradas/ruta.py:351 |
| `generador.motivo` | literal en app/entradas/ruta.py:353 |
| `generador.ultimos_latidos` | literal en app/entradas/ruta.py:352 |
| `motivo` | literal en app/entradas/ruta.py:232 |
| `papel` | literal en app/entradas/ruta.py:366 |
| `por_lado` | literal en app/entradas/ruta.py:355 |
| `reglamento` | literal en app/entradas/ruta.py:356 |
| `reglamento.disponible` | literal en app/entradas/ruta.py:240 |
| `reglamento.motivo` | literal en app/entradas/ruta.py:240 |
| `reglamento.registro_en_base` | asignado en app/entradas/ruta.py:246 |
| `resultados` | literal en app/entradas/ruta.py:358 |
| `resultados.barrido_emparejado` | literal en app/entradas/ruta.py:364 |
| `resultados.cambios_e3` | literal en app/entradas/ruta.py:363 |
| `resultados.convenciones` | literal en app/entradas/ruta.py:362 |
| `resultados.huella_convenciones` | literal en app/entradas/ruta.py:361 |
| `resultados.que_es` | literal en app/entradas/ruta.py:359 |
| `resultados.resolutor` | literal en app/entradas/ruta.py:360 |

**Lo que de esta respuesta NO se sabe** (y por eso no se rellena):

- el objeto se expande con **base, que no se resuelve en el arbol: sus campos no se pueden derivar

Forma de la respuesta segun el AST: objeto.

Tipo declarado en la firma: `dict[str, Any]`.

## Tablas que toca

LEE:

- `data_gap` — `sql/schema.sql:1623`, 22 columnas
  - la llena `app.datos.data_gap.cierra_partido` (UPDATE) — `app/datos/data_gap.py:115`
  - la llena `app.datos.data_gap.marca_irrecuperable` (UPDATE) — `app/datos/data_gap.py:133`
  - la llena `app.datos.data_gap.apunta_fallo` (UPDATE) — `app/datos/data_gap.py:141`
  - la llena `app.datos.data_gap.marca_recuperado` (UPDATE) — `app/datos/data_gap.py:148`
  - la llena `app.datos.data_gap.apunta_intento_fichero` (UPDATE) — `app/datos/data_gap.py:159`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:170`
  - la llena `app.datos.data_gap.declara_hueco` (UPDATE) — `app/datos/data_gap.py:203`
  - la llena `app.datos.data_gap.declara_hueco_derivados` (UPDATE) — `app/datos/data_gap.py:232`
  - la llena `app.datos.data_gap.alarga_silencio_liquidaciones` (UPDATE) — `app/datos/data_gap.py:254`
  - la llena `app.datos.data_gap.archiva_sin_eventos` (UPDATE) — `app/datos/data_gap.py:262`
  - la llena `app.datos.data_gap.archiva_sucesos_perdidos` (UPDATE) — `app/datos/data_gap.py:273`
  - la llena `app.datos.data_gap.repone` (UPDATE) — `app/datos/data_gap.py:283`
  - la llena `app.datos.data_gap.repone_suelto` (INSERT) — `app/datos/data_gap.py:292`
  - la llena `app.datos.data_gap.trozo` (INSERT) — `app/datos/data_gap.py:302`
  - la llena `app.datos.data_gap.registra` (INSERT) — `app/datos/data_gap.py:31`
  - la llena `app.datos.data_gap.parte` (UPDATE) — `app/datos/data_gap.py:313`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_horizonte` (UPDATE) — `app/datos/data_gap.py:359`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.archiva_ausencia` (UPDATE) — `app/datos/data_gap.py:392`
  - la llena `app.datos.data_gap.reabre` (UPDATE) — `app/datos/data_gap.py:43`
  - la llena `app.datos.data_gap.recorta_hueco` (UPDATE) — `app/datos/data_gap.py:461`
  - la llena `app.datos.data_gap.tope_a_cobertura` (UPDATE) — `app/datos/data_gap.py:473`
  - la llena `app.datos.data_gap.marca_spot` (INSERT) — `app/datos/data_gap.py:491`
  - la llena `app.datos.data_gap.archiva_ausencia_por_id` (UPDATE) — `app/datos/data_gap.py:50`
  - la llena `app.datos.data_gap.marca_velas` (INSERT) — `app/datos/data_gap.py:505`
  - la llena `app.datos.data_gap.quita_marcas_spot` (DELETE) — `app/datos/data_gap.py:512`
  - la llena `app.datos.data_gap.junta` (UPDATE) — `app/datos/data_gap.py:550`
  - la llena `app.datos.data_gap.quita_trozos` (DELETE) — `app/datos/data_gap.py:558`
  - la llena `app.datos.data_gap.devuelve` (UPDATE) — `app/datos/data_gap.py:565`
  - la llena `app.datos.data_gap.devuelve_trozo` (INSERT) — `app/datos/data_gap.py:575`
  - la llena `app.datos.data_gap.reabre_repuesto` (UPDATE) — `app/datos/data_gap.py:582`
  - la llena `app.datos.data_gap.quita_sueltos` (DELETE) — `app/datos/data_gap.py:592`
  - la llena `app.datos.data_gap.deshace_rebaja` (DELETE) — `app/datos/data_gap.py:601`
  - la llena `app.datos.data_gap.deshace_rebaja` (UPDATE) — `app/datos/data_gap.py:602`
  - la llena `app.datos.data_gap.declara_libro_parado` (INSERT) — `app/datos/data_gap.py:626`
  - la llena `app.datos.data_gap.adjunta_prueba` (UPDATE) — `app/datos/data_gap.py:638`
  - la llena `app.datos.data_gap.quita_marcas_velas` (DELETE) — `app/datos/data_gap.py:645`
  - la llena `app.datos.data_gap.recupera_por_cadencia` (UPDATE) — `app/datos/data_gap.py:68`
  - la llena `app.datos.data_gap.recupera_en_tabla` (UPDATE) — `app/datos/data_gap.py:88`
- `entrada_latido` — `sql/schema.sql:2965`, 8 columnas
  - la llena `app.entradas.registro.latir` (INSERT) — `app/entradas/registro.py:222`
- `entrada_registro` — `sql/schema.sql:2928`, 26 columnas
  - la llena `app.entradas.registro.insertar` (INSERT) — `app/entradas/registro.py:31`
- `entrada_reglamento` — `sql/schema.sql:2918`, 6 columnas
  - la llena `app.entradas.registro.registrar_reglamento` (INSERT) — `app/entradas/registro.py:85`
- `entrada_resultado` — `sql/schema.sql:3107`, 12 columnas
  - la llena `app.entradas.resultados.guardar` (INSERT) — `app/entradas/resultados.py:62`
- `funding_rate` — `sql/schema.sql:247`, 7 columnas
  - la llena `app.datos.funding_rate.upsert` (INSERT) — `app/datos/funding_rate.py:16`
  - la llena `app.datos.funding_rate.retencion` (DELETE) — `app/datos/funding_rate.py:26`
- `ohlcv` — `sql/schema.sql:156`, 13 columnas
  - la llena `app.datos.ohlcv.retencion` (DELETE) — `app/datos/ohlcv.py:137`
  - la llena `app.datos.ohlcv.upsert` (INSERT) — `app/datos/ohlcv.py:24`
  - la llena `app.datos.ohlcv.quita` (DELETE) — `app/datos/ohlcv.py:304`
  - la llena `app.datos.ohlcv.repone` (INSERT) — `app/datos/ohlcv.py:314`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:342`
  - la llena `app.datos.ohlcv.rollup_5m` (INSERT) — `app/datos/ohlcv.py:343`
  - la llena `app.datos.ohlcv.pon_rehechas` (INSERT) — `app/datos/ohlcv.py:44`

**ESCRIBE** (una ruta de lectura que escribe merece mirarse):

- `entrada_resultado` — `sql/schema.sql:3107`, 12 columnas

## Funciones que la componen

54 funciones del arbol son alcanzables desde este handler. **Tocar cualquiera
de ellas puede cambiar esta ruta**; es la mitad de abajo del radio de impacto.

Llamadas directas del handler:

- `app.entradas.reglamento.cargar_valido` — `app/entradas/reglamento.py:387`
- `app.entradas.ruta.construir` — `app/entradas/ruta.py:209`
- `app.rutas.comun.rechaza_parametros_desconocidos` — `app/rutas/comun.py:153`
- `app.rutas.comun.validate_symbol` — `app/rutas/comun.py:29`

<details><summary>Alcanzables de forma indirecta (50)</summary>

- `app.entradas.papel._libera` — `app/entradas/papel.py:94`
- `app.entradas.papel._pendiente` — `app/entradas/papel.py:70`
- `app.entradas.papel._sin_resultado` — `app/entradas/papel.py:81`
- `app.entradas.papel._usd` — `app/entradas/papel.py:66`
- `app.entradas.papel.cuenta` — `app/entradas/papel.py:103`
- `app.entradas.reglamento._texto` — `app/entradas/reglamento.py:127`
- `app.entradas.reglamento._valida_apuestas` — `app/entradas/reglamento.py:308`
- `app.entradas.reglamento._valida_bloque` — `app/entradas/reglamento.py:131`
- `app.entradas.reglamento._valida_calendario` — `app/entradas/reglamento.py:229`
- `app.entradas.reglamento._valida_version` — `app/entradas/reglamento.py:150`
- `app.entradas.reglamento.apuestas` — `app/entradas/reglamento.py:340`
- `app.entradas.reglamento.canonico` — `app/entradas/reglamento.py:57`
- `app.entradas.reglamento.cargar` — `app/entradas/reglamento.py:383`
- `app.entradas.reglamento.celdas` — `app/entradas/reglamento.py:302`
- `app.entradas.reglamento.contenido_bloque` — `app/entradas/reglamento.py:75`
- `app.entradas.reglamento.contenido_revision` — `app/entradas/reglamento.py:92`
- `app.entradas.reglamento.diferencia_con_padre` — `app/entradas/reglamento.py:418`
- `app.entradas.reglamento.huella` — `app/entradas/reglamento.py:64`
- `app.entradas.reglamento.huella_bloque` — `app/entradas/reglamento.py:88`
- `app.entradas.reglamento.huella_revision` — `app/entradas/reglamento.py:115`
- `app.entradas.reglamento.instante` — `app/entradas/reglamento.py:68`
- `app.entradas.reglamento.registros_esperados` — `app/entradas/reglamento.py:444`
- `app.entradas.reglamento.revision_vigente` — `app/entradas/reglamento.py:409`
- `app.entradas.reglamento.validar` — `app/entradas/reglamento.py:357`
- `app.entradas.reglamento.valores` — `app/entradas/reglamento.py:119`
- `app.entradas.reglamento.version` — `app/entradas/reglamento.py:405`
- `app.entradas.reglamento.version_activa` — `app/entradas/reglamento.py:400`
- `app.entradas.reglamento.versiones_en_curso` — `app/entradas/reglamento.py:395`
- `app.entradas.resolutor._cero` — `app/entradas/resolutor.py:505`
- `app.entradas.resolutor._cobros` — `app/entradas/resolutor.py:490`
- `app.entradas.resolutor._minuto` — `app/entradas/resolutor.py:187`
- `app.entradas.resolutor._pata` — `app/entradas/resolutor.py:217`
- `app.entradas.resolutor._t` — `app/entradas/resolutor.py:175`
- `app.entradas.resolutor._t23` — `app/entradas/resolutor.py:483`
- `app.entradas.resolutor.cobros_funding` — `app/entradas/resolutor.py:207`
- `app.entradas.resolutor.entrada_t` — `app/entradas/resolutor.py:196`
- `app.entradas.resolutor.foto_de` — `app/entradas/resolutor.py:191`
- `app.entradas.resolutor.iso` — `app/entradas/resolutor.py:183`
- `app.entradas.resolutor.resolver` — `app/entradas/resolutor.py:228`
- `app.entradas.resolutor.ventana` — `app/entradas/resolutor.py:201`
- `app.entradas.resultados._a_mercado_al_corte` — `app/entradas/resultados.py:155`
- `app.entradas.resultados._con_foto` — `app/entradas/resultados.py:120`
- `app.entradas.resultados.al_corte` — `app/entradas/resultados.py:126`
- `app.entradas.resultados.barrido` — `app/entradas/resultados.py:190`
- `app.entradas.resultados.de_filas` — `app/entradas/resultados.py:170`
- `app.entradas.resultados.guardar` — `app/entradas/resultados.py:105`
- `app.entradas.resultados.resolver_fila` — `app/entradas/resultados.py:89`
- `app.entradas.ruta._hipotesis` — `app/entradas/ruta.py:371`
- `app.entradas.ruta._reglamento` — `app/entradas/ruta.py:393`
- `app.entradas.ruta._resumen` — `app/entradas/ruta.py:166`

</details>

<details><summary>Llamadas que salen del arbol o no se resuelven (4)</summary>

Libreria de terceros, builtins o despacho dinamico. El analisis estatico se para aqui.

- `<llamada dinamica>`
- `HTTPException`
- `Query`
- `request.app.state.pool.acquire`

</details>

## Fallos que puede devolver

| codigo | detalle | donde | de quien |
|---|---|---|---|
| 404 | Unknown symbol | `app/rutas/comun.py:34` | una funcion de su cierre |
| 422 | — | `app/rutas/comun.py:162` | una funcion de su cierre |
| 422 | — | `app/rutas/operacion.py:88` | el propio handler |

## Superficie · quien la consume (medido)

**LLAMADA** es una linea de codigo que la usa; **MENCION** es un comentario, un
docstring o un `.md` que la nombra. No pesan igual: una ruta cuyo unico rastro es un
comentario no tiene consumidor, tiene quien habla de ella.

| donde | llamadas | menciones |
|---|---|---|
| **checks** | `harness/checks/K106-banco.py:52`, `harness/checks/K107-control.bash:76`, `harness/checks/K107-el-resultado-que-sale-de-su-plan.sh:35`, `harness/checks/K107-el-resultado-que-sale-de-su-plan.sh:37` _(+2)_ | `harness/checks/K107-control.bash:9`, `harness/checks/K107-el-resultado-que-sale-de-su-plan.sh:5`, `harness/checks/K107-el-resultado-que-sale-de-su-plan.sh:11`, `harness/checks/K107-el-resultado-que-sale-de-su-plan.sh:13` _(+3)_ |
| **herramientas** | `tools/dato_sintetico.py:72`, `tools/dato_sintetico.py:73`, `tools/dato_sintetico.py:74`, `tools/dato_sintetico.py:75` _(+3)_ | `tools/compara_rutas.py:307`, `tools/dato_sintetico.py:49`, `tools/dato_sintetico.py:464` |
| **readme** | — | `README.md:55`, `README.md:88` |
| **tests** | `tests/test_compara_rutas.py:56`, `tests/test_compara_rutas.py:140`, `tests/test_compara_rutas.py:158`, `tests/test_compara_rutas.py:168` _(+3)_ | `tests/test_compara_rutas.py:18`, `tests/test_compara_rutas.py:720`, `tests/test_entradas_resultados_postgres.py:248`, `tests/test_entradas_ruta.py:1` _(+4)_ |

**No la llama el panel**, pero si 20 linea(s) de codigo fuera de el.
Es **instrumento interno** — o una ruta que el panel dejo de usar y nadie retiro.

## Ventana · con que clave la declara (derivado)

Familia **candidata** de K43: **sin decidir** — parametros ['desde', 'foto', 'hasta', 'lado', 'limite', 'symbol', 'version']: no encaja en 1/2/3 sin leerla.

K43 · (1) ventana de construccion de la foto · (2) coverage de su propia serie ·
(3) su propio `as_of` bajo demanda · (4) exenta con cita.

**Es una candidata derivada de la firma, no la declaracion.** La decide una persona
en el fichero de la capa declarada y puede corregirla con cita.

**Ninguna clave temporal entre los campos derivados.** O no publica marca de
tiempo, o sus campos no se pudieron derivar (mira arriba). Lo segundo NO es lo
mismo que lo primero: la foto de produccion lo decide, no este documento.

## Capa DECLARADA

**PENDIENTE de declaracion.** No existe `declarada/api-entradas.md`.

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
| `app.rutas.comun.validate_symbol` | 68 | **0** | 0 | **68** | [impacto](../impacto/app-rutas-comun.md) |
| `app.rutas.comun.rechaza_parametros_desconocidos` | 34 | **0** | 0 | **34** | [impacto](../impacto/app-rutas-comun.md) |
| `app.entradas.reglamento.cargar_valido` | 2 | **0** | 16 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.valores` | 2 | **0** | 16 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.versiones_en_curso` | 2 | **0** | 16 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.papel._libera` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-papel.md) |
| `app.entradas.papel._pendiente` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-papel.md) |
| `app.entradas.papel._sin_resultado` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-papel.md) |
| `app.entradas.papel._usd` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-papel.md) |
| `app.entradas.papel.cuenta` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-papel.md) |
| `app.entradas.reglamento._texto` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento._valida_apuestas` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento._valida_bloque` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento._valida_calendario` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento._valida_version` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.apuestas` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.canonico` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.cargar` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.celdas` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.contenido_bloque` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.contenido_revision` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.diferencia_con_padre` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.huella` | 2 | **0** | 2 ↑ | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.huella_bloque` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| `app.entradas.reglamento.huella_revision` | 2 | **0** | 0 | **2** | [impacto](../impacto/app-entradas-reglamento.md) |
| _… y 30 mas_ | | | | | [IMPACTO.md](../IMPACTO.md) |

**El inverso completo -si toco X, que rutas cambian- esta en**
[`IMPACTO.md`](../IMPACTO.md), con X funcion o tabla.

# Diseño: quién empuja (T50), libro que desaparece (T55) y zonas de liquidación (T58)

Las líneas citadas son de este mismo árbol (base `1babdb4e`). Nada de esto está en producción. Todo lo medido es CONTEXTO (reparto, tamaño del movimiento): ninguna pieza lleva flecha de compra o de venta.

**Orden que propongo**
1. Empezar YA las dos capturas del libro (PR-1 y PR-2): son lo único que se pierde para siempre cada día que pasa.
2. El indicador «quién empuja» (PR-4), con su valor normal al lado.
3. Corregir el texto de las dos rutas de liquidaciones (PR-5).
4. NO construir las zonas de liquidación estimadas ni un aviso de «libro cargado»: el porqué está en cada apartado.

## 1. Capturas que faltan

**Lo que se descubrió al mirar.** Las cancelaciones no se ven con fotos, pero el dato ya entra en casa: `app/libro.py` recibe TODOS los cambios de los nueve libros (`VENUES`, líneas 120-166) y los aplica
uno a uno en `Libro.pon` (253) y `Lado.pon` (184). Después solo guarda una foto cada 5 s (`fotografia`, 770; tres días) y una por minuto (`app/libro_minuto.py:18-29`; 400 días). No hace falta ninguna
conexión nueva: basta con sumar antes de tirar.

| | Qué se guarda | Tabla nueva | Tamaño al día | Coste |
|---|---|---|---|---|
| **A. Puesto y quitado** (empezar ya) | por minuto, bolsa, moneda y nivel: cantidad que se PUSO y que se QUITÓ, sobre los mismos niveles que la foto | `libro_cambio` | 38.000 filas, ~21 MB comprimidos (estimado: el doble de `libro_minuto`, que ocupa 10,6 medidos) | 1 a 3 µs por cambio (medido): cada 1.000 cambios por segundo, 0,1 a 0,3 % de un núcleo |
| **B. Libro por bandas** (empezar ya) | por minuto, bolsa y moneda: compra y venta en USD hasta 0,1 / 0,2 / 0,5 / 1 % y el alcance real | `libro_banda` | 38.880 filas, ~4 MB sin comprimir | sale de la foto que ya está en memoria |
| **C. Órdenes enormes** (después de A) | una fila por nivel que salta a 10 veces o más el umbral semanal de orden grande: cuándo aparece, cuándo se va, cuánto se ejecutó y cuánto se retiró | `libro_grande` | ~2.000 filas (1.976 medidas por minuto; con todos los cambios serán más) | mínimo |

- `retirado = quitado − ejecutado`. Lo ejecutado por minuto y nivel ya existe: `orderflow_celda` (`sql/schema.sql:3289`, 30 días). Hay que sumarlo al paso del libro (`PASOS`, `app/libro.py:76`).
- Lo que la captura A NO verá: lo que se pone y se quita dentro de los 100 ms en que Binance junta los cambios. Es un mínimo, y el texto lo dirá.
- El umbral de T41 no sirve para llamar «muro» a un nivel: lo pasan entre el 8 y el 27 % de los niveles guardados y salen 136.000 «muros» al día. Está hecho para UNA orden, no para la suma de un nivel.
- Alcance: el libro del perpetuo de BTC llega a 23 pb en Binance, 9 en OKX y 21 en Bitget. La banda de 0,5 % o 1 % se guarda VACÍA (no cero) donde no llega. `app/libro_honda.py:50` ya baja a ±2 % en OKX y Bitget cada
  30 s: la banda debe usar esa foto cuando exista y decir de cuál sale.
- Una cobertura menor de 60 s en `libro_cobertura` (`sql/schema.sql:3836`) marca el minuto como incompleto: no se rellena.
- `libro_banda` y `libro_cambio` llevan su PROPIA columna `segundos` (0 a 60, los que el libro estuvo bien ese minuto). No vale mirar después en `libro_cobertura`: `poda` (`app/libro.py:1029-1046`) borra a los tres días
  los minutos completos y deja los incompletos, así que al cabo de tres días «no hay fila» puede ser completo o perdido.
- Sigue sin existir en ninguna parte: el apalancamiento de cada posición y de quién es cada orden. No hay captura que lo dé.

## 2. T50 · Indicador «quién empuja»

**Cuenta** (`scripts/empuje.py`, `indicador`): ventana de 60 minutos cerrados; dos métodos (varianza explicada y empuje con el impacto de los 7 días anteriores). Si discrepan en más de 20 puntos o de lado, calla.
**Ruta nueva** `GET /api/flujo/empuje?symbol=BTC`, junto a `/api/flujo/neto` (`app/rutas/contexto.py:765`). Lee `orderflow_minuto` (`sql/schema.sql:3397`) solo en horas marcadas en `orderflow_minuto_hecha`, igual que
`app/flujo_neto.py:23-31`, y el cierre de 1 min de `ohlcv`. No se amplía `/api/flow/spot-vs-perp` (`app/rutas/contexto.py:258`): es de una sola bolsa y de velas de 4 h y un día.
**Tabla nueva** `empuje_hora` (72 filas al día): el resultado de cada hora con su versión de cuenta; hace falta para dibujar la serie y para que nadie recalcule el pasado con otra regla.

```json
{"symbol": "BTC", "desde": "…T14:00Z", "hasta": "…T15:00Z", "estado": "futuros",
 "futuros_pct": 88, "spot_pct": 12, "normal_futuros_pct": {"mediana": 71, "p10": 52, "p90": 86}, "metodo_a_pct": 81, "metodo_b_pct": 95,
 "n_minutos": 60, "r2": 0.62, "movimiento_pb": 41, "mercados": ["binance_usdm", "…"], "faltan": [],
 "vale_para": "explica la hora pasada; no anticipa la siguiente", "version": "empuje-v1", "motivo": null}
```

| estado | texto exacto | cuánto sale (2023-2025) |
|---|---|---|
| `futuros` | «En la última hora empujó sobre todo futuros: 88 %, spot 12 % (estimado). Lo normal en BTC es 71 % (de 52 a 86). n 60 minutos, 14:00-15:00Z, 6 bolsas. Explica lo pasado, no lo que viene.» | 10-17 % de las horas |
| `spot` | «En la última hora empujó sobre todo spot: 63 %…» (mismo final) | 0,03-0,4 % |
| `los dos` | «Empujaron los dos: futuros 55 %, spot 45 %…» | 0,3-2,6 % |
| `no se distingue` | «No se distingue quién empuja: las dos cuentas no coinciden.» | 30-37 % |
| `sin empuje` | «El precio casi no se movió en la última hora: no hay empuje que repartir.» | 46-57 % |
| `no se explica` | «El precio se movió, pero el flujo de estas bolsas no lo explica.» | menos del 0,2 % |
| `sin dato` | «Falta dato: solo 48 de 60 minutos con las seis bolsas.» | se declara, nunca se tapa |

- **Lo normal va SIEMPRE al lado** (`tablas/E5_normal.tsv`): en una hora corriente con movimiento sale futuros 69-72 % en BTC, 73-77 % en ETH y 73-80 % en SOL. Un «futuros 70 %» suelto parece noticia y es lo de cada día.
- **Por qué calla tanto.** Las dos cuentas miden cosas distintas: la A reparte la variación (mediana 57 % en BTC) y la B el empuje neto en dólares (mediana 86 %); en dos de cada tres horas con movimiento se separan más de 20
  puntos. Por eso `spot` casi no sale: cada cuenta sola lo diría en el 2-8 % de esas horas, las dos a la vez en menos del 0,6 %. No se ha retocado; decir «más spot que de costumbre» (fuera de p10-p90) es otra regla y pide su propio preregistro.
- La frase «el largo se apoya en spot» solo puede salir con el estado `spot`. En 2.989 subidas de 4 horas se sostuvo en 13.
- Se congela con los SEIS mercados medidos. Con los nueve de casa la parte de futuros baja 1-5 puntos (sobre todo por Coinbase, el 20-22 % del spot): se puede enseñar aparte, con otra versión.
- Sin aviso al móvil y sin botón: salir cuando cambia el líder está SIN CALIBRAR (53 casos).
- **Coste en vivo:** 4-7 ms por moneda y lectura (medido tres veces, con la máquina libre y ocupada); los impactos de 7 días se recalculan una vez por hora (90.720 filas por moneda) y la ruta sirve la última fila de `empuje_hora`.
  Retraso: la hora se marca completa a los 10 minutos (`app/config.py:170`), así que lo de 14:00-15:00Z sale hacia las 15:11Z. Quien quiera menos retraso tendría que leer minutos sin cerrar: no se propone.

## 3. T55 · Libro

**No hay aviso que hacer hoy.** «Libro cargado» avisa del tamaño del movimiento, no de la dirección, y se midió con las bandas públicas del perpetuo de BTC (1 % y 5 %), que se publican al día siguiente. En vivo no
las tenemos: nuestro libro de ese mercado llega a 0,23 %. Antes de un aviso hace falta la captura B y comprobar que la banda propia dice lo mismo que la pública (PR-6).
Contrato para cuando exista, dentro de `/api/libro/ultimo` (`app/rutas/libro.py:130`), campo `cargado`:
`{"banda_pct": 1, "lado": "compras", "percentil_30d": 93, "bolsas": […], "sin_alcance": […], "texto": …}`
- Texto: «El libro está más cargado de compras de lo normal (percentil 93 de 30 días). Otras veces el precio se movió un 10-15 % más en la hora siguiente, hacia cualquiera de los dos lados.»
- Prohibido decir «acumulación» (n 830 en días movidos: no se sostiene) y «soporte».
**Muros**, texto si algún día se pintan: «Nivel grande de venta en 64.250, lleva 1 minuto. Estimado: 86 de cada 100 así desaparecen en una hora sin que el precio los toque.» La sospecha solo con la captura A y con
estas palabras: «posible orden que se retira al acercarse el precio (estimado; no se puede saber la intención)». La palabra «spoofing» no se usa como hecho en ninguna pantalla.

## 4. T58 · Zonas de liquidación

**Lo que hay hoy no estima nada.** `/api/liquidation-map` (`app/rutas/contexto.py:293`, `app/scalp_logic.py:3783-3893`) y `/api/scalp/liquidation-levels` (`app/rutas/scalp.py:386-456`) suman liquidaciones YA EJECUTADAS por
precio (3 h y 1 h). No llevan OI, apalancamiento ni funding.
**La estimación hacia adelante no se construye.** Se escribió una de antemano (`scripts/zonas.py`: OI que entra, apalancamientos 10/25/50/100, 0,5 % de mantenimiento, 7 días) y acierta lo mismo que una zona al azar en las
tres monedas y en las cuatro muestras; poner ahí el objetivo tampoco deja más. Volver a probar otros supuestos hasta que uno salga es buscar suerte.
**Sí conviene (PR-5):** que las dos rutas lo digan. `liquidation-map` ya lleva la nota; `liquidation-levels` no, y su nombre invita a leerla como niveles futuros. Campo común `tipo: "ejecutadas"` y texto: «Liquidaciones que YA
pasaron en la última hora. No señalan dónde vendrán las siguientes: acertaron lo mismo que las mismas zonas puestas al otro lado del precio.»
Si aun así se quiere la zona en pantalla: `{"estimado": true, "acierto_pct": 4.2, "acierto_al_azar_pct": 3.7, "n_horas": 2403, "supuestos": {…}}`, con los dos aciertos juntos en el mismo renglón.

## 5. Plan de PR

| PR | Tamaño | Qué | Hecho cuando (medible) |
|---|---|---|---|
| 1 | S | Captura B: `libro_banda` en la escritura del minuto (`escribe_minuto`, `app/libro.py:840`), con partición y retención de 400 días | 24 h seguidas con fila en ≥ 99 % de los minutos que `libro_cobertura` da por completos (mirado el mismo día, antes de que los borre); recalcular un día desde `libro_minuto` da lo mismo con error relativo < 1e-9 donde la foto es la misma; ni un 0 donde el alcance no llega |
| 2 | M | Captura A: `libro_cambio`; suma en `Libro.pon`, se vacía al cerrar el minuto; una foto nueva o un salto de numeración NO cuenta como puesto ni quitado | en una grabación de una hora: `foto inicial + puesto − quitado = foto final`, exacto en Decimal, en cada nivel que está al alcance en las dos fotos y en los nueve libros; CPU del servicio < +5 % (tope: un núcleo) y memoria bajo su tope de 384 MB (`deploy/140/coinalyze-libro.service:28-29`); tamaño medido en 7 días y anotado |
| 3 | M | Captura C: `libro_grande`, con `ejecutado` y `retirado` | la suma por día de `retirado` cuadra con A menos `orderflow_celda` al 1 %; menos de 20.000 filas al día |
| 4 | M | Ruta `/api/flujo/empuje`, tabla `empuje_hora` y su tarea horaria | en 30 días de `orderflow_minuto`, X y estado iguales a los de `scripts/empuje.py` (diferencia < 0,1 puntos, 100 % de estados); quitar 7 minutos al azar da `sin dato`; p95 de la ruta < 50 ms |
| 5 | S | Texto y campo `tipo` en las dos rutas de liquidaciones | una prueba por ruta exige el campo y la frase; ninguna cifra cambia |
| 6 | L | Remedir T55 con A, B y C | 90 días de captura A (si arranca el 2027-01-04, el 2027-04-05): cuántos muros se RETIRAN, cuántos se EJECUTAN y cuántos se mueven, con preregistro nuevo; acuerdo de la banda propia con la pública ≥ 0,9 de correlación o no hay aviso |

**Pantallas:** las últimas, y solo leen las rutas de arriba. Dato que falta = «sin dato» con su motivo, nunca un cero ni un 50/50.
**Confirmación:** `scripts/confirma.py lee 2027-09-24` y `lee 2028-12-24`, una vez cada una. Si el reparto entre futuros y spot no se confirma, el indicador se retira.

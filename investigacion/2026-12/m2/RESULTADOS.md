# M2 · primer toque y correccion de sigma · RESULTADOS (2026-12-17)

Preregistro: `preregistro.md` (sha en `PREREGISTROS.tsv`: version inicial antes de la primera corrida; enmienda 1 antes de abrir
el sellado, junto con la eleccion congelada y el codigo). Todas las pruebas: `HIPOTESIS.tsv` (1.201 filas: 1.038 preregistradas,
144 de A en el sellado como replica que no decide, 16 EXPLORATORIAS, 3 descriptivas). Tablas completas en `tablas/`.
Remuestreo: bloques de mes, 10.000 replicas, semilla 32052 (sorteos identicos a `lib_medidas.bootstrap_bloques`: diferencia 0,0).

## 1. ¿3 y 9 dias son ventanas historicas u horizontes de sigma?
**En lo que midio el asistente (#34b) son HORIZONTES hacia delante, con la sigma de UN dia estirada con raiz(h).**
- `guiones-asistente/m2.py:3` define `H={'8h':8*3600,'1d':86400,'3d':3*86400,'9d':9*86400}`; `m2.py:20-25` usa `hs` como largo de la
  ventana FUTURA (`nb=hs//300`, velas desde la entrada) y `m2.py:38` avanza `t+=hs` (sin solape); `m2.py:27` fija
  `sg=math.sqrt(math.exp(P[d])*hs/86400)`: P[d] es la prevision HAR de ln RV de UN dia (`m1.py:27-31`, guardada en `m1.py:90`), o sea
  sigma diaria x raiz(h), sin Jensen. El preregistro del asistente lo dice igual (`prereg34.md:5`).
- **En el repo, 1d/3d/9d son ventanas o marcos HISTORICOS, no horizontes de sigma:** `app/scalp_logic.py:1220-1229` (`_ALERT_HORIZONS`:
  estructura por pivotes; `scalp_logic.py:2466-2477` toma hasta 400 sesiones pasadas y `_dsr` (`:2425-2430`) se queda con una de cada
  n: «9d» = barras de 9 sesiones hacia atras); `app/scalp_logic.py:2010-2019` (`_DIVERGENCE_WINDOWS`: ventanas de n sesiones pasadas;
  `:2345` «1d..9d son sesiones»); `app/ai_context.py:1271` (`MESA_FRAME_HORIZON` «largo»: «9d» = que estructura pasada mira el marco,
  usado en `:1575`); `app/entradas/vista.py:65` (texto: LARGO «horizonte de 9 dias», sin sigma).
- **Implicacion:** el repo no tiene ninguna sigma a 3 d o 9 d; la unica es la de #34b y es un horizonte. Por tanto aplica el contraste
  `raiz(suma de varianzas previstas)` contra `sigma diaria x raiz(h)` (seccion 2). Las etiquetas iguales (3d, 9d) nombran dos cosas
  distintas: no se puede usar la tasa base de #34b a 9 d como si describiera el marco «largo» de la mesa sin decir que es otra cosa.

## 2. Correccion de sigma contra la varianza realizada posterior
Variantes (lista cerrada del preregistro): A = asistente; AJ = A con Jensen; D = HAR directo al horizonte con Jensen lognormal;
DH = directo con Duan por tercil; I = HAR iterado; E = sigma de excursion (no es varianza). Anclas diarias a las 00:00Z.

QLIKE medio (media de BTC, ETH, SOL), ajuste+seleccion (AS), N bruto ~1.500 anclas por simbolo (N efectivo = N/h):

| horizonte | A | AJ | D | DH | I |
|---|---|---|---|---|---|
| 8 h | 0,349 | 0,375 | 0,356 | 0,360 | (= D) |
| 1 d | 0,374 | 0,333 | (= AJ) | 0,335 | (= D) |
| 3 d | 0,395 | 0,330 | **0,303** | 0,313 | 0,316 |
| 9 d | 0,458 | 0,366 | **0,283** | 0,302 | 0,296 |

- Familia M2-QL (39 pruebas, Holm): 23 mejoras significativas sobre A (todas las de AJ, D e I a 3 d y 9 d salvo D en SOL 9 d; AJ a
  1 d en los tres; 3 de DH) y 2 empeoramientos (AJ a 8 h en BTC y ETH). D contra A, AS: BTC 3 d -0,116 [-0,198; -0,057], 9 d -0,200
  [-0,372; -0,079]; ETH -0,099 y -0,176; SOL -0,060 y -0,148 (9 d SOL no pasa Holm).
- **Eleccion con AS (congelada): sigma_var = D** (QLIKE 3 d y 9 d: D 0,293; I 0,306; DH 0,308; AJ 0,348; A 0,426).
- **SELLADO (una vez), S-QL, D contra A:** BTC 3 d 0,297 -> 0,222 (dif. -0,075 [-0,130; -0,029]), 9 d 0,338 -> 0,205 (-0,133
  [-0,256; -0,027]); ETH -0,069 [-0,115; -0,029] y -0,128 [-0,247; -0,028]; SOL -0,059 [-0,153; +0,006] y -0,135 [-0,338; +0,026].
  Holm (6 pruebas): 4 rechazos (BTC y ETH); SOL mismo signo, sin significacion. N bruto 531 y 525 anclas (N efectivo 177 y 58).
- Sesgo media RV / media sigma^2 por tercil de sigma prevista (bajo / medio / alto; cortes del pasado), BTC:

| | A (AS) | D (AS) | A (SELLADO) | D (SELLADO) |
|---|---|---|---|---|
| 1 d | 1,38 / 1,13 / 1,26 | 1,09 / 0,91 / 0,99 | 1,19 / 1,35 / 1,27 | 0,92 / 1,04 / 0,98 |
| 3 d | 1,53 / 1,21 / 1,12 | 1,01 / 0,90 / 0,90 | 1,34 / 1,42 / 1,19 | 0,99 / 0,89 / 0,93 |
| 9 d | 1,73 / 1,28 / 0,96 | 0,93 / 0,81 / 0,78 | 1,57 / 1,49 / 1,15 | 0,87 / 0,84 / 0,93 |

  A tiene dos errores: (1) nivel: exp(prevision de ln RV) no es la varianza prevista; a 1 d la RV media es 1,07-1,42 veces su
  sigma^2 en los tres terciles y simbolos (AS) (Jensen); (2) forma: a 3 d y 9 d se queda corta en calma y no en turbulencia (falta
  de reversion a la media). D quita el segundo y casi todo el primero, pero se pasa hasta un 20 % a 9 d (y mas en SOL SELLADO,
  tercil alto: 0,62). DH se pasa mas (BTC AS: 0,73-0,97).
- A 8 h desde las 00:00Z, A parece calibrada (0,98 / 0,84 / 0,99) porque los dos errores se cancelan: sin Jensen (bajo) y un tercio del
  dia para el bloque 00-08Z, que es el mas tranquilo (alto). Con Jensen solo (AJ) sale 0,78 / 0,68 / 0,78. Ver seccion 5.

## 3. Primer toque: tasas, ambiguedades y Brier
Replica de #34b (A, velas de 5 min, empate = SL, terciles del tramo, asignacion por entrada): **coincide al entero** en BTC
(SELLADO 1 d n = 532: largo TP 28 [23, 32] SL 32, corto 32 / 28; 3 d n = 177: 31 [24, 37] / 30; 9 d n = 58: 22 [12, 33] / 36;
terciles 8 h -1 / +6 / +2, 1 d +7 / +8 / +8, 3 d +15 / +26 / +5, 9 d +22 / +33 / +13; SOL 9 d SELLADO +33 [+3, +62]). Unica
diferencia: BTC 8 h SELLADO n = 1.597 frente a 1.598 (mi ancla pierde la ventana de las 08:00Z del ultimo dia; declarado).

Tasas a 1 min, AS, BTC, sigma E (elegida; ver seccion 4). TP primero [IC 95 %] / SL primero / vencimiento, en %:

| h | N ef. | largo 1:1 | corto 1:1 | largo 2:1 | corto 2:1 |
|---|---|---|---|---|---|
| 8 h | 4.839 | 30,4 [29,1; 31,7] / 31,8 / 37,8 | 31,8 [30,5; 33,1] / 30,4 / 37,8 | 9,1 [8,3; 9,8] / 33,7 / 57,2 | 9,6 [8,6; 10,6] / 32,0 / 58,4 |
| 1 d | 1.613 | 30,4 [28,3; 32,5] / 30,9 / 38,7 | 30,9 [28,8; 33,1] / 30,4 / 38,7 | 8,6 [7,2; 10,0] / 32,4 / 59,1 | 9,7 [8,2; 11,3] / 31,2 / 59,0 |
| 3 d | 536 | 28,5 [24,6; 32,5] / 31,5 / 39,9 | 31,5 [27,6; 35,4] / 28,5 / 39,9 | 8,6 [6,4; 10,9] / 32,5 / 59,0 | 9,7 [7,1; 12,4] / 30,2 / 60,1 |
| 9 d | 178 | 28,6 [21,5; 36,3] / 28,1 / 43,3 | 28,1 [21,4; 35,0] / 28,6 / 43,3 | 7,3 [3,8; 11,2] / 28,1 / 64,6 | 7,3 [3,8; 11,4] / 30,3 / 62,4 |

SELLADO, BTC, E: 8 h (1.597) largo 1:1 29,9 [27,6; 32,2] / 33,9 / 36,3; 1 d (532) 29,1 [24,4; 33,8] / 34,4 / 36,5; 3 d (177) 28,8
[22,9; 34,7] / 30,5 / 40,7; 9 d (58) 20,7 [12,5; 29,3] / 34,5 / 44,8. ETH y SOL y la sigma A: `tablas/tasas.tsv`, `tasas_sellado.tsv`.
Paseo aleatorio continuo: 1:1 TP 31,5 / SL 31,5 / vence 37,1; 2:1 TP 4,5 / SL 31,7.
- **Sin direccion:** P(TP largo) - P(TP corto): 0 rechazos de 24 con A, 1 de 24 con E en AS (ETH 8 h, -2,3 puntos), 0 de 24 en SELLADO.
- **Ambiguedades (las dos barreras en la misma vela), A, todas las ventanas de los tres tramos y simbolos:** a 5 min, 1 ventana en
  BTC y 1 en ETH con barreras 1:1 (cada una cuenta en largo y en corto) y 1 en ETH con 2:1; a 1 min queda 1 (ETH 8 h, 2:1). Con E
  en AS: 1 ventana a 1 min (ETH 8 h, 1:1); en SELLADO, 0. Resueltas con aggTrades reales: la de A fue TP (el +2 sigma 30,0 s antes
  que el -1 sigma); la de E fue SL para el largo y TP para el corto (16,9 s). Efecto sobre cualquier tasa: 1 de 4.839 ventanas
  (0,02 puntos); las dos cotas (empate = SL / empate = TP) estan en `tablas/tasas.tsv` y difieren como mucho esos 0,02 puntos. El
  empate = SL del asistente no movio nada.
- **Brier fuera de muestra** (probabilidad con solo pasado, purga de un horizonte; 6 sucesos x 4 horizontes x 3 simbolos = 72):
  - Frecuencia pasada incondicional contra constante del paseo: con A gana la frecuencia solo a 8 h (seleccion 3 de 72 rechazos;
    SELLADO 6 de 72, los seis a 8 h: tocar 1 sigma BTC -0,0086, ETH -0,0085, SOL -0,0098; A en SELLADO es replica). Con E: 2 de 72
    (seleccion) y 3 de 72 (SELLADO), todos en barreras 2:1 a 8 h. A 1 d, 3 d y 9 d no hay ninguna diferencia significativa: E, BTC
    1 d SELLADO, tocar 1 sigma: Brier 0,232 con la frecuencia pasada y 0,232 con el paseo (diferencia +0,0004, p 0,17), n = 532.
  - Frecuencia por tercil de sigma contra incondicional: en seleccion, A 1 rechazo de 72 (a mejor, -0,0004) y E 1 de 72 (a peor);
    en SELLADO, A 0 de 72 y E 1 de 72 (a peor). **El tercil de sigma no da ventaja predictiva fuera de muestra.**
- **Costes (descriptivo, R4):** resultado bruto medio por operacion, BTC AS con E: 8 h largo 1:1 -1,0 pb [-4,6; +2,4], 1 d -0,6
  [-9,2; +7,8], 3 d -17,5 [-51,3; +16,8], 9 d -15,4 [-129; +100]; 2:1 igual de planos. De 96 celdas (3 simbolos x 4 h x 4 esquemas x
  A y E) ninguna tiene el IC por encima de 0 (ni por debajo). Neto = bruto - 11 pb (comision total del encargo) y - 13 pb con
  estres: ninguna celda tiene el IC del neto por encima de 0 (columnas en `tablas/costes.tsv`). En SELLADO (48 celdas, E) 2 quedan por encima de 0 y 2 por debajo (BTC 9 d corto 2:1 +153 pb [+3; +315], n = 58,
  sin corregir por multiples pruebas): no decide. Diferencial, deslizamiento por tamano (200 / 1.000 USD) y funding NO medidos aqui.

## 4. Calibracion por tercil (lo que fallo en #34b)
P(tocar +-1 sigma) tercil bajo menos tercil alto, en puntos; terciles con cortes del PASADO (365 anclas previas), 1 min, AS
(BTC / ETH / SOL; * = rechaza con Holm en la familia de 63):

| h | A (sigma x raiz h) | D | E |
|---|---|---|---|
| 8 h | +1 / 0 / +5 | +1 / +3 / +6 | -2 / -3 / 0 |
| 1 d | +12* / +5 / +12* | (= AJ) +10* / +7 / +11 | +5 / 0 / +6 |
| 3 d | +24* / +14 / +18 | +18* / +6 / +4 | +12 / 0 / +6 |
| 9 d | +27 / +13 / +36* | +12 / +1 / +28 | -12 / -14 / +18 |

Media de |diferencia| en 1 d, 3 d, 9 d: A 17,9; AJ 20,5; I 12,7; D 10,8; DH 10,4; **E 8,1 -> sigma_bar = E** (regla del preregistro).
El fallo de #34b se confirma con cortes del pasado (no era un efecto de cortar dentro del tramo) y Jensen solo no lo arregla.

**SELLADO (una vez; hipotesis nueva «la sigma corregida elimina la diferencia a 1 d, 3 d y 9 d»), media de los tres simbolos:**

| h | N ef. | E | A (mismas ventanas) | pareada A - E | decision (regla: IC dentro de +-5 = ELIMINA) |
|---|---|---|---|---|---|
| 1 d | 1.596 | +0,7 [-5,0; +6,5] | +4,5 [-1,7; +10,9] | +3,8 [+0,8; +7,7], p Holm 0,17 | INCONCLUSO |
| 3 d | 531 | -3,5 [-19,7; +14,0] | +9,5 [-8,2; +26,5] | +13,0 [+6,5; +18,9], p Holm 0,003 | REDUCE |
| 9 d | 174 | +5,5 [-10,5; +24,0] | +24,2 | +18,7 [+4,1; +37,1], p Holm 0,17 | INCONCLUSO |

Familia secundaria con D (enmienda 1): 1 d +4,5 [+0,2; +9,2] (p Holm 0,61), 3 d +4,6 [-10,9; +18,8], 9 d +14,6 [-6,4; +35,8]; pareadas
con A sin significacion: INCONCLUSO en los tres. Por simbolo ninguna de las 18 diferencias pasa Holm. Terciles desiguales en el
sellado (BTC 1 d: 224 ventanas en el bajo, 162 en el alto): la volatilidad del sellado es baja frente a su ano anterior.

## 5. Otras horas de inicio (00, 04, 08, 12, 16, 20 Z)
- Con A y ventanas de 8 h la tasa base depende mucho de la hora: P(tocar 1 sigma), AS, BTC 40 / 37 / 58 / 65 / 56 / 51 %; ETH 46 / 41 /
  60 / 66 / 58 / 54; SOL 48 / 42 / 57 / 63 / 55 / 53. Familia M2-HORA-TASA-A: 11 rechazos de 60, todos a 8 h (BTC 12Z - 00Z = +24,5
  [+20,4; +28,7]). La calibracion por tercil cambia en 2 de 60 (8 h, 20Z: +17,7 BTC, +17,8 ETH). **A 1 d, 3 d y 9 d la hora no cambia
  nada** (0 rechazos; en BTC, diferencias de 0 a 3 puntos).
- Con E (sigma propia de cada hora de inicio, con datos hasta la entrada): 0 de 60 en tasa y 0 de 60 en calibracion (AS); BTC 60 / 58 /
  62 / 66 / 65 / 62. En SELLADO: 2 de 60 en tasa (BTC 8 h 20Z -7,6; ETH 8 h 08Z +5,4) y 0 de 60 en calibracion.
- Lo que significa: el «8 h» de #34b mezcla tres bloques con volatilidad intradia distinta bajo una sigma comun; su 25 / 28 % es un
  promedio de tasas que van de ~37 % a ~65 % de toque.

## DECISION del modulo
1. **Sigma de varianza a h dias: usar el HAR directo al horizonte con Jensen (D = raiz(h * exp(f_h + s2_h/2))), no sigma diaria x
   raiz(h).** Medido: QLIKE menor en AS (Holm) y en el SELLADO para BTC y ETH a 3 d y 9 d; SOL mismo signo sin significacion.
2. **Sigma para BARRERAS: candidata E (HAR directo sobre la excursion maxima, cuantil del toque del paseo).** En el SELLADO sus
   diferencias de tercil son las mas cercanas a 0 y reduce frente a A a 3 d (Holm), pero NO se demuestra que las elimine (INCONCLUSO a
   1 d por 1,5 puntos de IC y a 9 d por muestra). Queda como diseno a vigilar, no como hecho.
3. **Tasa base:** sin direccion; con una sigma calibrada el paseo aleatorio continuo (TP primero 31,5 % a 1:1; 4,5 % a 2:1) predice
   tan bien como la frecuencia medida (Brier). La frecuencia medida solo hace falta si se mantiene la sigma A a 8 h.
4. **M2 no es una estrategia:** esperanza bruta indistinguible de 0 en todas las celdas de AS; ninguna cubre 11 pb con su IC.
   Sirve de vara de medir (T36/T46).
5. **Hora de inicio:** a 8 h la sigma tiene que ser la del bloque horario de la entrada; a 1 d o mas, da igual.

## LIMITES
- Un solo mercado (perpetuo de Binance). RV de 5 min como «verdad» de la varianza. TP y SL ejecutados en la barrera (sin huecos).
- 9 d en el SELLADO: 58 ventanas por simbolo; IC de +-15 a +-30 puntos. Los tres simbolos estan correlacionados (los IC de las
  medias usan bloques de mes comunes, pero el N efectivo real es menor que la suma).
- Familias de 60-72 pruebas con Holm: poca potencia para efectos pequenos. Las replicas con un tercil vacio se descartan (regla
  fijada antes de abrir; fraccion valida en `tablas/cal_sellado.tsv`: >= 0,999 a 3 d y 9 d). A 9 d el tercil alto del sellado
  tiene solo 9-19 ventanas por simbolo (el bajo, 23-34).
- El ensayo del codigo del sellado se corrio sobre el tramo de SELECCION (parte de AS, ya vista): no gasta el sellado, pero ensena
  algo incomodo (ver «lo que no funciono»).
- Costes: solo los 11 pb y el estres de +2 pb; sin diferencial, deslizamiento por tamano ni funding (holds de 3-9 d pagan funding).
- E fija su nivel con el cuantil del paseo continuo (0,6292); otra referencia cambia el nivel, no la comparacion entre terciles.

## Condicion de REFUTACION
- De D: que en datos nuevos el QLIKE de D no sea menor que el de A a 3 d y 9 d (IC de la diferencia que incluya 0 en BTC y ETH).
- De E: que en datos nuevos la media de la diferencia de terciles vuelva a excluir 0 (como A en AS) o que la pareada A - E deje de ser
  positiva. Con la regla preregistrada hoy NO esta ni confirmada ni refutada a 1 d y 9 d.
- De la tasa base: que P(TP largo) - P(TP corto) excluya 0 con Holm en una muestra nueva.

## Lo que NO funciono
- Ninguna sigma «elimina» la diferencia de terciles con el criterio preregistrado (+-5 puntos) en el SELLADO.
- **Inestabilidad por tramo (EXPLORATORIO, del ensayo sobre seleccion 2024-01..2025-06):** en ese tramo solo, E dio +3,3 [-2,4; +9,9] a
  1 d pero +27,5 [+17,6; +40,5] a 3 d y +24,2 [+11,2; +36,9] a 9 d; D +7,8, +27,8 y +37,6. Es decir, las dos correcciones fallan en
  seleccion y aciertan en el sellado: la calibracion por tercil no es estable en el tiempo.
- DH (Duan por tercil) se pasa de varianza y no mejora a D. I (iterado) empata con D a 3 d y pierde a 9 d (queda corto en calma: 1,20).
- D no mejora a A a 8 h desde las 00:00Z (A acierta por cancelacion de errores). En SOL la mejora de D no es significativa en el sellado.
- Condicionar la probabilidad al tercil de sigma no mejora el Brier en ningun horizonte.

## Lo que se le fue al asistente (con evidencia)
1. **Jensen:** uso exp(prevision de ln RV) como varianza. Media RV / media sigma^2 a 1 d = 1,38 / 1,13 / 1,26 (BTC AS) y 1,19 / 1,35 /
   1,27 (SELLADO): la sigma de #34b es un 6-17 % corta en desviacion tipica en todos los terciles.
2. **La «buena calibracion a 8 h» es una cancelacion** entre ese sesgo y la estacionalidad intradia (seccion 5): con otra hora de
   inicio la misma sigma toca del 37 al 65 %.
3. **Diagnostico incompleto del fallo a 1 d:** lo atribuyo a estirar con raiz(h), pero a 1 d no hay estiramiento y la diferencia
   sigue (+12 / +5 / +12 en AS con cortes del pasado). Parte del problema es que varianza prevista y probabilidad de toque no son lo
   mismo: con la varianza bien nivelada (AJ) el tercil bajo sigue tocando mas (+10 / +7 / +11).
4. **Referencia del paseo:** el 33 / 67 preregistrado ignoraba el plazo (lo corrigio despues con una simulacion de 61 % de toque);
   la serie exacta con vigilancia continua da 62,9 % y TP 31,5 / 4,5 %.
5. **No se le fue:** el empate = SL (3 ventanas ambiguas a 5 min en siete anos y tres simbolos) ni los terciles cortados dentro del tramo (el efecto sigue
   con cortes del pasado). Sus cifras puntuales se reproducen al entero.

## CIFRAS CLAVE PARA CONTRASTE (para recalcular con codigo ajeno)
- **C1 · QLIKE de A, BTC, 3 d, SELLADO.** Solo con `comun/har_BTCUSDT.tsv`: para cada dia d de 2025-07-01 a 2026-12-13 (531 dias),
  RV3 = rv(d) + rv(d+1) + rv(d+2), s2 = 3 * exp(f_har(d)), QLIKE = RV3/s2 - ln(RV3/s2) - 1. **Media = 0,2969.**
- **C2 · QLIKE de D, mismos dias.** f = regresion de ln(RV3/3) sobre (1, ln_rv(d-1), media de los 7 ln_rv previos, media de los 30
  previos), expansiva desde la fila 30, solo filas k con k + 3 <= i, reentreno al cambiar de mes, minimo 365 filas; s2 = 3 * exp(f +
  varianza residual del entrenamiento / 2) (varianza residual = media de residuos al cuadrado, sin grados de libertad). **Media = 0,2215; diferencia D - A = -0,0754, IC 95 % [-0,1296; -0,0295]** (bloques de
  mes de d, 10.000 replicas, semilla 32052).
- **C3 · Primer toque, BTC, 1 d, SELLADO, sigma A.** Ventanas 00:00Z de 2025-07-01 a 2026-12-14 (532); entrada = apertura del minuto
  00:00; sigma = raiz(exp(f_har(d))); maximos y minimos de 1 min de `k1m_BTCUSDT.npz`, en logaritmos. **Toca +-1 sigma 319 de 532 =
  59,96 %; largo 1:1: TP primero 147 (27,63 %), SL primero 172 (32,33 %); 0 ambiguas a 1 min y a 5 min.**
- (Orientativa) C4 · BTC, AS, 8 h, sigma A: P(tocar) con inicio 00Z 40,1 % y 12Z 64,6 % (n = 1.523 cada una; diferencia +24,5
  [+20,4; +28,7]); la muestra exacta depende de los cortes de tercil del pasado (ver `m2_mide.py: horas_seccion`).

## Ficheros
`preregistro.md`, `PREREGISTROS.tsv`, `HIPOTESIS.tsv`, `COMANDOS.sh`, `scripts/` (m2_base.py, m2_mide.py, m2_ambiguas.py,
m2_decision.py, m2_resumen.py, m2_inspecciona.py), `tablas/` (replica_34b, ql, sesgo_tercil, cal, tasas, brier, horas, costes y sus
`_sellado`; eleccion.json). Detalle por evento (privado): `/datos/investigacion/fable-1216/m2/` (detalle_<SIMBOLO>.npz,
ambiguas_1min*.tsv, ambiguas_resueltas.tsv, SELLADO_MIRADO.json, ensayo/). Logs: `/home/impl/logs/fable-inv/m2/`.

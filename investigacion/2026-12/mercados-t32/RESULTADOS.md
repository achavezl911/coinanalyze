# Mercados y T32 · resultados (W5) · 2026-12-17

Preregistro: `preregistro.md` (sha 6296d674…, 20:19:20Z, antes de medir). Lista de confirmacion congelada antes de abrir
el sellado: `tablas/a_confirmar.tsv` (sha 88ea481f…, 20:25:59Z). Todas las pruebas: `HIPOTESIS.tsv` (1.674 filas =
837 pruebas x desarrollo y sellado). Tablas agregadas: `tablas/`. Nada de esto es una senal: es descripcion para diseno.

Muestras: DESARROLLO = ajuste (2020-01..2023-12) + seleccion (2024-01..2025-06). SELLADO = 2025-07-01..2026-11-12 en A y B
(operaciones reales) y ..2026-12-15 en C y D (velas oficiales de Binance perpetuo). El sellado se corrio UNA vez.
IC 95 % de bootstrap por bloques (10.000 replicas, semilla 32052; bloque = mes en A, C, D; dia en B). p de Holm por familia
con p normal de z = estimacion/error bootstrap (declarado en el preregistro).

## DECISION

1. **M1/M2 medidos en Binance valen para Bybit y OKX (perpetuo y spot) desde 2022.** La RV diaria de 5 min equivale en las
   12 combinaciones, en desarrollo y en el sellado (12/12): la sigma difiere < 1 % y la correlacion de ln RV es >= 0,997.
   Excepcion: Bybit perpetuo en 2020-2021 (RV un 5-10 % menor que Binance): no calibrar con ese tramo de Bybit.
2. **Liderazgo: no hay nada que usar a 1, 5 o 15 min.** El pico esta en desfase 0 en las 246 combinaciones medidas. La unica
   asimetria que se confirma es Binance perpetuo -> Binance spot a 1 min en BTC y SOL, y es minuscula (ASIM -0,017 y -0,012).
   La asimetria Binance -> Bybit del ajuste (-0,043 en BTC) NO se confirma: en el sellado cambia de signo (+0,004).
3. **Direccion por hora o dia: ruido.** 0 de 279 pruebas pasan Holm en desarrollo (p Holm minima 0,30). No entra en nada.
4. **Magnitud por hora: SI entra en M2/T46.** La RV de una ventana de 4 h que empieza a las 12 UTC es 2,2 veces (desarrollo)
   y 2,7 veces (sellado, horas fijadas antes) la de la que empieza a las 04 UTC: la sigma «diaria x raiz(h)» se equivoca hasta
   en un factor ~1,5-1,6 segun la hora de entrada. Multiplicar la varianza base por g(hora) reduce el QLIKE a 4 h un 9,4 %
   (BTC), 9,3 % (ETH) y 7,9 % (SOL) en el sellado; confirmado 3/3.
5. **T32 (descriptor): el percentil de volatilidad vale; la tendencia no aporta.** El regimen de volatilidad es persistente
   (se repite a 24 h el 61-69 % de las veces frente a una frecuencia del 33-37 %) y dice cuanto se equivoca la «sigma de ayer»:
   en BAJO la RV de las 24 h siguientes es ~1,6 veces la de las 24 h previas; en ALTO, ~0,75-0,9 veces. La tendencia (Z de 24 h)
   no persiste a 24 h, no predice la direccion (2 de 54 pasaron en desarrollo; 0 confirmadas, con signo contrario) y su efecto
   sobre la magnitud no se confirma (0 de 9).

Que cambia: (a) T46/M2: fijar sigma al entrar con factor por hora de inicio (y, si la base es la RV de 24 h, por tercil de
volatilidad); (b) T32 se queda como descriptor con DOS campos utiles (percentil de volatilidad y hora UTC) y la tendencia
solo como etiqueta sin calibrar; (c) M1 no cambia; (d) no hace falta medir M1/M2 por bolsa.

## A. Bybit y OKX contra Binance (operaciones reales, cierres de 1 min)

Diferencia de precio |d| = |1e4 ln(cierre_X/cierre_Binance)| en pb, minutos con precio en las dos:

| simbolo | mercado | bolsa | DESARROLLO media con signo / P50 / P95 / P99 | SELLADO media con signo / P50 / P95 / P99 | N min sellado |
|---|---|---|---|---|---|
| BTC | perpetuo | Bybit | -0,30 / 1,67 / 8,44 / 13,67 | +0,06 / 0,61 / 2,12 / 4,12 | 719.954 |
| BTC | perpetuo | OKX | +2,63 / 4,36 / 7,00 / 8,71 | +0,25 / 0,62 / 2,46 / 5,99 | 719.474 |
| BTC | spot | Bybit | -0,01 / 0,65 / 2,19 / 3,55 | -0,09 / 0,47 / 1,47 / 2,31 | 720.000 |
| BTC | spot | OKX | +0,12 / 0,69 / 2,36 / 3,60 | +0,07 / 0,49 / 1,52 / 2,28 | 719.520 |
| ETH | perpetuo | Bybit | -0,59 / 1,50 / 6,87 / 10,59 | +0,06 / 0,64 / 2,31 / 4,66 | 719.954 |
| ETH | perpetuo | OKX | +2,44 / 4,30 / 7,24 / 9,24 | +0,18 / 0,66 / 2,44 / 4,98 | 719.474 |
| ETH | spot | Bybit | +0,02 / 0,61 / 2,19 / 3,78 | +0,06 / 0,52 / 1,68 / 2,57 | 719.991 |
| ETH | spot | OKX | +0,04 / 0,77 / 2,81 / 4,47 | +0,12 / 0,55 / 1,70 / 2,52 | 719.513 |
| SOL | perpetuo | Bybit | +0,40 / 1,91 / 7,46 / 12,40 | +0,05 / 1,14 / 3,25 / 4,79 | 719.953 |
| SOL | perpetuo | OKX | +2,95 / 4,45 / 9,36 / 14,19 | -0,43 / 1,04 / 2,72 / 3,90 | 719.474 |
| SOL | spot | Bybit | +0,17 / 0,95 / 7,01 / 10,59 | -0,07 / 0,97 / 2,63 / 4,08 | 719.974 |
| SOL | spot | OKX | +0,21 / 1,37 / 6,44 / 9,99 | +0,04 / 0,88 / 2,43 / 3,58 | 719.517 |

- Por ano (BTC perpetuo, P50/P99 de |d|): Bybit 2020 3,3/16,0; 2021 3,8/17,6; 2022 1,7/8,9; 2023 1,3/7,4; 2024 1,2/6,5;
  2026 0,55/2,35. OKX 2022 4,6/9,5; 2023 4,4/7,7; 2024 4,3/8,0; 2026 0,57/2,45 (`tablas/A_precio_*.tsv`).
- Hecho llamativo: el perpetuo de OKX cotizo de forma persistente ~2,4-4,6 pb POR ENCIMA del de Binance en 2022-2025H1
  (media con signo) y esa prima desaparece en el sellado (2026: +0,04 pb). Incluye diferencia de base; no se ha investigado la causa.
- Cuota de volumen USD (dias con cobertura completa en las tres; Binance / Bybit / OKX, %). DESARROLLO: BTC perp 57,3 / 21,8 /
  20,9 (1.369 d); ETH perp 51,2 / 13,4 / 35,4; SOL perp 56,8 / 23,8 / 19,4; spot BTC 63,4 / 22,4 / 14,3 (943 d); ETH 59,7 /
  20,7 / 19,6; SOL 66,5 / 17,8 / 15,7. SELLADO (499 d): BTC perp 49,9 / 24,0 / 26,0; ETH perp 47,1 / 16,3 / 36,6; SOL perp
  52,9 / 24,7 / 22,4; spot BTC 53,1 / 27,2 / 19,7; ETH 58,4 / 18,9 / 22,7; SOL 62,2 / 18,6 / 19,2. Binance pierde ~4-10 puntos.
- RV diaria de 5 min, L = ln(RV_X/RV_Binance), retornos comunes, dia con >= 250 (familia A, 12 pruebas, criterio de
  equivalencia IC en +-0,05 y corr >= 0,99):

| | DESARROLLO media L [IC], corr | SELLADO media L [IC], corr (N ~500 d) |
|---|---|---|
| BTC perp Bybit | -0,021 [-0,034; -0,009], 0,998 (1.897 d) | +0,006 [+0,004; +0,008], 0,9999 |
| BTC perp OKX | +0,002 [-0,000; +0,004], 0,9997 (1.358 d) | -0,002 [-0,004; -0,000], 0,9999 |
| ETH perp Bybit | +0,002 [-0,003; +0,007], 0,9995 | +0,010 [+0,009; +0,012], 0,9999 |
| ETH perp OKX | -0,002 [-0,004; +0,001], 0,9998 | -0,002 [-0,003; -0,000], 0,9999 |
| SOL perp Bybit | +0,009 [+0,005; +0,013], 0,9995 | +0,004 [+0,002; +0,007], 0,9997 |
| SOL perp OKX | +0,000 [-0,003; +0,004], 0,9990 | -0,002 [-0,004; +0,000], 0,9999 |
| spot (6 combinaciones) | entre -0,013 y +0,006; corr >= 0,9992 | entre -0,004 y +0,003; corr >= 0,9974 |

  Las 12 son «equivalentes» en las dos muestras. Por ano, BTC perp Bybit: 2020 L = -0,105 (P95 de |L| 0,30), 2021 -0,052,
  2022 +0,003, 2023 +0,006, 2024 +0,012. En el sellado el P95 diario de |L| es ~0,03 (sigma +-1,5 % en un dia malo).

## B. Liderazgo de precio (familia B: 45 pruebas; 15 secundarias «activos»)

- Control de relojes: c(0) es el maximo de c(-1), c(0), c(+1) en 186/186 filas de desarrollo y 60/60 del sellado. En Bybit
  perpetuo con segundos enteros (2021-12-07..2022-12-20) c(0) = 0,970 (BTC) y la asimetria es MENOR que en el resto del ajuste
  (-0,027 frente a -0,063): no hay minuto desplazado. La variante «activos» (>= 10 operaciones) da lo mismo.
- Desarrollo: 7 de 45 pasan Holm, todas con signo «Binance (o el perpetuo) adelanta». Sellado (Holm entre las 7): 2 confirmadas.

| par, 1 min | DESARROLLO ASIM [IC] | SELLADO c(-1) / c(0) / c(+1) | SELLADO ASIM [IC] | decision |
|---|---|---|---|---|
| BTC perp Binance-Bybit | -0,0434 [-0,0468; -0,0401] | -0,0148 / 0,9945 / -0,0190 | +0,0042 [+0,0027; +0,0054] | NO confirmada (signo contrario) |
| BTC perp Binance-OKX | -0,0047 [-0,0069; -0,0027] | -0,0152 / 0,994 / -0,0138 | -0,0014 [-0,0039; +0,0003] | NO confirmada |
| BTC Binance perp-spot | -0,0210 [-0,0248; -0,0176] | -0,0161 / 0,991 / +0,0010 | -0,0171 [-0,0201; -0,0147] | CONFIRMADA |
| SOL Binance perp-spot | -0,0137 [-0,0173; -0,0104] | -0,0053 / 0,968 / +0,0064 | -0,0116 [-0,0145; -0,0094] | CONFIRMADA |
| SOL perp Binance-OKX | -0,0068 [-0,0094; -0,0036] | +0,006 / 0,983 / +0,024 | -0,0172 [-0,0479; -0,0000] | NO confirmada |
| SOL spot Binance-Bybit | -0,0106 [-0,0149; -0,0053] | | -0,0024 [-0,0085; +0,0011] | NO confirmada |
| BTC perp Binance-Bybit 5 min | -0,0129 [-0,0193; -0,0086] | | -0,0001 [-0,0010; +0,0009] | NO confirmada |

- A 15 min ninguna asimetria pasa Holm; a 5 min solo la de la tabla (no confirmada).
- Lectura: la asimetria del ajuste hacia Bybit era en buena parte cierre viejo de un mercado con menos operaciones (se reduce
  de -0,054 en ajuste a -0,002 en seleccion a medida que Bybit gana actividad). Lo confirmado (perpetuo -> spot en Binance)
  supone una correlacion cruzada <= 0,02: R^2 < 0,05 % del retorno de 1 min, muy por debajo de cualquier coste. Ademas las
  correlaciones a +-1 son NEGATIVAS en la mayoria (rebote del ultimo precio), no adelanto.

## C. Estacionalidad (Binance perpetuo oficial)

- **C1 direccion (279 pruebas):** ninguna pasa Holm (p Holm minima 0,30). Lo mas extremo en desarrollo (ventana de 4 h que empieza
  a la 01 UTC: ETH -10,7 pb, BTC -7,3 pb; p bruta ~0,001) da +5,8 y +1,5 pb en el sellado. En el sellado aparece «jueves ETH»
  (-113 pb a 24 h, p bruta 5e-5) que no existia en desarrollo: es descriptivo, no confirmatorio, y no se persigue.
- **C2 magnitud (351 pruebas):** 83 pasan Holm en desarrollo; 60 confirmadas en el sellado.
  Perfil de RV de 1 h de BTC (cociente frente a la media, horas 00..23 UTC), desarrollo:
  1,19 0,90 1,10 0,77 0,70 0,64 0,66 0,62 0,82 0,75 1,04 0,82 1,28 1,58 1,47 1,35 1,21 0,99 1,04 0,97 1,11 1,15 0,97 0,89;
  sellado: 0,95 1,00 0,87 0,72 0,59 0,58 0,60 0,64 0,74 0,67 0,74 0,67 1,06 1,53 2,03 1,83 1,24 1,12 0,99 0,82 0,93 1,58 1,04 1,06.

| cociente de RV hora mas/menos volatil | horas elegidas en | BTC | ETH | SOL |
|---|---|---|---|---|
| H = 1 h, seleccion | ajuste (13 vs 07; 13 vs 05; 00 vs 06) | 2,33 [1,90; 2,91] | 2,37 [1,92; 2,90] | 1,52 [1,18; 1,92] |
| H = 1 h, SELLADO | desarrollo (13 vs 07; 13 vs 05; 12 vs 05) | 2,41 [1,80; 3,29] | 2,39 [1,86; 3,16] | 1,40 [0,99; 1,97] |
| H = 4 h, seleccion | ajuste (12 vs 04; 12 vs 04; 12 vs 03) | 2,76 [2,31; 3,46] | 2,30 [1,93; 2,88] | 2,10 [1,67; 2,77] |
| H = 4 h, SELLADO | desarrollo (12 vs 04; 12 vs 04; 12 vs 03) | 2,68 [2,34; 3,16] | 2,61 [2,24; 3,14] | 2,05 [1,76; 2,39] |
| H = 4 h, desarrollo (en muestra, sesgo al alza) | la misma | 2,17 [1,85; 2,55] | 2,40 [1,70; 3,49] | 1,69 [1,46; 1,95] |

  Estabilidad del perfil de 4 h (correlacion de los 24 valores) desarrollo-sellado: BTC 0,95, ETH 0,90, SOL 0,77; ajuste-seleccion
  0,87 / 0,80 / 0,95. A 1 h: 0,87 / 0,81 / 0,64. El maximo se desplaza de las 13 a las 14 UTC en 2024-2026 y SOL es el menos estable.
  Dia de la semana (RV de 24 h / media; lun..dom): BTC desarrollo 1,14 1,03 1,15 1,15 1,26 0,57 0,69; sellado 1,05 0,93 0,95
  1,20 1,58 0,66 0,63. Fin de semana ~0,6-0,75 en los tres; el pico del viernes del sellado (SOL 2,06) depende de pocos dias.
- **C3 calibracion (principal, 3 pruebas; secundaria 24):** mejora de QLIKE frente a la base (RV de las 24 h previas x H/24):

| | seleccion (entrena en ajuste) | SELLADO (entrena en desarrollo), N = 12.789 h | decision |
|---|---|---|---|
| BTC hora, 4 h | 0,0470 [0,0357; 0,0589] = 10,4 % | 0,0472 [0,0365; 0,0567] = 9,4 % | CONFIRMADA |
| ETH hora, 4 h | 0,0242 [0,0083; 0,0430] = 5,5 % | 0,0457 [0,0335; 0,0586] = 9,3 % | CONFIRMADA |
| SOL hora, 4 h | 0,0296 [0,0211; 0,0391] = 8,6 % | 0,0356 [0,0263; 0,0450] = 7,9 % | CONFIRMADA |
| tercil de volatilidad, 24 h (BTC/ETH/SOL) | 26,3 % / 21,2 % / 20,5 % | 23,2 % / 27,1 % / 19,7 % | CONFIRMADAS |
| hora x tercil, 4 h (BTC/ETH/SOL) | 16,8 % / 12,2 % / 12,6 % | 17,4 % / 18,9 % / 12,4 % | CONFIRMADAS |

  Secundarias: 20 de 24 pasan en desarrollo y las 20 se confirman. La hora no aporta nada a 24 h (0,00 %, como debe ser) y
  poco a 12 h (2,9-4,1 %).

## D. Regimen (T32)

- **D1 persistencia (18 pruebas; 10 pasan; 9 confirmadas).** Matriz a 24 h de BTC (desarrollo -> sellado entre parentesis):
  BAJO -> BAJO 0,64 (0,61), MEDIO 0,25 (0,28), ALTO 0,12 (0,12); MEDIO -> 0,33 / 0,42 / 0,25 (0,30 / 0,43 / 0,27);
  ALTO -> 0,10 / 0,28 / 0,62 (0,11 / 0,20 / 0,69). Exceso de permanencia sobre la frecuencia: BAJO +0,27 [0,23; 0,30]
  (sellado +0,27), ALTO +0,30 [0,26; 0,33] (sellado +0,32), MEDIO +0,11. ETH y SOL iguales (+0,26..+0,33 en los extremos).
  Racha media horaria: BAJO 31 h, MEDIO 15 h, ALTO 33 h. Tendencia (|Z24| > 1): exceso a 24 h -0,005..-0,003 (IC incluye 0):
  NO persiste; rachas de 5-6 h que son solapamiento de la ventana.
- **D2 magnitud posterior (36 pruebas; 36 pasan; 26 confirmadas).**

| estadistico (ln) | BTC des. / sell. | ETH des. / sell. | SOL des. / sell. | sellado |
|---|---|---|---|---|
| RV 4 h tras ALTO / tras BAJO | 1,32 / 1,45 | 1,38 / 1,23 | 1,56 / 1,38 | confirmada (x3,4-4,3 en RV) |
| RV 24 h tras ALTO / tras BAJO | 1,09 / 1,25 | 1,19 / 1,00 | 1,41 / 1,03 | confirmada |
| RV 24 h / base, en BAJO | +0,51 / +0,50 | +0,45 / +0,49 | +0,38 / +0,46 | confirmada (base corta: RV real x1,6) |
| RV 24 h / base, en ALTO | -0,21 / -0,11 | -0,17 / -0,20 | -0,15 / -0,29 | confirmada en BTC y ETH; SOL no (p Holm 0,08) |
| RV 4 h / base, en BAJO; en ALTO | +0,36; -0,14 / +0,33; -0,07 | +0,32; -0,11 / +0,34; -0,12 | +0,29; -0,09 / +0,29; -0,09 | confirmadas |
| RV/base con tendencia menos lateral (4 h) | +0,39 / +0,35 | +0,60 / +0,19 | +0,42 / +0,71 | NO confirmada (0 de 9) |

- **D3 direccion por tendencia (54 pruebas, DESCRIPTOR).** En desarrollo pasan 2 (ETH, N = 72, 4 h: ALZA menos BAJA +18,2 pb
  [8,1; 27,2]; ALZA menos global +9,6 pb). En el sellado: -3,9 pb [-26,0; +15,3] y -4,4 pb: NO confirmadas, signo contrario.
  BTC 4 h: +6,6 pb [-1,2; 13,9] en desarrollo y +7,1 [-8,4; 22,0] en el sellado: no distinguible de 0 y menor que 11 pb.

## Lo que NO funciono

- Direccion por hora, por dia de la semana y por regimen de tendencia: nada sobrevive (0/279 y 0/54 confirmadas).
- Liderazgo entre bolsas: la asimetria Binance -> Bybit/OKX del ajuste no se repite en el sellado.
- Tendencia como predictor de magnitud (D2-iv): no se confirma.
- La hora de inicio no ayuda a 24 h y casi nada a 12 h.

## Lo que se le fue al asistente (con evidencia)

1. Midio solo Binance: resulta inocuo para sigma desde 2022 (tabla A), pero no lo habia comprobado; y con Bybit 2020-2021 habria
   subestimado la RV un 5-10 %.
2. M2 trata la sigma como «diaria x raiz(h)» sin hora de entrada: a 4 h el cociente de RV entre empezar a las 12 y a las 04 UTC es
   2,1-2,7 (sellado, fuera de muestra), es decir sigma x1,45-1,64. Es el hallazgo con mas efecto en barreras de T46.
3. La «sigma de ayer» esta sesgada por regimen: corta en volatilidad baja (RV real x1,6 a 24 h) y larga en alta (x0,75-0,9).
4. Punto ciego «condicionar por regimen»: hecho para la direccion a 4/12/24 h con tendencia de velas cerradas; no hay nada.

## LIMITES

- C3 y D2 comparan con una base ingenua (RV de las 24 h previas), NO con el HAR de M1: el HAR ya recoge parte de la reversion
  a la media, asi que la mejora por tercil de volatilidad (20-27 %) es una cota superior de lo que ganaria M2 con HAR. La
  mejora por HORA (7,9-9,4 % a 4 h) no la da ningun modelo diario, pero tampoco se ha medido encima del HAR.
- Liderazgo con cierres de 1 min (ultima operacion): no distingue adelanto real de segundos, desfase de reloj de segundos o
  cierre viejo. No se hizo la comprobacion con operaciones crudas a 1 s (EXPLORATORIO previsto, no ejecutado por presupuesto).
- Pearson sin recortar: sensible a operaciones aisladas (SOL en el sellado tiene IC anchos: [-0,048; -0,000]).
- El sellado tiene 17-18 bloques de mes: IC por bloques menos fiables que en desarrollo. p normal a partir del error bootstrap.
- La equivalencia de RV es de medias diarias; un dia concreto puede diferir +-3 % en RV (P95).
- La diferencia de precio entre perpetuos mezcla base (funding distinto) y microestructura; la prima de OKX no esta explicada.
- R4/R5: no se simulo ninguna operacion ni barrera; no hay neto, tamanos de 200/1.000 USD ni empates en este modulo.
- Estacionalidad en UTC fija: no se ajusto el cambio de hora de EE. UU./Europa (el maximo se mueve entre las 13 y las 14 UTC).
- SOL empieza en 2020-09 (perpetuo); Bybit spot en 2022-12; OKX en 2021-09/10: N efectivo en cada tabla.
- Gasto del modulo ~13 USD-eq (objetivo 6): la salida de la primera corrida fue demasiado larga.

## Condicion de REFUTACION

- Factor por hora (C3): queda refutado si, en datos posteriores al 2026-12-15 y con g(hora) congelado en desarrollo, el IC 95 %
  de la mejora de QLIKE a 4 h incluye 0 en BTC, o si el cociente de RV 12 UTC / 04 UTC (4 h) baja de 1,5.
- Regimen de volatilidad (D1/D2): refutado si el exceso de permanencia de ALTO a 24 h baja de +0,15 o si ln(RV 24 h/base) en
  BAJO deja de ser > 0 con su IC.
- Equivalencia entre bolsas (A): refutada para una bolsa si la media de L sale de +-0,05 o la correlacion baja de 0,99 en un ano.
- «No hay liderazgo»: se revisaria si con operaciones crudas a 1 s apareciera un adelanto estable > 1 s con relojes verificados.

## CIFRAS CLAVE PARA CONTRASTE

1. **Liderazgo (BTC, SELECCION 2024-01-01..2025-06-30).** Datos: `velas_1m` v2, `cierre` de Binance perpetuo y de Bybit perpetuo,
   sin arrastrar precios. x(t) = ln(c_t/c_{t-1}) de Binance; y = lo mismo en Bybit; muestra = minutos t (inicio de vela en el
   tramo) con x(t), y(t-1), y(t), y(t+1) presentes: N = 787.662 (547 dias). Pearson:
   corr(x_t, y_{t-1}) = **-0,02306** [-0,0294; -0,0166]; corr(x_t, y_{t+1}) = **-0,02107** [-0,0272; -0,0147];
   corr(x_t, y_t) = 0,99521; ASIM = -0,00199 [-0,00304; -0,00095].
2. **Perfil horario (BTC, SELLADO 2025-07-01..2026-12-15, `k1m_BTCUSDT.npz`).** RV de la ventana de 4 h = suma de r^2 de 5 min
   (cierre del cubo = ultimo cierre de 1 min del cubo; r entre cubos consecutivos; 48 retornos, el primero usa el cierre del cubo
   anterior). Cociente = media de RV de las ventanas que empiezan a las 12:00 UTC / media de las que empiezan a las 04:00 UTC =
   **2,677** [2,34; 3,16] (desarrollo 2020-01..2025-06: 2,171).
3. **Calibracion por hora (BTC, SELLADO).** Rejilla horaria t; y = RV de [t, t+4 h); base = RV de [t-24 h, t) x 4/24;
   g0 = suma(y)/suma(base) y g(hora) = lo mismo por hora UTC de t, con t < 2025-07-01 y t + 4 h <= 2025-07-01 y percentil de
   volatilidad definido; QLIKE(y, f) = y/f - ln(y/f) - 1. Media[QLIKE(y, g0 base) - QLIKE(y, g(hora) base)] sobre t >= 2025-07-01
   = **0,0472** [0,0365; 0,0567] (9,43 % del QLIKE base), N = 12.789 horas.
4. (reserva) **RV entre bolsas (BTC perpetuo, SELLADO 2025-07-01..2026-11-12):** media diaria de ln(RV_Bybit/RV_Binance) con
   retornos de 5 min comunes = +0,0059 [+0,0036; +0,0084], 500 dias, correlacion de ln RV 0,9999.

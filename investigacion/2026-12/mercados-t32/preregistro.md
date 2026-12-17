# Preregistro · modulo «Mercados y T32» (W5) · investigacion 2026-12

Escrito ANTES de medir nada (solo se han leido el esquema de datos y las columnas de un Parquet). Todo es
descripcion para diseno; T32 es SOLO descriptor. No se mide ninguna variable de flujo agresor, OI, funding ni
DVOL (R6). La divergencia spot-futuros de FLUJO de la consulta #39 no se toca.

## 0. Comun a todas las familias

- **Muestras (P23).** ajuste 2020-01-01..2023-12-31; seleccion 2024-01-01..2025-06-30; DESARROLLO = ajuste + seleccion;
  SELLADO 2025-07-01.. (operaciones reales hasta 2026-11-12; velas oficiales de Binance perpetuo hasta 2026-12-15).
  Todas las hipotesis de este modulo son nuevas respecto a #33/#34.
- **Dos fases, mismo codigo.** Fase 1 (`--fase desarrollo`): el codigo corta los datos en 2025-07-01 al cargarlos; se puede
  repetir para depurar. Fase 2 (`--fase sellado`): UNA corrida, con las mismas definiciones; un tramo es solo una etiqueta
  del bucle. No hay umbral que se ajuste mirando datos, salvo los que se dicen aqui con su regla determinista.
- **Fuentes.** A y B: `/datos/derivados/v2/velas_1m` (operaciones reales; cierre = ultimo precio operado del minuto).
  C y D: velas oficiales de 1 min del perpetuo de Binance (`comun/k1m_*.npz`), en rejilla horaria.
- **Ausentes.** Minuto sin cobertura o sin operaciones = precio ausente; NO se arrastra el ultimo precio. Un retorno
  existe solo si los dos cubos consecutivos tienen precio. Cubos de 5 y 15 min: cierre = ultimo cierre no nulo DENTRO
  del cubo (nulo si no hubo operaciones en el cubo). La RV de una ventana exige >= 90 % de sus retornos de 5 min y
  se reescala por (esperados/presentes); si no llega, la ventana se excluye. Cada tabla lleva N efectivo.
- **Remuestreo.** Bootstrap por bloques pareado, 10.000 replicas, semilla 32052, IC 95 % percentil. Bloque = MES natural
  en A, C y D (>= horizonte maximo de 24 h); bloque = DIA UTC en B (>= 15 min). Implementacion vectorizada: cada
  replica es un vector multinomial de pesos sobre los bloques y el estadistico es funcion de sumas por bloque
  (equivale a remuestrear bloques enteros con reemplazo).
- **p y Holm.** Con 10.000 replicas la p de recuento no baja de 2e-4 y Holm con cientos de pruebas no podria rechazar
  nunca; por eso la p bruta es la bilateral normal de z = estimacion / error tipico bootstrap (se publica tambien el
  IC percentil). Holm al 5 % por familia (lista abajo), sobre DESARROLLO agrupado. Ajuste y seleccion por separado se
  publican como descripcion de estabilidad, sin Holm.
- **Confirmacion en el sellado.** Pasan a confirmacion las pruebas con p de Holm < 0,05 en DESARROLLO; en el sellado se
  aplica Holm entre las que pasan (por familia) y se exige mismo signo. «CONFIRMADA» = p Holm sellado < 0,05 y mismo
  signo. Las demas cifras del sellado se publican como descripcion (NO CONFIRMATORIO). Las familias marcadas
  «principal» (C3 y A-equivalencia) se confirman siempre, pasen o no en desarrollo.
- **Costes (R4) y empates (R5).** Este modulo no simula operaciones ni barreras: no hay neto ni empates. Los
  descriptores de direccion se comparan con el umbral de 11 pb (+2 pb de estres) solo como referencia de tamano.

## A. Bybit y OKX contra Binance (descripcion + equivalencia de RV)

- Por simbolo (BTC, ETH, SOL), mercado (perpetuo, spot), bolsa X en {bybit, okx}, y periodo (ano natural y tramo):
  d = 1e4 x ln(cierre_X / cierre_Binance) en los minutos con precio en las dos: media con signo, y media, P50, P95,
  P99 de |d|. En perpetuos d incluye la diferencia de base (funding distinto): se declara, no se corrige.
- Cuota de volumen en USD de cada bolsa (sobre los dias en que las tres tienen cobertura completa), por mercado.
- RV diaria UTC de retornos de 5 min (dia valido con >= 250 retornos en LAS DOS bolsas): L = ln(RV_X / RV_Binance):
  media, P50 y P95 de |L|, y correlacion de ln RV.
- **Familia A-equivalencia (principal, 12 pruebas: 2 bolsas x 2 mercados x 3 simbolos).** Criterio: «la RV de 5 min de X
  equivale a la de Binance» si el IC 95 % de la media de L cae entero en [-0,05; +0,05] (es decir, sigma difiere
  < 2,5 %) y la correlacion de ln RV es >= 0,99. Se evalua en desarrollo y en el sellado. Decision para M1/M2: si se
  cumple en perpetuo, M1/M2 medidos en Binance valen para la otra bolsa sin reescalar; si la media de L cae fuera,
  se propone el factor exp(L/2) sobre sigma; si la correlacion < 0,99, hay que medir por bolsa.

## B. Liderazgo de precio a 1, 5 y 15 min

- Pares (5): perpetuo Binance-Bybit, perpetuo Binance-OKX, spot Binance-Bybit, spot Binance-OKX, y Binance
  perpetuo-spot. Simbolos 3. Escalas s en {1, 5, 15} min. x = retorno log del primero del par (Binance; en el par
  perpetuo-spot, el perpetuo), y = el del segundo.
- Muestra comun: cubos t con x(t), y(t-1), y(t), y(t+1) todos presentes. c(k) = correlacion de Pearson de x(t) con y(t+k).
- **Alineacion de relojes (control previo):** c(0) debe ser el maximo de c(-1), c(0), c(+1) en cada par, escala y tramo.
  Diagnostico aparte en Bybit perpetuo 2021-12-07..2022-12-20 (segundos enteros) frente al resto del ajuste.
- **Estadistico:** ASIM = c(-1) - c(+1). ASIM > 0: el segundo del par ADELANTA (su retorno anterior se parece al actual
  del primero); ASIM < 0: el primero adelanta. H0: ASIM = 0.
- **Familia B (45 pruebas = 5 pares x 3 simbolos x 3 escalas).** Variante secundaria «activos» solo a 1 min (15 pruebas,
  fuera de Holm, se publica): solo cubos en que las dos series tienen >= 10 operaciones en t-1, t y t+1.
- Sesgo conocido que se declara de antemano: el cierre es la ULTIMA operacion del cubo; el mercado con menos
  operaciones tiene el cierre mas viejo y parece «seguir» aunque no lo haga (efecto de no sincronia). Con velas de
  1 min no se distingue liderazgo real de segundos de un desfase de reloj de segundos. Por eso una ASIM significativa se
  lee como «quien incorpora antes el precio a escala de cubo», no como senal operable: no se mide ningun neto.
- EXPLORATORIO declarado: comprobacion de relojes con operaciones crudas en una muestra pequena de dias (correlacion
  cruzada a 1 s), si el presupuesto lo permite.

## C. Estacionalidad de calendario (Binance perpetuo oficial, rejilla horaria)

- Ventana que empieza en la hora t (precio = apertura del minuto t) y dura H: ret = ln(P(t+H)/P(t));
  RV = suma de r^2 de 5 min dentro de la ventana.
- Celdas «hora»: las 24 horas UTC de inicio. Celdas «dia»: los 7 dias de la semana (UTC) del inicio, con ventanas NO
  solapadas dentro del dia (inicios en multiplos de H: 6 de 4 h, 2 de 12 h, 1 de 24 h).
- **Familia C1 · direccion (279 pruebas = [24 horas + 7 dias] x H en {4, 12, 24} x 3 simbolos).** Estadistico: media de
  ret de la celda menos media de ret de todas las ventanas del mismo simbolo y H (pb). H0: 0. Expectativa: ruido.
- **Familia C2 · magnitud (351 pruebas = 24 horas x H en {1, 4, 12, 24} x 3 + 7 dias x H en {4, 12, 24} x 3).**
  Estadistico: ln(media de RV de la celda / media de RV de todas). H0: 0.
  Cifras resumen: cociente de RV media entre la hora de inicio mas y menos volatil (H = 1 y H = 4). Para evitar el
  sesgo de elegir el maximo, las horas h_max y h_min se fijan en DESARROLLO y el cociente del sellado se calcula con
  ESAS horas. Estabilidad: correlacion de Pearson del perfil horario (24 valores de ln cociente) entre ajuste,
  seleccion y sellado. Se publica tambien la media de |ret| por celda (sin prueba).
- **Familia C3 · calibracion para M2/T46 (principal: 3 pruebas = perfil horario a 4 h x 3 simbolos; secundaria: 27 =
  3 variantes x H en {4, 12, 24} x 3 simbolos).** Base: f0 = g0 x RV de las 24 h previas x H/24. Variantes:
  V1 f = g(hora de inicio) x base; V3 f = g(tercil de volatilidad de D) x base; V4 f = g(hora, tercil) x base.
  g = suma de RV realizada / suma de base en el entrenamiento (por celda; g0 con todas). Entrenamiento solo con el
  pasado y purga del horizonte (las ventanas de entrenamiento terminan antes del inicio de la prueba):
  desarrollo = entrena en ajuste, prueba en seleccion; confirmacion = entrena en ajuste + seleccion, prueba en sellado.
  Estadistico: mejora de QLIKE = media[QLIKE(RV, f0) - QLIKE(RV, f)] (> 0 mejora), rejilla horaria, bloques de mes.
  Criterio: IC 95 % > 0 y p Holm < 0,05 (Holm de 3 en la principal; de 27 en la secundaria).

## D. Regimen (T32, descriptor) con velas cerradas

- En cada hora t (solo informacion hasta el cierre de la vela que acaba en t):
  - RV24(t) = RV de 5 min de las 24 h previas. PCT(t) = fraccion de los valores horarios RV24(u), u en [t-90 d, t-1 h],
    que son <= RV24(t) (minimo 80 % de los 2.160 presentes). Regimen de volatilidad: BAJO PCT < 1/3; MEDIO; ALTO PCT >= 2/3.
  - Tendencia: Z_N(t) = ln(P(t)/P(t-N h)) / raiz(RV de las N h previas), N = 24 (principal) y N = 72 (variante).
    BAJA Z < -1; LATERAL; ALZA Z > +1. Umbrales fijados a priori (no se ajustan).
- **Familia D1 · persistencia (18 pruebas = [3 estados de volatilidad + 3 de tendencia N=24] x 3 simbolos).** Matriz de
  transicion a 24 h (estado en t frente a t+24 h). Estadistico: P(mismo estado a 24 h | estado) - frecuencia
  incondicional del estado. Se publica la matriz y la duracion media de las rachas horarias.
- **Familia D2 · magnitud posterior (36 pruebas = 3 simbolos x H en {4, 12, 24} x 4 estadisticos).** (i) ln(media RV
  posterior en ALTO / en BAJO); (ii) ln(media RV posterior / media base) en ALTO; (iii) idem en BAJO, donde base =
  RV24 x H/24 (sesgo de la sigma «de ayer» por regimen); (iv) ln(media RV posterior / media base) con |Z_24| > 1
  menos el mismo valor en LATERAL.
- **Familia D3 · direccion posterior por tendencia (54 pruebas = 3 simbolos x H en {4, 12, 24} x N en {24, 72} x 3
  estadisticos).** Media de ret posterior en ALZA menos la incondicional; idem en BAJA; y ALZA menos BAJA (pb).
  Es DESCRIPTOR: se publica con IC, p de Holm y el numero de pruebas; no es una senal aunque salga significativa
  (haria falta neto con costes, fuera de este modulo).

## Total declarado

A 12 + B 45 (+15 secundarias) + C1 279 + C2 351 + C3 3 (+27 secundarias) + D1 18 + D2 36 + D3 54 = 798 pruebas en
Holm y 42 secundarias, cada una en desarrollo y, una sola vez, en el sellado. Todo lo que no figure aqui se marca
EXPLORATORIO. Refutacion: se indica por familia en RESULTADOS.md con las cifras del sellado.

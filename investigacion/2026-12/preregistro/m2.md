# M2 · primer toque y correccion de sigma · PREREGISTRO (escrito antes de medir)

Modulo m2 de la auditoria 2026-12. Hasta este punto solo se han leido el codigo del asistente, el repo y las
FORMAS de los insumos (`scripts/m2_inspecciona.py`: nombres, fechas y cabeceras; ninguna medida).

## 0. Datos, muestras y definiciones comunes
- Velas de 1 min del perpetuo de Binance (`comun/k1m_{BTC,ETH,SOL}USDT.npz`), 2020-01-01 (SOL 2020-09-14) a 2026-12-15.
- Tramos (P23): ajuste 2020-01..2023-12; seleccion 2024-01..2025-06; SELLADO 2025-07-01..2026-12-15. «AS» = ajuste+seleccion:
  ventanas con entrada en ajuste o seleccion Y final <= 2025-07-01 00:00Z. Una ventana cuenta en un tramo solo si entra y
  acaba dentro (purga); la REPLICA del asistente asigna por entrada, como el.
- RV de una ventana [a, b) = suma de r^2 de 5 min (r = ln C_k/C_{k-1}, cubos consecutivos con inicio en [a, b)); definicion
  de #33. Dia valido: >= 250 retornos de 288. Ventanas de 8 h, 3 d, 9 d y de primer toque: 100 % de los datos o se excluyen
  (un dato ausente no vale 0); se informa del N efectivo.
- Entrada = apertura del primer minuto de la ventana. Ventanas SIN solape de 8 h, 1 d, 3 d, 9 d desde el primer dia con
  prevision (como el asistente) mas la hora de inicio; se exige a + h <= inicio de la ultima vela de 5 min (como el).
- Primer toque con maximos/minimos de 1 min: TP largo si ln(H/entrada) >= u*sigma, SL si ln(L/entrada) <= -d*sigma (corto al
  reves). Barreras 1:1 (u = d = 1) y 2:1 (u = 2, d = 1). Ambigua = las dos barreras en la misma vela (se cuenta a 1 min y a
  5 min). Por omision ambigua = SL; se publica la otra cota (ambigua = TP) y, si a 1 min quedan pocas y hay operaciones
  reales (/datos/historia, hasta 2026-11-12), se resuelven con ellas.
- Remuestreo: bloques de MES de la entrada (>= 9 d), 10.000 replicas, semilla 32052, pareado (mismos sorteos de meses para
  todas las series de una prueba; sorteos identicos a `lib_medidas.bootstrap_bloques`), IC 95 % por percentiles, p bilateral
  de `p_bilateral`, Holm al 5 % por familia (abajo).
- Paseo aleatorio de referencia: browniano sin deriva con vigilancia continua (serie exacta): tocar +-1 sigma en el plazo
  0,6292; TP primero 1:1 0,3146; 2:1 TP 0,0455, SL 0,3173.

## 1. Variantes de sigma (lista CERRADA). sigma^2 de la ventana de h dias (8 h = 1/3) fijada AL ENTRAR
Regresores HAR de siempre: ln RV del ultimo dia, media de 7 y de 30 (dias-bloque de 24 h que ACABAN en la entrada; para
entradas a las 00:00Z son los dias UTC). Ajuste expansivo, reentreno al cambiar de mes, minimo 365 filas, y solo filas cuyo
objetivo ya se conoce al entrar (purga = horizonte).
- **A** (asistente): h * exp(f1), f1 = prevision HAR de ln RV del dia UTC de la entrada (informacion hasta las 00:00Z). Sin Jensen.
- **AJ**: h * exp(f1 + s2/2) (A con Jensen lognormal; s2 = varianza residual del entrenamiento).
- **D** (HAR directo al horizonte): h * exp(f_h + s2_h/2); objetivo ln(RV[a, a+h)/h). Con Jensen lognormal.
- **DH**: h * exp(f_h) * S_k; S_k = media de exp(residuo) del entrenamiento en el tercil k de la prevision (Duan por tercil).
- **I** (HAR iterado, 3 d y 9 d): suma de exp(f^(k) + s2/2), k = 1..h, iterando el HAR de 1 d con sus propias previsiones
  (Jensen con la s2 de un paso: aproximacion declarada). Para h <= 1 d coincide con D por definicion (no se cuenta dos veces).
- **E** (sigma de excursion; NO es prevision de varianza): sigma = exp(g_h + q); g_h = HAR directo sobre ln M (M = maxima
  excursion absoluta en la ventana, 1 min); q = cuantil 1 - 0,6292 de los residuos del entrenamiento (toque nominal = paseo).
A las 00:00Z y h = 1 d, D es identica a AJ. Jensen: A NO corrige (es lo que hizo el asistente); las demas si, como se indica.

## 2. Familias (Holm dentro de cada una) y criterios
- **M2-REPLICA** (no decide; el sellado esta GASTADO para esto): repetir #34b con A, velas de 5 min, empate = SL, terciles
  cortados dentro del tramo: tasas TP/SL/ninguna y diferencia de toque tercil bajo - alto en los 3 tramos (36 diferencias).
  Criterio: coincide si las cifras puntuales publicadas por el asistente salen al entero.
- **M2-QL** (AS; anclas diarias a las 00:00Z): H: QLIKE(variante) < QLIKE(A) contra la RV posterior. Variantes AJ, D, DH (8 h);
  AJ, DH (1 d); AJ, D, DH, I (3 d y 9 d) x 3 simbolos = 39 pruebas. Estadistico: diferencia de QLIKE medio (variante - A).
  Ademas, descriptivo: sesgo (media RV / media sigma^2 y media de ln) por tercil de sigma prevista.
- **M2-CAL** (AS; ventanas sin solape desde 00:00Z; 1 min): diferencia de P(tocar +-1 sigma) tercil bajo - tercil alto,
  terciles con cortes del PASADO (cuantiles 1/3 y 2/3 de las 365 anclas diarias anteriores de la misma serie, minimo 90).
  6 variantes x 4 horizontes x 3 simbolos menos duplicados = 63 pruebas. H0: diferencia = 0.
- **Eleccion (solo con AS, se congela en `tablas/eleccion.json` antes de abrir el sellado):**
  sigma_bar = variante entre AJ, D, DH, I, E con menor media de |diferencia de terciles| en 1 d, 3 d, 9 d x 3 simbolos; si
  dos quedan a menos de 0,5 puntos, gana la primera en el orden D, DH, I, AJ, E. sigma_var = variante entre AJ, D, DH, I con
  menor QLIKE medio en 3 d y 9 d x 3 simbolos.
- **M2-TASA** (AS, 1 min; A y sigma_bar): tasas TP/SL/vencimiento/ambiguas con IC; prueba: P(TP largo) - P(TP corto) = 0 en
  1:1 y 2:1 (24 pruebas por sigma).
- **M2-BRIER** (evaluado en seleccion; A y sigma_bar): sucesos TP primero (largo y corto, 1:1 y 2:1), tocar 1:1 y tocar 2:1.
  Predictores con SOLO pasado (ventanas acabadas al menos un horizonte antes de la entrada): frecuencia incondicional
  expansiva (min 30), frecuencia por tercil de sigma expansiva (min 20; si no, la incondicional) y la constante del paseo.
  Pruebas: Brier(incondicional) - Brier(paseo) y Brier(tercil) - Brier(incondicional); 72 + 72 por sigma.
- **M2-HORA** (AS; A y sigma_bar): hora de inicio de la ventana en {00, 04, 08, 12, 16, 20}Z (lista cerrada). Pruebas, cada
  hora contra 00Z: diferencia de P(tocar +-1 sigma) (60 por sigma) y diferencia de la diferencia de terciles (60 por sigma).
  A usa la prevision del dia UTC de la entrada (informacion de hasta 20 h antes); las demas, dias-bloque hasta la entrada.
- **M2-SELLADO** (hipotesis NUEVAS; el sellado se abre UNA vez, al final, con la eleccion congelada):
  - S-CAL (15 pruebas): con sigma_bar, diferencia de terciles en 1 d, 3 d, 9 d: 9 por simbolo, 3 medias de los tres simbolos
    por horizonte y 3 pareadas (media con A menos media con sigma_bar). Por horizonte: **ELIMINA** si el IC 95 % de la media
    cae dentro de +-5 puntos; **NO ELIMINA** si su p de Holm < 0,05; **REDUCE** si la pareada tiene p de Holm < 0,05 y es > 0
    sin cumplir ELIMINA; si no, **INCONCLUSO**.
  - S-QL (6): sigma_var contra A en 3 d y 9 d x 3 simbolos (diferencia de QLIKE).
  - S-BRIER (72 + 72), S-HORA (60 + 60), S-TASA (24): lo mismo que arriba con sigma_bar en el sellado.
  - Las cifras de A en el sellado que salgan al lado son replica: no deciden.
- **M2-COSTES** (descriptivo, sin prueba): resultado medio por operacion de los 4 esquemas (TP y SL ejecutados en la barrera,
  vencimiento al cierre), bruto, neto de 11 pb y con +2 pb de estres. Los 11 pb son la comision total de ida y vuelta del
  encargo; diferencial, deslizamiento por tamano (200 / 1.000 USD) y funding NO se miden en este modulo (no se cuentan dos
  veces; quedan como limite).

## 3. Total declarado
36 + 39 + 63 + 48 + 288 + 240 + 309 (sellado) = 1.023 pruebas como maximo (menos si sigma_bar = AJ coincide con otra o si
alguna celda no tiene muestra). Todo lo que se mida fuera de esta lista ira marcado EXPLORATORIO y no decide.

## 5. Enmienda 1 (2026-12-17, tras medir AS y ANTES de abrir el sellado; se registra de nuevo)
- Eleccion congelada solo con AS: sigma_bar = E, sigma_var = D (`tablas/eleccion.json`, su sha256 va a PREREGISTROS.tsv).
- Como sigma_bar y sigma_var no coinciden, se anade la familia SECUNDARIA **S-CAL-VAR** (15 pruebas): las mismas de S-CAL
  con sigma_var (D) y la misma regla de decision. Motivo: D es la «raiz de la suma de varianzas previstas» que pide el
  dueno y E no es una prevision de varianza; sin esta familia el sellado no diria nada de la calibracion de D. La hipotesis
  principal sigue siendo S-CAL con sigma_bar. No se anade nada mas. Total declarado: 1.038.
- Ensayo del codigo de la fase sellado sobre el tramo de SELECCION (`m2_mide.py ensayo`, salida privada, no decide): con
  cortes del pasado los terciles salen desiguales y a 9 d hay replicas con un tercil vacio. Regla fijada antes de abrir: esas
  replicas se descartan (como hace lib_medidas) y la celda queda sin IC solo si se descarta mas de la mitad; la tabla
  publica n_bajo, n_alto y la fraccion de replicas validas.
- Desviacion conocida frente al asistente (vista en la replica): un ancla exige que el bloque de 24 h que empieza en ella
  sea valido, asi que la ventana de 8 h de las 08:00Z del ultimo dia (2026-12-15) no entra (BTC 8 h SELLADO: 1.597 ventanas
  frente a 1.598). No se corrige.

## 4. Refutacion
La correccion de sigma queda refutada como arreglo de #34b si en S-CAL sale NO ELIMINA en algun horizonte, e inconclusa si no
llega a ELIMINA. La tasa base medida queda refutada como mejor que el paseo si Brier(incondicional) - Brier(paseo) >= 0.

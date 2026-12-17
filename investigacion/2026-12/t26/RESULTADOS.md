# T26 · basis y funding, solo descripcion · RESULTADOS

Preregistro: `preregistro.md` (sha256 4b82e611..., registrado 2026-12-17T20:32:25Z, antes de la primera medida).
Una sola corrida de medida (`scripts/t26_mide.py`). Todas las tablas completas, con N bruto y N efectivo, estan en
`tablas_agregadas.md`; el recuento por mes de episodios en `episodios_por_mes.tsv`; las 12 pruebas y las cifras
descriptivas en `HIPOTESIS.tsv`. Nada exploratorio: no se anadio ninguna medida despues de ver los datos.
Tramos: ajuste 2020-01..2023-12; seleccion 2024-01..2025-06; sellado 2025-07-01..2026-11-12 (mirado una vez).

## DECISION

1. **T26 se queda en descriptor de NIVEL y de REGIMEN; no hay «una semivida» que entregar.** Las tres medidas
   preregistradas de la velocidad de vuelta discrepan en un orden de magnitud (BTC, seleccion): episodios |z|>2,
   mediana 10 min; AR(1) a 5 min, 26 min (IC 17-38); implicita a 1 h, 173 min (IC 117-234). Un proceso OU daria la
   misma cifra por los tres caminos. El desvio es una mezcla de ruido rapido de ultima operacion y un componente
   lento de regimen. No se construye el modelo OU; si se quiere un z de la base, hay que decir a que escala.
2. **Costes de T46/M2: el funding a 4 h es de segundo orden frente a los 11 pb; a partir de 3 d ya no.**
   Coste para un LARGO (el CORTO cobra lo mismo), pb, media [P5; P95]:

   | | 4 h | 24 h | 3 d | 9 d |
   |---|---|---|---|---|
   | BTC ajuste | 0,68 [-0,17; 3,79] | 4,10 [-1,40; 18,93] | 12,34 [-2,80; 52,38] | 37,06 [-5,50; 153,47] |
   | BTC seleccion | 0,43 [-0,03; 1,46] | 2,57 [-0,35; 7,76] | 7,66 [-0,69; 23,92] | 22,79 [-1,10; 61,47] |
   | BTC sellado | 0,19 [-0,22; 1,00] | 1,17 [-1,12; 3,00] | 3,50 [-2,90; 8,56] | 10,49 [-6,69; 22,72] |
   | ETH seleccion | 0,47 [0,00; 1,75] | 2,79 [-0,08; 9,26] | 8,31 [0,49; 24,57] | 24,75 [2,48; 68,25] |
   | ETH sellado | 0,15 [-0,36; 1,00] | 0,89 [-1,64; 2,93] | 2,66 [-3,73; 7,76] | 7,92 [-8,10; 20,77] |
   | SOL seleccion | 0,41 [-0,49; 2,09] | 2,47 [-1,92; 10,93] | 7,34 [-4,71; 30,69] | 21,73 [-9,70; 88,20] |
   | SOL sellado | 0,00 [-0,98; 1,00] | 0,02 [-3,65; 3,00] | 0,07 [-10,53; 8,18] | 0,16 [-30,48; 20,16] |

   A 4 h, |funding| > 11 pb en el 0,0-0,2 % de las ventanas de seleccion y sellado (0,8-2,6 % en ajuste). A 9 d lo
   supera en el 42-80 % de las ventanas. Recomendacion: en T46/M2 sumar el funding REAL de cada operacion con su
   signo por lado (no una constante); para horizontes de 4 h no cambia ninguna conclusion que dependa de mas de
   ~2 pb; para 3 d y 9 d es del mismo tamano que la comision y hay que contarlo. Los 11 pb de comision no
   incluyen funding: no hay doble conteo.
3. **El coste de funding NO es estable entre tramos**: la media por pago de BTC cae de 1,09 pb (2024) a 0,47
   (2025) y 0,31 (2026); un coste medido en ajuste o seleccion sobrestima el del sellado por 2-4 veces.

## Tablas resumen (detalle en `tablas_agregadas.md`)

**Basis de 1 min sincrono (Binance, pb).** N por ano 455.013-527.025 minutos (SOL 2020: 138.215); cobertura
sincronos / minutos con perp operado >= 0,9972 salvo SOL 2020 (0,884). Faltan minutos de perp en BTC 2020 (4,7 %)
y en 2022 (2,0-2,2 % en los tres).

| | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|
| BTC media / desv | 1,44 / 8,58 | 4,53 / 7,76 | -4,33 / 1,89 | -2,36 / 3,96 | -0,29 / 5,27 | -4,33 / 1,22 | -4,67 / 1,02 |
| BTC P1 ; P50 ; P99 | -11,4 ; 0,7 ; 18,3 | -9,1 ; 4,7 ; 23,4 | -8,4 ; -4,4 ; 0,5 | -6,6 ; -3,8 ; 9,6 | -6,6 ; -2,8 ; 12,5 | -6,5 ; -4,4 ; -0,3 | -6,9 ; -4,7 ; -2,2 |
| BTC fraccion > 0 | 0,531 | 0,681 | 0,017 | 0,196 | 0,373 | 0,008 | 0,004 |
| ETH media / desv | 4,52 / 8,11 | 5,56 / 10,50 | -4,81 / 3,22 | -2,10 / 4,28 | -0,08 / 5,41 | -4,36 / 1,44 | -4,79 / 1,05 |
| ETH fraccion > 0 | 0,689 | 0,704 | 0,020 | 0,237 | 0,383 | 0,006 | 0,001 |
| SOL media / desv | -1,46 / 20,39 | 4,55 / 33,45 | -11,66 / 89,94 | -2,56 / 7,68 | -0,24 / 5,95 | -4,99 / 5,29 | -5,45 / 1,91 |
| SOL fraccion > 0 | 0,503 | 0,708 | 0,046 | 0,286 | 0,361 | 0,022 | 0,005 |

Dos regimenes: «plano» (2022, 2025, 2026: mediana -4,4 a -5,5 pb, desviacion 1-2 pb en BTC/ETH, casi nunca
positivo) y «con prima» (2020-21, 2024: desviacion 5-10 pb, positivo el 37-70 % del tiempo).

**Contraste con el premiumIndex oficial (BTC, 712.124 pares de 5 min).** Correlacion en niveles 0,9165; diferencia
media -0,001 pb (desviacion de la diferencia 2,53 pb); correlacion de las primeras diferencias 0,22. Cumple el
criterio preregistrado (>= 0,90 y |dif| <= 2 pb), pero con matiz: por ano la correlacion baja a 0,53 (2022), 0,72
(2025) y 0,56 (2026), justo los anos planos, donde la diferencia entre las dos medidas (1,1-2,6 pb) es tan grande
como la propia variacion del basis. Vale para el NIVEL y el regimen; NO vale para cambios de 5 min.

**Funding pagado (Binance; el largo paga, el corto cobra).**

| | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 (a 11-12) |
|---|---|---|---|---|---|---|---|
| BTC suma % / pagos | 17,24 / 1098 | 30,61 / 1095 | 4,17 / 1095 | 7,87 / 1095 | 11,96 / 1098 | 5,13 / 1095 | 3,10 / 1002 |
| BTC media pb / frac > 0 | 1,57 / 0,857 | 2,80 / 0,927 | 0,38 / 0,779 | 0,72 / 0,899 | 1,09 / 0,916 | 0,47 / 0,871 | 0,31 / 0,765 |
| ETH suma % / pagos | 27,49 / 1098 | 37,54 / 1095 | 0,79 / 1095 | 8,26 / 1095 | 13,00 / 1098 | 4,93 / 1095 | 2,00 / 1002 |
| ETH media pb / frac > 0 | 2,50 / 0,974 | 3,43 / 0,959 | 0,07 / 0,658 | 0,75 / 0,909 | 1,18 / 0,958 | 0,45 / 0,838 | 0,20 / 0,712 |
| SOL suma % / pagos | -3,75 / 328 | 28,60 / 1095 | -38,00 / 1170 | 1,30 / 1095 | 13,66 / 1098 | 0,35 / 1095 | -0,28 / 1002 |
| SOL media pb / frac > 0 | -1,14 / 0,747 | 2,61 / 0,952 | -3,25 / 0,542 | 0,12 / 0,719 | 1,24 / 0,897 | 0,03 / 0,605 | -0,03 / 0,559 |

SOL se suma por pago; solo 2022 tuvo periodos distintos de 8 h (99 pagos de 2 h y 2 de 4 h) y un hueco en la
serie (las ventanas que lo pisan se excluyeron). BTC y ETH: 7.578 pagos, sin huecos.

**Semivida (min; IC 95 % por bloques de mes).**

| | AR(1) 5 min: phi | semivida AR(1) | semivida implicita a 1 h | episodios: mediana [P25; P75; P90] |
|---|---|---|---|---|
| BTC ajuste | 0,861 [0,815; 0,884] | 23,2 [16,9; 28,2] | 109 [83; 134] | 10 [5; 25; 60] |
| BTC seleccion | 0,876 [0,814; 0,912] | 26,3 [16,9; 37,8] | 173 [117; 234] | 10 [5; 15; 35] |
| BTC sellado | 0,631 [0,509; 0,733] | 7,5 [5,1; 11,1] | 56 [37; 81] | 5 [5; 15; 25] |
| ETH ajuste | 0,652 [0,452; 0,882] | 8,1 [4,4; 27,5] | 52 [30; 120] | 10 [5; 25; 65] |
| ETH seleccion | 0,812 [0,712; 0,885] | 16,7 [10,2; 28,3] | 129 [86; 188] | 10 [5; 15; 32] |
| ETH sellado | 0,610 [0,496; 0,722] | 7,0 [4,9; 10,6] | 48 [33; 71] | 10 [5; 15; 25] |
| SOL ajuste | 0,984 [0,675; 0,991] | 209 [8,8; 382] | 510 [43; 646] | 10 [5; 15; 30] |
| SOL seleccion | 0,825 [0,759; 0,863] | 18,1 [12,6; 23,6] | 113 [75; 150] | 10 [5; 20; 35] |
| SOL sellado | 0,196 [0,136; 0,808] | 2,1 [1,7; 16,3] | 23 [18; 134] | 10 [5; 15; 30] |

N: 143.988-416.440 pares en 17-48 meses (bloques); 2.947-9.755 episodios por celda.
**Estabilidad (familia t26-estabilidad, 12 pruebas, Holm 5 %):** solo se rechaza E2, phi de BTC sellado -
seleccion = -0,245 [IC -0,371; -0,128], p Holm 0,0024. ETH sellado - seleccion -0,202 (p bruta 0,008, Holm 0,086)
y SOL -0,629 (p bruta 0,043, Holm 0,43) apuntan igual pero no pasan Holm. Las seis pruebas de la mediana de
episodios no rechazan (p Holm 1,0), con poca potencia: la mediana solo puede valer 5 o 10 min. Lectura: phi NO es
estable (en el sellado es mas baja); la mediana de episodios si, pero porque toca el suelo de la rejilla.

**Casos sin reversion (media congelada en el inicio; entre parentesis, variante de media movil).**

| | episodios | > 24 h | > 72 h | mas largo |
|---|---|---|---|---|
| BTC ajuste / seleccion / sellado | 7.330 / 3.405 / 4.093 | 15 / 8 / 1 (11 / 7 / 0) | 2 / 5 / 0 (0 / 2 / 0) | 5,0 d / 37,1 d (2024-04) / 1,1 d |
| ETH | 7.260 / 2.947 / 3.699 | 8 / 6 / 0 (6 / 5 / 0) | 1 / 4 / 0 (1 / 3 / 0) | 3,0 d / 41,0 d (2024-12) / 0,7 d |
| SOL | 9.755 / 3.303 / 3.635 | 1 / 4 / 2 (1 / 5 / 2) | 0 / 3 / 0 (0 / 1 / 0) | 1,9 d / 40,7 d (2024-12) / 2,9 d |

Son el 0,00-0,23 % de los episodios. No se concentran en pocas fechas en BTC (24 casos en 20 meses distintos de
83; ningun mes con mas de 2) ni en ETH (14 casos en 12 meses); en SOL son 7 casos en 6 meses. Los de mas de 30 d
son todos de seleccion (2024-04 y 2024-12): cambios de regimen a «con prima», no desvios que tarden en volver;
con media movil el mas largo dura 3,7-6,1 d. Ningun episodio quedo censurado por fin de datos.

**Secundario: el basis depende de la bolsa (BTC, 2023-01..2026-11, ~2,03 M min).** Binance media -2,85 pb
(mediana -4,2); Bybit -2,64 (mediana -4,3), correlacion de 5 min con Binance 0,888; OKX -1,32 (mediana -0,6),
correlacion 0,558. Bybit se parece a Binance; OKX tiene otro nivel y se mueve distinto.

## HECHOS frente a INFERENCIAS
Hechos medidos: todas las cifras de arriba. Inferencias no contrastadas: (a) que la caida de phi en el sellado se
deba a que el basis se aplano (desviacion ~1 pb) y el ruido de ultima operacion (1,1-1,3 pb frente a la prima
oficial) paso a dominar; (b) que el nivel de -4,4 pb con funding medio de +0,3 a +0,5 pb encaje con la formula
publica de funding (interes de 1 pb por periodo con banda de +-5 pb); (c) que la diferencia de OKX venga de su
estructura de comisiones o de su indice.

## LIMITES
- Ultimas operaciones dentro del mismo minuto, no del mismo instante: ruido de rebote compra/venta y asincronia de
  hasta 60 s. El premiumIndex oficial usa el indice multi-bolsa y precios de impacto, no el spot de Binance: la
  diferencia entre ambos no es solo ruido.
- La rejilla de 5 min pone suelo a la semivida empirica (5 min) y quita potencia a E7-E12.
- Funding sobre nominal constante y sin componer; el pago real usa el precio de marca del instante.
- SOL en ajuste esta dominado por 2021-22 (desviacion de 33-90 pb, minimos de -2.441 pb): su phi de ajuste (IC
  0,67-0,99) no es informativa. No se recortaron atipicos (preregistrado).
- Sellado incompleto: acaba el 2026-11-12, no el 12-15. 2026 son 1.002 pagos, no un ano entero.
- Bloques de mes: 17-18 bloques en seleccion y sellado; los IC son anchos por eso.

## Condicion de REFUTACION
- «No hay una semivida unica»: se refuta si, con precio de marca e indice capturados (PR 9) o con otra muestra, la
  semivida AR(1) a 5 min y la implicita a 1 h coinciden dentro de sus IC en BTC.
- «El funding a 4 h es de segundo orden»: se refuta si en datos nuevos el coste medio a 4 h supera 2 pb o
  |coste| > 11 pb ocurre en mas del 5 % de las ventanas, en cualquiera de los tres simbolos.

## Lo que NO funciono
- El AR(1)/OU como descripcion: tres semividas incompatibles; phi inestable entre tramos (E2).
- La semivida empirica por episodios no discrimina: mediana clavada en 5-10 min en las nueve celdas.
- El basis de ultimas operaciones no reproduce los CAMBIOS de 5 min de la prima oficial (correlacion 0,22; en 2023
  sale negativa, -0,16).

## Lo que se le fue al asistente (con evidencia)
- El diseno (fase 2, linea 113) describe la base de BTC con una muestra de 24 h: media -4,77 pb, desviacion
  1,54 pb. Esa cifra es correcta para el regimen plano (2025: -4,33 / 1,22; 2026: -4,67 / 1,02) pero no es «la»
  base: en 2024 la desviacion fue 5,27 pb y el 37 % del tiempo fue positiva; en 2021, 7,76 pb y 68 %.
- El mismo parrafo dice que la prima no se guarda en ningun sitio y propone esperar a PR 9. El premiumIndex
  oficial de BTC en velas de 5 min esta hoy en `externo/binance-vision/premium` (83 meses, 2020-01..2026-11) y
  basta para la descripcion de nivel.
- Propone ajustar un AR(1)/OU y medir su error a 5, 30 y 240 min. Aqui se ve que la persistencia a 5 min y a 1 h
  no son compatibles con un solo AR(1) y que phi cambia entre tramos; el modelo naceria mal especificado.
- «Una oscilacion de 1,5 pb no paga 22 pb» se confirma y se refuerza: ni en el regimen con prima (P1-P99 de BTC
  en 2024: -6,6 a 12,5 pb) hay recorrido que pague cuatro patas.

## NO hecho
Funding de Bybit; funding previsto; OU con saltos o regimenes; error de prediccion fuera de muestra del AR(1)
(no tiene sentido tras el punto 1); premiumIndex de ETH y SOL (no esta en los insumos); nada direccional (R6).

## CIFRAS CLAVE PARA CONTRASTE
1. **Funding que paga un largo de BTC en Binance en 2024.** Datos: `binance-vision/funding/BTCUSDT-fundingRate-2024-*.zip`.
   Pagos con `calc_time` (redondeado a la hora) en [2024-01-01 00:00, 2025-01-01 00:00) UTC, sin duplicados.
   Formula: suma de `last_funding_rate` x 100. Valor: **11,9569 % del nominal en 1.098 pagos** (media 1,0890 pb).
2. **phi del AR(1) a 5 min del desvio del basis de BTC en SELECCION.** Datos: `velas_1m` de Binance, perpetuo y
   spot de BTC. b = (cierre_perp / cierre_spot - 1) x 1e4 solo en minutos con los dos cierres no nulos; barra de
   5 min = el minuto con minuto(ts) mod 5 = 4, ausente si no es sincrono; m_k = media de las 2.016 barras
   anteriores (k-2016..k-1) con al menos 1.008 validas; d_k = b_k - m_k; pares (d_{k-1}, d_k) de barras
   consecutivas ambas validas con ts de la barra k en [2024-01-01, 2025-07-01) UTC; phi = pendiente MCO con
   constante. Valor: **phi = 0,876400 con 157.532 pares** (IC 95 % por 18 bloques de mes, 10.000 replicas, semilla
   32052: 0,8142-0,9123). Momentos para comprobar: n 157532; suma x -13668,505; suma y -13667,521;
   suma x^2 760774,311; suma xy 666888,753.

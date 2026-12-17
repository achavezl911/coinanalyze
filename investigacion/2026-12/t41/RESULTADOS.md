# T41 · Que es una «operacion grande»: cinco umbrales comparados (descripcion; nada predice nada aqui)

Preregistro: `preregistro.md` (sha256 06863a20..., 2026-12-17T20:30:40Z, antes de la primera medida). Datos:
`/datos/derivados/v2/{grandes,histograma,velas_1h}` hasta 2026-11-12. Tramos: ajuste+seleccion (A+S) 2020-01-01..2025-06-30;
sellado 2025-07-01..2026-11-12, mirado UNA vez (corrida final). 12 series principales = Binance perpetuo y spot, Bybit
perpetuo, OKX perpetuo x BTC/ETH/SOL. S = `ejecucion`, M = `grupo_1ms`. Dia valido = 24 horas con cobertura 1.
Definiciones: a >= 1 M · b >= 500 k · c1 >= 1 % de |delta| de la hora anterior · c24 >= 1 % de la mediana de |delta| de
las 24 h previas · d umbral semanal del codigo (10 % superior del volumen, escalones x1,41, `app/orderflow.py:1584`
`umbral_de`, `:1663` `recalcula_umbrales`, `:292` NIVELES) por serie · dg lo mismo juntando bolsas · e P99,9 por numero, 7 dias previos.
Tablas completas (por serie, tipo, definicion, ano y tramo): `resultados/*.tsv`. Todo lo de abajo es MEDIDO salvo donde dice INFERIDO.

## DECISION

1. **Como descriptor sirve un umbral relativo al volumen (d, el del codigo, contando M); los fijos (a, b) y el 1 % del
   delta (c) no.** No hay que cambiar la definicion de T41. Si hay que corregir dos cosas que el estudio previo afirmaba:
   el umbral semanal NO es «estable» (cambia el 38 % de las semanas, mediana de series; 43 % en el sellado) y el numero
   de eventos sigue sin ser comparable entre anos (cociente ano max/min de eventos/dia: 2,8x con d; 79x con a).
2. **d frente a e (P99,9 movil): sin ganador claro, y la regla de refutacion preregistrada SALTA en el sellado.** En A+S
   e tiene menos CV de eventos/dia (-0,10 [-0,14; -0,04], Holm 0,002) y d menos CV del % de volumen (+0,025 [0,007; 0,038],
   Holm 0,024). En el sellado e gana en las dos (-0,09 y -0,08, Holm 0,002). Por la regla escrita, «d es la mas estable»
   queda refutado; lo que d conserva es lo que e no tiene: captura siempre la misma parte del volumen (cociente anual del
   % de volumen 1,08 en A+S y 1,02 en sellado; e 1,82 y 1,06) y no depende de como trocea cada bolsa (el P99,9 por numero
   es 2,5-7x distinto contando S o M: Bybit BTC 178 k frente a 1 M). INFERIDO: para un descriptor «% del volumen en
   ordenes grandes» d es el natural; e es alternativa valida si se prefiere un umbral que se mueva en pasos pequenos.
3. **Que cambiaria en T41:** (i) ensenar siempre el umbral vigente junto al dato (cambia 4 de cada 10 semanas, saltos de
   hasta x2,8 de una semana a otra en la mediana de series); (ii) no comparar conteos S entre bolsas (ver tabla 4);
   (iii) quitar el «1 % del delta» de la tabla spot: en spot de Binance no es medible ni razonable (tabla 5);
   (iv) juntar bolsas (dg, lo que hace el codigo) no es mejor ni peor de forma consistente (F1: d mejor en CV del %,
   Holm 0,002; F2: dg mejor en CV de eventos, Holm 0,017): no hay base para pasar a umbral por bolsa ni para lo contrario.

## 1 · Frecuencia y volumen capturado (tipo M; mediana de las 12 series)

| def | A+S: % dias medible | % dias con 0 | eventos/dia | % volumen | CV ev/dia | CV % vol | ano max/min % vol | ano max/min ev/dia | sellado: ev/dia | % vol | CV ev | CV % | series que cumplen los 3 criterios A+S / sellado |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| a | 98,3 | 11,2 | 76 | 6,9 | 1,36 | 0,92 | 8,3 | 79 | 244 | 13,3 | 0,95 | 0,40 | 0 / 9 |
| b | 98,3 | 3,9 | 243 | 13,5 | 1,14 | 0,66 | 5,4 | 69 | 682 | 22,2 | 0,83 | 0,28 | 0 / 10 |
| c1 | 0,05 | - | (7820) | (33,9) | - | - | - | - | (8682) | (38,1) | - | - | 0 / 0 |
| c24 | 19,6 | 0 | 6706 | 38,1 | 0,45 | 0,18 | 1,28 | 1,31 | 5845 | 42,9 | 0,41 | 0,16 | 0 / 3 |
| d | 82,1 | 0 | 469 | 12,1 | 0,90 | 0,28 | 1,08 | 2,8 | 218 | 12,0 | 0,68 | 0,30 | 5 / 12 |
| dg | 86,8 | 0 | 469 | 12,9 | 0,98 | 0,31 | 1,44 | 3,9 | 261 | 12,7 | 0,64 | 0,28 | 4 / 11 |
| e | 98,1 | 0 | 377 | 13,2 | 0,88 | 0,35 | 1,82 | 4,3 | 470 | 15,9 | 0,57 | 0,23 | 5 / 12 |

Criterios (preregistro 5): medible >= 95 % de dias, < 5 % de dias con cero, % de volumen por ano < 2x. En A+S NINGUNA
definicion los cumple en las 12 series. d y e fallan el primero por dos limites de los DATOS, no de la definicion: Bybit
sin grupos 2021-12..2022-12 (toda definicion M: 74-80 % medible) y umbral bajo el suelo de 50.000 USD de `grandes` en
SOL y ETH spot de los primeros anos (d medible el 52 % de los dias en Binance spot SOL, 56 % en OKX perpetuo SOL).
c1/c24: los dias «validos» son solo los de |delta| alto las 24 horas (seleccion): sus CV no son comparables.

Binance perpetuo BTC por ano (M; N = dias validos 339-366 por ano, 316 en 2026):

| ano | a ev/dia | a % vol | d ev/dia | d % vol | d umbral mediano | e ev/dia | e % vol | e umbral mediano |
|---|---|---|---|---|---|---|---|---|
| 2020 | 84 | 4,1 | 571 | 12,5 | 371 k | 364 | 9,9 | 447 k |
| 2021 | 1218 | 12,2 | 1346 | 12,5 | 1.049 k | 1208 | 12,0 | 1.000 k |
| 2022 | 802 | 10,1 | 1165 | 12,3 | 741 k | 1021 | 11,5 | 891 k |
| 2023 | 647 | 9,2 | 1186 | 12,9 | 741 k | 770 | 10,1 | 891 k |
| 2024 | 1870 | 21,4 | 710 | 12,4 | 2.097 k | 788 | 13,3 | 1.778 k |
| 2025 | 1920 | 24,6 | 492 | 12,0 | 2.097 k | 714 | 14,8 | 1.995 k |
| 2026 | 1125 | 20,0 | 463 | 12,4 | 1.483 k | 635 | 14,8 | 1.413 k |

Con S la misma serie: a 17,6/dia y 0,87 % del volumen en 2020; 588/dia y 6,81 % en 2024; 949/dia y 11,2 % en 2025.
% del |delta| (suma horaria de |compra - venta| de los eventos / suma de |delta| horario), Binance perpetuo BTC, A+S, M:
a 57,5 · b 78,4 · d 52,7 · e 51,9 (con ~12 % del volumen, d y e llevan la mitad del desequilibrio horario; es
contemporaneo y mecanico: los eventos son parte del delta).

## 2 · Pruebas preregistradas (mediana entre series de CV(X) - CV(d), tipo M; bootstrap por meses, 10.000 replicas, semilla 32052; Holm sobre 12 por familia)

| X | F1 (A+S, 66 meses) CV ev/dia | Holm | CV % vol | Holm | F2 (sellado, 17 meses) CV ev/dia | Holm | CV % vol | Holm |
|---|---|---|---|---|---|---|---|---|
| a | +0,37 [0,22; 0,52] | 0,002 | +0,54 [0,44; 0,63] | 0,002 | +0,15 [0,03; 0,25] | 0,084 | +0,07 [0,03; 0,10] | 0,002 |
| b | +0,24 [0,06; 0,30] | 0,010 | +0,31 [0,24; 0,36] | 0,002 | +0,07 [-0,04; 0,13] | 0,60 | -0,04 [-0,07; -0,02] | 0,002 |
| c1 | NO MEDIBLE (0 series) | - | NO MEDIBLE | - | NO MEDIBLE | - | NO MEDIBLE | - |
| c24 | -0,34 [-0,47; -0,21] | 0,002 | -0,06 [-0,08; -0,04] | 0,002 | -0,19 [-0,23; -0,15] | 0,002 | -0,11 [-0,13; -0,08] | 0,002 |
| e | -0,10 [-0,14; -0,04] | 0,002 | +0,025 [0,007; 0,038] | 0,024 | -0,09 [-0,13; -0,06] | 0,002 | -0,08 [-0,10; -0,06] | 0,002 |
| dg | -0,02 [-0,08; 0,02] | 0,83 | +0,04 [0,02; 0,05] | 0,002 | -0,04 [-0,08; -0,02] | 0,017 | -0,01 [-0,02; -0,00] | 0,15 |

Positivo = d mas estable. 24 pruebas con p (4 no medibles cuentan en Holm). ¿Se mantiene F1 en el sellado? a: si en
el % de volumen, no en eventos/dia (Holm 0,084). **b: NO; en el sellado b tiene MENOS CV del % que d** (2025-26 es un
regimen de volumen alto y parejo: un fijo no deriva si el mercado no cambia de escala). e: se invierte el CV del %.
N efectivo por comparacion (series; dias): en `HIPOTESIS.tsv`. Minimo p posible 0,0002 (Holm 0,0024).

## 3 · Estabilidad del umbral y regimenes (M; mediana de series)

| def | A+S: semanas | % semanas con cambio | CV del umbral | salto max entre semanas | max/min del tramo | sellado: % con cambio | CV | salto max | max/min |
|---|---|---|---|---|---|---|---|---|---|
| d | 252 | 38 | 0,69 | x2,8 | 32 | 43 | 0,40 | x2,0 | 4,0 |
| dg | 252 | 32 | 0,59 | x2,8 | 19 | 30 | 0,27 | x1,7 | 2,8 |
| e (tomado cada lunes) | 236 | 64 | 0,46 | x1,9 | 13 | 64 | 0,29 | x1,4 | 3,0 |
| c1 / c24 (mediana diaria del umbral horario; «cambio» = > x1,19) | 254 | 74 / 74 | 0,86 / 0,85 | sin cota (umbral 0 algun dia) | - | 70 / 69 | 0,53 / 0,52 | x3,4 / x2,9 | 30 / 24 |

a y b no cambian en USD; cambian de significado: tabla 1 (8,3x y 5,4x en % de volumen entre anos).
Binance perpetuo BTC, d: 28 % de semanas con cambio, entre 131 k y 2.966 k. Salto de x8 en Bybit BTC: artefacto del borde
del tramo sin grupos (semana con grupos solo en parte de sus dias; ver LIMITES).
Regimenes (terciles por serie fijados en A+S), cociente tercil ALTO / BAJO de volumen diario: eventos/dia a 16,5 · b 16,2 ·
d 3,1 · dg 3,7 · e 4,6 · c24 1,8; % de volumen a 2,65 · b 1,93 · d 1,06 · dg 1,17 · e 1,30 · c24 0,79. Por tercil de
PRECIO: eventos/dia a 7,2 · b 5,9 · d 0,91 · e 1,88. En el sellado (mismos cortes): eventos/dia por volumen a 11,0 · d 4,6 ·
e 5,1; % de volumen a 1,46 · d 1,12 · e 1,18. Ninguna definicion da un NUMERO de eventos estable: sigue al volumen.

## 4 · Ejecucion (S) frente a grupo de 1 ms (M)

| serie (mediana de BTC/ETH/SOL), A+S | a: eventos M/S | a: % vol S | a: % vol M | d: eventos M/S | d: % vol S / M | e: eventos M/S | e: % vol S / M |
|---|---|---|---|---|---|---|---|
| Binance perpetuo | 3,0 | 3,1 | 8,8 | 0,40 | 11,9 / 12,5 | 0,54 | 9,8 / 12,0 |
| Binance spot | 6,5 | 0,29 | 1,9 | 0,34 | 10,7 / 11,4 | 0,61 | 9,0 / 13,2 |
| Bybit perpetuo | 22,6 | 0,46 | 11,5 | 0,08 | 12,6 / 12,1 | 0,29 | 7,5 / 15,4 |
| OKX perpetuo | 12,5 | 0,69 | 9,6 | 0,12 | 11,4 / 12,1 | 0,28 | 7,2 / 12,9 |

Mediana de las 12 series, cociente M/S con umbral fijo de 1 M: eventos 10,9 [10,0; 11,8], volumen 12,1 [11,1; 13,2] (A+S);
8,5 [7,8; 9,2] y 9,8 [8,7; 10,9] (sellado). **Contar por ejecucion con umbral fijo no es comparable entre bolsas:**
en Bybit ve el 0,46 % del volumen donde por grupo hay el 11,5 %. Con d (calibrado en su propio tipo) el volumen es el
mismo (~12 %) y lo que cambia es el umbral (Bybit BTC: 131 k en S, 1.049 k en M) y el numero de eventos (12x mas en S).
En Binance una `ejecucion` es un aggTrade (ya junta partes al mismo precio): S no significa lo mismo en las tres bolsas.
- **Bybit perpetuo 2021-12-07..2022-12-20:** de 379 dias validos solo 2 tienen algun grupo (los dos bordes). M es
  AUSENTE (no cero) todo el tramo; S sigue midiendose (BTC, e por S: 393/dia antes, 794 durante, 1034 despues; a por S:
  1,7 / 3,2 / 7,5 por dia; a por M: 78,5 antes, 275 despues). En ese tramo d(M) queda congelado en el valor anterior.
- **Lado nulo:** OKX perpetuo 2021-10: 99,3-99,7 % de las ejecuciones >= 50 k sin lado (731 de 744 horas sin delta);
  tambien 2021-09-30 (8 horas, 100 %) y **2022-12 en OKX perpetuo y spot (22 horas sin delta; 0,6-3,3 % del volumen
  >= 50 k)**, que ESQUEMA.md no lista como lado nulo. Efecto: sin grupos, fuera del histograma (histograma / velas =
  0,988 en OKX perpetuo en A+S; 1,000 en Binance), c indefinido; a y b por S si las cuentan.

## 5 · La definicion (c): 1 % del |delta| horario

| A+S, horas de dias validos | % horas con umbral < 50 k (NO MEDIBLE con `grandes`) | % «absurdo» < 10 k | umbral P5 / P50 / P95 |
|---|---|---|---|
| c1, mediana de 12 series (min-max) | 62,4 (21,2-95,0) | 21,4 | 1,9 k / 32,7 k / 258 k |
| c1 BTC / ETH / SOL (mediana de bolsas) | 37,9 / 49,8 / 84,5 | 11,9 / 18,5 / 53,2 | - |
| c1 Binance perpetuo BTC | 21,2 | 5,7 | 8,6 k / 173 k / 1.157 k |
| c1 Binance spot BTC / SOL | 63,0 / 95,0 | 19,8 / 68,1 | 2,3 k / 33 k / 225 k · 0,1 k / 4,5 k / 50 k |
| c24, mediana de 12 series (min-max) | 67,3 (11,1-99,4) | 10,0 | 4,9 k / 35,1 k / 131 k |
| sellado: c1 / c24, mediana | 40,6 / 33,2 | 10,1 / 0,07 | 5,5 k / 76 k / 489 k · 28,8 k / 74,7 k / 217 k |

- Ningun umbral c pasa de 10 M (0,004 % de horas en Binance perpetuo BTC). El problema es por abajo: el delta cruza el
  cero y el umbral se hunde (P95/P5 = 135x en c1 de Binance perpetuo BTC dentro del mismo tramo).
- Donde es medible NO define «grande»: 4.000-10.000 eventos por dia equivalente (mediana 3.984 con c1; 10.300 en Binance
  perpetuo BTC) y un tercio del volumen (33,9 %). Dias con las 24 horas medibles: 0,05 % (c1) y 19,6 % (c24).
- Signo (descriptivo, contemporaneo): del volumen de eventos c1, el 58,1 % [57,6; 58,4] va del lado del delta de SU
  hora y el 51,2 % [51,1; 51,4] del lado del delta de la hora anterior (sellado: 59,1 % y 51,4 %). Para a: 65,4 % y
  51,7 %. No es una prueba de prediccion (R6): los eventos son parte del delta de su hora.

## CIFRAS CLAVE PARA CONTRASTE

1. **Binance perpetuo BTC, 2024-01-01 00:00Z..2024-12-31 23:59:59Z, `grandes` con tipo = 'ejecucion' y usd >= 1.000.000:**
   215.328 filas / 366 dias = **588,33 por dia**; suma de usd 4,43884e11; dividido por la suma de `usd` del `histograma`
   (tipo = 'ejecucion', mismo ano, 8.784 horas; 6,52146e12, igual a `volumen_usd` de velas_1h) = **6,8065 %**.
2. Misma serie y ano con tipo = 'grupo_1ms' y usd >= 1.000.000: **1.870 por dia** (media de 366 dias) y **21,36 %** del
   volumen (suma usd eventos / suma `volumen_usd` de velas_1h del ano).
3. Binance perpetuo BTC, horas de 2020-01-01..2025-06-30 en dias con 24 horas de cobertura 1: fraccion de horas h en que
   0,01 x |compra_usd - venta_usd| de la hora h-1 es < 50.000 USD = **21,2 %** (las horas sin h-1, 0,002 %, cuentan en el denominador).

## LO QUE SE LE FUE AL ESTUDIO PREVIO (20261211-2046-t41-ballenas.md) O NO SE SOSTIENE

- Sus cifras de la ventana publica SE REPRODUCEN (EXPLORATORIO, `scripts/exploratorio_previo.py`): Binance perpetuo BTC
  2022-10..2023-03, >= 1 M por mes: S 81-407/dia y 2,3-4,0 % del volumen (previo: 85-415; 2,3-4,0); M 156-915/dia y
  4,3-7,7 % (previo: 165-953; 4,4-7,8).
- «El umbral relativo de 7 dias es estable: en 6 meses solo tomo dos escalones» (A2): en esa ventana aqui toma 3 valores
  con 4 cambios en 26 semanas; en 2020-2025 cambia el 28 % de las semanas en esa serie y el 38 % en la mediana de las 12,
  con un rango de 23x (131 k a 2.966 k). Era una ventana tranquila, no una propiedad del umbral.
- «1 M era el 4-8 % del volumen en 2022-23 y es el 13 % hoy» (RESUMEN 2): con M en Binance perpetuo BTC, ano entero:
  10,1 % (2022), 9,2 % (2023), 21,4 % (2024), 24,6 % (2025), 20,0 % (2026). La deriva es mayor que la que dio.
- «Percentil por numero, descartado» (A2): su motivo (depende de como trocea cada bolsa) se confirma solo para S; con M,
  e es tan estable como d o mas (seccion 2). El descarte no se sostiene tal cual para M.
- El 1 % del delta quedo «NO MEDIDO, INFERIDO inestable»: ahora MEDIDO (seccion 5); la inferencia era correcta.
- No midio el tramo de Bybit sin grupos ni el lado nulo de OKX (2021-10 y 2022-12): afectan a cualquier serie historica M.

## LO QUE NO FUNCIONO

- c1 como medida diaria: 0 series con 180 dias medibles; sus 4 pruebas (F1 y F2) quedan NO MEDIBLES.
- d en SOL y ETH spot de 2020-2022: umbral bajo el suelo de 50.000 USD de `grandes`; no se pueden contar sus eventos.
- La regla de decision preregistrada no da un ganador unico: ninguna definicion cumple los 3 criterios en las 12 series
  en A+S (d 5, e 5, dg 4); en el sellado d y e los cumplen en las 12.

## LIMITES

- 3 bolsas, no los venues de produccion (el codigo junta todos los del tipo): dg es una emulacion parcial.
- d se emula con `grandes` (exacto desde el escalon de 65.536 USD) y el total del histograma; por debajo, estimado.
- e: umbral redondeado al borde inferior del cubo (pasos de 12 %); sus eventos salen del histograma (sin lado nulo).
- Las 12 series no son independientes (mismo mercado, mismos dias): la mediana de series con bootstrap por meses pareado
  entre series lo respeta, pero «12 series» no son 12 muestras. Los CV de A+S mezclan el cambio de escala de 2020.
- Bordes del tramo de Bybit sin grupos (2021-12-07 y 2022-12-20) cuentan como dias M con grupos parciales (2 dias).
- No se mide el nivel `muy_grande` (2 %), ni ventanas de 1 s / 10 s, ni nada direccional (R6). Costes (R4): no aplica.

## REFUTACION

- De «un umbral relativo al volumen (d) es mejor descriptor que uno fijo»: que en un tramo nuevo a o b tengan menor CV
  del % de volumen Y menor CV de eventos/dia que d con Holm < 0,05. En el sellado b ya lo logra en el % (-0,04) pero no
  en eventos/dia: aviso, no refutacion.
- De «d es la mas estable» (regla preregistrada): REFUTADA en el sellado por e (las dos diferencias < 0, Holm 0,002).
  Por eso la decision no dice que d sea la mas estable, sino que es la que mantiene constante el volumen capturado.
- De «c no sirve»: que con operaciones bajo 50.000 USD (dato crudo) c resulte medible y con < 20 % del volumen.

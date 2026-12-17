# M1 · volatilidad diaria · PREREGISTRO (escrito ANTES de medir)

Fecha: 2026-12-17. Modulo m1. Antes de este fichero solo se corrio `scripts/00_sonda.py` (estructura: columnas,
fechas extremas y numero de filas; ninguna metrica de prevision).

## Datos
- **BV**: velas de 1 min del perpetuo de Binance (Binance Vision), `comun/k1m_{BTC,ETH,SOL}USDT.npz`, hasta 2026-12-15.
- **Cinta**: `/datos/derivados/v2/velas_1m/bolsa=binance/mercado=perpetuo` (ultimo precio operado por minuto; minuto sin
  operaciones = precio nulo; `cobertura` 0/1), hasta 2026-11-12. Descriptivo aparte: `bolsa=bybit/mercado=perpetuo`.
- `comun/har_*.tsv` solo como cotejo: mi codigo recalcula RV y previsiones y debe coincidir (|dif| < 1e-6 en ln RV y f_har).

## Definiciones (fijas)
- Dia UTC. **RV5** = suma de r^2 de cierres de cubos de 5 min CONSECUTIVOS (regla de #33); dia valido si n >= 250 retornos.
  **RV1**: lo mismo con minutos (valido si n >= 1250). **RV15**: cubos de 15 min (valido si n >= 84).
- Cinta, dos tratamientos del hueco: **A (estricto)** = cubo sin ninguna operacion es ausente y rompe el retorno (no se
  rellena); **B (arrastre)** = cubo sin operaciones pero con sus minutos cubiertos (`cobertura`=1) hereda el ultimo
  precio (retorno 0); cubo sin precio con algun minuto no cubierto sigue ausente. Un dia no valido se quita de la serie
  (como hace #33); nunca vale 0.
- Previsiones para el dia i con informacion <= dia i-1, expansivas, reentreno al cambiar de mes, minimo 365 filas de
  entrenamiento (primer regresor a los 30 dias). **Lista CERRADA de 6 variantes** (prevision de la VARIANZA, f):
  - V1 `HARln`: exp(HAR sobre ln RV: ayer, media 7 d, media 30 d) — lo del asistente.
  - V2 `HARlnJ`: exp(HAR ln + s2/2), s2 = media de residuos^2 del entrenamiento (correccion de Jensen lognormal).
  - V3 `HARlin`: HAR lineal en RV (Corsi), MCO; si la prevision cae por debajo del minimo de RV del entrenamiento se trunca a ese minimo.
  - V4 `ayer`: RV del dia anterior.
  - V5 `EWMAln`: exp(EWMA de ln RV, lambda 0,9, inicial = primer dia) — lo del asistente.
  - V6 `EWMArv`: EWMA de RV, lambda 0,94, inicial = primer dia.
- Metricas por dia: **QLIKE** = RV/f - ln(RV/f) - 1; **EAvar** = |RV - f|; **sesgo** = media de RV/f (1 = insesgado en
  media; tambien se da suma(RV)/suma(f) y MAE de ln RV como referencia, ya conocida). Dias evaluados = los que tienen
  prevision HAR (los mismos de #33).
- Tramos P23: ajuste 2020-01..2023-12, seleccion 2024-01..2025-06, SELLADO 2025-07-01..2026-12-15. Tablas ademas por ano 2021..2026.
- Incertidumbre: bootstrap PAREADO por bloques de mes natural (>= horizonte de 1 dia; el mismo bloque del asistente),
  10.000 replicas, semilla 32052, IC 95 % percentil, p bilateral de remuestreo. Holm al 5 % por familia.
- R4 (costes) no aplica: M1 no opera; no hay PnL. R5: sin barreras en este modulo; ausentes excluidos y N efectivo en cada tabla.

## Familias (TOTAL: 60 pruebas confirmatorias + descriptivos declarados)
**F1 · HAR frente a controles en escala de varianza (24 pruebas).** Es la hipotesis de #33/#34a con otra metrica: el
SELLADO esta GASTADO y NO decide. H: media(perdida V1) - media(perdida control) < 0, control en {V4 ayer, V5 EWMAln},
perdida en {QLIKE, EAvar}, activo en {BTC, ETH, SOL}, tramo en {ajuste, seleccion}. Criterio: «HAR gana en la escala
X» para un activo si la diferencia es negativa con p de Holm < 0,05 en seleccion Y tiene el mismo signo en ajuste.
El sellado se informa como «ya mirado, descriptivo» (12 filas sin p de Holm).

**F2 · variante para la sigma (9 pruebas; solo seleccion).** Diferencias de QLIKE medio en seleccion, por activo:
V2-V1 (Jensen), V3-V2 (lineal frente a ln corregido), V6-V2 (EWMA de RV 0,94 frente a HAR). Regla de ELECCION (fijada
ya): se elige la variante de menor QLIKE medio en seleccion (media simple de los 3 activos); si su ventaja sobre otra no
es significativa (Holm) en ningun activo, entre las no distinguibles se prefiere la de sesgo mas cercano a 1 en
seleccion (media de |sesgo-1| de los 3 activos). Ajuste: descriptivo. La elegida se llama E.

**F3 · NUEVA, usa el SELLADO una vez (9 pruebas): la correccion de Jensen quita el sesgo.** En SELLADO
(2025-07-01..2026-12-15, RV5 de BV), por activo: (a) sesgo(V1) - 1 > 0 (exp de ln RV infrapredice la media);
(b) |sesgo(V1)-1| - |sesgo(V2)-1| > 0 (Jensen acerca el sesgo a 1); (c) QLIKE(V2) - QLIKE(V1) < 0.
Criterio: «Jensen quita el sesgo» si (a) y (b) pasan Holm en al menos 2 de 3 activos; «y mejora» si ademas (c).
Descriptivo: sesgo de las 6 variantes y de E en sellado; sesgo que QUEDA en V2 (si |sesgo-1| > 0,05 se dice).

**F4 · NUEVA, usa el SELLADO una vez, hasta 2026-11-12 (15 pruebas): la RV de la cinta real.**
- H4a (3): media de ln(RV5 cinta A / RV5 BV) = 0 en los dias comunes validos (todos los tramos), por activo.
- H4b (6): con TODA la cadena hecha con RV5 de cinta A (regresores y objetivo), QLIKE(V2) - QLIKE(control) < 0 en
  SELLADO, control en {ayer, EWMAln}, por activo. «El orden cambia» si alguna diferencia deja de ser negativa
  (IC que incluye 0 o positivo) cuando con BV en los MISMOS dias es negativa con IC que excluye 0.
- H4c (3): media de ln(sigma_cinta / sigma_BV) = 0 en SELLADO, sigma = raiz de la prevision V2 de cada cadena, por
  activo. Importancia practica preregistrada: |media| > 2 % o p5-p95 fuera de +-5 % = «cambia la sigma».
- H4d (3): RV de 1 min como regresor: QLIKE(V2 con regresores ln RV1 de BV, objetivo RV5 de BV) - QLIKE(V2) < 0 en
  SELLADO, por activo (seleccion se da al lado; variante fijada de antemano, no se elige nada).
- Descriptivo (sin p): por activo y ano, dias perdidos (n<250), dias con minutos no cubiertos, minutos sin operaciones,
  ln(cinta B / BV), ln(RV1 cinta / RV1 BV), ln(RV1/RV5); orden de las 6 variantes por QLIKE con cinta A y con BV en
  seleccion y sellado; cadena entera con RV5 de Bybit perpetuo (QLIKE y MAE ln de V2, ayer, EWMAln) para decir si M1
  depende de la bolsa (no decide).

**F5 · HAR de #32 (50 dias fuera, ~118 dias, RV de 15 min) frente a M1 (3 pruebas; BTC; SIN sellado).**
Emulacion con BV: ventanas de 118 dias; dentro de cada una HAR ln (ayer, 7 d, 30 d) expansivo con reentreno diario,
primeras previsiones con 38 filas, se evaluan los ULTIMOS 50 dias; las ventanas se colocan para que sus 50 dias fuera
de muestra enlosen sin solape 2021-02-01..2025-06-30 (32 ventanas; entrenamiento 38-87 filas). «Largo» = HAR expansivo
desde 2020-01-01, min 365, reentreno mensual, mismos dias. d = MAE ln(HAR) - MAE ln(ayer). Bootstrap pareado con
bloque = ventana (50 dias).
- H5a (muestra): d(corto, RV15) - d(largo, RV15) > 0.
- H5b (frecuencia de la RV): d(corto, RV15) - d(corto, RV5) != 0.
- H5c: d(corto, RV15) != 0 (¿el HAR corto gana, empata o pierde de media?).
- Descriptivo: distribucion de d por ventana en las 4 celdas (media, DE, cuantiles, % de ventanas con d > 0), posicion
  del +0,020 de #32 en ella; y la emulacion en el periodo de #32 (ultimos 118 dias hasta 2026-12-15; ya mirado por #32).
Lectura preregistrada: «es la muestra» si H5a pasa Holm y H5b no; «es la RV de 15 min» si al reves; «es el periodo/azar»
si ninguna pasa y el +0,020 cae dentro del 80 % central de la distribucion por ventana de la celda larga o corta.

## Variantes DESCARTADAS sin medir (constan en HIPOTESIS.tsv)
HAR con saltos/semivarianzas, HAR-Q, HAR por MCP ponderados, GARCH realizado, rejilla de lambdas de EWMA, horizontes
> 1 dia (son de M2), kernels realizados/subsampling para RV de 1 min. Excluidos por R6: DVOL, XGBoost, LSTM, etc.

## Decision que saldra de aqui
Que prevision de varianza diaria usar para la sigma de M2/T46 (variante E) y con que factor de sesgo; si hace falta la
cinta real o basta BV; y si el «HAR no gana con 50 dias» de #32 contradice a M1.
REFUTACION de «HAR sirve para sigma»: F1 no pasa en QLIKE en seleccion en >= 2 activos. Lo exploratorio se marca EXPLORATORIO.

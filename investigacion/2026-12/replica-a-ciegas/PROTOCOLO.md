# Replica a ciegas · protocolo

Para una sesion independiente que NO ha visto los resultados de esta investigacion. Reimplementa lo que sigue con TU codigo
(no leas `../scripts/`, `../INFORME.md`, `../REPRODUCCION.tsv`, `../HIPOTESIS.tsv`, `../NEGATIVOS.md`, `../CONGELADO.md`, `../w4/`
ni las carpetas de modulo) y rellena `PLANTILLA.tsv`. Despues, y solo despues, alguien compara tu plantilla con la nuestra.
Esta carpeta no contiene resultados ni conclusiones a proposito.

## Datos de entrada
- Velas de 1 min y funding de los perpetuos USDT de Binance (Binance Vision) de BTCUSDT, ETHUSDT y SOLUSDT, tal como estan en
  `/datos/externo/binance-vision/klines/` y `/datos/externo/binance-vision/funding/`. Lista de ficheros con bytes y sha256:
  `ENTRADAS.tsv` (527 ficheros). Comprueba los sha256 antes de empezar.
- Formato de velas: zip con un csv, con o sin linea de cabecera; columnas `open_time` (ms), `open`, `high`, `low`, `close`,
  `volume`, `close_time`, `quote_volume`, `count`, `taker_buy_volume`, `taker_buy_quote_volume`, `ignore`. Mensuales hasta
  2026-11 y diarios del 2026-12-01 al 15. Funding: `calc_time` (ms), `funding_interval_hours`, `last_funding_rate` (fraccion por
  pago); redondea `calc_time` a la hora. No hay que usar ninguna otra fuente.
- NO abras `/datos/externo/muestra-intacta`.

## Definiciones
Todo en UTC. Un dato ausente nunca vale 0: se excluye y se cuenta.
1. **Barras de 5 min:** cubos alineados a la epoca; cierre = cierre del ultimo minuto presente.
2. **RV diaria:** suma de `(ln C_k - ln C_{k-1})^2` sobre cubos de 5 min CONSECUTIVOS, asignada al dia UTC del cubo `k`. Dia
   valido: >= 250 retornos. `L = ln RV`. Los dias validos se numeran en orden (un dia no valido se salta).
3. **Previsiones de `L_i` con datos hasta `i-1`:** HAR = MCO de `L_i` sobre `1, L_{i-1}, media(L_{i-7..i-1}), media(L_{i-30..i-1})`,
   ajuste expansivo con todas las filas anteriores, reajustado solo al cambiar de mes natural, primera prevision cuando hay
   365 filas de entrenamiento (las filas empiezan en `i = 30`). «Ayer» = `L_{i-1}`. EWMA = `e_i`, con `e_0 = L_0` y
   `e_{i+1} = 0,9 e_i + 0,1 L_i`. `s2_i` = media de los residuos al cuadrado del ultimo ajuste.
4. **Tramos:** ajuste 2020-01-01..2023-12-31; seleccion 2024-01-01..2025-06-30; sellado 2025-07-01..2026-12-15.
5. **Varianza prevista:** `v_i = exp(HAR_i + s2_i / 2)`; sin corregir: `exp(HAR_i)`. QLIKE = `RV/v - ln(RV/v) - 1`.
6. **T46.** Sigma al entrar en una ventana de `h` horas del dia `d`: `sigma = raiz(v_d * h / 24)`. Ventanas sin solape de 4 h que
   empiezan a las 00, 04, ..., 20Z con sus 240 minutos presentes; en cada una un largo y un corto a la apertura del primer
   minuto. `k_tp = 0,8566`, `k_sl = 0,4283`.
   - ESCALADO: TP a `entrada*(1 +- k_tp*sigma)`, SL a `entrada*(1 -+ k_sl*sigma)`.
   - FIJO: igual con `m` en vez de sigma, `m` = mediana de la sigma de 4 h de los dias con prevision del ano natural anterior
     (hacen falta >= 180; si no, las entradas de ese ano no existen para ningun esquema).
   - Primer toque con maximos y minimos de 1 min desde el minuto de entrada. Las dos barreras en el mismo minuto = SL. El SL se
     ejecuta a su precio, o a la apertura de ese minuto si abre mas alla del stop. El TP, a su precio. Sin toque: cierre del
     ultimo minuto. Retorno simple con signo, en pb.
   - Neto (1.000 USD) = bruto - 11 - 2*tick/entrada*1e4 + funding, con tick = menor diferencia positiva entre cierres de 1 min
     distintos del mes de la entrada, y funding = -lado * suma de tasas con instante de pago estrictamente entre el inicio
     del minuto de entrada y el final del minuto de salida. Si el final de la operacion cae despues del ultimo pago conocido
     mas su intervalo, el neto es desconocido y la operacion sale de las cifras netas.
   - ES5 = menos la media del 5 % peor de los netos (redondeo hacia arriba del numero de operaciones), largos y cortos juntos.
   - Por activo: `D_i = ln(ES5_escalado / ES5_fijo)`, `dE_i = media(neto escalado) - media(neto fijo)`. Tercil de sigma de cada
     entrada con los cortes (percentiles 33,3 y 66,7) de la sigma de 4 h del ano anterior. `S4_i = |P(SL | tercil alto) -
     P(SL | tercil bajo)|` del fijo menos lo mismo del escalado.
   - Agregado: media de los tres activos. IC 95 %: bootstrap pareado por bloques de mes natural de la entrada (los mismos
     meses para los tres activos y los dos lados), 10.000 replicas, semilla 32052, percentiles 2,5 y 97,5.
7. **Primer toque a 1 sigma (M2).** Ventanas sin solape de 1, 3 y 9 dias que empiezan a las 00:00Z en dias cuyo numero desde
   la epoca es multiplo del horizonte, con todos sus minutos. Barrera simetrica en retorno log a `sigma_h` desde la apertura.
   «Toca» = el maximo o el minimo de 1 min alcanza la barrera dentro de la ventana. Dos sigmas: (a) `raiz(exp(HAR_d) * h)`;
   (b) `raiz(exp(F_d + s2/2) * h)`, con `F` un HAR como el del punto 3 pero cuyo objetivo es `ln` de la media de RV de los dias
   `i..i+h-1`, entrenado solo con filas de objetivo ya conocido al cierre de `i-1`. Terciles de sigma con los cortes del propio
   tramo.

## Que hay que calcular
Las filas de `PLANTILLA.tsv`: una cifra por fila, con su N efectivo. No anadas conclusiones: solo cifras y, si algo de las
definiciones te resulta ambiguo, dilo en la columna `nota` con la lectura que elegiste.

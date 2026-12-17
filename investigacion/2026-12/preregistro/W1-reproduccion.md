# Preregistro W1 · REPRODUCCION de #32, #32-R1, #33 y #34 (a, b, c)

Escrito ANTES de correr nada sobre los datos (solo se han listado directorios y leido cabeceras de formato).

## Que es y que no es
- Es una REPRODUCCION de cifras ya publicadas por el asistente, no una familia de hipotesis nuevas: no hay prueba de
  significacion propia ni correccion de Holm. El tramo SELLADO (2025-07-01..2026-12-15) se recalcula solo para las
  MISMAS hipotesis que ya lo miraron (#33, #34); no se le pregunta nada nuevo aqui.
- Lo que aparezca al reproducir y no estuviera en las consultas originales se marca EXPLORATORIO y no decide nada.

## Dos niveles de replica por cifra
- **Nivel A (mismo codigo, nuestra copia del dato):** los guiones del asistente (`guiones-asistente/`, `sql-consulta-32/`)
  tal cual, cambiando solo la ruta de los datos. Para #32 y #32-R1 el SQL de produccion se rehace sobre el corte
  `/datos/corte-produccion-20261215/` (DuckDB), sin tocar la logica.
- **Nivel B (codigo propio):** `scripts/lib_medidas.py` (RV, HAR, primer toque, remuestreo), escrito sin copiar el del
  asistente, sobre los mismos zips. Los intervalos del nivel B usan 10.000 replicas, semilla 32052, bloques de mes.

## Criterio de «reproduce» (fijado antes de medir)
- Nivel A: REPRODUCE si la cifra coincide al ultimo digito publicado (los guiones fijan su semilla). Cualquier diferencia
  se clasifica: DATO (copia o corte distinto), CODIGO (el guion entregado no es el que produjo la cifra), ENTORNO
  (version de Python/numpy) o SIN CAUSA.
- Nivel B: COINCIDE si la estimacion puntual difiere como mucho en 0,005 (MAE de ln RV), 1 punto (frecuencias en %),
  0,005 (IC de Spearman), 0,5 pb (retornos medios) o 0,1 punto de R2; los intervalos se comparan por solape, no por
  igualdad (metodo de remuestreo distinto). Fuera de eso: NO COINCIDE, con causa.
- #32 y #32-R1 son REPLICA PARCIAL por construccion: el corte llega a 2026-12-15 00:09Z y el asistente midio el
  2026-12-16 ~06:04Z con datos hasta ese momento. Se reproduce (i) con todo el corte y (ii) se reconcilia el recuento
  de dias (118 declarados, 2026-08-18..12-15): que dias entran en cada estadistico, cuales se excluyen y por que
  (ventana z de 30 d, huecos, limites UTC). El corte publico (hasta 2026-11-12) se usa solo para conciliar fechas comunes
  de precio y volumen con el corte de produccion.

## Cifras (lista cerrada)
- #32: IC, acierto, n y bruto/neto con |z|>1 de las 5 variables a 15 min y 1 h (controles del brief: neto 1 h
  spot/momentum/dOI -13,4/-11,6/-12,4 pb; liquidaciones largos/cortos -5,6/-4,2 pb con 316/249 casos); OLS fuera de
  muestra (dias, R2 15/60 min, acierto, neto del decil alto); HAR de 50 dias (MAE ln HAR/ayer/EWMA); sigma 15 min y 1 h.
- #32-R1: H1 a H6 en A+S y SELL con sus n e intervalos; cotejo del delta de ohlcv con orderflow_minuto.
- #33: dias, MAE por tramo de HAR/ayer/EWMA y las seis diferencias con intervalo.
- #34a: MAE por tramo de HAR/GARCH/GJR (BTC) y HAR/ayer/EWMA (ETH, SOL), parametros finales, diferencias del sellado.
- #34b: por simbolo, horizonte y tramo: n, TP/SL largo y corto 1:1 y 2:1, toque por tercil, excursiones; diferencias de
  tercil con intervalo; paseo aleatorio de referencia.
- #34c: por variable y horizonte: n, IC con intervalo, n y bruto/neto de |z|>1 en los tres tramos. (Se reproduce por ser
  cifra publicada; la prediccion direccional esta EXCLUIDA de toda medicion nueva: R6.)

## Salidas
`REPRODUCCION.tsv` (cifra, original, replica A, replica B, diferencia, causa) y el detalle en
`/datos/investigacion/fable-1216/w1/`. Lo que no se pueda reproducir se declara con su motivo.

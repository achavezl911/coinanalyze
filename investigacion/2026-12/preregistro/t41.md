# T41 · Preregistro · umbrales de «operacion grande» (descripcion, no prediccion)

Escrito ANTES de medir. Hasta aqui solo se han leido: ESQUEMA.md, el estudio previo (RESUMEN y A), el codigo
(`app/orderflow.py`: `NIVELES` l.292, `DIAS_SEMANA` l.293, `SEMANA_SQL` l.348, `escalon` l.1567, `borde_usd` l.1579,
`umbral_de` l.1584, `recalcula_umbrales` l.1663, `_umbrales_activo` l.1697) y el inventario de particiones
(`scripts/inventario.py`: nombres de columnas y meses por serie; ninguna cifra de operaciones).

R6: no se mide si las operaciones grandes predicen el precio. R4 (costes) no aplica: no hay regla de operar.

## 1. Datos y series

- `/datos/derivados/v2/{grandes,histograma,velas_1h}`, 18 series (bolsa x mercado x simbolo). PRINCIPALES (12): Binance
  perpetuo y spot, Bybit perpetuo, OKX perpetuo, BTC/ETH/SOL. SECUNDARIAS (6): spot de Bybit y OKX (se calculan igual,
  solo entran en el umbral de grupo `dg` y en el anexo; no en las familias de pruebas).
- Tramos: ajuste 2020-01-01..2023-12-31, seleccion 2024-01-01..2025-06-30, sellado 2025-07-01..2026-11-12. No hay
  parametro que ajustar: todo lo de este fichero queda fijado aqui. El analisis se corre primero con `--hasta 2025-06-30`
  (para depurar sin ver el sellado) y UNA vez con el sellado. Las familias F1 y F2 son hipotesis nuevas.
- Dia valido de una serie: sus 24 horas tienen `cobertura` = 1 en velas_1h. Los demas dias no cuentan (ni como cero).
- Volumen total del dia = suma de `volumen_usd` de velas_1h. Delta de la hora = `compra_usd` - `venta_usd` (nulo si lo es).
  Comprobacion de cordura (no hipotesis): volumen de velas frente a la suma de `usd` del histograma por tipo.
- Dos formas de contar, siempre por separado: `ejecucion` (S) y `grupo_1ms` (M). La principal para las pruebas es M
  (la del codigo); los dias sin ningun grupo en el histograma (Bybit perpetuo 2021-12-07..2022-12-20) son AUSENTES en M.

## 2. Definiciones (un evento = fila de `grandes` del tipo con usd >= umbral vigente en su hora)

- **a** fijo 1.000.000 USD. **b** fijo 500.000 USD.
- **c1** 1 % de |delta| de la hora cerrada ANTERIOR (h-1) de la misma serie. Sin delta en h-1 (nulo o cobertura < 1):
  umbral indefinido, hora AUSENTE. **c24** (variante robusta) 1 % de la mediana de |delta| de las 24 horas cerradas
  previas (hacen falta >= 12 con dato). En las dos: si el umbral es < 50.000 USD la hora es NO MEDIBLE con `grandes`
  (suelo) y se cuenta como tal, no como cero. «Absurdo»: umbral < 10.000 USD (|delta| < 1 M) o > 10.000.000 USD.
  Un dia es valido para c solo si sus 24 horas son medibles; ademas se da la frecuencia por hora medible.
- **d** umbral semanal del codigo, emulado por serie: cada lunes 00:00Z, con los 7 dias (lunes a domingo) anteriores,
  si los 7 son validos y hay volumen: el escalon k mas ALTO (k = floor(2 x log2(usd)), borde 2^(k/2) redondeado al dolar)
  tal que el volumen en ordenes de escalon >= k llega al 10 % del total (`NIVELES['grande']`). Si no hay 7 dias o no hay
  volumen, sigue el vigente; antes del primero no hay umbral (dias AUSENTES). Volumen por escalon: exacto con `grandes`
  para k >= 32 (borde 65.536); total = histograma del mismo tipo. Si el 10 % no se alcanza con k >= 32, k se estima
  con el histograma (reparto log-lineal dentro del cubo) y, como el borde queda < 50.000, el dia es NO MEDIBLE.
  Se calibra con el mismo tipo con que se cuenta (dM con grupos, dS con ejecuciones). Diferencias con produccion que
  se declaran: el codigo junta TODOS los venues del tipo (perp/spot) y aqui hay 3 bolsas; por eso tambien:
- **dg** igual que d pero juntando las bolsas disponibles del mismo mercado y simbolo cuya semana es valida (lo mas
  parecido al codigo), aplicado a cada serie.
- **e** P99,9 por NUMERO de operaciones del tipo en los 7 dias previos (D-7..D-1, los 7 validos), movil diario. Umbral
  = borde inferior del cubo del histograma que contiene el percentil (el cubo c mas bajo con n acumulado hasta c
  >= 99,9 %); eventos = operaciones de cubo >= c, del propio histograma (medible tambien bajo 50.000 USD; las
  ejecuciones de lado nulo no estan en el histograma: esas horas quedan fuera en e).
- No se mide el nivel `muy_grande` (2 %), ni ventanas de 1 s o 10 s.

## 3. Medidas descriptivas (tablas; sin p)

Por serie, definicion, tipo y por ANO (2020..2026) y por tramo:
1. Frecuencia: eventos/dia (media, P5, P95), % de dias con cero eventos, N de dias validos y N total.
2. Volumen capturado: % = suma usd de eventos / suma de volumen total (razon de sumas) y CV diario del %.
   % del |delta|: suma por horas de |compra - venta de los eventos| / suma por horas de |delta| (horas con delta).
3. Estabilidad del umbral: d y dg, semanas con cambio (%), CV del umbral semanal, salto maximo (en escalones); e, CV
   del umbral tomado cada lunes y % de dias con cambio de cubo; c, cociente P95/P5 del umbral horario. a y b no cambian:
   su deriva se ve en la frecuencia y el % de volumen por ano (cociente ano maximo / ano minimo de eventos/dia).
   Regimenes: terciles (fijados con ajuste+seleccion, por serie) de volumen diario y de precio de cierre; eventos/dia
   y % de volumen por tercil y cociente tercil alto / bajo.
4. S frente a M: cociente de eventos y de volumen M/S por definicion (a, b, d, e); Bybit perpetuo antes / durante /
   despues del tramo sin grupos (eventos S y M por dia); numero y volumen de ejecuciones de lado nulo por serie y mes.
5. c: % de horas ausentes, no medibles (< 50.000), absurdas; % de horas medibles con cero eventos; del volumen de
   eventos c1, fraccion del lado del signo del delta de SU hora y del de la hora anterior (descriptivo, contemporaneo).
   Lo mismo para a como referencia.

## 4. Familias de pruebas (Holm al 5 % por familia)

Estadisticos por serie y definicion X, tipo M, sobre los dias validos a la vez para X y para d:
 CVn = desviacion tipica / media de eventos por dia; CVp = desviacion tipica / media del % diario de volumen capturado.
Hipotesis (bilateral): mediana entre las 12 series principales de [CV(X) - CV(d)] = 0, para
X en {a, b, c1, c24, e, dg} y CV en {CVn, CVp}: 12 hipotesis por familia. Entra una serie si tiene >= 180 dias validos
conjuntos en el tramo; se publica cuantas entran (N efectivo = series y dias).
- **F1** (12 hipotesis): ajuste + seleccion (2020-01-01..2025-06-30).
- **F2** (12 hipotesis): sellado (2025-07-01..2026-11-12), mirado una vez. «La estabilidad se mantiene» si el signo
  de F2 coincide con el de F1 en las diferencias que F1 da por significativas.
Bootstrap pareado por bloques de MES natural (>= horizonte de 1 dia y >= la ventana de 7 dias), 10.000 replicas,
semilla 32052, IC 95 % por percentiles, p bilateral de `lib_medidas.p_bilateral`. Total declarado: 24 pruebas con p.
Estimaciones con IC y SIN p (no entran en Holm, se listan en HIPOTESIS.tsv como descriptivas): cociente M/S de eventos
y de volumen para a, b, d, e (mediana de series, por tramo) y concordancia de signo de c1 y a.

## 5. Criterio de decision (fijado ahora)

Una definicion es «utilizable como descriptor» si en las series principales: (i) es medible en >= 95 % de los dias
validos; (ii) < 5 % de dias con cero eventos; (iii) el % de volumen capturado por ano se mueve menos de 2x entre el
ano minimo y el maximo. Entre las utilizables, «mas estable» = menor CVp y CVn (F1, con Holm) y que F2 no lo contradiga.
Refutacion de la recomendacion: que en el sellado otra definicion tenga CVp y CVn menores con Holm < 0,05.
Todo lo que se anada despues de ver datos se marca EXPLORATORIO.

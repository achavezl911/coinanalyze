# REP-1 · «Quién empuja», otra vez sobre la cinta reparada

Escrito ANTES de mirar ninguna cifra nueva del estudio. Hasta aquí solo se ha hecho: rehacer la base con la cinta de antes y con la reparada, comprobar que con la de antes
salen las 298 filas publicadas (`scripts/repro.py`) y contar minutos (`tablas/SERIES_CAMBIADAS.tsv`).

**Lo que ya sabía al escribirlo** (no se puede desaprender): la auditoría de la cinta adelanta que E1 de ETH a 1 h pasa de 71,4 a 66,3 (n 8.756 a 4.647), E3 de ETH a 1 h de −10,1 a −6,1, y
que dos celdas cambian de clase (E1 ETH 4 h a RUIDO, E1 ETH 1 d a SIN CALIBRAR). Esas cifras no deciden nada aquí; si no salen, se dice.

**Es una repetición, no un estudio nuevo.** Hipótesis, variable, control, muestras, criterio, familias de Holm, semilla y bloques son los de `../tfluc/preregistro/` (`00-comun.md`,
`E-quien-empuja.md`, `R-robustez.md`) y los programas son los de `../tfluc/scripts/`, sin copiar ni tocar. Las expectativas selladas allí no se reescriben. No se añade ninguna hipótesis.

## Qué se repite y qué no
- **Se repite** lo que lee alguna serie que cambió: E1, E3, E4, E5 y T50-Q (Q1 a Q5); R4, que decide una clase de E3; y dos preguntas de T55 que leen el flujo de los seis mercados o la línea del
  OI: T55-Q1 y T55-Q4.
- **No se repite** lo que lee solo series idénticas minuto a minuto: E2 y R3 (rejillas de 1 segundo hechas de los ficheros mensuales, no de la cinta), E6, F3, R5, T55-Q3 y T55-Q5 (captura
  propia), F1, F2, R1 y T55-Q2 (velas y profundidad publicadas y el funding de BTC, que no cambia).
- **Zonas de liquidación (G1, T58-Q, R2):** leen el OI, que pierde 19 lecturas en el ajuste, 0 en la selección y 185 en el tramo usado. No es parte del encargo: se cuenta en cuántas horas cambia
  la zona y se dice, sin volver a medir.
- Donde cambió la cinta de los seis mercados desde 2023: casi todo es Bybit contado de BTC (31.678 minutos menos) y ETH (94.373) en 2023-02..10, es decir, el AJUSTE. En la selección cambia un
  solo minuto (BTC). En el tramo usado, 27 minutos de BTC, unos 50 de ETH y 660 de SOL.

## Brazos
- **`nuevo` (el que decide).** La cinta reparada con las reglas de siempre y dos cambios mandados: (1) el OI se lee en la fila que CIERRA en ese instante, no en la de cinco minutos después
  (`eq.py:144`, `f.py:132`); (2) el pago de funding cuenta aunque su minuto no tenga operaciones.
- **`foto`.** Lo mismo pero con el OI leído como antes. Mide aparte el cambio (1). Solo T50-Q3 y T55-Q1.
- **`mes90` (al lado, no decide).** Lo mismo que `nuevo` y además fuera cada mes de moneda con menos del 90 % de sus minutos con los seis mercados. Por el recuento, son BTC 2023-05, 06 y 07 y ETH
  2023-03 a 09.
- **`antes`.** Solo para probar la maquinaria.

**Por qué decide `nuevo` y no `mes90`.** «Un periodo con menos del 90 % de sus minutos se queda fuera» ya lo cumplen las reglas del estudio en el periodo que se mide: la vela pide el 95 % de sus
minutos y la hora del indicador, 54 de 60. El operador manda también que no se cambie ninguna otra regla, y quitar meses enteros lo sería. Pero lo que queda de un mes a medias son sus minutos
tranquilos, así que la lectura por meses se publica SIEMPRE al lado, y si una clase no es la misma en los dos brazos se dice arriba del todo.

## Reglas
- Clase: `clase_de` de `../tfluc/scripts/hipotesis.py`, con sus bajas ya escritas. Holm por familia y tramo, con las 18, 18, 3, 3, 6 y 6 celdas de siempre. En T55-Q el Holm usa las cinco preguntas:
  las tres que no se repiten entran con su p publicada.
- Las bajas que se fundan en una prueba repetida (R4) se vuelven a mirar: si R4 dejara de tumbar «vela grande», se dice; la regla de R4 es la suya: tiene que pasar Holm en ajuste y selección.
- **Congelado** (`../tfluc/preregistro/CONGELADO.tsv`): sale toda celda de estas familias que deje de ser DESCRIPTOR en `nuevo`. Entra la que pase a serlo, solo si el programa registrado para la
  lectura ya la calcula. El signo no se cambia: si saliera el contrario en ajuste y selección, la celda sale.
- **Tramo ya usado:** se corre una vez, DESPUÉS de escribir el congelado nuevo y solo para lo que siga en él. No decide.
- Nada posterior al 2026-11-13T00:00Z se abre: la base queda vacía desde ahí.
- Un minuto sin dato es «sin dato», nunca 0. Cada cifra dice cuántas velas, horas o casos se quedaron fuera (`tablas/FUERA.tsv`).
- Lo que se repite se corre dos veces enteras, desde la cinta: los mismos bytes. Cinco cifras se vuelven a contar con un programa que no comparte nada con el estudio (`scripts/contra.py`): E1 ETH 1 h
  ajuste, E1 BTC 1 h ajuste, E4 BTC ajuste, T50-Q3 ajuste (las cuatro proporciones) y las horas con dato de E5 ETH ajuste. Tolerancia: 0,05 puntos o el 0,1 %.
- Mirar adelante: basura en todo lo que hay desde T, 20 T al azar por familia, y los avisos hasta T salen iguales.

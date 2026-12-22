# Lo congelado y como se confirma (se registra antes de mirar el tramo usado con F2 y F3)

De todo lo medido en ajuste y seleccion solo pasan Holm con el mismo signo en los dos tramos tres descriptores utiles. Ninguno es una ventaja: ninguno dice hacia donde va el precio.
Se congelan tal cual estan en `scripts/`, sin tocar un solo numero.

- F1 (perpetuo y spot) El umbral de «orden grande» diario de 7 dias (V3) acierta el 10 % del volumen mejor que el semanal de produccion (V1). Medida: D1, efecto en L, debe ser < 0.
  Su tramo usado ya se miro en D.
- F2 (perpetuo y spot) Tras un punto (compra o venta pasiva grande) las 4 h siguientes se mueven mas que a la misma hora de un dia cualquiera. Medida: A4m, debe ser > 0. Aviso: contra un flujo igual de
  grande que SI movio el precio la diferencia no pasa Holm (A3). Es «hay mucho volumen», no «hay ballena».
- F3 El micro rango confirmado (24 h) dura mas que una banda cualquiera del mismo ancho. Medida: B9, debe ser > 0. Aviso: puede ser solo que la calma dura.

## Tramo ya usado (2025-07-01..2026-11-12): una sola vez
F2 (2) y F3 (1), Holm de 3. Se rotula «tramo ya usado». No decide nada y no se retoca nada despues.

## Confirmacion con datos FUTUROS (desde 2026-12-23T00:00Z): protocolo cerrado
- Un solo vistazo por medida, con el tramo cerrado en una fecha dicha aqui (potencia del 80 % con el efecto de seleccion y su error, a 5 % bilateral):
  F1 hasta 2027-03-31; F2 hasta 2027-08-31; F3 hasta 2028-06-30. Antes de esa fecha `confirma.py` se niega a dar cifras; con datos de mas, los ignora.
- Datos: la misma cinta publica por minuto de las tres bolsas, con la rejilla de `rejilla.py` (TBAL_FIN = dia siguiente a la fecha). Cobertura minima: 95 % de los minutos.
- Se confirma si el signo es el dicho y la p de Holm (5 contrastes: F1 x 2, F2 x 2, F3) es < 0,05. Si no, se retira la frase de la pantalla. No hay segunda oportunidad ni otro umbral.
- Lo que salio RUIDO no se vuelve a mirar en futuro.

## Vuelto a congelar
- 2026-12-22T18:25Z, antes de que empiecen los datos de confirmacion: las lecturas de OI <= 0 (fallo de la fuente) dejan de entrar en la rejilla y `hipotesis.py` ya puede escribir CANDIDATA; F1, F2 y F3 no usan el OI (comprobado: corren sin abrir esa columna y dan las cifras publicadas), y no cambia ninguna definicion, umbral, fecha ni regla de este protocolo.

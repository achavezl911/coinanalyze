# T53-C · lo que salió después de la auditoría (colas-2)

Regla: el apéndice de PREREGISTRO.md. Programas: `colas_congela.py --tablas` (la tabla, CELDAS.tsv, CUANTILES.tsv), `cuenta_aparte.py
--contra` (TRES_TABLAS.tsv, RITMO.tsv, CUENTA_APARTE_CONTRA.tsv; no importa nada de app/ ni de scripts/) y `extras.py` (EXTRAS.tsv).
**Donde lo de T53-B, más abajo, diga otra cosa, vale esto.** Los recorridos y sus cuantiles de /api/colas son los mismos que en colas-1.

## De 36 probabilidades MEDIDO quedan 23
| motivo | cuáles (moneda, plazo, grupo dicho, X) |
|---|---|
| depende de la semilla (3) | BTC 1 h 40-60 1 %; ETH 4 h 0-5 5 % y 10 % |
| su grupo entero depende de la semilla (3) | BTC 1 día 80-100 0,5 %; ETH 1 día 80-100 2 %; SOL 4 h 20-40 2 % |
| no cuadra con los pesos de har-1 (2) | BTC 4 h 20-40 3 %; ETH 4 h 15-20 3 % |
| su grupo entero no cuadra con har-1 (3) | BTC 4 h 80-100 1 %; SOL 1 h 40-60 1 %; SOL 4 h 60-80 2 % |
| dicho por debajo de 5 y margen de más de la mitad (2) | ETH 4 h 0-5 3 %; ETH 1 día 0-5 10 % |

La auditoría esperaba unas 30: contó las 2 de la semilla y las 4 de los pesos, que salen todas. Las otras 7: 2 por el margen de las
probabilidades bajas y 5 porque aquí las 20 semillas se piden también al grupo entero, y con los pesos de har-1. Ninguna ha ganado la etiqueta.
Del movimiento máximo quedan 12 cuantiles de 45. En contra, 539 de 2.880 (moneda, pregunta, lado, tercil, edad, cuantil y grupo de hora).

## Las tres tablas de la auditoría, contadas aparte
Lo más que se pasa un p95 MEDIDO, de cada 100, con cualquiera de las dos σ y en cualquiera de los dos tramos:

| | peor hora de entrada | ritmo < 0,5 | 0,5 a 2 | 2 a 4 | > 4 |
|---|---|---|---|---|---|
| en contra, cumple hoy (1, 4, 12, 24, 72 h) | 7,8 | 5,9 | 6,5 | 23,2 | 55,0 |
| en contra, entro ahora | 8,0 | 6,1 | 6,1 | 14,2 | 29,9 |
| movimiento máximo (5 min a 1 día) | 7,5 | 2,8 | 5,2 | 13,9 | 28,6 |

**Por encima del doble no aguanta ningún plazo, tampoco 12, 24 y 72 h ni el día:** el aviso de que hoy se mueve más de lo previsto vale para
todos, y con él no hay ningún MEDIDO. Es lo que pedía el apéndice si la medida lo decía.
Hora y tercil a la vez, con entre 70 y 180 casos por cruce: 192 de 6.344 pasan de 8 (3 de cada 100), menos de lo que daría el azar con un 5 exacto.

## Por debajo de la mitad, la tabla dice de más
Probabilidades MEDIDO a 1 h en selección (RITMO.tsv), dicho y visto según lo que se han movido las 3 horas anteriores entre lo previsto:

| | < 0,5 | 0,5 a 2 | 2 a 4 | > 4 |
|---|---|---|---|---|
| BTC | 30,9 y 17,7 | 30,6 y 29,3 | 30,4 y 50,8 | 31,1 y 71,2 |
| ETH | 17,5 y 8,9 | 17,5 y 17,3 | 17,3 y 31,2 | 17,5 y 49,3 |
| SOL | 17,6 y 6,3 | 17,5 y 16,3 | 17,7 y 36,5 | 17,6 y 57,5 |

Por debajo de la mitad (entre el 21 y el 24 % de las horas) el error es de 9 a 13 puntos, siempre hacia decir de más. La entrega lo dejaba con
MEDIDO; desde la auditoría de T53-C es SIN CALIBRAR, con lo que se vio así, a 1 h, 4 h y el día, y en contra a 1, 4, 12 y 24 h (y a 72 h si se entra
ahora). A los demás plazos solo llevan MEDIDO un p95 o un p99.

## Cuántas pueden estar mal
1 de las 23 de probabilidad, 1 de las 12 del movimiento máximo y 2 de las 539 en contra pueden tener un error verdadero de más de 5 puntos.

---

# T53-B · lo que salió, con la regla de PREREGISTRO.md

Todo sale de tres programas: `scripts/colas_congela.py --tablas` (la tabla, CELDAS.tsv y CUANTILES.tsv), `extras.py` (EXTRAS.tsv) y
`cuenta_aparte.py` (CUENTA_APARTE.tsv). La σ paso a paso es la de M1: mismo QLIKE en los nueve tramos de M1_REPARADA.tsv, con los
mismos días, a menos de 1e-10.

## Las etiquetas: la mayoría, SIN CALIBRAR
| | con casos | MEDIDO | se aparta | ancho | usado lo contradice | pocos casos | su celda no |
|---|---|---|---|---|---|---|---|
| celdas (moneda × plazo × grupo) | 72 | 36 | 11 | 11 | 14 | 0 | |
| X dentro de su celda, que es lo que se sirve | 280 | **36** | 102 | 44 | 21 | 67 | 10 |

De las respuestas que se habrían dado (cada ventana por cada X), llevan MEDIDO: BTC 17, 18 y 21 % a 1 h, 4 h y 1 día en selección; ETH
2, 40 y 22 %; SOL 8, 19 y 48 %.

**La celda sola engañaba.** 52 de los 152 X que caen en una celda MEDIDO se apartan de lo dicho más de lo que explica el azar: los X
pequeños pasan más de lo dicho, los grandes menos, y juntos se compensan. El peor: SOL a 1 h entre 60 y 80, celda MEDIDO; con X = 2 %
dijo 67,7 y pasó 29,9 (n 87). El modelo exagera los extremos: cuando la σ es muy alta para un X grande, dice de más.

Las dos celdas de la auditoría, con la σ de har-1:

| | X | dicho | visto | IC de la diferencia | n | etiqueta |
|---|---|---|---|---|---|---|
| SOL a 1 h, 10-15 | 1 % | 12,7 | 19,0 | [+2,2, +10,9] | 548 | SIN CALIBRAR |
| ETH a 1 día, 10-15 | 5 % | 12,3 | 21,2 | [+0,7, +17,9] | 85 | SIN CALIBRAR |

La celda entera de SOL a 1 h entre 10 y 15 sí cumple (12,3 y 11,3): sin mirar X por X, la regla le habría dado la etiqueta.

**Azar.** 72 celdas y 213 X con intervalo en selección. Si todas acertaran, 1 de cada 20 perdería la etiqueta en cada mirada: unas 4
celdas y 11 X en selección, y otras tantas en «usado». Se apartan 11 y 102: no es azar. Al revés, una MEDIDO puede esconder un error: la
del medio detecta 8 de cada 10 veces uno de 4,7 puntos, y la peor uno de 7,0. 13 de los 102 X que se apartan lo hacen en menos de un
punto (el 10 % en una hora: dice 0,1 y pasa 0,0).

**Cuantiles** (495): 184 MEDIDO, 124 se apartan, 72 anchos, 61 los contradice «usado» y 54 no tienen cola en el ajuste. A 72 h el p99 en
contra no llega nunca a 5 casos sueltos.

## Frente a la frecuencia pasada
Brier con el X de tdisc, panel menos frecuencia pasada: mejor en las nueve celdas de selección y en las nueve de «usado». El intervalo
deja fuera el 0 en 17 de 18; falta ETH a 1 día en selección, [-0,017, +0,002].

## Los pesos fijos de har-1 en vez de los de cada mes
En puntos de probabilidad, el X que más se mueve de media y el caso que más:

| | selección, media | selección, peor caso | usado, media | usado, peor caso |
|---|---|---|---|---|
| BTC | 0,5 | 3,4 | 0,2 | 1,6 |
| ETH | 0,1 | 1,6 | 0,1 | 1,2 |
| SOL | 1,2 | 6,4 | 0,7 | 4,2 |

La σ de SOL con har-1 es, en mediana, un 1,7 % más baja que la paso a paso en selección y un 1,1 % en «usado». Con esos pesos, 4 de los 36 X
MEDIDO no lo serían y 9 SIN CALIBRAR sí: no se han cambiado, porque har-1 ya había visto esos días.

## El perfil horario en producción
Sale de `ohlcv` a 5 min, que producción guarda HTF_DATA_RETENTION_DAYS (400 en `.env.example`, 1.500 por defecto) y tiene desde el
2026-07-23: hoy, 153 días. Hacen falta 90, así que no hay que congelarlo. Lo comprobado aquí es la nota del operador
(`retencion-20261219.md`), no la base de producción. Es la misma cuenta que se midió: una prueba compara las dos sobre las mismas velas.

## Lo que no decide
- **Empezar las 4 h a otra hora** cambia visto − dicho, con X = 2 %, en 1,1 puntos como mucho. En «usado» dice de más, entre 0,6 y 2,0
  puntos, en las tres monedas y a todas las horas.
- **Bloques de meses:** de los 36 X MEDIDO, 23 lo seguirían siendo y 13 no; otros 5 lo serían.
- **Los límites de los terciles caducan.** El tercil coincide con el de unos límites al día en el 91-96 % de los días los tres primeros
  meses, el 81-90 % los tres siguientes y el 68-80 % después. Estos acaban el 2026-11-12: conviene rehacerlos antes de mayo de 2027.
- **En contra, el tercil del día en que se pregunta y no el de la entrada.** A 72 h importa mucho: el p95 de un largo de BTC en día tranquilo es
  5,7 % y no 9,2 %; en día movido, 11,9 % y no 11,1 %. A 1 h son iguales.

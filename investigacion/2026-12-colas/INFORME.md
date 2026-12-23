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

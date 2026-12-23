# T53-B · el panel de colas: qué se mide y con qué regla, escrito antes de la primera cifra

Escrito el 2026-12-23, antes de correr nada con la σ de har-1. No es una copia de tdisc (commit 16157670): sus cuantiles son
movimientos divididos por SU σ, y producción pronostica con har-1. Dividir por una y multiplicar por otra da otra cola, así que se
mide todo otra vez con la σ que se va a servir. Lo que ya se sabía al escribir esto, porque está publicado: las tablas `T53_*.tsv` y
`CONFIRMA_usado_sesgo.tsv` de tdisc y su auditoría (a 1 h SOL dice 10,9 y pasa 18,8, n 948; a 1 día ETH dice 10,8 y pasa 19,6, n 112).

## Datos
Velas de 1 min del perpetuo de Binance, cinta v2 reparada, con la lectura de `scripts/toques_tabla.py` (la misma que har-1): hasta el
2026-11-12. BTC, ETH y SOL. Una ventana con un minuto sin precio queda fuera, y contada.

| tramo | desde | hasta | para qué |
|---|---|---|---|
| ajuste | 2020-01-01 | 2023-12-31 | de aquí salen los cuantiles y las tablas que se sirven; no da etiquetas |
| selección | 2024-01-01 | 2025-06-30 | decide las etiquetas, con los cuantiles del ajuste congelados |
| usado | 2025-07-01 | 2026-11-12 | solo puede QUITAR una etiqueta |

**«Usado» no es un tramo limpio: tdisc ya lo miró una vez** (`CONFIRMA_usado.tsv`, 2026-12-22, hasta el 2026-12-15). Lo que salga
bien ahí no prueba nada, y por eso nunca da una etiqueta. Un caso cuyo plazo cruza el final de un tramo no es de ninguno.

## σ
- La del día UTC d: M1 paso a paso. Regresión del log de la varianza sobre [1, ayer, media de 7, media de 30], reajustada cada mes con
  los días anteriores de 288 retornos y 30 días completos detrás (365 filas como poco), y servida con la regla de días cortos que rige
  en `app/volatilidad.py` (REGLA). Ningún día se juzga con pesos que lo vieron.
- 1 h y 4 h: σ del día × raíz(horas / 24) × raíz(perfil). Perfil de una hora: varianza media de esa hora UTC en su clase de día
  (laborable, o sábado y domingo) en los 90 días anteriores, entre la media de todas las horas de esos 90 días. Solo horas con sus 12
  retornos; con menos de 45 horas laborables o 18 de fin de semana en una celda no hay perfil, y el caso queda fuera. A 4 h, la media
  de las horas que cubre. 5 y 15 minutos: el perfil de su hora.
- 1 día: σ del día UTC, con entrada a las 00:00Z.

## Probabilidad
Suceso: el máximo o el mínimo del plazo se alejan X o más de la apertura, hacia cualquier lado (llegar justo cuenta). Rejillas que no
se pisan: cada hora, cada 4 horas y cada día desde las 00:00Z. Los seis X que se sirven valen para los tres plazos: 0,5, 1, 2, 3, 5 y
10 %. El X que decidía en tdisc: 1 % a 1 h, 2 % a 4 h, 5 % a 1 día; con él se publica el Brier.
Modelo, uno por plazo y ya elegido por tdisc: la parte de los recorridos del ajuste, divididos por su σ, que pasa de X / σ de hoy. Se
publica al lado el Brier de la frecuencia pasada (`base`) y de la frecuencia del tercil, sin que decidan nada.

## La regla de la etiqueta
Celda: moneda × plazo × grupo de probabilidad dicha ([0, 5), [5, 10), [10, 15), [15, 20), [20, 40), [40, 60), [60, 80) y [80, 100]):
72. Caso: una ventana y un X cuya probabilidad dicha cae en el grupo.
«MEDIDO» solo si se cumplen las tres:
1. en selección, el intervalo del 95 % de (visto − dicho) contiene el 0. Se remuestrean SEMANAS enteras (de lunes a domingo, 10.000
   veces, semilla 32053), con todas las del tramo, también las que no tienen casos;
2. la mitad de su ancho es menor de 5 puntos;
3. «usado» no la contradice: el mismo intervalo allí no deja fuera el 0.
Hacen falta 30 ventanas y 10 semanas con casos en selección; en «usado», con menos no hay contradicción posible, y se dice.
Lo demás, «SIN CALIBRAR», con lo dicho, lo visto y n.

**Una celda no puede regalar su etiqueta.** En [0, 5) entran a la vez el 2 % de un día normal y el 10 %, que casi nunca pasa: miles de
casos fáciles esconderían un fallo en el difícil. Por eso, además, cada X se mira solo dentro de su celda con la misma regla, y la
etiqueta que se sirve para ese X es MEDIDO solo si la celda entera y ese X la cumplen. Esto solo quita. Lo dicho, lo visto y n que se
sirven son los de ese X.

Multiplicidad: con un intervalo del 95 %, 1 de cada 20 celdas que aciertan se queda sin etiqueta por azar en cada mirada (selección y
usado). Se publica cuántas celdas hay con casos y cuántas caerían así. El azar del otro lado, una celda que se equivoca y pasa, lo
limita la condición 2: se publica el error que cada una detectaría 8 de cada 10 veces.

## Movimiento máximo en 5, 15, 60, 240 y 1.440 minutos
Rejilla propia de cada plazo, sin pisarse. p50, p95 y p99 del ajuste en σ, por la σ de hoy. Son los mismos recorridos de la
probabilidad: las dos cifras no pueden contradecirse. Etiqueta de cada cuantil: la parte de los casos de selección que lo pasa, contra
lo que dice (50, 5 y 1 %), con las tres condiciones de arriba y la 2 más estrecha: media anchura menor de 5 puntos Y menor que lo dicho.
Y el ajuste tiene que tener al menos 5 casos sueltos por encima del cuantil.

## Recorrido en contra, por edad
Entradas simuladas a las 00, 04, 08, 12, 16 y 20 UTC, largo y corto; lo peor que se ha ido en contra al cumplir 1, 4, 12, 24 y 72 h, en
σ del día. **La σ y el tercil son los del día en que se cumple la edad, no los de la entrada**: es lo que se sabe al preguntar («hoy
está movido y llevo 24 horas dentro»). tdisc usó los de la entrada; se publica cuánto cambia.
Tercil: la σ del día contra los terciles de las de los 365 días anteriores (180 como poco).
p50, p80, p95 y p99 por moneda, lado, tercil y edad. Etiqueta de cada uno, la misma regla que el movimiento máximo. n efectivo: las
entradas que no se pisan. El p20 se mide solo para la etiqueta de una parte entre 50 y 80 de cada 100.

## Lo que además se publica, sin que decida
- Cuánto se mueve cada probabilidad con los pesos fijos de har-1 en vez de los de cada mes, y cuántas etiquetas cambiarían. No da ni
  quita: har-1 vio los tres tramos.
- Lo mismo con bloques de meses en vez de semanas: los errores de la σ duran más de una semana (scripts/toques_tabla.py, EXTRA).
- 4 h empezando a otras horas (1, 2 y 3 horas después de las de la rejilla), porque quien pregunta lo hace a cualquier hora.
- Lo que tardan en caducar unos límites de tercil congelados.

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

# Apéndice T53-C · qué cambia y por qué, escrito antes de volver a medir

Escrito el 2026-12-23, después de leer la auditoría de T53-B y antes de correr nada nuevo. **Los dos tramos ya se han mirado una vez
más**: la auditoría contó sobre selección y sobre «usado» para encontrar lo que sigue, y las reglas de aquí salen de lo que vio. Una
etiqueta que quede después de esto no es una prueba en datos limpios; por eso todo lo nuevo solo puede quitar etiquetas o partir una en
varias, nunca aflojar una condición. La única confirmación limpia será la de los días posteriores al 2026-11-12, en vivo.

Lo que la auditoría vio: (a) a 1 y 4 h, entrando de 13 a 15Z se pasa del p95 MEDIDO en contra entre 8 y 19 de cada 100 veces, porque se
midió con seis horas de entrada y sin perfil horario; (b) leído como «entro hoy», el p95 a 24 y 72 h se queda corto; (c) si las 3 últimas
horas se han movido más del doble de lo previsto, pasa mucho más de lo dicho (BTC 1 h: 31 dicho, 51 a 71 visto); (d) dos etiquetas de
ETH a 4 h dependen de la semilla y cuatro de los pesos.

## 1. En contra: entradas a todas las horas, y a 1 y 4 h con el perfil
- Una entrada cada hora en punto, a las cinco edades. A 1 y 4 h, la σ de las horas que cubre: σ del día × raíz(horas/24 × perfil medio
  de esas horas), el mismo `factor` de /api/colas. A 12, 24 y 72 h, la σ del día como hasta ahora.
- La etiqueta es por moneda, lado, tercil, edad, cuantil **y grupo de hora de entrada**: 00-07, 08-12, 13-15 y 16-23Z. Los cuantiles son
  los mismos para los cuatro grupos; lo que cambia es si en ese grupo se cumplen.
- **Tope de 8.** Un p95 dice 5 de cada 100. Se quita (motivo «ocho») si, entre los que llevan MEDIDO, en alguna hora de entrada (las 24, una
  a una; por moneda, lado, edad y pregunta, juntando terciles) se pasa más de 8 de cada 100, en selección o en «usado», con cualquiera de
  las dos σ del punto 4. Se quita al grupo de horas entero. Lo mismo con el p95 del movimiento máximo, por moneda y plazo; ahí la
  etiqueta es una sola y se va entera. A 4 h se mira con entradas a todas las horas, aunque la tabla siga saliendo de su rejilla.
  Con unos 550 casos por hora, a una que acertase de verdad le tocaría salir por azar 3 veces de cada 1.000.

## 2. Dos preguntas, dos medidas
- «cumple»: la entrada cumple hoy h horas. σ, perfil y tercil, los del día en que se cumple.
- «entro»: la entrada se abre hoy. σ, perfil y tercil, los del día de la entrada. Cuantiles y etiquetas propios, con la misma regla.

## 3. Lo que se ha movido hoy
- Cociente = varianza de las 3 últimas horas cerradas (retornos de 5 min, como la σ) / la prevista para esas 3 horas con la σ y el perfil
  del día en que se pregunta. Cuatro grupos: menos de 0,5; de 0,5 a 2, los dos incluidos; más de 2 y hasta 4; más de 4.
- Por encima de 2, las respuestas a menos de 12 h (5, 15, 60 y 240 minutos; 1 y 4 h en contra) son SIN CALIBRAR, y se publica lo que se vio
  en selección en ese grupo. En 2 justo no cambia nada.
- A 12, 24 y 72 h y en el día UTC la decisión no lo pide. Se mide: si algún p95 MEDIDO de ese plazo pasa más de 8 de cada 100 en un grupo
  por encima de 2, el aviso vale también para ese plazo entero (todas las monedas y lados, y las probabilidades si es el día). En el día UTC,
  un caso por cada hora en que se puede preguntar. Por debajo de 2, un p95 que pase de 8 pierde la etiqueta («ocho»).

## 4. Semillas y pesos
MEDIDO solo si las tres condiciones de la regla se cumplen con cada una de 20 semillas (32053 a 32072) y con las dos σ: la reajustada mes a
mes y la de har-1, que es la que se sirve (con su propio tercil). Motivos nuevos: «semilla» y «pesos». La tabla de movimientos sale
siempre de la reajustada mes a mes. Se publican las que se van de las 36.

## 5. Lo que quiere decir MEDIDO
- Con lo dicho por debajo de 5 de cada 100 (el primer grupo de probabilidad, y el p99), la mitad del intervalo tiene que ser además menor
  que la mitad de lo dicho. Si no, «ancho».
- Cuántas pueden estar mal: error verdadero de cada etiqueta ~ normal de media 0 y una desviación ajustada por máxima verosimilitud a todas
  las celdas con intervalo de su clase (probabilidad, movimiento, en contra); lo visto, ese error más el azar de su intervalo. Se suma,
  entre las MEDIDO, la probabilidad de que el error verdadero pase de 5 puntos, y se sirve redondeado hacia arriba, 1 como poco.

## Lo que decide si esto vale
Un recuento que no importa nada de app/ ni de scripts/: ningún p95 MEDIDO pasa más de 8 de cada 100 en ninguna hora de entrada ni en
ninguno de los cuatro grupos de lo que se ha movido hoy en los que se sirve como MEDIDO. Se publica también lo que pasa por debajo de
0,5: ahí la tabla dice de más, y la decisión del operador es no cambiar nada.

## Añadido después de la primera medida (solo quita)
El tope de 8 miraba cada hora juntando los tres terciles. La primera medida dejó con MEDIDO algún p95 que, él solo, se había pasado hasta
8,5 de cada 100 veces en un tramo. Desde ahora el tope vale también para cada etiqueta por separado: moneda, lado, tercil, edad, pregunta y
grupo de hora (o moneda y plazo), en cualquiera de los dos tramos y con cualquiera de las dos σ.

## Añadido después de la auditoría de T53-C (solo quita)
Escrito el 2026-12-23, después de mirar otra vez los dos tramos. Con las 3 últimas horas a menos de la mitad de lo previsto, las etiquetas MEDIDO
decían de más por más de 5 puntos: a 1 h, 31 dicho y 18 visto en BTC; en contra a 4 h, el p80 dice 20 y se pasa 3. Desde ahora, en ese grupo son SIN
CALIBRAR, con el aviso de que hoy se mueve menos de lo previsto y lo que se vio en selección, los plazos en los que alguna etiqueta MEDIDO se
aparta más de 5 puntos: 60, 240 y 1.440 minutos; «cumple» a 1, 4, 12 y 24 h; «entro» a todas. En la mitad justa no cambia nada.

El tope de 8 de cada etiqueta por separado, añadido arriba, no solo quitaba: se miraba antes que el de las horas y, quitada una que se pasaba, su hora
bajaba de 8 y otras tres se quedaban con MEDIDO (BTC «cumple» largo movido 24 h y ETH «cumple» corto tranquilo 72 h, de 16 a 23Z; ETH «entro» largo
movido 24 h, de 13 a 15Z). Ahora se mira después, y el de las horas otra vez detrás: de 542 en contra quedan 539.

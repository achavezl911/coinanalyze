# Lo congelado de TDIS y como se confirma

Escrito despues de `ajuste` y `seleccion` y ANTES de mirar el tramo ya usado. Nada salio CANDIDATA: no hay ninguna entrada que congelar para operar.
Se congelan los DESCRIPTORES que el diseno ensena en pantalla y una regla sin calibrar que solo necesita mas casos.

| hipotesis | que dice | signo | fecha de lectura |
|---|---|---|---|
| cola_1h, cola_4h, cola_1d | la probabilidad de moverse mas de 1 %, 2 % y 5 %, hecha con la volatilidad prevista, falla menos (Brier) que la frecuencia pasada | - | 2027-07-01 |
| Q1b_mas_alla | si salta un stop con mucha negociacion pegada por dentro, el precio sigue menos en la hora siguiente | - | 2028-01-01 |
| Q2a_cascada_SOL-BTC | a igual distancia en sigmas, a SOL le tocan el stop en cascada menos veces que a BTC | - | 2028-01-01 |
| Q4a_24h | ir dos sigmas en contra en 24 h es mas raro en mercado movido que en tranquilo | - | 2028-01-01 |
| Q3_contradicciones | los avisos de lado contrario coinciden en 60 min mas que por azar | + | 2028-01-01 |
| carry_7d_neto | contado + corto tras un funding de 3 dias >= 0,02 % por 8 h gana a 7 dias, con todos los costes | + | cuando tenga 30 casos que no se pisen |

Modelo de colas: se congela el de mejor Brier medio en ajuste (T53.md). En los dos plazos con perfil horario, 1 h y 4 h, `sigma_hora` hace 0,1560 de media y `sigma` 0,1575 (a 1 h solo, 0,1531 y 0,1530: empate)
A 1 d solo hay `sigma`. Las frecuencias son las del ajuste entero, sin reajustar.

Todo lo demas esta fijo en `scripts/confirma.py`: reglas, estratos, bloques de mes, 10.000 replicas, semilla 32052, Holm al 5 % entre las hipotesis que se leen
juntas, n efectivo minimo 30. Datos desde 2026-12-23T00:00Z. Una sola lectura por fecha; antes de la fecha el guion se niega. El carry se mira cada 1 de enero y 1 de
julio desde 2028 solo por el NUMERO de casos: hasta 30 no se ensena la cifra.

Ademas, sin contraste: avisos por semana y moneda de cada clase de T52 que quedo; la que pase de 10 se apaga.

Que se hace con el resultado: SE MANTIENE = el texto de pantalla se queda. Cualquier otra cosa = ese texto se quita o se rotula «no se ha mantenido». Ninguna lectura
convierte esto en una senal de entrada. Un tercil de las colas se ensena sin rotulo de duda solo si el IC de visto - dicho contiene el 0 en la ultima lectura.

El tramo ya usado (2025-07-01..2026-12-15) se mira UNA vez con `confirma.py usado`. Otros estudios ya lo gastaron: sirve de aviso, no de prueba.

GET `/api/estructura/cerrada` en `app/api.py:4463` y `app/estructura_cerrada.py:20-67`. Por marco devuelve velas cerradas, edad y regla sin calibrar, con `no-store`.
(a) A las 10:14:59 el último cierre es 10:00 (899 s). A las 10:15:00 entra el de 10:15 (0 s). Si falta cualquiera de las 3 velas de 5 min, sigue en 10:00 (900 s).
(b) En 4 h, n=3 devuelve las aperturas de 20:00, 00:00 y 04:00 UTC. Excluye la de 08:00 en curso. (c) Edad de 8 100 s, símbolo desconocido 404 y n=0 o 21 devuelven 422.
(d) P16 en `origin/main@ced235d` dio 5 fallos y en rama 5 aciertos, más 194 de regresión. `ruff check .` limpio, 160 ficheros regenerados, `--comprueba` rc=0 y K31 RELOJ en `harness/checks/K31-disposiciones.tsv:61`.
S2 en `app/scalp_logic.py` · `/api/structure` sí puede incluir los 15 min en curso al agrupar por apertura (1065-1072). `/api/structure-detail` excluye el intervalo abierto y exige la última vela de origen al final (2445-2447, 1283-1299).

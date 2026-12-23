# Contexto: correlaciones y hora del día (T56-B)

Qué sostiene `/api/correlacion` y `/api/estacional`. Lo hace todo `scripts/contexto_congela.py`, con los criterios E1-E3 y F1-F4 escritos en
su cabecera antes de mirar; las tablas de aquí salen con `--tablas investigacion/2026-12-contexto` y lo que la app lee está en
`config/contexto/`. Cinta: velas de 1 min del perpetuo de Binance, 2020-01-01 a 2026-11-12 (SOL, desde 2020-09). Muestra reservada: ni se abre.

| Pregunta | Tabla | Lo que sale | Qué se hace con ello |
|---|---|---|---|
| ¿Laborables y fin de semana aparte? | `e1_partir.tsv` | la ganancia de partirlos, por encima de 0 en los 6 casos y en todos los años | van aparte |
| ¿Aguanta un perfil congelado en 2025? | `e2_envejece.tsv` | en agosto-noviembre de 2026, 173 de 288 horas fuera de su intervalo del 95 % (BTC, 34 y 35 de 48) | se calcula en vivo |
| ¿Con cuántos días? | `e2_error.tsv` | 90 y 180 días, lo mismo; 365, peor en BTC | 180: el fin de semana pasa de 30 días |
| ¿Con qué se compara la hora en curso? | `e3_ahora.tsv` | con los días de su tipo de los 30 anteriores, en los 6 casos | así va `ahora` |
| ¿Cuánto se aparta la semana siguiente de la media de 30 días? | `f1_distancia.tsv` | 0,029 BTC-ETH, 0,053 BTC-SOL, 0,052 ETH-SOL | va al lado de la media |
| ¿Un día a medias cae más en los extremos? | `f2_a_medias.tsv` | con 60 tramos, 31-36 de cada 100; entero, 23-25; lo esperado, 20 | se dice mientras el día va a medias |
| ¿Lo externo dice algo del día siguiente? | `f4_externas.tsv` | Nasdaq, S&P 500, VIX y dólar, no (el 0 cae en el intervalo del 99 %); ETH/BTC, -0,06 [-0,116, -0,009] en 2.506 días | el texto de ETH/BTC dice «casi nada» y la cifra, no «nada» |

Lo que NO se puede leer aquí: ninguna de estas cifras dice hacia dónde va el precio, y ninguna se buscó para eso.

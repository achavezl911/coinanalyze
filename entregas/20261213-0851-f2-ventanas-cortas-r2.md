En `tests/test_db.py:348` y `tests/test_coinalyze_rate_limit.py:186`, `pg_terminate_backend($1, 5000)` espera hasta 5 s a que termine el backend de A antes del relevo.
(a) Cada prueba pasó 20/20 sin carga y 20/20 con 8 procesos de CPU. En 349c42f con la misma carga, 0 fallos en 20 corridas de cada prueba.
(b) Los 4 ficheros completos sumaron 26 pruebas superadas y 0 saltadas. Base local desechable eliminada con `dropdb`.
(c) `ruff check .` sin incidencias y `~/venv/bin/python harness/bin/arquitectura --comprueba` con 157 ficheros coincidentes, ambos con rc=0.
Marcha atrás con `git revert` del commit de esta entrega.

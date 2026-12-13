(a) `app/orderflow_lectura.py:935,1070` usa y explica el mcm de cadencia y marco. En 3m, 3 cubos de 15 min alineados a 2000-01-01 UTC, con 5 velas y 3 puntos de 5 min cada uno. Los 6 marcos previos conservan su cubo.
(b) `app/orderflow_lectura.py:1196,1391` añade `regla_desglose` a grandes-zona. Nombra los 4 venues spot y explica la suma perp + spot por nivel y lado. Los 20 campos previos coinciden con 616fdbc en 4 respuestas.
(c) P16 en árbol aparte de 616fdbc, 2 fallos y 6 aciertos. En la rama, 8 aciertos. Batería completa solicitada, 121 superadas y 0 saltadas. Base local desechable eliminada.
(d) `ruff check .` limpio. `arquitectura` y `arquitectura --comprueba` con rc=0, 157 ficheros y 10 con referencias de línea actualizadas.
Marcha atrás con `git revert` del commit de esta entrega y redespliegue de la API.

# F2 · Ventanas cortas de órdenes grandes sobre 4fa7a3b
(a) `app/orderflow_lectura.py:1182` añade 1 y 3 min a grandes-ahora. Con órdenes a 30, 120 y 240 s, la referencia en Python y la lectura dan 1/2/3 órdenes y 2/5/9 millones USD en 1/3/5 min.
(b) `app/orderflow_lectura.py:20` añade 3m a MARCOS. Footprint y grandes-capa alinean 09:00 y 09:03 UTC. La orden de las 09:03 abre la segunda vela. En 3m y 1m suman 3 órdenes y 9 millones USD. Topes de 1.500 velas y 50.000 celdas.
(c) `app/orderflow_lectura.py:1227,1371-1380` desglosa por venue en grandes-zona. En 2 niveles y ambos lados, perp + spot conserva n y USD. Sin perp, ambos lados traen cero.
Ejemplo recortado de grandes-zona `{"nivel":"90000","compra":{"n":3,"usd":"2350000"},"perp":{"compra":{"n":1,"usd":"2000000"}},"spot":{"compra":{"n":2,"usd":"350000"}}}`
(d) P16 en árbol aparte de origin/main@4fa7a3b, 3 fallos. En la rama, 3 aciertos. Orderflow y las dos comprobaciones del repositorio suman 114 pruebas superadas, 0 saltadas. Base local desechable eliminada.
(e) `ruff check .` limpio. ARQUITECTURA/ regenerada (157 ficheros, 2 modificados) y `arquitectura --comprueba` con rc=0.
Al desplegar desde 4fa7a3b, el plan reinicia solo la API. Sin migración ni recálculo de datos.
Marcha atrás con `git revert` del commit de esta entrega y redespliegue.

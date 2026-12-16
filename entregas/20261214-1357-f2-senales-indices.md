PR 28 · sql/schema.sql:639-640 y 776 deja de crear 3 índices. Desplegar primero el PR y después el dueño ejecuta C2 en 140 (puerta 1). El esquema anterior los recrearía bloqueando escrituras.
(a) Base nueva con 31 índices signal_* de 34, lista exacta en pg_indexes. (b) Dos aplicaciones sobre el esquema anterior conservaron los 34 identificadores.
(c) C2 en prueba dio 3 filas con 0 usos y última lectura nula. Tras las 3 bajas dio 0 filas y tras reaplicar siguió en 0, con los otros 31 índices intactos.
(d) tests/test_estructura_r2_esquema_postgres.py:42 repone las 3 órdenes. Comparación idéntica con b460c4c y 1 salto en clon de profundidad 1.
(e) P16 dio 2 fallos (a y c) en ced235d y 7 pruebas pasaron en la rama. Ruff y ARQUITECTURA/ regenerada con --comprueba dieron rc 0 (158 ficheros).

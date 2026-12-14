sql/schema.sql:1376-1380 marca T14A sin cambiar el DDL de pipeline_heartbeat.release. tests/test_estructura_r2_esquema_postgres.py:42 lo excluye de MAIN_SQL.
(a) git cat-file -t b460c4c → commit en ambos. test_main_es_b460c4c en worktree R1 7d8eefd dio 1 fallo y en R2 pasó 1, sin saltos.
(b) Pasan 45/45 con base local. test_estructura_r2_esquema_postgres.py 4, test_db.py 18, test_release_latido.py 8 y test_k129_release.py 15.
(c) pytest 3368 passed, 23 failed (mismos permisos en R1), 14 skipped, 14 errors (12 por /var/tmp de solo lectura y 2 por bloqueos que pasan en serie). JS 308/308.
(d) ruff check . rc=0. ARQUITECTURA/ regenerada, --comprueba rc=0 (158 ficheros).

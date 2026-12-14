(a–b) `sql/schema.sql:1377` añade `release`, que admite NULL o texto de 1 a 64 caracteres. 2/2 en SQL_ASCII con dos aplicaciones del esquema e INSERT antiguo que deja NULL.
(c–d) `app/db.py:16,443,526,572` fija el release al importar y lo inserta o actualiza. 4/4 con cambio de enlace, ruta externa y 5 latidos nuevos o previos. Ajustada la expectativa del shard en `tests/test_db.py:302`.
(e) `app/api.py:4296,4347` expone `services[*].release` y `releases`. 1/1 con SHA y NULL. Las expectativas previas de healthz se conservan.
(f) `harness/checks/K129-release-al-dia.sh:3` ejecuta `harness/checks/K129-release.py:12,36,60`. 14/14 con dobles y ENTRY. Con el cierre real, dos parciales dieron VERDE y el cambio de ws dio ROJO.
(g) P16 dio 21 fallos en el worktree de origin/main `d6ac279` y 21 aciertos en la rama. Suite ampliada de db, healthz, ingest, orderflow y K12x con 364 aprobadas y 0 saltadas.
(g) `ruff check .` y `harness/bin/arquitectura --comprueba` dieron rc 0 tras regenerar los 158 ficheros de ARQUITECTURA/.
Sin desplegar. Al cambiar el esquema, `deploy/140/deploy-coinalyze:339` toma el camino completo, para los servicios, aplica el esquema y los arranca.
Para volver atrás, ejecutar `/usr/local/sbin/deploy-coinalyze rollback`. Conservar la columna nueva, compatible con el código anterior.

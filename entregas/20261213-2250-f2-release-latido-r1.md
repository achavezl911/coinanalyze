(a) `harness/checks/K129-release.py:66` busca `release = EXCLUDED.release` en current/app/db.py. Con SHA residual y db.py de main d6ac279 da NO MEDIDO (2). Con el de la rama y restart da ROJO (1).
(b) `app/api.py:4308` agrupa por release o sin_release y quita release de services. Con 14 servicios y 2 SHA, 2097 B en main y 2377 B en R1 (+280 B ≤ 400 B).
(c) `harness/checks/K129-release.py:101` imprime «AMBAR:» y devuelve 0 para desconocido o servicio sin unidad. NO MEDIDO conserva 2 y ROJO 1.
(d) 247/247 pasan. Se ajustan la expectativa de healthz por el agrupamiento y 5 casos AMBAR por el prefijo y el código de salida.
(e) P16 en worktree 5ab6038 dio 8 fallos y 15 aciertos. R1 dio 23/23. `ruff check .` y `harness/bin/arquitectura --comprueba` dieron rc 0 tras regenerar 158 ficheros.

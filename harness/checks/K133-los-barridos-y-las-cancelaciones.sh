#!/bin/sh
# K133 · T10 (PR 18). Solo lectura de 140.
#   (1) BARRIDOS: suma por dia de seq_tup_read (pg_stat_user_tables, acumulado) de las 5 tablas, por bin/prodsql. Cada
#       corrida guarda su lectura en harness/estado/k133-barridos.tsv; la cifra sale contra la guardada mas cercana a
#       HORAS y con 20 h o mas de separacion, escalada a HORAS. ROJO si >= 494 M/dia.
#   (2) CANCELACIONES: lineas «canceling statement due to statement timeout» del log de Postgres de 140 (bin/prod) en
#       los DIAS dias UTC completos anteriores. ROJO si algun dia tiene 2 o mas. Las de lock_timeout se dicen, no deciden.
# Sin canal, sin lectura guardada o con el log sin cubrir la ventana: NO MEDIDO, nunca VERDE.
# Primera linea: «barridos N/dia (umbral 494 M) · cancelaciones max M/dia en 7 dias». Salida 0 VERDE · 1 ROJO · 2 NO MEDIDO.
# Pruebas: K133_PRODSQL, K133_PROD (canales), K133_ESTADO (lecturas), K133_RELOJ (instante ISO), K133_REPO (arbol).
# Ayudante: harness/checks/K133-barridos.py. Pruebas: tests/test_k133_barridos.py.
HORAS=24
DIAS=7
B=/srv/coinanalyze/harness
REPO=${K133_REPO:-/srv/coinanalyze/repo}
AYUDANTE="$REPO/harness/checks/K133-barridos.py"
[ -r "$AYUDANTE" ] || { echo "NO MEDIDO: no encuentro $AYUDANTE"; exit 2; }
exec env K133_HORAS="$HORAS" K133_DIAS="$DIAS" \
  K133_PRODSQL="${K133_PRODSQL:-$B/bin/prodsql}" K133_PROD="${K133_PROD:-$B/bin/prod}" \
  K133_ESTADO="${K133_ESTADO:-$B/estado/k133-barridos.tsv}" python3 -I "$AYUDANTE"

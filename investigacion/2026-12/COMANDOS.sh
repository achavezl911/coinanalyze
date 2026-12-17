#!/bin/bash
# COMANDOS.sh · todo lo que corrio la sesion principal, en orden (2026-12-17, UTC). Los modulos de los subagentes tienen el
# suyo: m1/COMANDOS.sh, m2/COMANDOS.sh, mercados-t32/COMANDOS.sh, t26/COMANDOS.sh, t41/COMANDOS.sh.
# No esta pensado para lanzarse de un tiron (el paso 6 abre el SELLADO, que ya esta gastado): es el registro.
# En el UCS el Python del entorno se lanza con un envoltorio (bash /home/impl/scripts-t42/py.sh <guion> ...); aqui va como $PY.
set -eu
PY=/opt/investigacion/venv/bin/python
INV=/home/impl/wt-fable-investigacion/investigacion/2026-12
PRIV=/datos/investigacion/fable-1216
BV=/datos/externo/binance-vision
LOGS=/home/impl/logs/fable-inv

# 0 · arbol de trabajo propio, rama desde origin/main (ea1b036)
git -C /home/impl/repo worktree add -b impl/fable-investigacion /home/impl/wt-fable-investigacion origin/main

# 1 · exploracion de insumos y datos (solo lectura; guiones de usar y tirar, fuera del repo). Un `ls /datos/externo/*` de esta
#     fase alcanzo el nombre de /datos/externo/muestra-intacta y recibio «Permission denied»: no se leyo nada (ver INFORME).

# 2 · W1: preregistro, insumos comunes (minutos, RV diaria, HAR) y replica de nivel B de #33/#34a
mkdir -p "$PRIV/comun" "$PRIV/w1" "$LOGS"
bash "$INV/scripts/registra.sh" "$INV/preregistro/W1-reproduccion.md" W1-reproduccion principal
cd "$INV/scripts"
$PY construye_comun.py "$BV/klines" "$PRIV/comun" BTCUSDT ETHUSDT SOLUSDT 2>&1 | tee "$LOGS/construye_comun.log"

# 3 · W1 nivel A: los guiones del asistente tal cual, cambiando solo la ruta del dato (salidas en $PRIV/w1/salidas)
CORTE=/datos/corte-produccion-20261215
$PY w1_corte_a_txt.py "$CORTE" "$PRIV/w1"      # q15.sql y q5.sql rehechas en DuckDB sobre el corte -> q15.txt, q5.txt
# argumentos de w1_nivel_a.sh: guiones del asistente, directorio de salidas, directorio de trabajo (el de q15.txt y q5.txt)
bash w1_nivel_a.sh /home/impl/insumos/fable-1216/guiones-asistente "$PRIV/w1/salidas" "$PRIV/w1" > "$LOGS/w1_nivel_a.log" 2>&1
# los «118 dias», d2.sql, al.sql, produccion frente a Binance Vision y frente al corte publico
$PY w1_conciliacion.py "$CORTE" "$PRIV/w1/q15.txt" "$PRIV/comun"

# 4 · pruebas de las funciones de medida
cd "$INV" && $PY -m pytest -q -p no:cacheprovider pruebas

# 5 · W4 (T46): preregistro y corrida de DISENO (ajuste + seleccion, sin sellado)
bash scripts/registra.sh preregistro/W4-T46-colas-y-barreras.md T46 principal
mkdir -p "$PRIV/w4" "$INV/w4"
cd "$INV/scripts"
$PY w4_t46.py "$PRIV/comun" "$BV/funding" "$PRIV/w4" "$INV/w4/t46_diseno.tsv" > "$LOGS/w4_diseno.log" 2>&1

# 6 · W4 en el SELLADO de BTC/ETH/SOL: UNA vez, con el codigo ya fijado (hash anotado antes)
sha256sum t46.py w4_t46.py lib_medidas.py > "$PRIV/w4/sha_codigo_antes_del_sellado.txt"
$PY w4_t46.py "$PRIV/comun" "$BV/funding" "$PRIV/w4" "$INV/w4/t46_sellado.tsv" --sellado > "$LOGS/w4_sellado.log" 2>&1

# 7 · W6: congelado del codigo de evaluacion y PRUEBA de evalua.sh con los zip de BTC/ETH/SOL (mismo formato que la muestra)
cd "$INV"
sha256sum scripts/evalua.py scripts/t46.py scripts/lib_medidas.py > CONGELADO.sha256
bash evalua.sh "$BV" "$PRIV/w6-prueba" BTCUSDT,ETHUSDT,SOLUSDT      # corre a la primera: REFUTA
bash evalua.sh "$BV" "$PRIV/w6-prueba" BTCUSDT,ETHUSDT,SOLUSDT || true   # segunda vez: se niega («YA EVALUADO»)
bash evalua.sh /datos/copias-140 "$PRIV/w6-prueba-x" || true        # directorio sin permiso de lectura: se niega

# 8 · contraste del principal: una cifra clave por modulo de subagente, con codigo propio
cd "$INV/scripts"
$PY contraste_m1.py "$PRIV/comun"
$PY contrastes.py mercados t41 t26 m2
$PY contraste_t26_phi.py
$PY contraste_m2.py
$PY contraste_t41.py

# 9 · ensamblado de entregables agregados
cp "$PRIV/w6-prueba/manifiesto_entrada.tsv" "$INV/replica-a-ciegas/ENTRADAS.tsv"
$PY extrae_sql.py
$PY -m pip freeze > "$INV/entorno.txt"
$PY ensambla.py --hashes
cd "$INV" && $PY -m pytest -q -p no:cacheprovider pruebas
cd /home/impl/wt-fable-investigacion && /opt/investigacion/venv/bin/ruff check .

# 10 · un commit, sin empujar (el operador recoge la rama por bundle)
# git add investigacion/2026-12 && git -c user.name=implementador -c user.email=implementador@coinanalyze.local commit

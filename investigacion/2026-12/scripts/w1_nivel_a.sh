#!/bin/bash
# W1 nivel A: los guiones del asistente tal cual, cambiando SOLO la ruta de los datos, sobre nuestra copia.
# uso: bash w1_nivel_a.sh <dir de guiones del asistente> <dir sql-consulta-32> <dir privado w1>
# Cada guion deja su salida en <dir privado w1>/salidas/<guion>.txt. Tres cadenas en paralelo (3 nucleos).
set -u
G="$1"; S="$2"; W="$3"
AQUI="$(cd "$(dirname "$0")" && pwd)"
PY=/opt/investigacion/venv/bin/python
BV=/datos/externo/binance-vision
mkdir -p "$W/guiones" "$W/salidas"
for f in s5.py har.py m1.py m2.py m2b.py m2c.py m3.py mide2.py; do
  sed -e "s#/home/operador/asistente/externo/binance-vision/#$BV/#g" "$G/$f" > "$W/guiones/$f"
done
cp "$S/r1.py" "$W/guiones/r1.py"
( cd "$W/guiones" && diff <(sed -e "s#$BV/#/home/operador/asistente/externo/binance-vision/#g" s5.py) "$G/s5.py" > /dev/null && echo "sustitucion de ruta: unica diferencia" > "$W/salidas/_sed.txt" )
cd "$W/guiones"
# cadena 1: #33 y #34 (a, b, c)
(
  $PY -W ignore s5.py BTCUSDT ETHUSDT SOLUSDT > "$W/salidas/s5.txt" 2>&1
  $PY -W ignore m1.py BTCUSDT ETHUSDT SOLUSDT > "$W/salidas/m1.txt" 2>&1
  $PY -W ignore m2.py BTCUSDT ETHUSDT SOLUSDT > "$W/salidas/m2.txt" 2>&1
  $PY -W ignore m2c.py BTCUSDT ETHUSDT SOLUSDT > "$W/salidas/m2c.txt" 2>&1
  $PY -W ignore m2b.py > "$W/salidas/m2b.txt" 2>&1
  $PY -W ignore m3.py > "$W/salidas/m3.txt" 2>&1
  echo fin > "$W/salidas/_cadena1.fin"
) &
# cadena 2: #33 (har.py lee los zips por su cuenta)
( $PY -W ignore har.py > "$W/salidas/har.txt" 2>&1; echo fin > "$W/salidas/_cadena2.fin" ) &
# cadena 3: #32 y #32-R1 sobre el corte de produccion
(
  $PY "$AQUI/w1_corte_a_txt.py" /datos/corte-produccion-20261215 "$W/guiones" > "$W/salidas/corte_a_txt.txt" 2>&1
  $PY -W ignore mide2.py > "$W/salidas/mide2.txt" 2>&1
  $PY -W ignore r1.py > "$W/salidas/r1.txt" 2>&1
  echo fin > "$W/salidas/_cadena3.fin"
) &
wait
echo "nivel A terminado"

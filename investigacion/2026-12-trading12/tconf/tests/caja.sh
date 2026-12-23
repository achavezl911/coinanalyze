#!/usr/bin/env bash
# caja.sh DESTINO: copia limpia del estudio y del envoltorio, en su propio git, para que las pruebas no toquen el arbol.
set -euo pipefail
O=$(cd "$(dirname "$0")/../.." && pwd)
rm -rf "$1"
mkdir -p "$1"
cp -r "$O/tfluc" "$O/tconf" "$1/"
rm -rf "$1/tconf/lecturas" "$1/tfluc/preregistro/LEIDO.tsv"
git -C "$1" init -q
git -C "$1" add -A
git -C "$1" -c user.name=pruebas -c user.email=pruebas@localhost commit -qm caja

#!/usr/bin/env bash
# K134-control · a K134 se le planta un defecto por cada cosa que promete y se exige que lo cace, y que los casos vecinos
# no lo enciendan. NO LLEVA .sh A PROPOSITO: bin/verify globea checks/*.sh.
# Cada caso es una copia en tmp de app/, sql/ y las dos piezas de tests/ que K134 lee; el arbol no se toca. ~40 s.
# El arbol: K134_REPO, si no el repo de este fichero.
set -uo pipefail
AQUI=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd) || exit 2
ORIG=${K134_REPO:-$(cd "$AQUI/../.." && pwd)}
CHECK="$AQUI/K134-lo-ausente-no-es-cero.sh"
[ -x "$CHECK" ] || { echo "NO MEDIDO: no encuentro $CHECK"; exit 2; }
DIR=$(mktemp -d) || exit 2
trap 'rm -rf "$DIR"' EXIT
fallos=0; pasan=0

nuevo() {  # deja en $T una copia limpia del arbol
  T="$DIR/arbol"
  rm -rf "$T"; mkdir -p "$T/tests"
  cp -r "$ORIG/app" "$ORIG/sql" "$T/" && cp "$ORIG/tests/saltadas_lista.py" "$ORIG/tests/saltadas-permitidas.tsv" "$T/tests/" \
    || { echo "NO MEDIDO: no pude copiar el arbol de $ORIG"; exit 2; }
}

caso() {  # <nombre> <rc esperado> <texto obligatorio> [check]
  local out rc
  out=$(K134_REPO="$T" "${4:-$CHECK}" 2>&1); rc=$?
  if [ "$rc" = "$2" ] && printf '%s' "$out" | grep -qF -- "$3"; then
    pasan=$((pasan+1)); printf '  [ok   ] %-58s rc=%s\n' "$1" "$rc"
  else
    fallos=$((fallos+1)); printf '  [FALLA] %-58s rc=%s (esperaba %s y «%s»)\n      %s\n' "$1" "$rc" "$2" "$3" \
      "$(printf '%s' "$out" | head -2 | tr '\n' ' ' | cut -c1-200)"
  fi
}

planta() { nuevo; printf '%b' "$2" > "$T/$1"; }

nuevo;                                                              caso "el arbol tal cual" 0 "VERDE"
planta app/zz.py 'def f(x):\n    return float(x or 0)\n';           caso "x or 0" 1 "app/zz.py:2 en f: x or 0"
planta app/zz.py 'def f(d):\n    return d.get("k", 0.0)\n';         caso "get con 0" 1 "app/zz.py:2 en f: d.get('k', 0.0)"
planta app/zz.py 'Q = """SELECT\n  coalesce(sum(x),\n 0) FROM t"""\n'; caso "COALESCE en una cadena" 1 "app/zz.py:2 en <modulo>: coalesce(sum(x), 0)"
planta sql/zz.sql 'CREATE VIEW v AS SELECT COALESCE(a, 0) FROM t;\n'; caso "COALESCE en sql/" 1 "sql/zz.sql:1 en v: coalesce(a, 0)"
planta app/zz.py '# x or 0\ndef f(x):\n    """COALESCE(x, 0)"""\n    return max(0, x or 0.5)\n'; caso "casos vecinos" 0 "VERDE"

nuevo; { printf '\n\n\n'; cat "$ORIG/app/wyckoff.py"; } > "$T/app/wyckoff.py"; caso "un fichero desplazado tres lineas" 0 "VERDE"
nuevo; mv "$T/app/wyckoff.py" "$T/app/wyckoff2.py";                 caso "un fichero renombrado" 0 "AVISO: app/wyckoff.py ahora es app/wyckoff2.py"
nuevo; rm "$T/app/wyckoff.py";                                      caso "una linea que ya no corresponde a nada" 1 "ya no esta (0 de 1)"

# los juicios (AUS-1): «por revisar» no vale; «no puede faltar» cita su prueba; de los «falso», uno mas es ROJO y uno menos avisa
lista() { cp "$AQUI"/K134-ausentes.* "$CHECK" "$DIR/"; }
planta app/zz.py 'def f(x):\n    return x or 0\n'; lista; printf 'app/zz.py\tf\tx or 0\t1\tpor revisar\tno se\n' >> "$DIR/K134-ausentes.tsv"
caso "un «por revisar»" 1 "no es un juicio" "$DIR/$(basename "$CHECK")"
lista; printf 'app/zz.py\tf\tx or 0\t1\tno puede faltar\tla columna es NOT NULL\n' >> "$DIR/K134-ausentes.tsv"
caso "un «no puede faltar» sin su prueba" 2 "pide en su razon la prueba" "$DIR/$(basename "$CHECK")"
lista; printf 'app/zz.py\tf\tx or 0\t1\tno puede faltar\tNOT NULL: test_x.py::test_y\n' >> "$DIR/K134-ausentes.tsv"
caso "un «no puede faltar» con su prueba" 0 "VERDE" "$DIR/$(basename "$CHECK")"
lista; printf 'app/zz.py\tf\tx or 0\t1\tfalso\tAUS1-N8: test_x.py::test_y\n' >> "$DIR/K134-ausentes.tsv"
caso "un «falso» de mas" 1 "solo puede bajar" "$DIR/$(basename "$CHECK")"
lista; printf 'app/zz.py\tf\tx or 0\t1\t0 es verdad\tcuenta\n' >> "$DIR/K134-ausentes.tsv"
caso "uno nuevo que es verdad no toca el tope" 0 "VERDE" "$DIR/$(basename "$CHECK")"
nuevo; lista; sed -i '0,/\tfalso\t/s//\t0 es verdad\t/' "$DIR/K134-ausentes.tsv"
caso "un «falso» menos: baja el tope" 0 "baja TOPE_FALSOS a" "$DIR/$(basename "$CHECK")"
rm -f "$DIR"/K134-ausentes.*

nuevo; printf 'tests/test_x.py\tmotivo\t2020-01-01\n' >> "$T/tests/saltadas-permitidas.tsv"; caso "salto caducado" 1 "caducada el 2020-01-01"
                                                                    caso "salto caducado: el fichero y que hacer" 1 "Que hacer con tests/saltadas-permitidas.tsv"
                                                                    caso "salto caducado: se renueva, no se quita" 1 "renueva la fecha a proposito"
nuevo; rm "$T/tests/saltadas-permitidas.tsv";                       caso "sin lista de saltos" 1 "falta tests/saltadas-permitidas.tsv"
nuevo; rm -rf "$T/app"; mkdir "$T/app";                             caso "sin sujeto" 2 "NO MEDIDO"
nuevo; cp "$AQUI"/K134-ausentes.py "$CHECK" "$DIR/";                caso "sin lista congelada" 2 "NO MEDIDO: no encuentro K134-ausentes.tsv" "$DIR/$(basename "$CHECK")"

echo; echo "$pasan pasan, $fallos fallan"
[ "$fallos" -eq 0 ]

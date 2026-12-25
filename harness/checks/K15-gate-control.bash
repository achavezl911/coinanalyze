#!/usr/bin/env bash
# K15-gate-control · ¿el gate de la CI PUEDE fallar?
#
# Un gate que no puede fallar es lo que teniamos. Hasta el 2026-09-06 su lista era
# `CHECKS="harness/checks/K02-cobertura-hueco.sh"` con K02 en ROJO, y su propio comentario
# lo decia: «compara 0 con 0 y no protege nada». Ahora K02 esta VERDE y se le anadio K88.
#
# ESTE FICHERO NO ES UN CHECK DEL ARNES y por eso no lleva .sh: bin/verify globea checks/*.sh
# y su marcador es del operador. Aqui se REPLICA la logica del gate -leida de
# .github/workflows/ci.yml- sobre dos arboles locales, y se comprueba que distingue un arbol
# sano de uno roto. Corre sin red y sin base de datos.
#
# LO QUE NO AFIRMA: que la CI de GitHub se comporte igual. Replica su comparacion, no su
# entorno. Lo que si afirma es que la LISTA de checks elegida puede producir un fallo, que es
# justo lo que la lista anterior no podia.
set -uo pipefail
ORIG=${REPO:-/srv/coinanalyze/repo}
# EL INTERPRETE, COMO EN EL GATE (VENV_PY="$VENV"): K88 importa la aplicacion de cada arbol con el (brazo 2b).
# Los arboles de aqui son copias sin .venv: sin el, G1 saldria NOMED. Lo puede fijar el llamante.
VENV=${VENV_PY:-$ORIG/.venv/bin/python}
YML="$ORIG/.github/workflows/ci.yml"
[ -r "$YML" ] || { echo "NO MEDIDO: no encuentro $YML"; exit 2; }

# LA LISTA SE LEE DEL WORKFLOW, no se teclea aqui. Si alguien la cambia, este control mide la
# nueva; si la vacia, lo dice. Es la misma regla que el resto del arnes: el sujeto se deriva.
CHECKS=$(sed -n 's/^ *CHECKS="\(.*\)"$/\1/p' "$YML" | head -1)
[ -n "$CHECKS" ] || { echo "NO MEDIDO: no se pudo leer CHECKS= de ci.yml"; exit 2; }
n_checks=$(printf '%s\n' $CHECKS | grep -c .)

DIR=$(mktemp -d) || exit 2
[ "${K15_CONTROL_GUARDA:-0}" = "1" ] || trap 'rm -rf "$DIR"' EXIT
fallos=0; pasan=0

# --- el arbol de mentira, copia del real ------------------------------------------------
SANO="$DIR/sano"
mkdir -p "$SANO"
# tools/ va porque el generador busca consumidores alli (CONSUMIDORES de harness/bin/arquitectura):
# sin el, la regeneracion fresca de K88 en la copia pierde esas llamadas y G1 da n-1 en un arbol sano.
for d in app sql harness ARQUITECTURA static tests tools; do
  [ -e "$ORIG/$d" ] && cp -r "$ORIG/$d" "$SANO/$d"
done
cp "$ORIG/README.md" "$SANO/" 2>/dev/null || true
rm -rf "$SANO/app/__pycache__" "$SANO/tests/__pycache__" 2>/dev/null

# contar(): la funcion del gate, replicada. Devuelve 99 si algun check queda en NOMED,
# porque un gate que no puede medir no es un gate que pasa.
contar() {
  local arbol="$1" verde=0 rc salida c
  : > "$DIR/verdes"
  for c in $CHECKS; do
    salida=$(REPO="$arbol" VENV_PY="$VENV" bash "$ORIG/$c" 2>&1); rc=$?
    case "$rc" in
      0) verde=$((verde + 1)); basename "$c" .sh >> "$DIR/verdes" ;;
      1) ;;
      2) printf '%s\n' 99; return ;;
      *) printf '%s\n' 99; return ;;
    esac
  done
  printf '%s\n' "$verde"
}

caso() {  # <nombre> <esperado> <valor>
  if [ "$3" = "$2" ]; then
    pasan=$((pasan + 1)); printf '  [ok   ] %-52s %s\n' "$1" "$3"
  else
    fallos=$((fallos + 1)); printf '  [FALLA] %-52s esperaba %s, dio %s\n' "$1" "$2" "$3"
  fi
}

echo "K15-gate-control · lista leida de ci.yml: $n_checks check(s)"
printf '%s\n' $CHECKS | sed 's/^/    /'
echo

echo "EL SUELO · el arbol sano tiene que dar el maximo"
base=$(contar "$SANO"); sort "$DIR/verdes" > "$DIR/verdes-sano"
caidos() { sort "$DIR/verdes" | comm -23 "$DIR/verdes-sano" - | cut -d- -f1 | tr '\n' ' ' | sed 's/ $//'; }
caso "G1 el arbol sano da VERDE en los $n_checks" "$n_checks" "$base"

echo
echo "LOS DIENTES · un arbol roto tiene que dar MENOS que el sano"
# G2 · se rompe lo que K88 vigila: una ficha derivada editada a mano. Es el defecto ordinario
# -alguien toca el mapa en vez de regenerarlo- y hasta hoy el gate no lo veia.
ROTO1="$DIR/roto1"; cp -r "$SANO" "$ROTO1"
f=$(ls "$ROTO1"/ARQUITECTURA/rutas/*.md | head -1)
printf '\nlinea anadida a mano que el generador no produce\n' >> "$f"
v=$(contar "$ROTO1")
caso "G2 una ficha derivada editada a mano baja la cuenta" "$((n_checks - 1))" "$v"
# NOMBRE A NOMBRE (CTL1 F11), como el gate: la cuenta igual no dice que sean los mismos
caso "G2b y el que cae se nombra" "K88" "$(caidos)"

# G3 · y se rompe lo que K02 vigila: una ruta de serie que deja de publicar data_gaps.
# EL OBJETIVO SE BUSCA POR CONTENIDO, no por linea ni por fichero: la funcion de la serie diaria
# (la decorada con su camino, en app/api.py o en app/rutas/*.py, adonde se mudan las rutas) y,
# dentro, la UNICA clave "data_gaps" de su resultado. Si no esta, o hay mas de una, G3 no
# sabe que romper: NO MEDIDO, nunca un caso que pasa o falla por accidente.
# El camino se escribe EN DOS TROZOS a proposito: entero, el generador contaria este control
# como consumidor de la ruta en su ficha (la autocontaminacion que K02 evita con K02_SERIE).
ROTO2="$DIR/roto2"; cp -r "$SANO" "$ROTO2"
donde=$(python3 - "$ROTO2" <<'PY'
import ast, sys
from pathlib import Path
raiz = Path(sys.argv[1])
CAMINO = "/api/" + "daily"
hallados = []
for p in [raiz / "app/api.py", *sorted((raiz / "app/rutas").glob("*.py"))]:
    if not p.is_file():
        continue
    t = p.read_text(encoding="utf-8")
    try:
        arbol = ast.parse(t)
    except SyntaxError:
        continue
    for f in ast.walk(arbol):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(isinstance(d, ast.Call) and d.args and isinstance(d.args[0], ast.Constant)
                   and d.args[0].value == CAMINO for d in f.decorator_list):
            continue
        for n in ast.walk(f):  # result["data_gaps"] = ... o {"data_gaps": ...}
            if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store):
                claves = [n.slice]
            elif isinstance(n, ast.Dict):
                claves = [k for k in n.keys if k is not None]
            else:
                continue
            hallados += [(p, k) for k in claves if isinstance(k, ast.Constant) and k.value == "data_gaps"]
if len(hallados) != 1:
    print(f"{len(hallados)} claves data_gaps en la funcion de {CAMINO} (app/api.py, app/rutas/*.py)")
    raise SystemExit(3)
p, k = hallados[0]
lineas = p.read_text(encoding="utf-8").splitlines(keepends=True)
l = lineas[k.lineno - 1]
lineas[k.lineno - 1] = l[:k.col_offset] + '"zzz_sin_gaps"' + l[k.end_col_offset:]
p.write_text("".join(lineas), encoding="utf-8")
print(f"{p.relative_to(raiz)}:{k.lineno}")
PY
); rc=$?
[ "$rc" = 0 ] || { echo "NO MEDIDO: G3 no encuentra su objetivo: $donde"; exit 2; }
# SOLO K02 TIENE QUE BAJAR. La ficha derivada de la serie diaria lista sus claves, asi que el
# codigo cambiado deja ARQUITECTURA/ vieja y K88 caia tambien: G3 daba n-2 y no media a K02. Se
# regenera el mapa en la copia rota, como haria quien cambia el codigo de buenas.
python3 "$ROTO2/harness/bin/arquitectura" --repo "$ROTO2" >/dev/null 2>&1 \
  || { echo "NO MEDIDO: G3 no pudo regenerar ARQUITECTURA/ en la copia rota"; exit 2; }
echo "    G3 rompe $donde y regenera ARQUITECTURA/ en la copia"
v=$(contar "$ROTO2")
caso "G3 una serie sin data_gaps baja la cuenta" "$((n_checks - 1))" "$v"
caso "G3b y el que cae se nombra" "K02" "$(caidos)"

echo
echo "ANTI-FANTASMA · un gate que no puede medir no pasa"
# G4 · si un check queda en NOMED, contar() devuelve 99 y ninguna comparacion lo toma por
# bueno. Se induce borrando app/api.py, que deja a los dos checks sin sujeto.
ROTO3="$DIR/roto3"; cp -r "$SANO" "$ROTO3"; rm -f "$ROTO3/app/api.py"
v=$(contar "$ROTO3")
caso "G4 sin api.py: 99, no una cuenta baja" "99" "$v"

# G5 · la lista tiene que tener MAS de un check, o el gate depende de uno solo y un NOMED
# suyo lo deja ciego. Es la razon por la que se anadio K88.
caso "G5 la lista tiene mas de un check" "si" "$([ "$n_checks" -gt 1 ] && echo si || echo no)"

echo
total=$((pasan + fallos))
echo "$pasan de $total pasan · $fallos fallan"
[ "$fallos" -eq 0 ] || exit 1
exit 0

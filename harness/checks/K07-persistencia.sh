#!/bin/bash
# K07  el CI tiene que probar la persistencia. HOY LA PRUEBA, y este check existe para que siga
# haciendolo: el dia que ci.yml deje de levantar la base, los tests de persistencia se volveran a
# saltar EN SILENCIO -pytest.skip no es un fallo- y el unico sitio donde se vera es aqui.
#
# POR QUE SE ESCRIBIO, y esto es historia y no se borra. Medido el 2026-08-25: los 16
# tests/*_postgres.py hacian pytest.skip en tiempo de ejecucion si faltaba TEST_DATABASE_URL, y
# ci.yml no la definia NI UNA VEZ. Eran 167 tests -toda la persistencia- que no se ejecutaban nunca.
#   pytest tests/*_postgres.py --collect-only -q  ->  167 tests collected
#   grep -c TEST_DATABASE_URL .github/workflows/ci.yml  ->  0
#
# MEDIDO EL 2026-09-09, repitiendo esos dos comandos contra el repo de hoy:
#   grep -c TEST_DATABASE_URL .github/workflows/ci.yml  ->  1   (la define en ci.yml:89)
#   ls tests/*_postgres.py | wc -l                      ->  20  (eran 16)
#   pytest tests/*_postgres.py --collect-only -q        ->  227 tests collected  (eran 167)
# y el propio check, corrido hoy, contesta: «ci.yml define TEST_DATABASE_URL y el ultimo CI de
# main paso 1599 tests saltando 0». Esta cabecera decia lo contrario en presente hasta hoy: un
# check VERDE cuya primera linea afirmaba el defecto que acababa de declarar ausente.
#
# El criterio NO es "cuantos tests se recolectan": un test con skip se recolecta
# igual sin ejecutarse, asi que un suelo de recolectados se cumple habiendo probado
# CERO persistencia. Se mide lo que el CI realmente ejecuto, leyendo el resumen de
# pytest del ultimo run de main. Eso es un oraculo de comportamiento, no de texto.
#
# QUE SALTOS (NOC-1, 2026-12-24). Hasta hoy el tope era un numero fijo, 100, puesto cuando nadie apuntaba los saltos: el dia
# que 165 pruebas de nginx se saltaron por no tener nginx, este check salio ROJO diciendo «la persistencia sigue sin
# ejecutarse», y era falso. Desde L18 la CI escribe el nombre y el motivo de cada salto y falla si no esta en
# tests/saltadas-permitidas.tsv. Se juzga eso (K07-saltadas.py): ROJO si un salto tiene que ver con la base, por su motivo o
# por su fichero, y si los saltos no son los de la lista DE ESE MISMO commit.
#
# Y que el espejo sirve para esto ya esta probado (2026-08-25):
#   TEST_DATABASE_URL=postgresql://root@/coinalyze_espejo?host=/var/run/postgresql
#   pytest tests/test_pr25_research_knowledge_time_postgres.py -q  ->  16 passed
# Cada fichero crea su propio schema con uuid y lo tira: no toca tablas existentes.
set -uo pipefail
_REPO_LLAMANTE=${REPO:-}
B=/srv/coinanalyze/harness; . "$B/env"
REPO=${_REPO_LLAMANTE:-${REPO:-/srv/coinanalyze/repo}}
# 1052 pasan hoy sin persistencia + 167 de los *_postgres.py = 1219. El suelo va por
# debajo para dar margen a que alguno se reorganice, pero muy por encima de 1052:
# solo se alcanza si los *_postgres.py se ejecutan de verdad.
SUELO=${K07_SUELO:-1200}
AYUDANTE="$REPO/harness/checks/K07-saltadas.py"

command -v gh >/dev/null 2>&1 || { echo "NO MEDIDO: no hay gh"; exit 2; }
[ -r "$AYUDANTE" ] || { echo "NO MEDIDO: no encuentro $AYUDANTE"; exit 2; }
[ -r "$REPO/.github/workflows/ci.yml" ] || { echo "NO MEDIDO: no se lee ci.yml"; exit 2; }

fallos=""
[ "$(grep -c 'TEST_DATABASE_URL' "$REPO/.github/workflows/ci.yml")" -ge 1 ] \
  || fallos="$fallos ci.yml no define TEST_DATABASE_URL"

# --status completed y no "el ultimo a secas": justo despues de un merge el run de CI esta
# en cola o corriendo y todavia no tiene log, asi que el check salia NO MEDIDO por el
# CANAL durante unos minutos y se comia su propia medicion. Lo que se quiere leer es el
# ultimo CI que YA termino, haya ido bien o mal: el numero de tests que ejecuto existe en
# los dos casos.
ultimo=$(cd "$REPO" && gh run list --workflow=ci.yml --branch main --status completed --limit 1 \
      --json databaseId,headSha --jq '.[0] | "\(.databaseId) \(.headSha)"' 2>/dev/null) || ultimo=""
read -r rid cabeza <<<"$ultimo"
case "${rid:-}" in ''|*[!0-9]*) echo "NO MEDIDO: gh no devolvio ningun run de ci.yml en main"; exit 2 ;; esac

# UN MAIN QUE OMITIO LAS PRUEBAS NO TIENE RESUMEN, Y ESO NO ES NI BUENO NI MALO: ES QUE ESTA EN OTRO SITIO (MED-6 item
# 19). Si su arbol ya paso entero en el PR, ci.yml no repite pytest y deja el artefacto `omitido-arbol-<arbol>-run-<run
# del PR>`; K19 ya lo sigue y este check se quedaba en NO MEDIDO noche tras noche. Se sigue hasta ese run y el resumen se
# lee ALLI, con tres exigencias -una sola que falte es NO MEDIDO, nunca verde, porque dar por bueno «sin resumen»
# esconderia un CI que no ejecuta pruebas-:
#   1. es de un pull_request       2. acabo en success
#   3. probo ESTE arbol: el del commit de main es el que nombra el artefacto, y el run del PR dejo su propia marca
#      `arbol-<arbol>` (el ultimo paso de su job, detras de Pytest, JS y K15).
nomed() { echo "NO MEDIDO: el ultimo CI de main (run $rid) $1"; exit 2; }
marcas=$(cd "$REPO" && gh api "repos/{owner}/{repo}/actions/runs/$rid/artifacts" --jq '.artifacts[].name' 2>/dev/null) \
  || nomed "no deja leer sus artefactos: no se sabe si ejecuto las pruebas o las omitio"
omision=$(printf '%s\n' "$marcas" | grep -E '^omitido-arbol-[0-9a-f]{40,64}-run-[0-9]+$' | head -1)
donde="el ultimo CI de main"; run_pruebas=$rid
if [ -n "$omision" ]; then
  run_pruebas=${omision##*-run-}; arbol=${omision#omitido-arbol-}; arbol=${arbol%-run-*}
  omitio="omitio las pruebas apoyandose en el run $run_pruebas"
  pr=$(cd "$REPO" && gh run view "$run_pruebas" --json conclusion,event --jq '"\(.conclusion) \(.event)"' 2>/dev/null)
  [ -n "$pr" ] || nomed "$omitio, y ese run no se pudo leer"
  [ "${pr#* }" = pull_request ] || nomed "$omitio, que es de '${pr#* }' y no de un pull_request"
  [ "${pr%% *}" = success ] || nomed "$omitio, que acabo en '${pr%% *}' y no en success"
  arbol_main=$(cd "$REPO" && gh api "repos/{owner}/{repo}/git/commits/$cabeza" --jq '.tree.sha' 2>/dev/null)
  [ -n "$arbol_main" ] || nomed "$omitio, y no se pudo leer el arbol de su commit ${cabeza:0:12}"
  [ "$arbol_main" = "$arbol" ] \
    || nomed "$omitio por el arbol ${arbol:0:12}, y el de su commit ${cabeza:0:12} es ${arbol_main:0:12}: no es el MISMO arbol"
  marcas_pr=$(cd "$REPO" && gh api "repos/{owner}/{repo}/actions/runs/$run_pruebas/artifacts" --jq '.artifacts[].name' 2>/dev/null) \
    || nomed "$omitio, y no se pudieron leer los artefactos de ese run"
  printf '%s\n' "$marcas_pr" | grep -xF "arbol-$arbol" >/dev/null \
    || nomed "$omitio, y ese run no lleva la marca arbol-${arbol:0:12}: no consta que probara el MISMO arbol"
  donde="el PR de su mismo arbol (${arbol:0:12}, run $run_pruebas, pull_request en success)"
fi
# La lista es la del commit de main: si omitio las pruebas, su arbol es el mismo que probo el PR (exigencia 3).
lista=$(mktemp) || { echo "NO MEDIDO: sin sitio para un fichero temporal"; exit 2; }
trap 'rm -f "$lista"' EXIT
(cd "$REPO" && gh api -H 'Accept: application/vnd.github.raw+json' \
  "repos/{owner}/{repo}/contents/tests/saltadas-permitidas.tsv?ref=$cabeza") >"$lista" 2>/dev/null \
  || { echo "NO MEDIDO: no se pudo leer tests/saltadas-permitidas.tsv del commit ${cabeza:0:12}"; exit 2; }
dicho=$(cd "$REPO" && gh run view "$run_pruebas" --log 2>/dev/null | python3 -I "$AYUDANTE" "$lista"; exit "${PIPESTATUS[1]}"); rc=$?
case "$rc" in
  0|1) IFS=$'\t' read -r pasan saltan en_lista malos <<<"$dicho" ;;
  *) echo "NO MEDIDO: el log del run $run_pruebas ${dicho:-no se pudo juzgar}"; exit 2 ;;
esac
[ "$pasan" -ge "$SUELO" ] || fallos="$fallos; $donde paso $pasan tests, por debajo del suelo $SUELO"
# EL SUELO QUE CRECE CON EL ARBOL (CTL1): 1.200 se puso con 1.219 pruebas y hoy pasan unas 19.000, asi que una CI que dejara de
# recoger nueve de cada diez ficheros seguia VERDE. Cada `def test_` de ESE commit da una prueba o mas (los parametros solo suman).
if git -c safe.directory='*' -C "$REPO" cat-file -e "$cabeza^{commit}" 2>/dev/null; then
  escritas=$(git -c safe.directory='*' -C "$REPO" grep -hE '^(    )?(async )?def test_' "$cabeza" -- 'tests/test_*.py' 2>/dev/null | wc -l)
  [ "$((pasan + saltan))" -ge "$escritas" ] \
    || fallos="$fallos; $donde ejecuto $((pasan + saltan)) tests y su commit tiene $escritas funciones de prueba escritas"
  suelo_dice="$escritas funciones de prueba en su commit"
else
  suelo_dice="su commit no esta en este clon: solo se le exige el suelo fijo de $SUELO"
fi
[ "$rc" -eq 0 ] || fallos="$fallos; $donde salto $saltan tests: $malos"

[ -z "${fallos# }" ] || { printf '%s\n' "${fallos#; }" | sed 's/^ //'; exit 1; }
echo "ci.yml define TEST_DATABASE_URL y $donde paso $pasan tests saltando $saltan, ninguno de la base y todos en la lista de su commit ($en_lista lineas) · $suelo_dice"

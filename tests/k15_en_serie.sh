# El paso «Checks del arnes (K15)» de ci.yml en 3ce09c5f, antes de solaparlo con Pytest: tal cual, sin sus
# comentarios. Es la vara de tests/test_ci_k15_solape.py, que exige al de ahora el mismo veredicto. No lo corre la CI.
set -uo pipefail
CHECKS="harness/checks/K02-cobertura-hueco.sh harness/checks/K88-la-arquitectura-que-miente.sh harness/checks/K132-el-fichero-que-crece.sh"
VENV="$GITHUB_WORKSPACE/.venv/bin/python"
for c in $CHECKS; do
  [ -r "$GITHUB_WORKSPACE/$c" ] \
    || { echo "::error::falta o no se puede leer $c: el gate no tiene instrumento"; exit 1; }
done
git fetch --no-tags --depth=1 origin main \
  || { echo "::error::no se pudo traer origin/main: el gate no puede medir"; exit 1; }
base=$(mktemp -d)
git worktree add --detach --force "$base" FETCH_HEAD \
  || { echo "::error::no se pudo crear el worktree de main: el gate no puede medir"; exit 1; }
trap 'git worktree remove --force "$base" >/dev/null 2>&1 || true' EXIT
contar() {
  local arbol="$1" etiqueta="$2" verde=0 nomed=0 rc salida
  for c in $CHECKS; do
    salida=$(REPO="$arbol" VENV_PY="$VENV" bash "$GITHUB_WORKSPACE/$c" 2>&1); rc=$?
    printf '  %-22s %-4s rc=%s %s\n' "$(basename "$c" .sh)" "$etiqueta" "$rc" \
           "$(printf '%s' "$salida" | head -1 | cut -c1-80)" >&2
    case "$rc" in
      0) verde=$((verde+1)) ;;
      1) ;;
      *) nomed=$((nomed+1)) ;;
    esac
  done
  [ "$nomed" -gt 0 ] && { echo "  $etiqueta: $nomed en NOMED" >&2; echo 99; return; }
  echo "$verde"
}
suelo=$(contar "$base" main)
verde=$(contar "$GITHUB_WORKSPACE" PR)
echo "VERDE: main=$suelo  PR=$verde"
case "$suelo$verde" in
  *[!0-9]*) echo "::error::el conteo no es numerico (main='$suelo' PR='$verde')"; exit 1 ;;
esac
if [ "$suelo" = "99" ] || [ "$verde" = "99" ]; then
  echo "::error::algun check quedo en NOMED: el PR ha roto la capacidad de medir"; exit 1
fi
if [ "$verde" -lt "$suelo" ]; then
  echo "::error::los VERDE bajan de $suelo (main) a $verde (PR)"; exit 1
fi

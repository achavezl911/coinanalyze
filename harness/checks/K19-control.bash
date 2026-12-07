#!/bin/bash
# K19-control · el main que OMITE pruebas por arbol ya probado (ci.yml, 2026-12-07) no sale ni
# ROJO falso ni VERDE mudo. Corre K19 con dobles de gh, ps y systemctl en el PATH y su registro
# desviado (K19_REG): no toca GitHub ni harness/estado/k19.tsv. No lleva .sh: verify no lo globea.
#   bash harness/checks/K19-control.bash [check]   # por defecto, el K19 de este arbol
# Contra el K19 de main (git show main:harness/checks/K19-ci-vivo.sh > x) el caso «omitido_pr_ok»
# sale VERDE sin decir por que y «omitido_pr_failure» sale VERDE: este control lo marca FALLA.
set -uo pipefail
AQUI=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CHECK=${1:-$AQUI/K19-ci-vivo.sh}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/repo"
printf '#!/bin/sh\necho " 123 ?  00:00:01 Runner.Listener"\n' > "$T/bin/ps"
printf '#!/bin/sh\ncase "$*" in *is-active*) echo active ;; *NRestarts*) echo 0 ;; esac\n' > "$T/bin/systemctl"
cat > "$T/bin/gh" <<'EOF'
#!/bin/bash
case "$*" in
  "run list --workflow=ci.yml"*) printf '%s\n' "$F_ULTIMO" ;;
  "run list"*) ;;                                     # nada en cola
  "api "*"/artifacts"*) [ "$F_API_RC" = 0 ] || exit "$F_API_RC"; [ -z "$F_MARCAS" ] || printf '%s\n' $F_MARCAS ;;
  "run view "*) [ -z "$F_PR" ] && exit 1; printf '%s\n' "$F_PR" ;;
  *) echo "gh doble: orden inesperada $*" >&2; exit 9 ;;
esac
EOF
chmod 755 "$T/bin/"*
AHORA=$(date -u +%FT%TZ)
A=$(printf 'a%.0s' $(seq 40))
OMI="omitido-arbol-$A-run-777"
fallos=0
# caso  conclusion  marcas  rc_api  pr  rc_esperado  texto_esperado
caso() {
  local n=$1 concl=$2 marcas=$3 rcapi=$4 pr=$5 esp=$6 txt=$7 out rc
  : > "$T/reg"
  out=$(PATH="$T/bin:$PATH" REPO="$T/repo" K19_REG="$T/reg" F_ULTIMO="$concl $AHORA 555" \
        F_MARCAS="$marcas" F_API_RC="$rcapi" F_PR="$pr" bash "$CHECK" 2>&1); rc=$?
  if [ "$rc" = "$esp" ] && printf '%s' "$out" | grep -qF -- "$txt"; then r=ok; else r=FALLA; fallos=$((fallos+1)); fi
  printf '%-22s rc=%s (espera %s)  %-5s %s\n' "$n" "$rc" "$esp" "$r" "$(printf '%s' "$out" | head -1 | cut -c1-110)"
}
caso normal_sin_marca     success ""     0 ""                     0 "ultimo CI de main success hace"
caso otra_marca           success "otro" 0 ""                     0 "ultimo CI de main success hace"
caso omitido_pr_ok        success "$OMI" 0 "success pull_request" 0 "SIN pruebas: arbol aaaaaaaaaaaa ya probado en el run 777"
caso omitido_pr_failure   success "$OMI" 0 "failure pull_request" 1 "apoyandose en el run 777, que es 'failure pull_request'"
caso omitido_pr_de_push   success "$OMI" 0 "success push"         1 "que es 'success push'"
caso omitido_pr_ilegible  success "$OMI" 0 ""                     2 "NO MEDIDO: el ultimo CI de main (run 555) omitio"
caso artefactos_ilegibles success ""     1 ""                     2 "no se pudieron leer sus artefactos"
caso cancelado            cancelled ""   0 ""                     2 "acabo en 'cancelled'"
caso fallido              failure ""     0 ""                     1 "acabo en 'failure'"
[ "$fallos" = 0 ] && { echo "K19-control: 9/9"; exit 0; }
echo "K19-control: $fallos FALLA"; exit 1

#!/bin/bash
# K19  el CI no puede morirse en silencio. Paso 9 dias muerto -del 2026-08-15 al
# 25- con la unit en ActiveState=active: verde por fuera. Un Runner.Listener
# huerfano reparentado a PID 1 retenia la sesion de GitHub y la unit reiniciaba en
# bucle con SessionConflictException (NRestarts=13). Nada lo vigilaba, y verify
# tampoco, porque verify no mira sus propias tuberias.
#
# Tres senales, y ninguna vale sola:
#   1. UN solo Runner.Listener. Cero = runner caido; dos o mas = el huerfano otra vez.
#   2. NRestarts que no crece entre ejecuciones. Un bucle de reinicios es la firma
#      exacta de aquello, y ActiveState=active no lo delata.
#   3. El ultimo run de ci.yml en main, reciente y en success. Sin esto, un runner
#      sano que no ejecuta nada tambien pasaria.
#
# OJO: se cuenta con ps -C (nombre exacto), NO con pgrep -f. pgrep -f 'Runner.Listener'
# se encuentra a SI MISMO -la orden lleva el patron en su linea de comandos- y
# devolvia 2 con un solo listener vivo. Un check que se creyera eso enrojeceria solo.
set -uo pipefail
_REPO_LLAMANTE=${REPO:-}
B=/srv/coinanalyze/harness; . "$B/env"
REG=${K19_REG:-$B/estado/k19.tsv}   # K19-control lo desvia: no ensucia el registro real
REPO=${_REPO_LLAMANTE:-${REPO:-/srv/coinanalyze/repo}}
DIAS_MAX=${K19_DIAS_MAX:-7}

command -v gh >/dev/null 2>&1 || { echo "NO MEDIDO: no hay gh"; exit 2; }

fallos=""

vivos=$(ps -C Runner.Listener --no-headers 2>/dev/null | wc -l)
case "$vivos" in
  1) ;;
  0) fallos="$fallos ningun Runner.Listener vivo (runner caido)" ;;
  *) fallos="$fallos $vivos Runner.Listener vivos: el huerfano otra vez" ;;
esac

activo=$(systemctl is-active github-runner.service 2>/dev/null || true)
[ "$activo" = "active" ] || fallos="$fallos; github-runner.service esta '$activo'"

ahora=$(systemctl show github-runner.service -p NRestarts --value 2>/dev/null)
case "$ahora" in ''|*[!0-9]*) ahora="" ;; esac
if [ -n "$ahora" ]; then
  previo=$(tail -1 "$REG" 2>/dev/null | cut -f2)
  case "${previo:-}" in ''|*[!0-9]*) previo="" ;; esac
  if [ -n "$previo" ] && [ "$ahora" -gt "$previo" ]; then
    fallos="$fallos; NRestarts crecio de $previo a $ahora: la unit reinicia en bucle"
  fi
  printf '%s\t%s\n' "$(date -u +%FT%TZ)" "$ahora" >> "$REG"
else
  fallos="$fallos; no se pudo leer NRestarts"
fi

# --status completed: un run EN COLA no es un run fallido. Sin este filtro, durante los
# minutos que van del merge al final del CI el ultimo run no tiene conclusion y esto
# imprimia "el ultimo CI de main acabo en ''" y ponia el check en ROJO. Es un ROJO FALSO y
# del canal, y ademas es el peor tipo: K07 tiene el mismo selector y ahi el mismo hueco
# sale como NO MEDIDO -falla abierto y se nota-, mientras que aqui fallaba CERRADO y se
# leia como una regresion del CI. Medido el 2026-08-26 con el run 32983804997 en cola.
ultimo=$(cd "$REPO" && gh run list --workflow=ci.yml --branch main --status completed --limit 1 \
         --json conclusion,createdAt,databaseId --jq '.[0] | "\(.conclusion) \(.createdAt) \(.databaseId)"' 2>/dev/null)
[ -n "$ultimo" ] || { echo "NO MEDIDO: gh no devolvio runs de ci.yml en main"; exit 2; }
read -r estado cuando rid <<<"$ultimo"
case "${rid:-}" in ''|*[!0-9]*) rid="" ;; esac
# UN RUN QUE NUNCA ARRANCO NO MIDIO NADA. startup_failure y cancelled no dicen "los
# tests fallaron": dicen que el job no llego a ejecutarse, o sea que esta afirmacion se
# queda SIN MEDIR. Contarlo ROJO hace que K19 anuncie "nuestro CI esta roto" cuando lo
# unico cierto es que no se pudo mirar, y romper el instrumento no puede bajar los dos
# lados por igual: para eso existe NOMED, cuyo texto ya dice "arregla el canal antes de
# tocar el codigo", que es la instruccion correcta tanto si el roto es el runner como si
# es el proveedor.
#
# La distincion sale de la CONCLUSION del run, evidencia local. NO se consulta
# githubstatus: meterle al arnes una dependencia de un servicio externo para juzgar a
# otro servicio externo anade un modo de fallo en vez de quitarlo.
case "$estado" in
  success) ;;
  startup_failure|cancelled|skipped)
    sin_medir="el ultimo CI completado de main acabo en '$estado': el job no llego a ejecutarse, asi que si el CI pasa o no NO ESTA MEDIDO" ;;
  *) fallos="$fallos; el ultimo CI de main acabo en '$estado'" ;;
esac

# UN MAIN EN SUCCESS PUEDE NO HABER CORRIDO PRUEBAS (2026-12-07). Si su arbol ya paso entero en
# el PR, ci.yml las omite y deja el artefacto `omitido-arbol-<arbol>-run-<run del PR>`. Ese
# success es verdad, pero sin decirlo seria un VERDE sin sujeto: se nombra la corrida de PR en
# que se apoyo y se exige que sea pull_request en success. Si los artefactos no se pueden leer,
# no se sabe si este success probo algo: NO MEDIDO, no VERDE.
nota=""
if [ "$estado" = success ]; then
  if [ -z "$rid" ] || ! marcas=$(cd "$REPO" && gh api "repos/{owner}/{repo}/actions/runs/$rid/artifacts" \
                                   --jq '.artifacts[].name' 2>/dev/null); then
    sin_medir="el ultimo CI de main (run ${rid:-sin id}) acabo en success, pero no se pudieron leer sus artefactos: si omitio las pruebas NO ESTA MEDIDO"
  else
    omision=$(printf '%s\n' "$marcas" | grep -E '^omitido-arbol-[0-9a-f]{40,64}-run-[0-9]+$' | head -1)
    if [ -n "$omision" ]; then
      prid=${omision##*-run-}; arbol=${omision#omitido-arbol-}; arbol=${arbol%-run-*}
      pr=$(cd "$REPO" && gh run view "$prid" --json conclusion,event --jq '"\(.conclusion) \(.event)"' 2>/dev/null)
      case "$pr" in
        "success pull_request") nota=" SIN pruebas: arbol ${arbol:0:12} ya probado en el run $prid (pull_request, success)," ;;
        "") sin_medir="el ultimo CI de main (run $rid) omitio las pruebas apoyandose en el run $prid, y ese run no se pudo leer" ;;
        *) fallos="$fallos; el ultimo CI de main (run $rid) omitio las pruebas apoyandose en el run $prid, que es '$pr' y no 'success pull_request'" ;;
      esac
    fi
  fi
fi
edad=$(( ( $(date -u +%s) - $(date -u -d "$cuando" +%s) ) / 86400 ))
[ "$edad" -le "$DIAS_MAX" ] || fallos="$fallos; el ultimo CI de main es de hace $edad dias (limite $DIAS_MAX)"

# UN JOB QUE NUNCA ARRANCA NO ES UN JOB QUE FALLA, y hasta el 2026-08-26 este check no lo
# veia: sus cuatro afirmaciones -1 listener, unit activa, NRestarts sin crecer, ultimo CI
# completado en success- eran CIERTAS mientras el CI de e0d3c96 llevaba nueve minutos en
# cola sin arrancar, o sea con produccion corriendo codigo cuyos tests no se ejecutaron y
# con el siguiente PR sin poder mergear. El instrumento miraba lo que TERMINO y no lo que
# se quedo parado. Lo cazo el operador.
# El tope es de 10 minutos porque el CI entero tarda entre 32 y 58 s medidos, y un solo
# runner puede tener que esperar a que acabe un despliegue: 10 min es un orden de magnitud
# por encima de la espera legitima mas larga que se ha visto, y sigue siendo mucho menos
# que el "para siempre" que produce un job huerfano.
COLA_MAX=${K19_COLA_MAX_MIN:-10}
ahora_s=$(date -u +%s)
parados=$(cd "$REPO" && gh run list --limit 20 \
          --json databaseId,status,createdAt,workflowName \
          --jq '.[] | select(.status=="queued" or .status=="waiting" or .status=="pending")
                | "\(.databaseId) \(.createdAt) \(.workflowName)"' 2>/dev/null) || {
  parados=""
  sin_medir="${sin_medir:+$sin_medir; y }gh no contesto si hay runs en cola"
  cola=", y de la cola no se sabe"
}
while read -r rid creado flujo; do
  [ -n "$rid" ] || continue
  mins=$(( (ahora_s - $(date -u -d "$creado" +%s)) / 60 ))
  [ "$mins" -le "$COLA_MAX" ] || fallos="$fallos; el run $rid ($flujo) lleva $mins min en cola sin arrancar (tope $COLA_MAX)"
done <<EOF
$parados
EOF

# ROJO gana a NOMED, y en este orden a proposito: lo que SI se midio y fallo -el runner
# caido, un run atascado en cola- es un hecho, y no puede quedar tapado por una afirmacion
# que no se pudo medir.
[ -z "${fallos# }" ] || { echo "${fallos#; }" | sed 's/^ //'; exit 1; }
[ -z "${sin_medir:-}" ] || { echo "NO MEDIDO: $sin_medir. Lo demas si se midio: 1 listener, unit active, NRestarts=$ahora sin crecer${cola:-, ningun run en cola por encima de $COLA_MAX min}"; exit 2; }
echo "1 listener, unit active, NRestarts=$ahora sin crecer, ultimo CI de main success$nota hace $edad dias, ningun run en cola por encima de $COLA_MAX min"

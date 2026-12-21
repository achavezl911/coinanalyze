#!/usr/bin/env bash
# ci_k15 · EL GATE K15 DE ci.yml, SOLAPADO CON PYTEST. Lo llaman tres pasos del workflow:
#
#   lanza   (antes de Pytest)  trae main, crea los dos worktrees y deja `mide` en segundo plano.
#   recoge  (tras las JS)      espera a `mide`, imprime su registro entero y da el veredicto.
#   cierra  (siempre)          no deja vivo ningun proceso del gate y quita los worktrees.
#   mide    (interno)          el gate de siempre: los mismos checks en main y en el PR, comparados.
#
# POR QUE: medido en el run 50835656054, Pytest 1.423 s y K15 659 s, uno detras de otro; y K15 media
# sus dos arboles tambien uno detras de otro.
#
# LOS DOS ARBOLES SON WORKTREES, TAMBIEN EL DEL PR. Pytest corre a la vez en $GITHUB_WORKSPACE y K88
# recorre tests/, tools/ y harness/ enteros buscando consumidores: un fichero que una prueba deje
# un momento ahi cambiaria la cuenta. Lo que se mide es HEAD, lo commiteado, y los checks y este
# mismo guion se leen de ese worktree.
#
# FALLA CERRADO. `recoge` solo pasa con un resultado ENTERO, de ESTA corrida, de ESTE commit, con
# rc=0 y dentro del tope. Sin proceso, muerto, colgado, sin fichero, vacio o cortado: rojo.
#
# LA RED Y .git, SOLO EN `lanza` Y EN PRIMER PLANO: el paso «Fetch main for the reglamento history
# test» hace otro fetch poco despues, y dos a la vez se pisan FETCH_HEAD y .git/shallow.lock.
set -uo pipefail

TOPE=1500  # s (25 min) desde el arranque; mas es rojo, tambien si acabo con buen resultado
PASO="Checks del arnes (K15)"

corrida="${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}"
dir="${RUNNER_TEMP:?}/k15-$corrida"

# Segundos desde el arranque de la maquina: no saltan si alguien pone en hora el reloj.
ahora() { local t; read -r t _ < /proc/uptime; echo "${t%%.*}"; }

# Los procesos del gate se reconocen por su ENTORNO, no por su grupo: K88 abre otra sesion para
# importar la aplicacion, y si matan a la raiz sus hijos quedan huerfanos.
con_marca() {
  grep -lzxF "K15_MARCA=$dir" /proc/[0-9]*/environ 2>/dev/null | cut -d/ -f3
}

mata() {
  local pids i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    pids=$(con_marca)
    [ -n "$pids" ] || return 0
    # shellcheck disable=SC2086
    kill -KILL $pids 2>/dev/null
    sleep 0.5
  done
  echo "::error::K15: siguen vivos tras KILL: $(echo $pids)"
  return 1
}

# Entero o nada: se escribe aparte y se renombra. `fin` delata un fichero cortado.
escribe_resultado() {  # <rc>
  printf 'corrida=%s\nsha=%s\nrc=%s\nsegundos=%s\nfin\n' \
    "$corrida" "$(cat "$dir/sha")" "$1" "$(( $(ahora) - $(cat "$dir/inicio") ))" > "$dir/resultado.tmp" \
    && mv "$dir/resultado.tmp" "$dir/resultado"
}

# ---- lanza ----------------------------------------------------------------------------------

prepara() {
  local c
  git worktree add --detach --force "$dir/pr" "$(cat "$dir/sha")" \
    || { echo "::error::no se pudo crear el worktree del PR: el gate no puede medir"; return 1; }

  # GUARDIA 1 · el instrumento tiene que existir ANTES de contar. Un check
  # borrado devuelve 127, y como los DOS conteos ejecutan los scripts del PR,
  # romperlo baja suelo y verde por igual: la comparacion no se entera y un PR
  # que borre un check VERDE pasaria. Se comprueba antes, y se para.
  for c in $CHECKS; do
    [ -r "$dir/pr/$c" ] \
      || { echo "::error::falta o no se puede leer $c: el gate no tiene instrumento"; return 1; }
  done

  git fetch --no-tags --depth=1 origin main \
    || { echo "::error::no se pudo traer origin/main: el gate no puede medir"; return 1; }
  git worktree add --detach --force "$dir/main" FETCH_HEAD \
    || { echo "::error::no se pudo crear el worktree de main: el gate no puede medir"; return 1; }
}

lanza() {
  : "${CHECKS:?}"
  rm -rf "$dir" && mkdir -p "$dir" && ahora > "$dir/inicio" && git rev-parse HEAD > "$dir/sha" \
    || { echo "::error::K15 no pudo preparar $dir"; exit 1; }
  # Un fallo de aqui NO para el job: queda como resultado rojo y lo dice «$PASO», donde se
  # ha dicho siempre, con Pytest ya corrido.
  if ! prepara > "$dir/registro" 2>&1; then
    escribe_resultado 1
    echo "K15 no llego a medir; el motivo sale en el paso «$PASO»"
    return 0
  fi
  # RUNNER_TRACKING_ID se hereda A PROPOSITO: si cancelan la corrida, el runner mata lo que la lleve.
  K15_MARCA="$dir" K15_BASE="$dir/main" K15_PR="$dir/pr" K15_VENV="${GITHUB_WORKSPACE:?}/.venv/bin/python" \
    setsid bash "$dir/pr/scripts/ci_k15.sh" mide < /dev/null >> "$dir/registro" 2>&1 &
  echo "$!" > "$dir/pid"
  # Hasta que setsid no arranca, su entorno es aun el de este guion y `vivo` lo daria por muerto.
  for _ in {1..100}; do { vivo || [ -e "$dir/resultado" ]; } && break; sleep 0.1; done
  echo "K15 en segundo plano (pid $(cat "$dir/pid")): PR $(cat "$dir/sha") contra main $(git -C "$dir/main" rev-parse HEAD)"
}

# ---- mide -----------------------------------------------------------------------------------

# Cuenta los VERDE de un arbol. Si un check queda en NOMED devuelve 99, que
# ninguna comparacion puede tomar por buena.
contar() {
  local arbol="$1" etiqueta="$2" verde=0 nomed=0 rc salida c
  for c in $CHECKS; do
    salida=$(REPO="$arbol" VENV_PY="$K15_VENV" bash "$K15_PR/$c" 2>&1); rc=$?
    # El detalle va a stderr A PROPOSITO: de esta funcion se guarda su stdout, que
    # tiene que ser SOLO el numero. Mezclarlos hacia que la
    # comparacion recibiera texto multilinea, fallara con "integer expression
    # expected" y, sin set -e, el if no entrara: pasaba en silencio. Fallo
    # abierto otra vez, el mismo que este gate existe para castigar.
    printf '  %-22s %-4s rc=%s %s\n' "$(basename "$c" .sh)" "$etiqueta" "$rc" \
           "$(printf '%s' "$salida" | head -1 | cut -c1-80)" >&2
    # GUARDIA 2 · solo 0/1/2 son veredictos. Cualquier otro rc -127 si el
    # script no existe, 126 si no es ejecutable, 1xx por senal- significa que
    # el check NO ARRANCO, y un check que no arranca no puede medir: cuenta
    # como NOMED, nunca como ROJO.
    case "$rc" in
      0) verde=$((verde+1)) ;;
      1) ;;
      *) nomed=$((nomed+1)) ;;
    esac
  done
  [ "$nomed" -gt 0 ] && { echo "  $etiqueta: $nomed en NOMED" >&2; echo 99; return; }
  echo "$verde"
}

compara() {
  local suelo verde p_main p_pr
  contar "$K15_BASE" main > "$dir/main.n" & p_main=$!
  contar "$K15_PR" PR > "$dir/pr.n" & p_pr=$!
  wait "$p_main"; wait "$p_pr"
  suelo=$(cat "$dir/main.n"); verde=$(cat "$dir/pr.n")
  echo "VERDE: main=$suelo  PR=$verde"

  # CADA UNO POR SU LADO: juntos, un conteo que murio sin escribir (vacio) se escondia tras el otro.
  case "$suelo" in ''|*[!0-9]*) echo "::error::el conteo no es numerico (main='$suelo' PR='$verde')"; return 1 ;; esac
  case "$verde" in ''|*[!0-9]*) echo "::error::el conteo no es numerico (main='$suelo' PR='$verde')"; return 1 ;; esac
  if [ "$suelo" = "99" ] || [ "$verde" = "99" ]; then
    echo "::error::algun check quedo en NOMED: el PR ha roto la capacidad de medir"; return 1
  fi
  if [ "$verde" -lt "$suelo" ]; then
    echo "::error::los VERDE bajan de $suelo (main) a $verde (PR)"; return 1
  fi
}

mide() {
  local rc
  : "${CHECKS:?}" "${K15_BASE:?}" "${K15_PR:?}" "${K15_VENV:?}"
  compara; rc=$?
  escribe_resultado "$rc" || exit 1
  exit "$rc"
}

# ---- recoge ---------------------------------------------------------------------------------

vivo() {
  local pid
  pid=$(cat "$dir/pid" 2>/dev/null) && [[ "$pid" =~ ^[0-9]+$ ]] \
    && grep -qzxF "K15_MARCA=$dir" "/proc/$pid/environ" 2>/dev/null
}

rojo() {  # <motivo>; antes, el registro: es lo unico que dice hasta donde llego
  mata
  registro
  echo "::error::K15 no tiene veredicto: $1"
  exit 1
}

registro() {
  echo "---- registro de K15 ----"
  cat "$dir/registro" 2>/dev/null || echo "(no hay registro)"
  echo "---- fin del registro ----"
}

recoge() {
  local inicio llego sha l
  [ -d "$dir" ] || rojo "el paso que lo arranca no dejo nada en $dir"
  inicio=$(cat "$dir/inicio" 2>/dev/null)
  [[ "$inicio" =~ ^[0-9]{1,12}$ ]] || rojo "no se sabe cuando arranco"
  llego=$(ahora)
  while [ ! -e "$dir/resultado" ]; do
    if ! vivo; then
      # pudo acabar entre las dos miradas
      [ -e "$dir/resultado" ] && break
      rojo "el proceso murio (o no llego a arrancar) sin dejar resultado"
    fi
    [ $(( $(ahora) - inicio )) -le "$TOPE" ] || rojo "colgado: pasa de $TOPE s y no ha acabado"
    sleep 1
  done

  sha=$(git rev-parse HEAD) || rojo "no se pudo leer el commit de esta corrida"
  mapfile -t l < "$dir/resultado" || rojo "no se pudo leer su resultado"
  [ "${#l[@]}" -eq 5 ] && [ "${l[4]}" = fin ] || rojo "su resultado esta vacio o cortado (${#l[@]} lineas)"
  [ "${l[0]}" = "corrida=$corrida" ] || rojo "su resultado es de otra corrida (${l[0]}, esta es $corrida)"
  [ "${l[1]}" = "sha=$sha" ] || rojo "su resultado es de otro commit (${l[1]}, este es $sha)"
  [[ "${l[2]}" =~ ^rc=[0-9]{1,3}$ ]] || rojo "su resultado no trae un rc (${l[2]})"
  [[ "${l[3]}" =~ ^segundos=[0-9]{1,6}$ ]] || rojo "su resultado no dice cuanto tardo (${l[3]})"
  [ "$(( 10#${l[3]#segundos=} ))" -le "$TOPE" ] || rojo "tardo ${l[3]#segundos=} s y el tope es $TOPE"

  registro
  echo "K15 tardo ${l[3]#segundos=} s, solapado con las pruebas; este paso espero $(( $(ahora) - llego )) s"
  [ "${l[2]}" = "rc=0" ] || exit 1
}

# ---- cierra ---------------------------------------------------------------------------------

cierra() {
  local a rc=0
  mata || rc=1
  for a in main pr; do
    [ -e "$dir/$a" ] && { git worktree remove --force "$dir/$a" >/dev/null 2>&1 || true; }
  done
  rm -rf "$dir"
  exit "$rc"
}

case "${1:-}" in
  lanza|mide|recoge|cierra) "$1" ;;
  *) echo "uso: ci_k15.sh lanza|recoge|cierra"; exit 2 ;;
esac

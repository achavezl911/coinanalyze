#!/usr/bin/env bash
# corre.sh BRAZO ESTUDIO · corre los programas de un estudio en un brazo (ver prepara.py). Nada se escribe fuera de REP2_ARBOL y REP2_DATOS.
# Dos carriles de un hilo (duckdb, hasta 6) y como mucho 5 GB: el servidor es compartido.
set -euo pipefail
AQUI="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BRAZO=$1
ESTUDIO=$2
export REP2_ARBOL="${REP2_ARBOL:-/home/impl/scripts-rep2/arbol}" REP2_DATOS="${REP2_DATOS:-/datos/investigacion/trading12/rep2}"
VIEJAS=/datos/investigacion/trading12
S="$REP2_ARBOL/$BRAZO/investigacion/2026-12-trading12/$ESTUDIO/scripts"
LOG="$REP2_ARBOL/$BRAZO/$ESTUDIO.log"
: > "$LOG"
case "$BRAZO" in
  viejo) export REP2_V2="$REP2_DATOS/v2-viejo" REP2_MESES=0 ;;
  completo) export REP2_V2=/datos/derivados/v2 REP2_MESES=0 ;;
  estricto) export REP2_V2=/datos/derivados/v2 REP2_MESES=2 ;;
  *) export REP2_V2=/datos/derivados/v2 REP2_MESES=1 ;;
esac
py() {
  local ini=$SECONDS rc=0
  bash "$AQUI/py.sh" "$S/$1" "${@:2}" >> "$LOG.$1" 2>&1 || rc=$?
  echo "$BRAZO $ESTUDIO $* rc=$rc s=$((SECONDS - ini))" | tee -a "$LOG"
  return "$rc"
}
# carriles A B: dos listas de guiones «nombre:arg» a la vez; falla si falla cualquiera
carriles() {
  carril() { local x; for x in $1; do py ${x//:/ } || return 1; done; }
  carril "$1" & local a=$!
  carril "$2" & local b=$!
  local rc=0
  wait "$a" || rc=1
  wait "$b" || rc=1
  return "$rc"
}

case "$ESTUDIO" in
tbalc)
  export TBAL_DATOS="$REP2_DATOS/$BRAZO/tbalc"
  mkdir -p "$TBAL_DATOS/tmp"
  if [ "$BRAZO" = viejo ]; then
    ln -sfn "$VIEJAS/tbalc/min" "$TBAL_DATOS/min"        # la rejilla de entonces; d1_hist.npz se rehace desde la cinta de antes
  elif [ "$BRAZO" = nuevo ]; then
    py rejilla.py
  else                                                    # los exploratorios: la misma rejilla e histograma de «nuevo»
    ln -sfn "$REP2_DATOS/nuevo/tbalc/min" "$TBAL_DATOS/min"
    ln -sfn "$REP2_DATOS/nuevo/tbalc/d1_hist.npz" "$TBAL_DATOS/d1_hist.npz"
  fi
  py d1_umbral.py --usado
  if [ "$BRAZO" != estricto ]; then
    if [ "$BRAZO" = viejo ]; then
      carriles "d3_vigencia.py a_ballena.py e_continua.py confirma.py:usado" "d2_absorcion.py t49.py t48.py a_explora.py mapas_datos.py"
      py c_tamanos.py                                     # pesa el mapas.json que deja mapas_datos.py
      py corrige_oi.py
    elif [ "$BRAZO" = nuevo ]; then
      carriles "d3_vigencia.py a_ballena.py e_continua.py confirma.py:usado" "d2_absorcion.py t49.py t48.py a_explora.py mapas_datos.py"
      py c_tamanos.py                                     # pesa el mapas.json que deja mapas_datos.py
    else
      carriles "a_ballena.py e_continua.py" "t49.py d2_absorcion.py"
    fi
    py hipotesis.py
  fi ;;
tdisc)
  export TDISC_SALIDA="$REP2_DATOS/$BRAZO/tdisc"
  mkdir -p "$TDISC_SALIDA"
  if [ "$BRAZO" = viejo ]; then ln -sfn "$VIEJAS/tdisc/base" "$TDISC_SALIDA/base"; else py base.py; fi
  py t52.py avisos
  py t52.py
  bash "$AQUI/py.sh" "$AQUI/usado_t52.py" "$S" >> "$LOG.usado" 2>&1 && echo "$BRAZO tdisc usado rc=0" | tee -a "$LOG" ;;
t52a)
  export TDISC_SALIDA="$REP2_DATOS/$BRAZO/tdisc" TDISC_SCRIPTS="$REP2_ARBOL/$BRAZO/investigacion/2026-12-trading12/tdisc/scripts"
  py cinta.py sigma
  py cinta.py frecuencia ;;
tctxc)
  if [ "$BRAZO" = viejo ]; then
    export TCTX_DATOS="$VIEJAS/tctx"
  else
    export TCTX_DATOS="$REP2_DATOS/nuevo/tctx"            # «con» y «nuevo» comparten rejilla: el OI de la cinta va en dos columnas aparte
    if [ "$BRAZO" = nuevo ]; then
      mkdir -p "$TCTX_DATOS"
      for f in "$VIEJAS"/tctx/s1_*.npz; do ln -sfn "$f" "$TCTX_DATOS/$(basename "$f")"; done  # segundos: salen de las operaciones crudas, no de la cinta
      py base.py
    fi
  fi
  carriles "q54.py robustez.py" "q56.py b_estacional.py" ;;
esac
echo "$BRAZO $ESTUDIO hecho" | tee -a "$LOG"

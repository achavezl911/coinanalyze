#!/bin/bash
# Banco del guardian (Fase 1 PR 9, T4 B) en 143: un colector como unidad TRANSITORIA de systemd con las MISMAS
# propiedades [Service] de su fichero de unidad (WatchdogSec, NotifyAccess, WatchdogSignal y RestartSec incluidos),
# contra una base de banco propia y SOLO fuentes publicas sin clave.
#
#   tools/banco_guardian.sh prepara                  crea la base del banco con sql/schema.sql
#   tools/banco_guardian.sh start <servicio> [arbol] ingest ws scalp daily orderflow libro (arbol: el repo)
#   tools/banco_guardian.sh status [servicio...]     estado, NRestarts, ultimo WATCHDOG=1 y edad del latido
#   tools/banco_guardian.sh stop [servicio...]       para y olvida las unidades (sin argumento: todas)
#   tools/banco_guardian.sh limpia                   stop de todas, borra la base y el directorio del banco
#
# Las 24 h de orderflow y libro:  prepara; start orderflow; start libro; status cada hora (NRestarts debe seguir
# en 0 y la edad del latido por debajo de 180 s); al acabar, limpia.
#
# Lo que cambia respecto a la unidad de 140, y nada mas: User/Group (BANCO_USER, con rol en el Postgres local),
# WorkingDirectory (el arbol), EnvironmentFile (el del banco) y el python del ExecStart, que va con -S y PYTHONPATH
# para que el .venv editable no mande `import app` a otro arbol. Fuentes: HTTP(S)_PROXY a un puerto muerto, y
# NO_PROXY solo para los websockets publicos: ningun REST sale de 143 (la IP es la de 140); ingest y daily ven su
# fuente caida. BANCO_SIN_ENTRADA=1 deja tambien los websockets sin proxy valido: ninguna entrada.
set -u
BANCO_DIR=${BANCO_DIR:-/var/tmp/banco-guardian}
BANCO_DB=${BANCO_DB:-coinalyze_banco_guardian}
BANCO_USER=${BANCO_USER:-root}
BANCO_PY=${BANCO_PY:-/srv/coinanalyze/repo/.venv/bin/python}
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd) || exit 9
WS_PUBLICOS=stream.binance.com,fstream.binance.com,stream.bybit.com,ws.okx.com,ws.bitget.com,www.deribit.com
WS_PUBLICOS=$WS_PUBLICOS,advanced-trade-ws.coinbase.com,ws-feed.exchange.coinbase.com
SERVICIOS="ingest ws scalp daily orderflow libro"

unidad() { echo "banco-guardian-$1"; }
fichero() {  # el fichero de unidad del servicio en el arbol $2
  local f
  for f in "$2/deploy/systemd/coinalyze-$1.service" "$2/deploy/140/coinalyze-$1.service"; do
    [ -f "$f" ] && { echo "$f"; return 0; }
  done
  return 1
}

entorno() {  # el EnvironmentFile del banco: Postgres por socket, 1 simbolo, REST a un puerto muerto
  local f="$BANCO_DIR/banco.env" ws=$WS_PUBLICOS
  [ "${BANCO_SIN_ENTRADA:-0}" = 1 ] && { f="$BANCO_DIR/banco-sin-entrada.env"; ws=localhost; }
  {
    echo "PG_HOST=/run/postgresql"; echo "PG_PORT=5432"; echo "PG_DB=$BANCO_DB"; echo "PG_USER=$BANCO_USER"
    echo "SYMBOLS=BTCUSDT_PERP.A"; echo "LOG_LEVEL=INFO"
    # Fuente de mentira para ingest y daily: clave falsa contra un puerto muerto (nunca sale de 143).
    echo "API_KEY=banco-sin-clave"; echo "COINALYZE_BASE_URL=http://127.0.0.1:9"
    echo "HTTP_PROXY=http://127.0.0.1:9"; echo "HTTPS_PROXY=http://127.0.0.1:9"; echo "NO_PROXY=$ws"
  } > "$f"
  echo "$f"
}

start() {
  local s=$1 arbol=${2:-$REPO} u f env site linea exec=""
  u=$(unidad "$s"); arbol=$(cd "$arbol" && pwd) || return 2
  f=$(fichero "$s" "$arbol") || { echo "sin fichero de unidad para $s en $arbol" >&2; return 2; }
  mkdir -p "$BANCO_DIR"; env=$(entorno)
  site=$("$BANCO_PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])') || return 2
  local props=(-p "Environment=PYTHONPATH=$arbol:$site")
  while IFS= read -r linea; do
    case "$linea" in
      ''|'#'*|';'*) ;;
      ExecStart=*) exec=${linea#ExecStart=}; exec=${exec//\/opt\/coinalyze\/current\/.venv\/bin\/python/$BANCO_PY -S} ;;
      User=*) props+=(-p "User=$BANCO_USER") ;;
      Group=*) props+=(-p "Group=$(id -gn "$BANCO_USER")") ;;
      WorkingDirectory=*) props+=(-p "WorkingDirectory=$arbol") ;;
      EnvironmentFile=*) props+=(-p "EnvironmentFile=$env") ;;
      *) props+=(-p "$linea") ;;
    esac
  done < <(awk '/^\[Service\]/{s=1; next} /^\[/{s=0} s' "$f")
  [ -n "$exec" ] || { echo "sin ExecStart en $f" >&2; return 2; }
  date -u +%s > "$BANCO_DIR/$u.inicio"
  # shellcheck disable=SC2086  # el ExecStart se parte en palabras como lo haria systemd
  systemd-run --quiet --unit="$u" "${props[@]}" $exec || return 3
  echo "$u arrancada: $f -> $exec"
}

lista() { if [ $# -gt 0 ]; then echo "$@"; else echo "$SERVICIOS"; fi; }

status() {
  local s u
  for s in $(lista "$@"); do
    u=$(unidad "$s")
    [ "$(systemctl show -p LoadState --value "$u")" = loaded ] || continue
    systemctl show -p ActiveState -p SubState -p MainPID -p NRestarts -p ExecMainCode -p ExecMainStatus \
      -p WatchdogTimestamp -p ActiveEnterTimestamp "$u" | paste -sd' ' | sed "s/^/$u /"
    psql -X -q -At -d "$BANCO_DB" -c "SELECT '  latido '||service||' '||status||' hace '||
      round(extract(epoch FROM clock_timestamp()-updated_at))||' s' FROM pipeline_heartbeat
      WHERE service='$s' OR service LIKE '$s:%' ORDER BY 1"
  done
}

stop() {
  local s u
  for s in $(lista "$@"); do
    u=$(unidad "$s")
    systemctl stop "$u" 2>/dev/null
    systemctl reset-failed "$u" 2>/dev/null
    rm -f "$BANCO_DIR/$u.inicio"
  done
  return 0
}

case "${1:-}" in
  prepara)
    createdb "$BANCO_DB" || exit 3
    psql -X -q -v ON_ERROR_STOP=1 -d "$BANCO_DB" -f "$REPO/sql/schema.sql" > /dev/null || exit 3
    echo "base $BANCO_DB con esquema" ;;
  start) shift; [ $# -ge 1 ] || exit 2; start "$@" ;;
  status) shift; status "$@" ;;
  stop) shift; stop "$@" ;;
  limpia)
    # Remate R1 (F-6): solo se borra una base de banco; con otro BANCO_DB, rc 2 sin parar ni borrar nada.
    case "$BANCO_DB" in
      *banco_guardian*|aud_guard*) ;;
      *) echo "limpia: BANCO_DB=$BANCO_DB no es una base de banco; no borro nada" >&2; exit 2 ;;
    esac
    stop; dropdb --if-exists "$BANCO_DB"
    case "$BANCO_DIR" in */banco-guardian*) rm -rf "$BANCO_DIR" ;; esac
    echo limpio ;;
  *) sed -n '2,13p' "$0"; exit 2 ;;
esac

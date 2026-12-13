#!/bin/bash -p
# mide.sh INSTANTE (epoch o fecha UTC) [--tope SEGUNDOS] [--puerto N]
# Horizonte = primera observación positiva. Los ts de mercado y de apertura
# de vela prueban frescura, no indican cuándo apareció la fila en la base.
# Cada sonda dispone de 450 s desde la invocación, como el smoke del despliegue.
set -euo pipefail
uso() { echo 'Uso: mide.sh INSTANTE [--tope SEGUNDOS] [--puerto N]' >&2; exit 2; }
[[ -n ${1-} ]] || uso
inicio=$1
if [[ ! $inicio =~ ^[0-9]+$ ]]; then inicio=$(date -u -d "$inicio" +%s) || uso; fi
shift
puerto=5432 tope=450 listo='' inventario=0
while (( $# )); do
    case $1 in
        --puerto) puerto=${2-} ;;
        --tope) tope=${2-} ;;
        --listo) listo=${2-} ;; # reinicia_pg ya observó Postgres antes del SQL
        --unidades) inventario=1; shift; break ;;
        *) uso ;;
    esac
    (( $# >= 2 )) || uso
    shift 2
done
[[ $puerto =~ ^[1-9][0-9]*$ && $tope =~ ^[1-9][0-9]*$ && $listo =~ ^[0-9]*$ ]] || uso
if (( ! inventario )); then
    # En frío se esperan las unidades habilitadas, no los oneshot de sus timers.
    lista=$(systemctl list-unit-files --type=service,timer --state=enabled,enabled-runtime --no-legend --no-pager 'coinalyze-*')
    while read -r unidad _; do
        if [[ -n $unidad ]]; then set -- "$@" "$unidad"; fi
    done <<< "$lista"
fi

# Mismo destino, cabecera privada y status que scripts/smoke_test.sh.
# La cabecera viaja por stdin, nunca en los argumentos de curl.
salud() {
    local entorno=${COINOP_RAIZ-}/etc/coinalyze/coinalyze.env
    if [[ -f $entorno ]]; then
        # shellcheck disable=SC1090
        source "$entorno"
    fi
    local cabecera=${API_INTERNAL_TOKEN:+X-Internal-Token: $API_INTERNAL_TOKEN}
    unset API_INTERNAL_TOKEN
    curl --fail --silent --max-time "$limite" -H @- http://127.0.0.1:8000/api/healthz <<< "$cabecera" |
        python3 -I -c 'import json,sys; sys.exit(json.load(sys.stdin).get("status") != "ok")'
}
fila() {
    local respuesta
    respuesta=$(timeout "$limite" runuser -u postgres -- psql -XAtq -v ON_ERROR_STOP=1 -p "$puerto" -d coinalyze \
        -c "SELECT EXISTS (SELECT 1 FROM $1 WHERE ts > to_timestamp($inicio) AND ts <= now() $2)") || return 1
    [[ $respuesta == t ]]
}
comprueba() {
    case $1 in
        Postgres) runuser -u postgres -- pg_isready -q -t "$limite" -p "$puerto" -d coinalyze ;;
        healthz) salud ;;
        cinta) fila orderflow_cinta "AND symbol IN ('BTC','ETH','SOL')" ;;
        libro) fila libro_foto "AND symbol IN ('BTC','ETH','SOL')" ;;
        velas_1min) fila ohlcv "AND interval = '1min'" ;;
        *) timeout "$limite" systemctl is-active --quiet "$1" ;;
    esac
}
muestra() {
    printf '%-42s %-21s %s\n' "$1" "$(date -u -d "@$2" +%FT%TZ)" "$(($2 - inicio))"
}
espera() {
    local nombre=$1 limite
    while (( SECONDS < tope )); do
        limite=$((tope - SECONDS))
        if (( limite > 5 )); then limite=5; fi
        if comprueba "$nombre" 2>/dev/null; then
            muestra "$nombre" "$(date -u +%s)"
            return
        fi
        if (( SECONDS < tope )); then sleep 1; fi
    done
    printf '%-42s %-21s %s\n' "$nombre" TOPE "$tope"
    return 1
}
# Sondeos independientes: una API lenta no retrasa la hora de la primera foto.
pids=()
sondea() { espera "$@" & pids+=("$!"); }
printf '%-42s %-21s %s\n' horizonte 'hora UTC' segundos
SECONDS=0
if [[ -n $listo ]]; then muestra Postgres "$listo"; else sondea Postgres; fi
for horizonte in "$@" healthz cinta libro velas_1min; do sondea "$horizonte"; done
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
exit "$rc"

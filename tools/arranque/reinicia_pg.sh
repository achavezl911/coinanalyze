#!/bin/bash -p
# reinicia_pg.sh [--ensayo] [--conf FICHERO | --quita NOMBRE] [--sql SENTENCIA]...
# Banco sin root: COINOP_RAIZ, dobles de systemctl y runuser en PATH,
# --cluster 17/prueba --puerto 55432. --tope limita la espera de Postgres (60 s).
set -euo pipefail
umask 077
rechaza() { echo "reinicia_pg: $*" >&2; exit 2; }

raiz=${COINOP_RAIZ-}
dueno=(-o postgres -g postgres)
if [[ -v COINOP_RAIZ ]]; then
    bin=${PATH%%:*}
    [[ $EUID != 0 && $raiz == /* && $raiz != / && -d $raiz && $(readlink -f "$raiz") == "$raiz" &&
       $bin == /* && -x $bin/systemctl && -x $bin/runuser && ! $bin -ef /usr/bin && ! $bin -ef /usr/sbin ]] ||
        rechaza 'raíz de prueba inválida'
    dueno=()
else
    [[ $EUID == 0 ]] || rechaza 'se requiere root'
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin
fi

ensayo=0 cluster=17/main puerto=5432 tope=60 fuente='' quita=
sql=()
while (( $# )); do
    case $1 in
        --ensayo) ensayo=1; shift; continue ;;
        --conf) fuente=${2-} ;;
        --quita)
            [[ -z $quita ]] || rechaza '--quita repetido'
            quita=${2-} ;;
        --sql) sql+=("${2-}") ;;
        --cluster) cluster=${2-} ;;
        --puerto) puerto=${2-} ;;
        --tope) tope=${2-} ;;
        *) rechaza "opción desconocida $1" ;;
    esac
    [[ -n ${2-} ]] || rechaza "falta valor de $1"
    shift 2
done
[[ $cluster =~ ^[0-9]+/[a-zA-Z0-9_]+$ && $puerto =~ ^[1-9][0-9]{0,4}$ && $puerto -le 65535 &&
   $tope =~ ^[1-9][0-9]*$ ]] || rechaza 'cluster, puerto o tope inválido'

[[ -z $fuente || -z $quita ]] || rechaza '--conf y --quita incompatibles'
[[ -z $quita || $quita =~ ^[0-9]{2}-coinalyze-[a-z0-9-]+\.conf$ ]] || rechaza 'nombre inválido'

conf=$raiz/etc/postgresql/$cluster/conf.d
pg=postgresql@${cluster/\//-}
cerrojo=$raiz/run/lock/deploy-coinalyze.lock
aqui=$(dirname "$(readlink -f "$0")")
nombre=${quita:-${fuente##*/}}
destino=$conf/$nombre
[[ -f $aqui/mide.sh && ! -L $aqui/mide.sh ]] || rechaza 'medidor inválido'
[[ -d $conf && $(readlink -f "$conf") == "$conf" ]] || rechaza 'conf.d inválido'
if [[ -n $fuente ]]; then
    [[ $fuente == *.conf && -f $fuente && ! -L $fuente && ! -L $destino &&
       ( ! -e $destino || -f $destino ) ]] || rechaza 'configuración inválida'
fi

# El servicio de copia es oneshot y figura como activating mientras trabaja.
sin_copia() {
    local estado
    estado=$(systemctl show -p ActiveState --value coinalyze-backup.service) || return 1
    [[ $estado == inactive || $estado == failed ]]
}
hora=$(date -u +%H%M)
[[ $hora =~ ^[0-9]{4}$ ]] || rechaza 'hora inválida'
hhmm=$((10#$hora))
if (( (hhmm >= 915 && hhmm < 1000) || (hhmm >= 2300 && hhmm < 2350) ||
      (hhmm >= 140 && hhmm < 240) || (hhmm >= 1340 && hhmm < 1440) )); then
    rechaza "franja protegida $hora UTC"
fi
sin_copia || rechaza 'copia activa o estado desconocido'
[[ ! -L $cerrojo && ( ! -e $cerrojo || -f $cerrojo ) ]] || rechaza 'cerrojo inválido'
exec 8<"$conf"
flock -n 8 || rechaza 'conf.d ocupado'
if [[ -n $quita ]]; then
    [[ -f $destino && ! -L $destino ]] || rechaza 'configuración ausente o inválida'
fi
if [[ -f $cerrojo ]] || (( ! ensayo )); then
    exec 9>>"$cerrojo"
    flock -n 9 || rechaza 'despliegue o reinicio en curso'
fi
if [[ -z $raiz ]]; then
    [[ $aqui -ef /opt/coinalyze/current/tools/arranque ]] || rechaza 'ha cambiado el release'
fi

consulta() { runuser -u postgres -- psql -XAtq -v ON_ERROR_STOP=1 -p "$puerto" -d "$1" -c "$2"; }
valida() {
    local errores fila config comprobar=0
    # PG17 señala el valor anterior que vuelve a regir al quitar el fichero.
    # Si el ajuste desaparece por completo, el aviso no tiene fichero ni línea.
    # El parser de arranque (-C) distingue estos avisos de un valor inválido.
    local ajuste='(shared_buffers|shared_preload_libraries|pg_stat_statements\.max)'
    local cambio="^[^|]*[|]${ajuste}[|][0-9]+[|]setting could not be applied$"
    local ausente="^[|][|][|]parameter \"$ajuste\" cannot be changed without restarting the server$"
    errores=$(consulta postgres "SET lc_messages = 'C';
        SELECT sourcefile, name, sourceline, error FROM pg_file_settings WHERE error IS NOT NULL")
    while IFS= read -r fila; do
        [[ -n $fila ]] || continue
        if [[ $fila =~ $cambio && ( -n $quita || $fila == "$destino|"* ) ]] ||
           [[ -n $quita && $fila =~ $ausente ]]; then
            comprobar=1
        else
            echo "$fila" >&2
            return 1
        fi
    done <<< "$errores"
    if (( comprobar )); then
        config=$(consulta postgres 'SHOW config_file')
        runuser -u postgres -- "/usr/lib/postgresql/${cluster%/*}/bin/postgres" \
            -D "${config%/*}" -c "config_file=$config" -C shared_buffers >/dev/null
    fi
}
espera_pg() {
    local fin=$((SECONDS + tope))
    until runuser -u postgres -- pg_isready -q -t 1 -p "$puerto" -d coinalyze; do
        (( SECONDS < fin )) || return 1
        sleep 1
    done
}
paso() {
    echo "$*"
    # Un postmaster iniciado por el banco tampoco debe heredar los cerrojos.
    if (( ! ensayo )); then "$@" 8<&- 9>&-; fi
}
unidades() {
    local accion=$1
    shift
    if (( $# )); then paso systemctl "$accion" "$@"; fi
}
arranca() {
    local fallo=0 u hasta
    unidades start "${servicios[@]}" || fallo=1
    if [[ -n $desde ]] && (( ! ensayo )); then
        if (( fallo )); then hasta='arranque sin confirmar'; else hasta=$(date -u +%FT%T.%NZ); fi
        # data_gap exige evidencia por símbolo, mercado y fuente. El arranque de
        # libro y orderflow ya declara collector_outage por minuto sin cobertura.
        for u in "${servicios[@]}"; do
            case ${u#coinalyze-} in
                orderflow.service|libro.service|ws.service|scalp.service|ingest.service|daily.service)
                    echo "Aviso data_gap $u [$desde, $hasta) ventana de parada, sin inserción genérica" ;;
            esac
        done
    fi
    unidades start "${timers[@]}" || fallo=1
    return "$fallo"
}

# Solo se sustituye una entrada. Reponerla conserva el directorio bloqueado
# y todos los demás ficheros, incluidos los que no participan en include_dir.
modificado=0 parando=0 desde='' copia=
restaura() {
    echo "Falló $fase" >&2
    if (( modificado )); then
        echo "Restaurando conf.d desde $copia" >&2
        if [[ -f $copia/conf.d/$nombre ]]; then
            cp -aT "$copia/conf.d/$nombre" "$copia/anterior" &&
                mv -fT "$copia/anterior" "$destino" || echo 'Error al restaurar configuración' >&2
        else
            mv -T "$destino" "$copia/rechazado" || echo 'Error al retirar configuración' >&2
        fi
    fi
    if (( parando )); then
        if [[ -n $desde ]]; then
            paso systemctl restart "$pg" && espera_pg || echo 'Falló la recuperación de Postgres' >&2
            arranca || echo 'Falló la recuperación de unidades' >&2
        else
            unidades start "${timers[@]}" || echo 'Falló la recuperación de timers' >&2
        fi
    fi
}
salir() {
    local rc=$?
    set +e
    if (( rc )); then restaura; rc=1; fi
    if [[ -n $copia ]]; then
        # Bajo el cerrojo de conf.d, una vez terminada la posible restauración.
        find "${conf%/*}" -maxdepth 1 -type d -name 'conf.d.antes-*' -printf '%T@ %p\0' |
            sort -zrn | tail -z -n +4 | cut -z -d ' ' -f2- | xargs -0r rm -rf -- || rc=1
    fi
    exit "$rc"
}
trap salir EXIT
trap 'exit 1' HUP INT TERM

fase='la copia de conf.d'
echo "Copia de $conf"
if (( ! ensayo )); then
    copia=$(mktemp -d "$conf.antes-XXXXXXXX")
    cp -aT "$conf" "$copia/conf.d"
    echo "Copia en $copia"
fi
if [[ -n $fuente ]]; then
    fase='la instalación'
    echo "Instalar $fuente en $destino (postgres:postgres 0644)"
    if (( ! ensayo )); then
        COINOP_DUENO=postgres:postgres install "${dueno[@]}" -m 0644 -T "$fuente" "$copia/nuevo"
        modificado=1
        mv -fT "$copia/nuevo" "$destino"
    fi
elif [[ -n $quita ]]; then
    fase='la retirada'
    echo "Quitar $destino"
    if (( ! ensayo )); then
        modificado=1
        rm -- "$destino"
    fi
fi
fase='la validación de pg_file_settings'
echo 'Validando pg_file_settings de los ficheros en disco'
valida

fase='el inventario de unidades'
activas=$(systemctl list-units --type=timer,service --state=active --plain --no-legend --no-pager 'coinalyze-*')
timers=() servicios=()
while read -r u _; do
    case $u in
        coinalyze-*.timer) timers+=("$u") ;;
        coinalyze-*.service) servicios+=("$u") ;;
    esac
done <<< "$activas"

fase='la parada de unidades'
parando=$((1 - ensayo))
unidades stop "${timers[@]}"
sin_copia || { echo 'La copia empezó durante la validación' >&2; exit 1; }
desde=$(date -u +%FT%T.%NZ)
unidades stop "${servicios[@]}"
fase='el reinicio de Postgres'
inicio=$(date -u +%s)
paso systemctl restart "$pg"
fase='la espera de Postgres'
echo "Esperar Postgres listo (tope ${tope}s)"
if (( ! ensayo )); then espera_pg; fi
listo=$(date -u +%s)
fase='la ejecución de SQL'
for sentencia in "${sql[@]}"; do paso consulta coinalyze "$sentencia"; done

fase='el arranque de unidades'
modificado=0 parando=0
arranca
fase='la medición de arranque'
paso /bin/bash -p "$aqui/mide.sh" "$inicio" --puerto "$puerto" --listo "$listo" --unidades "${servicios[@]}" "${timers[@]}"

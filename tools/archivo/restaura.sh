#!/bin/bash
# restaura.sh · UNA HORA (O UN MES DE signal_*) DEL ARCHIVO DE VUELTA A UNA BASE: zcat | COPY FROM STDIN, en una transaccion.
#   restaura.sh <fichero .tsv.gz del archivo> <dsn de la base destino> [MANIFIESTO.tsv]
#   restaura.sh --mes <fichero de cualquier version de un mes de signal_*> <dsn> [MANIFIESTO.tsv]
# Una hora puede tener varias versiones (archiva.sh la repite entera si la base crecio): se carga UNA, la ultima, sea cual sea
# el fichero que se pida. La ultima es la de su ultima linea del manifiesto; sin manifiesto, la mayor de la carpeta.
# --mes: todas las versiones del mes (v1..vN, en la carpeta del fichero), de la mas nueva a la mas vieja; de cada una entra
# solo la fila cuya clave no esta ya: cada fila queda con el valor de su version mas nueva y no se pierde ninguna.
# La tabla, la hora y la version salen del nombre (<tabla>-AAAAMMDDTHHZ[.vN].tsv.gz, como lo escribe archiva.sh); la
# columna de tiempo y el tramo (hora o mes), de `archiva.sh tramo` (junto a este guion). Con el manifiesto, antes de
# cargar: su linea N de esa tabla y hora existe, el sha256 del fichero es el suyo y sus filas las del fichero.
# Las signal_* se restauran en orden de dependencia: signal_observation y signal_outcome antes que sus hijas.
# LA BASE DESTINO tiene que traer la tabla con las columnas EN EL ORDEN EN QUE 140 LAS TENIA AL ARCHIVAR: el fichero es
# COPY de `SELECT *`, sin cabecera. Una base nueva sale de sql/schema.sql del commit que 140 tenia desplegado ese dia
# (el sha esta en el deploy.log de 140); el guion compara el numero de columnas y para si no cuadra, pero un ORDEN
# distinto con el mismo numero solo lo caza un tipo que no casa. Si la tabla es particionada y falta la particion del
# dia, la crea ensure_temporal_partitions() de esa misma base. No borra nada: si la hora ya estaba, la clave primaria
# rechaza la carga entera y no entra ni una fila. orderflow_cinta no tiene clave: si la hora ya tiene alguna fila, no se carga.
# TODO O NADA (Z5-01): una sola transaccion, tambien con --mes y sus N versiones. DENTRO de ella se comprueba que el tramo
# crece justo en las filas cargadas, o sea que la fecha de cada fila es del tramo; si algo no cuadra, sale con error y el
# destino queda como estaba. Va en REPEATABLE READ: lo que otro escriba a la vez no entra en ese recuento. El COMMIT es la
# ultima linea que recibe psql: si algo muere antes (zcat, psql o este guion), no se confirma.
# SECUENCIAS (Z5-02): los ids vienen del fichero y no gastan la secuencia de su columna. Antes del COMMIT, la de cada columna
# de identidad de la tabla (las que diga el catalogo) sigue por encima del mayor id; nunca retrocede. Es ALTER SEQUENCE y
# no setval porque se deshace con la transaccion. En esas tablas, y solo en ellas, los demas escritores esperan a que acabe
# la carga (LOCK ... SHARE ROW EXCLUSIVE); leer se puede.
# NO DEJA SESIONES ATRAS (L52-R): un psql parado en COPY retiene todo CREATE y DROP DATABASE del servidor. `vigila`, que le
# pasa la carga a psql, mira cada segundo (y al momento si muere este guion). Corta si este guion muere, si lo que lee el
# fichero lleva parado mas de ENTRADA_PARADA_MAX_S con psql esperando, o si el trabajo entero lleva ese rato suspendido
# (Ctrl-Z): mata a psql y a quien lee, y nada se confirma. La base mira a su vez cada segundo si su cliente sigue ahi, tambien
# mientras trabaja o espera un candado (client_connection_check_interval, desde Postgres 14).
set -euo pipefail
# Segundos sin recibir NADA del fichero mientras psql espera. Un disco dormido arranca en unos 15 s; una orden perdida agota
# los 30 s del nucleo y se reintenta: 120 s son cuatro de esas esperas. Lo que tarda la base en tragar no cuenta.
ENTRADA_PARADA_MAX_S=${ENTRADA_PARADA_MAX_S:-120}
[[ $ENTRADA_PARADA_MAX_S =~ ^[1-9][0-9]{0,5}$ ]] || { echo "ENTRADA_PARADA_MAX_S no son segundos enteros: $ENTRADA_PARADA_MAX_S" >&2; exit 2; }
for x in python3 setpriv; do command -v $x > /dev/null || { echo "falta $x: sin el no puedo vigilar la carga, no empiezo" >&2; exit 2; }; done
mes=; [ "${1:-}" = --mes ] && { mes=1; shift; }
[ $# -ge 2 ] || { echo "uso: restaura.sh [--mes] <fichero.tsv.gz> <dsn> [MANIFIESTO.tsv]" >&2; exit 2; }
dsn=$2; m=${3:-}
n=$(basename "$1" .tsv.gz); v=1
if [[ $n =~ \.v([0-9]+)$ ]]; then v=${BASH_REMATCH[1]}; n=${n%.v*}; fi
tabla=${n%-*}; s=${n##*-}
[[ $s =~ ^[0-9]{8}T[0-9]{2}Z$ ]] || { echo "el nombre no es <tabla>-AAAAMMDDTHHZ[.vN].tsv.gz: $1" >&2; exit 2; }
hora="${s:0:4}-${s:4:2}-${s:6:2}T${s:9:2}:00:00Z"
IFS=$'\t' read -r fuente ts periodo filtro clave <<< "$(bash "$(dirname "$0")/archiva.sh" tramo "$tabla" "$hora")"
[[ ($periodo = '1 hour' && -z $mes) || ($periodo = '1 month' && ${hora:8} = 01T00:00:00Z) ]] \
  || { echo "el nombre no casa con el tramo de $tabla ($periodo): $1" >&2; exit 2; }
sql() { psql "$dsn" -X -A -t -q -v ON_ERROR_STOP=1 -c "SET TIME ZONE 'UTC'" -c "$1"; }
cols=$(sql "SELECT count(*) FROM pg_attribute WHERE attrelid = '$tabla'::regclass AND attnum > 0 AND NOT attisdropped")
versiones=$v
if [ "$periodo" = '1 hour' ]; then
  if [ -n "$m" ]; then ultima=$(grep -c -P "^$tabla\t$hora\t" "$m") || true
  else ultima=$(ls "$(dirname "$1")" | sed -n -E "s/^$tabla-$s(\.v([0-9]+))?\.tsv\.gz$/\2/p" | sort -n | tail -n 1); fi
  if [ "${ultima:-1}" -gt "$v" ]; then
    versiones=$ultima; echo "$tabla $hora: tiene $ultima versiones; se carga la ultima, no la $v" >&2
  fi
fi
if [ -n "$mes" ]; then  # v1..vN en la carpeta, sin huecos; con el manifiesto, N = sus lineas de esa tabla y mes
  versiones=$(ls "$(dirname "$1")" | grep -c -P "^$tabla-${s}(\.v[0-9]+)?\.tsv\.gz$") || true
  [ -n "$m" ] || [ "$versiones" -gt 0 ] || { echo "ningun fichero de ${hora:0:7} en $(dirname "$1")" >&2; exit 1; }
  [ -z "$m" ] || [ "$(grep -c -P "^$tabla\t$hora\t" "$m")" = "$versiones" ] \
    || { echo "$tabla $hora: $versiones versiones en la carpeta y $(grep -c -P "^$tabla\t$hora\t" "$m") en $m" >&2; exit 1; }
fi
hasta=$((${mes:-0} ? 1 : versiones))
fichero() { echo "$(dirname "$1")/$tabla-$s$([ "$2" = 1 ] || echo ".v$2").tsv.gz"; }
filas_de=()
for ((v = versiones; v >= hasta; v--)); do  # el control de todas las versiones antes de cargar ninguna
  f=$(fichero "$1" $v)
  gzip -t "$f"
  filas=$(zcat "$f" | wc -l); filas_de[v]=$filas
  if [ -n "$m" ]; then
    linea=$(grep -P "^$tabla\t$hora\t" "$m" | sed -n "${v}p") || true
    [ -n "$linea" ] || { echo "$tabla $hora (version $v) no esta en $m" >&2; exit 1; }
    [ "$(cut -f5 <<< "$linea")" = "$(sha256sum < "$f" | cut -c1-64)" ] || { echo "el sha256 no es el del manifiesto: $f" >&2; exit 1; }
    [ "$(cut -f3 <<< "$linea")" = "$filas" ] || { echo "$f trae $filas filas y el manifiesto $(cut -f3 <<< "$linea")" >&2; exit 1; }
  fi
  [ "$filas" = 0 ] || [ "$(zcat "$f" | head -1 | awk -F'\t' '{print NF}')" = "$cols" ] \
    || { echo "el fichero no trae las $cols columnas de $tabla en la base destino" >&2; exit 1; }
done
con_secuencia="attrelid = '$tabla'::regclass AND attnum > 0 AND NOT attisdropped
               AND pg_get_serial_sequence(attrelid::regclass::text, attname) IS NOT NULL"
identidades=$(sql "SELECT count(*) FROM pg_attribute WHERE $con_secuencia")
sin_clave=$(sql "SELECT count(*) = 0 FROM pg_index WHERE indrelid = '$tabla'::regclass AND indisprimary")
carga() {  # $1 = el fichero pedido: el guion entero de psql, con los datos dentro; solo acaba en COMMIT si todo se pudo leer
  local v
  echo "$BASHPID"  # la primera linea es para vigila: a quien matar si la entrada se para
  echo '\o /dev/null'
  echo "SELECT set_config(name, '1s', false) FROM pg_settings WHERE name = 'client_connection_check_interval';"
  echo "SET TIME ZONE 'UTC'; BEGIN ISOLATION LEVEL REPEATABLE READ;"
  # antes de la primera consulta: la foto de REPEATABLE READ se toma con los escritores ya fuera
  [ "$identidades" = 0 ] || echo "LOCK TABLE $tabla IN SHARE ROW EXCLUSIVE MODE;"
  [ -n "$mes" ] || echo "SELECT ensure_temporal_partitions('$hora', 0, 0) FROM pg_class WHERE oid = '$tabla'::regclass AND relkind = 'p';"
  for ((v = versiones; v >= hasta; v--)); do
    echo "SELECT set_config('restaura.antes', count(*)::text, true), set_config('restaura.nuevas', '${filas_de[v]}', true)
          FROM $fuente WHERE $filtro;"
    if [ -z "$mes" ]; then
      [ "$sin_clave" = f ] || echo "DO \$x\$ BEGIN IF current_setting('restaura.antes') <> '0' THEN
              RAISE EXCEPTION '$tabla no tiene clave y esa hora ya tiene % filas: se repetirian', current_setting('restaura.antes');
            END IF; END \$x\$;"
      echo "COPY $tabla FROM STDIN;"
      zcat "$(fichero "$1" "$v")" || exit 1
      echo '\.'
    else  # por una tabla temporal: entra la fila cuya clave no esta (la de una version mas nueva gana)
      echo "CREATE TEMP TABLE r (LIKE $tabla) ON COMMIT DROP;"
      echo "COPY r FROM STDIN;"
      zcat "$(fichero "$1" "$v")" || exit 1
      echo '\.'
      echo "WITH i AS (INSERT INTO $tabla OVERRIDING SYSTEM VALUE SELECT * FROM r ON CONFLICT ($clave) DO NOTHING RETURNING 1)
            SELECT set_config('restaura.nuevas', count(*)::text, true) FROM i;"
      # la fecha de TODAS las filas del fichero, tambien la de las que no entran porque su clave ya estaba
      echo "DO \$x\$ DECLARE n bigint; BEGIN
              SELECT count(*) INTO n FROM ${fuente/#$tabla a/r a} WHERE $filtro;
              IF n <> ${filas_de[v]} THEN RAISE EXCEPTION 'v$v: % de ${filas_de[v]} filas son del tramo', n; END IF;
            END \$x\$;
            DISCARD TEMP;"  # quita r: la version siguiente trae la suya
    fi
    echo "DO \$x\$ DECLARE n bigint; BEGIN
            SELECT count(*) - current_setting('restaura.antes')::bigint INTO n FROM $fuente WHERE $filtro;
            IF n <> current_setting('restaura.nuevas')::bigint THEN
              RAISE EXCEPTION 'v$v: entraron % filas en el tramo y se esperaban %', n, current_setting('restaura.nuevas');
            END IF;
          END \$x\$;"
    echo '\o'
    echo "SELECT $v, current_setting('restaura.nuevas'), current_setting('restaura.antes'), count(*) FROM $fuente WHERE $filtro;"
    echo '\o /dev/null'
  done
  [ "$identidades" = 0 ] || echo "DO \$x\$ DECLARE c record; mayor bigint; sigue bigint; BEGIN
          FOR c IN SELECT a.attname, s.seqrelid::regclass AS sec, s.seqincrement AS paso FROM pg_attribute a JOIN pg_sequence s
                   ON s.seqrelid = pg_get_serial_sequence(a.attrelid::regclass::text, a.attname)::regclass WHERE $con_secuencia LOOP
            EXECUTE format('SELECT max(%I) FROM %s', c.attname, '$tabla'::regclass) INTO mayor;
            EXECUTE format('SELECT CASE WHEN is_called THEN last_value + %s ELSE last_value END FROM %s', c.paso, c.sec) INTO sigue;
            IF mayor >= sigue THEN EXECUTE format('ALTER SEQUENCE %s RESTART WITH %s', c.sec, mayor + 1); END IF;
          END LOOP;
        END \$x\$;"
  echo "COMMIT;"
}
vigila() {  # $@ = la orden psql: le pasa la entrada y no la deja sola. rc: el de psql; 1 si corta la carga
  python3 -I -c '
import os, select, signal, subprocess, sys, time

guion, tope = int(sys.argv[1]), int(sys.argv[2])
psql = lector = parado = None


def corta(porque, rc=1):
    if psql:
        psql.kill()  # la base ve el corte y deshace la transaccion
    try:
        if lector:  # carga y su zcat, aunque esten parados: si no, el guion se quedaria esperandolos
            with open(f"/proc/{lector}/task/{lector}/children") as f:
                for pid in (lector, *map(int, f.read().split())):
                    os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    try:
        os.write(2, f"corto la carga: {porque}\n".encode())
    except OSError:
        pass
    os._exit(rc)


def para(*_):
    global parado
    parado = parado or time.monotonic()


def sigue(*_):
    global parado, visto
    parado, visto = None, time.monotonic()


try:  # pidfd: se entera al momento, tambien si el muerto sigue de zombi
    vivos = [os.pidfd_open(guion), os.pidfd_open(os.getppid())]
except ProcessLookupError:
    corta("el guion ya no esta")
linea = b""
while not linea.endswith(b"\n"):
    b = os.read(0, 1)
    if not b:
        corta("no llego nada que cargar")
    linea += b
lector, visto = int(linea), time.monotonic()
psql = subprocess.Popen(["setpriv", "--pdeathsig", "KILL", *sys.argv[3:]], stdin=subprocess.PIPE)
for s in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
    if signal.getsignal(s) != signal.SIG_IGN:  # con nohup, cerrar el terminal no corta
        signal.signal(s, lambda s, _: corta(f"senal {s}", 128 + s))
signal.signal(signal.SIGTSTP, para)
signal.signal(signal.SIGCONT, sigue)
fin, salida = os.pidfd_open(psql.pid), psql.stdin.fileno()
os.set_blocking(salida, False)
pend, entrada = b"", True
while True:
    p = select.poll()
    for fd in (*vivos, fin):
        p.register(fd, select.POLLIN)
    if pend:
        p.register(salida, select.POLLOUT)
    elif entrada:
        p.register(0, select.POLLIN)
    listos = dict(p.poll(1000))
    if any(fd in listos for fd in vivos):
        corta("ha muerto el guion que la lanzo")
    if fin in listos:
        break
    if salida in listos:
        try:
            pend = pend[os.write(salida, pend):]
        except BlockingIOError:
            pass
        except BrokenPipeError:  # psql ha parado por un error: su rc dira cual
            pend, entrada = b"", False
        visto = time.monotonic()
    elif 0 in listos:
        pend, visto = os.read(0, 1 << 16), time.monotonic()
        if not pend:
            entrada = lector = None
            psql.stdin.close()
    if parado and time.monotonic() - parado > tope:
        corta(f"lleva mas de {tope} s suspendida")
    if entrada and not pend and time.monotonic() - visto > tope:
        corta(f"la entrada lleva mas de {tope} s parada (el disco del fichero no da datos, o quien lo lee esta parado)")
rc = psql.wait()
sys.exit(rc if rc >= 0 else 128 - rc)
' "$$" "$ENTRADA_PARADA_MAX_S" "$@"
}
hechas=$(carga "$1" | vigila psql "$dsn" -X -A -t -q -v ON_ERROR_STOP=1 -f -) \
  || { r=$?; [[ $r = 2 || $r -gt 128 ]] && q="se perdio la conexion con la base: comprobar en ella si entro" || q="no se confirmo nada, la base destino queda como estaba"
       echo "$tabla $hora: $q" >&2; exit 1; }
while IFS='|' read -r v nuevas antes despues; do
  echo "restaurada $tabla $hora v$v: ${filas_de[v]} filas, $nuevas nuevas (el tramo de $periodo tenia $antes en la base y ahora $despues)"
done <<< "$hechas"

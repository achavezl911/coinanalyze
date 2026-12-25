#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

BACKUP_DIR_POR_DEFECTO=/var/backups/coinalyze
BACKUP_DIR=${BACKUP_DIR:-$BACKUP_DIR_POR_DEFECTO}

# ROOT SIEMPRE, salvo para podar un directorio que NO es el de produccion. Respaldar toca
# Postgres y la llave de cifrado, y podar BORRA ficheros: la guarda tiene motivo. Pero si no se
# pudiera podar un directorio de mentira sin ser root, la poda no se podria PROBAR en CI, y un
# test que siempre se salta no guarda nada. La guarda se afina, no se quita.
if [[ $EUID -ne 0 ]]; then
  if [[ ${1:-} != --solo-podar || $BACKUP_DIR == "$BACKUP_DIR_POR_DEFECTO" ]]; then
    echo 'Ejecutar como root.' >&2
    exit 1
  fi
fi
BACKUP_KEY_FILE=${BACKUP_ENCRYPTION_KEY_FILE:-/etc/coinalyze/backup.key}
# 4 y no 14: la historia larga vive en el nodo, que copia cada dia los cifrados con sha256 y manifiesto.
BACKUP_RETENTION_DAYS=${BACKUP_RETENTION_DAYS:-4}
# LOS VOLCADOS PRE-DESPLIEGUE SE PODAN POR CUENTA, NO POR EDAD. El cifrado es la copia de
# seguridad de verdad y se guarda cuatro dias aqui. El pre-despliegue solo sirve para revertir
# el despliegue reciente, asi que basta con el del release activo y el del ultimo intento: los 2
# MAS RECIENTES por mtime. La vida de 3 dias (Alejandro, 2026-09-08) no acotaba nada: con varios
# intentos al dia de ~3.6 GB cada uno, 11 volcados dentro de su vida llenaron el disco de 140 al
# 100 % el 2026-11-23 y un despliegue revirtio por «No space left on device». Y por edad, una
# semana sin desplegar borraba tambien el del release activo.
# OPE1-N6: y ademas el del release ACTIVO, aunque no este entre esos 2 (dos intentos que fallan dejan dos mas nuevos que el): es la
# base de antes del esquema que corre. En reposo hay como mucho PREDEPLOY_KEEP + 1 = 3 (5,7 GB cada uno el 2026-12-24: 17 GB) y uno
# mas mientras un despliegue vuelca. Cual es el activo lo dice `current`, y si no, deployment.json.
PREDEPLOY_KEEP=${PREDEPLOY_KEEP:-2}
RELEASE_ACTUAL=${RELEASE_ACTUAL:-/opt/coinalyze/current}
ESTADO_DEPLOY=${ESTADO_DEPLOY:-/var/lib/coinalyze/deployment.json}
# Al menos 1: con 0 la poda se llevaria el volcado del release que corre.
[[ $PREDEPLOY_KEEP =~ ^[1-9][0-9]*$ ]] || { echo "PREDEPLOY_KEEP invalido: $PREDEPLOY_KEEP" >&2; exit 1; }
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
FINAL_NAME="coinalyze-full-${STAMP}.tar.gz.enc"
FINAL_PATH="$BACKUP_DIR/$FINAL_NAME"

# Poda una CLASE de respaldo: sus patrones de nombre y su vida, ambos recibidos.
# `-maxdepth 1 -type f` y patrones anclados por prefijo: la poda no sale del directorio de
# respaldos ni toca nada que no lleve uno de estos nombres.
podar_clase() {
  local dias="$1"; shift
  local expr=()
  for patron in "$@"; do
    ((${#expr[@]})) && expr+=( -o )
    expr+=( -name "$patron" )
  done
  find "$BACKUP_DIR" -maxdepth 1 -type f \( "${expr[@]}" \) -mtime "+$dias" -delete
}

# Los volcados PRE-DESPLIEGUE, solos. Separada porque es la unica poda que puede correr antes de
# saber si el respaldo de hoy sale: estos no los escribe este script y no son el respaldo diario.
# Quedan los $PREDEPLOY_KEEP mas nuevos por mtime y el mas nuevo del release activo; cada borrado deja su linea en stderr (journal).
release_activo() {
  local r
  r=$(readlink -f -- "$RELEASE_ACTUAL" 2>/dev/null) || r=
  r=${r##*/}
  [[ $r =~ ^[0-9a-f]{40}$ ]] || r=$(sed -nE 's/^[[:space:]]*"commit": "([0-9a-f]{40})",?$/\1/p' "$ESTADO_DEPLOY" 2>/dev/null | head -n 1) || r=
  printf '%s' "$r"
}

podar_predeploy() {
  local n=0 linea f nombre activo suyo=
  activo=$(release_activo)
  while IFS= read -r -d '' linea; do
    f=${linea#* }
    nombre=${f##*/}
    n=$((n + 1))
    if [[ -n $activo && -z $suyo && $nombre == predeploy-"$activo"-* ]]; then
      suyo=$nombre
      ((n <= PREDEPLOY_KEEP)) || echo "poda predeploy: se queda $nombre (puesto $n): es el del release activo" >&2
      continue
    fi
    if ((n <= PREDEPLOY_KEEP)); then
      continue
    fi
    # Sin saber cual es el activo, uno con nombre de release puede ser el suyo: no se borra, y se dice.
    if [[ -z $activo && $nombre =~ ^predeploy-[0-9a-f]{40}- ]]; then
      echo "poda predeploy: NO borro $nombre (puesto $n): ni $RELEASE_ACTUAL ni $ESTADO_DEPLOY dicen cual es el release activo" >&2
      continue
    fi
    echo "poda predeploy: borro $nombre (puesto $n, se quedan $PREDEPLOY_KEEP y el del release activo)" >&2
    # El `.sha256` va aunque hoy el wrapper no lo escriba: si algun dia lo escribe, se poda con su
    # volcado en vez de quedarse huerfano acumulandose, que es como empezo este defecto.
    rm -f -- "$f" "$f.sha256"
  done < <(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'predeploy-*.sql.gz' -printf '%T@ %p\0' | LC_ALL=C sort -z -rn)
  # Un `.sha256` cuyo volcado ya no esta no protege nada.
  while IFS= read -r -d '' f; do
    if [[ ! -e ${f%.sha256} ]]; then
      echo "poda predeploy: borro $(basename -- "$f") (huerfano)" >&2
      rm -f -- "$f"
    fi
  done < <(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'predeploy-*.sql.gz.sha256' -print0)
}

# LAS DOS CLASES: los cifrados por edad, los pre-despliegue por cuenta.
podar_respaldos() {
  podar_clase "$BACKUP_RETENTION_DAYS" \
    'coinalyze-full-*.tar.gz.enc' \
    'coinalyze-full-*.tar.gz.enc.sha256' \
    'coinalyze-*.dump'
  podar_predeploy
}

# SOLO PODAR, sin respaldar. Existe para poder EJERCITAR la poda plantando ficheros: correr el
# script entero pide credenciales de Postgres y la llave de cifrado, asi que sin esta puerta la
# poda no se podria probar nunca. Es el mismo codigo que corre el servicio diario.
if [[ ${1:-} == --solo-podar ]]; then
  [[ -d "$BACKUP_DIR" ]] || { echo "No existe $BACKUP_DIR" >&2; exit 1; }
  podar_respaldos
  exit 0
fi

for name in PG_HOST PG_PORT PG_USER PG_DB PG_PASSWORD; do
  [[ -n "${!name:-}" ]] || { echo "Falta $name para el respaldo." >&2; exit 1; }
done
[[ -s "$BACKUP_KEY_FILE" ]] || {
  echo "Falta la llave de respaldo: $BACKUP_KEY_FILE" >&2
  exit 1
}
# CAB-2 (N26): openssl toma como llave la PRIMERA linea. Vacia, cifraria con una llave que cualquiera tiene.
llave_vale() { head -n 1 -- "$1" | LC_ALL=C grep -q '[^[:space:]]'; }
llave_vale "$BACKUP_KEY_FILE" || {
  echo "La primera linea de la llave de respaldo esta vacia, y es la que se usa: $BACKUP_KEY_FILE. No se hace ningun respaldo." >&2
  exit 1
}

mkdir -p "$BACKUP_DIR"
# Antes de empezar se podan SOLO los pre-despliegue: si solo se podara al final, un respaldo que
# muere por falta de disco no podaria nunca (140, 2026-11-02: 41 GB de caducos). Los CIFRADOS no:
# se podan unicamente tras un respaldo correcto (al final). Si el respaldo falla N dias seguidos
# (llave, Postgres, disco), podarlos aqui los haria caducar uno a uno hasta no dejar ninguno.
podar_predeploy

# UNO CADA VEZ, y lo que dejo una corrida matada (kill -9, corte de luz) fuera antes de empezar: un .tmp a medias pesa lo
# que un respaldo entero y nadie mas lo borra. El cerrojo es el propio directorio, sin fichero nuevo, y lo heredan los
# hijos: mientras quede vivo alguno de la corrida anterior, su .tmp no se toca. `.stage-*` es de las versiones que
# preparaban el respaldo EN CLARO en el disco.
exec 9<"$BACKUP_DIR"
flock -n 9 || { echo "Otro respaldo en marcha en $BACKUP_DIR: este no hace nada." >&2; exit 1; }
barrer_restos() {
  local f
  while IFS= read -r -d '' f; do
    [[ $f == *.sha256 && -e ${f%.sha256} ]] && continue
    echo "barro lo que dejo un respaldo sin acabar: $(basename -- "$f")" >&2
    rm -rf -- "$f"
  done < <(find "$BACKUP_DIR" -maxdepth 1 \( -type d -name '.stage-*' -o -type f \( -name 'coinalyze-full-*.tar.gz.enc.tmp' \
    -o -name 'coinalyze-full-*.tar.gz.enc.sha256.tmp' -o -name 'coinalyze-full-*.tar.gz.enc.sha256' \) \) -print0)
}
barrer_restos
trap 'rm -f -- "$FINAL_PATH.tmp" "$FINAL_PATH.sha256.tmp"; [[ -e $FINAL_PATH ]] || rm -f -- "$FINAL_PATH.sha256"' EXIT

# UNA SOLA ESCRITURA (NV-2). El respaldo se escribia tres veces -el volcado, el tar.gz y el .enc- y las dos primeras en
# claro. Ahora es un flujo: pg_dump -> tar -> gzip -> openssl -> .tmp, y en el disco no hay nada sin cifrar.
RAIZ=/
# tar pide el tamano de cada fichero ANTES que sus bytes y pg_dump no lo sabe hasta acabar: el volcado va en trozos
# numerados de este tamano, que se llenan en memoria (es la memoria que gasta el empaquetador, mas la de Python).
TROZO_BYTES=$((32 * 1024 * 1024))
# Lo mas que ocupan, sin comprimir, las copias para deshacer de /var/lib/coinalyze (CER-2): nadie las borra y crecen. De lo mas
# nuevo a lo mas viejo; lo que no cabe se queda fuera y lo dice metadata/piezas.txt y el journal, con su tamano.
TECHO_DESHACER=$((1024 * 1024 * 1024))
# Y solo si despues queda este sitio en el disco del respaldo: es el de Postgres, y la base va antes que estas copias.
SITIO_DESHACER=$((2 * 1024 * 1024 * 1024))

VERSIONES=$(
  echo "generated_at=$STAMP"
  echo "hostname=$(hostname -f 2>/dev/null || hostname)"
  echo "dashboard_version=$(/opt/coinalyze/.venv/bin/python -c 'import importlib.metadata as m; print(m.version("coinalyze-operator-dashboard"))' 2>/dev/null || echo unknown)"
  echo "bridge_version=$(/opt/coinalyze-ai-bridge/.venv/bin/python -c 'import importlib.metadata as m; print(m.version("coinalyze-ai-telegram-bridge"))' 2>/dev/null || echo unknown)"
  echo "postgres_version=$(pg_dump --version)"
)

# Las mismas ordenes, letra por letra, en docs/OPERATIONS.md; tests/test_nv2_copia_una_vez.py las corre como estan.
RESTAURA=$(cat <<'RESTORE'
RECUPERAR UN RESPALDO COMPLETO DE COINALYZE
Hacen falta openssl, tar y pg_restore, y la llave, que se guarda aparte: a proposito, NO va dentro de este fichero.
Valen para los respaldos de ahora (el volcado, en trozos database/coinalyze.dump.000001, .000002...) y para los de antes
de la NV-2 (un solo database/coinalyze.dump). Como root, en una carpeta con sitio para dos veces el fichero (la base, aparte).

COPIA=/var/backups/coinalyze/coinalyze-full-FECHA.tar.gz.enc
LLAVE=/ruta/segura/backup.key
BASE=coinalyze_recuperada
# Lo que sale va en claro: que solo lo lea quien lo hace
umask 077

# 1. El fichero es el que se guardo (lee COPIA.sha256, que va a su lado)
(cd "$(dirname "$COPIA")" && sha256sum -c "$(basename "$COPIA").sha256")
# 2. Descifrar y extraer, sin dejar el tar en claro en el disco
mkdir -m 700 recuperado
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$LLAVE" -in "$COPIA" | tar -xzpf - -C recuperado
# 3. Cada fichero de dentro es el que se guardo: no tiene que salir ninguna linea
(cd recuperado && sha256sum --quiet -c MANIFEST.sha256)
# 4. Juntar el volcado y meterlo en una base nueva. Postgres no conoce a root hasta que se le da un rol (si ya lo tiene, lo
# dice y se sigue). Lo que no entre lo dice pg_restore, que sigue con lo demas
runuser -u postgres -- createuser --superuser root
cat recuperado/database/coinalyze.dump* > volcado.dump
createdb "$BASE"
pg_restore --no-owner --no-privileges --jobs=2 -d "$BASE" volcado.dump

# Solo la base, con sitio para una vez el fichero (en lugar de los pasos 2, 3 y 4):
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$LLAVE" -in "$COPIA" | tar -xzOf - --wildcards 'database/coinalyze.dump*' > solo.dump

# 5. Lo que arrancaba solo, con las unidades ya en /etc/systemd/system, la maquina vieja apagada y las del bot solo si ya tiene
# sus claves. Sin esto todo anda hasta el siguiente corte de luz, y entonces no arranca nada. Las habilita; no las arranca
systemctl daemon-reload
xargs -r -d '\n' -n 1 systemctl enable < recuperado/metadata/habilitadas.txt
# 6. El interruptor de la reposicion diaria de la cinta. Si no esta en el respaldo, estaba apagada y se queda asi
install -d -o coinalyze -g coinalyze -m 750 /var/lib/coinalyze-cinta
install -o coinalyze -g coinalyze -m 640 recuperado/rootfs/var/lib/coinalyze-cinta/encendida.json /var/lib/coinalyze-cinta/

Asi la base queda a nombre de root y vale para mirar los datos. Para que la use la aplicacion tienen que existir antes del
paso 4 los roles coinalyze (su clave es PG_PASSWORD, en recuperado/rootfs/etc/coinalyze/coinalyze.env), coinalyze-ai y
coinalyze_ro, y en el paso 4 van createdb -O coinalyze "$BASE" y pg_restore sin --no-owner ni --no-privileges.
recuperado/rootfs lleva /opt, /etc y /var/lib/coinalyze-ai-bridge/state.db: a este ultimo hay que devolverle su dueno, la
cuenta del puente. De /etc van lo de coinalyze, /etc/postgresql, /etc/sudoers.d y los ajustes de postgresql y de nginx en
/etc/systemd/system. Va tambien /var/lib/coinalyze, las copias para deshacer, hasta un techo: recuperado/metadata/piezas.txt
dice que va, que se quedo fuera y que no vale. Los respaldos sin ese fichero son de antes y no llevan nada de esto.

NO VAN DENTRO, a proposito: /etc/coinalyze-bot y /var/lib/coinalyze-bot, que tienen las claves y los datos privados del bot.
Sin ellos el bot no arranca: hay que volver a poner sus claves a mano y lo que tenia guardado se pierde.

NO VAN DENTRO y no hay otra copia que el repositorio nombre: las cuentas del sistema (coinalyze, coinalyze-ai, coinalyze_ro), los
atributos de los roles coinalyze y coinalyze-ai de Postgres, la lista de paquetes instalados, /etc/nginx/nginx.conf, si nginx y
postgresql estaban habilitados, el acceso ssh de 143 y de los despliegues, y la memoria, el disco y la red del contenedor. La tabla
de que copia tiene cada cosa esta en docs/OPERATIONS.md, «Qué copia tiene cada cosa».
RESTORE
)

# empaqueta: el tar, por su salida. Lanza pg_dump el mismo para saber su rc: si muere a medias, aqui se sale mal, y con
# pipefail cae toda la tuberia y la trampa quita el .tmp. MANIFEST.sha256 va el ultimo: sale de lo que se ha escrito.
empaqueta() {
  VERSIONES="$VERSIONES" RESTAURA="$RESTAURA" python3 - "$RAIZ" "$TROZO_BYTES" "$TECHO_DESHACER" \
    "$SITIO_DESHACER" "$BACKUP_DIR" <<'PY_EMPAQUETA'
import fnmatch
import glob
import hashlib
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import time

RAIZ, TROZO, TECHO, SITIO, DESTINO = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
EXCLUYE = (".venv", ".pytest_cache", ".ruff_cache", "__pycache__", "*.pyc", "build", "backup.key")
ARBOLES = ("/opt/coinalyze", "/opt/coinalyze-ai-bridge", "/etc/coinalyze", "/etc/coinalyze-ai-bridge")
SUELTOS = (
    "/etc/nginx/sites-available/coinalyze", "/etc/nginx/sites-enabled/coinalyze",
    "/etc/nginx/snippets/coinalyze-allowlist.conf", "/etc/nginx/coinalyze.htpasswd",
    "/etc/nginx/coinalyze.crt", "/etc/nginx/coinalyze.key", "/etc/systemd/system/coinalyze-*",
)
STATE_DB = "/var/lib/coinalyze-ai-bridge/state.db"
# CER-2: sin esto la maquina se rehacia de memoria. Lo del bot (/etc/coinalyze-bot, /var/lib/coinalyze-bot) NO va: son claves.
MAQUINA = ("/etc/postgresql", "/etc/sudoers.d", "/etc/systemd/system/postgresql*.d", "/etc/systemd/system/nginx*.d")
DESHACER = "/var/lib/coinalyze"
CINTA = "/var/lib/coinalyze-cinta/encendida.json"

tar = tarfile.open(fileobj=sys.stdout.buffer, mode="w|", bufsize=1 << 20, copybufsize=1 << 20,
                   format=tarfile.GNU_FORMAT)
manifiesto: dict[str, str] = {}
puestas: set[str] = set()


class Memoria:
    """Unos bytes que ya estan en memoria, leidos sin hacer otra copia entera (io.BytesIO la hace)."""

    def __init__(self, datos):
        self.datos, self.i = memoryview(datos), 0

    def read(self, n):
        b = bytes(self.datos[self.i:self.i + n])
        self.i += len(b)
        return b


class Resumen:
    """Lo que tar lee de `f`, contado y resumido segun pasa: el sha256 es el de los bytes que van al respaldo."""

    def __init__(self, f):
        self.f, self.h, self.n = f, hashlib.sha256(), 0

    def read(self, n):
        b = self.f.read(n)
        self.h.update(b)
        self.n += len(b)
        return b


class Remendado:
    """Un fichero grande de las piezas segun se copia. Su tamano ya esta escrito en el tar: si encoge o deja de leerse, lo que
    falta va con ceros y `roto` dice por que. Asi se pierde ese fichero y no el respaldo."""

    def __init__(self, f):
        self.f, self.roto = f, None

    def read(self, n):
        b = b""
        if self.roto is None:
            try:
                b = self.f.read(n)
                if len(b) < n:
                    self.roto = "no vale: encogio mientras se copiaba y acaba en ceros"
            except OSError as exc:
                self.roto = f"no vale: dejo de leerse ({type(exc).__name__}) y acaba en ceros"
        return b + bytes(n - len(b))


def mete(ti, f):
    r = Resumen(f)
    try:
        tar.addfile(ti, r)
    except OSError as exc:
        if r.n < ti.size and not isinstance(exc, BrokenPipeError):
            sys.exit(f"respaldo: {ti.name} encogio mientras se copiaba ({r.n} de {ti.size} bytes)")
        raise
    tar.members.clear()  # tar los guarda todos y aqui no se vuelve a ninguno
    manifiesto[ti.name] = r.h.hexdigest()


def mete_bytes(nombre, datos, modo=0o600):
    ti = tarfile.TarInfo(nombre)
    ti.size, ti.mode, ti.mtime, ti.uname, ti.gname = len(datos), modo, int(time.time()), "root", "root"
    mete(ti, Memoria(datos))


def real(ruta):
    return os.path.join(RAIZ, ruta.lstrip("/"))


def carpeta(ruta):
    """La carpeta con sus permisos y su dueno, y antes las que la contienen."""
    if ruta in ("", "/") or ruta in puestas:
        return
    carpeta(os.path.dirname(ruta))
    puestas.add(ruta)
    tar.dereference = True  # /opt/coinalyze puede ser un enlace: lo que se guarda es la carpeta
    ti = tar.gettarinfo(real(ruta), "rootfs" + ruta)
    tar.dereference = False
    tar.addfile(ti)
    tar.members.clear()


def nodo(ruta, excluye=(), pierde=None):
    """Un fichero, un enlace o una carpeta con todo lo suyo, tal como esta. Con `pierde` (las piezas de la maquina), lo que no
    se deje copiar se le dice a el, con su motivo, y se sigue; sin el, no hay respaldo."""
    if any(fnmatch.fnmatchcase(os.path.basename(ruta), patron) for patron in excluye):
        return
    tar.inodes.clear()  # dos nombres del mismo fichero van enteros los dos, cada uno con su sha256
    ti = tar.gettarinfo(real(ruta), "rootfs" + ruta)
    if ti is None:  # un socket: tar tampoco los guardaba
        return
    if ti.isreg():
        with open(real(ruta), "rb") as f:
            datos = f.read(TROZO + 1)
            if len(datos) <= TROZO:  # en memoria: si crece o encoge mientras se lee, el tamano es el de lo leido
                ti.size = len(datos)
                mete(ti, Memoria(datos))
            else:
                del datos
                f.seek(0)
                g = f if pierde is None else Remendado(f)
                mete(ti, g)
                if pierde is not None and g.roto:
                    pierde(ruta, g.roto)
    elif ti.isdir():
        carpeta(ruta)
        contenido(ruta, excluye, pierde)
    else:
        tar.addfile(ti)
        tar.members.clear()


def contenido(ruta, excluye=(), pierde=None):
    for nombre in sorted(os.listdir(real(ruta))):
        if pierde is None:
            nodo(f"{ruta}/{nombre}", excluye)
        else:
            intenta(f"{ruta}/{nombre}", pierde)


def intenta(ruta, pierde):
    """Una pieza con todo lo suyo. -> si ha ido. Lo que no se deja leer se queda fuera, con su motivo, y no se lleva por delante
    el respaldo de la base; que se rompa la tuberia por la que sale el tar, si."""
    try:
        carpeta(os.path.dirname(ruta))
        nodo(ruta, (), pierde)
    except BrokenPipeError:
        raise
    except FileNotFoundError:
        pierde(ruta, "fuera: se borro mientras se copiaba")
    except OSError as exc:
        pierde(ruta, f"fuera: no se pudo leer ({type(exc).__name__})")
    else:
        return True
    return False


def pesa(ruta):
    """(bytes, mtime mas reciente) de un fichero o de una carpeta entera; lo que se borre entretanto o no se lea no cuenta."""
    total, ultimo = 0, 0.0
    for d, _, nombres in [("", [], [real(ruta)]), *os.walk(real(ruta))]:
        for f in nombres:
            try:
                st = os.lstat(os.path.join(d, f))
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):  # la fecha de una carpeta es la de su ultimo cambio de nombres, no la de lo copiado
                ultimo = max(ultimo, st.st_mtime)
                total += st.st_size
    return total, ultimo


def deshacer(dice):
    """/var/lib/coinalyze: primero sus ficheros sueltos (lo desplegado) y luego cada lote, del mas nuevo al mas viejo, sin pasar
    del techo ni comerse el sitio de la base. Un lote va entero o no va."""
    sueltos, lotes = [], []
    for nombre in sorted(os.listdir(real(DESHACER))):
        r = f"{DESHACER}/{nombre}"
        if os.path.isdir(real(r)) and not os.path.islink(real(r)):
            try:
                lotes += [f"{r}/{x}" for x in sorted(os.listdir(real(r)))]
            except OSError as exc:
                dice(r, f"fuera: no se pudo leer ({type(exc).__name__})", 0)
        else:
            sueltos.append(r)
    medidos = {r: pesa(r) for r in sueltos + lotes}
    carpeta(DESHACER)
    libre = shutil.disk_usage(DESTINO).free - SITIO  # el volcado ya esta escrito
    van = 0
    for r in sueltos + sorted(lotes, key=lambda x: -medidos[x][1]):
        n = medidos[r][0]
        if van + n > min(TECHO, libre):
            dice(r, "fuera: no cabe en el techo" if van + n > TECHO else "fuera: queda poco sitio en el disco", n)
        elif intenta(r, lambda ruta, por: dice(ruta, por, 0)):
            van += n
    return van, sum(n for n, _ in medidos.values())


def piezas():
    """Lo que hace falta para rehacer la maquina, y metadata/piezas.txt: <ruta> TAB <va | fuera: motivo | no vale: motivo> TAB
    <bytes>. Va detras del volcado y nada de aqui lo tumba. El journal lleva los nombres, nunca el contenido, y como mucho 20."""
    lineas, mal = [], 0

    def dice(ruta, estado, n):
        nonlocal mal
        lineas.append(f"{ruta}\t{estado}\t{n}\n".encode("utf-8", "surrogateescape"))
        if estado != "va":
            mal += 1
            if mal <= 20:
                print(f"respaldo: {ruta!r} {estado}" + (f" ({n} bytes)" if n else ""), file=sys.stderr)

    for patron in MAQUINA:
        halladas = ["/" + os.path.relpath(x, RAIZ) for x in sorted(glob.glob(real(patron)))]
        for ruta in halladas:
            if intenta(ruta, lambda r, por: dice(r, por, 0)):
                dice(ruta, "va", pesa(ruta)[0])
        if not halladas:
            dice(patron, "fuera: no esta en esta maquina", 0)
    if os.path.isdir(real(DESHACER)):
        try:
            van, hay = deshacer(dice)
            dice(DESHACER, "va", van)
            print(f"respaldo: {DESHACER} ocupa {hay} bytes y van {van} (techo {TECHO})", file=sys.stderr)
        except BrokenPipeError:
            raise
        except OSError as exc:
            dice(DESHACER, f"fuera: no se pudo leer ({type(exc).__name__})", 0)
    else:
        dice(DESHACER, "fuera: no esta en esta maquina", 0)
    if mal > 20:
        print(f"respaldo: y {mal - 20} mas que no van: metadata/piezas.txt, dentro del respaldo", file=sys.stderr)
    mete_bytes("metadata/piezas.txt", b"".join(lineas))


def arranque():
    """metadata/habilitadas.txt: las unidades coin* que arrancan solas, una por linea, de los enlaces de *.wants y *.requires. Y el
    interruptor de la cinta. OPE1-N4: iban las unidades y no que estuvieran habilitadas."""
    enlaces = [x for tipo in ("wants", "requires") for x in glob.glob(real(f"/etc/systemd/system/*.{tipo}/coin*")) if os.path.islink(x)]
    nombres = sorted({os.path.basename(x) for x in enlaces})
    mete_bytes("metadata/habilitadas.txt", "".join(f"{x}\n" for x in nombres).encode("utf-8", "surrogateescape"))
    print(f"respaldo: {len(nombres)} unidades coin* habilitadas en metadata/habilitadas.txt", file=sys.stderr)
    if not os.path.lexists(real(CINTA)):
        print(f"respaldo: {CINTA} no esta: la reposicion diaria de la cinta esta apagada", file=sys.stderr)
        return
    intenta(CINTA, lambda ruta, por: print(f"respaldo: {ruta!r} {por}", file=sys.stderr))


def volcado():
    orden = ["pg_dump", "-h", os.environ["PG_HOST"], "-p", os.environ["PG_PORT"], "-U", os.environ["PG_USER"],
             "-d", os.environ["PG_DB"], "--format=custom", "--compress=9"]
    trozo, n = memoryview(bytearray(TROZO)), 0
    p = subprocess.Popen(orden, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, bufsize=0)
    try:
        while True:
            lleno = 0
            while lleno < TROZO and (leido := p.stdout.readinto(trozo[lleno:])):
                lleno += leido
            if lleno:
                n += 1
                mete_bytes(f"database/coinalyze.dump.{n:06d}", trozo[:lleno])
            if lleno < TROZO:
                break
        rc = p.wait()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    if rc or not n:
        sys.exit(f"respaldo: pg_dump acabo mal (rc={rc}, {n} trozos): no hay respaldo")


def state_db():
    """Por la copia de SQLite, nunca el fichero a pelo, y en memoria: en claro no toca el disco."""
    source = sqlite3.connect(f"file:{real(STATE_DB)}?mode=ro", uri=True)
    target = sqlite3.connect(":memory:")
    try:
        source.backup(target)
        result = target.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {result}")
        datos = target.serialize()
    finally:
        target.close()
        source.close()
    carpeta(os.path.dirname(STATE_DB))
    mete_bytes("rootfs" + STATE_DB, datos)


def linea(nombre, suma):
    """Como sha256sum: un nombre con barra invertida o salto de linea va escapado y con la barra delante."""
    limpio = nombre.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")
    return ("\\" if limpio != nombre else "") + f"{suma}  {limpio}\n"


mete_bytes("RESTORE.txt", os.environb[b"RESTAURA"] + b"\n")
volcado()
for ruta in ARBOLES:
    if os.path.isdir(real(ruta)):
        carpeta(ruta)
        contenido(ruta, EXCLUYE)
for patron in SUELTOS:
    for hallada in sorted(glob.glob(real(patron))) or [real(patron)]:
        if os.path.lexists(hallada):
            ruta = "/" + os.path.relpath(hallada, RAIZ)
            carpeta(os.path.dirname(ruta))
            nodo(ruta)
if os.path.isfile(real(STATE_DB)):
    state_db()
arranque()
piezas()
mete_bytes("metadata/versions.txt", os.environb[b"VERSIONES"] + b"\n")
mete_bytes("MANIFEST.sha256", "".join(linea(n, manifiesto[n]) for n in sorted(manifiesto)).encode("utf-8", "surrogateescape"))
tar.close()
sys.stdout.flush()
PY_EMPAQUETA
}

# relee: el .tmp ENTERO, desde el disco y una sola vez. Descifra, comprueba el CRC de gzip, el sha256 de cada fichero de
# dentro contra MANIFEST.sha256 -ni uno de mas ni uno de menos- y que pg_restore lee el indice del volcado. Solo entonces
# imprime el sha256 del .enc, que es el de esos mismos bytes leidos.
relee() {
  python3 - "$FINAL_PATH.tmp" "$BACKUP_KEY_FILE" <<'PY_RELEE'
import hashlib
import os
import subprocess
import sys
import tarfile
import threading

RUTA, LLAVE = sys.argv[1:]
BLOQUE = 1 << 20
PIPE = subprocess.PIPE


def no_vale(motivo):
    print(f"respaldo: lo escrito no se lee entero ({motivo}): no se publica", file=sys.stderr, flush=True)
    os._exit(1)  # sin esperar a los hijos ni al hilo: al cerrarse sus tuberias acaban solos


suma, fallo = hashlib.sha256(), []
f = open(RUTA, "rb", buffering=0)
os.fsync(f.fileno())
os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)  # lo que se relee es el disco, no la memoria
abre = subprocess.Popen(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-pass", f"file:{LLAVE}"],
                        stdin=PIPE, stdout=PIPE)
gzip = subprocess.Popen(["gzip", "-dc"], stdin=abre.stdout, stdout=PIPE)
abre.stdout.close()
indice = subprocess.Popen(["pg_restore", "--list"], stdin=PIPE, stdout=subprocess.DEVNULL)


def alimenta():
    try:
        while b := f.read(BLOQUE):
            suma.update(b)
            abre.stdin.write(b)
        abre.stdin.close()
    except OSError as exc:
        fallo.append(exc)


hilo = threading.Thread(target=alimenta, daemon=True)
hilo.start()
hay, manifiesto = {}, None
try:
    tar = tarfile.open(fileobj=gzip.stdout, mode="r|", bufsize=BLOQUE)
    for m in tar:
        tar.members.clear()
        if not m.isreg():
            continue
        if m.name in hay or manifiesto is not None:
            no_vale(f"{m.name} repetido o detras del manifiesto")
        dentro, h = tar.extractfile(m), hashlib.sha256()
        if m.name == "MANIFEST.sha256":
            manifiesto = dentro.read().decode("utf-8", "surrogateescape")
            continue
        while b := dentro.read(BLOQUE):
            h.update(b)
            if m.name.startswith("database/") and indice.stdin:
                try:
                    indice.stdin.write(b)
                except BrokenPipeError:  # ya tiene el indice y no quiere mas: lo que diga su rc
                    indice.stdin = None
        hay[m.name] = h.hexdigest()
    while gzip.stdout.read(BLOQUE):
        pass
except (tarfile.TarError, OSError, EOFError) as exc:
    no_vale(f"{type(exc).__name__}: {exc}")
hilo.join()
if indice.stdin:
    try:
        indice.stdin.close()
    except BrokenPipeError:
        pass
rc = {"openssl": abre.wait(), "gzip": gzip.wait(), "pg_restore --list": indice.wait()}
if fallo or any(rc.values()):
    no_vale(f"rc {rc} {fallo or ''}")
dicho = {}
for ln in (manifiesto or "").split("\n"):
    if ln:
        escapado = ln.startswith("\\")
        h, _, n = ln.lstrip("\\").partition("  ") if escapado else ln.partition("  ")
        dicho[n.replace("\\\\", "\0").replace("\\n", "\n").replace("\\r", "\r").replace("\0", "\\") if escapado else n] = h
if dicho != hay:
    no_vale(f"el manifiesto y los ficheros no son los mismos: {sorted(set(dicho.items()) ^ set(hay.items()))[:4]}")
print(suma.hexdigest())
PY_RELEE
}

export PGPASSWORD="$PG_PASSWORD" PG_HOST PG_PORT PG_USER PG_DB
# gzip -1: casi todo lo que pasa es el volcado, ya comprimido por pg_dump; -6 gastaba mas CPU para lo mismo.
empaqueta | gzip -1 | openssl enc -aes-256-cbc -salt -pbkdf2 -iter 200000 \
  -pass "file:$BACKUP_KEY_FILE" -out "$FINAL_PATH.tmp"
chmod 0600 "$FINAL_PATH.tmp"
# SE VERIFICA EL .tmp Y SOLO DESPUES SE PUBLICA (D-05). Con el `mv` delante, un cifrado que no
# descifraba quedaba con nombre de respaldo y sin .sha256: la poda lo contaba y la restauracion
# cogia el mas nuevo. Si esto falla, la trampa EXIT borra el .tmp y el guion acaba en fallo.
SUMA=$(relee)
[[ $SUMA =~ ^[0-9a-f]{64}$ ]] || { echo "respaldo: sin el sha256 de lo releido no se publica" >&2; exit 1; }
printf '%s  %s\n' "$SUMA" "$FINAL_NAME" > "$FINAL_PATH.sha256.tmp"
sync "$FINAL_PATH.sha256.tmp"
# El .sha256 va delante y el .enc es lo ultimo: en cuanto hay un respaldo con su nombre, tiene su suma al lado.
mv "$FINAL_PATH.sha256.tmp" "$FINAL_PATH.sha256"
mv "$FINAL_PATH.tmp" "$FINAL_PATH"
sync "$BACKUP_DIR"

podar_respaldos

echo "$FINAL_PATH"

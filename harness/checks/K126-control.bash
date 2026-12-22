#!/usr/bin/env bash
# CONTROL de K126: el check, por su ruta, contra un registro y un archivo de mentira; nada sale de esta maquina. El destino es
# un puerto cerrado de 127.0.0.1 (lo que dice el registro se juzga sin el) o, para el .sha256, un FTPS falso en memoria.
#   ROJO   la copia de hoy en FALLO; 49 h de pasadas SIN JUZGAR (tambien sin destino.conf); el .sha256 del destino vacio
#   NOMED  destino caido con la de hoy verificada; 47 h SIN JUZGAR
#   VERDE  todo en su sitio
set -uo pipefail
R=${REPO:-/srv/coinanalyze/repo}
K=$R/harness/checks/K126-la-copia-fuera-del-nodo.sh
T=$(mktemp -d "${TMPDIR:-/tmp}/k126-control.XXXXXX"); trap 'rm -rf "$T"' EXIT
ok=0; total=0
mkdir "$T/conf" "$T/copias"
nombre() { echo "coinalyze-full-$(date -u -d "$1 hours ago" +%Y%m%dT%H%M%SZ).tar.gz.enc"; }
hoy=$(nombre 6); ayer=$(nombre 30); sha=$(printf 'a%.0s' {1..64})
echo x > "$T/copias/$hoy"
printf '#!/bin/sh\necho %s\n' "$hoy" > "$T/prod"; chmod +x "$T/prod"
printf 'usuario\nclave\n' > "$T/conf/ftp.cred"
conf() { printf 'HOST=127.0.0.1\nPUERTO=1\nHUELLA_SHA256=%s\n' "$sha" > "$T/conf/destino.conf"; }
fila() { # minutos atras, estado, nombre
  printf '%s\t%s\t%s\t%s\t10\t-\t-\tborrados=0\tmotivo de prueba\n' "$(date -u -d "$1 minutes ago" +%Y-%m-%dT%H:%M:%SZ)" "$2" "$3" "$sha" >> "$T/reg"
}
export COPIA_FUERA_CONF=$T/conf COPIA_FUERA_ORIGEN=$T/copias COPIA_FUERA_REG=$T/reg COPIA_FUERA_PROD=$T/prod

mira() { # nombre rc_esperado patron salida rc
  total=$((total+1))
  if [ "$5" = "$2" ] && grep -qE -- "$3" <<< "$4"; then ok=$((ok+1)); echo "pasa  $1 (rc=$5)"
  else echo "FALLA $1: rc=$5 (quiero $2, /$3/): $(cut -c1-400 <<< "$4")"; fi
}
check() { local o r; o=$(bash "$K" 2>&1); r=$?; mira "$1" "$2" "$3" "$o" "$r"; }
con_destino() { # nombre rc patron contenido_del_sha256: el destino lista la de hoy con sus 10 bytes
  local o r
  o=$(python3 -I - "$R/tools/copia_fuera.py" "$hoy" "$4" <<'PY' 2>&1
import hashlib, importlib.util, os, sys, types
s = importlib.util.spec_from_file_location("cf", sys.argv[1]); cf = importlib.util.module_from_spec(s); s.loader.exec_module(cf)
n, suma = sys.argv[2], sys.argv[3].encode()
conf = os.environ["COPIA_FUERA_CONF"] + "/destino.conf"
open(conf, "w").write(f"HOST=x.invalid\nPUERTO=21\nHUELLA_SHA256={hashlib.sha256(b'der').hexdigest()}\n")
class Falso:
    sock = types.SimpleNamespace(getpeercert=lambda binary_form=False: b"der")
    def __init__(self, **kw): pass
    def mlsd(self, facts=()): return [(n, {"type": "file", "size": "10"}), (n + ".sha256", {"type": "file", "size": str(len(suma))})]
    def retrbinary(self, cmd, cb, blocksize=0):
        assert cmd == f"RETR {n}.sha256", cmd  # la copia no se baja nunca
        cb(suma)
    connect = auth = login = prot_p = quit = close = lambda self, *a, **kw: None
sys.exit(cf.main(["comprueba"], fabrica=Falso))
PY
  ); r=$?; conf; mira "$1" "$2" "$3" "$o" "$r"
}

conf
: > "$T/reg"; fila 60 OK "$hoy"
check "destino caido, la de hoy verificada" 2 '^\(c\) SIN JUZGAR: destino: no responde'
con_destino "todo en su sitio" 0 '\(c\) BIEN: el destino tiene .* y su \.sha256' "$sha  $hoy"
con_destino "el .sha256 del destino vacio" 1 '^\(c\) ROJO: .*\.sha256 vacio' ""
con_destino "el .sha256 del destino cortado a 63" 1 '^\(c\) ROJO: .*no es el del registro' "${sha:0:63}"
: > "$T/reg"; fila 1500 OK "$ayer"; fila 60 FALLO "$hoy"
check "la copia de hoy en FALLO" 1 '^\(c\) ROJO: .*no tiene una OK en el registro'
for h in 47 49; do
  : > "$T/reg"; fila $((h*60+720)) OK "$hoy"
  for ((m = h*60; m > 0; m -= 720)); do fila "$m" "SIN JUZGAR" "$hoy"; done
  [ $h = 47 ] && check "47 h de pasadas sin respuesta" 2 '^\(c\) SIN JUZGAR: destino' \
              || check "49 h de pasadas sin respuesta" 1 '^\(c\) ROJO: 5 pasada\(s\) seguidas SIN JUZGAR'
done
rm "$T/conf/destino.conf"
check "49 h sin destino.conf" 1 '^\(c\) ROJO: 5 pasada\(s\) .*destino\.conf'
echo "K126-control: $ok de $total"
[ "$ok" = "$total" ]

#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ENV_DIR="/etc/coinalyze"
ENV_FILE="$ENV_DIR/coinalyze.env"
NGINX_SITE="/etc/nginx/sites-available/coinalyze"
NGINX_ACTIVO="/etc/nginx/sites-enabled/coinalyze"
# --solo-nginx: sin preguntas; pone en el sitio de nginx el token que ya está en $ENV_FILE, lo prueba y recarga.
case "$#:${1-}" in
  0:) solo_nginx= ;;
  1:--solo-nginx) solo_nginx=1 ;;
  *) echo "Uso: $0 [--solo-nginx]" >&2; exit 2 ;;
esac

DEFAULT_NGINX_ALLOWED_CIDRS='["127.0.0.1/32","::1/128","10.10.100.0/28"]'

render_nginx_allowlist() {
  local cidrs="${NGINX_ALLOWED_CIDRS-$DEFAULT_NGINX_ALLOWED_CIDRS}" redes  # sin definir, la de fabrica; definida y vacia, error
  redes=$(valida_cidrs NGINX_ALLOWED_CIDRS "$cidrs") || return 1
  printf 'allow %s;\n' $redes  # sin comillas a proposito: una directiva por red
  echo "deny all;"
}

valida_cidrs() {  # $1 = la variable, $2 = su lista: una red por linea, sin repetir; si algo no vale, error y ninguna
  python3 - "$1" "$2" <<'PY_ALLOWLIST'
import ipaddress
import json
import sys

clave, raw = sys.argv[1], sys.argv[2].strip()
# la de nginx se reescribe limpia; la de la API se guarda tal cual, y app/config.py no admite comillas dentro de una entrada
donde, comillas = ("para nginx", "'\"") if clave == "NGINX_ALLOWED_CIDRS" else (f"en {clave}", "")
try:
    values = json.loads(raw) if raw.startswith("[") else [item.strip() for item in raw.split(",")]
except Exception as exc:
    raise SystemExit(f"{clave} inválido: {exc}")
if not isinstance(values, list):
    raise SystemExit(f"{clave} debe ser una lista JSON o CSV de CIDR")
seen = set()
lines = []
for posicion, value in enumerate(values, 1):
    text = str(value).strip().strip(comillas)
    if not text:
        continue
    try:
        if "%" in text:  # el ambito de IPv6 (fe80::%loquesea) admite cualquier texto, y acabaria dentro de la directiva
            raise ValueError
        network = ipaddress.ip_network(text, strict=False)
    except ValueError:
        # la posicion y no lo tecleado: un secreto pegado en la pregunta que no era no sale por pantalla
        raise SystemExit(f"CIDR inválido {donde}: la entrada {posicion} de {len(values)} no es una red IPv4 o IPv6")
    cidr = str(network)
    if cidr not in seen:
        seen.add(cidr)
        lines.append(cidr)
if not lines:
    raise SystemExit(f"{clave} no puede quedar vacío")
print("\n".join(lines))
PY_ALLOWLIST
}

write_nginx_allowlist() {
  # La lista nueva se escribe entera en un temporal de la misma carpeta y solo si TODOS los CIDR valen ocupa el sitio de la
  # vigente (Z5-14). Una lista vacia o a medias dejaria pasar a cualquier IP en la siguiente recarga de nginx.
  local lista=/etc/nginx/snippets/coinalyze-allowlist.conf tmp
  install -d -m 0755 /etc/nginx/snippets
  tmp=$(mktemp "$lista.XXXXXX") || return 1  # no acaba en .conf: ningun include por patron lo carga
  if render_nginx_allowlist > "$tmp" && chmod 0644 "$tmp" \
     && { [[ ! -e "$lista" ]] || { chown --reference="$lista" "$tmp" && chmod --reference="$lista" "$tmp"; }; } \
     && sync "$tmp" && mv -f "$tmp" "$lista"; then
    return 0
  fi
  rm -f "$tmp"
  echo "La lista de acceso de nginx no se ha cambiado." >&2
  return 1
}


# Los secretos no van en los argumentos de ninguna orden, que los ve cualquier usuario de la máquina mientras corre, ni en su
# entorno: por la entrada, y a un temporal 0600 de la misma carpeta que ocupa el sitio del vigente cuando está entero en el disco.
nuevo_de() { printf '%s/.%s.secretos' "${1%/*}" "${1##*/}"; }

# $1 = el fichero; $2 = de quién queda (vacío: de quien era); lo demás, la orden que lo saca entero por su salida. Nunca más de
# 0640. Sale con 2 si esa orden salió con 2.
reescribe() {
  local nuevo modo dueno rc=0
  nuevo=$(nuevo_de "$1")
  read -r modo dueno < <(stat -c '%a %u:%g' "$1")
  printf -v modo '%04o' "$(( 0$modo & 0640 ))"
  rm -f "$nuevo"
  "${@:3}" > "$nuevo" || rc=$?
  if (( rc == 0 )) && chown "${2:-$dueno}" "$nuevo" && chmod "$modo" "$nuevo" && sync "$nuevo" && mv -f "$nuevo" "$1"; then
    return 0
  fi
  rm -f "$nuevo"
  echo "No se ha podido escribir $1: sigue como estaba." >&2
  return "$(( rc == 2 ? 2 : 1 ))"
}

en_el_entorno() { reescribe "$ENV_FILE" '' sed -f /dev/stdin "$ENV_FILE"; }  # por la entrada, lo que le hace sed

# $1 = pon: saca por la salida el sitio de nginx con el token $2 en todas sus cabeceras X-Internal-Token; $1 = mira: solo dice si ya
# lo llevan. Lo lee como nginx: el valor puede ir en otra línea, con otros espacios u otras comillas, y un comentario no cuenta. Si
# no hay ninguna, o alguna no se sabe cambiar, sale con 2 y dice la línea, nunca el valor. El token le llega por el descriptor 4.
cabeceras() {
  python3 -I - "$1" "$NGINX_SITE" 4< <(printf '%s' "$2") <<'PY_CABECERAS'
import re
import sys

HUECO = "__API_INTERNAL_TOKEN__"
TROZO = re.compile(r"""[ \t\r\n]+|#[^\n]*|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[;{}]|(?!["'])(?:\\.|\$\{|[^ \t\r\n;{\\])+)""", re.S)


def lee(cual):
    with open(cual, encoding="utf-8", errors="surrogateescape", newline="") as f:
        return f.read()


def alto(motivo):
    print(f"{ruta}: {motivo}.", file=sys.stderr)
    sys.exit(2)


def limpio(m):
    crudo = m[1][1:-1] if m[1][0] in "\"'" else m[1]
    return re.sub(r"\\([\"'\\trn])", lambda e: {"t": "\t", "r": "\r", "n": "\n"}.get(e[1], e[1]), crudo)


def linea(i):
    return texto.count("\n", 0, i) + 1


def valores():
    """Lo que lleva cada cabecera, en su orden."""
    i, orden, salen = 0, [], []
    while i < len(texto):
        m = TROZO.match(texto, i)
        if m is None:
            alto(f"no se entiende la línea {linea(i)}")
        i = m.end()
        if m[1] is None:
            continue
        if m[1] not in (";", "{", "}"):
            orden.append(m)
            continue
        if len(orden) > 1 and limpio(orden[0]) == "proxy_set_header" and limpio(orden[1]).lower() == "x-internal-token":
            if len(orden) != 3 or m[1] != ";":
                alto(f"la cabecera X-Internal-Token de la línea {linea(orden[0].start())} está escrita de una forma que no se sabe cambiar")
            salen.append(orden[2])
        orden = []
    return salen


modo, ruta = sys.argv[1:]
token, texto = lee(4), lee(ruta)
if "$" in token:
    alto("el token lleva un «$», y nginx lo tomaría por una variable")
if modo == "pon":
    citado = '"' + token.replace("\\", "\\\\").replace('"', '\\"') + '"'
    for m in reversed(valores()):
        if limpio(m) != token:
            solo = m[1] == HUECO and re.fullmatch(r"[\w-]+", token, re.A)
            texto = texto[:m.start()] + (token if solo else citado) + texto[m.end():]
    texto = texto.replace(HUECO, token)
lleva = valores()
if not lleva:
    alto("no lleva la cabecera X-Internal-Token: no hay dónde poner el token")
for m in lleva:
    if limpio(m) != token:
        alto(f"la cabecera X-Internal-Token de la línea {linea(m.start())} no lleva el token del entorno")
if modo == "pon":
    sys.stdout.buffer.write(texto.encode("utf-8", "surrogateescape"))
PY_CABECERAS
}

activado() {
  [[ "$NGINX_ACTIVO" -ef "$NGINX_SITE" ]] || { echo "$NGINX_SITE no es el sitio que nginx tiene activado en $NGINX_ACTIVO." >&2; return 2; }
}

para_sed() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }

obreros() { ps --ppid "$1" -o pid=,args= | sed -nE '/shutting down/!s/^ *([0-9]+) .*/\1/p' | sort; }

recarga_nginx() {  # sale con 0 si nginx trabaja ya con lo que hay en el disco: `reload` sale con 0 aunque nginx lo rechace después
  local jefe antes ahora fin
  jefe=$(systemctl show -p MainPID --value nginx) || jefe=
  [[ $jefe =~ ^[1-9][0-9]*$ ]] && antes=$(obreros "$jefe") || antes=
  systemctl reload nginx || { nginx_fallo="systemctl reload nginx ha fallado"; return 1; }
  [[ -n $antes ]] || return 0
  fin=$(( SECONDS + 20 ))
  while (( SECONDS < fin )); do
    ahora=$(obreros "$jefe") || ahora=
    [[ -z $ahora || -n $(comm -12 <(echo "$antes") <(echo "$ahora")) ]] || return 0
    sleep 0.2
  done
  nginx_fallo="nginx recibió la recarga y no cargó la configuración (su registro de errores dice por qué)"
  return 1
}

prueba_nginx() {  # del motivo, solo el sitio: nginx cita trozos de los valores, y uno puede ser el token
  local dice rc=0
  dice=$(nginx -t 2>&1) || rc=$?
  if (( rc == 0 )); then grep -E '( syntax is ok| test is successful)$' <<< "$dice" >&2 || :
  else grep -oE 'in /[^ ]+:[0-9]+$' <<< "$dice" | sed 's/^in/nginx -t: error en/' >&2 || :
  fi
  return "$rc"
}

carga_nginx() {  # deja en nginx_fallo por qué no; vacío si está en vigor
  nginx_fallo=
  if ! command -v nginx > /dev/null; then nginx_fallo="no encuentro la orden nginx"
  elif ! prueba_nginx; then nginx_fallo="nginx -t no da por buena la configuración"
  else recarga_nginx || :
  fi
}

[[ $EUID -eq 0 ]] || { echo "Ejecuta como root o con sudo." >&2; exit 1; }
unset API_KEY API_INTERNAL_TOKEN PG_PASSWORD  # si quien llama las tenía exportadas, irían en el entorno de cada orden
[[ -d "$ENV_DIR" ]] || install -d -o root -g coinalyze -m 0750 "$ENV_DIR" 2>/dev/null || install -d -o root -g root -m 0750 "$ENV_DIR"
# Una corrida a la vez, con preguntas o con --solo-nginx: el temporal tiene un nombre fijo, y dos se lo quitarían una a otra (se
# perdían los secretos de $ENV_FILE). El cerrojo está vacío y es 0600 en una carpeta donde solo escribe root: nadie más puede
# abrirlo, y por tanto tampoco tomarlo. Va antes del trap: la que se queda fuera no puede llevarse el temporal de la otra. Lo
# heredan las órdenes que lanza: si la matan, no se suelta hasta que acaba la que estuviera a medias.
exec 9>>"$ENV_DIR/.configure_secrets.lock"
flock -w 10 9 || { echo "Hay otra corrida de configure_secrets.sh en marcha: esta no ha tocado nada." >&2; exit 1; }
cambiadas= de_fabrica=0
dice_cambiadas() {  # por su NOMBRE, nunca un valor: una rotación que además cambia otra cosa no puede callárselo (OPE1-N1)
  if [[ -n $cambiadas ]]; then echo "Claves cambiadas en $ENV_FILE:$cambiadas"
  elif [[ ${1-} == final ]]; then echo "No ha cambiado ninguna clave que ya tuviera valor en $ENV_FILE."
  fi
  (( de_fabrica == 0 )) || echo "Y $de_fabrica que no estaban en el fichero, añadidas al final con el valor de fábrica."
  cambiadas= de_fabrica=0
}
# también con un Ctrl-C, un cuelgue o un kill; y si se queda a medias, lo que ya estaba escrito se dice
trap 'rm -f "$(nuevo_de "$ENV_FILE")" "$(nuevo_de "$NGINX_SITE")"; dice_cambiadas' EXIT
rm -f "$(nuevo_de "$ENV_FILE")" "$(nuevo_de "$NGINX_SITE")"  # y lo que dejara un kill -9 lo quita la siguiente
recien_creado=
if [[ ! -f "$ENV_FILE" ]]; then
  recien_creado=1
  install -m 0640 -o root -g coinalyze .env.example "$ENV_FILE" 2>/dev/null || install -m 0640 .env.example "$ENV_FILE"
fi

# Una línea del fichero que da valor a $1, como la lee systemd: con espacios delante o alrededor del «=» también, y un comentario no.
linea_de() { printf '^[[:space:]]*%s[[:space:]]*=' "$1"; }
esta() { grep -qE "$(linea_de "$1")" "$ENV_FILE"; }

current_value() {  # repetida, manda la última: es la que toman systemd y bash
  sed -nE "s/$(linea_de "$1")[[:space:]]*//p" "$ENV_FILE" 2>/dev/null | tail -1 \
    | sed -e 's/[[:space:]]*$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

pon_kv() {  # $1 = la clave; $2 = su valor; $3 = la comilla; $4 = «fabrica» si no lo ha elegido nadie. No escribe lo que ya está
  if ! esta "$1"; then
    [[ -z $(tail -c 1 "$ENV_FILE") ]] || echo >> "$ENV_FILE"  # sin salto al final, la nueva se pegaba a la última
    printf '%s=%s%s%s\n' "$1" "$3" "$2" "$3" >> "$ENV_FILE"
    if [[ ${4-} == fabrica ]]; then de_fabrica=$(( de_fabrica + 1 )); return 0; fi
  elif [[ $(current_value "$1") != "$2" ]]; then
    printf 's|%s.*|%s=%s%s%s|\n' "$(linea_de "$1")" "$1" "$3" "$(para_sed "$2")" "$3" | en_el_entorno
  else
    return 0
  fi
  cambiadas+=" $1"
}

set_kv() { pon_kv "$1" "$2" '"' "${3-}"; }
set_raw_kv() { pon_kv "$1" "$2" "'" "${3-}"; }
si_falta() { esta "$1" || set_kv "$1" "$2" fabrica; }  # lo que no es un secreto no se pisa: el valor de la máquina manda sobre el de fábrica

# ENTER conserva lo que hay sin volver a escribirlo.
ask_secret() {
  local value
  read -rsp "$2$([[ -z $(current_value "$1") ]] || echo " [ENTER=conservar]"): " value; echo
  [[ -z "$value" ]] || set_kv "$1" "$value"
}

ask_value() {  # $3 = el de fábrica, que solo se ofrece si la clave no tiene valor
  local actual value
  actual=$(current_value "$1")
  read -rp "$2 [${actual:-$3}]: " value
  set_kv "$1" "${value:-${actual:-$3}}" "${value:-fabrica}"
}

# El de $ENV_FILE, en el sitio de nginx, que queda 0640 de root:root o más cerrado, aunque no cambie nada. Si sale con otra cosa
# que 0, el sitio está como estaba.
pon_token_en_nginx() {
  local token
  token=$(current_value API_INTERNAL_TOKEN) || token=
  [[ -n $token && $token != replace_* ]] || { echo "$ENV_FILE no tiene API_INTERNAL_TOKEN: el sitio de nginx sigue como estaba." >&2; return 1; }
  reescribe "$NGINX_SITE" root:root cabeceras pon "$token"
}

# Después de cargarlo, mirado otra vez en el disco: sin esto no se dice «Hecho».
nginx_lleva_el_token() { activado && cabeceras mira "$(current_value API_INTERNAL_TOKEN)"; }

if [[ -n $solo_nginx ]]; then
  [[ -f "$NGINX_SITE" ]] || { echo "nginx no tiene el sitio $NGINX_SITE." >&2; exit 1; }
  pon_token_en_nginx || { rc=$?; echo "ERROR: el token de $ENV_FILE NO está en nginx." >&2; exit "$rc"; }
  carga_nginx
  [[ -z $nginx_fallo ]] || { echo "ERROR: $nginx_fallo. El token de $ENV_FILE está escrito en $NGINX_SITE, pero NO está en vigor." >&2; exit 1; }
  nginx_lleva_el_token || { echo "ERROR: el token de $ENV_FILE NO está en nginx." >&2; exit 2; }
  echo "Hecho: nginx tiene cargado el token de $ENV_FILE."
  echo "Si el token ha cambiado, la API sigue con el de antes y la página no contesta hasta que se reinicie:"
  echo "  sudo systemctl restart coinalyze-api"
  exit 0
fi

generate_if_empty() {
  local key="$1"
  local len="${2:-32}"
  if [[ -z "$(current_value "$key")" || "$(current_value "$key")" == replace_* ]]; then
    set_kv "$key" "$(openssl rand -hex "$len")"
  fi
}

echo "Configuración segura de Coinalyze Operator Dashboard"
echo "Archivo: $ENV_FILE"
echo

ask_secret "API_KEY" "Coinalyze.net API key rotada"
generate_if_empty "API_INTERNAL_TOKEN" 32
generate_if_empty "PG_PASSWORD" 24

ask_value "COINALYZE_BASE_URL" "Coinalyze base URL" "https://api.coinalyze.net/v1"
ask_value "INGEST_INTERVAL_SECONDS" "Intervalo ingest segundos" "60"
ask_value "COINALYZE_RATE_LIMIT_UNITS" "Rate limit units" "35"

ask_value "API_HOST" "API host" "127.0.0.1"
ask_value "API_PORT" "API port" "8000"
si_falta "METRICS_ENABLED" "true"
si_falta "LOG_LEVEL" "INFO"

ask_value "PG_HOST" "PostgreSQL host" "127.0.0.1"
ask_value "PG_PORT" "PostgreSQL port" "5432"
ask_value "PG_DB" "PostgreSQL DB" "coinalyze"
ask_value "PG_USER" "PostgreSQL user" "coinalyze"
ask_value "PG_SSLMODE" "PostgreSQL sslmode" "disable"
si_falta "PG_POOL_MIN" "1"
si_falta "PG_POOL_MAX" "4"
api_vigente=$(current_value API_INTERNAL_ALLOWED_CIDRS)
api_vigente="${api_vigente:-$DEFAULT_NGINX_ALLOWED_CIDRS}"
read -rp "CIDR autorizados para API interna [${api_vigente}]: " api_allowed_cidrs
api_elegida=${api_allowed_cidrs:+si}
api_allowed_cidrs="${api_allowed_cidrs:-$api_vigente}"
# el mismo examen que la de nginx y antes de guardarla: con una entrada mala la API se niega a arrancar
valida_cidrs API_INTERNAL_ALLOWED_CIDRS "$api_allowed_cidrs" > /dev/null
set_raw_kv "API_INTERNAL_ALLOWED_CIDRS" "$api_allowed_cidrs" "${api_elegida:-fabrica}"
nginx_vigente=$(current_value NGINX_ALLOWED_CIDRS)
nginx_vigente="${nginx_vigente:-$DEFAULT_NGINX_ALLOWED_CIDRS}"
read -rp "CIDR autorizados en nginx para acceder al dashboard [${nginx_vigente}]: " nginx_allowed_cidrs
nginx_elegida=${nginx_allowed_cidrs:+si}
nginx_allowed_cidrs="${nginx_allowed_cidrs:-$nginx_vigente}"
# se valida aqui, antes de guardarla: tampoco una lista mala se queda en $ENV_FILE
NGINX_ALLOWED_CIDRS="$nginx_allowed_cidrs" render_nginx_allowlist > /dev/null
set_raw_kv "NGINX_ALLOWED_CIDRS" "$nginx_allowed_cidrs" "${nginx_elegida:-fabrica}"
export NGINX_ALLOWED_CIDRS="$nginx_allowed_cidrs"

# La IP de esta máquina entra en TRUSTED_HOSTS solo en una instalación nueva; en las demás, si falta se dice y no se toca.
LXC_IP=$(hostname -I | awk '{print $1}')
if [[ -n $recien_creado ]] || ! esta TRUSTED_HOSTS; then
  set_raw_kv "TRUSTED_HOSTS" "[\"127.0.0.1\",\"localhost\"${LXC_IP:+,\"$LXC_IP\"}]" fabrica
elif [[ -n $LXC_IP && $(current_value TRUSTED_HOSTS) != *"$LXC_IP"* ]]; then
  echo "TRUSTED_HOSTS no lleva la IP de esta máquina ($LXC_IP): sigue como estaba."
fi

# Los de fábrica, SOLO si la clave no está en el fichero. Escribirlos encima devolvía la retención de 365 días a 14 al rotar una
# clave, y la pasada siguiente de coinalyze-daily borraba la historia (OPE1-N1).
for kv in \
  HARD_DATA_RETENTION_DAYS=14 SNAPSHOT_RETENTION_DAYS=30 REALTIME_RETENTION_HOURS=2 \
  DAILY_LOOKBACK_DAYS=13 DAILY_SESSION_RETENTION_DAYS=0 SCALP_ENABLED=true \
  SCALP_FLUSH_SECONDS=2 SCALP_ORDERBOOK_FLUSH_SECONDS=2 SCALP_TRADE_RETENTION_HOURS=6 \
  SCALP_ORDERBOOK_RETENTION_HOURS=6 SCALP_SIGNAL_INTERVAL_SECONDS=10 \
  SCALP_SIGNAL_RETENTION_HOURS=720 TRADESTORE_MAX_BUCKET_MINUTES=20 \
  TRADESTORE_MAX_BUCKETS_PER_KEY=30 BINANCE_BOOK_MAX_EVENT_LAG_SECONDS=10 \
  BINANCE_BOOK_STALE_SECONDS=15 BINANCE_BOOK_FORCE_RECONNECT_SECONDS=82800 \
  EXTERNAL_MACRO_ENABLED=true EXTERNAL_MACRO_REFRESH_SECONDS=3600; do
  si_falta "${kv%%=*}" "${kv#*=}"
done

# Si Nginx ya existe, actualiza el header usado por el proxy externo.
nginx_fallo= sin_token=
if [[ -f "$NGINX_SITE" ]]; then
  write_nginx_allowlist
  pon_token_en_nginx || sin_token=$?
  carga_nginx
  if [[ -z $nginx_fallo$sin_token ]]; then nginx_lleva_el_token || sin_token=2; fi
fi

chown root:coinalyze "$ENV_DIR" "$ENV_FILE" 2>/dev/null || chown root:root "$ENV_DIR" "$ENV_FILE"
chmod 0750 "$ENV_DIR"
chmod 0640 "$ENV_FILE"

echo
echo "Configuración escrita en $ENV_FILE"
dice_cambiadas final
echo "API_INTERNAL_TOKEN actual:"
echo "  sudo bash -lc 'set -a; source $ENV_FILE; set +a; printf %s\\n \"\$API_INTERNAL_TOKEN\"'"
echo
if [[ -f "$NGINX_SITE" && -z $nginx_fallo$sin_token ]]; then
  echo "Hecho: nginx tiene cargado el token de $ENV_FILE."
  echo "Si el token ha cambiado, la API sigue con el de antes y la página no contesta hasta que se reinicie, con lo que sigue."
fi
echo "$([[ -z $nginx_fallo$sin_token ]] && echo 'Reinicia y valida' || echo 'Reinicia y valida cuando esté corregido el ERROR de abajo'):"
echo "  sudo systemctl restart coinalyze-api coinalyze-ingest coinalyze-ws coinalyze-scalp coinalyze-daily$([[ -n "$nginx_fallo" ]] || echo ' nginx')"
echo "  sudo bash -lc 'set -a; source $ENV_FILE; set +a; printf \"X-Internal-Token: %s\" \"\$API_INTERNAL_TOKEN\" | curl -fsS -H @- http://127.0.0.1:8000/api/healthz | python3 -m json.tool'"
if [[ -n "$nginx_fallo" ]]; then
  {
    echo
    echo "ERROR: $nginx_fallo."
    echo "La lista de acceso nueva está escrita, pero NO está en vigor: nginx, si está en marcha, sigue con la ANTERIOR."
    echo "Corrige la causa y ejecuta: sudo nginx -t && sudo systemctl reload nginx"
    echo "No reinicies nginx hasta que nginx -t pase: con la configuración rota no arranca."
  } >&2
  exit 1
fi
if [[ -n "$sin_token" ]]; then
  {
    echo
    echo "ERROR: el token de $ENV_FILE NO está en nginx (el motivo, más arriba). Lo demás está escrito y cargado."
    echo "No reinicies la API hasta que lo lleve: la página se quedaría sin ella."
  } >&2
  exit "$sin_token"
fi

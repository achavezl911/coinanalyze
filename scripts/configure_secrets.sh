#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

ENV_DIR="/etc/coinalyze"
ENV_FILE="$ENV_DIR/coinalyze.env"
NGINX_SITE="/etc/nginx/sites-available/coinalyze"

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


[[ $EUID -eq 0 ]] || { echo "Ejecuta como root o con sudo." >&2; exit 1; }
install -d -o root -g coinalyze -m 0750 "$ENV_DIR" 2>/dev/null || install -d -o root -g root -m 0750 "$ENV_DIR"
if [[ ! -f "$ENV_FILE" ]]; then
  install -m 0640 -o root -g coinalyze .env.example "$ENV_FILE" 2>/dev/null || install -m 0640 .env.example "$ENV_FILE"
fi

set_kv() {
  local key="$1"
  local value="$2"
  local escaped
  escaped=$(printf '%s' "$value" | sed -e 's/[\\&|]/\\&/g')
  if grep -qE "^${key}=" "$ENV_FILE"; then
    sed -i "s|^${key}=.*|${key}=\"${escaped}\"|" "$ENV_FILE"
  else
    printf '%s="%s"\n' "$key" "$value" >> "$ENV_FILE"
  fi
}

set_raw_kv() {
  local key="$1"
  local value="$2"
  local escaped
  escaped=$(printf '%s' "$value" | sed -e 's/[\\&|]/\\&/g')
  if grep -qE "^${key}=" "$ENV_FILE"; then
    sed -i "s|^${key}=.*|${key}=${escaped}|" "$ENV_FILE"
  else
    printf '%s=%s\n' "$key" "$value" >> "$ENV_FILE"
  fi
}

remove_key() {
  local key="$1"
  sed -i "/^${key}=/d" "$ENV_FILE"
}

current_value() {
  local key="$1"
  grep -E "^${key}=" "$ENV_FILE" 2>/dev/null | head -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}

ask_secret() {
  local key="$1"
  local prompt="$2"
  local current="$(current_value "$key")"
  local value
  read -rsp "$prompt${current:+ [ENTER=conservar]}: " value; echo
  [[ -z "$value" ]] && value="$current"
  [[ -n "$value" ]] && set_kv "$key" "$value"
}

ask_value() {
  local key="$1"
  local prompt="$2"
  local default="${3:-}"
  local current="${default:-$(current_value "$key")}" 
  local value
  read -rp "$prompt${current:+ [$current]}: " value
  [[ -z "$value" ]] && value="$current"
  [[ -n "$value" ]] && set_kv "$key" "$value"
}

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
set_kv "METRICS_ENABLED" "true"
set_kv "LOG_LEVEL" "INFO"

ask_value "PG_HOST" "PostgreSQL host" "127.0.0.1"
ask_value "PG_PORT" "PostgreSQL port" "5432"
ask_value "PG_DB" "PostgreSQL DB" "coinalyze"
ask_value "PG_USER" "PostgreSQL user" "coinalyze"
ask_value "PG_SSLMODE" "PostgreSQL sslmode" "disable"
set_kv "PG_POOL_MIN" "1"
set_kv "PG_POOL_MAX" "4"
ask_raw_json_default='["127.0.0.1/32","::1/128","10.10.100.0/28"]'
read -rp "CIDR autorizados para API interna [${ask_raw_json_default}]: " api_allowed_cidrs
api_allowed_cidrs="${api_allowed_cidrs:-$ask_raw_json_default}"
# el mismo examen que la de nginx y antes de guardarla: con una entrada mala la API se niega a arrancar
valida_cidrs API_INTERNAL_ALLOWED_CIDRS "$api_allowed_cidrs" > /dev/null
set_raw_kv "API_INTERNAL_ALLOWED_CIDRS" "'$api_allowed_cidrs'"
read -rp "CIDR autorizados en nginx para acceder al dashboard [${ask_raw_json_default}]: " nginx_allowed_cidrs
nginx_allowed_cidrs="${nginx_allowed_cidrs:-$ask_raw_json_default}"
# se valida aqui, antes de guardarla: tampoco una lista mala se queda en $ENV_FILE
NGINX_ALLOWED_CIDRS="$nginx_allowed_cidrs" render_nginx_allowlist > /dev/null
set_raw_kv "NGINX_ALLOWED_CIDRS" "'$nginx_allowed_cidrs'"
export NGINX_ALLOWED_CIDRS="$nginx_allowed_cidrs"

LXC_IP=$(hostname -I | awk '{print $1}')
if [[ -n "$LXC_IP" ]]; then
  set_raw_kv "TRUSTED_HOSTS" "'[\"127.0.0.1\",\"localhost\",\"$LXC_IP\"]'"
else
  set_raw_kv "TRUSTED_HOSTS" "'[\"127.0.0.1\",\"localhost\"]'"
fi
if grep -qx "SYMBOLS='\[\"BTCUSDT_PERP.A\",\"ETHUSDT_PERP.A\",\"SOLUSDT_PERP.A\"\]'" "$ENV_FILE"; then
  remove_key "SYMBOLS"
fi

for kv in \
  HARD_DATA_RETENTION_DAYS=14 SNAPSHOT_RETENTION_DAYS=30 REALTIME_RETENTION_HOURS=2 \
  DAILY_LOOKBACK_DAYS=13 DAILY_SESSION_RETENTION_DAYS=0 SCALP_ENABLED=true \
  SCALP_FLUSH_SECONDS=2 SCALP_ORDERBOOK_FLUSH_SECONDS=2 SCALP_TRADE_RETENTION_HOURS=6 \
  SCALP_ORDERBOOK_RETENTION_HOURS=6 SCALP_SIGNAL_INTERVAL_SECONDS=10 \
  SCALP_SIGNAL_RETENTION_HOURS=720 TRADESTORE_MAX_BUCKET_MINUTES=20 \
  TRADESTORE_MAX_BUCKETS_PER_KEY=30 BINANCE_BOOK_MAX_EVENT_LAG_SECONDS=10 \
  BINANCE_BOOK_STALE_SECONDS=15 BINANCE_BOOK_FORCE_RECONNECT_SECONDS=3600 \
  EXTERNAL_MACRO_ENABLED=true EXTERNAL_MACRO_REFRESH_SECONDS=3600; do
  set_kv "${kv%%=*}" "${kv#*=}"
done

# Si Nginx ya existe, actualiza el header usado por el proxy externo.
API_INTERNAL_TOKEN="$(current_value API_INTERNAL_TOKEN)"
nginx_fallo=
if [[ -f "$NGINX_SITE" ]]; then
  write_nginx_allowlist
  if grep -q "__API_INTERNAL_TOKEN__" "$NGINX_SITE"; then
    sed -i "s|__API_INTERNAL_TOKEN__|$API_INTERNAL_TOKEN|g" "$NGINX_SITE"
  elif grep -q "proxy_set_header X-Internal-Token" "$NGINX_SITE"; then
    sed -i "s|proxy_set_header X-Internal-Token .*;|proxy_set_header X-Internal-Token \"$API_INTERNAL_TOKEN\";|" "$NGINX_SITE"
  fi
  if ! command -v nginx > /dev/null; then nginx_fallo="no encuentro la orden nginx"
  elif ! nginx -t; then nginx_fallo="nginx -t no da por buena la configuración"
  elif ! systemctl reload nginx; then nginx_fallo="systemctl reload nginx ha fallado"
  fi
fi

chown root:coinalyze "$ENV_DIR" "$ENV_FILE" 2>/dev/null || chown root:root "$ENV_DIR" "$ENV_FILE"
chmod 0750 "$ENV_DIR"
chmod 0640 "$ENV_FILE"

echo
echo "Configuración escrita en $ENV_FILE"
echo "API_INTERNAL_TOKEN actual:"
echo "  sudo bash -lc 'set -a; source $ENV_FILE; set +a; printf %s\\n \"\$API_INTERNAL_TOKEN\"'"
echo
echo "Reinicia y valida:"
echo "  sudo systemctl restart coinalyze-api coinalyze-ingest coinalyze-ws coinalyze-scalp coinalyze-daily$([[ -n "$nginx_fallo" ]] || echo ' nginx')"
echo "  sudo bash -lc 'set -a; source $ENV_FILE; set +a; curl -fsS -H \"X-Internal-Token: \$API_INTERNAL_TOKEN\" http://127.0.0.1:8000/api/healthz | python3 -m json.tool'"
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

#!/usr/bin/env bash
set -Eeuo pipefail
# --captura <fichero>: solo guarda el healthz de ANTES de un despliegue (la linea base del juicio, SMOKE_BASELINE).
CAPTURE=""
if [[ "${1:-}" == --captura ]]; then
  CAPTURE=${2:?usage: smoke_test.sh --captura <fichero> [url]}
  shift 2
fi
BASE_URL=${1:-http://127.0.0.1:8000}
DEPLOY_RESTART_EPOCH=${DEPLOY_RESTART_EPOCH:-}
REQUIRED_HEARTBEATS=${REQUIRED_HEARTBEATS:-}
REQUIRED_SYSTEMD_SERVICES=${REQUIRED_SYSTEMD_SERVICES:-}
CURL_HEADERS=()
COINALYZE_ENV_FILE=${COINALYZE_ENV_FILE:-/etc/coinalyze/coinalyze.env}
if [[ -f "$COINALYZE_ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$COINALYZE_ENV_FILE"
  set +a
fi
# smoke-contract: 2 (deploy-coinalyze lo exige antes de usar este fichero)
# smoke-captura: 1 (deploy-coinalyze solo pide --captura a un humo que trae esta linea)
# Salida: 0 sano; 75 aun arrancando (motivo de arranque conocido: quien llama puede reintentar
# hasta su espera maxima); 86 fallo definitivo (no se reintenta); cualquier otro, un sondeo fallido.
# LINEA BASE (T3). Contrato:
#   --captura F  escribe en F (0600, por rename en su directorio) el JSON de /api/healthz tal cual, con el mismo curl
#                y la misma cabecera que el juicio. Sale 0 con F escrito; si la API no contesta o no da JSON, sale
#                distinto de 0 y F NO existe: quien llama juzga «sin base».
#   SMOKE_BASELINE=F  juzga «no peor que F». Vacia: el juicio de siempre, byte a byte. Ilegible: lo dice en stderr y
#                juzga sin base. Por fila no informativa con latido posterior al reinicio, rango ok < degraded < otro:
#                ok pasa; arranque conocido 75; sin fila en F o rango mayor que en F 86; mismo rango (o menor) y
#                `missing=N` que no crece 0 con «smoke: tolerated pre-existing: <servicio> <estado> missing a->b» en
#                stdout; `missing` que crece 75. Una fila sin latido nuevo IGUAL que en F (mismo updated_at y estado)
#                y lenta (lag > 180 s en F: daily) cuenta como en F. missing_symbols y el retraso > 180 s: solo los
#                que no estaban en F son motivo. El global «degraded» pasa solo si todo no-ok queda tolerado; lo
#                reiniciado sigue debiendo su latido posterior (REQUIRED_HEARTBEATS), como siempre.
# El token va en un fichero de cabeceras 0600 (curl -H @fichero), nunca en el argv de curl: el argv
# de un proceso lo lee cualquier usuario de la maquina.
HEADER_FILE=$(umask 077 && mktemp)
HEALTH_JSON=$(umask 077 && mktemp)
CAPTURE_TMP=""
trap 'rm -f "$HEADER_FILE" "$HEALTH_JSON" ${CAPTURE_TMP:+"$CAPTURE_TMP"}' EXIT
if [[ -n "${API_INTERNAL_TOKEN:-}" && "$BASE_URL" == http://127.0.0.1:* ]]; then
  printf 'X-Internal-Token: %s\n' "$API_INTERNAL_TOKEN" >"$HEADER_FILE"
  CURL_HEADERS=(-H "@$HEADER_FILE")
fi
unset API_INTERNAL_TOKEN
if [[ -n "$CAPTURE" ]]; then
  rm -f -- "$CAPTURE"
  CAPTURE_TMP=$(umask 077 && mktemp "$CAPTURE.XXXXXX")
  # Una API que acepta y no contesta no cuelga el despliegue ANTES de parar nada: tope en segundos, entero > 0 o 20.
  CAPTURE_MAX_TIME=${SMOKE_CAPTURE_MAX_TIME:-20}
  [[ "$CAPTURE_MAX_TIME" =~ ^[0-9]+$ && "$CAPTURE_MAX_TIME" =~ [1-9] ]] || CAPTURE_MAX_TIME=20
  curl --fail --silent --show-error --max-time "$CAPTURE_MAX_TIME" "${CURL_HEADERS[@]}" "$BASE_URL/api/healthz" >"$CAPTURE_TMP"
  python3 -c 'import json, sys; assert isinstance(json.load(open(sys.argv[1], encoding="utf-8")), dict)' "$CAPTURE_TMP"
  mv -f -- "$CAPTURE_TMP" "$CAPTURE"
  CAPTURE_TMP=""
  printf 'Smoke baseline captured: %s\n' "$CAPTURE"
  exit 0
fi
# A collector can pass this check and still die while the HTTP probes below run: its
# heartbeat can stay inside the freshness window even after the process is gone. Reusing
# this function both before and after the probes closes that window instead of trusting
# a single point-in-time check taken before anything actually exercised the services.
require_active_services() {
  local service
  for service in $REQUIRED_SYSTEMD_SERVICES; do
    if systemctl is-failed --quiet "$service"; then
      echo "Required service is not active and healthy: $service (failed)" >&2
      return 86
    fi
    if ! systemctl is-active --quiet "$service"; then
      echo "Required service is not active and healthy: $service (not active yet)" >&2
      return 75
    fi
  done
  return 0
}

require_active_services || exit $?
curl --fail --silent --show-error "${CURL_HEADERS[@]}" "$BASE_URL/api/symbols" >/dev/null
curl --fail --silent --show-error "${CURL_HEADERS[@]}" "$BASE_URL/api/healthz" >"$HEALTH_JSON"
python3 - "$HEALTH_JSON" "$DEPLOY_RESTART_EPOCH" "$REQUIRED_HEARTBEATS" "${SMOKE_BASELINE:-}" <<'PY_HEALTH'
import datetime
import json
import re
import sys

STARTING, DEFINITIVE = 75, 86
# Marcadores de ARRANQUE: el texto EXACTO que un colector escribe en su latido al arrancar, antes de su
# primer ciclo bueno. Si cambia en app/, cambia aqui: tests/test_smoke_arranque.py lo busca en el fuente.
STARTUP_MARKERS = frozenset({
    "collector starting; awaiting successful cycle",  # app/ingest.py:1078
    "scalp collector starting; awaiting stream confirmation",  # app/scalp_collector.py:630
})
# Un compuesto es «comp=estado:detalle» unido por «;» (app/db.py:490-494). El marcador tambien lleva «;»,
# asi que se parte por «;comp=estado:», no por «;».
COMPOSITE_PART = re.compile(r"(?:^|;)([A-Za-z0-9_]+)=(ok|degraded|error|missing):")
# Linea base: rango de un estado (ok < degraded < cualquier otro) y los `missing=N` de un detalle (app/ingest.py los
# escribe como «coverage=a/b,missing=N»; un compuesto trae uno por parte).
RANK = {"ok": 0, "degraded": 1}
MISSING = re.compile(r"(?<![A-Za-z0-9_])missing=([0-9]+)")
# Un latido que no se ha movido desde la base y que ya entonces tenia mas de esto es de los lentos (daily, horario):
# no esperarlo no tapa nada. Los que laten cada pocos segundos (ws, scalp: 90 s; api: 180 s) se siguen esperando.
SLOW_LAG = 180.0


def fail(code: int, message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(code)


def parse_ts(value: object) -> datetime.datetime:
    return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def startup_only(detail: str) -> bool:
    """El detalle es SOLO arranque: un marcador exacto, o un compuesto cuyas partes son todas «degraded» con un
    marcador exacto u «ok», con al menos una de arranque. Las partes «ok» se admiten porque ohlcv_1m late cada
    minuto y metrics_5m cada 300 s (app/ingest.py:1103-1126): durante minutos uno ya esta ok y el otro arranca."""
    if detail in STARTUP_MARKERS:
        return True
    parts = list(COMPOSITE_PART.finditer(detail))
    if not parts or parts[0].start() != 0:
        return False
    starting = False
    for index, part in enumerate(parts):
        end = parts[index + 1].start() if index + 1 < len(parts) else len(detail)
        if part.group(2) == "degraded" and detail[part.end():end] in STARTUP_MARKERS:
            starting = True
        elif part.group(2) != "ok":
            return False
    return starting


def rank(value: object) -> int:
    return RANK.get(str(value), 2)


def missing_counts(detail: str) -> list[int]:
    return [int(n) for n in MISSING.findall(detail)]


def missing_grew(before: list[int], after: list[int]) -> bool:
    """Crece si alguna parte crece (mismas partes) o si crece la suma; sin `missing` en los dos lados, no se compara."""
    if not before or not after:
        return False
    if len(before) == len(after):
        return any(b > a for a, b in zip(before, after, strict=True))
    return sum(after) > sum(before)


def show_missing(counts: list[int]) -> str:
    return str(sum(counts)) if counts else "?"


def load_baseline(baseline_path: str) -> dict | None:
    if not baseline_path:
        return None
    try:
        with open(baseline_path, encoding="utf-8") as handle:
            baseline = json.load(handle)
        if not isinstance(baseline, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as exc:
        print(f"smoke: baseline unreadable, judging without it: {exc}", file=sys.stderr)
        return None
    return baseline


def lagging(health: dict) -> set[str]:
    return {str(r.get("symbol")) for r in health.get("symbols") or [] if float(r.get("lag_seconds") or 0) > 180.0}


path, restart_epoch, required_raw, baseline_path = sys.argv[1:]
try:
    with open(path, encoding="utf-8") as handle:
        health = json.load(handle)
except (OSError, json.JSONDecodeError) as exc:
    fail(DEFINITIVE, f"healthz did not return valid JSON: {exc}")
deployed_at = None
if restart_epoch:
    try:
        deployed_at = datetime.datetime.fromtimestamp(float(restart_epoch), datetime.UTC)
    except (ValueError, OverflowError) as exc:
        fail(DEFINITIVE, f"invalid deploy restart epoch: {exc}")
services = {str(row.get("service")): row for row in health.get("services") or []}
status = health.get("status")
baseline = load_baseline(baseline_path)
if status != "ok" and baseline is not None:
    # El juicio con linea base: lo que ya estaba mal ANTES de empezar no condena al despliegue (P4).
    before_rows = {str(r.get("service")): r for r in baseline.get("services") or []}
    informative = {str(r.get("service")) for r in health.get("informative_services") or []}
    starting = [f"missing heartbeat: {s}" for s in health.get("missing_services") or []]
    tolerated: list[str] = []
    for name, row in sorted(services.items()):
        if name in informative:
            continue
        try:
            updated_at = parse_ts(row.get("updated_at"))
        except ValueError:
            fail(DEFINITIVE, f"invalid heartbeat timestamp for {name}")
        now_status = row.get("status")
        detail = str(row.get("detail") or "")
        before = before_rows.get(name)
        if deployed_at is None or updated_at < deployed_at:
            if deployed_at is None and now_status == "ok":
                continue
            if (
                before is not None
                and before.get("updated_at") == row.get("updated_at")
                and before.get("status") == now_status
                and float(before.get("lag_seconds") or 0) > SLOW_LAG
            ):
                if now_status != "ok":
                    counts = show_missing(missing_counts(detail))
                    tolerated.append(f"smoke: tolerated pre-existing: {name} {now_status} missing {counts}->{counts}")
                continue
            starting.append(f"awaiting first heartbeat since restart: {name}")
        elif now_status == "ok":
            continue
        elif now_status == "degraded" and startup_only(detail):
            starting.append(f"collector starting since restart: {name}")
        else:
            before_status = None if before is None else before.get("status")
            if before is None or rank(now_status) > rank(before_status):
                fail(
                    DEFINITIVE,
                    f"healthz is {status!r}: {name} reported {now_status!r} after the restart "
                    f"(before the deploy: {before_status!r}): {detail[:200]}",
                )
            a, b = missing_counts(str(before.get("detail") or "")), missing_counts(detail)
            if missing_grew(a, b):
                starting.append(f"missing grew since before the deploy: {name} {show_missing(a)}->{show_missing(b)}")
            else:
                tolerated.append(
                    f"smoke: tolerated pre-existing: {name} {now_status} missing {show_missing(a)}->{show_missing(b)}"
                )
    before_missing = {str(s) for s in baseline.get("missing_symbols") or []}
    now_missing = {str(s) for s in health.get("missing_symbols") or []}
    now_lagging = lagging(health)
    if now_missing - before_missing or now_lagging - lagging(baseline):
        starting.append("ingest has not caught up with every symbol")
    else:
        tolerated += [f"smoke: tolerated pre-existing: symbol {s} missing" for s in sorted(now_missing)]
        tolerated += [f"smoke: tolerated pre-existing: symbol {s} lag>180s" for s in sorted(now_lagging)]
    if status != "degraded":
        fail(DEFINITIVE, f"healthz is not ok: {status!r} and no known startup reason explains it")
    if starting:
        fail(STARTING, f"healthz is not ok: {status!r} (starting: {'; '.join(starting[:6])})")
    if not tolerated:
        fail(DEFINITIVE, f"healthz is not ok: {status!r} and nothing in the baseline explains it")
    for line in tolerated:
        print(line)
elif status != "ok":
    # «degraded» solo se tolera por un motivo de ARRANQUE conocido: un latido gobernado que aun no ha
    # llegado (falta, o es de antes del reinicio), un colector que DESPUES del reinicio solo dice que arranca
    # («degraded» con un marcador de STARTUP_MARKERS, solo o en cada parte de arranque de un compuesto) o la
    # ingesta que aun no ha alcanzado a los simbolos. Cualquier otro no-ok posterior al reinicio es un fallo.
    informative = {str(r.get("service")) for r in health.get("informative_services") or []}
    starting: list[str] = [f"missing heartbeat: {s}" for s in health.get("missing_services") or []]
    for name, row in sorted(services.items()):
        if name in informative:
            continue
        try:
            updated_at = parse_ts(row.get("updated_at"))
        except ValueError:
            fail(DEFINITIVE, f"invalid heartbeat timestamp for {name}")
        if deployed_at is None or updated_at < deployed_at:
            if deployed_at is not None or row.get("status") != "ok":
                starting.append(f"awaiting first heartbeat since restart: {name}")
        elif row.get("status") == "degraded" and startup_only(str(row.get("detail") or "")):
            starting.append(f"collector starting since restart: {name}")
        elif row.get("status") != "ok":
            detail = str(row.get("detail") or "")[:200]
            fail(DEFINITIVE, f"healthz is {status!r}: {name} reported {row.get('status')!r} after the restart: {detail}")
    if health.get("missing_symbols") or any(float(r.get("lag_seconds") or 0) > 180.0 for r in health.get("symbols") or []):
        starting.append("ingest has not caught up with every symbol")
    if status != "degraded" or not starting:
        fail(DEFINITIVE, f"healthz is not ok: {status!r} and no known startup reason explains it")
    fail(STARTING, f"healthz is not ok: {status!r} (starting: {'; '.join(starting[:6])})")
if deployed_at is not None:
    for service in required_raw.split():
        row = services.get(service)
        if row is None:
            fail(STARTING, f"post-restart heartbeat missing: {service}")
        try:
            updated_at = parse_ts(row["updated_at"])
        except (KeyError, ValueError) as exc:
            fail(DEFINITIVE, f"invalid heartbeat timestamp for {service}: {exc}")
        if updated_at < deployed_at:
            fail(
                STARTING,
                f"heartbeat predates restart: {service} updated_at={updated_at.isoformat()} "
                f"restart={deployed_at.isoformat()}",
            )
PY_HEALTH
curl --fail --silent --show-error "${CURL_HEADERS[@]}" "$BASE_URL/api/ai/profiles" >/dev/null
# /metrics estuvo devolviendo 500 durante versiones sin que nadie lo notara,
# justamente porque el smoke test no lo cubria.
if [[ "${METRICS_ENABLED:-true}" == "true" ]]; then
  curl --fail --silent --show-error "${CURL_HEADERS[@]}" "$BASE_URL/metrics" >/dev/null
fi
SYMBOL=$(curl --fail --silent "${CURL_HEADERS[@]}" "$BASE_URL/api/symbols" \
  | sed -n 's/.*"symbol":"\([^"]*\)".*/\1/p' | head -n1)
if [[ -n "$SYMBOL" ]]; then
  for path in /api/dashboard/state /api/market-memory /api/scalp/summary /api/data-confidence /api/wyckoff /api/external-macro; do
    curl --fail --silent --show-error --get --data-urlencode "symbol=$SYMBOL" \
      "${CURL_HEADERS[@]}" "$BASE_URL$path" >/dev/null
  done
fi
# Required again, immediately before success: a collector that died mid-probe must not
# be masked by a still-fresh heartbeat or by probes that happened to succeed anyway.
require_active_services || exit $?
printf 'Smoke test OK: %s\n' "$BASE_URL"

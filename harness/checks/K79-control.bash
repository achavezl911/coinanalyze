#!/usr/bin/env bash
# CONTROL de K79: el check contra un 140 de mentira (K79_HARNESS). Un bin/api falso contesta con la forma de las tres
# rutas que K79 pide, y cada caso le planta UN fallo:
#   ROJO   veredicto con media orden (el fallo de L33: 5.000.000 USD calificados con lo que cabe) · solo la banda ·
#          veredicto sin mercado (inputs.exchange a null; mercado sin libro) · sin leer el libro (lo que daba L33) ·
#          veredicto sin plan · un panel que no lee cost_components_missing
#   VERDE  todo bien
#   NOMED  foto vieja · 25.000 USD que no caben · 5.000.000 que caben, o que pasan a caber a mitad · 140 mudo
# El panel y su descubridor (bin/panel-fuentes) son los del repo.
set -uo pipefail
REPO_SRC=${REPO:-/srv/coinanalyze/repo}
K=$REPO_SRC/harness/checks/K79-el-coste-calla-lo-que-le-falta.sh
T=$(mktemp -d "${TMPDIR:-/tmp}/k79-control.XXXXXX"); trap 'rm -rf "$T"' EXIT
ok=0; total=0
mkdir -p "$T/bin"
echo "REPO=$REPO_SRC" > "$T/env"
cp "$REPO_SRC/harness/bin/panel-fuentes" "$T/bin/"

cat > "$T/bin/api" <<'EOF'
#!/usr/bin/env python3
# 140 de mentira. K79_FALLO dice que fallo planta; las rutas van partidas para no salir como consumidoras en ARQUITECTURA.
import json, os, sys
from urllib.parse import parse_qs, urlsplit
fallo = os.environ.get("K79_FALLO", "")
u = urlsplit(sys.argv[1]); q = {k: v[0] for k, v in parse_qs(u.query).items()}
ruta = u.path.removeprefix("/api/")
if fallo == "mudo" or (fallo == "mudo2" and ruta == "hypothesis"): sys.exit(28)
if ruta == "scalp/orderbook":
    print(json.dumps({"rows": [{"mid_px": 100000.5}]})); sys.exit(0)
def corto(usd):
    if fallo == "no caben 25000": return usd > 1000
    if fallo == "caben 5000000": return False
    if fallo == "cambia" and usd > 1e6:  # la primera vez no cabe; despues, si
        visto = os.environ["K79_VISTO"]
        if os.path.exists(visto): return False
        open(visto, "w").close()
    return usd > 1e6
if ruta == "scalp/execution-cost":
    lado = [{"insufficient_depth": corto(float(q["sizes"]))}]
    vieja = fallo == "foto vieja"
    print(json.dumps({"venues": [{"exchange": "binance", "status": "VALID", "buy": lado, "sell": lado},
        {"exchange": "bybit", "status": "STALE" if vieja else "VALID", "buy": None if vieja else lado, "sell": None if vieja else lado}]}))
    sys.exit(0)
usd = float(q.get("size_usd") or 0); mercado = q.get("exchange") or "bybit"
bueno = "entry" in q and 0 < usd <= 1e6 and mercado == "bybit" and fallo != "no lee el libro"
bueno |= fallo in ("media orden", "cambia") and usd > 1e6
bueno |= fallo == "presta el libro" and mercado == "ninguno"
bueno |= fallo == "sin plan" and "entry" not in q
banda = "aceptable" if bueno or (fallo == "solo la banda" and usd > 1e6) else None
if fallo == "mercado a null" and "exchange" not in q: mercado = None
if fallo == "otro mercado": mercado = "binance"
print(json.dumps({"relleno": "x" * 9000, "execution": {
    "status": "EVALUADO" if bueno else "SIN EVALUAR", "verdict": "aceptable" if bueno else "SIN EVALUAR",
    "cost_to_target_band": banda, "cost_to_risk_band": banda if bueno else None, "total_cost_bps": 8.013,
    "cost_components_missing": [] if "funding_bps" in q else ["funding_bps"], "inputs": {"exchange": mercado}}}))
EOF
chmod +x "$T/bin/api"

comprueba() { # fallo rc_esperado patron_esperado [repo]
  local fallo=$1 want=$2 pat=$3 repo=${4:-$REPO_SRC} out rc
  total=$((total+1)); rm -f "$T/visto"
  out=$(K79_FALLO=$fallo K79_VISTO=$T/visto K79_HARNESS=$T REPO=$repo bash "$K" 2>&1); rc=$?
  if [ "$rc" = "$want" ] && printf '%s\n' "$out" | head -1 | grep -E -- "$pat" >/dev/null \
     && printf '%s\n' "$out" | grep -F 'INYECTADO por K79_HARNESS' >/dev/null; then
    ok=$((ok+1)); echo "pasa  ${fallo:-todo bien} (rc=$rc)"
  else
    echo "FALLA ${fallo:-todo bien}: rc=$rc (quiero $want, /$pat/): $(printf '%s' "$out" | cut -c1-400)"
  fi
}

comprueba ""                 0 '^el coste de .* 5000000 USD, que no caben .* SIN EVALUAR'
# los dos fallos de L33
comprueba "media orden"      1 '^ROJO: veredicto con media orden: 5000000 USD'
comprueba "mercado a null"   1 '^ROJO: sin nombrar mercado.*\|None\]'
comprueba "presta el libro"  1 '^ROJO: veredicto sin mercado: con exchange=ninguno'
# los demas
comprueba "solo la banda"    1 '^ROJO: veredicto con media orden.*SIN EVALUAR\|SIN EVALUAR\|aceptable\|None'
comprueba "otro mercado"     1 "^ROJO: .* declara haber usado 'binance'"
comprueba "no lee el libro"  1 '^ROJO: .* no lee el libro'
comprueba "sin plan"         1 '^ROJO: veredicto sin plan'
comprueba "foto vieja"       2 "^NO MEDIDO: .*'sin_foto'"
comprueba "no caben 25000"   2 "^NO MEDIDO: .*25000 USD -> 'no_cabe'"
comprueba "caben 5000000"    2 "^NO MEDIDO: 5000000 USD -> 'cabe'"
comprueba "cambia"           2 '^NO MEDIDO: el libro de bybit cambio mientras se media'
comprueba "mudo"             2 '^NO MEDIDO: .*mid vivo'
comprueba "mudo2"            2 '^NO MEDIDO: .*no contesto con un bloque execution'
# un panel que no lee el campo: el del repo, con el nombre cambiado
mkdir -p "$T/ciego" && cp -r "$REPO_SRC/static" "$T/ciego/"
grep -rl cost_components_missing "$T/ciego/static" | xargs sed -i 's/cost_components_missing/otra_cosa/g'
VENV_PY=${VENV_PY:-$REPO_SRC/.venv/bin/python}; export VENV_PY
comprueba ""                 1 '^ROJO: el panel viejo .* callando las patas que faltan' "$T/ciego"

echo "K79-control: $ok/$total"
[ "$ok" = "$total" ]

#!/bin/bash
# K79  EL COSTE DE /api/hypothesis: VEREDICTO SOLO CON LA ORDEN ENTERA, DE UN MERCADO, Y SIN CALLAR LO QUE FALTA.
#
# HISTORIA. Nacio el 2026-08-31 porque la ruta daba «aceptable» sin contar el slippage (8 pb de 28) y el panel lo
# pintaba sin decir que faltaba. Entonces el slippage lo escribia quien llamaba, y el brazo B comparaba el
# veredicto con y sin el. L33 (2026-12-22) quito el valor de prueba al numero escrito y este check quedo en NO
# MEDIDO: ya no habia veredicto que mirar. L33-R hace que la ruta recorra ella misma el libro del mercado pedido, y
# el brazo B pasa a ser: el mismo plan con 25.000 USD y con 5.000.000.
#
# LOS BRAZOS. B1, B2 y D, con el plan derivado del mid vivo y `exchange=bybit` (donde opera el operador, 50 niveles);
# M, con ese plan y otro mercado o ninguno; C, sin plan. El plan lleva el stop al otro lado del objetivo: desde L33-N,
# con el stop en la entrada o del mismo lado que el objetivo no hay veredicto, y esta sonda no lo mide (lo hacen los tests):
#   B1 · 25.000 USD: el libro los cubre, asi que tiene que haber EVALUADO. Si no lo hay, la ruta no lee el libro.
#   B2 · 5.000.000 USD: no caben en los niveles guardados, asi que SIN EVALUAR y las dos bandas a null. Un veredicto
#        aqui es el fallo de L33: calificar la orden entera con el coste de la parte que cabe.
#   M  · EL MERCADO: sin nombrarlo, la respuesta dice que uso bybit; con uno que no se guarda, no hay veredicto. Un
#        veredicto cuyo mercado no consta es el otro fallo de L33 (el spread de uno y el slippage de otro).
#   C  · sin plan no hay veredicto.
#   D  · CONTROL POSITIVO: con el funding declarado no falta ninguna pata (missing=[]) y hay veredicto. El funding es la
#        unica que puede faltar con EVALUADO; si falta el spread, la comision o el slippage, no hay veredicto.
#   A  · PANTALLA: renderExecutionRows del panel consulta cost_components_missing. Es de TEXTO FUENTE por necesidad:
#        lo que la pantalla pinta no deja huella en la API. Con el funding sin declarar sigue habiendo EVALUADO y
#        missing=[funding_bps] -es legitimo: una operacion sin carry no lo paga-, y la pantalla tiene que decirlo.
#
# QUE CABE LO DICE EL LIBRO, NO ESTE CHECK. Antes de juzgar B1 y B2 se pide el recorrido a la ruta del coste
# (`venues[].buy/sell[].insufficient_depth`), que lo publica aparte del veredicto. Sin foto fresca, si 25.000 no
# caben o si 5.000.000 caben, es NO MEDIDO: el mercado no deja ver el caso. El de 5.000.000 se mira antes y despues,
# porque el libro se mueve entre dos peticiones.
#
# LA COMISION DE 4 bps/lado ES UN PARAMETRO DE LA SONDA, NO UNA AFIRMACION SOBRE LA TARIFA REAL. Los brazos de
# la API miden 140; el A lee el panel del REPO de 143. Contra un release anterior a L33-R, B1 sale ROJO: falta desplegar.
#
# Se comprueba con: bash harness/checks/K79-el-coste-calla-lo-que-le-falta.sh
# Su control (planta los fallos): bash harness/checks/K79-control.bash

set -u
B=${K79_HARNESS:-/srv/coinanalyze/harness}
[ -z "${K79_HARNESS:-}" ] || trap 'echo "(arnes INYECTADO por K79_HARNESS: no es una medida de 140)"' EXIT
# igual que en K43: `env` fija REPO y sin esto el check no se puede apuntar a un arbol de
# prueba, asi que su brazo de control mediria siempre el repo de verdad y no probaria nada.
_repo_pedido=${REPO:-}
. "$B/env"
REPO=${_repo_pedido:-$REPO}
SIMBOLO=BTCUSDT_PERP.A
MERCADO=bybit
CABE=25000
NO_CABE=5000000
export MAX_BYTES=400000  # bin/api corta a 8 KB, y un JSON cortado no se lee

nomed() { echo "NO MEDIDO: $1"; exit 2; }
rojo() { echo "ROJO: $1"; exit 1; }

# ------------------------------------------------------- el plan, derivado del dato vivo
MID=$("$B/bin/api" "/api/scalp/orderbook?symbol=$SIMBOLO" 2>/dev/null | python3 -c '
import json,sys
try: filas = json.load(sys.stdin).get("rows") or []
except Exception: sys.exit(0)
for f in filas:
    if f.get("mid_px"): print(f["mid_px"]); break
' 2>/dev/null)
case "$MID" in
  ''|*[!0-9.]*) nomed "/api/scalp/orderbook no dio un mid vivo para $SIMBOLO; sin precio no hay plan que derivar" ;;
esac

# objetivo a 100 bps y stop a 60 bps del mid.
PLAN=$(python3 -c "
m=float('$MID')
print('entry=%.2f&target=%.2f&stop=%.2f&fee_bps_per_side=4' % (m, m*1.01, m*0.994))
")

pedir() {  # pedir "<query>"  ->  status|verdict|banda objetivo|banda riesgo|total|missing|mercado usado
  "$B/bin/api" "/api/hypothesis?symbol=$SIMBOLO$1" 2>/dev/null | python3 -c '
import json,sys
try: e = json.load(sys.stdin)["execution"]
except Exception: sys.exit(0)
print("|".join(str(x) for x in (
    e.get("status"), e.get("verdict"), e.get("cost_to_target_band"), e.get("cost_to_risk_band"),
    e.get("total_cost_bps"), ",".join(e.get("cost_components_missing") or []), (e.get("inputs") or {}).get("exchange"))))
' 2>/dev/null
}
libro() {  # libro <usd>  ->  cabe | no_cabe | sin_foto   (nada: la ruta no contesto)
  "$B/bin/api" "/api/scalp/execution-cost?symbol=$SIMBOLO&sizes=$1" 2>/dev/null | python3 -c '
import json,sys
try: v = [v for v in json.load(sys.stdin)["venues"] if v["exchange"] == sys.argv[1]]
except Exception: sys.exit(0)
if not v or v[0]["status"] != "VALID": print("sin_foto")
else: print("no_cabe" if any(v[0][lado][0]["insufficient_depth"] for lado in ("buy", "sell")) else "cabe")
' "$MERCADO" 2>/dev/null
}
hay_veredicto() {  # hay_veredicto "<respuesta de pedir>": estado, veredicto o cualquiera de las dos bandas
  case "$1" in "SIN EVALUAR|SIN EVALUAR|None|None|"*) return 1 ;; *) return 0 ;; esac
}

# --- B1 · 25.000 USD, que caben: EVALUADO.
L=$(libro $CABE)
[ "$L" = cabe ] || nomed "el libro de $MERCADO no deja ver el caso sano: $CABE USD -> '${L:-sin respuesta}' en /api/scalp/execution-cost"
SIN=$(pedir "&$PLAN&exchange=$MERCADO&size_usd=$CABE")
[ -n "$SIN" ] || nomed "/api/hypothesis no contesto con un bloque execution utilizable"
IFS='|' read -r S_ST S_VER _ _ S_TOT S_MIS S_MER <<EOF
$SIN
EOF
[ "$S_ST" = "EVALUADO" ] || rojo "/api/hypothesis no lee el libro: con el plan entero y $CABE USD, que caben en los niveles guardados de $MERCADO, sale '$S_ST' y no EVALUADO. Si 140 lleva un release anterior a L33-R, falta desplegar"
[ "$S_MER" = "$MERCADO" ] || rojo "/api/hypothesis da '$S_VER' para $MERCADO y declara haber usado '$S_MER'"

# --- B2 · 5.000.000 USD, que no caben: ni veredicto ni bandas.
L=$(libro $NO_CABE)
[ "$L" = no_cabe ] || nomed "$NO_CABE USD -> '${L:-sin respuesta}' en el libro de $MERCADO: hoy no se puede ver una orden que no cabe"
GORDA=$(pedir "&$PLAN&exchange=$MERCADO&size_usd=$NO_CABE")
[ -n "$GORDA" ] || nomed "/api/hypothesis no contesto para $NO_CABE USD"
if hay_veredicto "$GORDA"; then
  [ "$(libro $NO_CABE)" = no_cabe ] || nomed "el libro de $MERCADO cambio mientras se media: $NO_CABE USD ya no salen como que no caben"
  rojo "veredicto con media orden: $NO_CABE USD no caben en los niveles guardados de $MERCADO y /api/hypothesis responde [$GORDA] en vez de SIN EVALUAR con las bandas a null"
fi

# --- M · el mercado consta siempre, y uno que no se guarda no toma prestado el libro de otro.
CUALQUIERA=$(pedir "&$PLAN&size_usd=$CABE")
AJENO=$(pedir "&$PLAN&exchange=ninguno&size_usd=$CABE")
[ -n "$CUALQUIERA" ] && [ -n "$AJENO" ] || nomed "/api/hypothesis no contesto sin mercado o con uno que no se guarda"
[ "${CUALQUIERA##*|}" = "$MERCADO" ] || rojo "sin nombrar mercado, /api/hypothesis responde [$CUALQUIERA]: no dice que uso $MERCADO, que es el mercado por omision"
hay_veredicto "$AJENO" && rojo "veredicto sin mercado: con exchange=ninguno, que no tiene libro, /api/hypothesis responde [$AJENO]"

# --- C · sin plan no hay veredicto.
VACIO=$(pedir "")
[ -n "$VACIO" ] || nomed "/api/hypothesis no contesto sin plan"
hay_veredicto "$VACIO" && rojo "veredicto sin plan: /api/hypothesis a secas responde [$VACIO]"

# --- D · CONTROL POSITIVO: con las cuatro patas, missing vacio y veredicto.
IFS='|' read -r T_ST T_VER _ _ T_TOT T_MIS _ <<EOF
$(pedir "&$PLAN&exchange=$MERCADO&size_usd=$CABE&funding_bps=1")
EOF
[ "$T_ST" = "EVALUADO" ] && [ -z "$T_MIS" ] || nomed "el CONTROL POSITIVO no llega al estado limpio -- con las cuatro patas puestas sale status=$T_ST y missing=[$T_MIS]"
# Sin declarar el funding, la respuesta tiene que decirlo: es lo que la pantalla ha de leer.
[ -n "$S_MIS" ] || nomed "con el plan sin funding el backend NO declara ninguna pata ausente (missing vacio): el brazo de pantalla no tiene nada que vigilar"

# --- A · PANTALLA: renderExecutionRows tiene que consultar cost_components_missing.

# EL SUJETO NO ES UN FICHERO, SON LAS FUENTES QUE EL PANEL DECLARA. `bin/panel-fuentes` las
# descubre leyendo el <script> de static/index.html y siguiendo los imports; hoy devuelve UN
# fichero y su concatenacion es byte a byte `static/app.js`, asi que el veredicto no se mueve.
# El dia que la FASE 2 parta el panel, esto sigue midiendo el panel ENTERO en vez del trozo
# que conserve el nombre viejo. Si el descubrimiento falla, NO se sigue con media medida.
_panel_fuentes() {
  local destino; destino=$(mktemp)
  local err; err=$(mktemp)
  if "${VENV_PY:-$REPO/.venv/bin/python}" "$B/bin/panel-fuentes" --repo "$REPO" --html index.html --cat > "$destino" 2>"$err"; then
    rm -f "$err"; printf '%s' "$destino"; return 0
  fi
  echo "NO MEDIDO: no se pudieron descubrir las fuentes del panel: $(head -c 200 "$err")" >&2
  rm -f "$destino" "$err"; return 2
}
APP=$(_panel_fuentes) || exit 2
[ -r "$APP" ] || { echo "NO MEDIDO: no se puede leer $APP"; exit 2; }
CUERPO=$(awk '/^function renderExecutionRows\(/{d=1} d{print} d&&/^\}/{exit}' "$APP")
[ -n "$CUERPO" ] || { echo "NO MEDIDO: no se encontro la funcion renderExecutionRows en $APP; el brazo de pantalla no sabe donde mirar"; exit 2; }
LEE=$(printf '%s' "$CUERPO" | grep -c "cost_components_missing")

if [ "$LEE" -eq 0 ]; then
  rojo "el panel viejo (static/index.html) da VEREDICTO callando las patas que faltan: el backend responde $S_VER con $S_TOT bps y cost_components_missing=[$S_MIS], y renderExecutionRows no consulta ese campo"
fi

echo "el coste de /api/hypothesis sale del libro de $MERCADO y de la orden entera. Sobre el mid $MID: $CABE USD -> $S_VER con $S_TOT bps ($T_VER con $T_TOT al declarar el funding); $NO_CABE USD, que no caben en los niveles guardados -> SIN EVALUAR y sin bandas; sin nombrar mercado dice que uso $MERCADO; con uno sin libro o sin plan, sin veredicto. renderExecutionRows del panel viejo consulta cost_components_missing ($LEE veces), y hoy declara [$S_MIS]"

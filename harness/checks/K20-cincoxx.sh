#!/bin/bash
# K20  ningun endpoint puede devolver 5xx. ROJO hoy: /api/external-macro responde 500
# el 100% de las veces (1712 de 1712 en el access.log de 140) porque
# app/external_macro.py:319 hace float(row["price_close"]) sobre un NULL. Un hueco ni
# se declara ni se enmascara: tumba la peticion entera.
#
# Las rutas se ENUMERAN DEL CODIGO, no de una lista escrita a mano: se importa
# app.api y se lee su propio openapi(). Si manana alguien anade un endpoint, entra
# solo en el barrido. Una lista a mano es como K05 se paso 15 dias sin ver dos
# websockets muertos. Importar app.api NO abre la base: create_pool solo corre en el
# arranque de la aplicacion, y aqui no se arranca.
#
# Falla CERRADO en tres casos distintos, y los distingue en la salida:
#   5xx   -> el endpoint esta roto. Es el fallo que persigue K20.
#   4xx   -> el barrido no sabe llamar a esa ruta (parametro nuevo, o mal valor).
#            Tambien es fallo: un check que se salta lo que no entiende pasa a verde
#            sin haber probado nada.
#   parametro obligatorio desconocido -> se para y lo dice, en vez de omitirlo. Antes de
#            rendirse lo intenta rellenar desde la declaracion de la ruta (K20-rellena.py).
#
# Salida 2 = NO MEDIDO: solo si no hay repo/venv o si la API no contesta a nada.
set -uo pipefail
_REPO_LLAMANTE=${REPO:-}
B=/srv/coinanalyze/harness; . "$B/env"
REPO=${_REPO_LLAMANTE:-${REPO:-/srv/coinanalyze/repo}}
# El interprete puede venir de fuera: el gate de K15 corre estos checks contra el
# arbol de origin/main, que no tiene .venv propio. El venv solo aporta dependencias;
# el arbol que se mide lo fija REPO.
PY="${VENV_PY:-$REPO/.venv/bin/python}"

[ -x "$PY" ] || { echo "NO MEDIDO: falta $PY"; exit 2; }

# LA POBLACION LA MANDA PRODUCCION, no el arbol de trabajo. K20 pregunta "hay algun
# endpoint de 140 devolviendo 5xx", asi que la lista de rutas tiene que salir de lo que
# 140 SIRVE, no de lo que este arbol declara. Enumerando del arbol -que va en rama y por
# delante de prod durante todo el desarrollo- cada endpoint nuevo sacaba un 404 y K20 lo
# contaba ROJO, convirtiendo "tenemos trabajo sin mergear" en "produccion esta rota".
# No se puede preguntar por openapi: 140 no lo publica -404 en /openapi.json,
# /api/openapi.json y /docs/openapi.json-, asi que se lee del release que corre.
# TODAS las que sirve: app/api.py y lo que monta con include_router (app/rutas/*.py desde PR 25). El grep
# de «^@app.(get|post)» sobre app/api.py dejaba las movidas como «sin desplegar», fuera del barrido y en
# silencio. A 140 solo se le pide `cat <fichero>`; el analisis va aqui, en K20-rutas.py. Si no puede
# leer un modulo montado, NO MEDIDO: nunca menos rutas. Prueba: tests/test_k20_rutas_release.py.
K20_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
RUTAS_PROD=$("$PY" "$K20_DIR/K20-rutas.py" "$B/bin/prod" /opt/coinalyze/current 2>&1) \
  || { echo "NO MEDIDO: no se pudo enumerar las rutas del release de 140: ${RUTAS_PROD#NO MEDIDO: }" | head -3; exit 2; }
RUTAS_PROD=$(printf '%s\n' "$RUTAS_PROD" | awk '$2 ~ /^\// {print $2}' | sort -u | tr '\n' ' ')
[ -n "${RUTAS_PROD// /}" ] || { echo "NO MEDIDO: no se pudo enumerar las rutas del release de 140"; exit 2; }
# VERDAD DE CAMPO (R4). El lector es estatico y cada ronda encontro una forma que no veia (alias de router, getattr con
# nombre no literal): rc 0 con una ruta de menos. Aqui el MISMO lector, sobre los ficheros del arbol medido, se compara
# con la aplicacion de ese arbol importada de verdad con $PY (sin arrancarla; grupo de procesos propio, temporales,
# SIGKILL al grupo a los VERDAD_S=60 s de K20-rutas.py). Toda diferencia es NO MEDIDO con ruta y fichero:linea; sin
# interprete o sin poder importar, NO MEDIDO. Prueba: tests/test_k20_verdad.py.
VERDAD=$("$PY" "$K20_DIR/K20-rutas.py" --compara "$PY" "$REPO" 2>&1) \
  || { echo "NO MEDIDO: ${VERDAD#NO MEDIDO: }" | head -3; exit 2; }
NO_MIDE="NO MIDE: rutas anadidas al arrancar (lifespan, eventos), websocket, estaticos y documentacion de FastAPI \
(contados, sin comparar) ni \
metodos que no son GET/POST; el lector se contrasta con el arbol medido, no con el release de 140; un symbol usado \
en un subindice con tupla (PARES[symbol, x]) no se ve y se pide a ciegas: falla cerrado (rc 1)"

# Un parametro obligatorio que VALORES no conoce se rellena desde la declaracion de la ruta
# (K20-rellena.py: el validador que su manejador ya llama decide que forma vale). Si no se
# puede, PARAM y ROJO, como antes. Control: K20-control.bash. `symbol` va con el que ACEPTA cada ruta (su enum o
# el conjunto contra el que lo valida: ACTIVOS en derivados/orderflow/libro, SETTINGS.SYMBOLS en validate_symbol);
# con BTCUSDT_PERP.A para todas, /api/derivados/vivo daba 422. Si no se sabe leer, PARAM. Prueba: test_k20_barrido.py.
RELLENA="$K20_DIR/K20-rellena.py"
[ -r "$RELLENA" ] || { echo "NO MEDIDO: falta $RELLENA"; exit 2; }

salida=$(cd "$REPO" && RUTAS_PROD="$RUTAS_PROD" K20_RELLENA="$RELLENA" "$PY" - "$API_PROD" "$NETRC" <<'PY' 2>&1
import json, subprocess, sys, urllib.parse
import importlib.util
from datetime import UTC, datetime, timedelta
_spec = importlib.util.spec_from_file_location("k20_rellena", __import__("os").environ["K20_RELLENA"])
k20_rellena = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(k20_rellena)

base, netrc = sys.argv[1], sys.argv[2]

def pedir(ruta, max_time="20"):
    """Devuelve el codigo HTTP como cadena. curl -w lo imprime aunque expire."""
    cmd = ["curl", "-sS", "-k", "--netrc-file", netrc, "--max-time", max_time,
           "-o", "/dev/null", "-w", "%{http_code}", base + ruta]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return (p.stdout or "000").strip()[-3:]

try:
    from app.api import app
except Exception as exc:
    print("NOMED no se pudo importar app.api: %s" % exc)
    raise SystemExit(0)

spec = app.openapi()

# El unico valor que no es constante: los numericos se sacan del precio de verdad,
# para no dejar una cifra fija que envejezca en el propio check.
cierre = None
try:
    crudo = subprocess.run(
        ["curl", "-sS", "-k", "--netrc-file", netrc, "--max-time", "20",
         base + "/api/ohlcv?symbol=BTCUSDT_PERP.A"],
        capture_output=True, text=True,
    ).stdout
    cuerpo = json.loads(crudo)
    # K03 · la serie ya no es un array pelado sino un sobre {rows, coverage, data_gaps}.
    # Y se coge el ultimo cierre NO NULO: desde K02 la ultima barra puede venir
    # enmascarada, y un null aqui dejaria este check en NOMED por un motivo que no es
    # el suyo -aqui solo se necesita un precio plausible para construir peticiones-.
    barras = cuerpo["rows"] if isinstance(cuerpo, dict) else cuerpo
    cierre = next(
        float(b["close"]) for b in reversed(barras) if b.get("close") is not None
    )
except Exception:
    cierre = None
if not cierre:
    print("NOMED /api/ohlcv no dio un cierre con el que construir low/high/level")
    raise SystemExit(0)

VALORES = {
    "symbol": "BTCUSDT_PERP.A",
    "lado": "largo", "horas": "8",  # /api/excursion (T53-B)
    "level": "%.2f" % cierre,
    "low": "%.2f" % (cierre * 0.98),
    "high": "%.2f" % (cierre * 1.02),
}

# Un parametro OPCIONAL que el manejador exige (k20_rellena.exigido: lo sigue hasta la funcion que lanza el 422 si
# falta; hoy desde y hasta de 10 de orderflow y 3 de libro, por orderflow_lectura.instante) va con un valor barato y
# fijo: los ultimos 15 minutos, en bordes de minuto (las velas empiezan en minutos UTC). Ventana corta: no carga 140.
# Si la ruta la rechaza (4xx), la hora en punto anterior: /api/orderflow/grandes-zona pide bordes de vela de 60 min, y
# una hora para todas pasaria el tope de /api/libro/fotos (2000 fotos; una cada 5 s por venue). Si las dos dan 4xx,
# LLAMADA. Un opcional exigido que no esta aqui ni en EXIGIDOS y que k20_rellena.rellenar no sabe formar: PARAM. Prueba:
# test_k20_barrido.py.
_minuto = datetime.now(UTC).replace(second=0, microsecond=0)
_hora = _minuto.replace(minute=0)
VENTANAS = [
    {"desde": (_minuto - timedelta(minutes=15)).isoformat(), "hasta": _minuto.isoformat()},
    {"desde": (_hora - timedelta(hours=1)).isoformat(), "hasta": _hora.isoformat()},
]

# Un opcional que su ruta exige A PROPOSITO, con su valor, y solo en esa ruta. En cualquier otra sigue siendo PARAM: un 422
# por un opcional que falta puede ser un error de la ruta, y poniendole el valor de otra K20 daba rc 0.
EXIGIDOS = {("/api/excursion", "pregunta"): "cumple"}  # son dos cuentas y no elige por quien llama (T53-C)

# El tiempo de cada ruta: ninguna sin limite. 20 s salvo las de esta tabla, cada una con su medida y su fecha.
LIMITE_S = "20"
LIMITES_S = {
    "/api/stream": "5",  # SSE: no termina nunca; con un limite corto curl da igual el codigo de la cabecera
    "/api/ai/context/bundle": "45",  # 19,9-20,0 s en 140 (auditoria de PR 25 R2, 2026-12-15): con 20 s, sin respuesta
}

import os
rutas_prod = set(os.environ["RUTAS_PROD"].split())
# Las dos asimetrias se cuentan por separado y NO significan lo mismo:
#   en el arbol y no en prod  -> trabajo sin desplegar. No es fallo de produccion.
#   en prod y no en el arbol  -> ESTO si se dice: hay una ruta viva que este barrido no
#                                sabe construir, o sea que K20 estaria pasando a verde
#                                sin haberla probado, que es justo lo que no vale.
sin_desplegar = sorted(set(spec["paths"]) - rutas_prod)
sin_barrer = sorted(rutas_prod - set(spec["paths"]))

rotos, sin_saber, desconocidos, total = [], [], [], 0
for ruta, metodos in sorted(spec["paths"].items()):
    if ruta not in rutas_prod:
        continue
    op = metodos.get("get")
    if op is None:
        continue
    query = {}
    con_ventana = False
    falta = False
    for p in op.get("parameters", []):
        nombre = p["name"]
        valor = VALORES.get(nombre)
        if not p.get("required"):
            if not k20_rellena.exigido(app, ruta, nombre):
                continue
            con_ventana |= nombre in VENTANAS[0]
            valor = VENTANAS[0].get(nombre) or EXIGIDOS.get((ruta, nombre)) or k20_rellena.rellenar(app, ruta, nombre, VALORES)
        elif nombre == "symbol":
            # el que la ruta acepta, de su declaracion y su validador (K20-rellena.py: simbolo); None si no se lee
            valor = k20_rellena.simbolo(app, ruta, nombre, p.get("schema") or {}, valor)
        elif valor is None:
            valor = k20_rellena.rellenar(app, ruta, nombre, VALORES)
        if valor is None:
            desconocidos.append("%s(%s)" % (ruta, nombre))
            falta = True
            break
        query[nombre] = valor
    if falta:
        continue
    for v in VENTANAS if con_ventana else [{}]:
        q = {**query, **{k: x for k, x in v.items() if k in query}}
        codigo = pedir(ruta + ("?" + urllib.parse.urlencode(q) if q else ""), LIMITES_S.get(ruta, LIMITE_S))
        if not codigo.startswith("4"):
            break
    total += 1
    if codigo.startswith("5"):
        rotos.append("%s=%s" % (ruta, codigo))
    elif codigo.startswith("4"):
        sin_saber.append("%s=%s" % (ruta, codigo))
    elif codigo == "000":
        sin_saber.append("%s=sin_respuesta" % ruta)

if desconocidos:
    print("PARAM %s" % " ".join(sorted(set(desconocidos))))
elif sin_barrer:
    print("CIEGO %s" % " ".join(sin_barrer))
elif rotos:
    print("ROTO %d/%d con 5xx: %s" % (len(rotos), total, " ".join(rotos)))
elif sin_saber:
    print("LLAMADA %s" % " ".join(sin_saber))
else:
    cola = ""
    if sin_desplegar:
        cola = "; %d sin desplegar, fuera del barrido a proposito: %s" % (
            len(sin_desplegar), " ".join(sin_desplegar))
    print("OK %d rutas de las %d que declara el release de 140, ninguna 5xx%s"
          % (total, len(rutas_prod), cola))
PY
)

case "$salida" in
  NOMED*)    echo "NO MEDIDO: ${salida#NOMED }"; exit 2 ;;
  PARAM*)    echo "el barrido no sabe rellenar un parametro obligatorio nuevo: ${salida#PARAM }"; exit 1 ;;
  ROTO*)     echo "${salida#ROTO }"; exit 1 ;;
  CIEGO*)    echo "el release de 140 sirve rutas que este barrido no sabe construir: ${salida#CIEGO }"; exit 1 ;;
  LLAMADA*)  echo "el barrido no supo llamar a: ${salida#LLAMADA }"; exit 1 ;;
  OK*)       echo "${salida#OK }"; echo "  verdad de campo: $VERDAD"; echo "  $NO_MIDE"; exit 0 ;;
  *)         echo "NO MEDIDO: barrido sin veredicto -> $(printf '%s' "$salida" | head -3)"; exit 2 ;;
esac

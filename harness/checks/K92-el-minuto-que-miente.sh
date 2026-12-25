#!/bin/bash
# K92  EL MINUTO QUE MIENTE QUE ESTA COMPLETO.
#
# EL HECHO, medido en 140. En `spot_trades_agg`:
#   minuto 17:17 -> covered_seconds = 45   correcto (60 - 15)
#   minuto 17:16 -> covered_seconds = 60   y el colector estuvo parado sus ultimos 5 s
#                                          -> deberia decir 55
#
# EL BUCKET AUSENTE YA SE ARREGLO. El que sigue roto es el **corto del lado de la PARADA**,
# y es el caso peor de los dos: un hueco que se ve es un hueco, pero **un minuto que miente
# que esta completo no lo ve nadie**. La fila existe, K37 la cuenta como presente, y las
# derivadas de ese minuto no saben que van cortas.
#
# ESTA EN LAS DOS TABLAS que declaran cobertura por segundo -las unicas dos del sistema-:
# `spot_trades_agg` y `futures_trades_agg`. La fila `combined` se construye con
# `MIN(covered_seconds)` (`app/scalp_collector.py:801-812`, `app/ws_collector.py:284`).
# **EL `MIN` ESTA BIEN ELEGIDO** -el combinado no puede estar mejor cubierto que su peor
# pata- y solo HEREDA el defecto. **No se arregla ahi**: tocar el agregador taparia el
# sintoma dejando las patas mintiendo.
#
# EL ELEGIBLE SALE DE UN INSTRUMENTO EXTERNO, Y ESO ES LO QUE HACE HONESTO A ESTE CHECK.
# Las paradas se leen del JOURNAL, no de la propia tabla. Preguntarle a `spot_trades_agg`
# cuando se paro el colector seria preguntarle al sospechoso: si la tabla se equivoca al
# escribir la cobertura, no hay razon para creerle el resto. Es la regla que costo tres
# rondas asentar en este arnes.
#
# EL CRITERIO ESTUVO MAL APUNTADO HASTA EL 2026-09-05, y lo cazo su propio control.
# La primera version miraba «el minuto de la parada y el SIGUIENTE», y el defecto esta en el
# minuto ANTERIOR: en el ejemplo de arriba el que miente es 17:16 -el que contiene el
# instante en que el colector se fue- y 17:17 sale bien porque ya nace corto. Mirando el
# siguiente, el check habria dado por sano justo el minuto roto.
#
# EL SUJETO ES LA VENTANA `Stopping -> Started`, no un instante. `Stopped` solo marca el
# final del apagado; entre `Stopping` y `Started` el colector NO estaba recogiendo, y esa
# ventana puede cruzar dos minutos -17:16:55 -> 17:17:14 son 5 s del uno y 14 s del otro-.
# Se exigen los DOS marcadores: un `Stopping` sin su `Started` es una ventana abierta y no
# se juzga.
#
# LA COMPARACION ES UNA DESIGUALDAD, NO UNA RESTA. Se exige
#     covered_seconds <= 60 - segundos_caidos_en_ese_minuto
# y no la igualdad. Un minuto puede declarar MENOS de lo que la parada explica por otras
# razones -el arranque del 2026-09-03 tardo en recibir su primer trade y dejo el minuto en
# `covered_seconds=1` con solo 19 s de ventana- y eso NO es este defecto. La resta exacta
# habria dado ROJO ahi y el ROJO habria sido falso. Solo miente el minuto que declara MAS
# cobertura de la que la ventana permite.
#
# EL CONTROL, EN LA MISMA CONSULTA: se traen tambien los minutos del entorno (+-3) que
# NINGUNA ventana toca. Al menos uno tiene que declarar 60. Si ninguno llega a 60, la tabla
# va corta por todas partes y el hallazgo no seria atribuible a la parada: eso es NOMED, no
# ROJO. Es huella positiva -probar que el instrumento SABE decir «completo»-, no basta con
# que la consulta no falle.
#
# ---------------------------------------------------------------------------------
# LO QUE SE ANIADIO EL 2026-09-06, Y POR QUE.
#
# ESTE CHECK SE IBA A PONER VERDE SOLO EL 09-11. Su rojo descansaba sobre UN minuto
# -2026-09-04T17:16- y la ventana son 7 dias: al salir ese minuto de la ventana, el check
# habria dicho verde sin que nadie arreglara nada. Un verde por caducidad.
#
# 22 NO ERA EL DENOMINADOR. Publicaba «22 minuto(s) tocados ... 21 correcto(s)», y un minuto
# TOCADO no es un minuto que PUEDA exhibir el defecto. Medido en 140 sobre 7 dias:
#     22 tocados = 19 el minuto del Stopping (ANTES) + 3 el del Started (DESPUES)
#   Los 3 DESPUES no pueden mentir por esta via: nacen cortos, el colector entra dentro de
#   ellos. Y de los 19 ANTES, solo puede mentir aquel cuyo minuto seguia ABIERTO al llegar el
#   SIGTERM y ya habia CERRADO cuando corrio el drenaje de apagado; si no, o no se escribe
#   fila, o la que se escribe es de un minuto entero y correcto.
#   La aproximacion externa de esa condicion es que EL APAGADO CRUCE EL BORDE DEL MINUTO:
#   minuto(Stopping) != minuto(Started). Medido: **3 de las 21 ventanas cruzan**, y de esas
#   3 solo una escribio fila para el minuto sospechoso -y MINTIO-. Las otras dos no
#   escribieron nada.
#   O sea: 1 de 22 = 4.5 % era una tasa sobre la poblacion equivocada. Sobre la que puede
#   exhibirlo es 1 de 3 = 33 %, y sobre la que ademas escribio fila, 1 de 1. El defecto NO
#   es intermitente: es DETERMINISTA. Lo intermitente es la OCASION.
#
# POR ESO EL SUJETO NO SE ESTRECHA Y EL CONTADOR SI. Se siguen juzgando los 22 minutos
# tocados -si uno miente, miente, venga de donde venga-. Lo que cambia es QUE CUENTA COMO
# PRUEBA DE QUE YA NO PASA: para eso solo valen las ocasiones que podian exhibirlo. Estrechar
# el sujeto seria el atajo barato; estrechar el contador hace el verde MAS dificil, no menos.
#
# LOS TRES ESTADOS, con los tres rc que hay y ni uno mas:
#   ROJO   VIVO · algun minuto miente dentro de la ventana.
#   VERDE  REMITIDO Y PROBADO · ninguno miente Y hubo >= K ocasiones que podian exhibirlo.
#   NOMED  SIN OCASION · CALLADO SIN PROBAR · ninguno miente pero las ocasiones son menos de K. Su PRIMERA linea empieza por
#          SIN OCASION (CER-2): se miro todo lo que habia, y el aviso de los checks que llevan noches sin medir no lo cuenta.
# K tiene un SUELO de 7 ocasiones, que es una constante del fichero y NO una variable de
# entorno: con menos de 7 ocasiones independientes no se distingue un arreglo de una racha.
# A una ocasion por semana medida, este check tarda semanas en poder firmar un verde. Es el
# precio correcto: el anterior lo firmaba en cinco dias sin haber medido nada.
#
# EL SEGUNDO DE LA PARADA, CON SU FRACCION (HAL1-R, 2026-12-23). Quien escribe redondea al segundo mas cercano
# (segundos_cubiertos, en app/ws_collector.py y app/scalp_collector.py) y este check leia el journal en segundos enteros:
# una parada en el 51,801 escribe 52, y aqui salia «permite<=51». En futures_trades_agg, 4 de 6 ocasiones eran ROJO sin
# que ninguna mintiera. Ahora el journal se pide con microsegundos y lo que se permite es esa misma cuenta, redondeo
# incluido; tests/test_hal1_k92b.py la compara con la del programa. Lo que no se sabe del instante cuenta a favor del
# acusado: los RETRASO s que tarda el colector en apuntar la parada y, si la marca viene sin fraccion, su segundo entero.
# Desde LR10-S los colectores cuentan por debajo, y aqui sobra hasta 1 s. Se deja: con la cuenta nueva saldrian ROJAS las filas
# de antes de su despliegue, bien escritas. Pasados DIAS dias de el, se puede apretar.
#
# Corre contra 140 por prodsql y por el journal. Sin ninguno de los dos, NOMED.
set -uo pipefail
B=/srv/coinanalyze/harness
_repo_pedido=${REPO:-}
[ -r "$B/env" ] && . "$B/env"
REPO=${_repo_pedido:-${REPO:-/srv/coinanalyze/repo}}
PRODSQL=${K92_PRODSQL:-$B/bin/prodsql}
PROD=${K92_PROD:-$B/bin/prod}
DIAS=${K92_DIAS:-7}
UNIT=${K92_UNIT:-coinalyze-ws.service}
TABLA=${K92_TABLA:-spot_trades_agg}

command -v python3 >/dev/null 2>&1 || { echo "NO MEDIDO: no hay python3"; exit 2; }
[ -x "$PRODSQL" ] || { echo "NO MEDIDO: no hay canal a la base ($PRODSQL)"; exit 2; }
[ -x "$PROD" ]    || { echo "NO MEDIDO: no hay canal al journal ($PROD)"; exit 2; }

# --- 0 · LAS COLUMNAS EXISTEN · comprobado contra el esquema ANTES de consultar ---------
# Es la regla que sale del `ts` de K90 y del `wyckoff_phase`: dos consultas escritas contra
# un esquema supuesto en dos paquetes seguidos. Aqui se comprueba primero, y con el mismo
# catalogo que usa el mapa -que desde F4 conoce tambien las columnas de ALTER, sin las
# cuales `covered_seconds` seria invisible-.
faltan=$(python3 - "$REPO" "$TABLA" <<'PY'
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path
repo, tabla = Path(sys.argv[1]), sys.argv[2]
try:
    m = SourceFileLoader("arq", str(repo / "harness/bin/arquitectura")).load_module()
    cols = set(m.lee_catalogo(repo)["tablas"].get(tabla, {}).get("columnas", []))
except Exception as e:
    print("ERRCAT", e); raise SystemExit
if not cols:
    print("SINTABLA"); raise SystemExit
print(" ".join(c for c in ("ts", "symbol", "exchange", "interval", "covered_seconds")
               if c not in cols))
PY
2>&1)
case "$faltan" in
  ERRCAT*)  echo "NO MEDIDO: no se pudo leer el catalogo: $(printf '%s' "$faltan" | cut -c1-100)"; exit 2 ;;
  SINTABLA) echo "NO MEDIDO: $TABLA no esta en sql/schema.sql"; exit 2 ;;
  "") ;;
  *) echo "NO MEDIDO: a $TABLA le faltan columnas en el esquema:$faltan"; exit 2 ;;
esac

# --- 1 · EL ELEGIBLE · las VENTANAS de parada, del JOURNAL ----------------------------
# Se piden los DOS marcadores. Se leen con -n acotado a proposito: un journalctl sin limite
# es la forma mas rapida de arruinar una sesion.
#
# EL `-n` NO PUEDE DECIDIR EL VEREDICTO. Es la TRAMPA 1 de K86 con otra ropa -alli era el corte
# de 8 KB de bin/_corta- y se arregla igual: **si el transporte pudo recortar, NOMED**. No es un
# cambio de criterio y no toca la poblacion elegible; es un guardia de transporte.
#
# MEDIDO EN 140 EL 2026-09-07, el mismo comando con tres topes distintos:
#   coinalyze-ws.service     -n 200  -> 200 lineas (MORDIO) · 17 ventanas · arco 6.1 d
#                            -n 2000 -> 236 lineas          · 21 ventanas · arco 6.9 d
#                            -n 20000-> 236 lineas          · 21 ventanas · arco 6.9 d
#   coinalyze-scalp.service  -n 2000 -> 2000 lineas (MORDIO)· 10 ventanas · arco 3.8 d
#                            -n 20000-> 3270 lineas         · 22 ventanas · arco 6.9 d
# O sea: con la unidad por defecto el tope no muerde y nunca ha mordido, pero con
# `K92_UNIT=coinalyze-scalp` el check medía sobre 3.8 dias **diciendo que median 7**, y sobre
# 10 ventanas de 22, sin decir ni una palabra. El control es el propio cuadro: dos `-n` que dan
# resultados distintos son la prueba de que el tope decide.
#
# EL CRITERIO ES `lineas_devueltas == TOPE`, y sale de ese cuadro: journalctl devuelve como
# mucho TOPE lineas, asi que devolver exactamente TOPE es la firma de que hay mas detras. Se
# piden las lineas SIN filtrar para poder contarlas -el grep de los marcadores deja 42 de 236 y
# desde ahi el tope es invisible-, y se cuentan en 140 con un awk que ademas ya filtra: una
# sola orden, ni una redireccion (bin/prod deniega '>').
TOPE_N=${K92_TOPE_N:-2000}
paradas=$("$PROD" "journalctl -u $UNIT --since '-$DIAS days' --utc -o short-iso-precise --no-hostname -n $TOPE_N | awk '{n++} /Stopping|Started|Main process exited/{print} END{printf \"K92TOTAL %d\\n\", n+0}'" 2>&1); rc=$?
if [ "$rc" != "0" ]; then
  echo "NO MEDIDO: no se pudo leer el journal (rc=$rc): $(printf '%s' "$paradas" | tail -1 | cut -c1-110)"
  exit 2
fi
n_lineas=$(printf '%s\n' "$paradas" | sed -n 's/^K92TOTAL //p' | head -1)
paradas=$(printf '%s\n' "$paradas" | grep -v '^K92TOTAL ')
[ -n "${n_lineas:-}" ] || { echo "NO MEDIDO: el journal no devolvio el recuento de lineas; sin el no se sabe si el tope mordio"; exit 2; }
if [ "$n_lineas" -ge "$TOPE_N" ]; then
  echo "NO MEDIDO: journalctl devolvio $n_lineas lineas con -n $TOPE_N, o sea que EL TOPE MORDIO"
  echo "  y hay paradas mas viejas que no se han visto. Un veredicto sobre una base recortada no"
  echo "  es un veredicto: es la trampa 1 de K86 con otra ropa. Sube K92_TOPE_N o baja K92_DIAS."
  exit 2
fi
# EMPAREJAR. Cada `Stopping` se casa con el PRIMER `Started` posterior. Un `Stopping` sin
# `Started` detras es una ventana que sigue abierta -el colector no ha vuelto- y no se
# juzga: sin final no hay segundos caidos que exigir. Un `Started` sin `Stopping` delante
# es el arranque de la maquina y tampoco abre ventana.
# UNA CAIDA NO ESCRIBE `Stopping` (CTL1): escribe `Main process exited`, y sin el la parada que nadie ordeno no entraba en la
# muestra. Detras de un `Stopping` esa misma linea es el final de la parada, y no abre otra.
ventanas=$(printf '%s\n' "$paradas" | python3 -c '
import re, sys
RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)\S*\s.*?(Stopping|Started|Main process exited)")
ini, out, abiertas, caida = None, [], 0, False
for l in sys.stdin:
    m = RE.match(l)
    if not m:
        continue
    t, que = m.group(1), m.group(2)
    if que == "Main process exited":
        if ini is None:
            ini, caida = t, True
    elif que == "Stopping":
        if ini is not None and not caida:
            abiertas += 1
        if ini is None or not caida:
            ini, caida = t, False
    elif ini is not None:
        out.append(f"{ini} {t}")
        ini, caida = None, False
if ini is not None:
    abiertas += 1
print(abiertas)
print("\n".join(out))
' 2>&1); rc=$?
if [ "$rc" != "0" ]; then
  echo "NO MEDIDO: no se pudieron emparejar los marcadores: $(printf '%s' "$ventanas" | tail -1 | cut -c1-110)"
  exit 2
fi
abiertas=$(printf '%s\n' "$ventanas" | head -1)
pares=$(printf '%s\n' "$ventanas" | tail -n +2 | grep -E '^[0-9]{4}' || true)
n_par=$(printf '%s\n' "$pares" | grep -c . || true)

# LAS VENTANAS QUE CRUZAN EL BORDE DEL MINUTO. Son las unicas que pueden hacer que el drenaje
# de apagado escriba un minuto que estaba abierto cuando llego el SIGTERM. Se calcula del
# JOURNAL, que es el instrumento externo: la tabla no opina sobre cuando se paro el colector.
cruzan=$(printf '%s\n' "$pares" | awk '{ if (substr($1,1,16) != substr($2,1,16)) print substr($1,1,16) }')
n_cruzan=$(printf '%s\n' "$cruzan" | grep -c . || true)

# LO QUE PUEDE DECLARAR CADA MINUTO TOCADO: la cuenta del colector -redondeo de Python incluido- con la parada lo mas tarde
# y el arranque lo mas pronto que admite la marca. RETRASO es lo que va de la linea «Stopping» de systemd al instante que
# apunta el proceso: medido en 140 en 19 paradas de los dos colectores, del 12-17 al 12-22, entre -23 y 60 ms (la linea del
# ultimo volcado sale a los 5 o 10 s justos de ese instante).
permisos=$(printf '%s\n' "$pares" | python3 -c '
import sys
from datetime import datetime, timezone
RETRASO = 0.1
def hora(x):
    return datetime.fromisoformat(x).replace(tzinfo=timezone.utc).timestamp()
permite = {}
for l in sys.stdin:
    if not l.strip():
        continue
    a, b = l.split()
    para, arranca = hora(a) + RETRASO + ("." not in a), hora(b)
    m = hora(a) // 60 * 60
    while m < arranca:
        parado = max(0.0, min(arranca, m + 60) - max(para, m))
        permite[m] = min(permite.get(m, 60), max(0, min(60, int(round(60 - parado)))))
        m += 60
for m, p in sorted(permite.items()):
    print(datetime.fromtimestamp(m, timezone.utc).strftime("%Y-%m-%dT%H:%M"), p)
' 2>&1); rc=$?
if [ "$rc" != "0" ]; then
  echo "NO MEDIDO: no se pudo calcular lo que permite cada parada: $(printf '%s' "$permisos" | tail -1 | cut -c1-110)"
  exit 2
fi

if [ "$n_par" -eq 0 ]; then
  # CERO VENTANAS NO ES CERO DEFECTOS: es que no hay con que medir. Sin ventana no hay
  # segundos caidos, y sin segundos caidos este check no tiene sujeto.
  echo "SIN OCASION: ninguna ventana Stopping->Started de $UNIT en $DIAS dias: sin sujeto que medir"
  exit 2
fi

# --- 2 · LOS MINUTOS TOCADOS Y SU ENTORNO, EN LA MISMA CONSULTA ------------------------
# Sujeto y control viajan en la misma consulta para que no se pueda mirar uno sin el otro:
# la columna `caido` los separa -mayor que cero es sujeto, cero es control-.
lista=$(printf '%s\n' "$pares" | sed "s/^/('/; s/ /'::timestamptz,'/; s/\$/'::timestamptz)/" | paste -sd, -)
SQL="
WITH v(t0, t1) AS (VALUES $lista),
cand AS (
  SELECT DISTINCT m AS min
  FROM v, generate_series(date_trunc('minute', v.t0) - interval '3 minutes',
                          date_trunc('minute', v.t1) + interval '3 minutes',
                          interval '1 minute') m
),
-- SEGUNDOS DE PARADA QUE CAEN DENTRO DE CADA MINUTO. Si dos ventanas tocasen el mismo
-- minuto se coge el MAXIMO y no la suma: es la eleccion CONSERVADORA -exige menos- y por
-- tanto no puede fabricar un ROJO falso, que es lo unico que no se puede permitir aqui.
-- EL CASE WHEN v.t0 IS NULL NO ES DECORACION. LEAST y GREATEST de PostgreSQL IGNORAN los
-- NULL en vez de propagarlos, asi que sin el CASE un minuto que NINGUNA ventana toca -y que
-- por tanto trae v.t0 y v.t1 a NULL por el LEFT JOIN- calculaba
-- LEAST(NULL, min + 1 min) - GREATEST(NULL, min) = 60 s caidos. Los minutos de control
-- salian como sujetos, el control se quedaba en cero y el check daba NOMED. Lo cazo el
-- propio brazo de control la primera vez que se corrio.
-- (Sin acentos graves: este SQL vive en una cadena entre comillas dobles y bash los
--  ejecutaria como sustitucion de orden. Tambien lo enseño correr el check.)
sol AS (
  SELECT c.min,
         COALESCE(MAX(CASE WHEN v.t0 IS NULL THEN 0 ELSE CEIL(GREATEST(0, EXTRACT(EPOCH FROM (
             LEAST(v.t1, c.min + interval '1 minute') - GREATEST(v.t0, c.min)))))::int END), 0) AS caido
  FROM cand c
  LEFT JOIN v ON v.t1 > c.min AND v.t0 < c.min + interval '1 minute'
  GROUP BY c.min
)
SELECT to_char(s.min,'YYYY-MM-DD\"T\"HH24:MI') AS minuto,
       s.caido                                 AS caido,
       COUNT(a.ts)                             AS filas,
       COALESCE(MAX(a.covered_seconds) FILTER (WHERE NOT p.probada), -1) AS cov,
       COUNT(*) FILTER (WHERE p.probada)       AS probadas
FROM sol s
LEFT JOIN $TABLA a ON a.ts = s.min AND a.interval='1min' AND a.exchange<>'combined'
-- CAP-4 · EL MINUTO REHECHO. El colector no lo oyo entero, pero otro proceso si, y la fila lleva su total: dice 60 y es
-- verdad. No se le cree por decirlo: orderflow tiene que cubrir los 60 s y sumar, lado a lado, lo mismo que la fila. A un 60
-- de una fila corta le falta el volumen de la parada, y ahi no cuadra.
LEFT JOIN LATERAL (
  SELECT s.caido > 0 AND a.covered_seconds = 60 AND EXISTS (
    SELECT 1 FROM orderflow_cobertura c JOIN orderflow_celda x ON x.symbol=c.symbol AND x.ts=c.ts AND x.venue=c.venue
     WHERE c.symbol = left(a.symbol, 3) AND c.ts = a.ts AND c.segundos = 60 AND c.definitivo
       AND c.venue = a.exchange || CASE WHEN '$TABLA' = 'spot_trades_agg' THEN '_spot' WHEN a.exchange = 'binance' THEN '_usdm' ELSE '_linear' END
    HAVING abs(sum(x.compra_usd)::float8 - a.buy_vol_usd) <= 1e-9 * greatest(a.buy_vol_usd, 1)
       AND abs(sum(x.venta_usd)::float8 - a.sell_vol_usd) <= 1e-9 * greatest(a.sell_vol_usd, 1)) AS probada) p ON true
GROUP BY 1,2 ORDER BY 1;
"
salida=$(TODO=1 "$PRODSQL" "$SQL" 2>&1); rc=$?
if [ "$rc" != "0" ] || printf '%s\n' "$salida" | grep -q 'ERROR:'; then
  echo "NO MEDIDO: la consulta fallo (rc=$rc): $(printf '%s\n' "$salida" | grep -m1 'ERROR:' | cut -c1-130)"
  exit 2
fi

filas=$(printf '%s\n' "$salida" | grep -cE '^[[:space:]]*[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}[[:space:]]*\|' || true)
if [ "$filas" -eq 0 ]; then
  echo "NO MEDIDO: la consulta no devolvio ninguna fila para las $n_par ventanas"
  echo "  primera linea: $(printf '%s\n' "$salida" | head -1 | cut -c1-100)"
  exit 2
fi

# --- 3 · EL VEREDICTO, Y SU CONTROL ----------------------------------------------------
mentirosos=''; rehechos=0; sujetos=0; sanos=0; control_60=0; control_n=0; detalle=''; ocasiones=0
while IFS='|' read -r min caido nf cov prob; do
  min=$(printf '%s' "$min" | tr -d ' ');   caido=$(printf '%s' "$caido" | tr -d ' ')
  nf=$(printf '%s' "$nf" | tr -d ' ');     cov=$(printf '%s' "$cov" | tr -d ' ')
  [ -n "$min" ] || continue
  # Si todas sus filas estan probadas (CAP-4) el minuto pudo mentir y no miente: cuenta como sano, y como ocasion si cruza.
  prob=$(printf '%s' "${prob:-0}" | tr -d ' ')
  rehechos=$((rehechos+prob))
  [ "${prob:-0}" -gt 0 ] && [ "$cov" = "-1" ] && cov=0
  # Sin fila no hay nada que juzgar: ese es el caso AUSENTE, que ya se arreglo, y aqui no
  # es el sujeto. Vale igual para el control.
  [ "${nf:-0}" -gt 0 ] && [ "${cov:--1}" -ge 0 ] || continue
  if [ "${caido:-0}" -eq 0 ]; then
    # CONTROL · minuto que ninguna ventana toca. Tiene que poder decir 60.
    control_n=$((control_n+1))
    [ "$cov" -eq 60 ] && control_60=$((control_60+1))
    continue
  fi
  sujetos=$((sujetos+1))
  # OCASION = minuto de una ventana que CRUZA el borde, que TIENE fila y al que se le permite menos de 60: una parada en
  # el 59,997 escribe 60 sin mentir. Es la unica poblacion que pudo exhibir el defecto y puede probar que ya no pasa.
  # No filtra el sujeto: el minuto se sigue juzgando igual, cruce o no cruce.
  permitido=$(printf '%s\n' "$permisos" | sed -n "s/^$min //p")
  case "$permitido" in ''|*[!0-9]*) echo "NO MEDIDO: el minuto $min sale tocado y ninguna parada del journal lo toca"; exit 2 ;; esac
  [ "$permitido" -lt 60 ] && printf '%s\n' "$cruzan" | grep -qx "$min" && ocasiones=$((ocasiones+1))
  if [ "$cov" -gt "$permitido" ]; then
    # UNA LINEA POR MINUTO, no separado por espacios: el detalle lleva espacios dentro y
    # contando por palabras salian 3 mentirosos donde hay 1.
    mentirosos="${mentirosos}${min} caido=${caido}s permite<=${permitido} dice=${cov}
"
  else
    sanos=$((sanos+1))
    detalle="$detalle ${min}(caido=${caido}s cov=${cov})"
  fi
done <<EOF
$(printf '%s\n' "$salida" | grep -E '^[[:space:]]*[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}[[:space:]]*\|')
EOF

if [ "$sujetos" -eq 0 ]; then
  echo "NO MEDIDO: ninguna de las $n_par ventanas toca un minuto CON fila: sin sujeto"
  exit 2
fi

# CONTROL · HUELLA POSITIVA. Si ningun minuto intacto llega a 60, la tabla va corta por
# todas partes y un minuto corto junto a una parada no seria atribuible a la parada.
if [ "$control_60" -eq 0 ]; then
  echo "NO MEDIDO: de $control_n minuto(s) que ninguna ventana toca, NINGUNO declara 60:"
  echo "  la tabla va corta por otra razon y el hallazgo no seria atribuible a la parada"
  exit 2
fi

# EL SUELO ES UNA CONSTANTE DEL FICHERO, no una variable de entorno: si fuera K92_SUELO
# seria el ajuste barato que este check existe para no tener. Ver la cabecera.
SUELO=7
# EL ARCO REALMENTE CUBIERTO, de la primera parada vista a la ultima. Decir «en 7 dias» cuando
# el journal solo alcanzo 3.8 es la mitad silenciosa del mismo defecto que el guardia de arriba.
arco_desde=$(printf '%s\n' "$pares" | head -1 | cut -c1-19)
arco_hasta=$(printf '%s\n' "$pares" | tail -1 | awk '{print $2}' | cut -c1-19)
# La primera linea es la unica que sale en la tabla de la noche: si no hay veredicto, dice por que.
if [ -z "$mentirosos" ] && [ "$ocasiones" -lt "$SUELO" ]; then
  echo "SIN OCASION: $ocasiones de las $SUELO paradas que hacen falta; ningun minuto miente en $TABLA"
fi
echo "transporte: $n_lineas lineas de journal con -n $TOPE_N (el tope NO mordio) · paradas vistas de $arco_desde a $arco_hasta"
echo "poblacion: $sujetos minuto(s) tocados por $n_par ventana(s) en $DIAS dias · de esas ventanas, $n_cruzan cruzan el borde del minuto · $ocasiones minuto(s) sospechoso(s) CON fila (las ocasiones que pueden exhibirlo)"

if [ -n "$mentirosos" ]; then
  n=$(printf '%s' "$mentirosos" | grep -c . || true)
  echo "ROJO (VIVO): $n minuto(s) de $TABLA declaran MAS cobertura de la que su ventana de parada permite:"
  printf '%s' "$mentirosos" | grep . | head -6 | sed 's/^/  /'
  echo "  $n de $ocasiones ocasion(es) que podian exhibirlo. Sobre los $sujetos minutos TOCADOS seria $n de $sujetos,"
  echo "  que es la tasa sobre la poblacion equivocada: un minuto tocado no es un minuto que pueda mentir."
  echo "  control: $control_60 de $control_n minutos intactos declaran 60, luego la tabla SABE decir completo"
  echo "  se arregla en quien escribe la pata, NO en el MIN del combinado"
  exit 1
fi

echo "  control: $control_60 de $control_n minutos intactos declaran 60"
[ "$rehechos" -eq 0 ] || echo "  $rehechos fila(s) de esos minutos dicen 60 y orderflow, que los oyo enteros, suma lo mismo: rehechas (CAP-4), cov=0 en el detalle"
echo " $detalle"
if [ "$ocasiones" -ge "$SUELO" ]; then
  echo "VERDE (REMITIDO Y PROBADO): ningun minuto miente, y hubo $ocasiones ocasion(es) que PODIAN exhibirlo (>= $SUELO)."
  echo "  ESTO NO DICE QUE NADIE LO ARREGLARA. Dice que la ocasion se dio bastantes veces y no aparecio."
  exit 0
fi
echo "CALLADO SIN PROBAR: ningun minuto miente, pero solo hubo $ocasiones ocasion(es) que podian exhibirlo y hacen falta $SUELO."
echo "  Los $sujetos minutos tocados NO son prueba: $((sujetos - ocasiones)) de ellos no podian exhibir el defecto ni existiendo."
echo "  NO es verde: un verde por falta de ocasion es un verde no ganado. NO es rojo: no se ha visto mentir a nadie."
exit 2

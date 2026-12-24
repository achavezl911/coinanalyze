#!/bin/bash
# K52  EL MINUTO DEL ARRANQUE SE ESCRIBE CORTO, Y PASA POR COMPLETO.
#
# El drenaje de 717eb61 quito el bucket AUSENTE. No quita el bucket CORTO, y el corto es
# peor porque no se ve: la fila existe, K37 la cuenta como presente, data_gap no la mira,
# y el CVD, el delta y la absorcion derivados de ese minuto no saben que van cortos.
#
# LA CIFRA QUE LO JUSTIFICA, medida por el operador y REPRODUCIDA por mi via distinta
# (prodsql contra 140, ventana 2026-08-26 00:00Z-24:00Z, bordes UTC explicitos):
#   minuto de arranque   mediana 0.221 de trade_count contra sus vecinos · 21 presentes
#   control, ultimo minuto ANTES de la isla   0.910 sobre 23 bordes
#   linea base, todos los minutos del dia     0.923 sobre 1328 minutos
#   spot BTC combined: 6102865 USD observados contra 24386088 esperados en esos 21
#   minutos. El operador midio 0.221 / 0.973 / 0.933 y 22689555 esperados: la diferencia
#   sale de como cada uno define los vecinos, no de la conclusion. El efecto es de UN
#   SOLO LADO, que es lo que lo separa de un artefacto del metodo.
# Y NO ES DEL COLECTOR RECIEN ARREGLADO: futures_trades_agg, con drenaje desde las
#   00:26Z del 08-26, da los mismos ratios en los mismos arranques. Es el coste de
#   reconectar y lo pagan los dos colectores.
#
# QUE EXIGE ESTE CHECK, y de que NO habla.
#   EXIGE que ningun bucket de 1 minuto cuyo intervalo solape una ventana de
#     indisponibilidad del colector -de "Stopping" a la primera escritura tras "Started",
#     leida del journal de 140- aparezca en la tabla como una fila INDISTINGUIBLE de una
#     completa. O no esta -y entonces lo cuenta K37- o lleva una marca legible POR LA API
#     sin conocer el journal. La marca es covered_seconds: segundos del minuto que el
#     colector estuvo escuchando; 60 es completo y NULL es legado.
#   TRES CAUSAS DE UN BUCKET CORTO, y la tercera no la sabiamos: el reinicio LIMPIO
#     (Stopping/Started), la CAIDA (Main process exited, sin Stopping ninguno) y LA BASE QUE
#     NO ACEPTA ESCRITURAS. La tercera la midio el operador: 2026-08-29T23:22Z tiene
#     covered_seconds=3 en BTC y ETH SIN ningun evento de la unidad a mas o menos un minuto,
#     en plena caida de Postgres. El colector estaba escuchando; lo que no habia era donde
#     escribir. VA DICHO AQUI PARA QUE NADIE LO LEA COMO UNA MARCA ROTA: un corto sin
#     reinicio no es necesariamente un fallo del marcador. Es historico y cae fuera de la
#     ventana de 6 h, asi que hoy no lo juzga nadie; el dia que vuelva a pasar dentro de la
#     ventana, este check lo llamara "CONTROL POSITIVO ROTO" y se equivocara de sujeto.
#   LA CUARTA CAUSA, y esta SI la explica el journal (MED-6 item 8): SE CAYO UN VENUE. El
#     colector sigue vivo, pero binance o bybit cortaron y el minuto se escribe corto con toda
#     la razon: 2026-12-19T04:24:54Z binance_disconnected (37 s) y 2026-12-22T06:35:06Z
#     bybit_disconnected (49 s) salieron como «CONTROL POSITIVO ROTO». Un corto que solapa la
#     caida de un venue esta explicado; uno SIN NINGUNA linea del journal sigue siendo ROJO.
#     La caida solo EXPLICA cortos: no exige que los haya ni abre ventanas de reinicio.
#   Y EL CORTE DE LUZ no deja parada ninguna: un Started sin parada tras un arranque de la
#     MAQUINA. Su ventana empieza en el ultimo bucket con dato y no en el borde de las 6 h,
#     que acuso a los 543 minutos sanos de antes del corte del 2026-12-21.
#   CONTROL POSITIVO, en el mismo check y obligatorio: un minuto SIN reinicio no puede
#     salir marcado. Un guardia que marca todo esta tan roto como el que no marca nada, y
#     ese brazo es el que nadie prueba.
#   NO habla de si el minuto corto debe escribirse o no. Si se decidiera NO escribirlo,
#     K37 SUBIRIA, y eso no seria una regresion: es la misma perdida hecha visible.
#     Queda dicho aqui con fecha, 2026-08-26, para que nadie lo lea como empeoramiento.
#   NOMED si el journal no cubre la ventana entera: la ventana de indisponibilidad es el
#     instrumento, y sin instrumento no hay cifra.
set -uo pipefail
B=/srv/coinanalyze/harness; . "$B/env"
UNIDAD=coinalyze-ws.service
TABLA=spot_trades_agg
HORAS=6

hay_columna=$("$B/bin/prodsql" "
  SELECT count(*) FROM information_schema.columns
  WHERE table_schema='public' AND table_name='$TABLA' AND column_name='covered_seconds'" 2>/dev/null | grep -E '^[0-9]+$' | head -1)
[ -n "$hay_columna" ] || { echo "NO MEDIDO: no se pudo consultar el esquema de $TABLA"; exit 2; }

JOURNAL=$(mktemp) || { echo "NO MEDIDO: no se pudo crear el fichero del journal"; exit 2; }
DATOS=$(mktemp) || { echo "NO MEDIDO: no se pudo crear el fichero de datos"; exit 2; }
trap 'rm -f "$JOURNAL" "$DATOS"' EXIT

# La ventana de indisponibilidad sale del journal, que es la unica fuente que sabe
# cuando el proceso NO estaba. Se piden las dos puntas y se emparejan en python.
# LA MARCA DE CANAL NO ES ADORNO. Un journal vacio y una lectura que fallo se veian IGUAL:
# ambos daban fichero vacio. Al dejar de ser fatal el vacio -que es lo que permite juzgar un
# dia tranquilo- esa ambiguedad se convertiria en FALLO ABIERTO: un canal roto se leeria como
# "no hubo reinicios" y el check aprobaria. Por eso el comando remoto emite una marca al
# final: sin marca, no hubo lectura. Es la leccion de K52b aplicada a su hermano.
# TODO=1 y SIN `-n 400`: aquel tope contaba lineas del log ANTES del grep, asi que en un dia
# ruidoso las caidas viejas de la ventana no se leian. Lo que acota es el grep.
# MAQUINA <ultima linea de un arranque de la maquina> <primera del siguiente>: es lo unico que
# deja un corte de luz, porque el servicio no llego a escribir su parada.
TODO=1 "$B/bin/prod" "journalctl -u $UNIDAD --since '$HORAS hours ago' --no-pager -o short-iso --utc 2>/dev/null | grep -E 'Stopping $UNIDAD|Stopped $UNIDAD|Started $UNIDAD|Main process exited|Failed with result|Scheduled restart job|(binance|bybit)_(connected|disconnected|consumer_failed)|operaciones_tiradas'
for b in 1 2 3; do
  echo MAQUINA \$(journalctl -b -\$b -n 1 --no-pager -o short-iso --utc 2>/dev/null | cut -c1-25) \$(journalctl -b -\$((b-1)) --no-pager -o short-iso --utc 2>/dev/null | head -1 | cut -c1-25)
done
echo __CANAL_OK__" 2>/dev/null > "$JOURNAL"
grep -q '^__CANAL_OK__$' "$JOURNAL" || {
  echo "NO MEDIDO: el canal del journal de 140 no contesto para $UNIDAD -no llego la marca de canal-. Esto NO es un dia sin reinicios: es una lectura que fallo, y confundirlas seria fallar ABIERTO"
  exit 2
}
# OTRO TESTIGO DEL CORTE (L76B-N2): la ultima muestra de derivados_vivo entre la ultima linea del journal y el arranque
# siguiente. La escribe otro proceso (coinalyze-derivados, una fila cada 5 s), no el que se juzga. Sin ella -no hay, o la
# consulta falla- queda la GRACIA de abajo.
grep '^MAQUINA ' "$JOURNAL" | while read -r _ murio volvio; do
  [[ "$murio|$volvio" =~ ^20[0-9:T-]{17}\+00:00\|20[0-9:T-]{17}\+00:00$ ]] || continue
  visto=$("$B/bin/prodsql" "
    SELECT to_char(max(recibido) AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SSZ') FROM derivados_vivo
    WHERE symbol='BTC' AND ts >= '$murio'::timestamptz - interval '1 minute' AND ts < '$volvio'::timestamptz" 2>/dev/null \
    < /dev/null | grep -xE '20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z' | head -1)
  [ -n "$visto" ] && echo "TESTIGO $murio $visto"
done > "$DATOS"
cat "$DATOS" >> "$JOURNAL"
EVENTOS=$(grep -cE "Stopping $UNIDAD|Started $UNIDAD|binance_connected" "$JOURNAL" 2>/dev/null || true)
[ -n "$EVENTOS" ] || EVENTOS=0

# CUANTO HACE DEL ULTIMO REINICIO. NO ensancha la ventana de JUICIO -- que sigue siendo
# $HORAS h y no se toca -- sino que da el dato para DECLARAR el silencio en la salida. Sin
# el, un brazo que lleva dos dias sin sujeto se lee igual que uno que lo tuvo hace una hora.
# MEDIDO: en 29.5 dias el sujeto solo existe el 44.2 % del tiempo, con 32 huecos de mas de
# 6 h y los mayores de casi 49 h. El silencio es la norma, no la excepcion, y tiene que verse.
# SE MIRA POR REINICIOS DE LA UNIDAD, NO POR EVENTOS, y por el mismo motivo que el veredicto
# de abajo: con EVENTOS estaban dentro las reconexiones de binance, asi que en reposo -- que
# es cuando este dato hace falta -- EVENTOS>0 y el silencio salia "desconocido" justo en el
# caso que hay que declarar. Medido el 2026-09-02: 0 reinicios y aun asi "ultimo hace
# desconocido". Y la busqueda de 30 dias tampoco puede mirar binance_connected: preguntamos
# cuando se reinicio la UNIDAD, no cuando reconecto el feed.
REINICIOS=$(grep -cE "Stopping $UNIDAD|Stopped $UNIDAD|Started $UNIDAD|Main process exited" "$JOURNAL" 2>/dev/null || true)
[ -n "$REINICIOS" ] || REINICIOS=0
SILENCIO="desconocido"
if [ "$REINICIOS" = "0" ]; then
  ULTIMO=$("$B/bin/prod" "journalctl -u $UNIDAD --since '30 days ago' --no-pager -o short-iso --utc 2>/dev/null | grep -E 'Started $UNIDAD' | tail -1 | cut -c1-19" 2>/dev/null | tr -d " \n")
  case "$ULTIMO" in
    20[0-9][0-9]-*T*)
      SILENCIO="$(python3 -c "
import sys
from datetime import datetime, UTC
t = datetime.fromisoformat('$ULTIMO' + '+00:00')
print('%.1f h' % ((datetime.now(UTC) - t).total_seconds() / 3600.0))
" 2>/dev/null || echo desconocido)" ;;
    *) SILENCIO="mas de 30 dias o ilegible" ;;
  esac
fi

# La marca puede no existir todavia: se pide solo si la columna esta, y si no se pide
# 'NULO', que es lo que el python interpreta como legado. Preguntar por una columna
# ausente haria fallar la consulta entera y el check saldria NO MEDIDO por el canal
# cuando en realidad el fallo es el que viene a cazar.
if [ "$hay_columna" = "0" ]; then MARCA="'NULO'"; else
# CAP-4 · el minuto rehecho con lo que oyo orderflow dice 60 aunque el colector se parara: PROBADO si los dos venues tienen ahi
# los 60 s y suman, lado a lado, lo mismo que la fila. Un 60 sin eso, en un minuto con parada, sigue siendo mentira.
MARCA="CASE WHEN covered_seconds = 60 AND EXISTS (
           SELECT 1 FROM orderflow_cobertura c LEFT JOIN orderflow_celda x ON x.symbol=c.symbol AND x.ts=c.ts AND x.venue=c.venue
            WHERE c.symbol = t.symbol AND c.ts = t.ts AND c.venue IN ('binance_spot','bybit_spot') AND c.segundos = 60 AND c.definitivo
           HAVING count(DISTINCT c.venue) = 2
              AND abs(sum(x.compra_usd)::float8 - t.buy_vol_usd) <= 1e-9 * greatest(t.buy_vol_usd, 1)
              AND abs(sum(x.venta_usd)::float8 - t.sell_vol_usd) <= 1e-9 * greatest(t.sell_vol_usd, 1)) THEN 'PROBADO'
         ELSE coalesce(covered_seconds::text,'NULO') END"; fi
TODO=1 "$B/bin/prodsql" "
  SELECT to_char(ts AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SSZ'), symbol,
         $MARCA, trade_count
  FROM $TABLA t
  WHERE exchange='combined' AND interval='1min'
    AND ts >= now() - interval '$HORAS hours' AND ts < date_trunc('minute', now()) - interval '4 minutes'
  ORDER BY ts" 2>/dev/null | grep -E '^20[0-9]{2}-' > "$DATOS"
[ -s "$DATOS" ] || { echo "NO MEDIDO: $TABLA no devolvio filas en las ultimas $HORAS h"; exit 2; }

python3 -c '
import sys
from datetime import datetime, timedelta, UTC

camino_journal, camino_datos, hay_columna, tabla = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
eventos, silencio = int(sys.argv[5] or 0), sys.argv[6]

def hora(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(UTC)

# --- las ventanas de indisponibilidad, emparejando Stopping con la primera escritura ---
paradas, arranques, cierres = [], [], []
venues = {"binance": [], "bybit": []}   # (instante, True si conecto) de cada uno
tiradas = set()                         # (moneda o «todas», minuto) que el colector dice cortos sin que haya corte
maquina = []                            # (ultima linea de un arranque de la maquina, primera del siguiente)
testigo = {}                            # ultima linea de un arranque de la maquina -> ultima muestra de otro colector
for linea in open(camino_journal):
    partes = linea.split()
    if len(partes) < 2:
        continue
    if partes[0] == "TESTIGO":
        testigo[hora(partes[1])] = hora(partes[2])
        continue
    if partes[0] == "MAQUINA":
        try:
            maquina.append((hora(partes[1]), hora(partes[2])))
        except (ValueError, IndexError):
            pass   # no hay tantos arranques guardados
        continue
    try:
        t = hora(partes[0])
    except ValueError:
        continue
    if "operaciones_tiradas" in linea:
        # LR10-S: minutos=[BTC 06:27 adelantada x3, todas 06:28 ilegible x1]. Solo trae la hora: el dia es el mas cercano.
        for trozo in linea.partition("minutos=[")[2].partition("]")[0].split(", "):
            de, hm = trozo.split()[:2]
            dicho = t.replace(hour=int(hm[:2]), minute=int(hm[3:]), second=0, microsecond=0)
            tiradas.add((de, min((dicho + timedelta(days=d) for d in (-1, 0, 1)), key=lambda x: abs(x - t))))
        continue
    for venue, sucesos in venues.items():
        if f"{venue}_connected" in linea:
            sucesos.append((t, True))
        elif f"{venue}_disconnected" in linea or f"{venue}_consumer_failed" in linea:
            sucesos.append((t, False))
    if ("Stopping" in linea or "Stopped" in linea or "Main process exited" in linea
            or "Failed with result" in linea or "Scheduled restart job" in linea):
        # UNA CAIDA NO ESCRIBE Stopping NI Stopped. systemd escribe "Main process exited,
        # code=exited, status=1/FAILURE", "Failed with result" y "Scheduled restart job".
        # Medido en 30 dias: 117 Stopping y 117 Stopped siempre en pareja a 5 s, 154 Started
        # y 35 CAIDAS. Mis "37 huerfanos" no eran paradas fuera de la ventana: eran caidas
        # DENTRO de ella que yo no sabia leer, y al emparejarlas con el borde me tragaba
        # minutos completos -jB: 4 buckets acusados que estaban bien-.
        principal = "Stopping" in linea or "Main process exited" in linea
        # "Stopped" TAMBIEN es una parada: un reinicio por Restart=on-failure lo escribe.
        # Medido en 30 dias: 117 Stopping y 117 Stopped, o sea que vienen en pareja, y por
        # eso se DEDUPLICAN mas abajo -si no, un reinicio normal daria DOS paradas y
        # fabricaria una ventana fantasma-.
        paradas.append((t, principal))
    elif "Started" in linea:
        # SUJETO DEL EMPAREJAMIENTO = Started DE LA UNIDAD. binance_connected NO entra aqui:
        # es una reconexion de websocket, no un reinicio, y mi propio c8dbcbb ya lo decia en
        # :148 antes de que yo lo incumpliera en el cambio siguiente. Metiendolo, dos
        # reconexiones en reposo se volvian "arranques huerfanos", se emparejaban con el
        # borde de los datos y fabricaban una ventana fantasma de 4 h sobre un servicio que
        # no se habia movido desde el 09-01: 690 buckets acusados, ROJO FALSO.
        arranques.append(t)
    elif "binance_connected" in linea:
        # SI sirve para CERRAR una ventana que YA abrio una parada -es la primera escritura
        # real tras el reinicio, que es donde de verdad vuelve el dato- pero NUNCA para
        # abrirla. Cerrar no fabrica sujeto; abrir si.
        cierres.append(t)
# EL VEREDICTO PARTIDO. Antes, un journal sin eventos hacia INMEDIBLE el check entero, y
# eso es mas de la mitad del tiempo: medido sobre 29.5 dias, el sujeto del brazo del solape
# solo existe el 44.2 % del tiempo -- 394.6 h de 707 sin ningun reinicio en 6 h, con 32
# huecos por encima de la ventana y los mayores cerca de 49 h.
# Dejarlo en NOMED = el arnes sin medir el 55.8 % del tiempo. Ponerlo en VERDE = aprobar la
# nada el 55.8 % del tiempo. NINGUNA DE LAS DOS: el veredicto lo dan los brazos que SIEMPRE
# tienen sujeto -los nulos posteriores al corte y el control positivo sobre los minutos SIN
# reinicio- y el del solape DECLARA que hoy no se juzgo, con cuanto lleva sin sujeto.
# No se toca $HORAS. Un umbral que se ensancha hasta dejar de quejarse es indistinguible de
# aflojar el criterio, y ademas aqui no arreglaria nada: ninguna anchura FABRICA reinicios.
# SIN SUJETO SE DECIDE POR "NINGUNA PARADA", NO POR "NINGUN EVENTO". La particion anterior
# usaba eventos==0 y dejaba fuera el caso MAS COMUN en reposo: el grep de :58 tambien recoge
# binance_connected, y :122 lo mete en ARRANQUES. Dos reconexiones de websocket sin ningun
# reinicio dan eventos=2, paradas=0, arranques=2 -- el journal NO esta vacio, la rama de
# "dia tranquilo" no disparaba, y el elif de abajo tiraba un exit 2. Medido el 2026-09-02:
# el ultimo reinicio real fue 17 h antes, o sea reposo puro, y el check salia NO MEDIDO
# diciendo "2 eventos pero ninguna pareja (0/2)". Una reconexion de feed NO es un reinicio
# de unidad: sin parada no hay nada que solapar, y eso es no tener sujeto, no un fallo.
#
# LO QUE SIGUE SIENDO NO MEDIDO, y por eso no basta con "ninguna pareja": una parada SIN
# arranque posterior es una VENTANA ABIERTA -el servicio se fue y no ha vuelto dentro de la
# ventana-. Declarar eso VERDE esconderia un servicio caido, que es justo lo contrario de
# lo que este check existe para ver.
# DEDUPLICACION: Stopping y Stopped del MISMO reinicio llegan con segundos de diferencia.
# DEDUP POR IDENTIDAD, NO POR TIEMPO. Stopped acompana a SU Stopping a 5 s, y
# "Failed with result"/"Scheduled restart" acompanan a SU "Main process exited". Fundir por
# ventana de 120 s juntaba DOS REINICIOS REALES separados 108 s -paso dos veces en 30 dias,
# 08-11T23:27:05->23:28:53 y 08-26T00:26:28->00:28:16- y hacia desaparecer la ventana del
# segundo: sus buckets marcados quedaban "sin reinicio que los explique". Falso ROJO.
# AGRUPACION A 30 s, y el numero sale de dos medidas, no de un gusto:
#   · Stopped acompana a SU Stopping a 5 s -117 y 117 en 30 dias, siempre en pareja-, y las
#     tres frases de una caida caen en segundos. EL ORDEN REAL, y lo digo porque yo lo
#     conte mal: dentro de UNA caida es "Main process exited" -> "Failed with result" ->
#     "Scheduled restart job" -> "Started". Yo publique que "Scheduled" iba ANTES que
#     "exited" y era falso: estaba cruzando el "Scheduled" de la caida N con el "exited" de
#     la N+1 de un BUCLE de reinicio a 5 s. Medido en el racimo del 2026-08-29T21:16:15Z:
#     15 exited, 15 Failed, 20 Scheduled, 20 Started, 20 exited, 20 Failed, 25 Scheduled...
#     QUE NADIE VUELVA A INTENTAR DEDUPLICAR POR TIPO creyendo que el orden es otro.
#   · Y los dos reinicios REALES mas juntos de 30 dias distan 108 s: 08-11T23:27:05 ->
#     23:28:53 y 08-26T00:26:28 -> 00:28:16.
# Con 120 s yo fundia esos dos reinicios en uno y la ventana del segundo desaparecia: sus
# buckets marcados quedaban "sin reinicio que los explique", falso ROJO (jA). Con 30 s la
# pareja y el racimo de la caida se agrupan y los dos reinicios siguen separados. Intente
# hacerlo por TIPO -principal contra secundario- y se rompio con el orden real del journal,
# donde "Scheduled restart job" llega ANTES que "Main process exited".
paradas = [t for t, _ in sorted(paradas, key=lambda x: x[0])]
todas_las_paradas = list(paradas)
_ded = []
for _t in paradas:
    if not _ded or (_t - _ded[-1]).total_seconds() > 30:
        _ded.append(_t)
paradas = _ded

# QUINTA FORMA · un Started SIN parada delante. Medido en 30 dias: 154 Started contra 117
# Stopping, o sea 37 arranques huerfanos. Su ventana esta ABIERTA HACIA ATRAS -el servicio
# se fue antes de que empezara la ventana de 6 h, o la parada cayo en el borde- y NO se
# puede tratar como "sin sujeto": los minutos anteriores a ese Started SI solaparon un
# reinicio, y dejarlos pasar al CONTROL POSITIVO hace que sus marcas parezcan puestas sin
# motivo. Inducido: con solo "Started", el control positivo gritaba "CONTROL POSITIVO ROTO:
# 2 buckets marcados sin reinicio que los explique" -- un ROJO FALSO sobre un reinicio real.
# DONDE EMPIEZA SU VENTANA (MED-6 item 8). Se emparejaba con el BORDE de las 6 h, y el corte
# de luz del 2026-12-21 -datos hasta las 10:02Z, Started a las 12:06Z- acuso a 543 minutos
# sanos de antes del corte. El servicio vivia mientras escribia: la ventana empieza donde
# acaba el ultimo bucket con dato anterior al Started -o donde EMPIEZA, si ese ya es corto-.
# PERO EL DATO NO PUEDE SER SU PROPIO TESTIGO: si algo hubiera escrito minutos de 60 s A
# TRAVES del corte, el «ultimo bucket con dato» llegaria hasta el Started y pasarian por
# buenos. El tope lo pone la maquina: murio como mucho GRACIA despues de la ultima linea que
# guardo su journal -journald vuelca cada 5 min (SyncIntervalSec) y se da uno mas entre
# linea y linea-, y desde ahi un bucket completo es mentira.
# UN CORTE DE MENOS DE GRACIA (L76B-N2) no lo veia ese tope: con la maquina muerta a las 10:02:11 y de vuelta a las
# 10:04:40, los minutos de 60 s de las 10:03 y las 10:04 pasaban por buenos. Dos topes mas, y vale el primero:
#   · la primera linea del arranque siguiente: de ahi al Started el servicio no corria, sin margen ninguno;
#   · un minuto despues de la ultima muestra de derivados_vivo, si es posterior a la ultima linea del journal: sale cada 5 s
#     y su escritura tiene un plazo de 10. Si es anterior, el que se paro fue ese colector y no dice nada de la maquina.
# LO QUE SIGUE SIN VERSE, y no se puede: sin esa muestra, los minutos entre la ultima linea guardada y el arranque
# siguiente cuando son menos de GRACIA. La maquina pudo estar viva cualquiera de ellos.
# «Sin parada delante» es sin parada DESDE EL Started ANTERIOR: un corte de luz tras un
# reinicio limpio de la misma ventana tambien es huerfano.
GRACIA, TRAS_TESTIGO = timedelta(minutes=6), timedelta(minutes=1)
filas = []
for linea in open(camino_datos):
    p = linea.rstrip("\n").split("|")
    if len(p) < 4:
        continue
    filas.append((hora(p[0]), p[1], p[2], int(p[3])))
if not filas:
    print(f"NO MEDIDO: no se pudieron leer filas de {tabla}"); sys.exit(2)
MINUTO = timedelta(minutes=1)
inicio_ventana, ultimo_ts = min(f[0] for f in filas), max(f[0] for f in filas)
arranques.sort()
huerfanos = []   # (Started anterior o None, Started sin parada entre los dos)
for i, a in enumerate(arranques):
    previo = arranques[i - 1] if i else None
    if not any((previo is None or p >= previo) and p < a for p in todas_las_paradas):
        huerfanos.append((previo, a))

ventanas = []
if not paradas and not huerfanos:
    juzga_solape = False
else:
    for parada in paradas:
        siguientes = [a for a in sorted(arranques + cierres) if a > parada]
        if siguientes:
            ventanas.append((parada, min(siguientes)))
    for previo, a in huerfanos:
        if inicio_ventana >= a or a > ultimo_ts + MINUTO:
            continue   # fuera de los datos: no hay bucket que juzgar
        desde = inicio_ventana
        antes = [f for f in filas if f[0] + MINUTO <= a]
        if antes:
            ultimo = max(f[0] for f in antes)
            corto = any(f[0] == ultimo and f[2] != "NULO" and int(f[2]) < 60 for f in antes)
            desde = ultimo if corto else ultimo + MINUTO
            muertes = [(m, vuelve) for m, vuelve in maquina if m < vuelve <= a and (previo is None or m >= previo)]
            if muertes:
                murio, vuelve = max(muertes)
                desde = min(desde, murio + GRACIA, vuelve)
                if testigo.get(murio, murio) > murio:
                    desde = min(desde, testigo[murio] + TRAS_TESTIGO)
            elif previo is not None or not corto:
                print(f"NO MEDIDO: el Started de {a.strftime("%H:%M:%SZ")} no tiene parada delante y el journal no dice cuando se apago la maquina: no se sabe que minutos estuvo fuera"); sys.exit(2)
        ventanas.append((desde, a))
    if not ventanas:
        print(f"NO MEDIDO: las {len(paradas)} paradas del journal no tienen arranque despues y los {len(huerfanos)} arranques huerfanos no caen dentro de los datos; la ventana esta cortada"); sys.exit(2)
    juzga_solape = True

# LAS CAIDAS DE CADA VENUE. Empiezan en su ultimo mensaje, no en la linea del log: el consumidor
# espera 60 s sin mensajes antes de cortar (wait_for(..., timeout=60), app/ws_collector.py), y
# acaban al volver el dato -con 1 s por el truncado del journal-. Una conexion sin su caida
# delante es una caida de antes de las 6 h: entre linea y linea caben 60 s de espera, 60 de
# reintento y 10 de apertura. Sin reconexion, la caida sigue abierta.
SIN_MENSAJES, ENTRE_LINEAS = timedelta(seconds=60), timedelta(seconds=130)
caidas = []
for sucesos in venues.values():
    abierta, primero = None, True
    for t, conecto in sorted(sucesos):
        if not conecto:
            abierta = abierta or t - SIN_MENSAJES
        else:
            if abierta is None and primero and not any(x <= t for x in arranques):
                abierta = t - ENTRE_LINEAS
            if abierta is not None:
                caidas.append((abierta, t + timedelta(seconds=1)))
            abierta = None
        primero = False
    if abierta is not None:
        caidas.append((abierta, datetime.max.replace(tzinfo=UTC)))

def en_caida(ts, segundos):
    # Un 59, y solo un 59, se explica 1 s mas alla de la vuelta: una moneda callada no dice 60 hasta entonces (CRUCE_S, app/escucha.py)
    desde = ts - timedelta(seconds=1 if segundos == 59 else 0)
    return any(ini < ts + MINUTO and fin > desde for ini, fin in caidas)

def solapa(ts):
    fin = ts + timedelta(minutes=1)
    return any(ini < fin and fin_v > ts for ini, fin_v in ventanas)

if hay_columna == "0":
    afectados = sorted({ts.strftime("%H:%M") for ts, _, _, _ in filas if solapa(ts)})
    print(f"{tabla} no tiene covered_seconds: {len(afectados)} minutos que solapan un reinicio estan guardados como filas indistinguibles de una completa -{afectados[:4]}- y {len(ventanas)} ventanas de indisponibilidad en el journal"); sys.exit(1)

# --- EL LEGADO SE SEPARA POR TIEMPO, NO POR NULIDAD -----------------------------------
# El operador lo cazo induciendolo: con "si es NULO, legado" ANTES de mirar el solape, un
# simbolo -o un venue, o un feed nuevo- que NUNCA escriba la marca pasa para siempre,
# porque su nulo se lee como legado. Cazaba la regresion TOTAL y la mentira, y no la
# PARCIAL. El discriminador tiene que ser el CORTE: el primer ts con marca. Antes de el,
# legado declarado; a partir de el, un nulo es un productor que dejo de marcar.
marcados_ts = [ts for ts, _s, cubierto, _n in filas if cubierto != "NULO"]
if not marcados_ts:
    print(f"NO MEDIDO: ninguna fila de la ventana lleva marca; el productor aun no la escribe"); sys.exit(2)
corte = min(marcados_ts)

sin_marcar, marcados, control_malo, control_bueno, legado, nulos_tarde = [], 0, [], 0, 0, []
por_venue = por_tiradas = rehechos = 0
for ts, simbolo, cubierto, _n in filas:
    if cubierto == "NULO":
        if ts >= corte:
            nulos_tarde.append(f"{ts.strftime("%H:%M")}/{simbolo}" + (" (solapa un reinicio)" if solapa(ts) else ""))
        else:
            legado += 1
        continue
    segundos = 60 if cubierto == "PROBADO" else int(cubierto)
    if solapa(ts):
        if cubierto == "PROBADO":
            rehechos += 1
        elif segundos >= 60:
            sin_marcar.append(f"{ts.strftime("%H:%M")}/{simbolo} dice {segundos}s")
        else:
            marcados += 1
    else:
        # --- CONTROL POSITIVO: sin reinicio ni caida de un venue no se marca ---
        if segundos < 60 and en_caida(ts, segundos):
            por_venue += 1
        elif segundos < 60 and {(simbolo, ts), ("todas", ts)} & tiradas:
            por_tiradas += 1
        elif segundos < 60:
            control_malo.append(f"{ts.strftime("%H:%M")}/{simbolo} marcado {segundos}s SIN reinicio")
        else:
            control_bueno += 1

if nulos_tarde:
    print(f"{len(nulos_tarde)} buckets POSTERIORES al corte {corte.strftime("%H:%MZ")} sin marca: alguien dejo de escribirla y su nulo se leeria como legado -> " + " · ".join(nulos_tarde[:3])); sys.exit(1)
if legado and not marcados and not control_bueno:
    print(f"NO MEDIDO: las {legado} filas de la ventana tienen covered_seconds NULO; la marca aun no la escribe el productor"); sys.exit(2)
if sin_marcar:
    print(f"{len(sin_marcar)} buckets que solapan un reinicio pasan por completos: " + " · ".join(sin_marcar[:3])); sys.exit(1)
if control_malo:
    print(f"CONTROL POSITIVO ROTO: {len(control_malo)} buckets marcados sin reinicio que los explique: " + " · ".join(control_malo[:3])); sys.exit(1)
if control_bueno == 0:
    print("NO MEDIDO: ningun minuto sin reinicio en la ventana; el control positivo no se pudo correr"); sys.exit(2)
if juzga_solape and marcados == 0 and rehechos == 0 and len(ventanas) > 0:
    ausentes = sum(1 for ini, fin in ventanas if not any(solapa(ts) for ts, _, _, _ in filas))
    print(f"{len(ventanas)} ventanas de indisponibilidad y NINGUN bucket marcado ni ausente en ellas: o la marca no se escribe o las ventanas no se emparejan"); sys.exit(1)

cola = (f"CONTROL POSITIVO: {control_bueno} minutos sin reinicio, ninguno marcado; y CERO nulos "
        f"posteriores al corte {corte.strftime("%H:%MZ")}, que es lo que separa el legado "
        f"-{legado} filas- de un productor que dejo de marcar")
if rehechos:
    cola += f"; {rehechos} buckets de un reinicio dicen 60 porque orderflow los oyo enteros y suman lo mismo"
if por_venue:
    cola += f"; {por_venue} buckets cortos por la caida de un venue, que el journal explica"
if por_tiradas:
    cola += f"; {por_tiradas} buckets cortos por OPERACIONES TIRADAS, sin corte: mira operaciones_tiradas en el journal"
if juzga_solape:
    print(f"{marcados} buckets que solapan un reinicio llevan marca legible y ninguno pasa por "
          f"completo, sobre {len(ventanas)} ventanas de indisponibilidad del journal; {cola}")
else:
    # NO se cuenta como aprobado: se dice que no se juzgo, y cuanto lleva sin poder juzgarse.
    print(f"BRAZO DEL SOLAPE SIN SUJETO Y DECLARADO: 0 reinicios de la unidad en la ventana "
          f"-ultimo hace {silencio}-, asi que hoy NO se juzga y NO se cuenta como aprobado. "
          f"Lo que SI se juzgo, con sujeto: {cola}")
' "$JOURNAL" "$DATOS" "$hay_columna" "$TABLA" "$EVENTOS" "$SILENCIO"
exit $?

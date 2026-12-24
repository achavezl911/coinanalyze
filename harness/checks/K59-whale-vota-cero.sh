#!/bin/bash
# K59  EL COMPONENTE DE MAS PESO DEL REGIMEN VOTA CERO DONDE NO HUBO MEDICION.
#
# compute_regime dice en su propio cuerpo "un componente ausente no vota cero, no vota" y
# renormaliza sobre lo medido. El componente whale pesa 30 de 100, el mayor de los cinco.
# Y para BTC vota SIEMPRE, y vota cero: whale_classification (metrics.py:66-70) devuelve
# 0.0 cuando la actividad no llega al umbral, no None, asi que optional_finite lo ve como
# un float finito, measured sale 100 en vez de 70 y el score queda en 0.7 EXACTO del que
# manda su propia regla. El esquema ya se abrio para poder decir no-lo-se
# -schema.sql:956-962 quita el NOT NULL citando "ausencia != cero"- y el productor nunca
# pasa por esa puerta.
#
# ES LA TERCERA VEZ DE LA MISMA FORMA. K58 era un 0 en la celda del walk-forward, K60 un 0
# en su titular, y este es un 0 en el numero de cabecera del producto. La diferencia es
# que este SE PINTA: /api/whale/delta lo pide el navegador 2946 veces contra 532 de
# nuestros curl.
#
# LO QUE NO DECIDE ESTE CHECK, y es de Alejandro: si 5 M USD EN UN SOLO TRADE es el umbral
# correcto para BTC (config.py, whale_threshold_usd; ws_collector.py:74 clasifica con >=).
# Bajarlo cambia lo que la palabra institucional afirma. Lo que NO es decision de producto
# es servir 0.0 donde no hubo medicion.
#
# EL ELEGIBLE SALE DE UNA FUENTE INDEPENDIENTE, que es la trampa 8 de la casa: NO se
# pregunta a metrics_snapshot si hubo actividad -eso seria juzgar al sujeto con su propia
# declaracion-, se mide en spot_trades_agg, que es donde el colector escribe los importes
# por bucket. Y con cotas SANAS, no aproximadas: inst_buy+inst_sell es no negativo, asi
# que la suma sobre el arco [inicio-24h, fin] ACOTA POR ARRIBA cualquier ventana de 24 h
# de las que ve un snapshot del arco, y la suma sobre la interseccion [fin-24h, inicio] la
# ACOTA POR ABAJO. Un simbolo cuyo umbral cae ENTRE las dos cotas no se juzga: se declara.
#
# LO QUE EXIGE
#   1 · EL PORTON. Si el productor no observo actividad por encima del umbral en NINGUNA
#       de las ventanas posibles -cota superior por debajo del umbral-, whale_intensity se
#       escribe NULL y no 0.0.
#   2 · CREDIBILIDAD, eslabon 6: el score guardado se REPLICA desde sus cinco entradas con
#       la funcion real del modulo. Sin esto el resto es una opinion sobre codigo leido.
#       La del interes abierto se MIDE en open_interest y no se lee de oi_chg_24h_pct (PAN-2): esa columna va en monedas y
#       el regimen 3 vota con el cambio en USD. La barra de ahora es la de la foto (oi, metrics_cutoff_at) y la de 24 h
#       antes sale de su corte, que no se guarda: el de 5 min de su hora o, en los primeros segundos, el anterior.
#   CONTROL POSITIVO, obligatorio: un simbolo que SI tiene operaciones grandes -SOL las
#       tiene a diario- tiene que SEGUIR votando: whale_intensity no nula, alguna
#       distinta de cero, y su score replicandose igual. Un arreglo que anule el
#       componente siempre no se distingue de haberlo borrado.
#   3 · LA CINTA CORTA NO VOTA (HAL-3). Un simbolo al que le falta de cierto mas del 2 % de los segundos de contado de
#       toda ventana del arco no tiene medicion: whale_intensity es NULL, y si trae un numero es ROJO.
#   4 · LA CINTA LA ROMPE EL PROGRAMA (HAL3-R). El corte de luz es la UNICA excusa de una cinta corta: el minuto en que no
#       hay fila de ninguna bolsa en ninguna moneda. Los demas segundos que faltan son nuestros o de una bolsa: minuto con
#       fila de alguna bolsa y sin combinada, combinada con sus segundos cortos o sin declarar, o moneda callada mientras
#       otra escribe. Mas de 1728 s de esos (el 2 % que tolera el programa) en UNA moneda es ROJO, vote o no vote: sin esto,
#       un colector que deja de certificar el minuto calla el voto y el check lo llamaba cinta corta -y con una sola
#       moneda rota, VERDE-. LO QUE NO VE: el colector parado entero deja lo mismo que un corte de luz; ese lo ve K37.
#   NOMED si no queda ningun simbolo juzgable en alguno de los dos brazos, y dice por que. Una falta probada manda
#   sobre el NOMED: el que un brazo no tenga con que probarse no tapa lo que otro ya probo.
#
# POR QUE SALIO ROJO LA NOCHE DEL 2026-12-23 CON EL PROGRAMA SANO (HAL-3). El control positivo exigia voto a todo simbolo
# con importes de sobra, sin mirar dos cosas que el programa si mira:
#   · los SEGUNDOS CUBIERTOS. metrics.py bloquea la pata de contado por debajo del 98 % de las 24 h, y entonces no hay
#     voto aunque sobren importes. El corte de luz del 12-22 (10:02Z-12:06Z, 126 min sin cinta) es el 8,75 %: hasta que
#     salio de la ventana ningun simbolo podia votar. Volvera con cualquier hueco de contado de mas de 28 min en 24 h.
#   · QUE FILAS suma. El programa lee solo la combinada de las dos bolsas; las cotas sumaban ademas la de cada bolsa, o
#     sea el DOBLE: con el mercado quieto, un simbolo con entre medio umbral y uno salia «garantizado» sin estarlo.
#
# DE QUE ARBOL: datos de 140 (prodsql, solo lectura). Codigo del repo de 143. El espejo no
# sirve: no tiene productor corriendo y sus filas se paran en el 2026-08-13.
set -uo pipefail
B=/srv/coinanalyze/harness
REPO=/srv/coinanalyze/repo

PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || { echo "NO MEDIDO: falta el venv del repo en $PY"; exit 2; }

# 30 min y no mas: un despliegue deja filas viejas en la ventana y el check las juzga con
# la vara nueva, asi que sale ROJO hasta que envejecen. Con 30 min eso dura media hora como
# mucho y siguen entrando ~35 snapshots por simbolo, que sobran. Un rojo falso largo es lo
# que ensena a ignorar el que si lo es.
VENTANA='30 minutes'

filas=$(TODO=1 "$B/bin/prodsql" "
SELECT m.symbol, m.ts,
       m.cvd_spot_imbalance_24h, m.cvd_fut_imbalance_24h,
       (SELECT string_agg(DISTINCT ((m.oi - a.oi_close) / NULLIF(a.oi_close, 0) * 100)::text, ' ')
        FROM (VALUES (interval '0'), (interval '5 minutes')) AS k(atras)
        CROSS JOIN LATERAL (SELECT date_bin('5 minutes', m.ts, 'epoch') - k.atras AS corte) c
        CROSS JOIN LATERAL (
          SELECT o.oi_close FROM open_interest o
          WHERE o.symbol = m.symbol AND o.interval = '5min'
            AND o.ts >= c.corte - interval '24 hours 10 minutes' AND o.ts < c.corte - interval '24 hours'
          ORDER BY o.ts DESC LIMIT 1) a
        WHERE c.corte > m.metrics_cutoff_at) AS oi_usd,
       m.fr_avg,
       m.long_liq_24h, m.short_liq_24h, m.whale_intensity, m.whale_label,
       m.regime_score, m.regime_label, m.regime_logic_version
FROM metrics_snapshot m
WHERE m.ts >= now() - interval '$VENTANA'
ORDER BY m.ts
" 2>&1)
rc=$?
[ $rc -eq 0 ] && [ -n "$filas" ] || {
  echo "NO MEDIDO: 140 no devolvio snapshots (rc=$rc). $(printf '%s' "$filas" | head -1)"; exit 2; }

# cota SUPERIOR: arco entero.  cota INFERIOR: interseccion de todas las ventanas de 24 h, hasta el corte del minuto.
# MARGEN: lo que un snapshot pudo no ver y la tabla de ahora si tiene -su ultimo minuto escrito tarde, o un corte tomado
# un minuto antes de publicar-. Se quita de la cota baja y se suma a los segundos que pudieron faltarle.
# Las filas, las que lee metrics.py: la combinada con sus dos bolsas. El segundo sin declarar no esta cubierto.
#   falta_arco   segundos sin cubrir en TODO el arco: a ninguna ventana le faltan mas (mas el MARGEN)
#   falta_comun  segundos sin cubrir en la interseccion: a ninguna ventana le faltan menos
#   repuestos    tramos de contado repuestos despues de empezar el arco: el snapshot de antes no los vio
#   descombinada, corta, callada   segundos del arco que faltan SIN corte de luz: minuto con bolsa y sin combinada, con la
#                combinada corta o sin declarar, y sin fila de esta moneda mientras otra escribe. Los ultimos MARGEN
#                minutos no entran: se pueden estar escribiendo.
# Las monedas salen de los snapshots y los minutos del reloj, no de las filas: la que no tiene ninguna tambien sale.
MARGEN='2 minutes'
cotas=$(TODO=1 "$B/bin/prodsql" "
WITH v AS (
  SELECT date_trunc('minute', now() - interval '$VENTANA') - interval '24 hours' - interval '$MARGEN' AS arco_ini,
         date_trunc('minute', now()) AS arco_fin,
         date_trunc('minute', now()) - interval '24 hours' AS comun_ini,
         date_trunc('minute', now() - interval '$VENTANA') - interval '$MARGEN' AS comun_fin,
         now() - interval '$VENTANA' - interval '$MARGEN' AS ini
), s AS (
  SELECT DISTINCT split_part(symbol, 'USDT', 1) AS symbol FROM metrics_snapshot WHERE ts >= now() - interval '$VENTANA'
), f AS (
  SELECT a.symbol, a.ts,
         max(a.inst_buy_usd + a.inst_sell_usd) FILTER (WHERE a.exchange = 'combined' AND a.venue_count = 2) AS inst,
         max(LEAST(COALESCE(a.covered_seconds, 0), 60)) FILTER (WHERE a.exchange = 'combined' AND a.venue_count = 2) AS cubiertos
  FROM spot_trades_agg a JOIN s USING (symbol), v
  WHERE a.interval = '1min' AND a.ts >= v.arco_ini AND a.ts < v.arco_fin
  GROUP BY a.symbol, a.ts
), m AS (
  SELECT s.symbol, f.inst, 60 - COALESCE(f.cubiertos, 0) AS faltan, g.ts >= v.comun_ini AND g.ts < v.comun_fin AS comun,
         CASE WHEN g.ts >= v.arco_fin - interval '$MARGEN' THEN 'reciente' WHEN f.cubiertos IS NOT NULL THEN 'corta'
              WHEN f.ts IS NOT NULL THEN 'descombinada' WHEN g.ts IN (SELECT ts FROM f) THEN 'callada' ELSE 'corte' END AS por
  FROM v CROSS JOIN s CROSS JOIN generate_series(v.arco_ini, v.arco_fin - interval '1 minute', interval '1 minute') AS g(ts)
  LEFT JOIN f ON f.symbol = s.symbol AND f.ts = g.ts
)
SELECT m.symbol, coalesce(sum(m.inst), 0), coalesce(sum(m.inst) FILTER (WHERE m.comun), 0),
       sum(m.faltan), coalesce(sum(m.faltan) FILTER (WHERE m.comun), 0),
       (SELECT count(*) FROM data_gap g, v WHERE g.feed = 'spot_trades' AND g.symbol = m.symbol
           AND g.recovered_at >= v.ini AND g.start_ts < v.arco_fin AND g.end_ts > v.arco_ini),
       coalesce(sum(m.faltan) FILTER (WHERE m.por = 'descombinada'), 0), coalesce(sum(m.faltan) FILTER (WHERE m.por = 'corta'), 0),
       coalesce(sum(m.faltan) FILTER (WHERE m.por = 'callada'), 0)
FROM m
GROUP BY m.symbol
" 2>&1)
rc=$?
[ $rc -eq 0 ] || {
  echo "NO MEDIDO: 140 no devolvio las cotas de spot_trades_agg (rc=$rc). $(printf '%s' "$cotas" | head -1)"; exit 2; }
[ -n "$cotas" ] || { echo "NO MEDIDO: spot_trades_agg no devolvio importes"; exit 2; }

printf '%s\n===COTAS===\n%s\n' "$filas" "$cotas" \
  | PYTHONPATH="$REPO" "$PY" -c '
import sys

sys.path.insert(0, "/srv/coinanalyze/repo")
from app.config import WHALE_THRESHOLD_MAP
from app.metrics import compute_regime

def num(s):
    return None if s in ("", "\\N") else float(s)

crudo = sys.stdin.read().split("===COTAS===")
if len(crudo) != 2:
    print("NO MEDIDO: no llegaron las dos consultas"); sys.exit(2)

cotas = {}
for l in crudo[1].splitlines():
    if not l.strip():
        continue
    p = l.split("|")
    if len(p) == 9:
        cotas[p[0]] = tuple(float(x) for x in p[1:])

# La vara de metrics.py (COBERTURA_MINIMA), escrita aqui a proposito y no importada: si alguien la sube alli y con eso
# calla el voto, este check tiene que verlo. tests/test_hal3_k59_cobertura.py cae si dejan de ser la misma.
COBERTURA_MINIMA = 0.98
DIA = 86400
TOLERA = DIA - COBERTURA_MINIMA * DIA  # segundos que le pueden faltar a una ventana medida: 1728
MARGEN = 120                           # el de la consulta
SIN_CINTA = (0.0, 0.0, DIA, DIA, 0, 0, 0, 0)  # la moneda no vino en las cotas: falta todo, y eso no es un importe de cero

CAMPOS = ("cvd_spot_imbalance_24h", "cvd_fut_imbalance_24h", "oi_usd", "fr_avg",
          "long_liq_24h", "short_liq_24h", "whale_intensity")
filas = []
for l in crudo[0].splitlines():
    if not l.strip():
        continue
    p = l.split("|")
    if len(p) != 13:
        continue
    fila = {"symbol": p[0], "ts": p[1]}
    for i, campo in enumerate(CAMPOS):
        fila[campo] = [float(x) for x in p[2 + i].split()] if campo == "oi_usd" else num(p[2 + i])
    fila["whale_label"] = p[9] or None
    fila["regime_score"] = num(p[10])
    fila["regime_label"] = p[11] or None
    filas.append(fila)

if not filas:
    print("NO MEDIDO: cero snapshots en la ventana"); sys.exit(2)

# base del simbolo: metrics_snapshot usa BTCUSDT_PERP.A y spot_trades_agg usa BTC
def base(simbolo):
    return simbolo.split("USDT")[0]

fallos = []
sin_actividad, con_actividad, a_caballo, cinta_corta = [], [], [], []
for simbolo in sorted({f["symbol"] for f in filas}):
    b = base(simbolo)
    umbral = WHALE_THRESHOLD_MAP.get(b)
    if umbral is None:
        a_caballo.append("%s (sin umbral)" % simbolo); continue
    alta, baja, falta_arco, falta_comun, repuestos, *rotos = cotas.get(b, SIN_CINTA)
    # --- 4 · LA CINTA LA ROMPE EL PROGRAMA: no hay voto que mirar, la falta es la cinta ---
    if sum(rotos) > TOLERA:
        fallos.append("LA CINTA DE CONTADO DE %s LA ROMPE EL PROGRAMA O UNA BOLSA, NO UN CORTE: %.0f s sin cubrir (tope %.0f) en "
                      "minutos en que si se escribia: %.0f sin la combinada, %.0f con sus segundos cortos o sin declarar, "
                      "%.0f sin fila suya mientras otra moneda escribia. Con la cinta asi el voto se calla, y no por la luz"
                      % (simbolo, sum(rotos), TOLERA, *rotos))
    if falta_comun > TOLERA:
        cinta_corta.append((simbolo, falta_comun))
    elif alta < umbral:
        sin_actividad.append((simbolo, b, alta, umbral))
    elif baja < umbral:
        a_caballo.append("%s (cotas %.0f..%.0f alrededor de %.0f)" % (simbolo, baja, alta, umbral))
    elif falta_arco + MARGEN > TOLERA:
        a_caballo.append("%s (le faltan de %.0f a %.0f s de contado segun la ventana, y el voto pide no pasar de %.0f)"
                         % (simbolo, falta_comun, falta_arco + MARGEN, TOLERA))
    elif repuestos:
        a_caballo.append("%s (%d tramo(s) de contado repuestos dentro del arco)" % (simbolo, repuestos))
    else:
        con_actividad.append((simbolo, b, baja, umbral))

# --- 1 · EL PORTON ------------------------------------------------------------------
for simbolo, b, alta, umbral in sin_actividad:
    suyas = [f for f in filas if f["symbol"] == simbolo]
    ceros = [f for f in suyas if f["whale_intensity"] is not None]
    if ceros:
        exactos = sum(1 for f in ceros if f["whale_intensity"] == 0.0)
        fallos.append("%s: %d de %d snapshots traen whale_intensity NO nula (%d de ellos "
                      "0.0 exacto) y spot_trades_agg da %.0f USD inst sobre el arco "
                      "entero, por debajo del umbral de %.0f. Es un cero servido donde no "
                      "hubo medicion" % (simbolo, len(ceros), len(suyas), exactos, alta, umbral))

# --- 3 · LA CINTA CORTA NO VOTA ------------------------------------------------------
for simbolo, falta in cinta_corta:
    suyas = [f for f in filas if f["symbol"] == simbolo]
    votan = [f for f in suyas if f["whale_intensity"] is not None]
    if votan:
        fallos.append("%s: %d de %d snapshots traen whale_intensity con %.0f s de contado sin cubrir en toda ventana de "
                      "24 h, y por encima de %.0f no hay medicion: es un voto sobre una cinta a medias"
                      % (simbolo, len(votan), len(suyas), falta, TOLERA))

# --- CONTROL POSITIVO: el que SI tiene actividad tiene que seguir votando -------------
for simbolo, b, baja, umbral in con_actividad:
    suyas = [f for f in filas if f["symbol"] == simbolo]
    nulas = [f for f in suyas if f["whale_intensity"] is None]
    if nulas:
        fallos.append("CONTROL POSITIVO ROTO: %s tiene %.0f USD inst garantizados en toda "
                      "ventana de 24 h (umbral %.0f) y aun asi %d de %d snapshots traen "
                      "whale_intensity nula" % (simbolo, baja, umbral, len(nulas), len(suyas)))
    elif not any(f["whale_intensity"] for f in suyas):
        fallos.append("CONTROL POSITIVO ROTO: %s tiene actividad garantizada y sus %d "
                      "snapshots traen whale_intensity 0.0 en TODOS: el componente esta "
                      "presente pero no vota nada" % (simbolo, len(suyas)))

# --- 2 · CREDIBILIDAD · el score se REPLICA desde sus cinco entradas ------------------
# HAY UNA PUERTA EXTERNA ANTES DE compute_regime y mi primer modelo no la tenia:
# metrics.py:588 devuelve (None, "Sin datos suficientes") sin renormalizar cuando falta
# una fuente de regimen o cuando las liquidaciones no estan MEDIDAS. Es deliberado -una
# perdida explicita no es una ausencia sana- y se nota en las entradas guardadas, porque
# cada fuente bloqueada deja su columna en NULL. Reproducirla es parte de replicar.
ENTRADAS_OBLIGATORIAS = ("cvd_spot_imbalance_24h", "cvd_fut_imbalance_24h",
                         "fr_avg", "long_liq_24h", "short_liq_24h")

def replicar(f):
    # el score con cada corte posible, y de ellos el mas cercano al guardado
    if any(f[c] is None for c in ENTRADAS_OBLIGATORIAS) or not f["oi_usd"]:
        return None, "Sin datos suficientes"
    posibles = [compute_regime({**f, "oi_chg_24h_pct": usd}) for usd in f["oi_usd"]]
    return min(posibles, key=lambda r: abs((r[0] or 0) - (f["regime_score"] or 0)))

descuadres = []
for f in filas:
    score, etiqueta = replicar(f)
    guardado = f["regime_score"]
    if score is None or guardado is None:
        if score is not None or guardado is not None:
            descuadres.append((f["symbol"], f["ts"], score, guardado))
    elif abs(score - guardado) > 0.011:
        descuadres.append((f["symbol"], f["ts"], score, guardado))
if descuadres:
    s, ts, r, g = descuadres[0]
    fallos.append("%d de %d scores NO se replican desde sus cinco entradas con la funcion "
                  "real; el primero es %s en %s: recalculo %s contra %s guardado. Mientras "
                  "esto no cuadre, el resto del check no se puede creer"
                  % (len(descuadres), len(filas), s, ts, r, g))

if fallos:
    print("ROJO: " + fallos[0])
    for x in fallos[1:]:
        print("      " + x)
    sys.exit(1)

# --- SIN CON QUE PROBARLO no es «el voto esta roto», y tampoco es verde ---------------
no_juzgados = ["%s (sin medicion: %.0f s de contado sin cubrir en 24 h, tope %.0f; su NULL es el que toca)"
               % (s, falta, TOLERA) for s, falta in cinta_corta] + a_caballo
if not sin_actividad:
    print("NO MEDIDO: ningun simbolo esta claramente SIN actividad por encima de su "
          "umbral, que es el caso que este check juzga. No juzgados: %s"
          % ("; ".join(no_juzgados) or "ninguno")); sys.exit(2)
if not con_actividad:
    print("NO MEDIDO: ningun simbolo esta claramente CON actividad y con su cinta entera, asi que no hay "
          "control positivo. No juzgados: %s" % ("; ".join(no_juzgados) or "ninguno")); sys.exit(2)

print("VERDE: %d snapshots, %d replicados desde sus cinco entradas. Sin actividad y por "
      "tanto SIN VOTO: %s. Con actividad y VOTANDO: %s.%s"
      % (len(filas), len(filas) - len(descuadres),
         ", ".join(s for s, _, _, _ in sin_actividad),
         ", ".join(s for s, _, _, _ in con_actividad),
         (" No juzgados: " + "; ".join(no_juzgados)) if no_juzgados else ""))
'
exit $?

#!/bin/bash
# K04  un hueco o se resuelve o queda escrito por que no.
#
# LA TRAMPA QUE ESTE CHECK TIENE QUE CERRAR, medida el 2026-08-25. La version
# anterior contaba SOLO status='unresolved'. El motor de recuperacion ya existe y
# funciona (app/data_gaps.py + scripts/recover_gaps.py), y exact_adapter_for
# (recover_gaps.py:87-100) devuelve None cuando no hay adaptador de identidad exacta,
# con lo que recover_gap marca el hueco 'unrecoverable'. Solo hay UN adaptador,
# CoinalyzeOhlcv1mAdapter. O sea que un simple
#     scripts/recover_gaps.py --limit 1000
# habria marcado los 265 huecos de long_short_ratio como irrecuperables, habria
# puesto este check en VERDE EN EL ACTO, no habria recuperado un solo dato y habria
# dejado la fuga diaria invisible. Nos lo habriamos hecho nosotros con una orden.
#
# La regla, y es la que sostiene la unidad: UNRECOVERABLE NO ES UN CAMINO A VERDE.
#
# Exigir solo "que tenga motivo escrito" NO BASTA, y esto esta medido, no supuesto:
# app/data_gaps.py:568 archiva con el motivo literal
#     "no exact historical source available"
# que pone resolved_at, cumple el CHECK del esquema y deja resolution_reason no
# nulo. Un check que solo mirase "hay motivo" habria pasado a VERDE con los 265
# huecos archivados y cero datos recuperados.
# Y ese motivo es una afirmacion sobre NOSOTROS -no tenemos adaptador-, no sobre el
# dato. No dice que el dato no exista: dice que no sabemos ir a buscarlo. Eso no
# resuelve nada, solo lo hace invisible.
#
# v3, 2026-08-25: SE DEJA DE JUZGAR LA CADENA Y SE VERIFICA LA PRUEBA.
#
# La v2 contaba como excusa el motivo que casara con una lista negra
# ("no exact historical source|no adapter|sin adaptador|unsupported"). Ese diseno
# tiene el defecto que su propio comentario admitia: una lista escrita a mano
# envejece sin avisar, y "not supported" o "adapter missing" no casaban. Ademas
# juzgaba la PROSA del archivado, que es lo mas facil de maquillar: basta escribir
# otro motivo para pasar.
#
# Ahora se exige EVIDENCIA RE-DERIVABLE. Cada fila archivada guarda en
# recovery_metadata como se comprobo, y el check rehace esa comprobacion desde la
# propia fila. Un archivado sin prueba, o con una prueba que no se sostiene, es un
# archivado en falso, se llame como se llame. Esto tapa la lista negra entera: el
# _mark_unrecoverable de app/data_gaps.py escribe recovery_metadata='{}', asi que
# se queda sin method y cae por "sin prueba" sin necesidad de mirar su texto.
#
# Metodos que este check sabe re-derivar, y que tiene que cumplir cada fila:
#   source_response_absence      la fuente CUBRIO el hueco y no lo mando.
#                                response_first_bucket < start_ts
#                                AND response_last_bucket >= end_ts
#                                AND window_returned_rows = 0
#                                AND response_returned_rows > 0
#   provider_horizon_exhausted   la fuente ya no sirve esa ventana, y no es que
#                                este caida: window_returned_rows = 0
#                                AND control_returned_rows > 0 (control reciente)
# Un method desconocido es "sin prueba" A PROPOSITO: el dia que alguien invente un
# tercer camino de archivado, este check lo para hasta que se le ensene a
# verificarlo. Es lo contrario de la lista negra, que dejaba pasar lo que no conocia.
#
# v5, 2026-08-31: EL TERCER CAMINO LLEGO, y llego por donde el header decia. Medido
# contra el proveedor el 2026-08-30 (hechos.tsv:969): las 3 filas de long_short_ratio del
# bloque 2026-08-28 07:45-19:05 piden 136 buckets de 5min y la fuente sirve 135, 135 y
# 127. Las tres vias existentes fallan y HACEN BIEN -- validate_recovery exige igualdad de
# conjuntos y las rechaza enteras; ausencia exige window_returned_rows=0 y aqui son 135;
# horizonte es falso de plano porque la ventana devuelve datos --. El agujero no es de
# metodo sino de GRANULARIDAD: una sola fila para un tramo que la fuente cubre a trozos.
#
#   partitioned_by_source_coverage  el hueco se partio por donde la MEDICION lo parte, y
#                                   cada trozo responde por si mismo en su propia fila.
#
# ESTA RAMA NO CREE NADA DE LO QUE LA FILA CUENTA SOBRE SI MISMA, y es lo que la
# distingue de un motivo con buena letra: se re-deriva contra la TABLA. Los hijos tienen
# que TESELAR la ventana del padre -- disjuntos, y la suma de lo que cubren DENTRO de
# ella igual a la del padre --. Hacen falta las dos: la suma sola admite un HUECO
# compensado por un SOLAPE, que es justo como se pierde un bucket sin que ningun conteo baje.
#
# huecos-r1, 2026-11-22 (H-01 + N2), DOS AFLOJES A PROPOSITO, y por que no pierden nada:
#   1. Un hijo puede seguir 'unresolved'. Antes no: el padre se quedaba abierto y TAPABA
#      tambien lo repuesto (140: 75 padres del apagon del 11-16, 13 de 13 velas de 1 h sin
#      precio). El hijo abierto bloquea SU tramo y lo cuenta la primera regla de este check
#      (sin resolver de mas de 24 h) en su propia fila: el padre no esconde nada.
#   2. Un hijo puede asomar por el borde del padre (cuenta lo que cubre dentro). Un padre
#      detectado despues de partir, con un borde que no es un corte, se quedaba abierto
#      para siempre.
# Y NO SE AFLOJA NADA AL COMPONER: un hijo recuperado paso validate_recovery entero sobre
# su propio tramo, un hijo archivado lo juzga ESTE MISMO check por sus otras ramas, y uno
# abierto lo cuenta la primera. El padre no hereda una excusa.
#
# EL CONJUNTO DE HIJOS SALE DE LA PROPIA FILA -- recovery_metadata->>
# 'partition_detection_source' --, nunca de una constante escrita aqui. TRES razones
# medidas, y la tercera la encontro el operador auditando esto:
#   1. data_gap tiene 172 filas duplicadas por dos detectores, asi que "lo contenido en la
#      ventana del padre" NO son los hijos, y probar la teselacion sobre ese conjunto
#      daria solapes ajenos.
#   2. una constante en el check envejece sin avisar, que es la enfermedad que este mismo
#      fichero le diagnostico a su propia v2.
#   3. EL PADRE CUMPLE SU PROPIO FILTRO DE CONTENCION -- start_ts >= g.start_ts AND
#      end_ts <= g.end_ts lo satisface el padre consigo mismo --, asi que si compartiera
#      detection_source con sus hijos SE CONTARIA A SI MISMO y la suma de medidas daria el
#      DOBLE de la ventana, con lo que la teselacion fallaria siempre. Hoy no pasa porque
#      el padre lleva historical_ingest_persisted_cadence_v2 y los hijos
#      source_coverage_partition_v1. LA EXCLUSION ES POR DISENO, NO POR SUERTE: quien
#      toque esta consulta y unifique los detection_source rompe el check sin tocarlo.
#
# EL ATAJO QUE SE RECHAZO, escrito para que no lo reinvente nadie: cerrar el padre como
# 'recovered'. El conteo 3 filtra por status='unrecoverable', asi que un padre
# 'recovered' NO se examina y habria pasado en VERDE sin prueba ninguna. 'unrecoverable'
# lo mete en el cubo vigilado, que es donde tiene que estar algo que no se recupero.
#
# v4, 2026-08-30: LA RAMA DE AUSENCIA NO RE-DERIVABA SU AFIRMACION CENTRAL, y el fallo
# es de esta misma jornada. El straddle prueba la mitad IZQUIERDA de la frase -- que la
# fuente cubrio el tramo -- y jamas la derecha, que es la que la frase de verdad afirma:
# que DENTRO no vino nada. Inducido sobre filas sinteticas con el predicado literal:
#     real de hoy (44-48 de 49 alrededor, 0 dentro) ......... aceptaba
#     metadata que DECLARA 12 filas dentro del hueco ........ aceptaba   <- falsa
#     CONTROL NEG: la respuesta no rodea el hueco ........... rechazaba
# Censo que lo remata: 492 filas de ausencia con CERO conteos, frente a 409 de horizonte
# con 409. La rama de horizonte si re-derivaba lo suyo; esta no.
#
# EL LEGADO SE DISCRIMINA POR TIEMPO, NUNCA POR NULIDAD. Las 484 filas viejas del motor
# vivo no llevan los conteos porque cuando se escribieron no existian, y exigirselos
# pondria K04 ROJO sobre 492 filas SANAS -- un rojo que no es un fallo, y un rojo falso
# repetido ensena a ignorar el que si lo es. El corte es min(resolved_at) de las filas
# que YA traen la clave: todo lo archivado antes de que el escritor supiera escribirla
# queda dispensado, y todo lo posterior tiene que traerla. Es una subconsulta SIN
# correlacion, asi que Postgres la evalua una sola vez. Si nadie la trae todavia, el
# coalesce a 'infinity' dispensa a todas: el dia que se escriba la primera, el corte se
# fija solo y ya no se mueve, porque un min sobre filas nuevas nunca baja.
#
# LO QUE ESTE CHECK SIGUE SIN EXIGIR, Y SE DICE EN VEZ DE DESCUBRIRSE DESPUES: no pide
# DENSIDAD en la ventana ancha. Una respuesta de dos buckets con cuatro horas de hueco
# en medio rodea el tramo y pasa. Es evidencia fina de "cubrio", pero es exactamente el
# mismo raser que usa el detector vivo, y ponerle un umbral aqui seria inventarme una
# cifra que nadie ha medido. Las 8 filas del 2026-08-30 se auditaron contra el proveedor
# y dan 48, 45, 48, 44 y 44 de 49 con cero dentro, o sea que hoy la densidad sobra; el
# dia que alguien archive con dos buckets, esto es lo que hay que volver a mirar.
#
# Se cuentan tres cosas y cualquiera lo pone ROJO:
#   1. huecos 'unresolved' de mas de 24 h, menos los que esperan al proveedor (v11: aparte, siempre dichos y con su tope)
#   2. huecos archivados SIN resolution_reason escrito
#   3. huecos archivados cuya prueba no se sostiene al re-derivarla
set -uo pipefail
B=${K04_HARNESS:-/srv/coinanalyze/harness}  # K04-control.bash le pone un prodsql contra su base

# Cada conteo se valida POR SEPARADO y aborta con 2 si no es un numero. Validarlos
# concatenados era un fallo de clasificacion: con "" + 0 + 0 la cadena "00" pasaba
# por numerica, el check salia ROJO con un mensaje sin cifra y solo daba NOMED si
# fallaban las TRES consultas. "No pude medir" no es "hay problema", y el diente de
# NOMED del gate de K15 depende justo de que esto salga con 2.
leer() {
  local etiqueta="$1" sql="$2" n
  n=$("$B/bin/prodsql" "$sql" 2>/dev/null | tr -d ' ' | grep -E '^[0-9]+$' | head -1)
  case "${n:-}" in
    ''|*[!0-9]*) echo "NO MEDIDO: la consulta '$etiqueta' no devolvio un numero" >&2; return 2 ;;
  esac
  printf '%s' "$n"
}

# EL DENOMINADOR, ANTES QUE LOS DEFECTOS. Anadido el 2026-09-07 porque K97 midio que este
# check salia VERDE con `data_gap` VACIA: los tres recuentos daban 0, `fallos` quedaba vacio y
# publicaba «0 sin resolver, 0 archivados mudos y 0 archivados sin prueba». La misma frase con
# 50 000 huecos bien resueltos que con la tabla a cero, y desde fuera no se distinguen.
# CERO DEFECTOS SOBRE CERO FILAS NO ES CERO DEFECTOS: es que no hubo nada que juzgar, y una
# `data_gap` vacia es justo lo que pasaria si el detector de huecos dejara de escribir, que es
# el fallo mas grave que puede tener este subsistema.
total=$(leer total "SELECT count(*) FROM data_gap") || exit 2
if [ "$total" -eq 0 ]; then
  echo "NO MEDIDO: data_gap no tiene ni una fila. Cero defectos sobre cero filas no es cero"
  echo "  defectos: o el detector de huecos dejo de escribir, o esta base no es la de produccion."
  exit 2
fi

# v6, 2026-10-17 (OF-1, campana 140): EL CUARTO CAMINO, y entra por donde la cabecera dice que tiene que
# entrar: ensenandole a este check a verificarlo. app/orderflow.py declara cada minuto en que su conexion no
# estuvo entregando los 60 s y NO lo rellena -un flujo de operaciones no se puede volver a pedir, y la decision
# OF-1 es no rellenar nunca-, asi que la fila nace 'unrecoverable' con method orderflow_sin_cobertura.
#
#   orderflow_sin_cobertura   la ventana esta alineada a minuto y NINGUN minuto de ella esta completo
#                             (segundos = 60) en orderflow_cobertura para ese venue y ese activo.
#
# Se re-deriva contra la TABLA, no contra lo que la fila dice de si misma: un archivado sobre un minuto que la
# cobertura tiene entero no se sostiene. La rama SOLO existe si la tabla existe: si no, la consulta entera no
# compilaria y K04 saldria NO MEDIDO en una base que aun no tiene OF-1; y una fila con ese metodo sin la tabla
# cae por el ELSE false, que es lo que tiene que pasar. LO QUE NO EXIGE, dicho: los minutos completos se podan a
# los ORDERFLOW_CELL_RETENTION_DAYS (120 dias; los incompletos no se podan), asi que pasado ese plazo la rama ya no
# puede desmentir un archivado falso.
#
# v9, 2026-12-22 (L76-A): EL SEPTIMO CAMINO, la cinta que no cupo. Un minuto con sus 60 s y sus celdas enteras que perdio
# operaciones de la cinta por CINTA_TOPE o GRANDES_TOPE no perdio cobertura: perdio cinta. Nace con su metodo:
#   orderflow_tope   evidence_type queue_full, la ventana alineada a minuto, el motivo con su cuenta de operaciones (mas de
#                    cero) y CADA minuto con 60 s y alguna operacion en orderflow_cobertura.
# Las filas de antes del 2026-12-22 dicen orderflow_sin_cobertura y no se reescriben: se conocen por su evidence_type y se
# les pide la misma prueba. En ellas un minuto corto tambien vale (una fila vieja juntaba los dos), porque eso es lo que
# su metodo afirma. Un queue_full sin cuenta solo lo salva lo de siempre: que ningun minuto este completo.
# UN MINUTO SIN FILA DE COBERTURA esta podado si es anterior al primer minuto completo que queda en la tabla (se poda por
# hora, de golpe). Entonces la unica prueba es la cuenta que el hueco guarda: se acepta y esas filas se cuentan APARTE en
# la salida, con cuantas son. Si el minuto NO es anterior a la poda, su fila no se escribio nunca y no se acepta. Y un
# queue_full sin cuenta con un minuto podado se rechaza: los de 0 s no se podan, asi que lo que falta tenia 60.
OF_RAMA=""
OF_TOPE="g.evidence_type = 'queue_full' AND g.feed = 'orderflow' AND g.feed_class = 'event_stream'
          AND g.detection_reason ~ '^orderflow: [1-9][0-9]* operaciones sin cinta o grande '
          AND date_trunc('minute', g.start_ts) = g.start_ts
          AND date_trunc('minute', g.end_ts) = g.end_ts"
OF_MINUTOS="generate_series(g.start_ts, g.end_ts - interval '1 minute', interval '1 minute') AS m(ts)
                             LEFT JOIN orderflow_cobertura c ON c.symbol = g.symbol AND c.venue = g.exchange AND c.ts = m.ts"
OF_PODADO="m.ts < (SELECT min(ts) FROM orderflow_cobertura WHERE segundos = 60)"
of_tabla=$(leer of_tabla "SELECT (to_regclass('orderflow_cobertura') IS NOT NULL)::int") || exit 2
if [ "$of_tabla" -eq 1 ]; then
  OF_RAMA="WHEN 'orderflow_sin_cobertura' THEN
              g.feed = 'orderflow' AND g.feed_class = 'event_stream'
          AND date_trunc('minute', g.start_ts) = g.start_ts
          AND date_trunc('minute', g.end_ts) = g.end_ts
          AND (   (    NOT EXISTS (SELECT 1 FROM orderflow_cobertura c
                                    WHERE c.venue = g.exchange AND c.symbol = g.symbol
                                      AND c.ts >= g.start_ts AND c.ts < g.end_ts AND c.segundos = 60)
                   AND (g.evidence_type <> 'queue_full'
                        OR NOT EXISTS (SELECT 1 FROM $OF_MINUTOS WHERE c.ts IS NULL)))
               OR (    $OF_TOPE
                   AND NOT EXISTS (SELECT 1 FROM $OF_MINUTOS
                                    WHERE NOT coalesce(CASE WHEN c.ts IS NULL THEN $OF_PODADO
                                                            ELSE c.segundos < 60 OR c.operaciones > 0 END, false))))
        WHEN 'orderflow_tope' THEN
              $OF_TOPE
          AND NOT EXISTS (SELECT 1 FROM $OF_MINUTOS
                           WHERE NOT coalesce(CASE WHEN c.ts IS NULL THEN $OF_PODADO
                                                   ELSE c.segundos = 60 AND c.operaciones > 0 END, false))"
fi
# v7, 2026-10-17 (OF-4a, campana 144): EL QUINTO CAMINO, igual que el cuarto. app/libro.py declara cada minuto en que
# un libro no fue VALIDO los 60 s (salto de numeracion, conexion caida, libro cruzado, arranque o parada) y no lo
# rellena: nace 'unrecoverable' con method libro_sin_cobertura.
#   libro_sin_cobertura   feed 'libro', la ventana alineada a minuto y NINGUN minuto de ella completo (segundos = 60)
#                         en libro_cobertura para ese venue y ese activo.
# Misma prueba contra la TABLA, misma guarda (sin libro_cobertura la rama no existe y la fila cae por el ELSE false) y
# el mismo limite dicho: pasada la retencion de las fotos, los minutos completos se podan y la rama ya no puede
# desmentir un archivado falso.
libro_tabla=$(leer libro_tabla "SELECT (to_regclass('libro_cobertura') IS NOT NULL)::int") || exit 2
if [ "$libro_tabla" -eq 1 ]; then
  OF_RAMA="$OF_RAMA
        WHEN 'libro_sin_cobertura' THEN
              g.feed = 'libro' AND g.feed_class = 'event_stream'
          AND date_trunc('minute', g.start_ts) = g.start_ts
          AND date_trunc('minute', g.end_ts) = g.end_ts
          AND NOT EXISTS (SELECT 1 FROM libro_cobertura c
                           WHERE c.venue = g.exchange AND c.symbol = g.symbol
                             AND c.ts >= g.start_ts AND c.ts < g.end_ts AND c.segundos = 60)"
fi
# v8, 2026-12-22 (L68-R): EL SEXTO CAMINO. app/derivados.py declara lo que no leyo de una serie (los perpetuos cada 5 s,
# los trimestrales cada minuto) y no lo rellena: nace 'unrecoverable' con method derivados_sin_muestra. Una parada de mas
# de 150 s deja una fila por contrato trimestral (13 el dia que se escribio esto) y hasta hoy caian por el ELSE false.
#   derivados_sin_muestra   feed 'derivados' y una serie de esa tabla (perpetuo a 5 s, trimestral a 1 min) que
#                             a) si es un trimestral, no habia vencido: el hueco acaba, como tarde, a las 08:00Z de su
#                                vencimiento, que sale de su nombre (_261225, -25DEC26, o Z26: ultimo viernes del mes);
#                             b) existe: derivados_vivo tiene alguna fila de ese contrato en ese venue;
#                             c) no tiene NINGUNA fila dentro del hueco. Dentro es por las dos horas de la fila (ts, la del
#                                exchange, y recibido): una parada empieza en la ts de la ultima fila, recibida algo despues.
# Las filas tiradas por cola llena acaban una cadencia despues de la ultima, y la siguiente puede llegar un poco antes:
# en queue_full esa ultima cadencia no cuenta como dentro.
# Misma guarda que las otras dos (sin la tabla, la rama no existe). LO QUE NO EXIGE, dicho: la tabla se poda a los
# DERIVADOS_RETENTION_DAYS dias; un hueco que empieza antes de su primera fila queda dispensado de b), y c) ya no lo puede
# desmentir. La primera fila se mira en BTC, que esta siempre: el indice es (symbol, ts, venue) y sin simbolo se
# recorreria la tabla entera. Y b) pide la ultima fila por orden, no un EXISTS: con el, Postgres recorria cada particion
# en la que el contrato no sale (medido con 3,1 M de filas y 700 huecos: casi cinco minutos, y prodsql corta a los 60 s).
deriv_tabla=$(leer deriv_tabla "SELECT (to_regclass('derivados_vivo') IS NOT NULL)::int") || exit 2
if [ "$deriv_tabla" -eq 1 ]; then
  OF_RAMA="$OF_RAMA
        WHEN 'derivados_sin_muestra' THEN
              g.feed = 'derivados' AND g.feed_class = 'event_stream'
          AND CASE g.market || ' ' || g.granularity
                WHEN 'perp 5s' THEN g.symbol IN ('BTC', 'ETH', 'SOL')
                WHEN 'trimestral 1min' THEN g.end_ts <= (
                  SELECT (coalesce(f.uno + f.dia - 1, f.fin - (extract(isodow FROM f.fin)::int + 2) % 7) + time '08:00')
                         AT TIME ZONE 'UTC'
                    FROM (SELECT m.uno, m.dia, (m.uno + interval '1 month')::date - 1 AS fin
                            FROM (SELECT make_date(2000 + coalesce(x[1], x[6], x[8])::int,
                                                   CASE WHEN coalesce(x[2], x[5], x[7]) IN ('03', 'MAR', 'H') THEN 3
                                                        WHEN coalesce(x[2], x[5], x[7]) IN ('06', 'JUN', 'M') THEN 6
                                                        WHEN coalesce(x[2], x[5], x[7]) IN ('09', 'SEP', 'U') THEN 9
                                                        ELSE 12 END, 1) AS uno,
                                         coalesce(x[3], x[4])::int AS dia
                                    FROM regexp_match(g.symbol, '^(?:BTC|ETH|SOL)[A-Z]*(?:_([0-9]{2})(03|06|09|12)([0-9]{2})|-([0-9]{2})(MAR|JUN|SEP|DEC)([0-9]{2})|([HMUZ])([0-9]{2}))$') AS x
                                 ) m) f)
              END
          AND (   g.start_ts < (SELECT min(ts) FROM derivados_vivo WHERE symbol = 'BTC')
               OR (SELECT c.ts FROM derivados_vivo c WHERE c.symbol = g.symbol AND c.venue = g.exchange
                    ORDER BY c.ts DESC LIMIT 1) IS NOT NULL)
          AND NOT EXISTS (SELECT 1 FROM derivados_vivo c
                           WHERE c.symbol = g.symbol AND c.venue = g.exchange
                             AND c.ts > g.start_ts AND c.ts < g.end_ts AND c.recibido > g.start_ts
                             AND c.recibido < g.end_ts - CASE WHEN g.evidence_type <> 'queue_full' THEN interval '0'
                                                              WHEN g.granularity = '1min' THEN interval '1 minute'
                                                              ELSE interval '5 seconds' END)"
fi

# v11, 2026-12-23 (L62-N3): LA ESPERA. Una fila nula del proveedor deja abierto su cubo de 5 min hasta que el proveedor lo de o
# hasta que scripts/recupera_huecos.py lo cierre: su horizonte (HORIZONTE: 200 h long_short_ratio, 192 h las demas) y la pasada
# diaria (PASADA_CADA), 24 h mas. Con eso K04 no podia volver a verde nunca, y un rojo fijo no avisa de nada. Esas filas van
# APARTE, dichas siempre, con la cuenta y la edad de cada serie. Vuelven al ROJO:
#   - la fila que pasa de su tope (224 h y 216 h): nadie la cerro cuando tocaba;
#   - la de mas de una hora: eso es una caida, no una fila nula;
#   - la serie ENTERA si espera mas de 48 cubos distintos, el 2 % de los 2.400 que caben en 200 h (medido en 140 en 16 noches:
#     SOL, 14 de mediana y 38 de maximo; BTC y ETH, 3): un proveedor que falla a ratos no se esconde aqui.
# v12, 2026-12-23 (HAL1-S): Y SOLO SI EL DATO FALTA. Un hueco con todos sus cubos ya en su tabla no espera a nadie: el dato llego y
# lo que fallo es nuestro cierre. ROJO. Que un cubo «esta» lo dice el criterio con que cierra scripts/recupera_huecos.py, que es
# FeedPlan._almacenado_en: hay fila de ese symbol, interval 5min y ts exacto en la tabla que su plan declara para ese feed y esa
# bolsa. Sin mirar nulos: las columnas de dato de las seis tablas son NOT NULL. De un hueco con parte de sus cubos se cuentan y se
# fechan solo los que faltan, y sigue aparte: reconcile_cadence_coverage no cierra una fila hasta tenerlos todos. Un feed y bolsa sin
# plan no se le piden a nadie: el CASE da NULL, no cuenta como espera, y es ROJO.
# Todo sale de UNA consulta: entre dos, una fila que se cierra cambiaria la resta.
# v13, 2026-12-23 (PROV-1): LO QUE NADIE RELLENA SI EL PROVEEDOR CALLA. scripts/recupera_huecos.py pone con lo que publica Binance las
# velas de 1 y 5 min y los largos y cortos, y con nuestra captura el interes abierto y el funding previsto de Binance (L62). El
# funding PAGADO y el interes abierto de BYBIT no: lo publicado no es la cifra del proveedor (docs/HALLAZGOS.tsv,
# caida-proveedor-funding y caida-proveedor-oi-bybit). Otra bolsa, tampoco. Si el rojo de abajo trae filas de esas dos series, lo dice:
# no las va a cerrar nadie mas que el proveedor. Solo es texto: ni el rc ni las cuentas cambian.
ESPERA_CUBOS=48
esta() { echo "EXISTS (SELECT 1 FROM $1 t WHERE t.symbol = e.symbol AND t.interval = '5min' AND t.ts = b)"; }
espera=$("$B/bin/prodsql" "WITH v AS (
    SELECT id, feed, feed_class, exchange, symbol, granularity, start_ts, end_ts FROM data_gap
     WHERE status='unresolved' AND start_ts < now()-interval '24 hours'),
  e AS (SELECT * FROM v WHERE feed_class='cadence' AND granularity='5min'
           AND feed IN ('ohlcv_5min', 'open_interest_5min', 'funding_rate', 'predicted_funding_rate', 'long_short_ratio')
           AND end_ts - start_ts <= interval '1 hour'
           AND end_ts > now() - CASE feed WHEN 'long_short_ratio' THEN interval '224 hours' ELSE interval '216 hours' END),
  s AS (SELECT feed, exchange, symbol, count(DISTINCT id) AS filas, count(DISTINCT b) AS cubos, min(b) AS primero
          FROM e, generate_series(start_ts, end_ts - interval '1 second', interval '5 minutes') b
         WHERE NOT CASE WHEN feed = 'ohlcv_5min' THEN $(esta ohlcv)
                        WHEN feed = 'long_short_ratio' THEN $(esta long_short_ratio)
                        WHEN feed = 'open_interest_5min' AND exchange = 'binance' THEN $(esta open_interest)
                        WHEN feed = 'open_interest_5min' AND exchange = 'bybit' THEN $(esta oi_bybit)
                        WHEN feed = 'funding_rate' AND exchange = 'binance' THEN $(esta funding_rate)
                        WHEN feed = 'predicted_funding_rate' AND exchange = 'binance' THEN $(esta predicted_funding_rate) END
         GROUP BY 1, 2, 3 HAVING count(DISTINCT b) <= $ESPERA_CUBOS)
  SELECT (SELECT count(*) FROM v) || '|' || coalesce(sum(filas), 0) || '|' || coalesce(string_agg(
           feed || ' ' || exchange || ' ' || symbol || ': ' || cubos || ' cubo(s), el mas viejo de '
             || floor(extract(epoch FROM now() - primero) / 3600) || ' h', '; ' ORDER BY cubos DESC, feed, exchange, symbol), '')
    FROM s" 2>/dev/null | grep -E '^[0-9]+[|][0-9]+[|]' | head -1)
[ -n "$espera" ] || { echo "NO MEDIDO: la consulta 'viejos' no devolvio sus dos numeros" >&2; exit 2; }
viejos=${espera%%|*}; espera=${espera#*|}; esperan=${espera%%|*}; espera=${espera#*|}
viejos=$((viejos - esperan))
mudos=$(leer mudos "SELECT count(*) FROM data_gap
         WHERE status IN ('unrecoverable','recovered')
           AND (resolution_reason IS NULL OR btrim(resolution_reason)='')") || exit 2
# LA PRUEBA, RE-DERIVADA DESDE LA PROPIA FILA. El CASE fija el orden de evaluacion
# por method; el coalesce(...,false) es obligatorio porque NOT NULL es NULL y la fila
# no se contaria, o sea que un metadata a medias se colaria como bueno. Si algun dia
# hay un metadata con basura donde va una fecha, el cast revienta, la consulta no
# devuelve numero y `leer` saca NOMED: "no pude medir" no es "no hay problema".
#
# v10, 2026-12-22 (L76-A): EL OCTAVO CAMINO, las liquidaciones en que no hubo nada que perder. Un hueco de ese canal no se
# puede volver a pedir, y cerrarlo sin prueba es lo que este check rechaza. scripts/recupera_huecos.py lo cierra asi:
#   liquidaciones_sin_eventos   0 eventos de ese venue en el intervalo Y 0 USD en el agregado de 5 min de ese simbolo, en
#                               todo cubo que lo toque. La fila guarda las dos cuentas y las cuatro marcas de alrededor
#                               (evento y cubo, antes y despues): dicen que las tablas llegaban ahi cuando se cerro.
# Las dos cuentas se repiten contra las TABLAS: un evento o un cubo con liquidaciones dentro lo desmiente, aunque la fila
# diga cero. Un queue_full nunca entra: es un evento concreto que se tiro. LO QUE NO EXIGE, dicho: con las tablas ya
# podadas en ese tramo no quedan filas que lo desmientan, y solo se juzga lo que la fila guarda.
#
# v13, 2026-12-23 (L76A-N2): EL NOVENO, las liquidaciones cuyos SUCESOS se perdieron y cuyo IMPORTE se sabe. Nuestra captura estaba
# sorda, el agregado del proveedor dice que hubo y ninguna bolsa publica las pasadas. scripts/recupera_huecos.py lo cierra asi:
#   liquidaciones_sucesos_perdidos   0 eventos de ese venue en el intervalo, mas de 9 dias despues de acabar, y los cubos de 5 min con
#                                    USD que lo tocan, uno a uno (hora, largos, cortos), con sus sumas y las cuatro marcas de alrededor.
# Se repite contra las TABLAS: un evento dentro lo desmiente, y los cubos guardados tienen que ser los de la tabla, exactos y ni uno mas
# ni uno menos. Un agregado que cambio despues es ROJO: la fila dice un importe que ya no es. LO QUE NO EXIGE, dicho: los cubos
# anteriores a la primera fila que le queda a la tabla ya no se pueden comparar.
#
# v14, 2026-12-24 (HUE1-S). DE QUIEN ES EL AGREGADO: de una sola bolsa, AGREGADO_DE. Las dos pruebas de arriba son suyas y de nadie mas:
# el cero de Binance no dice que en Bybit no hubiera nada. Las demas bolsas llevan EL DECIMO:
#   liquidaciones_perdidas_sin_importe   0 eventos de ese venue en el intervalo, con uno suyo antes y otro despues, y mas de 9 dias
#                                        despues de acabar. No sabe el importe y la fila no lo lleva: ni una cifra, ni un cero.
# Y LA COLA OIDA, en las tres: el hueco acaba cuando se apunta el suceso con que volvio la captura, y ese lleva la hora de la bolsa, un
# poco antes. Con `oido_desde` se juzga hasta el: tiene que ser el UNICO de dentro y caer en los ultimos 2 s (COLA_OIDA, el doble
# de lo mayor visto en 140). Otro suceso, o el mismo mas lejos del final, es ROJO; y que no este, tambien, mientras la tabla llegue ahi.
AGREGADO_DE=binance
LIQ_HASTA="coalesce((g.recovery_metadata->>'oido_desde')::timestamptz, g.end_ts)"
LIQ_SORDA="g.feed = 'liquidations' AND g.feed_class = 'event_stream' AND g.evidence_type <> 'queue_full'
          AND (g.recovery_metadata->>'eventos')::bigint = 0
          AND (g.recovery_metadata->>'evento_antes')::timestamptz < g.start_ts
          AND (g.recovery_metadata->>'evento_despues')::timestamptz >= g.end_ts
          AND $LIQ_HASTA > g.start_ts AND $LIQ_HASTA <= g.end_ts AND $LIQ_HASTA >= g.end_ts - interval '2 seconds'
          AND (SELECT count(*) <= ($LIQ_HASTA < g.end_ts)::int AND coalesce(bool_and(e.ts = $LIQ_HASTA), true)
                 FROM liquidations_realtime e
                WHERE e.exchange = g.exchange AND e.ts >= g.start_ts AND e.ts < g.end_ts)
          AND ($LIQ_HASTA = g.end_ts
               OR EXISTS (SELECT 1 FROM liquidations_realtime e WHERE e.exchange = g.exchange AND e.ts = $LIQ_HASTA)
               OR NOT EXISTS (SELECT 1 FROM liquidations_realtime e
                               WHERE e.exchange = g.exchange AND e.ts < g.start_ts AND e.ts >= g.start_ts - interval '7 days'))"
LIQ_RAMA=""
LIQ_CUBOS="(SELECT (x->>0)::timestamptz AS ts, (x->>1)::float8 AS largos, (x->>2)::float8 AS cortos
              FROM jsonb_array_elements(g.recovery_metadata->'cubos') x) q"
liq_tabla=$(leer liq_tabla "SELECT (to_regclass('liquidations_realtime') IS NOT NULL
                                    AND to_regclass('liquidations') IS NOT NULL)::int") || exit 2
if [ "$liq_tabla" -eq 1 ]; then
  LIQ_RAMA="WHEN 'liquidaciones_sin_eventos' THEN
              $LIQ_SORDA AND g.exchange = '$AGREGADO_DE'
          AND (g.recovery_metadata->>'agregado_usd')::float8 = 0
          AND (g.recovery_metadata->>'agregado_antes')::timestamptz <= g.start_ts - interval '5 minutes'
          AND (g.recovery_metadata->>'agregado_despues')::timestamptz >= g.end_ts
          AND NOT EXISTS (SELECT 1 FROM liquidations a
                           WHERE a.symbol = g.symbol AND a.interval = '5min'
                             AND a.ts > g.start_ts - interval '5 minutes' AND a.ts < $LIQ_HASTA
                             AND a.long_liq + a.short_liq > 0)
        WHEN 'liquidaciones_sucesos_perdidos' THEN
              $LIQ_SORDA AND g.exchange = '$AGREGADO_DE' AND g.recovery_metadata->>'agregado_de' = '$AGREGADO_DE'
          AND g.resolved_at > g.end_ts + interval '9 days'
          AND (g.recovery_metadata->>'agregado_antes')::timestamptz <= g.start_ts - interval '5 minutes'
          AND (g.recovery_metadata->>'agregado_despues')::timestamptz >= g.end_ts
          AND (SELECT count(*) > 0 AND min(largos + cortos) > 0
                  AND min(ts) > g.start_ts - interval '5 minutes' AND max(ts) < $LIQ_HASTA
                  AND abs(sum(largos) - (g.recovery_metadata->>'largos_usd')::float8) <= 1e-9 * sum(largos)
                  AND abs(sum(cortos) - (g.recovery_metadata->>'cortos_usd')::float8) <= 1e-9 * sum(cortos)
                  AND abs(sum(largos + cortos) - (g.recovery_metadata->>'agregado_usd')::float8) <= 1e-9 * sum(largos + cortos)
                 FROM $LIQ_CUBOS)
          AND NOT EXISTS (
                SELECT 1 FROM (SELECT * FROM $LIQ_CUBOS
                                WHERE ts >= (SELECT min(m.ts) FROM liquidations m WHERE m.symbol = g.symbol AND m.interval = '5min')) c
                  FULL JOIN (SELECT a.ts, a.long_liq, a.short_liq FROM liquidations a
                              WHERE a.symbol = g.symbol AND a.interval = '5min' AND a.long_liq + a.short_liq > 0
                                AND a.ts > g.start_ts - interval '5 minutes' AND a.ts < $LIQ_HASTA) t USING (ts)
                 WHERE (c.largos, c.cortos) IS DISTINCT FROM (t.long_liq, t.short_liq))
        WHEN 'liquidaciones_perdidas_sin_importe' THEN
              $LIQ_SORDA AND g.exchange <> '$AGREGADO_DE'
          AND g.resolved_at > g.end_ts + interval '9 days'
          AND NOT g.recovery_metadata ?| ARRAY['agregado_usd', 'largos_usd', 'cortos_usd', 'cubos']"
fi
# Sin JIT, como la herramienta: compilaba una vez por particion diaria. En 140, con 48, 15,3 s de los 60 que da prodsql; asi, 1,0 s (2026-12-24).
sin_prueba=$(leer sin_prueba "SET jit = off; SELECT count(*) FROM data_gap g
  WHERE status='unrecoverable'
    AND NOT coalesce(
      CASE recovery_metadata->>'method'
        WHEN 'source_response_absence' THEN
              recovery_metadata->>'response_first_bucket' IS NOT NULL
          AND recovery_metadata->>'response_last_bucket'  IS NOT NULL
          AND (recovery_metadata->>'response_first_bucket')::timestamptz <  start_ts
          AND (recovery_metadata->>'response_last_bucket')::timestamptz  >= end_ts
          AND (
                resolved_at < coalesce(
                  (SELECT min(resolved_at) FROM data_gap
                    WHERE recovery_metadata ? 'response_returned_rows'),
                  'infinity'::timestamptz)
             OR (    recovery_metadata->>'window_returned_rows'   IS NOT NULL
                 AND recovery_metadata->>'response_returned_rows' IS NOT NULL
                 AND (recovery_metadata->>'window_returned_rows')::int   = 0
                 AND (recovery_metadata->>'response_returned_rows')::int > 0)
              )
        WHEN 'provider_horizon_exhausted' THEN
              recovery_metadata->>'window_returned_rows'  IS NOT NULL
          AND recovery_metadata->>'control_returned_rows' IS NOT NULL
          AND (recovery_metadata->>'window_returned_rows')::int  =  0
          AND (recovery_metadata->>'control_returned_rows')::int >  0
        WHEN 'partitioned_by_source_coverage' THEN
              g.recovery_metadata->>'partition_detection_source' IS NOT NULL
          AND (SELECT count(*) >= 1
                  AND sum(least(h.end_ts, g.end_ts) - greatest(h.start_ts, g.start_ts))
                      = g.end_ts - g.start_ts
                 FROM data_gap h
                WHERE h.feed=g.feed AND h.exchange=g.exchange AND h.market=g.market
                  AND h.symbol=g.symbol AND h.granularity=g.granularity
                  AND h.detection_source=g.recovery_metadata->>'partition_detection_source'
                  AND h.id <> g.id AND h.start_ts < g.end_ts AND h.end_ts > g.start_ts)
          AND NOT EXISTS (
                SELECT 1 FROM data_gap a JOIN data_gap b
                    ON b.id > a.id
                   AND b.feed=a.feed AND b.exchange=a.exchange AND b.market=a.market
                   AND b.symbol=a.symbol AND b.granularity=a.granularity
                   AND b.detection_source=a.detection_source
                   AND b.id <> g.id AND b.start_ts < g.end_ts AND b.end_ts > g.start_ts
                   AND a.start_ts < b.end_ts AND b.start_ts < a.end_ts
                 WHERE a.feed=g.feed AND a.exchange=g.exchange AND a.market=g.market
                   AND a.symbol=g.symbol AND a.granularity=g.granularity
                   AND a.detection_source=g.recovery_metadata->>'partition_detection_source'
                   AND a.id <> g.id AND a.start_ts < g.end_ts AND a.end_ts > g.start_ts)
        $OF_RAMA
        $LIQ_RAMA
        ELSE false
      END, false)") || exit 2

# v9: las que se sostienen solo por su cuenta, porque a algun minuto ya se le podo la cobertura
aparte=""
if [ "$of_tabla" -eq 1 ]; then
  PODADAS="FROM data_gap g WHERE status='unrecoverable'
             AND recovery_metadata->>'method' IN ('orderflow_sin_cobertura', 'orderflow_tope')
             AND $OF_TOPE AND EXISTS (SELECT 1 FROM $OF_MINUTOS WHERE c.ts IS NULL AND $OF_PODADO)"
  podadas=$(leer podadas "SELECT count(*) $PODADAS") || exit 2
  if [ "$podadas" -gt 0 ]; then
    perdidas=$(leer perdidas "SELECT sum(substring(g.detection_reason FROM '^orderflow: ([0-9]+)')::bigint) $PODADAS") || exit 2
    aparte=" · aparte: $podadas fila(s) queue_full con la cobertura ya podada, juzgadas solo por la cuenta que guardan ($perdidas operaciones sin cinta, como poco)"
  fi
fi

[ "$esperan" -eq 0 ] ||
  aparte="$aparte · aparte: $esperan fila(s) de 5 min que el proveedor dio nulas y aun puede dar ($espera)"

fallos=""
[ "$viejos" -eq 0 ] || fallos="$viejos sin resolver de mas de 24 h"
if [ "$viejos" -ne 0 ]; then
  solas=$(leer solas "SELECT count(*) FROM data_gap WHERE status='unresolved' AND feed_class='cadence' AND start_ts < now()-interval '24 hours'
           AND (feed = 'funding_rate' OR feed = 'open_interest_5min' AND exchange = 'bybit')") || exit 2
  [ "$solas" -eq 0 ] ||
    aparte="$aparte · $solas fila(s) son del funding pagado o del interes abierto de Bybit: si el proveedor no vuelve no se rellenan solas, lo que publica la bolsa no es la misma cifra"
fi
[ "$mudos" -eq 0 ] || fallos="${fallos:+$fallos; }$mudos archivados SIN motivo escrito"
[ "$sin_prueba" -eq 0 ] || fallos="${fallos:+$fallos; }$sin_prueba archivados cuya prueba no se sostiene al re-derivarla"

[ -z "$fallos" ] || { echo "sobre $total fila(s) de data_gap: $fallos$aparte"; exit 1; }
echo "VERDE sobre $total fila(s) de data_gap: 0 sin resolver de mas de 24 h, 0 archivados mudos y 0 archivados sin prueba re-derivable$aparte"

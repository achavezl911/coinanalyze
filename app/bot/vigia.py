"""El INTERRUPTOR DE HOMBRE MUERTO del bot (remate 1 de BOT-2): un proceso APARTE que dice lo que el bot no puede decir
de si mismo (un bot caido no avisa de que esta caido) y avisa por OTRO canal: el bot de Telegram del puente viejo.
`python -m app.bot.vigia`, lanzado por deploy/140/coinalyze-bot-vigia.service: su .timer cada 5 min y el OnFailure= de
coinalyze-bot (en systemd 257 salta en CADA caida: BOT2.r1.onfailure en hechos.tsv). Mira:
  unidad   systemctl show coinalyze-bot: ActiveState active (y, si lo lanzo un OnFailure, con que resultado cayo)
  base     que la base conteste
  latido   bot_estado 'bot' de hace <= LATIDO_MIN minutos
  parte    el parte del dia, pasada servicio.PARTE_HORA_UTC + 30 min
  disco    (DISCO) espacio disponible en / (shutil.disk_usage) >= DISCO_MIN_GB: el ULTIMO aviso
  disco_pct, disco_dias (fase 1, PR 5: T6 A) el aviso con margen: porcentaje libre y dias hasta lleno al ritmo de la misma
           fase del dia (serie horaria en $STATE_DIRECTORY/disco.jsonl); umbrales junto a DISCO_PCT
  respaldo (DISCO) systemctl show coinalyze-backup.service: la ultima corrida acabo bien (LoadState, ActiveState, Result,
           ExecMainStatus, ExecMainExitTimestamp; ver juicio_respaldo). No se lista /var/backups/coinalyze: es 700 root
  nodo     (fase 1, PR 5: T6 B) pool_nodo, archivo, fuera_nodo y nodo_mudo sobre NODO_JSON, que EMPUJA el nodo cada hora
           (deploy/nodo/nodo-json.sh); el contrato v:1, en lee_nodo(). Sustituye a la marca vacia respaldo-nodo.ok
  externo  (L50-S) en el mismo nodo.json, el segundo disco del nodo (USB) y sus dos copias: ver _externo(). (L50-T) Una clave el
           disco y otra cada copia, externo:cifrada y externo:mercado: cada caida y cada vuelta, con su mensaje
  informe  el semanal de la semana ISO, pasado su lunes a las 13:30Z (con la causa que dejo 143 si no llego)
  bybit    (remate 7) con Bybit activo y el bot latiendo, el ultimo tic de Bybit COMPLETO de hace <= BYBIT_MIN minutos: si
           la identidad o cualquier paso revienta cada minuto, el latido sigue y sin esto nadie lo veria. (Remate 8) sin
           ningun tic, o sin haber podido leer la clave que tiene (BOT-1), pasados BYBIT_MIN del arranque, tambien; y solo se da por resuelto con un tic completo reciente
  recupera (DATOS B) el latido del recuperador de huecos (scripts/recupera_huecos.py, RECUPERA_LATIDO): que late cada
           <= RECUPERA_MAX_MIN, y que ningun hueco recuperable sin recuperar se quede con < RECUPERA_RELOJ_H horas antes
           de salir del horizonte de la fuente. Sin el fichero (no instalado o ilegible), sin juzgar
  cinta    (CIN-3) el latido de la corrida diaria de la cinta (scripts/orderflow_diaria.py): encendida y sin acabar ninguna en
           CINTA_MAX_H, o con minutos cortos desde hace mas de tres dias, que ya no va a pedir. Apagada no se mira
  fuentes  (VIG-1) orderflow, libro y derivados*, que healthz solo informa: entera, con 30 o 60 min sin una lectura
           buena (una parte, 180), un aviso al caer y otro al volver; las reglas, junto a FUENTE_MIN; su estado, en estado.json «fuentes»
  ojos     (fase 1, PR 3: T5 A) healthz, api, unidad:<u>, reinicios:<u>, memoria:<u>, memoria_host y despliegue; la tabla de
           umbrales, junto a UNIDADES; el contrato de lo visto, en lee_ojos(); las rachas, en recuerda()
Un aviso cuando un problema APARECE y otro cuando se VA (estado en $STATE_DIRECTORY/estado.json), no una rafaga; si el
envio falla, se reintenta en la siguiente pasada. Su latido y lo que ve van a bot_estado 'vigia' (K117 lo juzga) y cada
aviso enviado, a bot_evento 'vigia'.
Entorno: el EnvironmentFile del PUENTE, que systemd carga y nadie lee ni copia: TELEGRAM_BOT_TOKEN y
TELEGRAM_OUTPUT_CHAT_ID o, si no hay, TELEGRAM_CHAT_ID (como el puente: su config.py:172). Opcionales: BOT_PG_DSN,
BOT_INFORMES, VIGIA_LATIDO_MIN (5), BOT_API (http://127.0.0.1:8000) y API_INTERNAL_TOKEN: sin el, healthz y api salen sin
juzgar y la linea del diario lo dice. El token solo va en la cabecera: ni en un print, ni en estado.json, ni en la base.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from app.bot.errores import limpia, nombra
from app.bot.informativas import (
    CDMX,
    FUENTES_ATRAS,
    FUENTES_SQL,
    FUENTES_VENTANA,
    INFORMATIVAS,
    LATIDOS,
    SIN_LECTURA,
    hora_cdmx,
    hora_iso,
    lee_fuentes,
    nombra_series,
    por_latido,
    vence,
)
from app.bot.servicio import PARTE_HORA_UTC, SIN_CLAVE, Telegram, js, semana_iso
from app.datos import bot as B

LATIDO_MIN = 5
BYBIT_MIN = 5
MARGEN_PARTE = timedelta(minutes=30)
DISCO_MIN_GB = 5
GB = 10**9
# T6 (fase 1, PR 5) · VER VENIR EL DISCO Y EL NODO. Con solo DISCO_MIN_GB el aviso llegaba con medio dia de margen (la
# cinta crece ~9-10 GB/dia) y el pool fino del nodo llego al 78 % sin aviso (X1). Umbrales (P5: aqui, una vez):
#   disco_pct   libre < DISCO_PCT % de / (como df: disponible / (usado + disponible))
#   disco_dias  libre / ritmo < DISCO_DIAS dias. ritmo: la ultima muestra horaria contra la de su MISMA hora hace k*24 h
#               (k = DISCO_FASES..1, la mas lejana que haya, +-DISCO_HOLGURA): la copia diaria y los volcados previos al
#               despliegue (~4-5 GB) dibujan un diente de sierra y solo la misma fase del dia es comparable. Sin 24 h de
#               serie, sin juzgar; ritmo <= 0, nada
#   pool_nodo   data_pct o meta_pct del pool fino del nodo >= POOL_PCT
#   archivo     el ultimo .enc del archivo del nodo con mas de NODO_MAX_H, su sha256 que no cuadra, o libre_gb < ARCHIVO_MIN_GB
#   fuera_nodo  el acuse de la copia fuera del nodo (lo rellena PR 7: hasta entonces null y sin juzgar); sha_ok falso, mal
#   externo     el disco externo sin montar, o NODO_MUDO_H sin contestar, o libre_gb < EXTERNO_MIN_GB
#   externo:cifrada  su ultima copia cifrada, mas de EXTERNO_ATRASO_H mas vieja que la del archivo, o con otro tamano u otra suma
#   externo:mercado  algo del archivo de mercado sin copiar mas de EXTERNO_ATRASO_H despues de escrito
#   nodo_mudo   ts de nodo.json con mas de NODO_MUDO_H, o el fichero ausente o ilegible NODO_MUDO_H despues de la ultima
#               lectura buena (o de la primera pasada que lo busco; en estado.json, «nodo»)
DISCO_PCT = 20
DISCO_DIAS = 14
DISCO_SERIE = timedelta(days=15)
DISCO_FASES = 7
DISCO_HOLGURA = timedelta(minutes=30)
POOL_PCT = 80
ARCHIVO_MIN_GB = 100
NODO_MAX_H = 36  # el nodo copia cada dia a las 18:30Z: llega a las 34 h sin que falle nada, y 26 sonaria a diario (CER-2)
NODO_MUDO_H = 3  # la tarea del nodo escribe cada hora: tres sin llegar
EXTERNO_ATRASO_H = 36  # las dos copias son diarias: a las 36 h se perdio una pasada
EXTERNO_MIN_GB = 20
NODO_JSON = pathlib.Path("/var/lib/coinalyze-bot/nodo.json")  # lo empuja el nodo (pct push + mv), 644 root
EXTERNAS = ("externo", "externo:cifrada", "externo:mercado")  # el disco y cada una de sus copias
EXTERNO = "disco externo del nodo: "  # asi empiezan sus tres avisos
CLAVES_NODO = ("pool_nodo", "archivo", "fuera_nodo", *EXTERNAS, "nodo_mudo")
RECUPERA_LATIDO = pathlib.Path("/var/lib/coinalyze-recupera/latido.json")  # lo escribe el recuperador tras cada corrida
RECUPERA_MAX_MIN = 90  # corre cada 30 min: tres corridas sin latir
CINTA = pathlib.Path("/var/lib/coinalyze-cinta")  # encendida.json (el interruptor) y latido.json, de la corrida diaria
CINTA_MAX_H = 30  # corre una vez al dia
RECUPERA_RELOJ_H = 12  # ohlcv 1min se sirve ~24 h: con menos de 12 h, que lo mire una persona
# OF-1 ROBUSTO: el 2026-12-04 el colector de order-flow paso 16 h 30 min sin escribir con la unidad «running». Su ultima
# operacion escrita: la cinta (el rol del puente la lee, sql/schema.sql: GRANT SELECT ON orderflow_cinta) por su
# indice (symbol, ts DESC). BTC opera cada segundo en los nueve venues: 5 min sin una fila es que no escribe.
ORDERFLOW_MIN = 5
ORDERFLOW_SQL = "SELECT max(ts) FROM orderflow_cinta WHERE symbol = 'BTC' AND ts > now() - interval '1 day'"
# T5 A (fase 1, PR 3) · MAS OJOS. 2026-12-05 20:45Z el vigia dijo «0 problema(s)» con healthz degradado desde hacia 1175
# min: no miraba ni healthz, ni las demas unidades, ni la memoria, ni el resultado de un despliegue. Umbrales (P5: aqui,
# una vez):
#   healthz       status distinto de ok MAS de HEALTHZ_MIN min seguidos (el «desde», en estado.json)
#   proveedor     corta= en el detalle de un ciclo de la ingesta MAS de HEALTHZ_MIN min seguidos (L5b). Un ciclo en error,
#                 arrancando o sin latir no dice como vino la respuesta: ni empieza la racha ni la corta, pero a los
#                 HEALTHZ_MIN min sin que ninguno la diga corta se cierra, y lo que queda es healthz
#   api           sin respuesta HTTP en API_PASADAS pasadas seguidas
#   unidad:<u>    failed, o inactive INACTIVA_MIN min seguidos: el despliegue para las unidades solo mientras aplica el
#                 esquema (deploy/140/deploy-coinalyze stop_services .. start_services). coinalyze-bot ya lo dice «unidad».
#                 La que esta parada y APAGADA (deshabilitada o enmascarada) lo esta a proposito: no es una falta (VEL-2)
#   reinicios:<u> NRestarts sube REINICIOS_N o mas dentro de REINICIOS_VENTANA (las muestras, en estado.json)
#   memoria:<u>   MemoryCurrent >= MEMORIA_PCT % de MemoryMax, solo en las que tienen tope (MemoryMax=infinity: no se juzga)
#   memoria_host  MemAvailable < HOST_DISPONIBLE_PCT % de MemTotal, o SwapFree < HOST_SWAP_PCT % de SwapTotal
#   despliegue    resultado revertido o critico en ultimo-despliegue.json: una vez por ts; critico, otra vez cada
#                 DESPLIEGUE_REPITE mientras no llegue otro resultado (repite()). Y «en-curso» MAS de EN_CURSO_MIN min desde la
#                 ultima vez que la orden lo escribio (su ts, UTC con Z; lo repite al reiniciar y al cerrar): una vez por ts (VEL-2)
UNIDADES = ("coinalyze-api", "coinalyze-ingest", "coinalyze-ws", "coinalyze-scalp", "coinalyze-daily", "coinalyze-libro",
            "coinalyze-orderflow", "coinalyze-derivados", "coinalyze-bot", "postgresql@17-main", "nginx")
HEALTHZ_MIN = 15
CICLOS_INGESTA = ("ingest:metrics_5m", "ingest:ohlcv_1m")
API_PASADAS = 2
INACTIVA_MIN = 10
APAGADA = ("disabled", "masked", "masked-runtime")  # como harness/bin/puerta72
EN_CURSO_MIN = 30
REINICIOS_N, REINICIOS_VENTANA = 3, timedelta(hours=1)
MEMORIA_PCT = 85
HOST_DISPONIBLE_PCT, HOST_SWAP_PCT = 10, 25
DESPLIEGUE_REPITE = timedelta(hours=6)
DESPLIEGUE = pathlib.Path("/var/lib/coinalyze/ultimo-despliegue.json")  # lo escribe deploy-coinalyze (write_result), 644
MEMINFO = pathlib.Path("/proc/meminfo")
SHOW = ("LoadState", "ActiveState", "SubState", "Result", "NRestarts", "MemoryCurrent", "MemoryMax", "UnitFileState")
SIN_TOKEN = "sin API_INTERNAL_TOKEN en el entorno de la unidad: no pregunto a la API"


def problemas(ahora: datetime, unidad: dict | None, monitor: str | None, base_error: str | None, latido: datetime | None,
              parte_hoy: bool, informe_semana: bool, falla_informe: str | None, latido_min: int = LATIDO_MIN,
              bybit: dict | None = None, disco_libre: int | None = None, respaldo: dict | None = None,
              nodo: dict | None | bool = False, informe_apagado: bool = False, recupera: dict | None | bool = False,
              orderflow: dict | None | bool = False, ojos: dict | None = None, memoria: dict | None = None,
              disco: dict | None | bool = False, nodo_visto: str | None = None, cinta: dict | None | bool = False) -> dict:
    """{clave: texto} de lo que esta mal AHORA. Pura. disco_libre (bytes) y respaldo (systemctl show) a None: no se
    pudieron leer (o quien llama no los mira); eso no es un problema, va por sin_juzgar.
    informe_apagado: existe informes/APAGADO, el informe semanal no se espera. recupera: el latido del recuperador (dict),
    None si no se pudo leer (sin juzgar) o False si quien llama no lo mira. ojos: lo que trae lee_ojos() (None: no se
    mira) y memoria, lo que devuelve recuerda() con ese mismo ojos y ese mismo ahora. disco: lo que trae mide_disco()
    ({"libre", "usado", "serie"}; None: no se pudo leer). nodo: nodo.json leido por lee_nodo() (dict), None si no se pudo
    leer; cualquier otro valor, no se mira. nodo_visto: lo que devuelve recuerda_nodo() con ese nodo y ese ahora.
    cinta: lo que trae lee_cinta() (dict), None si no se pudo leer o False si no se mira."""
    out = _ojos(ahora, ojos, memoria or {}) if isinstance(ojos, dict) else {}
    if unidad is None:
        out["unidad"] = "no puedo preguntar a systemd por coinalyze-bot"
    elif unidad.get("ActiveState") not in ("active", "reloading"):
        cayo = f", cayo con {monitor}" if monitor else ""
        out["unidad"] = f"coinalyze-bot {unidad.get('ActiveState')}/{unidad.get('SubState')} ({unidad.get('Result')}{cayo})"
    if disco_libre is not None and disco_libre < DISCO_MIN_GB * GB:
        out["disco"] = f"disco: quedan {disco_libre / GB:.1f} GB libres en / (umbral {DISCO_MIN_GB} GB)"
    juicio, texto = juicio_respaldo(respaldo)
    if juicio == "mal":
        out["respaldo"] = texto
    if disco is None or isinstance(disco, dict):
        out |= _disco(disco)[0]
    if nodo is None or isinstance(nodo, dict):
        out |= _nodo(ahora, nodo, nodo_visto)[0]
    if isinstance(recupera, dict):
        out |= _recupera(ahora, recupera)
    if isinstance(cinta, dict):
        out |= _cinta(ahora, cinta)
    if base_error:
        out["base"] = f"la base no contesta: {base_error}"
        return out  # sin base no se puede mirar ni el latido ni el parte
    if isinstance(orderflow, dict):  # {"ultimo": max(ts) de la cinta}; None: no se pudo leer; False: no se mira
        ultimo = orderflow.get("ultimo")
        if ultimo is None:
            out["orderflow"] = "el colector de order-flow no escribe en el ultimo dia (orderflow_cinta sin filas de BTC)"
        elif ahora - ultimo > timedelta(minutes=ORDERFLOW_MIN):
            out["orderflow"] = (f"el colector de order-flow no escribe desde hace {int((ahora - ultimo).total_seconds() // 60)}"
                                f" min (ultimo {ultimo:%H:%MZ}): coinalyze-orderflow en 140")
    if latido is None:
        out["latido"] = "el bot no ha latido nunca"
    elif ahora - latido > timedelta(minutes=latido_min):
        out["latido"] = f"el bot no late desde hace {int((ahora - latido).total_seconds() // 60)} min (ultimo {latido:%H:%MZ})"
    elif isinstance(bybit, dict) and not bybit.get("activo") and not bybit.get("leida") and bybit.get("error") != SIN_CLAVE:
        # (BOT-1) tiene clave y desde que arranco no ha podido ni leer sus permisos: no mira posiciones y nadie lo ha dicho. Una
        # clave que Bybit juzgo y no vale trae «leida», y el bot ya lo aviso al juzgarla
        arranque = _hora(bybit.get("arranque"))
        if arranque and ahora - arranque > timedelta(minutes=BYBIT_MIN):
            out["bybit"] = (f"el bot late pero no lee posiciones desde que arranco hace {int((ahora - arranque).total_seconds() // 60)} min"
                            f" ({arranque:%H:%MZ}): {bybit.get('error') or 'aun no ha leido la clave de Bybit'}; ni avisos de stop ni evaluaciones")
    elif isinstance(bybit, dict) and bybit.get("activo"):  # late, pero ¿lee Bybit entero?
        tic, arranque = _hora(bybit.get("tic")), _hora(bybit.get("arranque"))
        if tic and ahora - tic > timedelta(minutes=BYBIT_MIN):
            out["bybit"] = (f"el bot late pero no completa una lectura de Bybit desde hace {int((ahora - tic).total_seconds() // 60)} min"
                            f" (ultima {tic:%H:%MZ}): ni avisos de stop ni evaluaciones")
        elif not tic and arranque and ahora - arranque > timedelta(minutes=BYBIT_MIN):  # (remate 8, R2: AUSENTE no es sano)
            out["bybit"] = (f"el bot late pero no ha completado NINGUNA lectura de Bybit desde que arranco hace"
                            f" {int((ahora - arranque).total_seconds() // 60)} min ({arranque:%H:%MZ}): ni avisos de stop ni evaluaciones")
    if ahora >= ahora.replace(hour=PARTE_HORA_UTC, minute=0, second=0, microsecond=0) + MARGEN_PARTE and not parte_hoy:
        out[f"parte:{ahora:%Y-%m-%d}"] = f"el parte de hoy ({PARTE_HORA_UTC}:00Z) no salio"
    lunes = (ahora - timedelta(days=ahora.weekday())).replace(hour=13, minute=30, second=0, microsecond=0)
    if ahora >= lunes and not informe_semana and not informe_apagado:
        out[f"informe:{semana_iso(ahora)}"] = "el informe semanal no llego" + (f": {falla_informe}" if falla_informe else "")
    return out


CON_FECHA = ("parte:", "informe:")


def _entero(x) -> int | None:
    """Un numero de systemctl show o de /proc/meminfo; «infinity», «[not set]» o vacio -> None."""
    try:
        return int(str(x).split()[0])
    except (ValueError, IndexError):
        return None


def _muestras(x) -> list:
    """Las muestras [iso, n] de NRestarts que vienen de estado.json; lo que no tiene esa forma se descarta."""
    return [m for m in x if isinstance(m, list) and len(m) == 2 and _hora(m[0]) and isinstance(m[1], int)] \
        if isinstance(x, list) else []


def respuesta_corta(h) -> str | None:
    """Como vino la respuesta del proveedor segun el detalle de los dos ciclos de la ingesta en healthz (app/ingest.py): el
    texto de corta= si alguno la trae; "" si vino entera o es un release anterior, que no la dice; None si no se sabe: el
    primer arranque, un ciclo en error (su texto es del proveedor y no se lee) o sin latir en HEALTHZ_MIN min."""
    filas = h.get("services") or [] if isinstance(h, dict) else []
    textos, dicen = [], 0
    for s in filas:
        if not isinstance(s, dict) or s.get("service") not in CICLOS_INGESTA:
            continue
        detalle, edad = str(s.get("detail") or ""), _numero(s.get("lag_seconds"))
        calla = edad is not None and edad > HEALTHZ_MIN * 60
        if calla or s.get("status") == "error" or not detalle.startswith("feed="):
            continue
        dicen += 1
        if ",corta=" in detalle:
            textos.append(detalle.split(",corta=", 1)[1].split(",", 1)[0])
    return "; ".join(textos) or ("" if dicen == len(CICLOS_INGESTA) else None)


def _desde(ahora: datetime, previo) -> str:
    """El comienzo de una racha que sigue: el que tenia, o ahora si no lo habia o si el reloj ha ido hacia atras."""
    t = _hora(previo)
    return t.isoformat() if t and t <= ahora else ahora.isoformat()


def _racha_proveedor(ahora: datetime, h, p: dict) -> dict:
    """Desde cuando contesta a medias, cuando se vio por ultima vez y que decia (recuerda()). Con healthz sin leer se queda
    como estaba; sin saber como vino la respuesta, tambien, durante HEALTHZ_MIN min desde la ultima corta."""
    antes = {k: p.get(k) for k in ("proveedor_desde", "proveedor_visto", "proveedor_texto")}
    if not isinstance(h, dict):
        return antes
    corta, desde, visto, espera = respuesta_corta(h), _hora(antes["proveedor_desde"]), _hora(antes["proveedor_visto"]), timedelta(minutes=HEALTHZ_MIN)
    seguida = visto is not None and timedelta(0) <= ahora - visto <= espera
    if corta:  # L5B3-N1: si la corta de antes es de hace mas (un apagon por medio), nadie vio la racha seguir: empieza otra. Salvo si
        # ya estaba avisada: empezarla la daria por resuelta sin haber visto una respuesta entera
        sigue = seguida or (desde is not None and visto is not None and visto - desde > espera)
        return {"proveedor_desde": _desde(ahora, antes["proveedor_desde"] if sigue else None), "proveedor_visto": ahora.isoformat(),
                "proveedor_texto": corta}
    if corta is None and seguida:
        return antes
    return dict.fromkeys(antes)


def recuerda(ahora: datetime, ojos: dict, previa: dict | None) -> dict:
    """Las rachas de los ojos tras esta pasada (va a estado.json como «ojos»). Pura. Lo que no se pudo leer ni empieza
    ni corta una racha: se queda como estaba."""
    p = previa if isinstance(previa, dict) else {}
    m = {"avisado": p["avisado"] if isinstance(p.get("avisado"), dict) else {}}
    h = ojos.get("healthz")
    m["healthz_desde"] = (None if h.get("status") == "ok" else _desde(ahora, p.get("healthz_desde"))) \
        if isinstance(h, dict) else p.get("healthz_desde")
    m |= _racha_proveedor(ahora, h, p)
    previos = p.get("api_fallos") if isinstance(p.get("api_fallos"), int) else 0
    m["api_fallos"] = {True: 0, False: previos + 1}.get(ojos.get("api"), previos)
    inactiva = dict(p["inactiva_desde"]) if isinstance(p.get("inactiva_desde"), dict) else {}
    nrestarts = dict(p["nrestarts"]) if isinstance(p.get("nrestarts"), dict) else {}
    for u, d in (ojos.get("unidades") or {}).items():
        if not isinstance(d, dict):
            continue
        if d.get("ActiveState") == "inactive" and d.get("UnitFileState") not in APAGADA:
            inactiva[u] = _desde(ahora, inactiva.get(u))
        else:
            inactiva.pop(u, None)
        n = _entero(d.get("NRestarts"))
        if n is None:
            continue
        ms = [x for x in _muestras(nrestarts.get(u)) if ahora - _hora(x[0]) <= REINICIOS_VENTANA]
        if ms and n < ms[-1][1]:
            ms = []  # systemd lo pone a 0 cuando alguien la arranca a mano: serie nueva
        nrestarts[u] = ms + [[ahora.isoformat(), n]]
    return m | {"inactiva_desde": inactiva, "nrestarts": nrestarts}


def fallan_healthz(h: dict) -> list[str]:
    """Lo que healthz da por malo, sin los informativos: servicios no-ok, latidos que faltan y simbolos sin datos."""
    informativos = {str(i.get("service")) for i in h.get("informative_services") or [] if isinstance(i, dict)}
    malos = [str(s.get("service")) for s in h.get("services") or []
             if isinstance(s, dict) and s.get("status") != "ok" and str(s.get("service")) not in informativos]
    return malos + [f"falta {s}" for s in h.get("missing_services") or []] + [f"sin datos {s}" for s in h.get("missing_symbols") or []]


def _ojos(ahora: datetime, o: dict, m: dict) -> dict:
    out = {}
    h, desde = o.get("healthz"), _hora(m.get("healthz_desde"))
    if isinstance(h, dict) and h.get("status") != "ok" and desde and ahora - desde > timedelta(minutes=HEALTHZ_MIN):
        out["healthz"] = (f"healthz {h.get('status')} desde hace {int((ahora - desde).total_seconds() // 60)} min ({desde:%H:%MZ}):"
                          f" falla {', '.join(fallan_healthz(h)) or 'sin detalle'}")
    desde, visto = _hora(m.get("proveedor_desde")), _hora(m.get("proveedor_visto"))
    if isinstance(h, dict) and desde and visto and visto - desde > timedelta(minutes=HEALTHZ_MIN):
        # 400: caben los dos ciclos con tres series cada uno (370). Hasta visto, no hasta ahora: es lo que se ha visto.
        out["proveedor"] = (f"el proveedor de datos contesta a medias desde hace {int((visto - desde).total_seconds() // 60)} min"
                            f" ({desde:%H:%MZ}): {limpia(str(m.get('proveedor_texto')))[:400]}")
    if o.get("api") is False and (m.get("api_fallos") or 0) >= API_PASADAS:
        out["api"] = f"la API de 140 no contesta en {m['api_fallos']} pasadas seguidas ({o.get('causa_api')})"
    for u, d in (o.get("unidades") or {}).items():
        if not isinstance(d, dict):
            continue
        estado, inactiva = d.get("ActiveState"), _hora((m.get("inactiva_desde") or {}).get(u))
        if u != "coinalyze-bot" and (estado == "failed" or (estado == "inactive" and inactiva
                                                             and ahora - inactiva >= timedelta(minutes=INACTIVA_MIN))):
            out[f"unidad:{u}"] = (f"{u} {estado}/{d.get('SubState')} ({d.get('Result')})"
                                  + (f" desde {inactiva:%H:%MZ}" if estado == "inactive" else "")
                                  + (f" LoadState={d.get('LoadState')}" if d.get("LoadState", "loaded") != "loaded" else ""))
        ms = _muestras((m.get("nrestarts") or {}).get(u))
        if ms and ms[-1][1] - ms[0][1] >= REINICIOS_N:
            out[f"reinicios:{u}"] = (f"{u} se ha reiniciado {ms[-1][1] - ms[0][1]} veces desde las {_hora(ms[0][0]):%H:%MZ}"
                                     f" (NRestarts {ms[-1][1]}; umbral {REINICIOS_N} en {REINICIOS_VENTANA.seconds // 3600} h)")
        actual, tope = _entero(d.get("MemoryCurrent")), _entero(d.get("MemoryMax"))
        if actual is not None and tope and actual * 100 >= MEMORIA_PCT * tope:
            out[f"memoria:{u}"] = (f"{u} usa {actual / 2**20:.0f} MiB de su tope de {tope / 2**20:.0f} MiB"
                                   f" ({100 * actual / tope:.0f} %, umbral {MEMORIA_PCT} %)")
    host = o.get("host")
    if isinstance(host, dict):
        malas = []
        if host["MemTotal"] and host["MemAvailable"] * 100 < HOST_DISPONIBLE_PCT * host["MemTotal"]:
            malas.append(f"MemAvailable {100 * host['MemAvailable'] / host['MemTotal']:.0f} % (umbral {HOST_DISPONIBLE_PCT} %)")
        if host["SwapTotal"] and host["SwapFree"] * 100 < HOST_SWAP_PCT * host["SwapTotal"]:
            malas.append(f"swap libre {100 * host['SwapFree'] / host['SwapTotal']:.0f} % (umbral {HOST_SWAP_PCT} %)")
        if malas:
            out["memoria_host"] = "memoria de 140: " + "; ".join(malas)
    r = o.get("despliegue")
    if isinstance(r, dict) and r.get("resultado") in ("revertido", "critico"):
        out[f"despliegue:{r['resultado']}:{r.get('ts')}"] = (
            f"despliegue {r['resultado'].upper()} ({r.get('ts')}): candidato {str(r.get('candidato'))[:12]}, anterior"
            f" {str(r.get('anterior'))[:12]}: {limpia(str(r.get('motivo')))[:200]}"
            + (f" · tolerados: {', '.join(map(str, r['tolerados']))[:200]}" if isinstance(r.get("tolerados"), list) and r["tolerados"] else ""))
    elif isinstance(r, dict) and r.get("resultado") == "en-curso" and ahora - (t := _hora(r["ts"])) > timedelta(minutes=EN_CURSO_MIN):
        out[f"despliegue:en-curso:{r['ts']}"] = (
            f"despliegue A MEDIAS desde las {t:%Y-%m-%d %H:%MZ}: candidato {str(r.get('candidato'))[:12]}, anterior {str(r.get('anterior'))[:12]}:"
            f" {limpia(str(r.get('motivo')))[:500]}")
    return out


def sin_leer_ojos(o: dict | None) -> dict:
    """{clave: causa} de los ojos que no se pudieron leer (P2): ni alarman ni resuelven, y se publican."""
    if not isinstance(o, dict):
        return {}
    out = {}
    if o.get("api") is None:
        out["api"] = f"api: {o.get('causa_api')}"
    if not isinstance(o.get("healthz"), dict):
        out["healthz"] = f"healthz: {o.get('causa_api')}"
        out["proveedor"] = f"proveedor: {o.get('causa_api')}"
    for u, d in (o.get("unidades") or {}).items():
        if not isinstance(d, dict):
            for k in ("unidad", "reinicios", "memoria"):
                if k != "unidad" or u != "coinalyze-bot":
                    out[f"{k}:{u}"] = f"{k}:{u}: no puedo preguntar a systemd por {u}"
        elif _entero(d.get("MemoryMax")) and _entero(d.get("MemoryCurrent")) is None:
            out[f"memoria:{u}"] = f"memoria:{u}: systemd no da MemoryCurrent ({d.get('MemoryCurrent')})"
    if not isinstance(o.get("host"), dict):
        out["memoria_host"] = f"memoria_host: no puedo leer {MEMINFO}"
    if not isinstance(o.get("despliegue"), dict):
        out["despliegue"] = f"despliegue: {o.get('causa_despliegue')}"
    elif o["despliegue"].get("resultado") == "en-curso":  # aun no se sabe como acaba: lo ya avisado de otro no se da por resuelto
        out["despliegue"] = f"despliegue: hay una orden sin acabar ({o['despliegue'].get('ts')})"
    return out


def inciertos(notificados: dict, sin_juzgar_: frozenset) -> frozenset:
    """sin_juzgar con las claves avisadas de una familia que no se pudo leer: «despliegue» cubre despliegue:critico:<ts>."""
    return sin_juzgar_ | frozenset(k for k in notificados if k.split(":", 1)[0] in sin_juzgar_)


def repite(ahora: datetime, notificados: dict, actuales: dict, avisado: dict) -> dict:
    """notificados sin los despliegue:critico:* aun en pie que se avisaron hace DESPLIEGUE_REPITE o mas: transicion() los
    da por nuevos y salen otra vez. Pura; transicion() no cambia."""
    viejos = {k for k in notificados if k.startswith("despliegue:critico:") and k in actuales
              and _hora(avisado.get(k)) and ahora - _hora(avisado.get(k)) >= DESPLIEGUE_REPITE}
    return {k: v for k, v in notificados.items() if k not in viejos}


def _recupera(ahora: datetime, r: dict) -> dict:
    out = {}
    ts = _hora(r.get("ts"))
    if ts is None or ahora - ts > timedelta(minutes=RECUPERA_MAX_MIN):
        hace = f"desde hace {int((ahora - ts).total_seconds() // 60)} min ({ts:%H:%MZ})" if ts else "(latido sin hora)"
        out["recupera_latido"] = f"el recuperador no late {hace}: los huecos no se piden a la fuente"
    u = r.get("urgente")
    vence = _hora(u.get("vence")) if isinstance(u, dict) else None
    if vence is not None and vence - ahora < timedelta(hours=RECUPERA_RELOJ_H):
        queda = max(0, int((vence - ahora).total_seconds() // 3600))
        out["recupera_reloj"] = (f"hueco recuperable sin recuperar con poco reloj: {u.get('feed')} {u.get('symbol')} desde"
                                 f" {u.get('inicio')}, la fuente deja de servirlo hacia {vence:%Y-%m-%d %H:%MZ} (quedan ~{queda} h;"
                                 f" {r.get('pendientes')} hueco(s) pendientes)")
    return out


def _cinta_de_ahora(c: dict) -> bool:
    """Si su ultimo latido es de despues del ultimo encendido: uno de antes de apagarla no dice nada de ahora."""
    ts, encendida = _hora(c.get("ts")), _hora(c.get("encendida"))
    return bool(ts and encendida and ts >= encendida)


def _cinta(ahora: datetime, c: dict) -> dict:
    """Apagada, nada. Encendida: lo que lleva sin acabar una corrida (sin ninguna, desde el encendido) y los minutos atascados."""
    if not c.get("encendida"):
        return {}
    out = {}
    ts = _hora(c.get("ts"))
    desde = max((t for t in (ts, _hora(c["encendida"])) if t), default=None)
    if desde is None or ahora - desde > timedelta(hours=CINTA_MAX_H):
        hace = f"desde el {ts:%Y-%m-%d %H:%MZ}" if ts else "ninguna vez desde que se encendio"
        out["cinta_diaria"] = f"la reposicion diaria de la cinta esta encendida y no acaba una corrida {hace}: los minutos cortos se quedan cortos"
    a = c.get("atascados") if _cinta_de_ahora(c) else None
    n = _entero(a.get("minutos")) if isinstance(a, dict) else None
    if n:
        por = ", ".join(f"{k} {v}" for k, v in sorted((a.get("venues") or {}).items()))
        mudos = f"; de {k}, su fichero no salio en ese plazo" if (k := _entero(a.get("sin_fichero"))) else ""
        out["cinta_atascada"] = (f"{n} minuto(s) de la cinta siguen cortos tres dias despues ({por}; el primero, del {a.get('primero')}{mudos}):"
                                 " coin-op cinta-diaria --estado dice por que")
    return out


def _numero(x) -> float | None:
    return float(x) if isinstance(x, int | float) and not isinstance(x, bool) else None


def _serie(x) -> list:
    """Las muestras {"ts", "usado"} de disco.jsonl, en orden; lo que no tiene esa forma se descarta."""
    ms = [m for m in x if isinstance(m, dict) and _hora(m.get("ts")) and _hora(m["ts"]).tzinfo
          and isinstance(m.get("usado"), int)] if isinstance(x, list) else []
    return sorted(ms, key=lambda m: _hora(m["ts"]))


def apunta_disco(ahora: datetime, serie: list, usado: int) -> list:
    """La serie tras esta pasada. Pura. Una muestra por hora UTC (la de la primera pasada de la hora: el timer de 5 min la
    deja en la misma fase cada dia) y fuera lo de mas de DISCO_SERIE."""
    s = [m for m in _serie(serie) if timedelta(0) <= ahora - _hora(m["ts"]) <= DISCO_SERIE]
    if not s or _hora(s[-1]["ts"]) < ahora.replace(minute=0, second=0, microsecond=0):
        s.append({"ts": ahora.isoformat(), "usado": usado})
    return s


def ritmo_disco(serie: list) -> tuple[float | None, int | str]:
    """-> (bytes/dia, k) de la ultima muestra contra la de su misma hora hace k*24 h (k = DISCO_FASES..1, la mas lejana que
    haya), o (None, causa) si no hay ninguna: menos de 24 h de serie, o huecos justo en esa fase. Pura."""
    s = _serie(serie)
    if not s:
        return None, "sin muestras en disco.jsonl"
    t = _hora(s[-1]["ts"])
    for k in range(DISCO_FASES, 0, -1):
        cerca = [m for m in s if abs(_hora(m["ts"]) - (t - timedelta(days=k))) <= DISCO_HOLGURA]
        if cerca:
            m = min(cerca, key=lambda m: abs(_hora(m["ts"]) - (t - timedelta(days=k))))
            return (s[-1]["usado"] - m["usado"]) * 86400 / (t - _hora(m["ts"])).total_seconds(), k
    return None, f"la serie de disco.jsonl no tiene la muestra de la misma hora de hace 24 h (empieza {s[0]['ts'][:16]})"


def _disco(d: dict | None) -> tuple[dict, dict]:
    """-> (problemas, sin juzgar) de disco_pct y disco_dias. Pura. d: lo de mide_disco(), None si no se pudo leer."""
    if not isinstance(d, dict) or not isinstance(d.get("libre"), int) or not isinstance(d.get("usado"), int):
        return {}, {k: f"{k}: no pude leer el espacio de /" for k in ("disco_pct", "disco_dias")}
    mal, sj, libre = {}, {}, d["libre"]
    if libre * 100 < DISCO_PCT * (d["usado"] + libre):
        mal["disco_pct"] = (f"disco: queda {100 * libre / (d['usado'] + libre):.0f} % libre en / ({libre / GB:.0f} GB;"
                            f" umbral {DISCO_PCT} %)")
    ritmo, k = ritmo_disco(d.get("serie"))
    if ritmo is None:
        sj["disco_dias"] = f"disco_dias: {k}"
    elif ritmo > 0 and libre < DISCO_DIAS * ritmo:
        mal["disco_dias"] = (f"disco: / se llena en {libre / ritmo:.1f} dias ({libre / GB:.0f} GB libres a {ritmo / GB:.1f}"
                             f" GB/dia, misma hora de hace {k} d; umbral {DISCO_DIAS} dias)")
    return mal, sj


def recuerda_nodo(ahora: datetime, nodo, previa) -> str:
    """La hora desde la que cuenta nodo_mudo si el fichero calla (va a estado.json como «nodo»): la de esta lectura si fue
    buena; si no, la de la ultima buena o, si nunca la hubo, la de la primera pasada que lo busco. Pura."""
    if isinstance(nodo, dict):
        return ahora.isoformat()
    visto = _hora(previa.get("visto")) if isinstance(previa, dict) else None
    return visto.isoformat() if visto else ahora.isoformat()


def _cdmx(t: datetime) -> str:
    """«12-05 03:03 CDMX». Siempre con el dia: el aviso se repite al resolverse, dias despues."""
    return f"{t.astimezone(CDMX):%m-%d %H:%M} CDMX"


def reparte_externo(notificados: dict) -> dict:
    """notificados con el «externo» de L50-S, que juntaba el disco y sus dos copias, repartido en EXTERNAS por lo que decia: lo ya
    avisado ni se repite ni se da por resuelto sin serlo. Uno de ahora queda como esta. Pura."""
    trozos: dict = {}
    for x in re.split(r"; (?=copia |quedan )", str(notificados.get("externo") or "").removeprefix(EXTERNO)):
        k = "externo:cifrada" if x.startswith("copia cifrada") else "externo:mercado" if x.startswith("copia del archivo") else "externo"
        trozos.setdefault(k, []).append(x)
    if set(trozos) == {"externo"}:
        return notificados
    return {k: v for k, v in notificados.items() if k != "externo"} | {k: EXTERNO + "; ".join(v) for k, v in trozos.items()}


def _externo(ts: datetime, x, archivo) -> tuple[dict, dict]:
    """-> (problemas, sin juzgar) de EXTERNAS. Pura. x: «externo» de nodo.json; ts, su hora: todo se juzga como estaba entonces (si
    el nodo calla lo dice nodo_mudo); archivo: el _hora() del ultimo .enc del archivo, con el que se compara. Sin montar habla solo
    el disco: de sus copias no se sabe, y cuando vuelve se juzgan como esten. Las horas, en la del dueno."""
    if not isinstance(x, dict):
        return {}, {k: f"{k}: nodo.json no trae el disco externo (en el nodo corre un nodo-json.sh anterior)" for k in EXTERNAS}
    c, m = (x.get(k) if isinstance(x.get(k), dict) else {} for k in ("copias", "archivo"))
    visto, ultimo, falta = (h if h and h.tzinfo else None for h in map(_hora, (x.get("visto_ts"), c.get("ultimo_ts"), m.get("falta_ts"))))
    desde = _cdmx(visto) if visto else "no se sabe cuando"
    if x.get("montado") is False:
        return ({"externo": f"{EXTERNO}no esta montado, o el montado no es el suyo (visto bien por ultima vez: {desde}). Estan paradas"
                 " las dos copias: la cifrada diaria y la del archivo de mercado"},
                {k: f"{k}: el disco externo no esta montado" for k in EXTERNAS[1:]})
    disco, cifrada, mercado = [], [], []
    if visto and ts - visto > timedelta(hours=NODO_MUDO_H):
        disco.append(f"no contesta, o no a todo, desde {desde} (umbral {NODO_MUDO_H} h): no se sabe como estan sus copias")
    libre = _numero(x.get("libre_gb"))
    if libre is not None and libre < EXTERNO_MIN_GB:
        disco.append(f"quedan {libre:.0f} GB libres (umbral {EXTERNO_MIN_GB} GB)")
    enc = f"{c.get('ultimo_enc') or 'de nombre ilegible'}, del {_cdmx(ultimo)}" if ultimo else "sin fecha"
    n = _numero(c.get("n_enc"))
    if n == 0:
        cifrada.append("copia cifrada diaria: no hay ninguna")
    elif ultimo and archivo and archivo - ultimo > timedelta(hours=EXTERNO_ATRASO_H):
        cifrada.append(f"copia cifrada diaria: no llega ninguna desde la ultima ({enc}), {int((archivo - ultimo).total_seconds() // 3600)}"
                       f" h mas vieja que la del archivo del nodo (umbral {EXTERNO_ATRASO_H} h)")
    if c.get("tamano_ok") is False:
        cifrada.append(f"copia cifrada diaria: la ultima ({enc}) no mide lo mismo que en el archivo del nodo")
    if c.get("suma_ok") is False:
        cifrada.append(f"copia cifrada diaria: el .sha256 de la ultima ({enc}) falta o no es el del archivo del nodo")
    atraso = _numero(m.get("atraso_h"))
    if atraso is not None and atraso > EXTERNO_ATRASO_H:
        tabla, _, hora = str(m.get("falta") or "de nombre ilegible").partition("/")  # «tabla/hora UTC» del manifiesto, o un fichero
        que = f"{tabla}, la hora de {_cdmx(h)}" if (h := _hora(hora)) and h.tzinfo else m.get("falta") or tabla
        mercado.append(f"copia del archivo de mercado: atrasada {int(atraso)} h (umbral {EXTERNO_ATRASO_H} h); falta lo escrito desde"
                       f" {_cdmx(falta) if falta else 'no se sabe cuando'} ({que})")
    mal = {k: EXTERNO + "; ".join(v) for k, v in zip(EXTERNAS, (disco, cifrada, mercado), strict=True) if v}
    dudas = (x.get("montado") is not True or libre is None,
             None in (n, ultimo, archivo) or not all(isinstance(c.get(k), bool) for k in ("tamano_ok", "suma_ok")), atraso is None)
    return mal, {k: f"{k}: el nodo no pudo medir algo del disco externo o de sus copias"
                 for k, v in zip(EXTERNAS, dudas, strict=True) if v and k not in mal}


def _nodo(ahora: datetime, n: dict | None, visto: str | None) -> tuple[dict, dict]:
    """-> (problemas, sin juzgar) de CLAVES_NODO. Pura. n: nodo.json leido (lee_nodo), None si no se pudo leer. Un campo
    suelto ausente deja SU clave sin juzgar; el fichero entero callado es nodo_mudo (P2: el silencio del nodo es lo que hoy
    no se ve)."""
    mal, sj = {}, {}
    if not isinstance(n, dict):
        v = _hora(visto)
        if v and ahora - v > timedelta(hours=NODO_MUDO_H):
            mal["nodo_mudo"] = (f"el nodo calla: {NODO_JSON} no existe o no se lee desde {v:%m-%d %H:%MZ} (umbral {NODO_MUDO_H} h):"
                                f" su tarea horaria no llega a 140")
        return mal, {k: f"{k}: no existe o no puedo leer {NODO_JSON}" for k in CLAVES_NODO if k not in mal}
    ts = _hora(n.get("ts"))
    if ts is None or ahora - ts > timedelta(hours=NODO_MUDO_H):
        mal["nodo_mudo"] = (f"el nodo calla: {NODO_JSON} es de {ts:%m-%d %H:%MZ}, hace {int((ahora - ts).total_seconds() // 3600)} h"
                            f" (umbral {NODO_MUDO_H} h)" if ts else f"el nodo calla: {NODO_JSON} sin ts")
        return mal, {k: f"{k}: {NODO_JSON} es viejo" for k in CLAVES_NODO if k != "nodo_mudo"}
    p = n.get("pool") if isinstance(n.get("pool"), dict) else {}
    pcts = {c: _numero(p.get(c)) for c in ("data_pct", "meta_pct")}
    altos = [f"{c} {v:.1f} %" for c, v in pcts.items() if v is not None and v >= POOL_PCT]
    if altos:
        mal["pool_nodo"] = f"pool fino del nodo ({p.get('nombre')}): {', '.join(altos)} (umbral {POOL_PCT} %)"
    elif None in pcts.values():
        sj["pool_nodo"] = f"pool_nodo: nodo.json sin data_pct/meta_pct del pool ({p.get('nombre')}: ¿es ese el pool?)"
    a = n.get("archivo") if isinstance(n.get("archivo"), dict) else {}
    ultimo, libre, malas = _hora(a.get("ultimo_ts")), _numero(a.get("libre_gb")), []
    if ultimo and ahora - ultimo > timedelta(hours=NODO_MAX_H):
        malas.append(f"el ultimo .enc ({a.get('ultimo_enc')}) es de hace {int((ahora - ultimo).total_seconds() // 3600)} h"
                     f" (umbral {NODO_MAX_H} h)")
    if a.get("sha_ok") is False:
        malas.append(f"el sha256 de {a.get('ultimo_enc')} no cuadra")
    if libre is not None and libre < ARCHIVO_MIN_GB:
        malas.append(f"quedan {libre:.0f} GB libres (umbral {ARCHIVO_MIN_GB} GB)")
    if malas:
        mal["archivo"] = "archivo del nodo: " + "; ".join(malas)
    elif ultimo is None or libre is None or not isinstance(a.get("sha_ok"), bool):
        sj["archivo"] = "archivo: nodo.json sin ultimo_ts, sha_ok o libre_gb del archivo"
    malo, duda = _externo(ts, n.get("externo"), ultimo)
    mal, sj = mal | malo, sj | duda
    f = n.get("fuera")
    if isinstance(f, dict) and f.get("sha_ok") is False:
        mal["fuera_nodo"] = f"la copia fuera del nodo ({f.get('fichero')}, acuse {f.get('acuse_ts')}): su sha256 no cuadra"
    else:
        sj["fuera_nodo"] = ("fuera_nodo: aun sin acuse de la copia fuera del nodo (lo rellena PR 7)" if f is None
                            else "fuera_nodo: la antiguedad del acuse se juzga desde PR 7")
    return mal, sj


def _hora(x) -> datetime | None:
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00")) if x else None
    except ValueError:
        return None


def juicio_respaldo(r: dict | None) -> tuple[str, str]:
    """-> ('mal' | 'bien' | 'sin_juzgar', texto). Type=oneshot: en curso es activating; si cayo, failed con Result distinto
    de success (systemd lo repone a success al arrancar la siguiente). Sin ExecMainExitTimestamp no ha corrido desde el
    arranque de la maquina y no se sabe como acabo la anterior."""
    if not r or "ActiveState" not in r or "Result" not in r:
        return "sin_juzgar", "respaldo: no puedo preguntar a systemd por coinalyze-backup"
    if r.get("LoadState", "loaded") != "loaded":
        return "sin_juzgar", f"respaldo: coinalyze-backup no esta cargada en systemd (LoadState={r.get('LoadState')})"
    if r["ActiveState"] in ("activating", "deactivating", "reloading", "refreshing"):
        return "sin_juzgar", f"respaldo: hay una corrida en curso ({r['ActiveState']}/{r.get('SubState')})"
    if r["ActiveState"] == "failed" or r["Result"] != "success":
        return "mal", (f"respaldo: la ultima corrida de coinalyze-backup no acabo bien ({r['ActiveState']}/{r['Result']},"
                       f" salida {r.get('ExecMainStatus') or '?'}, acabo {r.get('ExecMainExitTimestamp') or '?'})")
    if not r.get("ExecMainExitTimestamp"):
        return "sin_juzgar", "respaldo: coinalyze-backup no ha corrido desde que arranco la maquina"
    return "bien", ""


def sin_leer(disco_libre: int | None, respaldo: dict | None, nodo: dict | None | bool = False,
             recupera: dict | None | bool = False, orderflow: dict | None | bool = False, ojos: dict | None = None,
             ahora: datetime | None = None, disco: dict | None | bool = False, nodo_visto: str | None = None,
             cinta: dict | None | bool = False) -> dict:
    """{clave: causa} de disco/respaldo/nodo (y de los ojos) que no se pudieron juzgar: ni alarman ni resuelven un aviso
    en pie, y se publican. Para juzgar el nodo hace falta ahora (nodo_mudo cuenta horas)."""
    out = {} if disco_libre is not None else {"disco": "disco: no pude leer el espacio libre de /"}
    juicio, texto = juicio_respaldo(respaldo)
    if juicio == "sin_juzgar":
        out["respaldo"] = texto
    if disco is None or isinstance(disco, dict):
        out |= _disco(disco)[1]
    if (nodo is None or isinstance(nodo, dict)) and ahora is not None:
        out |= _nodo(ahora, nodo, nodo_visto)[1]
    if recupera is None:
        for k in ("recupera_latido", "recupera_reloj"):
            out[k] = f"{k}: no existe o no puedo leer {RECUPERA_LATIDO}"
    if cinta is None or isinstance(cinta, dict) and cinta.get("encendida") and not _cinta_de_ahora(cinta):
        out["cinta_atascada"] = f"cinta_atascada: no puedo leer {CINTA}/latido.json, o es de antes de encenderla"
        if cinta is None:
            out["cinta_diaria"] = f"cinta_diaria: no puedo leer {CINTA}/encendida.json"
    if orderflow is None:
        out["orderflow"] = "orderflow: no pude leer la ultima fila de orderflow_cinta"
    return out | sin_leer_ojos(ojos)


def sin_juzgar(ahora: datetime, latido: datetime | None, bybit: dict | None, latido_min: int = LATIDO_MIN,
               disco_libre: int | None = None, respaldo: dict | None = None, nodo: dict | None | bool = False,
               recupera: dict | None | bool = False, orderflow: dict | None | bool = False, ojos: dict | None = None,
               disco: dict | None | bool = False, nodo_visto: str | None = None, cinta: dict | None | bool = False) -> frozenset:
    """Lo que AHORA no se puede dar por bueno aunque no salga como problema (remate 8, R2): «bybit» solo se resuelve con el
    bot latiendo, Bybit activo y un tic COMPLETO de hace <= BYBIT_MIN. Sin tic (recien arrancado), con Bybit apagado o con el
    latido parado, no se sabe: el aviso sigue en pie (antes, releer la clave borraba el tic y salia un «resuelto» falso)."""
    tic = _hora((bybit or {}).get("tic")) if isinstance(bybit, dict) else None
    bien = latido is not None and ahora - latido <= timedelta(minutes=latido_min) and isinstance(bybit, dict) \
        and bybit.get("activo") and tic is not None and ahora - tic <= timedelta(minutes=BYBIT_MIN)
    return (frozenset() if bien else frozenset({"bybit"})) | frozenset(sin_leer(disco_libre, respaldo, nodo, recupera, orderflow, ojos,
                                                                                    ahora, disco, nodo_visto, cinta))


def transicion(notificados: dict, actuales: dict, base_caida: bool = False, llegados: frozenset = frozenset(),
               inciertos: frozenset = frozenset()) -> tuple[dict, list, list]:
    """-> (nuevos: los que hay que avisar, resueltos, caducados). Un avisado que ya no sale NO se da por resuelto si no se
    pudo mirar (la base cayo y depende de ella: latido, parte, informe; o esta en `inciertos`: sin_juzgar), y uno con fecha
    que salio de su dia o su semana sin llegar (no esta en `llegados`) caduca: se dice «no llego nunca», no «resuelto»
    (remate 3, bug 7)."""
    nuevos = {k: v for k, v in actuales.items() if k not in notificados}
    resueltos, caducados = [], []
    for k in notificados:
        if k in actuales or k in inciertos or (base_caida and (k in ("latido", "bybit", "orderflow") or k.startswith(CON_FECHA))):
            continue
        (caducados if k.startswith(CON_FECHA) and k not in llegados else resueltos).append(k)
    return nuevos, resueltos, caducados


def mensajes(nuevos: dict, resueltos: list, notificados: dict, caducados: list = ()) -> list[tuple[str, str]]:
    out = []
    if nuevos:
        out.append(("alerta", "INTERRUPTOR del bot (coinalyze-bot) · ALERTA\n" + "\n".join(f"- {t}" for t in nuevos.values())
                    + "\n(aviso una vez; aviso otra cuando se arregle)"))
    if resueltos:
        out.append(("resuelto", "INTERRUPTOR del bot · resuelto\n" + "\n".join(f"- {notificados[k]}" for k in resueltos)))
    if caducados:
        out.append(("caducado", "INTERRUPTOR del bot · NO llego nunca (ya no se espera)\n" + "\n".join(f"- {notificados[k]}" for k in caducados)))
    return out


def lee_estado(f: pathlib.Path) -> dict:
    """El estado de la pasada anterior; uno corrupto (un apagon a mitad de escribir) no tumba el interruptor (bug 10)."""
    try:
        e = json.loads(f.read_text(encoding="utf-8"))
        return e if isinstance(e, dict) else {}
    except FileNotFoundError:
        return {}
    except (ValueError, OSError) as e:
        print(f"CAUSA=VIGIA_ESTADO {f.name} ilegible ({type(e).__name__}): empiezo de cero", flush=True)
        return {}


def escribe_estado(f: pathlib.Path, texto: str) -> None:
    """Atomica: a un temporal y os.replace, para que un apagon no deje medio fichero (bug 10)."""
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, f)


def _systemctl_show(unidad: str, *props: str) -> dict | None:
    try:
        r = subprocess.run(["systemctl", "show", unidad, *(a for p in props for a in ("-p", p))],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln) or None


def unidad_bot() -> dict | None:
    return _systemctl_show("coinalyze-bot", "ActiveState", "SubState", "Result")


def unidad_respaldo() -> dict | None:
    return _systemctl_show("coinalyze-backup.service", "LoadState", "ActiveState", "SubState", "Result", "ExecMainStatus",
                           "ExecMainExitTimestamp")


def lee_nodo(f: pathlib.Path = NODO_JSON) -> dict | None:
    """nodo.json, o None si no existe, no se lee o no cumple el contrato v:1 (P1). CONTRATO v:1: lo escribe la tarea
    horaria del NODO (deploy/nodo/nodo-json.sh) y lo empuja a 140 (pct push a .tmp + pct exec mv: atomico), 644 root, sin
    secretos; lo lee solo este vigia. Un objeto JSON:
      v        1 (otro valor: no se lee)
      ts       UTC ISO con zona, cuando lo escribio el nodo (sin el o sin zona: no se lee)
      pool     {"nombre": str, "data_pct": num|null, "meta_pct": num|null}  lvs del pool fino     -> pool_nodo
      archivo  {"libre_gb": num|null, "n_enc": int|null, "ultimo_enc": str|null, "ultimo_ts": ISO|null,
                "sha_ok": bool|null}  /mnt/archivo y el ultimo .enc contra su .sha256           -> archivo
      fuera    null hasta PR 7; despues {"acuse_ts": ISO, "fichero": str, "sha_ok": bool}       -> fuera_nodo
      externo  opcional (L50-S; sin el, sin juzgar): el disco externo del nodo                   -> EXTERNAS
               {"visto_ts": ISO|null  la ultima vez que contesto a todo (o la primera que se le busco),
                "montado": bool|null  montaje y testigo; en false, lo demas es null, "libre_gb": num|null,
                "copias": {"n_enc": int|null, "ultimo_enc": str|null, "ultimo_ts": ISO|null, "tamano_ok": bool|null,
                           "suma_ok": bool|null}  la copia cifrada mas nueva contra la del mismo nombre del archivo,
                "archivo": {"falta": str|null, "falta_ts": ISO|null, "atraso_h": num|null}}  lo mas viejo del archivo de
                           mercado que no esta en la copia, cuando se escribio y cuantas horas hace; 0 h, no falta nada
    Un campo null o ausente deja su clave sin juzgar; el fichero entero que falta o no se lee, nodo_mudo a las NODO_MUDO_H.
    Fijado por tests/test_vigia_nodo.py (ESQUEMA_V1)."""
    try:
        n = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"CAUSA=VIGIA_NODO {type(e).__name__}", flush=True)
        return None
    ts = _hora(n.get("ts")) if isinstance(n, dict) else None
    if not isinstance(n, dict) or n.get("v") != 1 or ts is None or ts.tzinfo is None:
        print(f"CAUSA=VIGIA_NODO {f.name} fuera del contrato v:1 (v, ts con zona)", flush=True)
        return None
    return n


def lee_serie(f: pathlib.Path) -> list:
    """Las muestras de disco.jsonl (una por linea); una linea rota se salta, un fichero que falta es una serie vacia."""
    try:
        lineas = f.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except OSError as e:
        print(f"CAUSA=VIGIA_DISCO_SERIE {type(e).__name__}", flush=True)
        return []
    out = []
    for ln in lineas:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return _serie(out)


def mide_disco(f: pathlib.Path, ahora: datetime, uso) -> dict | None:
    """{"libre", "usado", "serie"} para problemas(disco=...): la medida de ahora (shutil.disk_usage, o None si no se pudo
    leer) apuntada en la serie horaria f (disco.jsonl, 15 dias). Si la serie no se puede escribir, se dice y se juzga con
    la de memoria."""
    if uso is None:
        return None
    previa = lee_serie(f)
    serie = apunta_disco(ahora, previa, uso.used)
    if serie != previa:
        try:
            escribe_estado(f, "".join(json.dumps(m) + "\n" for m in serie))
        except OSError as e:
            print(f"CAUSA=VIGIA_DISCO_SERIE {type(e).__name__}", flush=True)
    return {"libre": uso.free, "usado": uso.used, "serie": serie}


def lee_recupera(f: pathlib.Path = RECUPERA_LATIDO) -> dict | None:
    """El latido del recuperador, o None si no existe o no se puede leer (sin juzgar: puede no estar instalado)."""
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
        return r if isinstance(r, dict) else None
    except (OSError, ValueError) as e:
        print(f"CAUSA=VIGIA_RECUPERA {type(e).__name__}", flush=True)
        return None


def lee_cinta(carpeta: pathlib.Path = CINTA) -> dict | None:
    """{"encendida": desde cuando o None, "ts", "atascados", "sin_fichero", "paro"} de la corrida diaria de la cinta. Sin su interruptor
    (apagada, o sin instalar), solo {"encendida": None}. None si no se puede leer o no se entiende: sin juzgar."""
    try:
        e = json.loads((carpeta / "encendida.json").read_text(encoding="utf-8"))
        out = {"encendida": e["ts"], "desde": e["desde"], "ts": None}
        if _hora(e["ts"]) is None:
            raise ValueError
    except FileNotFoundError:
        return {"encendida": None}
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"CAUSA=VIGIA_CINTA {type(e).__name__}", flush=True)
        return None
    try:
        x = json.loads((carpeta / "latido.json").read_text(encoding="utf-8"))
        return out | {k: x.get(k) for k in ("ts", "atascados", "sin_fichero", "paro")}
    except (OSError, ValueError, AttributeError) as e:  # encendida y aun sin latido: cuenta desde el encendido
        if not isinstance(e, FileNotFoundError):
            print(f"CAUSA=VIGIA_CINTA {type(e).__name__}", flush=True)
        return out


def disco_raiz():
    """shutil.disk_usage("/") (free: los bytes disponibles para un usuario normal, f_bavail), o None si no se lee."""
    try:
        return shutil.disk_usage("/")
    except OSError as e:
        print(f"CAUSA=VIGIA_DISCO {type(e).__name__}", flush=True)
        return None


async def pregunta_api(entorno: dict, http: httpx.AsyncClient) -> tuple[bool | None, dict | None, str | None]:
    """-> (contesta, healthz, causa). GET /api/healthz con la cabecera interna, como el bot (servicio.py:627): la API la
    pide tambien desde 127.0.0.1. contesta: True si hubo respuesta HTTP, False si no, None si no se pregunto (sin token).
    Un 5xx es una respuesta mala (healthz no-ok); un 401/403, una que no se puede juzgar. El token solo va en la cabecera:
    la causa lleva el tipo de la excepcion, nunca su texto (P21)."""
    token = entorno.get("API_INTERNAL_TOKEN")
    if not token:
        return None, None, SIN_TOKEN
    try:
        r = await http.get((entorno.get("BOT_API") or "http://127.0.0.1:8000") + "/api/healthz",
                           headers={"X-Internal-Token": token}, timeout=20)
    except httpx.HTTPError as e:
        return False, None, f"sin respuesta HTTP de la API ({type(e).__name__})"
    if r.status_code >= 500:
        return True, {"status": f"HTTP {r.status_code}"}, None
    if r.status_code != 200:
        return True, None, f"la API da HTTP {r.status_code} en /api/healthz" + (" (token interno?)" if r.status_code in (401, 403) else "")
    try:
        h = r.json()
    except ValueError:
        h = None
    if not isinstance(h, dict) or not isinstance(h.get("status"), str):
        return True, None, "la API da un healthz sin status legible"
    return True, h, None


def lee_meminfo(f: pathlib.Path) -> dict | None:
    """MemTotal, MemAvailable, SwapTotal y SwapFree en kB, o None si no se pueden leer."""
    try:
        kb = {k.strip(): _entero(v) for k, v in (ln.split(":", 1) for ln in f.read_text(encoding="ascii").splitlines() if ":" in ln)}
    except (OSError, ValueError) as e:
        print(f"CAUSA=VIGIA_MEMINFO {type(e).__name__}", flush=True)
        return None
    claves = ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")
    return {k: kb[k] for k in claves} if all(isinstance(kb.get(k), int) for k in claves) else None


def lee_despliegue(f: pathlib.Path) -> tuple[dict | None, str | None]:
    """El desenlace del ultimo despliegue (deploy-coinalyze write_result), «en-curso» si no ha acabado (open_result), o (None, causa)."""
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, f"no existe {f}"
    except (OSError, ValueError) as e:
        return None, f"no puedo leer {f} ({type(e).__name__})"
    if not isinstance(r, dict) or r.get("resultado") not in ("ok", "revertido", "critico", "en-curso") or not r.get("ts") \
            or r["resultado"] == "en-curso" and not getattr(_hora(r["ts"]), "tzinfo", None):
        return None, f"{f} sin un resultado legible"
    return r, None


async def lee_ojos(entorno: dict, http: httpx.AsyncClient) -> dict:
    """Lo que miran los ojos (el contrato de problemas(ojos=...)): {"api": True|False|None, "healthz": dict|None,
    "causa_api": str|None, "unidades": {u: systemctl show (SHOW)|None}, "host": lee_meminfo|None, "despliegue": dict|None,
    "causa_despliegue": str|None}. None: no se pudo leer."""
    api, healthz, causa = await pregunta_api(entorno, http)
    despliegue, causa_despliegue = lee_despliegue(DESPLIEGUE)
    return {"api": api, "healthz": healthz, "causa_api": causa, "unidades": {u: _systemctl_show(u, *SHOW) for u in UNIDADES},
            "host": lee_meminfo(MEMINFO), "despliegue": despliegue, "causa_despliegue": causa_despliegue}


# VIG-1 · LAS FUENTES INFORMATIVAS QUE CALLAN. healthz no pone degraded por orderflow, libro ni derivados* (una bolsa callada
# no deshace un despliegue) y fallan_healthz() tampoco las mira: una bolsa podia llevar dos dias muerta sin que nadie lo
# dijera. Aqui se juzga cada serie (servicio, venue, activo) por su ultima lectura BUENA (informativas.lee_fuentes), nunca por
# el latido. Umbrales (P5: aqui, una vez), y valen incluidos:
#   30 min   la cinta (orderflow) o el libro ENTEROS: todas sus series calladas a la vez       60 min  lo demas, entero
#   180 min  una parte: un activo, una bolsa, o varias sin ser todas. Desde el telefono el dueno no puede hacer nada con ella
#            (13 mensajes en 15 dias, medido en la auditoria). Por su latido (sin permiso, o sin tabla) «degraded» no dice si es
#            una bolsa o todas: es una parte, salvo que el latido mismo se haya parado
#   JUNTAS   lo que cae con menos de esto de diferencia es UNA caida: un aviso, y otro cuando ha vuelto todo (si a los JUNTAS
#            de volver lo primero aun falta algo, se dice lo que vuelve y lo que sigue). Una parte que cae a la vez que otra
#            fuente entera no va en su aviso: espera a sus 180
# No es un aviso nuevo (ya hay otro que lo cuenta):
#   - mientras esten en pie «base», «unidad:coinalyze-<servicio>» u «orderflow» (la cinta entera parada: 5 min). Si aquel se
#     resuelve y la fuente sigue callada, su plazo cuenta desde ahi
#   - la caida que empezo a menos de CONOCIDA de un despliegue revertido o critico (el ts de ultimo-despliegue.json, su
#     final; el que acaba «ok» no tiene otro aviso y no calla nada) o con la maquina
#     apagada: desde la ultima pasada anterior al arranque hasta CONOCIDA despues de el. Sale en /estado y en el parte
# La caida entera que cabe entre dos pasadas se ve en las filas y se dice al volver, en un solo mensaje.
# La cobertura de un minuto se escribe hasta FUENTE_TARDE despues de que empiece: para lo que sigue callado, los 30 min se
# cuentan hasta ahora menos eso. Si no, un corte de 29 min saldria como de 30 en la pasada que cae antes de que se escriba.
FUENTE_MIN = {"orderflow": 30, "libro": 30}
FUENTE_TARDE = timedelta(minutes=3)
FUENTE_MIN_RESTO = 60
FUENTE_PARTE = timedelta(minutes=180)
JUNTAS = CONOCIDA = timedelta(minutes=10)
OLVIDO = timedelta(days=30)  # una fuente sin una lectura buena en esto (retirada) deja de seguirse
PASADA = timedelta(minutes=5)  # el timer
INIT = pathlib.Path("/proc/1/stat")


def umbral_entera(servicio: str) -> timedelta:
    return timedelta(minutes=FUENTE_MIN.get(servicio, FUENTE_MIN_RESTO))


def fuentes_enteras(ahora: datetime, silencios: dict) -> dict:
    """{servicio: [(desde, hasta)]}: los ratos en que callaron TODAS sus series a la vez. silencios: {serie: [(desde, hasta)]},
    con hasta = ahora si sigue callada; una serie sin silencios, con su lista vacia. Las series de un servicio se escriben en la
    misma tanda: si una ya volvio, de las que siguen se sabe hasta ahi."""
    out: dict = {}
    for s, ratos in silencios.items():
        antes = out.get(_servicio(s), [(datetime.min.replace(tzinfo=UTC), ahora)])
        out[_servicio(s)] = [(max(a, c), min(b, d)) for a, b in antes for c, d in ratos if max(a, c) < min(b, d)]
    return out


def lee_arranque(ahora: datetime) -> datetime | None:
    """Cuando arranco la maquina: ahora menos lo que lleva vivo PID 1 (como tools/vigia143.py: 140 tambien es un
    contenedor), o None si no se puede leer."""
    try:
        tics = int(INIT.read_bytes().rpartition(b")")[2].split()[19])
        return ahora - timedelta(seconds=max(time.clock_gettime(time.CLOCK_BOOTTIME) - tics / os.sysconf("SC_CLK_TCK"), 0))
    except (OSError, ValueError, IndexError, OverflowError):
        return None


def _visto(serie: str, ahora: datetime) -> datetime:
    """Hasta cuando se sabe que una serie sigue callada."""
    return ahora - FUENTE_TARDE if serie.split(" ")[0] in FUENTE_MIN else ahora


def _servicio(serie: str) -> str:
    return serie.split(" ")[0]


def _memoria(previa) -> dict:
    """El estado de las fuentes tal como sale de estado.json (o de bot_estado); lo que no tiene su forma se descarta."""
    p = previa if isinstance(previa, dict) else {}
    horas = {c: {k: t for k, x in p[c].items() if (t := hora_iso(x))} if isinstance(p.get(c), dict) else {}
             for c in ("ultimas", "leidos", "cubre", "conocidas")}
    caidas = []
    for c in p["caidas"] if isinstance(p.get("caidas"), list) else []:
        if isinstance(c, dict) and isinstance(c.get("series"), dict) and isinstance(c.get("vueltas"), dict):
            caidas.append({k: {s: t for s, x in c[k].items() if (t := hora_iso(x))} for k in ("series", "vueltas")}
                          | {"avisada": hora_iso(c.get("avisada"))})
    return horas | {"caidas": caidas}


def desde_fuentes(ahora: datetime, m: dict) -> dict:
    """{servicio: desde cuando leerlo}: FUENTES_VENTANA antes de la ultima vez que se leyo, para que no quede nada sin ver."""
    return {s: max(ahora - FUENTES_ATRAS, min(ahora, m["leidos"].get(s, ahora - FUENTES_ATRAS)) - FUENTES_VENTANA) for s in FUENTES_SQL}


def sigue_fuentes(ahora: datetime, m: dict, lectura: dict | None, tapados: set, despliegue: datetime | None = None,
                  apagon: tuple[datetime, datetime] | None = None) -> dict:
    """El estado de las fuentes tras esta pasada: las ultimas lecturas buenas y las caidas por contar. Pura. m: _memoria();
    lectura: lee_fuentes(), None si no se pudo; tapados: los servicios que otro aviso en pie ya cuenta; despliegue: el ts del
    ultimo; apagon: (ultima pasada antes del arranque, arranque)."""
    ult, caidas = dict(m["ultimas"]), [c | {"series": dict(c["series"]), "vueltas": dict(c["vueltas"])} for c in m["caidas"]]
    cubre = {s: t for s, t in m["cubre"].items() if ahora - t < FUENTES_ATRAS} | dict.fromkeys(tapados, ahora)
    if lectura is None:
        return m | {"cubre": cubre}
    latidos = por_latido(lectura)
    vistos = {*lectura["filas"], *latidos}
    series = lectura["series"] | {s: {"primera": t, "ultima": min(t, ahora), "huecos": []} for s, (ok, t) in latidos.items() if ok}
    # sin pasadas recientes, el latido que se ve ahora no dice que callara entre medias (las filas si)
    a_ciegas = ahora - m["leidos"].get(LATIDOS, ahora - OLVIDO) > 3 * PASADA
    cerrados = []  # (serie, desde, hasta): los huecos acabados desde la pasada anterior
    for s, x in series.items():
        antes = ult.get(s)
        if antes is not None and not (s in latidos and a_ciegas):
            nuevos = [(a, b) for a, b in x["huecos"] if a >= antes]
            if x["primera"] - antes >= SIN_LECTURA:
                nuevos.insert(0, (antes, x["primera"]))
            cerrados += [(s, a, b) for a, b in nuevos]
        ult[s] = max(antes or x["ultima"], x["ultima"])
    # lo que ya no se espera: el contrato vencido, lo retirado, y la fuente que ahora se lee de otra manera (filas o latido)
    fuera = {s for s, t in ult.items() if ahora - t >= OLVIDO or ((v := vence(s)) and v <= ahora)
             or (_servicio(s) in vistos and (" " in s) == (_servicio(s) in latidos))}
    ult = {s: t for s, t in ult.items() if s not in fuera}
    cerrados = [c for c in cerrados if c[0] not in fuera]
    silencios: dict = {s: [] for s in ult if _servicio(s) in vistos}
    for s, a, b in cerrados:
        if s not in latidos:  # el hueco ya cerrado de un latido no dice si callaba el proceso o una bolsa
            silencios[s].append((a, b))
    for s, ratos in silencios.items():  # de un latido cuenta su hora, diga ok o no: parado, no queda ninguna bolsa
        if ahora - (a := latidos[s][1] if s in latidos else ult[s]) >= SIN_LECTURA:
            ratos.append((a, ahora))
    enteras = fuentes_enteras(ahora, silencios)
    abiertas = set()
    for c in caidas:
        c["series"] = {s: t for s, t in c["series"].items() if s not in fuera}
        for s, desde in c["series"].items():
            if s in c["vueltas"]:
                continue
            if ult.get(s, desde) > desde:
                c["vueltas"][s] = next((b for x, a, b in cerrados if x == s and a >= desde), ult[s])
                cerrados = [(x, a, b) for x, a, b in cerrados if x != s or a > desde]
            else:
                abiertas.add(s)

    def conocida(s: str, desde: datetime) -> bool:
        return (m["conocidas"].get(s) == desde or (despliegue is not None and abs(desde - despliegue) < CONOCIDA)
                or (apagon is not None and apagon[0] - PASADA <= desde < apagon[1] + CONOCIDA))

    conocidas = {s: t for s, t in ult.items() if conocida(s, t)}

    def calla(s: str, a: datetime, b: datetime | None) -> timedelta:
        """Lo que cuenta de un silencio: sin lo que tapo otro aviso y, si sigue, hasta donde se sabe."""
        return (b if b and b < ahora else _visto(s, ahora)) - max(a, cubre.get(_servicio(s), a))

    def entera(s: str, a: datetime, b: datetime | None, minimo: timedelta) -> bool:
        """El silencio de la serie abarca un rato de su fuente entera callada de `minimo` o mas."""
        return any(a <= i and f <= (b or ahora) and calla(s, i, f) >= minimo for i, f in enteras.get(_servicio(s), ()))

    # candidatas: lo callado ahora y lo que ya volvio. «cumple»: paso su umbral, el de su fuente entera o el de una parte
    posibles = [(s, t, None) for s, t in ult.items() if _servicio(s) in vistos and s not in abiertas and ahora - t >= SIN_LECTURA]
    posibles = [p for p in posibles + cerrados if not conocida(p[0], p[1]) and (cubre.get(_servicio(p[0])) or p[1]) < (p[2] or ahora)]
    posibles.sort(key=lambda p: (p[1], p[0]))
    cumplen = [(s, a) for s, a, b in posibles if calla(s, a, b) >= FUENTE_PARTE or entera(s, a, b, umbral_entera(_servicio(s)))]
    # con la que cumple van las que cayeron con ella: las de una fuente entera, y las partes a las que les faltan < JUNTAS
    posibles = [p for p in posibles if (p[0], p[1]) in cumplen or calla(*p) > FUENTE_PARTE - JUNTAS or entera(*p, timedelta(0))]
    while cumplen:
        t0 = cumplen[0][1]
        juntas = [p for p in posibles if abs(p[1] - t0) < JUNTAS]
        caidas.append({"series": {s: a for s, a, _ in juntas}, "vueltas": {s: b for s, _, b in juntas if b}, "avisada": None})
        posibles = [p for p in posibles if p not in juntas]
        dentro = {(s, a) for s, a, _ in juntas}
        cumplen = [c for c in cumplen if c not in dentro]
    leidos = [*lectura["filas"], *([] if LATIDOS in lectura["sin_leer"] else [LATIDOS])]
    return {"ultimas": ult, "leidos": m["leidos"] | dict.fromkeys(leidos, ahora), "cubre": cubre, "conocidas": conocidas,
            "caidas": [c for c in caidas if c["series"]]}


def _dura(d: timedelta) -> str:
    n = int(d.total_seconds() // 60)
    return f"{n} min" if n < 120 else f"{n // 60} h {n % 60} min"


def avisos_fuentes(ahora: datetime, m: dict) -> list[tuple[str, dict]]:
    """[(texto, el estado si llega)] de lo que falta por decir. Pura. Un mensaje para lo que cayo y otro para lo que volvio."""
    out, todas = [], m["ultimas"]

    def linea(series: dict, vueltas: dict) -> str:
        if faltan := {s: t for s, t in series.items() if s not in vueltas}:
            series = faltan
        desde = min(series.values())
        if faltan:
            return (f"- {nombra_series(series, todas)}: sin lectura buena desde las {hora_cdmx(desde, ahora)},"
                    f" hace {_dura(ahora - desde)}")
        hasta = max(vueltas[s] for s in series)
        return (f"- {nombra_series(series, todas)}: {_dura(hasta - desde)} sin lectura buena, de las {hora_cdmx(desde, ahora)}"
                f" a las {hora_cdmx(hasta, ahora)}")

    nuevas = [c for c in m["caidas"] if c["avisada"] is None]
    if nuevas:
        enteras = [c for c in nuevas if c["series"].keys() <= c["vueltas"].keys()]  # ya volvio todo: un solo aviso
        vivas = [c for c in nuevas if c not in enteras]
        texto = "FUENTES DE DATOS de 140 · ALERTA\n" + "\n".join(linea(c["series"], c["vueltas"]) for c in vivas) if vivas else ""
        if enteras:
            texto += ("\n" if vivas else "FUENTES DE DATOS de 140 · ") + "cayeron y ya han vuelto:\n" + "\n".join(
                linea(c["series"], c["vueltas"]) for c in enteras)
        if vivas:
            texto += "\n(aviso una vez por caida; aviso otra cuando vuelvan)"
        m = m | {"caidas": [c | {"avisada": c["avisada"] or ahora} for c in m["caidas"] if c not in enteras]}
        out.append((texto, m))
    lineas, quedan = [], []
    for c in m["caidas"]:
        faltan = {s: t for s, t in c["series"].items() if s not in c["vueltas"]}
        vuelven = {s: t for s, t in c["series"].items() if s in c["vueltas"]}
        if not vuelven or (faltan and (c["avisada"] == ahora or ahora - min(c["vueltas"][s] for s in vuelven) < JUNTAS)):
            quedan.append(c)
            continue
        lineas.append(linea(vuelven, c["vueltas"]) + (f"; siguen sin lectura: {nombra_series(faltan, todas)}" if faltan else ""))
        if faltan:
            quedan.append(c | {"series": faltan, "vueltas": {}})
    if lineas:
        out.append(("FUENTES DE DATOS de 140 · de vuelta\n" + "\n".join(lineas), m | {"caidas": quedan}))
    return out


def tapados_por(problemas_: dict, notificados: dict) -> set:
    """Los servicios informativos cuyo silencio ya cuenta otro aviso: la base, su unidad parada o la cinta entera."""
    claves = {*problemas_, *notificados}
    servicios = {*FUENTES_SQL, *INFORMATIVAS}
    return {s for s in servicios if "base" in claves or f"unidad:coinalyze-{s.split(':')[0]}" in claves
            or (s == "orderflow" and "orderflow" in claves)}


async def mira_fuentes(db, ahora: datetime, previo: dict, tapados: set, despliegue: dict | None, arranque: datetime | None) -> dict:
    """Lee las fuentes y devuelve su estado (sigue_fuentes). Sin base, lo de antes. estado.json perdido: lo que quedo en
    bot_estado, para no repetir ni perder un aviso."""
    previa, ts, lectura = previo.get("fuentes"), _hora(previo.get("ts")), None
    try:
        if db is not None and not isinstance(previa, dict):
            fila = await db.fetchval("SELECT estado FROM bot_estado WHERE clave = 'vigia'")
            fila = json.loads(fila) if isinstance(fila, str) else fila
            if isinstance(fila, dict):
                previa, ts = fila.get("fuentes"), _hora(fila.get("ts"))
        m = _memoria(previa)
        if db is not None:
            lectura = await lee_fuentes(db, ahora, desde_fuentes(ahora, m))
    except (TimeoutError, OSError, ValueError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
        print(f"CAUSA=VIGIA_FUENTES {nombra(e)}", flush=True)
        m = _memoria(previa)
    # un despliegue que acabo «ok» no da otro aviso, y el que sigue «en-curso» puede acabar asi: lo que calle con ellos, a su plazo
    d = _hora(despliegue.get("ts")) if despliegue and despliegue.get("resultado") in ("revertido", "critico") else None
    m = sigue_fuentes(ahora, m, lectura, tapados, d if d and d.tzinfo else None,
                      (ts, arranque) if ts and arranque and ts < arranque else None)
    # sin base ya lo dice su aviso («base»): aqui solo lo que fallo con ella contestando
    return m | {"sin_leer": lectura["sin_leer"] if lectura else {} if db is None else dict.fromkeys(FUENTES_SQL, "fallo la lectura")}


async def pasada(entorno: dict, http: httpx.AsyncClient, unidad: dict | None, conecta, estado_f: pathlib.Path,
                 ahora: datetime | None = None, disco_libre: int | None = None, respaldo: dict | None = None,
                 nodo: dict | None | bool = False, recupera: dict | None | bool = False, orderflow: bool = False,
                 ojos: bool = False, disco: dict | None | bool = False, fuentes: bool = False,
                 arranque: datetime | None = None, cinta: dict | None | bool = False) -> dict:
    """Una pasada del interruptor. conecta(): la conexion a la base (o lanza). Devuelve lo que publica. disco_libre,
    respaldo, disco y nodo los lee principal() (disco_raiz, unidad_respaldo, mide_disco, lee_nodo); a None, sin juzgar;
    nodo a False (o cualquier otra cosa que no sea dict ni None), no se mira. orderflow: mirar
    si el colector de order-flow escribe (si no se puede leer, sin juzgar: no da la base por caida). ojos: mirar ademas
    healthz, la API, las UNIDADES, la memoria y el ultimo despliegue (lee_ojos). fuentes: mirar ademas las informativas
    (mira_fuentes); arranque: cuando arranco la maquina (lee_arranque), para lo que cayo con ella apagada. cinta: lo de lee_cinta(),
    que se publica tal cual (lo juzga ademas K138)."""
    ahora = ahora or datetime.now(UTC)
    previo = lee_estado(estado_f)
    notificados = reparte_externo(previo.get("notificados", {}) if isinstance(previo.get("notificados"), dict) else {})
    informes = entorno.get("BOT_INFORMES") or "/var/lib/coinalyze-bot/informes"
    sem = semana_iso(ahora)
    falla = pathlib.Path(informes, f"{sem}.falla")
    db, base_error, latido, parte_hoy, informe_semana, bybit = None, None, None, False, False, None
    try:
        db = await conecta()
        latido = await db.fetchval("SELECT ts FROM bot_estado WHERE clave = 'bot'")
        b = await db.fetchval("SELECT estado->'bybit' FROM bot_estado WHERE clave = 'bot'")
        try:
            bybit = json.loads(b) if isinstance(b, str) else b
        except ValueError:
            bybit = None
        if isinstance(bybit, dict):  # (remate 8: sin ningun tic, cuenta desde el arranque)
            bybit = bybit | {"arranque": await db.fetchval("SELECT estado->>'arranque' FROM bot_estado WHERE clave = 'bot'")}
        parte_hoy = await db.fetchval("SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'parte' AND (ts AT TIME ZONE 'UTC')::date = $1)",
                                      ahora.date())
        informe_semana = await db.fetchval("SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'informe' AND detalle->>'semana' = $1 AND enviada)", sem)
    except (TimeoutError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
        base_error = nombra(e)
    vistos = await lee_ojos(entorno, http) if ojos else None
    memoria = recuerda(ahora, vistos, previo.get("ojos")) if vistos is not None else None
    mira_nodo = nodo is None or isinstance(nodo, dict)
    nodo_visto = recuerda_nodo(ahora, nodo, previo.get("nodo")) if mira_nodo else None
    of_visto: dict | None | bool = False
    if orderflow and db is not None and not base_error:
        try:
            of_visto = {"ultimo": await db.fetchval(ORDERFLOW_SQL)}
        except (TimeoutError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            of_visto = None
            print(f"CAUSA=VIGIA_ORDERFLOW {nombra(e)}", flush=True)
    actuales = problemas(ahora, unidad, entorno.get("MONITOR_SERVICE_RESULT"), base_error, latido, parte_hoy, informe_semana,
                         falla.read_text(encoding="utf-8").strip()[:200] if falla.exists() else None,
                         int(entorno.get("VIGIA_LATIDO_MIN") or LATIDO_MIN), bybit, disco_libre, respaldo, nodo,
                         pathlib.Path(informes, "APAGADO").exists(), recupera, of_visto, vistos, memoria, disco, nodo_visto, cinta)
    llegados = set()  # de los avisados con fecha que ya no salen, cuales llegaron de verdad (tarde)
    for k in [k for k in notificados if k.startswith(CON_FECHA) and k not in actuales]:
        if db is None or base_error:
            break
        try:
            tipo, cuando = k.split(":", 1)
            sql = ("SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'parte' AND (ts AT TIME ZONE 'UTC')::date = $1::date)" if tipo == "parte"
                   else "SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'informe' AND detalle->>'semana' = $1 AND enviada)")
            if await db.fetchval(sql, datetime.strptime(cuando, "%Y-%m-%d").date() if tipo == "parte" else cuando):
                llegados.add(k)
        except (ValueError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            base_error = nombra(e)
    if memoria is not None:
        notificados = repite(ahora, notificados, actuales, memoria["avisado"])
    nuevos, resueltos, caducados = transicion(notificados, actuales, base_error is not None, frozenset(llegados),
                                              inciertos(notificados, sin_juzgar(
                                                  ahora, latido, bybit, int(entorno.get("VIGIA_LATIDO_MIN") or LATIDO_MIN),
                                                  disco_libre, respaldo, nodo, recupera, of_visto, vistos, disco, nodo_visto, cinta)))
    token, chat = entorno.get("TELEGRAM_BOT_TOKEN"), entorno.get("TELEGRAM_OUTPUT_CHAT_ID") or entorno.get("TELEGRAM_CHAT_ID")
    envio = previo.get("envio", {"ok": None, "ts": None})
    for tipo_msg, texto in mensajes(nuevos, resueltos, notificados, caducados):
        ok = False
        if token and chat:
            try:
                ok = await Telegram(token, chat, http).manda(texto)
            except httpx.HTTPError as e:
                print(f"CAUSA=VIGIA_TELEGRAM {type(e).__name__}", flush=True)
        else:
            print("CAUSA=VIGIA_SIN_CANAL faltan TELEGRAM_BOT_TOKEN y TELEGRAM_OUTPUT_CHAT_ID/TELEGRAM_CHAT_ID del puente", flush=True)
        envio = {"ok": ok, "ts": ahora.isoformat()}
        print(f"aviso {'enviado' if ok else 'NO enviado'}: {texto.splitlines()[0]}", flush=True)
        if not ok:
            break  # lo no avisado se queda fuera de notificados: se reintenta en la siguiente pasada
        if tipo_msg == "alerta":
            notificados |= nuevos
        else:
            fuera = resueltos if tipo_msg == "resuelto" else caducados
            notificados = {k: v for k, v in notificados.items() if k not in fuera}
        # lo avisado va al fichero ANTES de tocar la base: en 140 (2026-10-24) el registro del aviso no entraba (SQL_ASCII),
        # la pasada moria sin guardar y el aviso se repetia cada 5 min
        escribe_estado(estado_f, js({**previo, "notificados": notificados, "envio": envio}))
        await en_la_base(db, B.evento_vigia(db, js({"texto": texto})))
    calladas = None
    if fuentes:
        calladas = await mira_fuentes(None if base_error else db, ahora, previo, tapados_por(actuales, notificados),
                                      (vistos or {}).get("despliegue"), arranque)
        for texto, si_llega in avisos_fuentes(ahora, calladas):
            ok = False
            if token and chat:
                try:
                    ok = await Telegram(token, chat, http).manda(texto)
                except httpx.HTTPError as e:
                    print(f"CAUSA=VIGIA_TELEGRAM {type(e).__name__}", flush=True)
            envio = {"ok": ok, "ts": ahora.isoformat()}
            print(f"aviso {'enviado' if ok else 'NO enviado'}: {texto.splitlines()[0]}", flush=True)
            if not ok:
                break  # la caida se queda sin avisar en el estado: se reintenta en la siguiente pasada
            calladas = si_llega
            escribe_estado(estado_f, js({**previo, "notificados": notificados, "envio": envio, "fuentes": _guarda(calladas)}))
            await en_la_base(db, B.evento_vigia(db, js({"texto": texto})))
    publica = {"ts": ahora.isoformat(), "problemas": actuales, "notificados": notificados, "envio": envio,
               "canal": "puente" if token and chat else "sin canal",
               "sin_juzgar": sin_leer(disco_libre, respaldo, nodo, recupera, of_visto, vistos, ahora, disco, nodo_visto, cinta)}
    if cinta is None or isinstance(cinta, dict):
        publica["cinta"] = cinta
    if calladas is not None:
        publica["fuentes"] = _guarda(calladas)
        publica["sin_juzgar"] |= {f"fuentes:{s}": f"fuentes: no pude leer {'los' if s == LATIDOS else 'las lecturas de'} {s} ({c})"
                                  for s, c in calladas["sin_leer"].items()}
    if mira_nodo:  # desde cuando cuenta nodo_mudo si el fichero calla (recuerda_nodo)
        publica["nodo"] = {"visto": nodo_visto}
    if memoria is not None:  # y cuando se aviso cada despliegue en pie (repite)
        publica["ojos"] = memoria | {"avisado": {k: ahora.isoformat() if k in nuevos else memoria["avisado"].get(k) or ahora.isoformat()
                                                 for k in notificados if k.startswith("despliegue:")}}
    for texto in publica["sin_juzgar"].values():
        print(f"sin juzgar: {texto}", flush=True)
    escribe_estado(estado_f, js(publica))
    if db is not None:
        await en_la_base(db, B.estado_vigia(db, ahora, js(publica)))
        await db.close()
    return publica


def _guarda(m: dict) -> dict:
    """El estado de las fuentes para estado.json: las horas, en ISO."""
    def iso(x):
        return {k: iso(v) for k, v in x.items()} if isinstance(x, dict) else [iso(v) for v in x] if isinstance(x, list) \
            else x.isoformat() if isinstance(x, datetime) else x
    return iso({k: v for k, v in m.items() if k != "sin_leer"})


async def en_la_base(db, escritura) -> None:
    """Una escritura del interruptor (la llamada a app/datos/bot.py, sin esperar) que, si falla, se dice
    (CAUSA=VIGIA_BASE) y no lo tumba: su trabajo es avisar."""
    if db is None:
        escritura.close()
        return
    try:
        await escritura
    except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
        print(f"CAUSA=VIGIA_BASE {nombra(e, 160)}", flush=True)


async def principal():
    dsn = os.environ.get("BOT_PG_DSN") or "postgresql:///coinalyze?host=/var/run/postgresql&user=coinalyze-ai"
    carpeta = pathlib.Path(os.environ.get("STATE_DIRECTORY") or "/var/lib/coinalyze-bot-vigia")
    async with httpx.AsyncClient() as http:
        ahora, uso = datetime.now(UTC), disco_raiz()
        p = await pasada(dict(os.environ), http, unidad_bot(), lambda: asyncpg.connect(dsn, timeout=10, server_settings={"application_name": "bot-vigia"}),
                         carpeta / "estado.json",
                         ahora, disco_libre=uso.free if uso else None, respaldo=unidad_respaldo(), nodo=lee_nodo(),
                         recupera=lee_recupera(), orderflow=True, ojos=True,
                         disco=mide_disco(carpeta / "disco.jsonl", ahora, uso), fuentes=True, arranque=lee_arranque(ahora),
                         cinta=lee_cinta())
    print(linea_diario(p), flush=True)


def linea_diario(p: dict) -> str:
    """La linea de cada pasada en el diario; sin API_INTERNAL_TOKEN lo dice (P19): healthz y api, sin juzgar."""
    sin_token = SIN_TOKEN in str((p.get("sin_juzgar") or {}).get("api"))
    calladas = sorted({s for c in (p.get("fuentes") or {}).get("caidas", []) for s in c["series"] if s not in c["vueltas"]})
    return (f"vigia: {len(p['problemas'])} problema(s) {sorted(p['problemas'])} · avisados {sorted(p['notificados'])}"
            + (f" · fuentes sin lectura buena: {nombra_series(calladas, calladas)}" if calladas else "")
            + (" · sin API_INTERNAL_TOKEN: healthz y api sin juzgar" if sin_token else ""))


if __name__ == "__main__":
    asyncio.run(principal())

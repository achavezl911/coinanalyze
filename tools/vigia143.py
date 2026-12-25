"""VIGIA 143 (fase 1 · T5 B · P14): quien vigila no vive solo donde vive lo vigilado. Cada 5 min (coinalyze-vigia143.timer)
juzga la serie de healthz que 143 YA capta y avisa por Telegram con credenciales PROPIAS de 143. No pregunta a 140: lee
SOLO la serie.

CONTRATO (P1)
  Entrada: harness/estado/healthz-serie.jsonl, escrita por harness/bin/capta-healthz (un minuto = una linea
    {"t": "<iso>Z", "h": <cuerpo de /api/healthz>}). Formas: h con "status" = RESPUESTA de healthz; h vacio ('"h":}')
    o {"error": "sin respuesta"} = SIN RESPUESTA; cualquier otro cuerpo (p. ej. un 502 HTML de nginx, guardado tal
    cual) = NO_HEALTHZ: 140 contesta pero no da healthz; cuenta como respuesta no-ok (healthz_largo), no como mudo;
    linea sin "t" legible = ILEGIBLE: ni alarma ni tranquiliza (P2).
  Claves (UMBRALES, una sola definicion, P5; todas disparan al PASAR el umbral, el umbral justo no):
    140_mudo       mas de 10 min sin una RESPUESTA de healthz
    vigia_parado   el latido "vigia" de informative_services, con su edad + la de la muestra, pasa su max_age_seconds
                   (el umbral es el de 140, app/api.py:4189 VIGIA_MAX_AGE_S = 900 s, y llega en la propia linea), o falta
    healthz_largo  status distinto de "ok" (o no_healthz) en todas las respuestas de mas de 30 min seguidos
    captura_parada la serie no avanza en mas de 10 min (o no existe): el fallo es de 143, y entonces las tres de 140
                   salen en sin_juzgar
    fuera_nodo     la ultima pasada OK de harness/estado/copia-fuera.tsv (T2, tools/copia_fuera.py) tiene mas de OK_MAX
                   (4 d, el de copia_fuera.py, el mismo que K126 b); sin ninguna OK, si el registro tiene mas de 4 d. Sin
                   el fichero, o sin una OK en un registro de menos de 4 d: sin_juzgar
    verify_noche   la ultima tabla TERMINADA de harness/estado/noche/ o de /var/lib/coinalyze-verify-noche/ (la constancia
                   de root de un rc=ARBOL) (T18b, tools/verify_noche.py, que trae el formato) acabo (fin=) hace mas de
                   27 h, o su rc no es 0 ni 1 (124 = tope, ARBOL = no era la copia de root). Sin ninguno de los dos
                   directorios o sin ninguna tabla: sin_juzgar. Los .parcial no cuentan
    copia_vieja    el commit de la copia con la que corrio esa tabla (head=) NO es la punta (HEAD) de /srv/coinanalyze/repo
                   (el operador la alinea a main tras cada merge) Y esa punta tiene mas de 3 d (fecha del commit):
                   instalacion olvidada. Con main quieto y la copia al dia, nada. Sin poder leer la punta, o sin tabla
                   de verify (sin directorio, sin ninguna terminada o sin poder leerla: Z5-25): sin_juzgar.
                   La punta es un DATO de devops: solo decide esta alarma; nada de repo/ se ejecuta (lee_punta)
    sin_medir:<check>  (CER-2) ese check de verify salio NOMED en las ultimas NOCHES_MUDAS (3) noches con tabla. No cuenta la
                   fila que empieza por SIN OCASION (sin algo que ocurra no se puede medir, y lo dice), ni calla quien este en
                   harness/checks/nomed-explicados.tsv hasta su fecha (las columnas de rojos-explicados.tsv): ese, sin_juzgar.
                   Una noche con rc=ARBOL no cuenta; a una de rc=124 pueden faltarle checks: del que falta, se mira la de antes
    reloj          (CER-2) la hora de 143, que es la del nodo y la de 140 (son contenedores del mismo), puede ir desviada mas de 2 s:
                   el error maximo que da el nucleo (adjtimex, solo leer). Es una cota y no una medida: vuelve a casi cero
                   cada vez que el servicio de hora la corrige y sin el crece 0,5 ms por segundo, asi que pasa de 2 s a la hora larga de no
                   corregirse. En los 10 min tras un arranque o sin poder leerlo: sin_juzgar
    serie_ilegible (CTL1 F3) PASADAS_CIEGAS (3) pasadas seguidas sin poder leer la serie (existe y no se deja: permisos, disco). Las
                   cuatro de arriba van a sin_juzgar mientras tanto, y eso no lo ve nadie: se dice una vez, y otra al volver
    unidad_fallo:<u>  (L17) para cada unidad de UNIDADES (las de 143 que instala deploy/143/instala.sh, menos este
                   vigia y, desde 2026-12-21, menos coinalyze-bot-semanal, APAGADO por el dueno): su ultima corrida acabo en failed (ActiveState=failed, o inactive con Result distinto de
                   success) y la racha de fallos empezo (InactiveEnterTimestamp del PRIMER fallo que el vigia vio tras
                   la ultima pasada buena) hace mas de 10 min por el reloj del vigia. Mientras corre (activating...)
                   systemd ya dice Result=success: manda lo que el vigia recuerda
    unidad_vieja:<u>  la ultima pasada BUENA de <u> (su InactiveEnterTimestamp con Result=success, o la que el vigia
                   recuerda) acabo hace mas de 2 x periodo + margen (UNIDADES). Sin ninguna buena conocida: si hay
                   corridas (fallidas o en curso), cuando la primera de ellas ya pasa el tope, y si no se puede fechar,
                   sin_juzgar; si NUNCA corrio (sin InactiveExitTimestamp desde el arranque y nada en la memoria),
                   cuando su timer lleva activo (ActiveEnterTimestamp del .timer) mas de periodo + margen; un .timer
                   inactivo o una unidad no cargada (LoadState) es unidad_vieja al momento.
                   L17-R3: con una corrida EN CURSO que arranco hace 10 min o menos (EN_CURSO_MAX) y la anterior acabada
                   (InactiveEnterTimestamp) dentro del tope, sin_juzgar: ni salta ni se resuelve, porque systemd ya borro
                   el resultado de la anterior. Ese silencio tiene fin: si el ultimo resultado que el vigia vio de <u> (o,
                   si no vio ninguno, el fin de la primera corrida que se le escapo) tiene mas de 2 x tope, salta y dice
                   que no se ha podido ver el resultado de ninguna pasada desde entonces. Una corrida de mas de 10 min
                   se juzga como siempre. Si hubo corridas que el vigia no vio acabar, los textos lo dicen
                   L17-R4: tras un arranque de 143 systemd no guarda nada de las corridas anteriores, y alguna pudo acabar
                   sin verse: los textos dicen que pudo haberla. Sin ningun resultado visto desde el arranque, la edad de
                   unidad_fallo (y la de los 2 x tope) cuenta desde el arranque, con el mismo tope, y unidad_vieja salta
                   con la ultima buena a mas del tope y el arranque a mas de TRAS_ARRANQUE (o del tope, si es menor); hasta
                   entonces, sin_juzgar. El arranque se reconoce por su identidad (lee_arranque), no por la hora
                   Lectura (L17-R1): el vigia NO llama a systemctl (en 143 el bus del sistema rechaza el uid dinamico,
                   medido). La FOTO la saca el ExecStartPre=-+ de deploy/143/coinalyze-vigia143.service: root, sin bus
                   (socket privado de PID 1), `systemctl show --no-pager --timestamp=unix -p <PROPS> <NOMBRES>` con las
                   16 unidades escritas a mano, tras esperar (hasta 24 s) a que acabe una corrida de libretas en curso
                   (en curso, systemd ya dice Result=success; L17-R3: su timer sale 2 min 30 s antes que este), a FOTO
                   (RuntimeDirectory 0700 del usuario dinamico: solo la lee este vigia). foto() la juzga: ausente,
                   ilegible, vacia, de mas de 1 MiB, no UTF-8, cortada (sin el \n final, o un bloque o propiedad de
                   las 16 que falta) o VIEJA (su mtime, que pone root al escribirla, mas de 2 min antes del reloj del
                   vigia, o mas de 1 min despues): las 16 claves a sin_juzgar, nunca resueltas. Dentro de una foto
                   entera, una marca que no es @<segundos UTC> o un estado desconocido: las dos claves de esa unidad
  Estado: <STATE_DIRECTORY>/estado.json {"notificados": {clave: texto}, "unidades": {u: {"exito": iso, "fallo_desde":
    iso, "visto": iso, "sin_ver": iso, "reinicio": iso}}, "arranque": identidad} (cada marca, solo si la hay: ver _memoria),
    solo lo escribe este programa y solo tras entregar el aviso (un envio fallido se reintenta en la pasada siguiente).
    CTL1 F3: los avisos van en mensajes de TEXTO_MAX caracteres como mucho, los que hagan falta, y solo se apunta lo que iba en
    uno entregado; lo demas se reintenta. "sin_serie": las pasadas seguidas que lleva sin poder leer la serie.
    Uno ilegible: se empieza de cero. "arranque" (L17-R4) es el de 143 en la ultima pasada guardada (lee_arranque); uno
    distinto, o un estado sin el (de antes de L17-R4): pudo haber corridas sin ver.
    "unidades" es lo que el vigia vio de cada unidad (systemd solo guarda la ULTIMA corrida, y nada tras un reinicio).
  Salida: rc 0 pasada hecha; rc 1 aviso no entregado o faltan las variables (la unidad queda en failed, P19).
  Entorno (de /etc/coinalyze-143/aviso.env, 600 root, lo pone el dueno): TELEGRAM_BOT_TOKEN y TELEGRAM_OUTPUT_CHAT_ID o,
    si no hay, TELEGRAM_CHAT_ID (como app/bot/vigia.py:559). El token no se escribe nunca: ni log, ni argv, ni estado (P21).

Nucleo puro con el reloj de quien llama (P7): problemas(), fuera_nodo(), verify_noche(), foto(), unidades().
Deduplicacion: el patron transicion() del vigia de 140 (app/bot/vigia.py:346-358), sin importarlo: aquel trae asyncpg y
httpx y esto corre con el python del sistema (P8).
Uso: python3 -I tools/vigia143.py [--seco] [--serie F] [--estado F] [--copia-fuera F] [--noche D] [--noche-root D] [--repo D]
  [--unidades F]   (--seco: juzga y dice, no envia ni guarda estado; --unidades: otra foto de systemctl show, p. ej. una
  que el operador saca a mano como root con la misma orden de la unidad, o la de las pruebas)
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import importlib.util
import json
import os
import pathlib
import re
import resource
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, date, datetime, timedelta

SERIE = pathlib.Path("/srv/coinanalyze/harness/estado/healthz-serie.jsonl")
COPIA_FUERA = pathlib.Path("/srv/coinanalyze/harness/estado/copia-fuera.tsv")
NOCHE = pathlib.Path("/srv/coinanalyze/harness/estado/noche")
NOCHE_ROOT = pathlib.Path("/var/lib/coinalyze-verify-noche")
NOMED_EXPLICADOS = pathlib.Path(__file__).resolve().parents[1] / "harness/checks/nomed-explicados.tsv"
NOCHES_MUDAS, NOCHES_LEE = 3, 10
SIN_OCASION = "SIN OCASION"  # asi empieza lo que dice un check que no se puede medir si no ocurre algo antes
RELOJ_MAX_S = 2.0
PASADAS_CIEGAS = 3  # de 5 min: un cuarto de hora sin poder leer la serie
TEXTO_MAX = 4000  # Telegram admite 4096
REPO = pathlib.Path("/srv/coinanalyze/repo")
UMBRALES = {"140_mudo": timedelta(minutes=10), "healthz_largo": timedelta(minutes=30),
            "captura_parada": timedelta(minutes=10), "verify_noche": timedelta(hours=27),
            "copia_vieja": timedelta(days=3), "unidad_fallo": timedelta(minutes=10)}
# L17 (D1): las unidades de 143 que instala deploy/143/instala.sh (su UNITS), menos este vigia. UNA lista (P5):
# unidad -> (periodo de su timer, margen, de donde sale el periodo). margen = TimeoutStartSec de su .service (lo mas que
# systemd deja durar una corrida antes de matarla: la ultima puede acabar tan tarde) + AccuracySec de su timer (1 min por
# omision). unidad_vieja salta a 2 x periodo + margen de la ultima pasada BUENA; si nunca corrio, a periodo + margen
# desde que su timer arranco (tests/test_vigia143_unidades.py coteja periodo y margen con los ficheros).
_M = timedelta(minutes=1)
UNIDADES = {
    # sin TimeoutStartSec (oneshot: sin tope): margen = un periodo mas + AccuracySec=30s (:9); tope 15 min 30 s
    "coinalyze-libretas": (timedelta(minutes=5), timedelta(minutes=5, seconds=30),
                           "deploy/systemd/coinalyze-libretas.timer:8"),
    # 01:45Z y 13:45Z (:8 y :9): 12 h entre una y otra; TimeoutStartSec=3h; tope 27 h 1 min
    "coinalyze-copia-fuera": (timedelta(hours=12), timedelta(hours=3) + _M, "deploy/143/coinalyze-copia-fuera.timer:8"),
    # TimeoutStartSec=10min; tope 41 min
    "coinalyze-diario-cuarto": (timedelta(minutes=15), timedelta(minutes=10) + _M,
                                "deploy/143/coinalyze-diario-cuarto.timer:8"),
    # TimeoutStartSec=15min; tope 48 h 16 min
    "coinalyze-diario-dia": (timedelta(days=1), timedelta(minutes=15) + _M, "deploy/143/coinalyze-diario-dia.timer:8"),
    # TimeoutStartSec=12h; tope 14 d 12 h 1 min
    "coinalyze-k01b": (timedelta(days=7), timedelta(hours=12) + _M, "deploy/143/coinalyze-k01b.timer:8"),
    # 2026-12-21 (dueno): coinalyze-bot-semanal FUERA. instala.sh lo deja instalado pero APAGADO (disable --now) hasta que
    # el bot quede arreglado: un timer apagado seria unidad_vieja en cada pasada. Vuelve aqui (y a la linea de root de
    # deploy/143/coinalyze-vigia143.service) cuando se encienda el informe: periodo 7 d, TimeoutStartSec=45min (tope
    # 14 d 46 min), de deploy/143/coinalyze-bot-semanal.timer:7.
    # TimeoutStartSec=2h45min; tope 50 h 46 min
    "coinalyze-verify-noche": (timedelta(days=1), timedelta(hours=2, minutes=45) + _M,
                               "deploy/143/coinalyze-verify-noche.timer:10"),
    # CER-2: las dos copias diarias de lo que 140 poda (libro por minuto, flujo por minuto y por hora y velas de 4 h; liquidaciones por
    # suceso). Sin TimeoutStartSec; tardan 29 s y 2 s como mucho (2026-12-17 a 24): margen de 1 h. Tope 49 h 1 min, y el libro que
    # copia la primera dura 3 dias en 140: llega a tiempo de repetirla a mano
    "coin-copia-dato": (timedelta(days=1), timedelta(hours=1) + _M, "deploy/143/coin-copia-dato.timer:4"),
    "coin-liq-evento": (timedelta(days=1), timedelta(hours=1) + _M, "deploy/143/coin-liq-evento.timer:4"),
}
# L17-R1: la foto de systemctl show que escribe el ExecStartPre=-+ de deploy/143/coinalyze-vigia143.service (root). Las
# PROPS y los NOMBRES (en este orden) estan escritos a mano tambien en esa linea: tests/test_vigia143_foto.py los coteja.
FOTO = pathlib.Path("/run/coinalyze-vigia143/unidades.show")
BOOT_ID, INIT = pathlib.Path("/proc/sys/kernel/random/boot_id"), pathlib.Path("/proc/1/stat")  # L17-R4: lee_arranque
PROPS = ("Id", "LoadState", "ActiveState", "Result", "InactiveEnterTimestamp", "InactiveExitTimestamp",
         "ActiveEnterTimestamp")
NOMBRES = tuple(f"{u}.{s}" for u in UNIDADES for s in ("service", "timer"))
_TOPE_SALIDA = 1 << 20  # bytes de la foto
_FRESCA, _ADELANTO = timedelta(minutes=2), timedelta(minutes=1)  # foto: edad maxima y adelanto maximo de su mtime
_EN_CURSO = ("activating", "deactivating", "reloading", "refreshing")
EN_CURSO_MAX = timedelta(minutes=10)  # L17-R3: hasta aqui una corrida en curso calla unidad_vieja (el 10 min justo, tambien)
# Lo mas que espera unidad_vieja tras un arranque sin ver ningun resultado. La que mas puede tardar sana es verify-noche (sin
# Persistent): 24 h + 1 min + TimeoutStartSec=2h45min; k01b, de 7 d, es Persistent y recupera al arrancar la que se perdio
TRAS_ARRANQUE = timedelta(hours=27)
DE_140 = ("140_mudo", "vigia_parado", "healthz_largo")
TELEGRAM = "https://api.telegram.org"
_T = re.compile(rb'^\{"t":"([0-9TZ:.+-]+)"')


def _hora(x) -> datetime | None:
    try:
        d = datetime.fromisoformat(x.decode() if isinstance(x, bytes) else x)
    except (TypeError, ValueError, UnicodeDecodeError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def lee_linea(linea: bytes) -> tuple[datetime | None, str, dict | None]:
    """-> (t, forma, h); forma: respuesta | no_healthz | sin_respuesta | ilegible. El printf de capta-healthz pega el
    cuerpo crudo tras '"h":': vacio ('"h":}') o {"error": "sin respuesta"} = SIN RESPUESTA; HTML de nginx (502) u otro
    cuerpo que no es un healthz = 140 contesta pero NO da healthz (no_healthz); sin "t" legible = ilegible."""
    try:
        d = json.loads(linea)
        t, h = _hora(d["t"]), d["h"]
    except (ValueError, KeyError, TypeError):
        m = _T.match(linea)
        t = _hora(m.group(1)) if m else None
        if t is None:
            return None, "ilegible", None
        cuerpo = linea[m.end():].strip()
        return t, ("sin_respuesta" if cuerpo in (b',"h":}', b',"h":') else "no_healthz"), None
    if t is None:
        return None, "ilegible", None
    if isinstance(h, dict) and isinstance(h.get("status"), str):
        return t, "respuesta", h
    return t, ("sin_respuesta" if h == {"error": "sin respuesta"} else "no_healthz"), None


def _min(d: timedelta) -> str:
    return f"{int(d.total_seconds() // 60)} min"


def _vigia(ahora: datetime, t: datetime, h: dict) -> tuple[str | None, str | None]:
    """-> (problema, sin_juzgar) del latido 'vigia' de UNA respuesta."""
    v = [x for x in h.get("informative_services") or [] if isinstance(x, dict) and x.get("service") == "vigia"]
    if not v:
        return "vigia_parado: healthz no trae el latido 'vigia' (el vigia de 140 no publica)", None
    lag, tope = v[0].get("lag_seconds"), v[0].get("max_age_seconds")
    if v[0].get("status") == "ausente":
        return "vigia_parado: healthz dice que el vigia de 140 nunca latio ('ausente')", None
    if not isinstance(lag, (int, float)) or not isinstance(tope, (int, float)):
        return None, f"latido 'vigia' sin edad legible (status={v[0].get('status')!r})"
    edad = lag + (ahora - t).total_seconds()
    if edad > tope:
        return f"vigia_parado: el vigia de 140 no late hace {int(edad // 60)} min (tope {int(tope // 60)})", None
    return None, None


def problemas(ahora: datetime, lineas: list[bytes] | None) -> tuple[dict, dict]:
    """Nucleo puro. lineas = la serie (None: no se pudo leer el fichero). -> (problemas, sin_juzgar), clave -> texto."""
    if lineas is None:
        return {}, {k: "la serie no se pudo leer" for k in (*DE_140, "captura_parada")}
    vistas = []  # (t, forma, h) de la mas nueva a la mas vieja, hasta la ultima respuesta 'ok'
    ultima = None
    for linea in reversed(lineas):
        if not linea.strip():
            continue
        t, forma, h = lee_linea(linea)
        if t is None or t > ahora + timedelta(minutes=1):
            continue
        ultima = ultima or t
        vistas.append((t, forma, h))
        if forma == "respuesta" and h.get("status") == "ok":
            break
    out, sj = {}, {}
    if ultima is None or ahora - ultima > UMBRALES["captura_parada"]:
        cuando = "la serie esta vacia o no existe" if ultima is None else f"ultima muestra {ultima:%H:%MZ}, hace {_min(ahora - ultima)}"
        out["captura_parada"] = f"captura_parada: 143 no capta healthz ({cuando}); el fallo es de 143, no de 140"
        return out, {k: "la captura de 143 esta parada" for k in DE_140}
    # 140 contesto: un healthz, o algo que no lo es (502 de nginx), que cuenta como no-ok y nunca como 'sin respuesta'
    resp = [(t, h or {"status": None}) for t, f, h in vistas if f in ("respuesta", "no_healthz")]
    if not resp or ahora - resp[0][0] > UMBRALES["140_mudo"]:
        desde = f"desde {resp[0][0]:%H:%MZ}" if resp else "en toda la serie"
        out["140_mudo"] = f"140_mudo: healthz de 140 no responde {desde} (143 si capta: {ultima:%H:%MZ})"
        return out, {"vigia_parado": "140 no responde", "healthz_largo": "140 no responde"}
    t0, h0 = resp[0]
    p, s = _vigia(ahora, t0, h0) if h0["status"] is not None else (None, "la API no da un healthz legible")
    if p:
        out["vigia_parado"] = p
    if s:
        sj["vigia_parado"] = s
    if h0["status"] != "ok":
        desde = t0
        for t, h in resp:
            if h["status"] == "ok":
                break
            desde = t
        if ahora - desde > UMBRALES["healthz_largo"]:
            falla = ", ".join(sorted(str(x) for x in h0.get("missing_services") or []))[:300]
            como = (f"en '{h0['status']}'" if h0["status"] is not None
                    else "contesta pero la API no da un healthz legible (p. ej. 502 de nginx)")
            out["healthz_largo"] = (f"healthz_largo: 140 {como} desde {desde:%H:%MZ} ({_min(ahora - desde)})"
                                    + (f"; falta: {falla}" if falla else ""))
    return out, sj


def fuera_nodo(ahora: datetime, lineas: list[str] | None, cf) -> tuple[dict, dict]:
    """Nucleo puro. lineas = copia-fuera.tsv (None: no existe o no se pudo leer); cf = tools/copia_fuera.py, que trae el
    formato del registro y OK_MAX (una sola definicion, P5). -> (problemas, sin_juzgar) con la clave fuera_nodo."""
    if lineas is None:
        return {}, {"fuera_nodo": "copia-fuera.tsv no existe o no se pudo leer (coinalyze-copia-fuera aun no corrio)"}
    filas = cf.lee_registro(lineas)
    ok = cf.ultima_ok(filas)
    if ok is not None:
        edad = ahora - ok["t"]
        if edad > cf.OK_MAX:
            return {"fuera_nodo": f"fuera_nodo: la ultima copia verificada fuera del nodo es de {ok['ts']} "
                                  f"({edad.total_seconds() / 86400:.1f} d; tope {cf.OK_MAX.days} d)"}, {}
        return {}, {}
    primera = min((f["t"] for f in filas), default=None)
    if primera is not None and ahora - primera > cf.OK_MAX:
        return {"fuera_nodo": f"fuera_nodo: ninguna copia verificada fuera del nodo desde {primera:%Y-%m-%dT%H:%MZ} "
                              f"(mas de {cf.OK_MAX.days} d de pasadas sin un OK)"}, {}
    return {}, {"fuera_nodo": "copia-fuera.tsv aun no tiene una pasada OK"}


def verify_noche(ahora: datetime, ultima: tuple | None, existe: bool = True,
                 punta: tuple | str | None = None) -> tuple[dict, dict]:
    """Nucleo puro. ultima = tools/verify_noche.py ultima_tabla() (ruta, tabla) o None; existe = hay directorio;
    punta = lee_punta(): (sha, fecha) de la punta de repo/, el motivo si no se pudo leer, o None (no se mira).
    -> (problemas, sin_juzgar) con las claves verify_noche y copia_vieja."""
    # Z5-25: sin tabla no hay head= con que comparar: copia_vieja tampoco se juzga (y no se da por resuelta)
    if not existe:
        return {}, {"verify_noche": "harness/estado/noche no existe, ni la constancia de root (coinalyze-verify-noche "
                                    "aun no corrio)",
                    "copia_vieja": "sin tabla de verify no se sabe con que copia corrio (no existe ningun directorio)"}
    if ultima is None:
        return {}, {"verify_noche": "harness/estado/noche no tiene ninguna tabla terminada",
                    "copia_vieja": "sin tabla de verify terminada no se sabe con que copia corrio"}
    ruta, t = ultima
    mal = {}
    edad = ahora - t["fin"]
    if edad > UMBRALES["verify_noche"]:
        mal["verify_noche"] = (f"verify_noche: la ultima tabla de verify ({ruta.name}) acabo {t['cab']['fin']}, hace "
                               f"{edad.total_seconds() / 3600:.1f} h (tope 27 h)")
    elif t["cab"].get("rc") not in ("0", "1"):
        mal["verify_noche"] = (f"verify_noche: la corrida de {ruta.name} acabo con rc={t['cab'].get('rc')} "
                               "(124 = tope, ARBOL = no era la copia congelada de root)")
    if isinstance(punta, str):
        return mal, {"copia_vieja": punta}
    if punta is not None:
        head = t["cab"].get("head", "?")
        sha, fecha = punta
        if head != sha and ahora - fecha > UMBRALES["copia_vieja"]:
            mal["copia_vieja"] = (f"copia_vieja: verify corrio con la copia {head[:12]} y la punta de repo/ es "
                                  f"{sha[:12]}, del {fecha:%Y-%m-%dT%H:%M:%SZ}, hace "
                                  f"{(ahora - fecha).total_seconds() / 86400:.1f} d (tope 3 d): instala.sh con ese sha")
    return mal, {}


def sin_medir(noches: list[dict], explicados: dict[str, list[date]], notificados: dict) -> tuple[dict, dict]:
    """Nucleo puro (CER-2). noches = lee_noches(), la mas nueva primero; explicados = lee_explicados()[0]. -> (problemas,
    sin_juzgar) con sin_medir:<check>. Uno explicado va a sin_juzgar: si ya se aviso, no se da por resuelto sin medirse."""
    if not noches:
        return {}, {k: "sin ninguna tabla de verify que leer" for k in notificados if k.startswith("sin_medir:")}
    filas = [{f[0]: f for f in t["filas"] if len(f) >= 2} for t in noches]
    mal, sj = {}, {}
    for check in dict.fromkeys(c for f in filas for c in f):
        mudas = []
        for t, f in zip(noches, filas, strict=True):
            if check not in f:
                if t["cab"].get("rc") == "124":
                    continue
                break
            dijo = f[check][3] if len(f[check]) > 3 else ""
            if f[check][1] != "NOMED" or dijo.startswith(SIN_OCASION):
                break
            mudas.append((t["cab"]["fecha"], dijo))
        if len(mudas) < NOCHES_MUDAS:
            continue
        k, hasta = f"sin_medir:{check}", max(explicados.get(check, ()), default=None)
        if hasta is not None and date.fromisoformat(mudas[0][0]) <= hasta:
            sj[k] = f"{len(mudas)} noches sin medir, explicado hasta la del {hasta} (nomed-explicados.tsv)"
        else:
            mal[k] = (f"{k}: lleva {len(mudas)} noches seguidas sin medir (de la del {mudas[-1][0]} a la del {mudas[0][0]})"
                      + (f", y su explicacion caduco con la del {hasta}" if hasta else "") + f"; la ultima dijo: {mudas[0][1] or 'nada'}")
    return mal, sj


def reloj(ahora: datetime, leido: float | str, arranque: datetime | None) -> tuple[dict, dict]:
    """Nucleo puro (CER-2). leido = lee_reloj(): segundos que puede ir desviada la hora, o el motivo si no se sabe."""
    if isinstance(leido, str):
        return {}, {"reloj": leido}
    if leido <= RELOJ_MAX_S:
        return {}, {}
    if arranque is not None and ahora - arranque < timedelta(minutes=10):
        return {}, {"reloj": f"143 arranco hace {_dura(ahora - arranque)}: el servicio de hora aun puede no haberla corregido"}
    return {"reloj": f"reloj: la hora de 143 y del nodo (la misma que usa 140) puede ir desviada hasta {leido:.1f} s (tope {RELOJ_MAX_S:.0f} s): "
                     "el servicio de hora lleva mas de una hora sin corregirla, o su fuente no es de fiar. En el nodo: chronyc tracking o "
                     "timedatectl"}, {}


def _dura(d: timedelta) -> str:
    s = int(d.total_seconds())
    partes = [(s // 86400, "d"), (s % 86400 // 3600, "h"), (s % 3600 // 60, "min"), (s % 60, "s")]
    return " ".join(f"{n} {u}" for n, u in partes if n) or "0 s"


def _ts(x: str) -> datetime | None:
    """Una marca de `systemctl show --timestamp=unix`: '@<segundos desde 1970, UTC>'; vacia (o n/a) = sin marca.
    Cualquier otra cosa: ValueError (ilegible)."""
    if x in ("", "n/a"):
        return None
    if not re.fullmatch(r"@\d{1,12}", x):
        raise ValueError(f"marca ilegible {x[:40]!r}")
    return datetime.fromtimestamp(int(x[1:]), UTC)


def parsea_show(texto: str) -> dict[str, dict[str, str]]:
    """`systemctl show u1 u2 ... -p <PROPS>`: un bloque por unidad, separados por una linea vacia; dentro del bloque las
    propiedades NO salen en el orden pedido (medido, systemd 257). Solo se guardan las PROPS; un bloque sin Id no cuenta."""
    out = {}
    for bloque in texto.split("\n\n"):
        p = {}
        for linea in bloque.splitlines():
            k, igual, val = linea.partition("=")
            if igual and k in PROPS:
                p[k] = val
        if p.get("Id"):
            out[p["Id"]] = p
    return out


def foto(ahora: datetime, leida: tuple[bytes, datetime] | str) -> dict[str, dict[str, str]] | str:
    """Nucleo puro (L17-R1, D3). leida = lee_foto(): (contenido, mtime) o el motivo. -> parsea_show() de una foto ENTERA
    y de esta pasada, o el motivo (las 16 claves a sin_juzgar). Vieja = mtime de mas de _FRESCA antes de ahora (la de la
    pasada anterior tiene 5 min; esta, segundos) o de mas de _ADELANTO despues. Entera = UTF-8, acaba en \\n y trae los
    16 bloques con las 7 PROPS (systemctl las da todas, vacias si no hay marca, incluso de una unidad not-found): un corte
    en cualquier byte deja sin \\n final, sin una propiedad o sin un bloque."""
    if isinstance(leida, str):
        return leida
    datos, mtime = leida
    cuando = f"{mtime:%Y-%m-%dT%H:%M:%SZ}"
    if ahora - mtime > _FRESCA:
        return f"la foto de unidades es de {cuando}, hace {_dura(ahora - mtime)}: no es de esta pasada (tope 2 min)"
    if mtime - ahora > _ADELANTO:
        return f"la foto de unidades es de {cuando}, del futuro (reloj del vigia {ahora:%Y-%m-%dT%H:%M:%SZ})"
    if not datos:
        return "la foto de unidades esta vacia (el paso de root no la escribio: journalctl -u coinalyze-vigia143)"
    if len(datos) > _TOPE_SALIDA:
        return "la foto de unidades pasa de 1 MiB"
    try:
        texto = datos.decode("utf-8")
    except UnicodeDecodeError:
        return "la foto de unidades no es UTF-8"
    if not texto.endswith("\n"):
        return "la foto de unidades esta cortada (no acaba en salto de linea)"
    vista = parsea_show(texto)
    falta = [n for n in NOMBRES if n not in vista or any(k not in vista[n] for k in PROPS)]
    if falta:
        return f"la foto de unidades esta incompleta: sin {falta[0]} o sin alguna de sus propiedades ({len(falta)} de {len(NOMBRES)})"
    return vista


def _memoria(m) -> dict:
    """La memoria de UNA unidad en estado.json; lo ilegible se olvida. exito = fin de la ultima pasada buena vista;
    fallo_desde = fin del primer fallo visto tras ella. L17-R3, solo hasta la siguiente buena: visto = fin de la ultima
    pasada con resultado visto, si es posterior a esas dos (o, sin ningun resultado visto, el de la primera corrida que
    acabo sin verse); sin_ver = hasta cuando puede haber corridas cuyo resultado no se vio. L17-R4, tambien hasta la
    siguiente buena: reinicio = el sin_ver que puso _duda(): si sin_ver sigue siendo ese, solo se sabe que PUDO haberlas."""
    out = {}
    for k in ("exito", "fallo_desde", "visto", "sin_ver", "reinicio"):
        t = _hora(m.get(k)) if isinstance(m, dict) and isinstance(m.get(k), str) else None
        if t is not None:
            out[k] = t
    return out


def _ultimo(m: dict) -> datetime | None:
    """El fin de la ultima pasada de la que sabe la memoria."""
    return max((m[k] for k in ("exito", "fallo_desde", "visto") if k in m), default=None)


def _duda(m: dict, arranque: datetime | None) -> None:
    """L17-R4: systemd perdio las marcas de las corridas de antes: tras la ultima vista pudo acabar otra sin verse, como
    tarde en el arranque de 143. Sin nada en la memoria no hay nada que matizar."""
    visto = _ultimo(m)
    if visto is not None:
        m["sin_ver"] = m["reinicio"] = max(arranque or visto, visto + timedelta(seconds=1))


def _unidad(ahora: datetime, u: str, periodo: timedelta, margen: timedelta, srv: dict | None, tim: dict | None,
            m: dict, arranque: datetime | None = None) -> tuple[dict, dict, dict]:
    fk, vk = f"unidad_fallo:{u}", f"unidad_vieja:{u}"
    if srv is None or any(k not in srv for k in PROPS):
        raise ValueError(f"systemctl show no trae {u}.service con sus propiedades")
    if srv["LoadState"] != "loaded":
        return ({vk: f"{vk}: {u}.service no esta cargada en 143 (LoadState={srv['LoadState'][:40]}): instala.sh"},
                {fk: f"{u}.service no esta cargada"}, m)
    estado, result = srv["ActiveState"], srv["Result"]
    fin, inicio = _ts(srv["InactiveEnterTimestamp"]), _ts(srv["InactiveExitTimestamp"])
    exito, en_curso = m.get("exito"), estado in _EN_CURSO
    visto = _ultimo(m)
    if fin is None and visto is not None and m.get("sin_ver", visto) <= visto:
        _duda(m, arranque)  # el vigia ya la habia visto y systemd no tiene marca de ningun fin
    # el hueco se mide desde el arranque si 143 arranco en medio: apagado no hubo corridas
    antes = max(visto, arranque) if visto is not None and arranque is not None and "reinicio" in m else visto
    if estado == "failed" or (estado == "inactive" and result != "success"):
        if fin is None:
            raise ValueError(f"{u}: ActiveState={estado} sin InactiveEnterTimestamp")
        if exito is None or fin > exito:  # el fallo es posterior a la ultima pasada buena conocida: la racha sigue
            m["fallo_desde"] = min(m.get("fallo_desde", fin), fin)
            if antes is not None and inicio is not None and inicio - antes > periodo + _M:
                m["sin_ver"] = inicio  # mas de un periodo (+ AccuracySec) entre las dos: pudo haber otras en medio
            if fin > max(visto or fin, m["fallo_desde"]):
                m["visto"] = fin
    elif estado in ("inactive", "active"):  # ultima corrida buena (o ninguna desde el arranque: sin marcas, sin cambio)
        t = fin if estado == "inactive" else _ts(srv["ActiveEnterTimestamp"])
        if t is None and (estado == "active" or inicio is not None):
            raise ValueError(f"{u}: ActiveState={estado} sin la marca de su fin")
        if t is not None and (exito is None or t >= exito):
            m["exito"] = exito = t
            for k in ("fallo_desde", "visto", "sin_ver", "reinicio"):
                m.pop(k, None)
    elif en_curso:  # systemd ya puso Result=success al arrancar: vale la memoria, y la anterior pudo acabar sin verse
        if fin is not None and (visto is None or fin > visto):
            m["sin_ver"] = fin
            if visto is None:
                m["visto"] = visto = fin
    else:
        raise ValueError(f"{u}: ActiveState={estado[:40]} desconocido")
    out, sj = {}, {}
    fd, sin_ver, ultimo = m.get("fallo_desde"), m.get("sin_ver"), _ultimo(m)
    pudo = " que pudo haber" if sin_ver is not None and sin_ver == m.get("reinicio") else ""
    # L17-R4: 143 arranco y desde entonces no se ha visto ningun resultado de <u>: la edad cuenta desde el arranque
    mudo = arranque if "reinicio" in m and arranque is not None and ultimo is not None and ultimo < arranque else None
    tras = espera = ""
    if mudo:
        arr = f"143 arranco {mudo:%Y-%m-%dT%H:%M:%SZ}, hace {_dura(ahora - mudo)}"
        tras = f"; {arr}, y desde entonces no se ha visto ningun resultado"
        espera = f"{u}: {arr}, y desde entonces aun no se ha visto el resultado de ninguna pasada"

    def edad(t: datetime) -> timedelta:
        return ahora - (max(t, mudo) if mudo else t)

    if fd is not None and edad(fd) > UMBRALES["unidad_fallo"]:
        hueco = (f", sin haber visto el resultado de todas las pasadas{pudo} desde entonces"
                 if sin_ver and sin_ver > fd else "")
        out[fk] = (f"{fk}: {u}.service falla desde {fd:%Y-%m-%dT%H:%M:%SZ} ({_dura(ahora - fd)}; tope 10 min){hueco}{tras}; "
                   f"ahora ActiveState={estado} Result={result}: journalctl -u {u}")
    elif fd is not None and ahora - fd > UMBRALES["unidad_fallo"]:
        sj[fk] = espera  # ni salta ni se da por resuelta
    tope = 2 * periodo + margen

    def vieja(t: datetime) -> bool:
        return ahora - t > tope and (mudo is None or ahora - mudo > min(tope, TRAS_ARRANQUE))

    ciega = None  # L17-R3: en curso y sin ver el resultado de ninguna pasada en 2 x tope
    if en_curso and visto is not None and edad(visto) > 2 * tope:
        ciega = (f"{vk}: no se ha podido ver el resultado de ninguna pasada de {u} desde {visto:%Y-%m-%dT%H:%M:%SZ}, hace "
                 f"{_dura(ahora - visto)} (tope {_dura(2 * tope)}){tras}; ahora ActiveState={estado}: journalctl -u {u}")
    if (en_curso and inicio is not None and ahora - inicio <= EN_CURSO_MAX and fin is not None and ahora - fin <= tope):
        if ciega:
            out[vk] = ciega
        else:
            sj[vk] = f"{u}: pasada en curso desde {inicio:%Y-%m-%dT%H:%M:%SZ}: su resultado aun no se puede ver"
        return out, sj, m
    if exito is not None:
        if vieja(exito):
            vio, hueco = ((" que vio este vigia", f"; no vio el resultado de todas las posteriores{pudo}")
                          if sin_ver and sin_ver > exito else ("", ""))
            out[vk] = (f"{vk}: la ultima pasada buena de {u}{vio} acabo {exito:%Y-%m-%dT%H:%M:%SZ}, hace "
                       f"{_dura(ahora - exito)} (tope {_dura(tope)} = 2 x {_dura(periodo)} + {_dura(margen)}){hueco}{tras}")
        elif ahora - exito > tope:
            sj[vk] = espera  # ni salta ni se da por resuelta
        return out, sj, m
    corridas = [t for t in (fd, inicio) if t is not None]  # corridas sin exito: la ultima buena acabo antes que ellas
    if corridas or fin is not None:
        cota = min(corridas or [fin])
        hueco = sin_ver is not None and sin_ver > cota  # hubo corridas tras cota que nadie vio acabar
        todas = f"; no se vio el resultado de todas{' las' + pudo if pudo else ''}" if hueco else ""
        if vieja(cota):
            out[vk] = (f"{vk}: ninguna pasada buena {'vista ' if hueco else ''}de {u} desde antes de "
                       f"{cota:%Y-%m-%dT%H:%M:%SZ}, hace {_dura(ahora - cota)} (tope {_dura(tope)} = 2 x {_dura(periodo)} + "
                       f"{_dura(margen)}){todas}{tras}")
        elif ciega:
            out[vk] = ciega
        else:
            sj[vk] = (f"{u}: la ultima pasada buena no se puede fechar (desde {cota:%Y-%m-%dT%H:%M:%SZ} "
                      f"{'ninguna buena vista' if hueco else 'solo fallos o en curso'})")
        return out, sj, m
    # nunca corrio (desde el arranque de 143, y la memoria no sabe de ninguna): manda su timer
    if tim is None or any(k not in tim for k in ("LoadState", "ActiveState", "ActiveEnterTimestamp")):
        raise ValueError(f"systemctl show no trae {u}.timer con sus propiedades")
    if tim["LoadState"] != "loaded" or tim["ActiveState"] != "active":
        nunca = "nunca" if ultimo is None else "desde el arranque de 143"
        out[vk] = (f"{vk}: {u} no consta que haya corrido {nunca} y {u}.timer no esta activo "
                   f"(LoadState={tim['LoadState'][:40]} ActiveState={tim['ActiveState'][:40]})")
        return out, sj, m
    desde = _ts(tim["ActiveEnterTimestamp"])
    if desde is None:
        raise ValueError(f"{u}.timer activo sin ActiveEnterTimestamp")
    if ahora - desde > periodo + margen:
        out[vk] = (f"{vk}: {u} nunca corrio desde que {u}.timer arranco ({desde:%Y-%m-%dT%H:%M:%SZ}, hace "
                   f"{_dura(ahora - desde)}; tope {_dura(periodo + margen)} = {_dura(periodo)} + {_dura(margen)})")
    return out, sj, m


def unidades(ahora: datetime, vista: dict | str, memoria: dict, arranque: datetime | None = None,
             otro: bool = False) -> tuple[dict, dict, dict]:
    """Nucleo puro (L17, D2). vista = foto(): parsea_show() de la foto de esta pasada, o el motivo si no la hay;
    memoria = estado.json["unidades"]: {unidad: {"exito": iso, "fallo_desde": iso}}, lo que el vigia vio en pasadas
    anteriores (systemd solo guarda la ULTIMA corrida: un timer que falla cada 5 min no dice desde cuando).
    L17-R4: arranque = cuando arranco 143 (None: no se sabe); otro = no consta que sea el mismo arranque que el de la
    memoria (se apunta en ella aunque no haya foto: la pasada siguiente ya no lo notaria).
    -> (problemas, sin_juzgar, memoria nueva) con unidad_fallo:<u> y unidad_vieja:<u> por unidad de UNIDADES."""
    nueva = {u: _memoria(memoria.get(u)) for u in UNIDADES} if isinstance(memoria, dict) else {u: {} for u in UNIDADES}
    if otro:
        for m in nueva.values():
            _duda(m, arranque)
    claves = {u: (f"unidad_fallo:{u}", f"unidad_vieja:{u}") for u in UNIDADES}
    if isinstance(vista, str):
        return {}, {k: vista for u in UNIDADES for k in claves[u]}, nueva
    out, sj = {}, {}
    for u, (periodo, margen, _fuente) in UNIDADES.items():
        try:
            p, s, m = _unidad(ahora, u, periodo, margen, vista.get(f"{u}.service"), vista.get(f"{u}.timer"),
                              dict(nueva[u]), arranque)
        except (ValueError, OverflowError) as e:
            sj.update({k: str(e) for k in claves[u]})
            continue
        out.update(p)
        sj.update(s)
        nueva[u] = m
    return out, sj, nueva


def memoria_json(memoria: dict) -> dict:
    return {u: {k: f"{t:%Y-%m-%dT%H:%M:%SZ}" for k, t in m.items()} for u, m in memoria.items() if m}


def transicion(notificados: dict, actuales: dict, inciertos: frozenset) -> tuple[dict, list]:
    """El patron de app/bot/vigia.py:346-358: uno nuevo se avisa una vez; uno avisado que ya no sale se da por resuelto,
    salvo si esta en sin_juzgar (no se pudo mirar)."""
    nuevos = {k: v for k, v in actuales.items() if k not in notificados}
    return nuevos, [k for k in notificados if k not in actuales and k not in inciertos]


def sin_leer_la_serie(leida: bool, van: object) -> tuple[int, dict]:
    """Nucleo puro (CTL1 F3). van = las pasadas ciegas que habia apuntadas. -> (las que van ahora, problemas)."""
    n = 0 if leida else (van if type(van) is int and van > 0 else 0) + 1
    if n < PASADAS_CIEGAS:
        return n, {}
    return n, {"serie_ilegible": f"serie_ilegible: el vigia de 143 lleva {PASADAS_CIEGAS} pasadas seguidas o mas sin poder leer la serie de "
                                 "healthz (existe y no se deja leer: permisos o disco): de 140 no se juzga nada desde aqui"}


def mensajes(nuevos: dict, resueltos: list, notificados: dict) -> list[tuple[str, list[str]]]:
    """(texto, claves que van dentro). Ninguno pasa de TEXTO_MAX: los que hagan falta (CTL1 F3)."""
    out = []
    for cabeza, pie, lineas in (
            ("VIGIA 143 (coinalyze-vigia143) · ALERTA", "\n(aviso una vez; aviso otra cuando se arregle)", nuevos),
            ("VIGIA 143 · resuelto", "", {k: notificados[k] for k in resueltos})):
        texto, claves, cabe = cabeza, [], TEXTO_MAX - len(pie)
        for k, t in lineas.items():
            linea = f"\n- {t}"
            if len(linea) > cabe - len(cabeza):  # una sola que no cabe en ninguno: va cortada, y se ve que lo esta
                linea = linea[:cabe - len(cabeza) - 3] + "..."
            if claves and len(texto) + len(linea) > cabe:
                out.append((texto + pie, claves))
                texto, claves = cabeza, []
            texto, claves = texto + linea, [*claves, k]
        if claves:
            out.append((texto + pie, claves))
    return out


# ---- borde ----
def lee_serie(f: pathlib.Path) -> list[bytes] | None:
    try:
        return f.read_bytes().split(b"\n")
    except FileNotFoundError:
        return []
    except OSError as e:
        print(f"CAUSA=VIGIA143_SERIE {f} ilegible ({type(e).__name__})", flush=True)
        return None


def lee_copia_fuera(f: pathlib.Path) -> list[str] | None:
    try:
        return f.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return None
    except OSError as e:
        print(f"CAUSA=VIGIA143_COPIA_FUERA {f} ilegible ({type(e).__name__})", flush=True)
        return None


def _hermano(nombre: str):
    """tools/<nombre>.py, un hermano de este fichero (python3 -I no pone el directorio del script en sys.path)."""
    spec = importlib.util.spec_from_file_location(nombre, pathlib.Path(__file__).with_name(f"{nombre}.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _copia_fuera():
    return _hermano("copia_fuera")


def lee_noche(*dirs: pathlib.Path) -> tuple[tuple | None, bool]:
    """-> (ultima tabla terminada de los directorios, existe alguno), con el formato de tools/verify_noche.py."""
    vn = _hermano("verify_noche")  # sin el hermano, el error sube: no es «no hay directorio»
    mejor, existe = None, False
    for d in dirs:
        try:
            u = vn.ultima_tabla(d)
        except FileNotFoundError:
            continue
        existe = True
        if u is not None and (mejor is None or u[1]["fin"] >= mejor[1]["fin"]):
            mejor = u
    return mejor, existe


def lee_noches(*dirs: pathlib.Path) -> list[dict]:
    """Una tabla por noche (la que acabo la ultima; las de rc=ARBOL no midieron nada y no cuentan) de las NOCHES_LEE ultimas, la mas
    nueva primero."""
    vn, por = _hermano("verify_noche"), {}
    for d in dirs:
        with contextlib.suppress(FileNotFoundError):
            for n in os.listdir(d):
                if m := vn.NOMBRE.match(n):
                    por.setdefault(m.group(1), []).append(d / n)
    sale = []
    for dia in sorted(por, reverse=True):
        tablas = [vn.lee_tabla(f.read_text(encoding="utf-8", errors="replace")) for f in por[dia]]
        suyas = [t for t in tablas if t["fin"] is not None and t["cab"].get("rc") != "ARBOL" and t["cab"].get("fecha") == dia]
        if suyas:
            sale.append(max(suyas, key=lambda t: t["fin"]))
        if len(sale) == NOCHES_LEE:
            break
    return sale


def lee_explicados(f: pathlib.Path) -> tuple[dict[str, list[date]], list[int]]:
    """-> ({check: [ultima noche que explica]}, lineas que no se entienden). Las reglas de rojos-explicados.tsv: check, tarea, hasta
    (AAAA-MM-DD) y razon, los cuatro; una linea mala no explica nada."""
    sale, malas = {}, []
    try:
        lineas = f.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return {}, []
    for n, linea in enumerate(lineas, 1):
        if not linea.strip() or linea.startswith("#"):
            continue
        c = [x.strip() for x in linea.split("\t")]
        try:
            if len(c) != 4 or not all(c) or len(c[2]) != 10:
                raise ValueError
            sale.setdefault(c[0], []).append(date.fromisoformat(c[2]))
        except ValueError:
            malas.append(n)
    return sale, malas


def lee_reloj() -> float | str:
    """Los segundos que como mucho va desviada la hora, segun el nucleo: el maxerror (us) de adjtimex sin modos, que no cambia nada ni
    pide permiso. Es el cuarto campo de struct timex (modes, offset, freq, maxerror) en un Linux de 64 bits."""
    try:
        t = (ctypes.c_long * 64)()
        if ctypes.sizeof(ctypes.c_long) != 8 or ctypes.CDLL(None, use_errno=True).adjtimex(t) < 0:
            return f"no puedo leer el reloj del nucleo (errno {ctypes.get_errno()})"
    except (OSError, AttributeError) as e:
        return f"no puedo leer el reloj del nucleo ({type(e).__name__})"
    return t[3] / 1e6


_TOPE_AS, _TOPE_COMMIT, _TOPE_S = 128 << 20, 64 << 10, 30  # lee_punta: memoria de cada git, objeto HEAD, segundos


def _tope_git() -> None:
    """preexec_fn de cada git de lee_punta: 128 MiB de memoria y una salida (a fichero) de 64 KiB + 1 como mucho."""
    resource.setrlimit(resource.RLIMIT_AS, (_TOPE_AS, _TOPE_AS))
    resource.setrlimit(resource.RLIMIT_FSIZE, (_TOPE_COMMIT + 1, _TOPE_COMMIT + 1))


def lee_punta(repo: pathlib.Path) -> tuple[str, datetime] | str:
    """(sha, fecha del commit) de HEAD de repo/, el arbol de devops, como DATO: solo decide copia_vieja. Plumbing
    (cat-file) con --git-dir (sin buscar hacia arriba), sin config de sistema ni global, safe.directory,
    core.hooksPath=/dev/null, core.fsmonitor=false, sin transportes ni fetch perezoso (_GIT_ENV, _git_base); nada de
    repo/ se ejecuta. Solo dentro de repo/: .git y .git/objects directorios de verdad, sin commondir ni
    objects/info/alternates, y una .git/config sin clon parcial (_config_rara). HEAD sin pelar: tiene que ser un
    commit de <= 64 KiB ANTES de leerlo; cada git con 128 MiB y entre todos 30 s. Cualquier fallo -> el motivo
    (sin_juzgar): el resto de la pasada sigue."""
    no = f"no puedo leer la punta de {repo}"
    try:
        return _lee_punta(repo, no)
    except Exception as e:  # noqa: BLE001 · un dato de devops no tumba la pasada
        return f"{no} ({type(e).__name__})"


# Cada git de lee_punta. .git/config es de devops: nada de esto depende de el (la linea de orden y el entorno ganan).
# Ningun transporte (GIT_ALLOW_PROTOCOL vacio gana tambien a un protocol.<x>.allow del repo; protocol.allow=never
# solo, no) ni fetch perezoso de un promisor: ni upload-pack, ni ssh, ni ext::, ni credential.helper o askPass.
_GIT_ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}


def _git_base(gd: pathlib.Path) -> list[str]:
    return ["git", "--no-pager", "-c", "safe.directory=*", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
            "-c", "protocol.allow=never", "-c", "core.sshCommand=false", "-c", "credential.helper=", "-c", "core.askPass=",
            "-c", "core.packedGitWindowSize=16m", "-c", "core.packedGitLimit=64m", f"--git-dir={gd}"]


def _config_rara(lista: bytes) -> bool:
    """`git config --null --list` de .git/config SIN sus include: clon parcial o promisor, cualquier extensions.* (en v0
    git aun honra partialclone y worktreeConfig), un include (esconderia lo anterior) o repositoryformatversion != 0."""
    for e in lista.split(b"\0"):
        k, _, val = e.partition(b"\n")
        if ((k == b"core.repositoryformatversion" and val.strip() != b"0") or k.startswith(b"extensions.")
                or k == b"include.path" or (k.startswith(b"includeif.") and k.endswith(b".path"))
                or (k.startswith(b"remote.") and k.endswith((b".promisor", b".partialclonefilter")))):
            return True
    return False


def _lee_punta(repo: pathlib.Path, no: str) -> tuple[str, datetime] | str:
    gd = repo / ".git"
    if (not stat.S_ISDIR(os.lstat(gd).st_mode) or not stat.S_ISDIR(os.lstat(gd / "objects").st_mode)
            or os.path.lexists(gd / "commondir") or os.path.lexists(gd / "objects/info/alternates")):
        return f"{no}: .git o .git/objects no son directorios, o hay commondir u objects/info/alternates (fuera de repo/)"
    base, fin = _git_base(gd), time.monotonic() + _TOPE_S

    def git(*args: str, entrada: bytes = b"") -> bytes | None:
        with tempfile.TemporaryFile() as f:
            r = subprocess.run([*base, *args], input=entrada, stdout=f, stderr=subprocess.DEVNULL, env=_GIT_ENV, cwd="/",
                               timeout=max(fin - time.monotonic(), 0.1), check=False, preexec_fn=_tope_git)
            f.seek(0)
            return f.read(_TOPE_COMMIT + 2) if r.returncode == 0 else None

    cfg = git("config", "--file", str(gd / "config"), "--no-includes", "--null", "--list")
    if cfg is None or len(cfg) > _TOPE_COMMIT or _config_rara(cfg):
        return (f"{no}: .git/config declara un clon parcial o promisor, extensions, include o "
                "repositoryformatversion distinto de 0 (o no se lee)")
    m = re.fullmatch(rb"([0-9a-f]{40}) (\S+) (\d+)\n",
                     git("cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)", entrada=b"HEAD\n") or b"")
    if not m:
        return no
    if m[2] != b"commit" or int(m[3]) > _TOPE_COMMIT:
        return f"{no}: HEAD es un {m[2].decode()} de {int(m[3])} B (solo se lee un commit de <= 64 KiB)"
    sha, obj = m[1].decode(), git("cat-file", "commit", m[1].decode())
    if obj is None or len(obj) > _TOPE_COMMIT:
        return no
    c = re.search(rb"^committer .* (\d+) [+-]\d{4}$", obj.split(b"\n\n", 1)[0], re.M)
    return (sha, datetime.fromtimestamp(int(c.group(1)), UTC)) if c else no


def lee_foto(f: pathlib.Path) -> tuple[bytes, datetime] | str:
    """La foto que dejo el ExecStartPre de root (L17-R1): (contenido, mtime) o el motivo. Sin seguir un enlace y sin
    bloquearse en una FIFO; solo un fichero normal, hasta 1 MiB + 1 (foto() dice si pasa). El vigia no llama a systemctl."""
    try:
        fd = os.open(f, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return f"no hay foto de unidades en {f} (el paso de root no corrio o fallo: journalctl -u coinalyze-vigia143)"
    except OSError as e:
        return f"no puedo abrir la foto de unidades {f} ({type(e).__name__})"
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return f"la foto de unidades {f} no es un fichero normal"
        with os.fdopen(fd, "rb", closefd=False) as r:
            datos = r.read(_TOPE_SALIDA + 1)
    except OSError as e:
        return f"no puedo leer la foto de unidades {f} ({type(e).__name__})"
    finally:
        os.close(fd)
    return datos, datetime.fromtimestamp(st.st_mtime, UTC)


def lee_arranque(ahora: datetime) -> tuple[str | None, datetime | None]:
    """L17-R4: (identidad, hora) del arranque de 143; None lo que no se pueda leer. Identidad: boot_id y el arranque de
    PID 1 en tics (/proc/1/stat, campo 22): 143 es un contenedor, y si su boot_id fuera el del nodo, un arranque solo de
    143 no lo cambiaria. Ninguno depende del reloj. Hora: ahora menos lo que lleva vivo PID 1 (CLOCK_BOOTTIME, la misma
    escala que esos tics)."""
    try:
        nodo = BOOT_ID.read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        nodo = ""
    try:
        tics = int(INIT.read_bytes().rpartition(b")")[2].split()[19])  # el nombre (campo 2) puede traer espacios
        vivo = max(time.clock_gettime(time.CLOCK_BOOTTIME) - tics / os.sysconf("SC_CLK_TCK"), 0)
        hora = (ahora - timedelta(seconds=vivo)).replace(microsecond=0)
    except (OSError, ValueError, IndexError, OverflowError):
        tics, hora = None, None
    return (f"{nodo}/{tics}" if nodo and tics is not None else nodo or None), hora


def lee_estado(f: pathlib.Path) -> dict:
    try:
        e = json.loads(f.read_text(encoding="utf-8"))
        return e if isinstance(e, dict) and isinstance(e.get("notificados"), dict) else {"notificados": {}}
    except FileNotFoundError:
        return {"notificados": {}}
    except (ValueError, OSError) as e:
        print(f"CAUSA=VIGIA143_ESTADO {f.name} ilegible ({type(e).__name__}): empiezo de cero", flush=True)
        return {"notificados": {}}


def escribe_estado(f: pathlib.Path, estado: dict) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(estado, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(tmp, f)


def envia(token: str, chat: str, texto: str, base: str = TELEGRAM) -> bool:
    """El token va en la URL de la peticion y en ningun otro sitio; de un fallo se dice solo el tipo o el codigo."""
    cuerpo = json.dumps({"chat_id": chat, "text": texto}).encode()
    req = urllib.request.Request(f"{base}/bot{token}/sendMessage", data=cuerpo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        print(f"CAUSA=VIGIA143_TELEGRAM_{e.code} sendMessage no entrego", flush=True)
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"CAUSA=VIGIA143_TELEGRAM {type(e).__name__}", flush=True)
    return False


def main(argv: list[str] | None = None, ahora: datetime | None = None, entorno: dict | None = None) -> int:
    a = argparse.ArgumentParser(description="vigia de 143: juzga la serie de healthz y avisa")
    a.add_argument("--seco", action="store_true", help="juzga y dice; no envia ni guarda estado")
    a.add_argument("--serie", type=pathlib.Path, default=SERIE)
    a.add_argument("--copia-fuera", type=pathlib.Path, default=COPIA_FUERA)
    a.add_argument("--noche", type=pathlib.Path, default=NOCHE)
    a.add_argument("--noche-root", type=pathlib.Path, default=NOCHE_ROOT)
    a.add_argument("--repo", type=pathlib.Path, default=REPO)
    a.add_argument("--unidades", type=pathlib.Path, default=FOTO,
                   help="la foto de systemctl show (por omision la del ExecStartPre de root; --seco y pruebas)")
    a.add_argument("--estado", type=pathlib.Path,
                   default=pathlib.Path(os.environ.get("STATE_DIRECTORY", "/var/lib/coinalyze-vigia143")) / "estado.json")
    o = a.parse_args(argv)
    entorno = os.environ if entorno is None else entorno
    ahora = ahora or datetime.now(UTC)
    serie = lee_serie(o.serie)
    actuales, sj = problemas(ahora, serie)
    try:
        fo, fsj = fuera_nodo(ahora, lee_copia_fuera(o.copia_fuera), _copia_fuera())
    except (OSError, ImportError, SyntaxError, AttributeError) as e:  # sin el hermano, las claves de 140 siguen
        fo, fsj = {}, {"fuera_nodo": f"no puedo cargar tools/copia_fuera.py ({type(e).__name__})"}
    try:
        vo, vsj = verify_noche(ahora, *lee_noche(o.noche, o.noche_root), punta=lee_punta(o.repo))
    except (OSError, ImportError, SyntaxError, AttributeError) as e:
        motivo = f"no puedo leer {o.noche} con tools/verify_noche.py ({type(e).__name__})"
        vo, vsj = {}, {"verify_noche": motivo, "copia_vieja": motivo}  # Z5-25: tampoco se da por resuelta
    estado = lee_estado(o.estado)
    ciegas, co = sin_leer_la_serie(serie is not None, estado.get("sin_serie"))
    explicados, malas = lee_explicados(NOMED_EXPLICADOS)
    if malas:
        print(f"CAUSA=VIGIA143_NOMED_EXPLICADOS lineas que no se entienden y no explican nada: {malas}", flush=True)
    try:
        no, nsj = sin_medir(lee_noches(o.noche, o.noche_root), explicados, estado["notificados"])
    except (OSError, ImportError, SyntaxError, AttributeError) as e:
        no, nsj = {}, {k: f"no puedo leer las tablas de {o.noche} ({type(e).__name__})" for k in estado["notificados"] if k.startswith("sin_medir:")}
    boot, arranque = lee_arranque(ahora)
    ro, rsj = reloj(ahora, lee_reloj(), arranque)
    uo, usj, memoria = unidades(ahora, foto(ahora, lee_foto(o.unidades)), estado.get("unidades"), arranque,
                                otro=boot is None or boot != estado.get("arranque"))
    actuales, sj = {**actuales, **co, **fo, **vo, **no, **ro, **uo}, {**sj, **fsj, **vsj, **nsj, **rsj, **usj}
    notificados = estado["notificados"]
    nuevos, resueltos = transicion(notificados, actuales, frozenset(sj))
    print(f"vigia143 {ahora:%Y-%m-%dT%H:%M:%SZ}: {len(actuales)} problema(s), {len(sj)} sin juzgar, "
          f"{len(nuevos)} nuevo(s), {len(resueltos)} resuelto(s)", flush=True)
    for t in actuales.values():
        print(f"  MAL {t}", flush=True)
    for k, t in sj.items():
        print(f"  SIN_JUZGAR {k}: {t}", flush=True)
    textos = mensajes(nuevos, resueltos, notificados)
    if o.seco:
        for t, _ in textos:
            print("  (seco, no enviado) " + t.replace("\n", " | "), flush=True)
        return 0
    token = entorno.get("TELEGRAM_BOT_TOKEN")
    chat = entorno.get("TELEGRAM_OUTPUT_CHAT_ID") or entorno.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("CAUSA=VIGIA143_SIN_CANAL faltan TELEGRAM_BOT_TOKEN y TELEGRAM_OUTPUT_CHAT_ID/TELEGRAM_CHAT_ID en "
              "/etc/coinalyze-143/aviso.env", flush=True)
        return 1
    base = entorno.get("VIGIA143_TELEGRAM", TELEGRAM)  # solo las pruebas lo cambian (un servidor local)
    limite, dichas = time.monotonic() + 60, set()  # la unidad se corta a los 2 min: lo que no de tiempo a enviar, a la siguiente
    for t, claves in textos:
        if time.monotonic() < limite and envia(token, chat, t, base):
            dichas.update(claves)
    if textos and not dichas:
        return 1  # sin guardar: la pasada siguiente lo reintenta
    # solo lo que iba en un mensaje entregado: lo demas sigue siendo nuevo, o sigue sin resolver, y la siguiente lo reintenta
    escribe_estado(o.estado, {"notificados": {**{k: v for k, v in notificados.items() if k not in resueltos or k not in dichas},
                                              **{k: v for k, v in nuevos.items() if k in dichas}},
                              "pasada": f"{ahora:%Y-%m-%dT%H:%M:%SZ}", "unidades": memoria_json(memoria),
                              **({"sin_serie": ciegas} if ciegas else {}),
                              **({"arranque": boot} if boot else {})})  # sin ella, la siguiente vuelve a dudar
    return 0 if dichas >= {*nuevos, *resueltos} else 1


if __name__ == "__main__":
    sys.exit(main())

"""El INTERRUPTOR DE HOMBRE MUERTO del bot (remate 1 de BOT-2): un proceso APARTE que dice lo que el bot no puede decir
de si mismo (un bot caido no avisa de que esta caido) y avisa por OTRO canal: el bot de Telegram del puente viejo.
`python -m app.bot.vigia`, lanzado por deploy/140/coinalyze-bot-vigia.service: su .timer cada 5 min y el OnFailure= de
coinalyze-bot (en systemd 257 salta en CADA caida: BOT2.r1.onfailure en hechos.tsv). Mira:
  unidad   systemctl show coinalyze-bot: ActiveState active (y, si lo lanzo un OnFailure, con que resultado cayo)
  base     que la base conteste
  latido   bot_estado 'bot' de hace <= LATIDO_MIN minutos
  parte    el parte del dia, pasada servicio.PARTE_HORA_UTC + 30 min
  disco    (DISCO) espacio disponible en / (shutil.disk_usage) >= DISCO_MIN_GB
  respaldo (DISCO) systemctl show coinalyze-backup.service: la ultima corrida acabo bien (LoadState, ActiveState, Result,
           ExecMainStatus, ExecMainExitTimestamp; ver juicio_respaldo). No se lista /var/backups/coinalyze: es 700 root
  informe  el semanal de la semana ISO, pasado su lunes a las 13:30Z (con la causa que dejo 143 si no llego)
  bybit    (remate 7) con Bybit activo y el bot latiendo, el ultimo tic de Bybit COMPLETO de hace <= BYBIT_MIN minutos: si
           la identidad o cualquier paso revienta cada minuto, el latido sigue y sin esto nadie lo veria. (Remate 8) sin
           ningun tic, pasados BYBIT_MIN del arranque, tambien; y solo se da por resuelto con un tic completo reciente
  recupera (DATOS B) el latido del recuperador de huecos (scripts/recupera_huecos.py, RECUPERA_LATIDO): que late cada
           <= RECUPERA_MAX_MIN, y que ningun hueco recuperable sin recuperar se quede con < RECUPERA_RELOJ_H horas antes
           de salir del horizonte de la fuente. Sin el fichero (no instalado o ilegible), sin juzgar
Un aviso cuando un problema APARECE y otro cuando se VA (estado en $STATE_DIRECTORY/estado.json), no una rafaga; si el
envio falla, se reintenta en la siguiente pasada. Su latido y lo que ve van a bot_estado 'vigia' (K117 lo juzga) y cada
aviso enviado, a bot_evento 'vigia'.
Entorno: el EnvironmentFile del PUENTE, que systemd carga y nadie lee ni copia: TELEGRAM_BOT_TOKEN y
TELEGRAM_OUTPUT_CHAT_ID o, si no hay, TELEGRAM_CHAT_ID (como el puente: su config.py:172). Opcionales: BOT_PG_DSN,
BOT_INFORMES, VIGIA_LATIDO_MIN (5).
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import shutil
import subprocess
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from app.bot.servicio import PARTE_HORA_UTC, Telegram, js, limpia, semana_iso

LATIDO_MIN = 5
BYBIT_MIN = 5
MARGEN_PARTE = timedelta(minutes=30)
DISCO_MIN_GB = 5
GB = 10**9
NODO_MAX_H = 36  # el nodo copia cada dia: 36 h sin marca es una copia perdida con margen
NODO_OK = pathlib.Path("/var/lib/coinalyze-bot/respaldo-nodo.ok")  # lo toca el nodo tras cada copia correcta
RECUPERA_LATIDO = pathlib.Path("/var/lib/coinalyze-recupera/latido.json")  # lo escribe el recuperador tras cada corrida
RECUPERA_MAX_MIN = 90  # corre cada 30 min: tres corridas sin latir
RECUPERA_RELOJ_H = 12  # ohlcv 1min se sirve ~24 h: con menos de 12 h, que lo mire una persona
# OF-1 ROBUSTO: el 2026-12-04 el colector de order-flow paso 16 h 30 min sin escribir con la unidad «running». Su ultima
# operacion escrita: la cinta (el rol del puente la lee, sql/schema.sql: GRANT SELECT ON orderflow_cinta) por su
# indice (symbol, ts DESC). BTC opera cada segundo en los nueve venues: 5 min sin una fila es que no escribe.
ORDERFLOW_MIN = 5
ORDERFLOW_SQL = "SELECT max(ts) FROM orderflow_cinta WHERE symbol = 'BTC' AND ts > now() - interval '1 day'"


def problemas(ahora: datetime, unidad: dict | None, monitor: str | None, base_error: str | None, latido: datetime | None,
              parte_hoy: bool, informe_semana: bool, falla_informe: str | None, latido_min: int = LATIDO_MIN,
              bybit: dict | None = None, disco_libre: int | None = None, respaldo: dict | None = None,
              nodo: datetime | None = None, informe_apagado: bool = False, recupera: dict | None | bool = False,
              orderflow: dict | None | bool = False) -> dict:
    """{clave: texto} de lo que esta mal AHORA. Pura. disco_libre (bytes), respaldo (systemctl show) y nodo (mtime de
    NODO_OK) a None: no se pudieron leer (o quien llama no los mira); eso no es un problema, va por sin_juzgar.
    informe_apagado: existe informes/APAGADO, el informe semanal no se espera. recupera: el latido del recuperador (dict),
    None si no se pudo leer (sin juzgar) o False si quien llama no lo mira."""
    out = {}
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
    if nodo is not None and ahora - nodo > timedelta(hours=NODO_MAX_H):
        out["respaldo_nodo"] = f"los respaldos no llegan al nodo desde hace {int((ahora - nodo).total_seconds() // 3600)} h"
    if isinstance(recupera, dict):
        out |= _recupera(ahora, recupera)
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


def sin_leer(disco_libre: int | None, respaldo: dict | None, nodo: datetime | None = None,
             recupera: dict | None | bool = False, orderflow: dict | None | bool = False) -> dict:
    """{clave: causa} de disco/respaldo/respaldo_nodo que no se pudieron juzgar: ni alarman ni resuelven un aviso en pie,
    y se publican."""
    out = {} if disco_libre is not None else {"disco": "disco: no pude leer el espacio libre de /"}
    juicio, texto = juicio_respaldo(respaldo)
    if juicio == "sin_juzgar":
        out["respaldo"] = texto
    if nodo is None:
        out["respaldo_nodo"] = f"respaldo_nodo: no existe o no puedo leer {NODO_OK}"
    if recupera is None:
        for k in ("recupera_latido", "recupera_reloj"):
            out[k] = f"{k}: no existe o no puedo leer {RECUPERA_LATIDO}"
    if orderflow is None:
        out["orderflow"] = "orderflow: no pude leer la ultima fila de orderflow_cinta"
    return out


def sin_juzgar(ahora: datetime, latido: datetime | None, bybit: dict | None, latido_min: int = LATIDO_MIN,
               disco_libre: int | None = None, respaldo: dict | None = None, nodo: datetime | None = None,
               recupera: dict | None | bool = False, orderflow: dict | None | bool = False) -> frozenset:
    """Lo que AHORA no se puede dar por bueno aunque no salga como problema (remate 8, R2): «bybit» solo se resuelve con el
    bot latiendo, Bybit activo y un tic COMPLETO de hace <= BYBIT_MIN. Sin tic (recien arrancado), con Bybit apagado o con el
    latido parado, no se sabe: el aviso sigue en pie (antes, releer la clave borraba el tic y salia un «resuelto» falso)."""
    tic = _hora((bybit or {}).get("tic")) if isinstance(bybit, dict) else None
    bien = latido is not None and ahora - latido <= timedelta(minutes=latido_min) and isinstance(bybit, dict) \
        and bybit.get("activo") and tic is not None and ahora - tic <= timedelta(minutes=BYBIT_MIN)
    return (frozenset() if bien else frozenset({"bybit"})) | frozenset(sin_leer(disco_libre, respaldo, nodo, recupera, orderflow))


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


def marca_nodo(f: pathlib.Path = NODO_OK) -> datetime | None:
    """mtime de la marca que el nodo toca tras cada copia correcta, o None si no existe o no se puede leer."""
    try:
        return datetime.fromtimestamp(f.stat().st_mtime, UTC)
    except OSError as e:
        print(f"CAUSA=VIGIA_NODO {type(e).__name__}", flush=True)
        return None


def lee_recupera(f: pathlib.Path = RECUPERA_LATIDO) -> dict | None:
    """El latido del recuperador, o None si no existe o no se puede leer (sin juzgar: puede no estar instalado)."""
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
        return r if isinstance(r, dict) else None
    except (OSError, ValueError) as e:
        print(f"CAUSA=VIGIA_RECUPERA {type(e).__name__}", flush=True)
        return None


def disco_raiz() -> int | None:
    """Bytes disponibles en / para un usuario normal (f_bavail), o None si no se pueden leer."""
    try:
        return shutil.disk_usage("/").free
    except OSError as e:
        print(f"CAUSA=VIGIA_DISCO {type(e).__name__}", flush=True)
        return None


async def pasada(entorno: dict, http: httpx.AsyncClient, unidad: dict | None, conecta, estado_f: pathlib.Path,
                 ahora: datetime | None = None, disco_libre: int | None = None, respaldo: dict | None = None,
                 nodo: datetime | None = None, recupera: dict | None | bool = False, orderflow: bool = False) -> dict:
    """Una pasada del interruptor. conecta(): la conexion a la base (o lanza). Devuelve lo que publica. disco_libre,
    respaldo y nodo los lee principal() (disco_raiz, unidad_respaldo, marca_nodo); a None, sin juzgar. orderflow: mirar
    si el colector de order-flow escribe (si no se puede leer, sin juzgar: no da la base por caida)."""
    ahora = ahora or datetime.now(UTC)
    previo = lee_estado(estado_f)
    notificados = previo.get("notificados", {}) if isinstance(previo.get("notificados"), dict) else {}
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
        informe_semana = await db.fetchval("SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'informe' AND detalle->>'semana' = $1)", sem)
    except (TimeoutError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
        base_error = f"{type(e).__name__} {limpia(str(e))[:120]}"
    of_visto: dict | None | bool = False
    if orderflow and db is not None and not base_error:
        try:
            of_visto = {"ultimo": await db.fetchval(ORDERFLOW_SQL)}
        except (TimeoutError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            of_visto = None
            print(f"CAUSA=VIGIA_ORDERFLOW {type(e).__name__} {limpia(str(e))[:120]}", flush=True)
    actuales = problemas(ahora, unidad, entorno.get("MONITOR_SERVICE_RESULT"), base_error, latido, parte_hoy, informe_semana,
                         falla.read_text(encoding="utf-8").strip()[:200] if falla.exists() else None,
                         int(entorno.get("VIGIA_LATIDO_MIN") or LATIDO_MIN), bybit, disco_libre, respaldo, nodo,
                         pathlib.Path(informes, "APAGADO").exists(), recupera, of_visto)
    llegados = set()  # de los avisados con fecha que ya no salen, cuales llegaron de verdad (tarde)
    for k in [k for k in notificados if k.startswith(CON_FECHA) and k not in actuales]:
        if db is None or base_error:
            break
        try:
            tipo, cuando = k.split(":", 1)
            sql = ("SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'parte' AND (ts AT TIME ZONE 'UTC')::date = $1::date)" if tipo == "parte"
                   else "SELECT EXISTS (SELECT 1 FROM bot_evento WHERE tipo = 'informe' AND detalle->>'semana' = $1)")
            if await db.fetchval(sql, datetime.strptime(cuando, "%Y-%m-%d").date() if tipo == "parte" else cuando):
                llegados.add(k)
        except (ValueError, OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            base_error = f"{type(e).__name__} {limpia(str(e))[:120]}"
    nuevos, resueltos, caducados = transicion(notificados, actuales, base_error is not None, frozenset(llegados),
                                              sin_juzgar(ahora, latido, bybit, int(entorno.get("VIGIA_LATIDO_MIN") or LATIDO_MIN),
                                                         disco_libre, respaldo, nodo, recupera, of_visto))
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
        await en_la_base(db, "INSERT INTO bot_evento (tipo, enviada, detalle) VALUES ('vigia', true, $1::jsonb)", js({"texto": texto}))
    publica = {"ts": ahora.isoformat(), "problemas": actuales, "notificados": notificados, "envio": envio,
               "canal": "puente" if token and chat else "sin canal", "sin_juzgar": sin_leer(disco_libre, respaldo, nodo, recupera, of_visto)}
    for texto in publica["sin_juzgar"].values():
        print(f"sin juzgar: {texto}", flush=True)
    escribe_estado(estado_f, js(publica))
    if db is not None:
        await en_la_base(db, "INSERT INTO bot_estado (clave, ts, estado) VALUES ('vigia', $1, $2::jsonb)"
                             " ON CONFLICT (clave) DO UPDATE SET ts = excluded.ts, estado = excluded.estado", ahora, js(publica))
        await db.close()
    return publica


async def en_la_base(db, sql: str, *args) -> None:
    """Una escritura del interruptor que, si falla, se dice (CAUSA=VIGIA_BASE) y no lo tumba: su trabajo es avisar."""
    if db is None:
        return
    try:
        await db.execute(sql, *args)
    except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
        print(f"CAUSA=VIGIA_BASE {type(e).__name__} {limpia(str(e))[:160]}", flush=True)


async def principal():
    dsn = os.environ.get("BOT_PG_DSN") or "postgresql:///coinalyze?host=/var/run/postgresql&user=coinalyze-ai"
    carpeta = pathlib.Path(os.environ.get("STATE_DIRECTORY") or "/var/lib/coinalyze-bot-vigia")
    async with httpx.AsyncClient() as http:
        p = await pasada(dict(os.environ), http, unidad_bot(), lambda: asyncpg.connect(dsn, timeout=10), carpeta / "estado.json",
                         disco_libre=disco_raiz(), respaldo=unidad_respaldo(), nodo=marca_nodo(), recupera=lee_recupera(),
                         orderflow=True)
    print(f"vigia: {len(p['problemas'])} problema(s) {sorted(p['problemas'])} · avisados {sorted(p['notificados'])}", flush=True)


if __name__ == "__main__":
    asyncio.run(principal())

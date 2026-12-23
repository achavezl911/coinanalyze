"""VIG-1 · LA ULTIMA LECTURA BUENA de cada fuente informativa. /api/healthz publica orderflow, libro y derivados* como
informativos (una bolsa callada no deshace un despliegue), y su latido solo dice que el PROCESO vive: con una bolsa
muerta desde ayer, /estado decia «libro 5 s». La edad que cuenta sale de las filas de cada una:
  orderflow, libro          el ultimo minuto de su cobertura con algo recibido (segundos y operaciones o fotos > 0), por
                            venue y activo. La cobertura va por minutos: un minuto con algo bueno cuenta entero
  derivados, :trimestrales  la recepcion de su ultima fila, que solo se escribe si algun valor cambio: un valor que se
                            repite sin cambiar NO es una lectura buena
  cualquier otro derivados:*  (sin tabla conocida aqui, o sin permiso para leerla) la ultima vez que su latido dijo ok:
                            pipeline_heartbeat solo guarda el estado de ahora, asi que lo recuerda el vigia (estado.json)
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import asyncpg

INFORMATIVAS = ("orderflow", "libro", "derivados")  # las de app/rutas/operacion.py HEALTHZ_INFORMATIVOS (lo ata una prueba)
CDMX = ZoneInfo("America/Mexico_City")
FUENTES_VENTANA = timedelta(minutes=15)  # se lee desde esto antes de la ultima lectura; lo anterior lo recuerda el vigia
FUENTES_ATRAS = timedelta(days=3)  # sin memoria: libro_cobertura guarda tres dias de minutos enteros (LIBRO_RETENTION_DAYS)
SIN_LECTURA = timedelta(minutes=10)  # /estado: la cobertura se escribe hasta 2-3 min tarde y un minuto vacio es normal
_MINUTO = "SELECT venue, symbol, ts AS ini, ts + interval '1 minute' AS fin FROM {} WHERE ts >= $1 AND ts <= $2 AND segundos > 0"
_VIVO = "SELECT venue, symbol, recibido AS ini, recibido AS fin FROM derivados_vivo WHERE ts >= $1 AND ts <= $2 AND "
FUENTES_SQL = {  # por servicio, sus lecturas buenas entre $1 y $2; los rangos de symbol son los del indice (symbol, ts, venue)
    "orderflow": _MINUTO.format("orderflow_cobertura") + " AND operaciones > 0",
    "libro": _MINUTO.format("libro_cobertura") + " AND fotos > 0",
    "derivados": _VIVO + "symbol IN ('BTC', 'ETH', 'SOL')",
    "derivados:trimestrales": " UNION ALL ".join(_VIVO + r for r in (
        "symbol > 'BTC' AND symbol < 'ETH'", "symbol > 'ETH' AND symbol < 'SOL'", "symbol > 'SOL'")),
}
SERIES_SQL = ("WITH b AS ({}), h AS (SELECT *, lag(fin) OVER (PARTITION BY venue, symbol ORDER BY ini) AS antes FROM b)"
              " SELECT venue, symbol, min(ini) AS primera, max(fin) AS ultima, array_agg(ARRAY[antes, ini] ORDER BY ini)"
              " FILTER (WHERE ini - antes >= $3) AS huecos FROM h GROUP BY 1, 2")
LATIDOS_SQL = "SELECT service, status, updated_at FROM pipeline_heartbeat WHERE split_part(service, ':', 1) = ANY($1)"
LATIDOS = "latidos"  # en «sin_leer», pipeline_heartbeat: no es un servicio
SIN_PERMISO = asyncpg.InsufficientPrivilegeError.__name__
PERMISO = "permiso"  # en fuentes_mal(), lo que no se puede vigilar por ningun lado: tampoco
_MESES = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1)}


async def lee_fuentes(db, ahora: datetime, desde: dict) -> dict:
    """{"series": {id: {"primera", "ultima", "huecos": [(desde, hasta)]}}, "latidos": {servicio: (ok, hora)}, "filas":
    servicios leidos por sus filas, "sin_leer": {servicio: causa, o LATIDOS: causa}}. id = «servicio venue symbol». Los
    huecos, de SIN_LECTURA o mas y ya cerrados. desde: {servicio: desde cuando se lee}. Cada tabla se lee por su cuenta: la que
    falta no calla a las demas. Un servicio que no se puede leer no se juzga; si es por permiso o porque no existe la tabla, se
    juzga por su latido. Si la conexion se cae, lanza."""
    out: dict = {"series": {}, "latidos": {}, "filas": [], "sin_leer": {}}
    try:
        for servicio, ok, hora in await db.fetch(LATIDOS_SQL, list(INFORMATIVAS), timeout=10):
            out["latidos"][servicio] = (ok == "ok", hora)
    except (TimeoutError, asyncpg.PostgresError) as e:
        out["sin_leer"][LATIDOS] = type(e).__name__
    for servicio, sql in FUENTES_SQL.items():
        try:
            filas = await db.fetch(SERIES_SQL.format(sql), desde[servicio], ahora, SIN_LECTURA, timeout=10)
        except (TimeoutError, asyncpg.PostgresError) as e:
            out["sin_leer"][servicio] = type(e).__name__
            continue
        out["filas"].append(servicio)
        for f in filas:
            out["series"][f"{servicio} {f['venue']} {f['symbol']}"] = {
                "primera": f["primera"], "ultima": min(f["ultima"], ahora), "huecos": [tuple(h) for h in f["huecos"] or []]}
    return out


def por_latido(lectura: dict) -> dict:
    """{servicio: (ok, hora)} de los que se juzgan por su latido: sin tabla conocida, sin permiso para leerla o sin ella."""
    return {s: x for s, x in lectura["latidos"].items() if s not in FUENTES_SQL
            or lectura["sin_leer"].get(s) in (SIN_PERMISO, "UndefinedTableError")}


def vence(serie: str) -> datetime | None:
    """Cuando vence el contrato de una serie de derivados:trimestrales (08:00Z), o None si no lo es o no se reconoce:
    BTCUSDT_270326 (Binance), BTCUSDT-26MAR27 (Bybit lineal) y BTCUSDH27 (inverso: el ultimo viernes del mes)."""
    if not serie.startswith("derivados:trimestrales "):
        return None
    symbol = serie.rsplit(" ", 1)[1]
    try:
        if m := re.search(r"_(\d\d)(\d\d)(\d\d)$", symbol):
            return datetime(2000 + int(m[1]), int(m[2]), int(m[3]), 8, tzinfo=UTC)
        if m := re.search(r"-(\d{1,2})([A-Z]{3})(\d\d)$", symbol):
            return datetime(2000 + int(m[3]), _MESES[m[2]], int(m[1]), 8, tzinfo=UTC)
        if m := re.search(r"([HMUZ])(\d\d)$", symbol):
            mes = {"H": 3, "M": 6, "U": 9, "Z": 12}[m[1]]
            fin = datetime(2000 + int(m[2]), mes, 31 if mes in (3, 12) else 30, 8, tzinfo=UTC)
            return fin - timedelta(days=(fin.weekday() - 4) % 7)
    except (KeyError, ValueError):
        pass
    return None


def hora_cdmx(t: datetime, ahora: datetime) -> str:
    """«08:15 (CDMX)», con su dia si no es el de ahora."""
    t, hoy = t.astimezone(CDMX), ahora.astimezone(CDMX).date()
    return f"{t:%H:%M} (CDMX)" + ("" if t.date() == hoy else f" del {t:%Y-%m-%d}")


def nombra_series(series, todas) -> str:
    """«libro bybit_linear, orderflow okx_spot (BTC, ETH)»: el activo solo se dice si no estan todos los de su venue."""
    grupos: dict = {}
    for s in sorted(series):
        servicio, venue, symbol = (*s.split(" "), "", "")[:3]
        grupos.setdefault((servicio, venue), []).append(symbol)
    return ", ".join(f"{s} {v}".strip() + ("" if not v or len(xs) == sum(t.startswith(f"{s} {v} ") for t in {*todas, *series})
                                           else f" ({', '.join(xs)})") for (s, v), xs in grupos.items())


def fuentes_mal(ahora: datetime, lectura: dict, memoria: dict, fallan: set) -> dict:
    """{servicio: lo que dice /estado en vez de la edad de su latido} de las fuentes sin lectura buena. Pura. memoria: las
    ultimas lecturas buenas que recuerda el vigia ({id: hora}); fallan: los servicios que healthz da por failing. Y, en
    PERMISO, las fuentes que no se pueden vigilar: ni sus filas ni su latido, por permiso."""
    out, latidos, vivas = {}, por_latido(lectura), {}
    for s in {*memoria, *lectura["series"]}:
        if s.split(" ")[0] in lectura["filas"] and " " in s and not ((v := vence(s)) and v <= ahora):
            vivas[s] = max(x for x in (memoria.get(s), lectura["series"].get(s, {}).get("ultima")) if x)
    for servicio in lectura["filas"]:
        suyas = {s: u for s, u in vivas.items() if s.split(" ")[0] == servicio}
        malas: dict = {}
        for s, u in suyas.items():
            if ahora - u >= SIN_LECTURA:
                malas.setdefault(u.replace(second=0, microsecond=0), []).append(s)
        if not suyas:
            if servicio in lectura["latidos"]:
                out[servicio] = f"sin lectura buena en los ultimos {FUENTES_ATRAS.days} dias"
        elif sum(map(len, malas.values())) == len(suyas) and len(malas) == 1:
            out[servicio] = f"sin lectura buena desde las {hora_cdmx(next(iter(malas)), ahora)}"
        elif malas:
            partes = [f"{nombra_series(xs, suyas).replace(servicio + ' ', '')} sin lectura buena desde las {hora_cdmx(u, ahora)}"
                      for u, xs in sorted(malas.items())]
            out[servicio] = f"{len(suyas) - sum(map(len, malas.values()))} de {len(suyas)} series al dia ({'; '.join(partes)})"
    for servicio, (ok, hora) in latidos.items():
        u = hora if ok else memoria.get(servicio)
        if not ok and u is None:
            out[servicio] = "sin lectura buena (no se sabe desde cuando)"
        elif not ok or ahora - u >= SIN_LECTURA:
            out[servicio] = f"sin lectura buena desde las {hora_cdmx(u, ahora)}"
    sin_leer = lectura["sin_leer"]
    for servicio in fallan:
        if servicio not in latidos and (servicio in sin_leer or (LATIDOS in sin_leer and servicio.split(":")[0] in INFORMATIVAS
                                                                 and servicio not in lectura["filas"])):
            out[servicio] = "su latido dice que falla y no pude leer su ultima lectura buena"
    if ciegas := [s for s in FUENTES_SQL if sin_leer.get(s) == SIN_PERMISO and s not in latidos]:
        out[PERMISO] = f"no puedo vigilar {'las fuentes' if len(ciegas) == len(FUENTES_SQL) else ', '.join(ciegas)}: falta permiso"
    return out


def hora_iso(x) -> datetime | None:
    """La hora ISO con zona, o None si no lo es."""
    try:
        t = datetime.fromisoformat(x) if isinstance(x, str) else None
    except ValueError:
        return None
    return t if t and t.tzinfo else None


async def para_estado(db, fallan: set) -> dict:
    """Lo que /estado y el parte dicen de cada fuente sin lectura buena (fuentes_mal); si no se puede leer, no se calla."""
    ahora = datetime.now(UTC)
    try:
        f = await db.fetchrow("SELECT ts, estado->'fuentes'->'ultimas' AS u FROM bot_estado WHERE clave = 'vigia'")
        m = json.loads(f["u"]) if f and isinstance(f["u"], str) else f["u"] if f else None
        m = {k: t for k, x in m.items() if (t := hora_iso(x))} if isinstance(m, dict) else {}
        desde = max(ahora - FUENTES_ATRAS, min(ahora, f["ts"]) - FUENTES_VENTANA) if m else ahora - FUENTES_ATRAS
        return fuentes_mal(ahora, await lee_fuentes(db, ahora, dict.fromkeys(FUENTES_SQL, desde)), m, fallan)
    except (TimeoutError, OSError, ValueError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
        return {k: f"su latido dice que falla y no pude leer su ultima lectura buena ({type(e).__name__})"
                for k in fallan if k.split(":")[0] in INFORMATIVAS}

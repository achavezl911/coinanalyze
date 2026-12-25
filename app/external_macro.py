from __future__ import annotations

import asyncio
import csv
import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from html import unescape
from io import StringIO
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
import httpx

from app.config import Settings
from app.db import ServiceOwnership, fenced_transaction

LOGGER = logging.getLogger(__name__)
USER_AGENT = "CoinalyzeOperatorDashboard/1.5.0 (market-context; contact: local-operator)"
FRED_SERIES = {
    "treasury_2y": ("DGS2", "Treasury 2Y"),
    "real_yield_10y": ("DFII10", "Tasa real 10Y"),
    "usd_broad": ("DTWEXBGS", "Dolar amplio"),
    "nasdaq": ("NASDAQCOM", "Nasdaq Composite"),
    "sp500": ("SP500", "S&P 500"),
    "vix": ("VIXCLS", "VIX"),
}
CORE_SERIES = (*FRED_SERIES, "stablecoin_supply_usd")
# M-04: edad maxima en dias de calendario (hoy UTC - observed_on). Pasada, la serie ni vota ni
# cuenta en cobertura ni en confianza. Mercado diario: FRED publica al dia habil siguiente, y
# el peor caso rutinario es un festivo en lunes (dato del viernes, visto el martes: 5 d).
# usd_broad (H.10) sale los lunes con la semana hasta el viernes: 10 d el lunes antes de
# publicar, 11 si el lunes es festivo. Stablecoins: DefiLlama diario, 0-1 d.
MAX_AGE_DAYS = {
    "treasury_2y": 7,
    "real_yield_10y": 7,
    "usd_broad": 12,
    "nasdaq": 7,
    "sp500": 7,
    "vix": 7,
    "stablecoin_supply_usd": 3,
}
# L43-R: el `source` que cada lector escribe en macro_event -> la fuente que lo publica, que es como se nombra y como se
# cuenta. Una fuente puede tener varios lectores: el .ics de BLS y su pagina anual son la misma, y la cubre cualquiera de
# los dos. Cada fuente publica hasta donde publica: mas alla de su ultimo evento no hay «sin eventos», hay «sin dato de
# calendario», y lo que publique una no cubre a la otra. Un `source` que no este aqui no cubre a ninguna.
FUENTES_CALENDARIO = {"BLS calendar": "BLS", "BLS schedule": "BLS", "Federal Reserve": "FOMC"}
VENTANA_EVENTO = timedelta(hours=72)
# MAC-1: las fechas pasadas que una pasada puede retirar. Con mas, lo que falla es la lectura y no la tabla: no se toca ninguna.
TOPE_PASADAS = 3
CALENDARIO_POR_ACABAR = timedelta(days=14)
# Los nombres de BLS que se guardan, ENTEROS. Buscando el nombre dentro del titulo, «Employment Situation of Veterans» entraba como NFP.
EVENTOS_BLS = {
    "employment situation": "NFP / Empleo EE.UU.",
    "consumer price index": "CPI EE.UU.",
    "producer price index": "PPI EE.UU.",
    "job openings and labor turnover survey": "JOLTS EE.UU.",
}
# MAC-1: la hora de Nueva York a la que sale cada una y su nombre tal cual lo escribe BLS. Es una segunda guarda: a otra hora solo
# se guarda con ese nombre letra por letra.
PUBLICACION_BLS = {
    "NFP / Empleo EE.UU.": (time(8, 30), "Employment Situation"),
    "CPI EE.UU.": (time(8, 30), "Consumer Price Index"),
    "PPI EE.UU.": (time(8, 30), "Producer Price Index"),
    "JOLTS EE.UU.": (time(10, 0), "Job Openings and Labor Turnover Survey"),
}
EASTERN = ZoneInfo("America/New_York")
# El .ics de BLS declara su zona con un nombre propio que no es de la base IANA; US/Eastern es un
# nombre viejo que el tzdata del sistema puede no traer.
TZID_ALIAS = {"US-Eastern": "America/New_York", "US/Eastern": "America/New_York"}
MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "",
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        )
    )
    if name
}
# MAC-1: lo que la Fed anota tras los dias de una fila, y si la fila es una reunion. Los recortes de tipos de marzo de 2020
# salieron de reuniones «(unscheduled)»; un «(notation vote)» aprueba un documento sin reunirse. Una nota que no este aqui no
# se guarda y se dice.
NOTAS_FOMC = {"unscheduled": True, "notation vote": False, "cancelled": False, "canceled": False}


def parse_fred_csv(text: str, series_id: str, target: str) -> list[tuple[str, date, float, str]]:
    rows: list[tuple[str, date, float, str]] = []
    for row in csv.DictReader(StringIO(text)):
        raw_value = row.get(series_id)
        raw_date = row.get("observation_date") or row.get("DATE")
        if not raw_date or raw_value in (None, "", "."):
            continue
        try:
            value = float(raw_value)
            observed = date.fromisoformat(raw_date)
        except (TypeError, ValueError):
            continue
        rows.append((target, observed, value, f"FRED:{series_id}"))
    return rows


def parse_stablecoin_history(text: str, cutoff: date) -> list[tuple[str, date, float, str]]:
    payload = json.loads(text)
    rows: list[tuple[str, date, float, str]] = []
    for item in payload if isinstance(payload, list) else []:
        try:
            observed = datetime.fromtimestamp(int(item["date"]), tz=UTC).date()
            value = float(item["totalCirculatingUSD"]["peggedUSD"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if observed >= cutoff and value > 0:
            rows.append(("stablecoin_supply_usd", observed, value, "DefiLlama stablecoins"))
    return rows


def parse_coinglass_etf(text: str) -> list[tuple[str, date, float, str]]:
    payload = json.loads(text)
    if str(payload.get("code")) not in {"0", "200"}:
        raise ValueError(payload.get("msg") or "CoinGlass ETF response rejected")
    rows: list[tuple[str, date, float, str]] = []
    for item in payload.get("data") or []:
        try:
            observed = datetime.fromtimestamp(int(item["timestamp"]) / 1000, tz=UTC).date()
            value = float(item["flow_usd"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        rows.append(("btc_etf_flow_usd", observed, value, "CoinGlass ETF"))
    return rows


def _unfold_ics(text: str) -> list[str]:
    lines: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith((" ", "\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    return lines


class ZonaDesconocida(ValueError):
    """Un TZID que no se sabe leer: el evento no tiene hora."""


def _instante_ics(parametros: str, valor: str) -> datetime:
    """DTSTART en UTC: con Z ya lo es; con TZID esta en esa zona; sin ninguna de las dos, Este de EE.UU."""
    if valor.endswith("Z"):
        return datetime.strptime(valor, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    zona = EASTERN
    for parametro in parametros.split(";"):
        nombre, _, tzid = parametro.partition("=")
        if nombre.upper() == "TZID":
            tzid = tzid.strip('"')
            try:
                zona = ZoneInfo(TZID_ALIAS.get(tzid, tzid))
            except (KeyError, ValueError, OSError) as exc:  # ZoneInfoNotFoundError es KeyError
                raise ZonaDesconocida(tzid) from exc
    return datetime.strptime(valor, "%Y%m%dT%H%M%S").replace(tzinfo=zona).astimezone(UTC)


def _nombre_bls(summary: str) -> str | None:
    return EVENTOS_BLS.get(" ".join(unescape(summary).replace("\\,", ",").split()).lower())


def _es_la_publicacion(label: str, nombre: str, event_at: datetime) -> bool:
    hora, exacto = PUBLICACION_BLS[label]
    return event_at.astimezone(EASTERN).time() == hora or nombre.strip() == exacto


def _bloques_ics(text: str) -> Iterator[dict[str, str]]:
    block: dict[str, str] | None = None
    for line in _unfold_ics(text):
        if line == "BEGIN:VEVENT":
            block = {}
        elif line == "END:VEVENT" and block is not None:
            yield block
            block = None
        elif block is not None and ":" in line:
            key, value = line.split(":", 1)
            name, _, parametros = key.partition(";")
            block[name] = value
            block[f"{name}_PARAMS"] = parametros


def parse_bls_calendar(text: str) -> list[tuple[str, datetime, str, int, str]]:
    events: list[tuple[str, datetime, str, int, str]] = []
    for block in _bloques_ics(text):
        label = _nombre_bls(block.get("SUMMARY", ""))
        raw = block.get("DTSTART")
        if not label or not raw:
            continue
        try:
            event_at = _instante_ics(block["DTSTART_PARAMS"], raw)
        except ZonaDesconocida as exc:
            LOGGER.warning(
                "bls_calendar_evento_descartado motivo=tzid_desconocido tzid=%r evento=%r dtstart=%s",
                str(exc), label, raw,
            )
            continue
        except ValueError:
            continue
        if not _es_la_publicacion(label, block["SUMMARY"], event_at):
            LOGGER.warning(
                "bls_calendar_evento_descartado motivo=otra_hora nombre=%r evento=%r dtstart=%s", block["SUMMARY"], label, raw
            )
            continue
        events.append((f"bls-{label.split()[0].lower()}-{event_at:%Y%m%d%H%M}", event_at, label, 3, "BLS calendar"))
    return events


def _es_ajeno(block: Mapping[str, str]) -> bool:
    """Un evento con hora legible que parse_bls_calendar descarta por su hora: no es nuestro, y no le falta al .ics."""
    label = _nombre_bls(block.get("SUMMARY", ""))
    try:
        return bool(label) and not _es_la_publicacion(
            label, block["SUMMARY"], _instante_ics(block["DTSTART_PARAMS"], block["DTSTART"]))
    except (KeyError, ValueError):
        return False


def falta_en_el_ics(text: str, events: Sequence[EventoMacro]) -> str | None:
    """Lo que le falta al .ics para estar ENTERO (None: nada): su final, algun evento y la hora de cada uno de los suyos."""
    lines = _unfold_ics(text)
    faltan = [] if "END:VCALENDAR" in (line.strip() for line in lines) else ["cortado antes de su final"]
    if not events:
        faltan.append("ningun evento")
    suyos = [line for line in lines if line.startswith(("SUMMARY:", "SUMMARY;")) and _nombre_bls(line.partition(":")[2])]
    if sin_hora := len(suyos) - len(events) - sum(map(_es_ajeno, _bloques_ics(text))):
        faltan.append(f"{sin_hora} eventos sin hora legible")
    return ", ".join(faltan) or None


# L43-B · el .ics de BLS acaba en diciembre del año en curso; el año siguiente solo esta en su pagina anual.
FUENTE_BLS, FUENTE_BLS_PAGINA, FUENTE_FOMC = "BLS calendar", "BLS schedule", "Federal Reserve"
BLS_NOMBRES = EVENTOS_BLS  # una sola lista: los nombres enteros que busca parse_bls_calendar
# Dos fechas del mismo nombre a esta distancia o menos son la misma publicacion dada dos veces: por el .ics y por la pagina
# anual, o por la Fed antes y despues de moverla. Entre dos de verdad, lo minimo en las paginas de 2026 y 2027 son 16 dias (PPI,
# 14 y 30 de enero de 2026). MAC-2: con esto no se retira ninguna de BLS; para eso esta su sitio en la serie (_en_su_sitio).
MISMA_PUBLICACION = timedelta(days=15)
_FILA_BLS = re.compile(
    r'<td class="date-cell"><p>([^<]*)</p></td>\s*<td class="time-cell"><p>([^<]*)</p></td>\s*'
    r'<td class="desc-cell"><p><strong>([^<]*)</strong>'
)
EventoMacro = tuple[str, datetime, str, int, str]


class PaginaBlsNoLeida(ValueError):
    """La pagina anual no dio ningun evento; el texto dice por que."""


async def _pagina_bls(client: httpx.AsyncClient, anio: int) -> str:
    try:
        return await _get(client, f"https://www.bls.gov/schedule/{anio}/home.htm")
    except httpx.HTTPStatusError as exc:
        raise PaginaBlsNoLeida(f"HTTP {exc.response.status_code}") from exc


def parse_bls_pagina(text: str, anio: int) -> tuple[list[EventoMacro], str | None]:
    """Los eventos de la pagina anual, con la clave del .ics, y lo que le falta para estar ENTERA (None: nada).

    Entera quiere decir que lo que no lista no existe: su final (`</html>`), los doce meses con al menos un evento cada
    uno (los de 2026 y 2027 tienen de 3 a 5), todas las filas con la forma conocida y los cuatro nombres, cada uno con su
    dia y su hora. Las horas son de Nueva York.
    """
    filas = _FILA_BLS.findall(text)
    meses = {" ".join(_plain_html(h).lower().split()) for h in re.findall(r"<h1[^>]*>(.*?)</h1>", text, re.S)}
    events: list[EventoMacro] = []
    ilegibles = ajenos = 0
    for fecha, hora, nombre in filas:
        label = BLS_NOMBRES.get(" ".join(unescape(nombre).lower().split()))
        if label is None:
            continue
        try:
            local = datetime.strptime(f"{fecha.strip()} {hora.strip()}", "%A, %B %d, %Y %I:%M %p")
        except ValueError:
            ilegibles += 1
            continue
        if local.year != anio or local.strftime("%A") != fecha.split(",")[0].strip():
            ilegibles += 1
            continue
        event_at = local.replace(tzinfo=EASTERN).astimezone(UTC)
        if not _es_la_publicacion(label, unescape(nombre), event_at):
            LOGGER.warning("bls_pagina_evento_descartado motivo=otra_hora nombre=%r evento=%r fecha=%s", nombre, label, event_at.isoformat())
            ajenos += 1
            continue
        key = f"bls-{label.split()[0].lower()}-{event_at:%Y%m%d%H%M}"
        events.append((key, event_at, label, 3, FUENTE_BLS_PAGINA))
    if not events:
        raise PaginaBlsNoLeida(f"ningun evento de {anio} en {len(filas)} filas")
    con_eventos = {e[1].astimezone(EASTERN).month for e in events}
    faltan = [
        f"sin {m} {anio}" if f"{m} {anio}" not in meses else f"sin eventos en {m} {anio}"
        for m, n in MONTHS.items() if f"{m} {anio}" not in meses or n not in con_eventos
    ]
    if "</html>" not in text.lower():
        faltan.append("cortada antes de su final")
    faltan += [f"sin {label}" for label in BLS_NOMBRES.values() if label not in {e[2] for e in events}]
    if ilegibles:
        faltan.append(f"{ilegibles} eventos sin dia u hora legibles")
    # Una fila con otra clase no casa con _FILA_BLS ni con el recuento de celdas: se cuentan tambien los nombres.
    nombrados = sum(
        " ".join(unescape(n).lower().split()) in BLS_NOMBRES for n in re.findall(r"<strong[^>]*>([^<]*)</strong>", text)
    )
    if text.count('class="desc-cell"') != len(filas) or nombrados != len(events) + ilegibles + ajenos:
        faltan.append("filas con otra forma")
    return events, ", ".join(faltan) or None


def _anio_ny(instante: datetime) -> int:
    return instante.astimezone(EASTERN).year


def _misma_publicacion(
    unos: Sequence[EventoMacro], otros: Sequence[EventoMacro]
) -> list[tuple[EventoMacro, EventoMacro]]:
    """Parejas del mismo nombre a MISMA_PUBLICACION o menos: primero la mas cercana, y cada evento una sola vez."""
    parejas, usados = [], set()
    for _, uno, otro in sorted(
        (abs(uno[1] - otro[1]), uno, otro)
        for uno in unos for otro in otros
        if uno[2] == otro[2] and abs(uno[1] - otro[1]) <= MISMA_PUBLICACION
    ):
        if uno[0] not in usados and otro[0] not in usados:
            usados |= {uno[0], otro[0]}
            parejas.append((uno, otro))
    return parejas


def _avisa_retiradas(fuente: str, sobran: Sequence[EventoMacro], movidos: Mapping[str, EventoMacro]) -> None:
    """Lo retirado se borra, como lo movido: el rastro que queda es este aviso, con su nombre y su fecha."""
    for g in sobran:
        nueva = movidos.get(g[0])
        LOGGER.warning(
            "%s_fecha_retirada evento=%r fecha=%s ahora=%s",
            fuente, g[2], g[1].isoformat(), nueva[1].isoformat() if nueva else "ninguna fuente la da",
        )


def _ics_alcanza(g: EventoMacro, ics: Sequence[EventoMacro]) -> bool:
    """El .ics, entero, tendria que dar `g`: trae ese nombre antes y despues de ella, o algun evento de los nuestros en cada
    mes de su año (asi alcanza tambien a la ultima del año)."""
    suyas = [e[1] for e in ics if e[2] == g[2]]
    meses = {e[1].astimezone(EASTERN).month for e in ics if _anio_ny(e[1]) == _anio_ny(g[1])}
    return len(meses) == 12 or (bool(suyas) and min(suyas) < g[1] < max(suyas))


def _casa(faltan: Sequence[EventoMacro], caben: Mapping[str, Sequence[EventoMacro]]) -> dict[str, EventoMacro]:
    """A cada una que falta, por orden de fecha, la primera nueva de su sitio que quede libre: asi casan todas las que pueden."""
    casadas: dict[str, EventoMacro] = {}
    usadas: set[str] = set()
    for g in faltan:
        nueva = next((e for e in caben[g[0]] if e[0] not in usadas), None)
        if nueva:
            usadas.add(nueva[0])
            casadas[g[0]] = nueva
    return casadas


def _en_su_sitio(
    guardados: Sequence[EventoMacro], faltan: Iterable[EventoMacro], nuevas: Sequence[EventoMacro]
) -> dict[str, EventoMacro]:
    """MAC-2 · {clave de una guardada que ya no se da: la fecha nueva de ese nombre que ocupa su sitio}. Es la prueba de que se movio.

    El sitio de una publicacion es lo que hay entre la guardada anterior y la siguiente de su nombre, sin contarlas; no son
    unos dias fijos: en 2025, 2026 y 2027 entre dos seguidas hay de 16 dias (PPI, enero de 2026) a 76 (el cierre del gobierno
    de 2025), y JOLTS sale dos veces en un mismo mes dos o tres veces al año. A la primera y a la ultima guardadas las limita su
    año, y ahi una nueva puede ser la que sigue y no la que falta: solo prueban algo si en ese año no hay mas nuevas que faltas.

    Cada nueva prueba una sola mudanza. Con menos nuevas que faltas en el mismo sitio no se sabe cual se movio y cual es un nombre
    retocado: no sale ninguna. Por eso solo se da la que casa se repartan como se repartan (sin ella casaria una menos).
    """
    faltan, sitios = sorted(faltan, key=lambda g: g[1]), {}
    for nombre in {g[2] for g in faltan}:
        suyas, libres = ([e for e in x if e[2] == nombre] for x in (faltan, sorted(nuevas, key=lambda e: e[1])))
        serie = [g[1] for g in guardados if g[2] == nombre]
        por_anio = Counter(_anio_ny(e[1]) for e in libres)
        por_anio.subtract(_anio_ny(g[1]) for g in suyas)
        caben: dict[str, list[EventoMacro]] = {}
        for g in suyas:
            antes, despues = max((t for t in serie if t < g[1]), default=None), min((t for t in serie if t > g[1]), default=None)
            anio = _anio_ny(g[1])
            caben[g[0]] = [] if (antes is None or despues is None) and por_anio[anio] > 0 else [
                e for e in libres
                if (_anio_ny(e[1]) >= anio if antes is None else e[1] > antes) and (_anio_ny(e[1]) <= anio if despues is None else e[1] < despues)
            ]
        casadas = _casa(suyas, caben)
        sitios |= {k: e for k, e in casadas.items() if len(_casa([g for g in suyas if g[0] != k], caben)) < len(casadas)}
    return sitios


def une_bls(
    ics: Sequence[EventoMacro],
    ics_entero: bool,
    paginas: Mapping[int, list[EventoMacro]],
    guardados: Sequence[EventoMacro],
    ahora: datetime,
    por_probar: dict[str, str] | None = None,
) -> tuple[list[EventoMacro], list[EventoMacro]]:
    """(lo que se escribe, lo guardado que sobra). `ics` vacio: esta vez no se leyo. `paginas`: solo las que se leyeron
    ENTERAS, por su año.

    Si el .ics y la pagina dan dos fechas para la misma publicacion, valen las dos (si ya paso, la del .ics); si no se leyo entero, valen ademas
    las que tenia guardadas. Una fecha guardada y aun futura que un fichero leido entero tendria que dar y no da SOBRA solo si
    otra nueva ocupa su sitio (MAC-2, _en_su_sitio). Sin esa prueba se queda: puede ser un nombre retocado, y que falte
    una publicacion de verdad es peor que que sobre una (bls_futuras_sin_prueba las dice).

    `por_probar` {la vieja: la nueva} es lo que se recuerda de una lectura a otra: una fecha nueva que entro cuando la vieja aun
    no se podia retirar, por un .ics cortado o porque el otro fichero seguia dando la vieja. En la lectura en que ya se puede, la
    nueva no lo parece: esta guardada.
    """
    por_probar = {} if por_probar is None else por_probar
    claves = {g[0] for g in guardados}
    del_ics = {e[0]: e for e in ics}
    if not ics_entero:
        del_ics = {g[0]: g for g in guardados if g[4] == FUENTE_BLS} | del_ics
    de_pagina = {e[0]: e for eventos in paginas.values() for e in eventos}
    ficheros = (list(ics), list(de_pagina.values()))
    # Dos fechas distintas solo si el .ics tendria que dar la de la pagina. Si no llega hasta ella no la niega: el JOLTS del 1 de
    # diciembre movido al 21 no es el del 5 de enero, que todavia no trae.
    suyas_ics = list(del_ics.values())
    for uno, otro in _misma_publicacion(
        [e for e in suyas_ics if e[0] not in de_pagina],
        [e for e in de_pagina.values() if e[0] not in del_ics and _ics_alcanza(e, suyas_ics)],
    ):
        LOGGER.warning(
            "bls_fechas_distintas evento=%r ics=%s pagina=%s vale=%s",
            uno[2], uno[1].isoformat(), otro[1].isoformat(), "las_dos" if otro[1] >= ahora else "ics",
        )
        if otro[1] < ahora:
            del de_pagina[otro[0]]
    leidos = {k: del_ics.get(k, e) for k, e in de_pagina.items()} | {e[0]: e for e in ics}
    enteras = leidos if ics_entero else {k: leidos[k] for k in de_pagina}  # lo que da un fichero leido entero

    # Si solo uno de los dos ha dejado de dar una, no sale, pero cuenta: la nueva puede ser la suya y no la de al lado.
    da_ics, da_pagina = ({e[0] for e in fichero} for fichero in ficheros)
    sin_una = [
        g for g in guardados
        if (_anio_ny(g[1]) in paginas and g[0] not in da_pagina) or (ics_entero and g[0] not in da_ics and _ics_alcanza(g, ics))
    ]
    faltan = [g for g in sin_una if g[0] not in leidos and g[0] not in del_ics]
    nuevas, serie = [e for k, e in enteras.items() if k in por_probar.values()], [g for g in guardados if g[0] not in por_probar.values()]
    movidos = {k: e for k, e in _en_su_sitio(serie, [g for g in sin_una if g in serie], nuevas).items() if por_probar.get(k) == e[0]}
    movidos |= _en_su_sitio(guardados, sin_una, [e for k, e in enteras.items() if k not in claves])
    sobran = [g for g in faltan if g[1] >= ahora and g[0] in movidos]
    _avisa_retiradas("bls", sobran, movidos)

    for fichero in filter(None, ficheros):
        suyas, hasta = {e[0] for e in fichero}, max(e[1] for e in fichero)
        for vieja in [k for k, nueva in por_probar.items() if {k, nueva} <= suyas]:
            del por_probar[vieja]  # da las dos: son dos publicaciones
        siguen = [g for g in guardados if g[0] not in suyas and g[1] <= hasta and g not in sobran]
        nuevas = [e for e in fichero if e[0] in leidos and e[0] not in claves]
        por_probar |= {k: e[0] for k, e in _en_su_sitio(guardados, siguen, nuevas).items()}
    return list(leidos.values()), sobran


def _plain_html(value: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", value)).strip()


def parse_fomc_calendar(text: str) -> list[tuple[str, datetime, str, int, str]]:
    return [evento for _, _, eventos, _ in _anios_fomc(text) for evento in eventos]


_DIAS_FOMC = re.compile(r"(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\s*\**\s*(?:\(([^()]*)\)\s*\**)?")


def _mes(texto: str) -> int | None:
    """El numero de un mes escrito entero o abreviado con tres letras o mas («Apr», «Sept.»)."""
    texto = texto.strip().rstrip(".").lower()
    return next((n for nombre, n in MONTHS.items() if len(texto) >= 3 and nombre.startswith(texto)), None)


def _decision_fomc(meses: str, uno: int, dos: int | None, year: int, *, primera: bool, sola: bool) -> date | None:
    """El dia de la decision, que es el ultimo de la reunion. None: no se lee, y no se inventa.

    «Apr/May 30-1» acaba en el segundo mes. «Dec/Jan 31-1» acaba en enero del año siguiente al de su encabezado, salvo que
    abra la lista de su año: entonces empezo en diciembre del anterior. Si es la unica fila no se sabe cual de las dos.
    """
    numeros = [_mes(m) for m in re.split(r"[/–-]", meses)]
    try:
        if len(numeros) == 1 and numeros[0] and (dos is None or uno < dos):
            return date(year, numeros[0], dos or uno)
        if len(numeros) != 2 or None in numeros or dos is None or numeros[1] != numeros[0] % 12 + 1:
            return None
        cruza = numeros[0] == 12
        if cruza and sola:
            return None
        year -= cruza and primera
        empieza, acaba = date(year, numeros[0], uno), date(year + cruza, numeros[1], dos)
    except ValueError:
        return None
    return acaba if (acaba - empieza).days <= 7 else None


def _anios_fomc(text: str) -> list[tuple[int, int, list[EventoMacro], list[str]]]:
    """(año, reuniones que lista, las que se leen, las que llevan una nota desconocida) de cada encabezado de la pagina."""
    anios: list[tuple[int, int, list[EventoMacro], list[str]]] = []
    headings = list(
        re.finditer(
            r"<h4[^>]*>.*?(?P<year>20\d{2})\s+FOMC Meetings.*?</h4>",
            text,
            re.I | re.S,
        )
    )
    # Cada mes con la fecha de SU fila: si le falta, no se coge la de la siguiente.
    entry_pattern = re.compile(
        r'fomc-meeting__month[^>]*>(?P<month>(?:(?!</div>).)*)</div>(?:(?!fomc-meeting__month).)*?'
        r'fomc-meeting__date[^>]*>(?P<days>(?:(?!</div>).)*)</div>',
        re.I | re.S,
    )
    for index, heading in enumerate(headings):
        year = int(heading.group("year"))
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        bloque = text[heading.end() : end]
        filas = max(len(re.findall(f"fomc-meeting__{x}", bloque, re.I)) for x in ("month", "date"))
        sola = filas == 1
        events: list[EventoMacro] = []
        raras: list[str] = []
        for numero, match in enumerate(entry_pattern.finditer(bloque)):
            meses, dias = (" ".join(_plain_html(match.group(x)).split()) for x in ("month", "days"))
            leido = _DIAS_FOMC.fullmatch(dias)
            if leido is None:
                continue
            uno, dos, nota = leido.groups()
            if nota is not None:
                es_reunion = NOTAS_FOMC.get(nota.strip().lower())
                if es_reunion is None:
                    raras.append(f"{meses} {dias}"[:60])
                    continue
                if not es_reunion:
                    filas -= 1
                    continue
            dia = _decision_fomc(meses, int(uno), dos and int(dos), year, primera=numero == 0, sola=sola)
            if dia is None:
                continue
            event_at = datetime.combine(dia, time(14, 0), EASTERN).astimezone(UTC)
            events.append((f"fomc-{event_at:%Y%m%d}", event_at, "Decisión FOMC", 3, FUENTE_FOMC))
        anios.append((year, filas, events, raras))
    return anios


def _huecos_fomc(year: int, filas: int, events: Sequence[EventoMacro], raras: Sequence[str]) -> list[str]:
    """Lo que le falta a un año de la pagina de la Fed para estar entero."""
    huecos = []
    if raras:
        huecos.append(f"{len(raras)} reuniones de {year} con una nota desconocida ({'; '.join(raras)})")
    if ilegibles := filas - len(events) - len(raras):
        huecos.append(f"{ilegibles} reuniones de {year} sin fecha legible")
    suyos = {(e[1].astimezone(EASTERN).month - 1) // 3 for e in events if _anio_ny(e[1]) == year}
    if not huecos and len(suyos) < 4:
        huecos.append(f"un trimestre de {year} sin reuniones")
    return huecos


def anios_enteros_fomc(text: str, anio: int) -> tuple[set[int], str | None]:
    """(los años que la pagina de la Fed cubre, lo que le falta), de `anio` -el que corre en Nueva York- en adelante.

    La pagina publica unos años y no otros: cubre una fecha si trae el encabezado de SU año. De un año sin encabezado no
    dice nada, y solo es un fallo si es el que corre: el siguiente puede no estar publicado. Para estar entera ha de llegar
    hasta su final y, en cada año que cubre, traer todas las reuniones con su fecha y al menos una por trimestre (son ocho
    al año). Si le falta algo no cubre ninguno.
    """
    faltan = [] if "</html>" in text.lower() else ["cortada antes de su final"]
    anios = [x for x in _anios_fomc(text) if x[0] >= anio]
    cubre = {x[0] for x in anios}
    if anio not in cubre:
        faltan.append(f"sin {anio}")
    for x in anios:
        faltan += _huecos_fomc(*x)
    return (set(), ", ".join(faltan)) if faltan else (cubre, None)


def pasados_enteros_fomc(text: str, anio: int) -> tuple[set[int], str | None]:
    """(los años hasta `anio`, el que corre, que la pagina trae enteros, lo que le falta a los de antes).

    De un año ya publicado la Fed no quita reuniones: con menos de ocho leidas, o con un año sin encabezado en medio, a la
    pagina le falta un trozo y de lo pasado no cubre nada. Lo que le falte a `anio` o a su final lo dice anios_enteros_fomc.
    """
    anios = [x for x in _anios_fomc(text) if x[0] <= anio]
    if "</html>" not in text.lower() or not anios:
        return set(), None
    hay = {x[0] for x in anios}
    faltan = [f"sin {year}" for year in range(min(hay), anio) if year not in hay]
    for x in anios:
        huecos = _huecos_fomc(*x)
        if x[0] < anio:
            faltan += huecos
        if not huecos and len(x[2]) < 8:
            faltan.append(f"{len(x[2])} reuniones de {x[0]} y son ocho al año")
    return (set(), ", ".join(faltan)) if faltan else (hay, None)


def retira_fomc(
    leidos: Sequence[EventoMacro], enteros: set[int], guardados: Sequence[EventoMacro], ahora: datetime
) -> list[EventoMacro]:
    """Las reuniones guardadas y aun futuras que la Fed ya no da, de los años que su pagina cubre."""
    leidas, claves = {e[:2] for e in leidos}, {g[0] for g in guardados}
    sobran = [g for g in guardados if g[1] >= ahora and g[:2] not in leidas and _anio_ny(g[1]) in enteros]
    movidos = _misma_publicacion(sobran, [e for e in leidos if e[0] not in claves])
    _avisa_retiradas("fomc", sobran, {g[0]: e for g, e in movidos})
    return sobran


def _ics_cubre(g: EventoMacro, ics: Sequence[EventoMacro]) -> bool:
    """El .ics cubre una fecha pasada si trae ENTERO su año (algun evento de los nuestros en cada uno de los doce meses) y ese
    nombre antes y despues de ella. Sin leer, o a medias, `ics` llega vacio y no cubre nada."""
    suyas = [e[1] for e in ics if e[2] == g[2]]
    meses = {e[1].astimezone(EASTERN).month for e in ics if _anio_ny(e[1]) == _anio_ny(g[1])}
    return len(meses) == 12 and bool(suyas) and min(suyas) < g[1] < max(suyas)


def _a_otra_hora(g: EventoMacro, eventos: Iterable[EventoMacro]) -> bool:
    """MAC1-R: `g` no esta a ninguna hora de Nueva York que su publicacion REPITA en el fichero de su fuente. Una sola vez no
    es costumbre: es una movida. Si el fichero no repite ninguna, no se sabe la suya y no esta a otra."""
    veces = Counter(e[1].astimezone(EASTERN).time() for e in eventos if e[2] == g[2])
    habituales = {hora for hora, n in veces.items() if n > 1}
    return bool(habituales) and g[1].astimezone(EASTERN).time() not in habituales


def _pasadas_sin_listar(
    guardados: Sequence[EventoMacro],
    leidos: Sequence[EventoMacro],
    ics: Sequence[EventoMacro],
    paginas: Mapping[int, Sequence[EventoMacro]],
    ahora: datetime,
) -> list[EventoMacro]:
    """Lo guardado y ya PASADO que no esta en nada de lo leido.

    `ics` y `paginas` son solo lecturas enteras; `leidos`, todo lo que se escribe. Una fecha que la pagina anual da y
    une_bls cambia por la del .ics sigue estando en la pagina: no es de estas.
    """
    leidas = {e[:2] for e in (*leidos, *ics, *(e for eventos in paginas.values() for e in eventos))}
    return [g for g in guardados if g[1] < ahora and g[:2] not in leidas]


def pasadas_sin_fuente(
    guardados: Sequence[EventoMacro],
    leidos: Sequence[EventoMacro],
    fomc_enteros: set[int],
    ics: Sequence[EventoMacro],
    paginas: Mapping[int, Sequence[EventoMacro]],
    ahora: datetime,
) -> list[EventoMacro]:
    """MAC-1: lo guardado y ya PASADO que no trae la fuente que lo escribio, si esta vez dio entero ese año.

    Cada fuente juzga solo lo suyo. A la Fed le basta con no listarla: a un año suyo con una fila de menos se le nota. A BLS
    no (MAC1-R): un nombre retocado o un hueco de un evento dejan el fichero igual de entero, asi que ademas la fila tiene
    que estar a una hora que no es la de su publicacion. Lo demas se queda y se dice (bls_ya_no_da).
    """
    def cubierta(g: EventoMacro) -> bool:
        if g[4] == FUENTE_FOMC:
            return _anio_ny(g[1]) in fomc_enteros
        if g[4] == FUENTE_BLS:
            return _ics_cubre(g, ics) and _a_otra_hora(g, ics)
        return _a_otra_hora(g, paginas.get(_anio_ny(g[1]), ()))

    return [g for g in _pasadas_sin_listar(guardados, leidos, ics, paginas, ahora) if cubierta(g)]


def bls_ya_no_da(
    guardados: Sequence[EventoMacro],
    leidos: Sequence[EventoMacro],
    ics: Sequence[EventoMacro],
    paginas: Mapping[int, Sequence[EventoMacro]],
    ahora: datetime,
) -> list[EventoMacro]:
    """MAC1-R: lo pasado de BLS que su fichero, leido entero, alcanza y no da, salga o no. El .ics alcanza desde el mes en
    que empieza: si deja de traer un año, de ese año no dice nada."""
    desde = min((e[1] for e in ics), default=ahora).astimezone(EASTERN).replace(day=1, hour=0, minute=0)

    def alcanza(g: EventoMacro) -> bool:
        if g[4] == FUENTE_BLS:
            return bool(ics) and g[1] >= desde
        return g[4] == FUENTE_BLS_PAGINA and _anio_ny(g[1]) in paginas

    return [g for g in _pasadas_sin_listar(guardados, leidos, ics, paginas, ahora) if alcanza(g)]


def bls_futuras_sin_prueba(
    guardados: Sequence[EventoMacro],
    leidos: Sequence[EventoMacro],
    ics: Sequence[EventoMacro],
    paginas: Mapping[int, Sequence[EventoMacro]],
    ahora: datetime,
) -> list[EventoMacro]:
    """MAC-2: lo aun futuro de BLS que su fichero, leido entero, tendria que dar y no da, lo retire une_bls o no. Como en
    pasadas_sin_fuente, `ics` y `paginas` son solo lecturas enteras: sin el .ics, de lo suyo no se dice nada."""
    leidas = {e[:2] for e in (*leidos, *ics, *(e for eventos in paginas.values() for e in eventos))}
    return [
        g for g in guardados
        if g[1] >= ahora and g[:2] not in leidas and (
            _anio_ny(g[1]) in paginas if g[4] == FUENTE_BLS_PAGINA
            else g[4] == FUENTE_BLS and bool(ics) and (_anio_ny(g[1]) in paginas or _ics_alcanza(g, ics)))
    ]


# Las filas que este proceso ya ha dicho que se quedan, y el pool con el que lo dijo (otro pool, otra base): el calendario se lee
# cada hora y seguirian saliendo. Va la fila entera: si su fuente la vuelve a dar cambia su fetched_at, y si la pierde otra vez se
# dice otra vez. Un arranque del servicio empieza de cero.
_dichas: tuple[object, set[tuple[Any, ...]]] = (None, set())
# MAC-2: lo que une_bls recuerda de una lectura a otra, con la misma regla: es de un pool y un arranque empieza de cero. Si se
# pierde, la vieja y la nueva se quedan las dos y se dice.
_por_probar: tuple[object, dict[str, str]] = (None, {})


def _sin_decir(pool: object, filas: Iterable[tuple[Any, ...]]) -> set[tuple[Any, ...]]:
    global _dichas
    if _dichas[0] is not pool:
        _dichas = (pool, set())
    nuevas = set(filas) - _dichas[1]
    _dichas[1].update(nuevas)
    return nuevas


def _recuerda(pool: object) -> dict[str, str]:
    global _por_probar
    if _por_probar[0] is not pool:
        _por_probar = (pool, {})
    return _por_probar[1]


def _calendario_hasta(events: Sequence[Mapping[str, Any]]) -> dict[str, datetime | None]:
    """El ultimo evento publicado de cada fuente, pasado o futuro. None: de esa fuente no hay ninguno guardado."""
    hasta: dict[str, datetime | None] = dict.fromkeys(FUENTES_CALENDARIO.values())
    for item in events:
        fuente, event_at = FUENTES_CALENDARIO.get(item["source"]), item["event_at"]
        if fuente is not None:
            event_at = event_at if event_at.tzinfo else event_at.replace(tzinfo=UTC)
            hasta[fuente] = max(hasta[fuente] or event_at, event_at)
    return hasta


def _acaban_antes(hasta: Mapping[str, datetime | None], limite: datetime) -> list[tuple[str, date | None]]:
    """(nombre, dia de su ultimo evento) de las fuentes sin ningun evento publicado en `limite` o despues."""
    return [(fuente, ultimo and ultimo.astimezone(UTC).date())
            for fuente, ultimo in hasta.items() if ultimo is None or ultimo < limite]


async def con_fin_del_calendario(conn: asyncpg.Connection, detalle: str, now: datetime) -> str:
    """El detalle de ingest:metrics_5m -el ciclo que refresca el calendario, sin latido propio- con las fuentes a las
    que les quedan menos de 14 dias publicados (`fin_cal=BLS`; el dia va en las limitaciones del contexto macro). Solo el
    texto: el estado no cambia. La marca ocupa 17 caracteres como mucho porque el detalle real mide 482 de sus 500 y al
    final lleva liquidations_history=: si aun asi no cabe, se queda fuera ella. Que no se pueda leer no tumba el latido."""
    try:
        filas = await conn.fetch(
            "SELECT source, max(event_at) AS event_at FROM macro_event WHERE source = ANY($1::text[]) GROUP BY source",
            list(FUENTES_CALENDARIO),
        )
        acaban = [nombre for nombre, _ in _acaban_antes(_calendario_hasta(filas), now + CALENDARIO_POR_ACABAR)]
    except Exception:  # noqa: BLE001 - un calendario que no se lee no es una ingesta caida
        LOGGER.exception("calendario_no_leido")
        acaban = ["ilegible"]
    if not acaban:
        return detalle
    antes, coverage, resto = detalle.partition("coverage=")
    con_marca = f"{antes}fin_cal={'+'.join(acaban)},{coverage}{resto}"
    return con_marca if len(con_marca) <= 500 else detalle


def _pct_change(values: Sequence[float], periods: int) -> float | None:
    if len(values) <= periods or values[-periods - 1] == 0:
        return None
    return (values[-1] / values[-periods - 1] - 1) * 100


def _btc_return_5d(btc_closes: Sequence[Mapping[str, Any]]) -> float | None:
    """Retorno entre el ultimo cierre y el de cinco sesiones antes (hay una por dia natural). Si dentro
    del tramo falta un cierre -NULL, o la fila entera de una sesion- no esta medido: saltarse el hueco
    llamaria «cinco sesiones» a seis o mas."""
    tramo = btc_closes[-6:]
    closes = [float(row["price_close"]) for row in tramo if row["price_close"] is not None]
    if len(closes) < 6:
        return None
    desde, hasta = tramo[0].get("session_date"), tramo[-1].get("session_date")
    if desde is not None and hasta is not None and (hasta - desde).days != 5:
        return None
    return _pct_change(closes, 5)


VELA_CIERRE = timedelta(minutes=5)
# Cierres de la bolsa de Nueva York que ninguna regla da: el 2025-01-09 fue duelo nacional.
CIERRES_SUELTOS = frozenset({date(2025, 1, 9)})


@lru_cache(maxsize=16)
def festivos_bolsa(anio: int) -> frozenset[date]:
    """Los festivos de la bolsa de Nueva York, donde cotizan los ETF, por sus reglas (con Juneteenth desde 2022)."""
    def lunes(mes: int, n: int) -> date:
        primero = date(anio, mes, 1)
        return primero + timedelta(days=-primero.weekday() % 7 + 7 * (n - 1))

    def trasladado(dia: date) -> date:  # en sabado se cierra el viernes; en domingo, el lunes
        sabado, domingo = dia.weekday() == 5, dia.weekday() == 6
        return dia + timedelta(days=domingo - sabado)

    a, b, c = anio % 19, anio // 100, anio % 100  # Pascua (gregoriana); el Viernes Santo es dos dias antes
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    mes, dia = divmod(h + k - 7 * m + 114, 31)
    fijos = [trasladado(date(anio, m_, d)) for m_, d in ((6, 19), (7, 4), (12, 25))]
    enero = date(anio, 1, 1)
    if enero.weekday() != 5:  # el 1 de enero en sabado no cierra el viernes: es el fin de anio
        fijos.append(trasladado(enero))
    accion_de_gracias = date(anio, 11, 1) + timedelta(days=(3 - date(anio, 11, 1).weekday()) % 7 + 21)
    return frozenset({*fijos, lunes(1, 3), lunes(2, 3), date(anio, mes, dia + 1) - timedelta(days=2),
                      lunes(6, 1) - timedelta(days=7), lunes(9, 1), accion_de_gracias})


def es_sesion_de_bolsa(dia: date) -> bool:
    return dia.weekday() < 5 and dia not in festivos_bolsa(dia.year) and dia not in CIERRES_SUELTOS


def _sesiones_hasta(hasta: date, n: int) -> list[date]:
    """Las `n` ultimas sesiones de bolsa hasta `hasta`, la mas nueva primero."""
    dias, dia = [], hasta
    while len(dias) < n:
        if es_sesion_de_bolsa(dia):
            dias.append(dia)
        dia -= timedelta(days=1)
    return dias


def _flujo_de(flujos: Mapping[date, float], hasta: date, n: int) -> tuple[float | None, int]:
    """Lo que suman las `n` ultimas sesiones de bolsa hasta `hasta`, y cuantas tienen dato. Si a alguna le falta, no hay suma:
    la de las que quedan seria la de otro plazo (REV-2). Un festivo o un fin de semana no son un hueco."""
    hay = [flujos[d] for d in reversed(_sesiones_hasta(hasta, n)) if d in flujos]
    return (sum(hay) if len(hay) == n else None), len(hay)


def cierre_de_bolsa(dia: date) -> datetime:
    """A que hora cierra esa sesion: las 16:00 de Nueva York, o las 13:00 en las tres visperas que la bolsa acorta (el 3 de julio, el dia
    siguiente a Accion de Gracias y el 24 de diciembre, cuando se opera)."""
    corta = (dia.month, dia.day) in ((7, 3), (12, 24)) or (dia.month == 11 and dia.weekday() == 4 and 23 <= dia.day <= 29)
    return datetime.combine(dia, time(13 if corta else 16), tzinfo=EASTERN).astimezone(UTC)


def tramo_del_flujo(ultima: date) -> tuple[datetime, datetime]:
    """REV2-N4: los dos instantes entre los que se mide BTC contra el flujo de cinco sesiones: el cierre de la bolsa anterior a la primera y
    el de la ultima. No valen las filas de daily_session_agg: acaban a las 09:30 de Nueva York, cuando la sesion de los ETF empieza."""
    *_, antes = _sesiones_hasta(ultima, 6)
    return cierre_de_bolsa(antes), cierre_de_bolsa(ultima)


def ultima_del_flujo(observations: Sequence[Mapping[str, Any]], hoy: date) -> date | None:
    """La ultima sesion de bolsa con flujo de ETF, sin las de fecha posterior a hoy (L46)."""
    dias = (d.date() if isinstance(d, datetime) else d for r in observations if r["series"] == "btc_etf_flow_usd" for d in (r["observed_on"],))
    return max((d for d in dias if d <= hoy and es_sesion_de_bolsa(d)), default=None)


async def cierres_del_flujo(conn: asyncpg.Connection, observations: Sequence[Mapping[str, Any]], hoy: date) -> dict[datetime, float]:
    """El precio de BTC en los dos instantes de tramo_del_flujo: el cierre de la vela de 5 min que acaba justo ahi. El que falte no sale."""
    ultima = ultima_del_flujo(observations, hoy)
    if ultima is None:
        return {}
    filas = await conn.fetch(
        "SELECT ts, close FROM ohlcv WHERE symbol = 'BTCUSDT_PERP.A' AND interval = '5min' AND ts = ANY($1::timestamptz[])",
        [t - VELA_CIERRE for t in tramo_del_flujo(ultima)])
    return {f["ts"] + VELA_CIERRE: float(f["close"]) for f in filas}


def _direction(value: float | None, threshold: float, *, inverse: bool = False) -> int:
    if value is None or abs(value) < threshold:
        return 0
    direction = 1 if value > 0 else -1
    return -direction if inverse else direction


def _state(votes: Sequence[int | None]) -> str | None:
    """El lado de los votos MEDIDOS. Un None es una serie sin cambio medido: no vota, y si lo son todas no hay estado."""
    if all(vote is None for vote in votes):
        return None
    active = [vote for vote in votes if vote]
    if not active:
        return "mixto"
    total = sum(active)
    return "favorable" if total > 0 else "restrictivo" if total < 0 else "mixto"


def _metric(
    key: str,
    label: str,
    values: Sequence[float],
    dates: Sequence[date],
    *,
    today: date,
    change_days: int,
    change_kind: str = "pct",
    threshold: float,
    inverse: bool = False,
) -> dict[str, Any]:
    # M-04: el cambio se mide contra la ultima observacion de hace change_days DIAS o mas, no
    # n filas atras; si esa base pasa de 2N dias (un hueco), no hay cambio. Una serie con mas
    # de MAX_AGE_DAYS no mide cambio ni vota.
    max_age = MAX_AGE_DAYS[key]
    age = (today - dates[-1]).days if dates else None
    stale = age is None or age > max_age
    change: float | None = None
    base_on: date | None = None
    if not stale:
        limit = dates[-1] - timedelta(days=change_days)
        base = next((i for i in range(len(dates) - 1, -1, -1) if dates[i] <= limit), None)
        if base is not None and (dates[-1] - dates[base]).days <= 2 * change_days:
            base_on = dates[base]
            if change_kind == "bps":
                change = (values[-1] - values[base]) * 100
            elif values[base] != 0:
                change = (values[-1] / values[base] - 1) * 100
    vote = None if change is None else _direction(change, threshold, inverse=inverse)
    return {
        "key": key,
        "label": label,
        "value": values[-1] if values else None,
        "observed_on": dates[-1].isoformat() if dates else None,
        "age_days": age,
        "max_age_days": max_age,
        "stale": stale,
        "change_base_on": base_on.isoformat() if base_on else None,
        "change_days": change_days,
        "change": change,
        "change_kind": change_kind,
        "state": _state([vote]),
        "vote": vote,
    }


def _pillar(label: str, metrics: list[dict[str, Any]], narratives: Mapping[str, str]) -> dict[str, Any]:
    votes = [metric["vote"] for metric in metrics]
    state, medidas = _state(votes), len(votes) - votes.count(None)
    narrative = "Sin dato: ninguna de sus series tiene un cambio medido." if state is None else narratives[state]
    if 0 < medidas < len(votes):
        narrative += f" Medidas {medidas} de {len(votes)} series."
    return {"label": label, "state": state, "narrative": narrative, "metrics": metrics}


def build_external_macro_context(
    observations: Sequence[Mapping[str, Any]],
    events: Sequence[Mapping[str, Any]],
    btc_closes: Sequence[Mapping[str, Any]],
    *,
    now: datetime | None = None,
    etf_configured: bool = False,
    btc_cierres: Mapping[datetime, float] | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    # L46: el corte es el dia UTC de `now`. observed_on es el dia UTC en DefiLlama y CoinGlass y el dia
    # de mercado de EE.UU. en FRED, que nunca va por delante del UTC: una fecha posterior es un error
    # de la fuente. Ni vota, ni cuenta en cobertura, ni tapa a la ultima valida; se declara abajo.
    today = now.astimezone(UTC).date()
    futuras: dict[str, int] = defaultdict(int)
    grouped: dict[str, list[tuple[date, float, str, datetime | None]]] = defaultdict(list)
    for row in observations:
        observed = row["observed_on"]
        if isinstance(observed, datetime):
            observed = observed.date()
        if observed > today:
            futuras[str(row["series"])] += 1
            continue
        grouped[str(row["series"])].append(
            (observed, float(row["value"]), str(row["source"]), row.get("fetched_at"))
        )
    for rows in grouped.values():
        rows.sort(key=lambda item: item[0])

    def series(key: str) -> tuple[list[float], list[date]]:
        rows = grouped.get(key, [])
        return [row[1] for row in rows], [row[0] for row in rows]

    y2, y2_dates = series("treasury_2y")
    real, real_dates = series("real_yield_10y")
    usd, usd_dates = series("usd_broad")
    nasdaq, nasdaq_dates = series("nasdaq")
    sp500, sp500_dates = series("sp500")
    vix, vix_dates = series("vix")
    stable, stable_dates = series("stablecoin_supply_usd")

    # 7 dias = las 5 sesiones de antes en una semana sin festivo; stablecoins cotiza a diario.
    monetary_metrics = [
        _metric("treasury_2y", "Treasury 2Y", y2, y2_dates, today=today, change_days=7, change_kind="bps", threshold=5, inverse=True),
        _metric("real_yield_10y", "Tasa real 10Y", real, real_dates, today=today, change_days=7, change_kind="bps", threshold=5, inverse=True),
        _metric("usd_broad", "Dólar amplio", usd, usd_dates, today=today, change_days=7, threshold=0.3, inverse=True),
    ]
    risk_metrics = [
        _metric("nasdaq", "Nasdaq", nasdaq, nasdaq_dates, today=today, change_days=7, threshold=1),
        _metric("sp500", "S&P 500", sp500, sp500_dates, today=today, change_days=7, threshold=1),
        _metric("vix", "VIX", vix, vix_dates, today=today, change_days=7, threshold=8, inverse=True),
    ]
    liquidity_metrics = [
        _metric("stablecoin_supply_usd", "Stablecoins", stable, stable_dates, today=today, change_days=30, threshold=0.5)
    ]
    by_key = {metric["key"]: metric for metric in (*monetary_metrics, *risk_metrics, *liquidity_metrics)}
    pillars = {
        "monetary": _pillar(
            "Presión monetaria",
            monetary_metrics,
            {
                "favorable": "Tasas y dólar alivian presión sobre activos de riesgo.",
                "restrictivo": "Tasas o dólar endurecen las condiciones para cripto.",
                "mixto": "Tasas y dólar no entregan una dirección conjunta.",
            },
        ),
        "risk": _pillar(
            "Apetito por riesgo",
            risk_metrics,
            {
                "favorable": "Renta variable y volatilidad respaldan toma de riesgo.",
                "restrictivo": "Renta variable o VIX favorecen protección y menor exposición.",
                "mixto": "El mercado tradicional no confirma un régimen risk-on u off.",
            },
        ),
        "liquidity": _pillar(
            "Liquidez cripto",
            liquidity_metrics,
            {
                "favorable": "La oferta de stablecoins está expandiéndose.",
                "restrictivo": "La liquidez en stablecoins está contrayéndose.",
                "mixto": "La liquidez en stablecoins permanece sin expansión clara.",
            },
        ),
    }
    regime = _state([{"favorable": 1, "restrictivo": -1, "mixto": 0}.get(p["state"]) for p in pillars.values()])

    etf_values, etf_dates = series("btc_etf_flow_usd")
    flow_1d = etf_values[-1] if etf_values else None
    flujos = {dia: valor for dia, valor in zip(etf_dates, etf_values, strict=True) if es_sesion_de_bolsa(dia)}
    ultima = max(flujos, default=None)
    flow_5d, n_5d = _flujo_de(flujos, ultima, 5) if ultima else (None, 0)
    flow_20d, n_20d = _flujo_de(flujos, ultima, 20) if ultima else (None, 0)
    # el umbral de lo material se mide con las mismas sumas: solo las de cinco sesiones enteras
    rolling_abs = [abs(suma) for dia in flujos if (suma := _flujo_de(flujos, dia, 5)[0]) is not None]
    significant = max(100_000_000.0, median(rolling_abs[-60:]) if rolling_abs else 0.0)
    # price_close puede venir NULL: hay sesiones en daily_session_agg sin cierre. Hasta
    # el 2026-08-25 esto era float(None) y tumbaba la peticion entera con un 500 -1712
    # de 1712 en el access.log de 140, ni un solo 200-. Un hueco se DECLARA, que para
    # eso esta btc_closes_ausentes ahi abajo; no se convierte en excepcion.
    btc_closes_ausentes = sum(1 for row in btc_closes if row["price_close"] is None)
    btc_5d = _btc_return_5d(btc_closes)
    # REV2-N4: lo que se cruza con el flujo es el retorno de BTC en SUS sesiones; btc_return_5d_pct son cinco dias naturales
    desde_btc, hasta_btc = tramo_del_flujo(ultima) if ultima else (None, None)
    antes, despues = ((btc_cierres or {}).get(t) for t in (desde_btc, hasta_btc))
    btc_sesiones = (despues / antes - 1) * 100 if antes and despues else None
    if not etf_values:
        etf_interpretation = "Flujo ETF no conectado; no se usa para el régimen."
    elif flow_5d is None:
        etf_interpretation = f"Flujo ETF incompleto: hay {n_5d} de las 5 observaciones que hacen falta para sumarlo, y no se lee."
    elif btc_sesiones is None:
        # Sin retorno medido no se dice nada de como respondio el precio.
        if abs(flow_5d) < significant:
            flujo = "Flujo ETF de cinco sesiones sin desequilibrio material"
        else:
            flujo = f"{'Entradas' if flow_5d > 0 else 'Salidas'} ETF materiales en cinco sesiones"
        etf_interpretation = f"{flujo}; el precio de BTC en cinco sesiones no está medido."
    elif flow_5d >= significant and btc_sesiones <= 0:
        etf_interpretation = "Entradas ETF sin avance de BTC: la demanda está siendo absorbida por oferta; no confirma ruptura."
    elif flow_5d <= -significant and btc_sesiones >= 0:
        etf_interpretation = "Salidas ETF sin caída de BTC: fortaleza relativa y demanda no visible en ese flujo."
    elif flow_5d >= significant:
        etf_interpretation = "Entradas ETF y precio respondiendo: demanda institucional confirmada por el precio."
    elif flow_5d <= -significant:
        etf_interpretation = "Salidas ETF y precio débil: presión institucional alineada con el movimiento."
    else:
        etf_interpretation = "Flujo ETF de cinco sesiones sin desequilibrio material."

    upcoming = []
    for item in events:
        event_at = item["event_at"]
        if event_at.tzinfo is None:
            event_at = event_at.replace(tzinfo=UTC)
        hours = (event_at - now).total_seconds() / 3600
        if hours >= 0:
            upcoming.append(
                {
                    "title": item["title"],
                    "event_at": event_at.isoformat(),
                    "hours": round(hours, 1),
                    "importance": int(item["importance"]),
                    "source": item["source"],
                }
            )
    upcoming.sort(key=lambda item: item["hours"])
    next_event = upcoming[0] if upcoming else None
    # L43-R: «no hay eventos» solo lo puede decir un calendario que llega hasta el final de la ventana. El 2026-12-16 el
    # de BLS ya habia acabado y, con el FOMC de enero en la tabla, esto decia «Sin evento macro de alto impacto».
    hasta = _calendario_hasta(events)
    sin_dato = _acaban_antes(hasta, now + VENTANA_EVENTO)
    event_level = (
        "alto" if next_event and next_event["hours"] <= 24
        else "elevado" if next_event and next_event["hours"] <= 72
        else "sin dato" if sin_dato
        else "normal"
    )
    sin_dato_texto = "Sin dato de calendario: " + "; ".join(
        f"{nombre} no tiene eventos publicados después del {dia}" if dia else f"{nombre} no tiene ningún evento guardado"
        for nombre, dia in sin_dato
    ) + "."
    if event_level in {"alto", "elevado"}:
        event_narrative = f'{next_event["title"]} en {next_event["hours"]:.1f} h: evita abrir una tesis de varias sesiones sin margen para volatilidad.'
        if sin_dato:
            event_narrative += f" {sin_dato_texto}"
    elif sin_dato:
        event_narrative = f"{sin_dato_texto} No se sabe si hay un evento macro de alto impacto en las próximas 72 horas."
    else:
        event_narrative = "Sin evento macro de alto impacto dentro de las próximas 72 horas."
    # Los seis primeros, con al menos el proximo de cada fuente: quien lee la lista tiene que poder ver hasta donde llega
    # cada una (A9 del auditor), y cuatro indicadores de BLS al mes dejaban fuera al FOMC.
    de_cada_fuente = [e for f in hasta if (e := next((e for e in upcoming if FUENTES_CALENDARIO.get(e["source"]) == f), None))]
    resto = [e for e in upcoming if e not in de_cada_fuente]
    proximos = sorted(de_cada_fuente + resto[: 6 - len(de_cada_fuente)], key=lambda item: item["hours"])

    # M-04: una serie vieja no cuenta en cobertura ni en confianza, y as_of es la fecha de la
    # serie nucleo MAS VIEJA de las que votan: la frescura de la lectura es la de su peor pata.
    fresh_core = [key for key in CORE_SERIES if not by_key[key]["stale"]]
    available_core = len(fresh_core)
    coverage = round(available_core / len(CORE_SERIES) * 100)
    confidence = "alta" if coverage >= 86 else "media" if coverage >= 60 else "baja"
    latest_dates = [grouped[key][-1][0] for key in fresh_core]
    latest_fetches = [rows[-1][3] for key, rows in grouped.items() if key in CORE_SERIES and rows and rows[-1][3]]
    limitations = []
    if not etf_configured:
        limitations.append("Flujos ETF requieren COINGLASS_API_KEY; el régimen se calcula sin esa pata.")
    elif not etf_values:
        limitations.append("La fuente ETF está configurada pero todavía no entregó observaciones.")
    cortas = [f"{hay} de {n}" for hay, n in ((n_5d, 5), (n_20d, 20)) if etf_values and hay < n]
    if cortas:
        limitations.append(f"Flujos ETF sin suma por falta de observaciones: {', '.join(cortas)} sesiones de bolsa.")
    missing = [key for key in CORE_SERIES if not grouped.get(key)]
    if missing:
        limitations.append("Series núcleo ausentes: " + ", ".join(missing) + ".")
    stale = [key for key in CORE_SERIES if grouped.get(key) and by_key[key]["stale"]]
    if stale:
        limitations.append(
            "Series núcleo viejas, sin voto ni cobertura: "
            + ", ".join(f"{key} ({by_key[key]['age_days']} d > {by_key[key]['max_age_days']})" for key in stale)
            + "."
        )
    for nombre, dia in _acaban_antes(hasta, now + CALENDARIO_POR_ACABAR):
        limitations.append(
            f"Calendario de {nombre}: " + (f"su último evento publicado es del {dia}." if dia else "ningún evento guardado.")
        )
    if futuras:
        limitations.append(
            "Observaciones con fecha posterior al corte, descartadas: "
            + ", ".join(f"{key} ({n})" for key, n in sorted(futuras.items()))
            + "."
        )

    regime = regime if regime and available_core >= 4 else "sin_datos"
    return {
        "available": available_core >= 4,
        "regime": regime,
        "regime_label": {"favorable": "Favorable", "restrictivo": "Restrictivo", "mixto": "Mixto", "sin_datos": "Datos insuficientes"}[regime],
        "coverage_pct": coverage,
        "data_confidence": confidence,
        "as_of": min(latest_dates).isoformat() if latest_dates else None,
        "stale_series": stale,
        "fetched_at": max(latest_fetches).isoformat() if latest_fetches else None,
        "pillars": pillars,
        "institutional_flows": {
            "available": bool(etf_values),
            "configured": etf_configured,
            "flow_1d_usd": flow_1d,
            "flow_5d_usd": flow_5d,
            "flow_20d_usd": flow_20d,
            "flow_5d_observaciones": n_5d,
            "flow_20d_observaciones": n_20d,
            "btc_return_5d_pct": btc_5d,
            "btc_return_same_sessions_pct": btc_sesiones,
            "btc_return_same_sessions_from": desde_btc.isoformat() if desde_btc else None,
            "btc_return_same_sessions_to": hasta_btc.isoformat() if hasta_btc else None,
            "btc_closes_usados": len(btc_closes) - btc_closes_ausentes,
            "btc_closes_ausentes": btc_closes_ausentes,
            "materiality_threshold_usd": significant,
            "observed_on": etf_dates[-1].isoformat() if etf_dates else None,
            "interpretation": etf_interpretation,
        },
        "event_risk": {
            "level": event_level,
            "next_event": next_event,
            "narrative": event_narrative,
            "upcoming": proximos,
            "upcoming_total": len(upcoming),  # los que hay por delante; la lista lleva seis como mucho (REV2-N5)
        },
        "alignment": {"state": "pendiente", "reading": "Se requiere el sesgo interno del activo para evaluar alineación."},
        "limitations": limitations,
        "sources": ["FRED / Federal Reserve", "BLS", "Federal Reserve FOMC", "DefiLlama", *( ["CoinGlass"] if etf_values else [])],
        "method": "Reglas deterministas de cambio a 7/30 días con edad máxima por serie; no es probabilidad ni señal de entrada.",
    }


def align_with_internal(context: dict[str, Any], swing: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(context)
    bias = str(swing.get("bias") or "SIN_DATOS").upper()
    regime = str(context.get("regime") or "sin_datos")
    event_level = str((context.get("event_risk") or {}).get("level") or "normal")
    if event_level in {"alto", "elevado"}:
        state = "esperar_evento"
        reading = (context.get("event_risk") or {}).get("narrative")
    elif regime == "favorable" and bias == "LONG":
        state, reading = "alineado", "Macro externo e impulso interno alcista están alineados; permite sostener tras confirmar el nivel técnico."
    elif regime == "restrictivo" and bias == "SHORT":
        state, reading = "alineado", "Macro externo e impulso interno bajista están alineados; favorece mantener cortos tras confirmación."
    elif regime == "restrictivo" and bias == "LONG":
        state, reading = "conflicto", "Impulso interno LONG contra régimen restrictivo: tratarlo como táctico, con menor tamaño y salida rápida."
    elif regime == "favorable" and bias == "SHORT":
        state, reading = "conflicto", "Impulso interno SHORT contra régimen favorable: exige confirmación fuerte; aumenta el riesgo de rebote o trampa."
    elif "sin_datos" in (regime, bias.lower()):
        faltan = [x for x, falta in (("el filtro externo", regime == "sin_datos"), ("el sesgo interno", bias == "SIN_DATOS")) if falta]
        state, reading = None, f"Sin dato en {' ni en '.join(faltan)}: no se sabe si están alineados."
    else:
        state, reading = "mixto", "El filtro externo no confirma el sesgo interno; esperar estructura y flujo antes de ampliar horizonte."
    if event_level == "sin dato":  # el regimen se alinea o no, pero sin calendario no se da por libre de eventos
        reading += f" {context['event_risk']['narrative']}"
    result["alignment"] = {"state": state, "reading": reading, "internal_bias": bias}
    return result


async def external_macro_context(
    conn: asyncpg.Connection, *, etf_configured: bool = False
) -> dict[str, Any]:
    observations = await conn.fetch(
        """
        SELECT series, observed_on, value, source, fetched_at
        FROM external_macro_observation
        WHERE observed_on >= current_date - 800
        ORDER BY series, observed_on
        """
    )
    events = await conn.fetch(
        """
        SELECT event_at, title, importance, source
        FROM macro_event
        WHERE event_at < now() + interval '180 days'
        ORDER BY event_at
        """
    )
    btc_closes = await conn.fetch(
        """
        SELECT session_date, price_close
        FROM daily_session_agg
        WHERE symbol = 'BTCUSDT_PERP.A'
        ORDER BY session_date DESC LIMIT 31
        """
    )
    return build_external_macro_context(
        observations,
        events,
        list(reversed(btc_closes)),
        etf_configured=etf_configured,
        btc_cierres=await cierres_del_flujo(conn, observations, datetime.now(UTC).date()),
    )


async def _get(client: httpx.AsyncClient, url: str, **kwargs: Any) -> str:
    response = await client.get(url, **kwargs)
    response.raise_for_status()
    return response.text


async def refresh_external_macro(
    pool: asyncpg.Pool,
    settings: Settings,
    *,
    force: bool = False,
    ownership: ServiceOwnership | None = None,
) -> dict[str, Any]:
    if not settings.EXTERNAL_MACRO_ENABLED:
        return {"status": "disabled"}
    async with pool.acquire() as conn:
        last_fetch = await conn.fetchval("SELECT max(fetched_at) FROM external_macro_observation")
    if last_fetch and not force:
        age = (datetime.now(UTC) - last_fetch).total_seconds()
        if age < settings.EXTERNAL_MACRO_REFRESH_SECONDS:
            return {"status": "fresh", "age_seconds": round(age)}

    ahora = datetime.now(UTC)
    cutoff = ahora.date() - timedelta(days=800)
    paginas_bls = {f"bls_pagina_{anio}": anio for anio in (_anio_ny(ahora), _anio_ny(ahora) + 1)}
    requests: list[tuple[str, Any]] = []
    async with httpx.AsyncClient(
        timeout=30,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/csv,text/calendar,text/html"},
    ) as client:
        for target, (fred_id, _label) in FRED_SERIES.items():
            url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={fred_id}&cosd={cutoff.isoformat()}"
            requests.append((target, _get(client, url)))
        requests.extend(
            [
                ("stablecoins", _get(client, "https://stablecoins.llama.fi/stablecoincharts/all")),
                ("bls", _get(client, "https://www.bls.gov/schedule/news_release/bls.ics", headers={"Accept": "text/calendar", "User-Agent": USER_AGENT})),
                ("fomc", _get(client, "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")),
                *((name, _pagina_bls(client, anio)) for name, anio in paginas_bls.items()),
            ]
        )
        if settings.COINGLASS_API_KEY:
            requests.append(
                (
                    "etf",
                    _get(
                        client,
                        "https://open-api-v4.coinglass.com/api/etf/bitcoin/flow-history",
                        headers={"CG-API-KEY": settings.COINGLASS_API_KEY},
                        params={"limit": 500},
                    ),
                )
            )
        results = await asyncio.gather(*(request for _name, request in requests), return_exceptions=True)

    observations: list[tuple[str, date, float, str]] = []
    calendar_events: list[EventoMacro] = []
    bls_ics: list[EventoMacro] = []
    bls_ics_entero = False
    fomc_enteros: set[int] = set()
    fomc_pasados: set[int] = set()
    bls_paginas: dict[int, list[EventoMacro]] = {}
    errors: list[str] = []
    for (name, _request), result in zip(requests, results, strict=True):
        if isinstance(result, BaseException):
            detalle = f" {result}" if isinstance(result, PaginaBlsNoLeida) else ""
            errors.append(f"{name}: {type(result).__name__}{detalle}")
            continue
        try:
            if name in FRED_SERIES:
                observations.extend(parse_fred_csv(result, FRED_SERIES[name][0], name))
            elif name == "stablecoins":
                observations.extend(parse_stablecoin_history(result, cutoff))
            elif name == "bls":
                bls_ics = parse_bls_calendar(result)
                falta = falta_en_el_ics(result, bls_ics)
                bls_ics_entero = falta is None
                if falta:
                    errors.append(f"{name}: incompleto, {falta}")
            elif name in paginas_bls:
                # A medias cuenta como no leida: ni quita ni cambia lo guardado, y lo poco que trajera de un año nuevo
                # daria por cubiertos los meses que le faltan (_calendario_hasta mira el ultimo evento).
                eventos, falta = parse_bls_pagina(result, paginas_bls[name])
                if falta:
                    errors.append(f"{name}: incompleta, {falta}")
                else:
                    bls_paginas[paginas_bls[name]] = eventos
            elif name == "fomc":
                calendar_events.extend(parse_fomc_calendar(result))
                fomc_enteros, falta = anios_enteros_fomc(result, _anio_ny(ahora))
                fomc_pasados, falta_pasados = pasados_enteros_fomc(result, _anio_ny(ahora))
                if falta or falta_pasados:
                    errors.append(f"{name}: incompleta, {', '.join(x for x in (falta, falta_pasados) if x)}")
            elif name == "etf":
                observations.extend(parse_coinglass_etf(result))
        except PaginaBlsNoLeida as exc:
            errors.append(f"{name}: {type(exc).__name__} {exc}")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{name}: parse {type(exc).__name__}")

    observations = list({(row[0], row[1]): row for row in observations}.values())
    async with pool.acquire() as conn:
        async with fenced_transaction(conn, ownership):
            filas = await conn.fetch(
                "SELECT event_key, event_at, title, importance::int, source, fetched_at FROM macro_event WHERE source = ANY($1::text[])",
                [FUENTE_BLS, FUENTE_BLS_PAGINA, FUENTE_FOMC],
            )
            guardados = [tuple(fila)[:5] for fila in filas]
            sobran = retira_fomc(calendar_events, fomc_enteros, [g for g in guardados if g[4] == FUENTE_FOMC], ahora)
            de_bls, sobran_bls = une_bls(
                bls_ics, bls_ics_entero, bls_paginas, [g for g in guardados if g[4] != FUENTE_FOMC], ahora, _recuerda(pool))
            sobran += sobran_bls
            leidos, ics_entero = [*calendar_events, *de_bls], bls_ics if bls_ics_entero else []
            pasadas = pasadas_sin_fuente(
                guardados, leidos, fomc_pasados if fomc_enteros else set(), ics_entero, bls_paginas, ahora)
            sin_fuente = {*bls_ya_no_da(guardados, leidos, ics_entero, bls_paginas, ahora), *pasadas}
            if len(pasadas) > TOPE_PASADAS:
                errors.append(
                    f"macro_event: {len(pasadas)} fechas pasadas no estan en su fuente y el tope es {TOPE_PASADAS}, no se retira ninguna")
                pasadas = []
            sobran += pasadas
            futuras = set(bls_futuras_sin_prueba(guardados, leidos, ics_entero, bls_paginas, ahora))
            se_quedan = _sin_decir(pool, (tuple(fila) for fila in filas if tuple(fila)[:5] in (sin_fuente | futuras).difference(sobran)))
            for fila in filas:
                entera = json.dumps(dict(fila), ensure_ascii=False, default=lambda v: v.isoformat())
                if tuple(fila)[:5] in pasadas:  # la fila entera: con esto se vuelve a poner
                    LOGGER.warning("macro_event_pasada_retirada fila=%s", entera)
                elif tuple(fila) in se_quedan:
                    LOGGER.warning(
                        "macro_event_%s_se_queda motivo='su fuente ya no la da: otro nombre, otra fecha o un hueco' fila=%s",
                        "futura" if tuple(fila)[:5] in futuras else "pasada", entera)
            calendar_events = list({(row[0], row[1]): row for row in (*de_bls, *calendar_events)}.values())
            if observations:
                await conn.executemany(
                    """
                    INSERT INTO external_macro_observation(
                      series, observed_on, value, source, fetched_at
                    ) VALUES($1,$2,$3,$4,now())
                    ON CONFLICT(series, observed_on) DO UPDATE SET
                      value=EXCLUDED.value, source=EXCLUDED.source, fetched_at=now()
                    """,
                    observations,
                )
            if calendar_events:
                await conn.executemany(
                    """
                    INSERT INTO macro_event(
                      event_key,event_at,title,importance,source,fetched_at
                    ) VALUES($1,$2,$3,$4,$5,now())
                    ON CONFLICT(event_key,event_at) DO UPDATE SET
                      title=EXCLUDED.title, importance=EXCLUDED.importance,
                      source=EXCLUDED.source, fetched_at=now()
                    """,
                    calendar_events,
                )
            await conn.execute(
                "DELETE FROM external_macro_observation WHERE observed_on < current_date - 800"
            )
            await conn.execute(
                "DELETE FROM macro_event WHERE event_at < now() - make_interval(days => $1)"
                " OR (event_key, event_at) IN (SELECT * FROM unnest($2::text[], $3::timestamptz[]))",
                settings.MACRO_EVENT_RETENTION_DAYS,
                [fila[0] for fila in sobran],
                [fila[1] for fila in sobran],
            )
    if errors:
        LOGGER.warning("external_macro_partial errors=%s", errors)
    result = {"status": "ok" if not errors else "partial", "observations": len(observations), "events": len(calendar_events), "errors": errors}
    LOGGER.info("external_macro_refresh result=%s", result)
    return result

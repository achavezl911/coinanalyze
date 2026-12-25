"""Que parte del canal de liquidaciones en directo se escucho (LR3). Lo usan liquidation_burst, scalp_liquidations y liquidation_map."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

import asyncpg

from app.config import WS_SYMBOL_MAP
from app.data_gaps import align_down, declared_gap_windows

LIQ_VENUES = ("binance", "bybit")
# Una reconexion solo dice DESDE cuando se vuelve a oir (healthy_since). Lo que duro el corte lo dice su hueco declarado,
# y el colector declara todo silencio de mas de 90 s (LIQ_OUTAGE_TOPE, app/scalp_collector.py): sin hueco, duro eso o menos.
LIQ_CORTE_SIN_DECLARAR = timedelta(seconds=90)
LIQ_VENTANA = timedelta(minutes=5)
LIQ_VIGENCIA = timedelta(seconds=120)  # la misma en los tres sitios de app/scalp_logic.py que miran market_feed_health
# La de app/liq_canal_mudo.py, copiada: importarlo meteria el colector en la web y en el bot. Las ata una prueba.
FUENTE_CANAL_MUDO = "liq_canal_mudo"
Silencio = tuple[str, datetime, datetime, bool]  # venue, inicio, fin, y si dura eso COMO MUCHO
Tramo = tuple[datetime, datetime, set[str], bool]  # inicio, fin, venues sin escuchar, y si dura eso COMO MUCHO
# Lo que dicen de la tabla de liquidaciones las instrucciones del analisis, data_quality y context_metadata: el mismo texto (TAB-1, F2)
REGLA = ("En scalp_liquidations.matrix, 0 = la ventana se escucho entera y no hubo ninguna: calma medida. null = no se escucho entera: "
         "ni 0 ni calma; reason dice cuanto falto y venues, que bolsas si se oyeron. No lo dice el latido de ningun colector: las escucha "
         "scalp, con su salud aparte.")


async def _silencios(
    conn: asyncpg.Connection, symbol: str, desde: datetime, ahora: datetime
) -> list[Silencio]:
    """Lo que el canal en directo NO escucho entre ``desde`` y ``ahora``: (venue, inicio, fin, cota), sin recortar.

    ``cota`` dice que ese tramo es lo MAS que pudo durar, no lo que duro: solo se sabe cuando se volvio a oir.

    Lo dicen dos sitios: los huecos declarados (data_gap, feed «liquidations») y el latido de cada venue
    (market_feed_health). Un venue conectado y sin eventos SI se escucha: el silencio del mercado no es un hueco. La
    excepcion es el canal mudo (app/liq_canal_mudo.py): el latido sigue «ok» y no llega nada. Se declara a hora
    vencida, o a cubo de 5 min vencido en binance, asi que detras de lo declarado el venue sigue sin escucharse hasta
    su primer evento.
    """
    salud = {
        str(r["exchange"]): r
        for r in await conn.fetch(
            "SELECT exchange,status,healthy_since,updated_at FROM market_feed_health WHERE feed='liquidations'"
        )
    }
    huecos = await declared_gap_windows(
        conn, feed="liquidations", exchanges=LIQ_VENUES, market="perpetual", symbol=symbol, start=desde, end=ahora
    )
    silencios: list[Silencio] = []
    for h in huecos:
        inicio, fin = datetime.fromisoformat(h["start"]), datetime.fromisoformat(h["end"])
        if FUENTE_CANAL_MUDO in h["detection_sources"] and fin <= ahora:
            primero = await conn.fetchval(
                "SELECT min(ts) FROM liquidations_realtime"
                " WHERE symbol=ANY($1::text[]) AND exchange=$2 AND ts >= $3 AND ts <= $4",
                list(WS_SYMBOL_MAP), h["exchange"], fin, ahora,
            )
            fin = primero or ahora
        silencios.append((h["exchange"], inicio, fin, False))
    for venue in LIQ_VENUES:
        fila = salud.get(venue)
        latido = fila["updated_at"] if fila else None
        sano = fila["healthy_since"] if fila else None
        if latido is None or latido > ahora + timedelta(seconds=1):
            silencios.append((venue, desde, ahora, False))
        elif fila["status"] != "ok" or latido < ahora - LIQ_VIGENCIA:
            # caido: lo ultimo que se sabe escuchado es su latido. Recien caido, el corte ya cuenta
            silencios.append((venue, min(latido, ahora - timedelta(seconds=1)), ahora, False))
        elif sano is None:
            silencios.append((venue, desde, ahora, True))
        elif sano > desde:
            silencios.append((venue, sano - LIQ_CORTE_SIN_DECLARAR, sano, True))
    return silencios


def _une(silencios: list[Silencio]) -> list[tuple[datetime, datetime, set[str]]]:
    """Los silencios de los dos venues fundidos en tramos (inicio, fin, venues): los que se tocan son uno."""
    tramos: list[tuple[datetime, datetime, set[str]]] = []
    for venue, inicio, fin, _ in sorted(silencios, key=lambda s: (s[1], s[2])):
        if tramos and inicio <= tramos[-1][1]:
            previo = tramos[-1]
            tramos[-1] = (previo[0], max(previo[1], fin), previo[2] | {venue})
        else:
            tramos.append((inicio, fin, {venue}))
    return tramos


def _lectura(tramos: list[Tramo], eventos: int, total: float, ventana: str = "5 min") -> str:
    """El motivo que se lee: cuanto no se escucho y donde, y que lo oido, si hay algo, es un minimo.

    Si algun tramo es una cota, los minutos son lo mas que pudo ser, y se dice «hasta»: un corte de 5 s se leia como 1.5 min.
    """
    minutos = sum((fin - inicio).total_seconds() for inicio, fin, _, _ in tramos) / 60
    cuanto = f"{round(minutos, 1):.10g}" if minutos >= 1 else "menos de 1"
    if any(cota for _, _, _, cota in tramos):
        cuanto = f"durante hasta {cuanto}"
    sordos = sorted(set().union(*(venues for _, _, venues, _ in tramos)))
    donde = " y ".join(sordos) if len(sordos) > 1 else f"solo {sordos[0]}"
    texto = f"sin dato: el canal de liquidaciones no se escucho {cuanto} min ({donde})"
    if eventos:
        cuantos = "1 evento" if eventos == 1 else f"{eventos} eventos"
        texto += f"; lo oido en los ultimos {ventana} es un minimo: {total:,.0f} USD en {cuantos}"
    return texto


async def sin_oir(conn: asyncpg.Connection, symbol: str, ahora: datetime) -> list[Tramo]:
    """Los tramos de las ultimas 3 h, las de la mediana, en que alguno de los dos venues no se escucho."""
    return _tramos(await _silencios(conn, symbol, ahora - timedelta(hours=3), ahora))


def _tramos(silencios: list[Silencio]) -> list[Tramo]:
    # Una cota que cae dentro de un hueco declarado no anade nada: la medida es la del hueco.
    medidos = {(inicio, fin) for inicio, fin, _ in _une([s for s in silencios if not s[3]])}
    return [(inicio, fin, venues, (inicio, fin) not in medidos) for inicio, fin, venues in _une(silencios)]


def rafaga(cur: Mapping[str, Any], mediana: Any, tramos: list[Tramo]) -> dict[str, Any]:
    """Lo que contesta liquidation_burst: lo sumado en 5 min (``cur``), la mediana y lo que no se escucho."""
    ahora = cur["ahora"]
    cubo, escuchado = align_down(ahora - timedelta(hours=3), LIQ_VENTANA), False
    while cubo < ahora - LIQ_VENTANA and not escuchado:
        escuchado = not any(inicio < cubo + LIQ_VENTANA and fin > cubo for inicio, fin, _, _ in tramos)
        cubo += LIQ_VENTANA
    largos, cortos, eventos = float(cur["long_liq"]), float(cur["short_liq"]), int(cur["events"])
    sordos = [t for t in tramos if t[1] > ahora - LIQ_VENTANA]
    return {
        "available": not sordos,
        "reason": _lectura(sordos, eventos, largos + cortos) if sordos else None,
        "long_liq": None if sordos and not largos else largos,
        "short_liq": None if sordos and not cortos else cortos,
        "total": None if sordos else largos + cortos,
        "events": None if sordos and not eventos else eventos,
        "baseline_5m": float(mediana) if escuchado else None,
    }


async def por_ventana(conn: asyncpg.Connection, symbol: str, ahora: datetime, ventanas: Mapping[str, int]) -> dict[str, list[Silencio]]:
    """Lo que no se escucho de cada ventana (nombre: segundos) que acaba en ``ahora``, recortado a ella."""
    silencios = await _silencios(conn, symbol, ahora - timedelta(seconds=max(ventanas.values())), ahora)
    return {nombre: [(venue, max(inicio, desde), min(fin, ahora), cota) for venue, inicio, fin, cota in silencios if fin > desde]
            for nombre, segundos in ventanas.items() if (desde := ahora - timedelta(seconds=segundos))}


async def motivo(conn: asyncpg.Connection, symbol: str, ahora: datetime, segundos: int) -> str | None:
    """Por que no se escucho entera la ventana que acaba en ``ahora``; None si se escucho. La salud sola no ve el canal mudo."""
    silencios = (await por_ventana(conn, symbol, ahora, {"": segundos}))[""]
    return _lectura(_tramos(silencios), 0, 0.0) if silencios else None


def ventana(nombre: str, suma: Mapping[str, Any], silencios: list[Silencio]) -> dict[str, Any]:
    """Una fila de scalp_liquidations: lo sumado si las dos bolsas se escucharon la ventana entera; si no, null y por que."""
    largos, cortos, eventos = float(suma["long_liq"]), float(suma["short_liq"]), int(suma["events"])
    sordos = {venue for venue, *_ in silencios}
    motivo = None if eventos else "calma: se escucho entera y no hubo ninguna"
    if sordos:
        legible = nombre.replace("m", " min").replace("h", " h")
        motivo = _lectura(_tramos(silencios), eventos, largos + cortos, legible)
    return {
        "long_liq": None if sordos else largos,
        "short_liq": None if sordos else cortos,
        "events": None if sordos else eventos,
        "venues": [v for v in LIQ_VENUES if v not in sordos],
        "reason": motivo,
    }

"""CIN-3 · lo que comparten sus pruebas: dias enteros de las seis bolsas, publicados y guardados como los habria guardado el servicio, con lo que
se le pida roto; y la corrida diaria, en este proceso o en otro que se puede matar."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import orderflow_diaria as DI  # noqa: E402
from bolsas_falsas import FICHERO, H8, PRECIO, Una  # noqa: E402
from cin1r_mundo import entero, guarda  # noqa: E402
from test_orderflow_repone_pg import MIN, R  # noqa: E402

from app import orderflow as OF  # noqa: E402

HOY = datetime(2026, 12, 24, tzinfo=UTC)
AHORA = HOY + timedelta(hours=14, minutes=45)
AYER = HOY - timedelta(days=1)
SEIS = FICHERO
ACTIVOS = sorted(OF.ACTIVOS)


def corte(dia: datetime, n: int = 3) -> list[datetime]:
    """Los minutos de un corte como el del 2026-12-24, 01:10-01:12Z."""
    return [dia + timedelta(hours=1, minutes=10 + i) for i in range(n)]


def del_dia(v: str, activo: str, dia: datetime, minutos: int = 40) -> dict[datetime, list[Una]]:
    """{minuto: sus operaciones} de un dia: `minutos` seguidos desde las 00:50, siete antes del cambio de dia y las dos de los bordes que pone el fichero falso."""
    px, ini = PRECIO[activo], dia - H8 if v.startswith("okx") else dia
    out = {dia + timedelta(minutes=50 + i): entero(activo, dia + timedelta(minutes=50 + i)) for i in range(minutos)}
    fin = ini + timedelta(days=1)
    out |= {fin - i * MIN: entero(activo, fin - i * MIN) for i in range(2, 9)}               # con que contrastar lo del cambio de dia
    out[ini] = [Una(ini + timedelta(milliseconds=50), px, D(1), True)]
    out[ini + timedelta(days=1) - MIN] = [Una(ini + timedelta(days=1) - timedelta(milliseconds=100), px, D(1), True)]
    return out


async def hueco(bd: Any, v: str, activo: str, a: datetime, b: datetime, tipo: str = "disconnect") -> None:
    await bd.execute("""INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
                                             detection_source,status,resolved_at,recovery_metadata)
        VALUES ('orderflow','event_stream',$1,$2,$3,'event',$4,$5,$6,'corte','app.orderflow','unrecoverable',now(),'{}'::jsonb)""",
                     v, OF.MERCADOS[v].mercado, activo, a, b, tipo)


async def monta(bd: Any, bolsas: Any, v: str, dia: datetime, *, sin: list[datetime] = (), callado: dict[datetime, int] | None = None,
                publica: bool = True, activos: list[str] = ACTIVOS, minutos: int = 40) -> None:
    """Un dia de una bolsa. `sin`: minutos de un corte (el primero, oido a medias; los demas, nada) con su hueco declarado. `callado`:
    {minuto que dice 60 s: cuantas de sus ultimas operaciones no se guardaron}."""
    for a in activos:
        ops = del_dia(v, a, dia, minutos)
        if publica:
            bolsas.pon(v, a, [x for xs in ops.values() if len(xs) > 1 for x in xs])
        for m, xs in ops.items():
            if m in sin:
                if m == sin[0]:
                    await guarda(bd, v, a, m, xs[:2], 23)
                continue
            await guarda(bd, v, a, m, xs[:len(xs) - (callado or {}).get(m, 0)])
        if sin:
            await hueco(bd, v, a, sin[0], sin[-1] + MIN)


def prepara(monkeypatch: Any, carpeta: Path, venues: tuple[str, ...] = SEIS) -> Path:
    """La corrida con sus carpetas en `carpeta`, sin pausas y con esas bolsas. Devuelve la de las copias."""
    copias = carpeta / "copias"
    for x in (copias, carpeta / "cinta"):
        x.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(DI, "CARPETA", carpeta / "cinta")
    monkeypatch.setattr(DI, "COPIAS", copias)
    monkeypatch.setattr(DI, "PAUSA_S", 0.0)
    monkeypatch.setattr(R, "PAUSA_OKX_S", 0.0)
    monkeypatch.setattr(R, "RESERVA", 0)
    monkeypatch.setattr(R, "CON_FICHERO", venues)
    return copias


async def corre(bd: Any, *, ahora: datetime = AHORA, desde: datetime | None = AYER, escribe: bool = True, red: Any = None) -> tuple[dict, str]:
    lineas: list[str] = []
    latido = await DI.corrida(bd, red or DI.Ficheros(), desde, ahora, escribe=escribe, log=lineas.append)
    if escribe:
        DI.guarda("latido.json", latido)
    return latido, "\n".join(lineas)


async def cortos(bd: Any) -> list[tuple]:
    """(venue, activo, minuto, segundos) de los que dicen menos de 60, y los de un hueco abierto que no tienen ni fila (0)."""
    return [tuple(f) for f in await bd.fetch("""
        SELECT venue, symbol, ts, segundos::int FROM orderflow_cobertura WHERE segundos < 60
        UNION SELECT g.exchange, g.symbol, m, 0 FROM data_gap g, generate_series(g.start_ts, g.end_ts - interval '1 second', interval '1 minute') m
               WHERE g.status = 'unrecoverable' AND NOT EXISTS (SELECT 1 FROM orderflow_cobertura c
                     WHERE c.venue = g.exchange AND c.symbol = g.symbol AND c.ts = m) ORDER BY 1, 2, 3""")]


async def valores(bd: Any) -> dict[str, list[tuple]]:
    """Lo que lee quien usa la cinta, sin relojes, ids ni como se llego a ello."""
    return {t: [tuple(f) for f in await bd.fetch(q)] for t, q in {
        "celda": "SELECT venue, symbol, ts, nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda ORDER BY 1, 2, 3, 4",
        "cobertura": "SELECT venue, symbol, ts, segundos, operaciones, definitivo FROM orderflow_cobertura ORDER BY 1, 2, 3",
        "hueco": "SELECT exchange, symbol, start_ts, end_ts, status FROM data_gap ORDER BY 1, 2, 3, 4, 5"}.items()}


async def en_otro_proceso(dsn: str, puerto: int, carpeta: Path, venues: list[str], *, muere: str = "", que: str = "diaria",
                          ahora: datetime = AHORA) -> tuple[int, str]:
    """main() del programa en otro proceso, contra el servidor falso de este. `muere`: donde se mata (cin3_muere abajo)."""
    p = await lanza(dsn, puerto, carpeta, venues, muere=muere, que=que, ahora=ahora)
    texto = (await p.communicate())[0].decode()
    return p.returncode or 0, texto


async def lanza(dsn: str, puerto: int, carpeta: Path, venues: list[str], **k: Any) -> Any:
    orden = {"dsn": dsn, "puerto": puerto, "carpeta": str(carpeta), "venues": venues, **k, "ahora": k.get("ahora", AHORA).isoformat()}
    return await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__)), json.dumps(orden), stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.STDOUT)


def _muere() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def _hijo(o: dict) -> int:
    """Lo de prepara(), sin monkeypatch, y la muerte puesta donde se pidio."""
    from unittest import mock

    import orderflow_bordes as B

    abre = R.urllib.request.urlopen
    copias, puntos = Path(o["carpeta"]) / "copias", {"n": 0}

    def aqui(peticion: Any, *a: Any, **k: Any) -> Any:
        if o.get("muere") == "esperando":                     # avisa y se queda: el otro proceso hace lo suyo mientras
            (Path(o["carpeta"]) / "pidiendo").touch()
            while not (Path(o["carpeta"]) / "sigue").exists():
                R.time.sleep(.02)
        return abre(f"http://127.0.0.1:{o['puerto']}/{peticion.full_url.split('://', 1)[1]}", *a, **k)

    cambios = [mock.patch.object(R.urllib.request, "urlopen", aqui), mock.patch.object(DI, "CARPETA", Path(o["carpeta"]) / "cinta"),
               mock.patch.object(DI, "COPIAS", copias), mock.patch.object(DI, "PAUSA_S", 0.0), mock.patch.object(R, "PAUSA_OKX_S", 0.0),
               mock.patch.object(R, "RESERVA", 0), mock.patch.object(R, "CON_FICHERO", tuple(o["venues"]))]
    copia, escribe, minuto, corre_ = R._copia, R._escribe_minuto, OF.repone_minuto, DI._corre
    punto, _, cual = (o.get("muere") or "").partition(":")

    async def tras_la_copia(*a: Any, **k: Any) -> Any:
        x = await copia(*a, **k)
        if bool(k.get("baja")) == (cual == "baja"):
            _muere()
        return x

    async def entre_minutos(*a: Any, **k: Any) -> Any:
        if puntos["n"] == int(cual):
            _muere()
        puntos["n"] += 1
        return await escribe(*a, **k)

    async def a_medias(*a: Any, **k: Any) -> Any:             # borradas las celdas y puestas las nuevas, sin confirmar
        await minuto(*a, **k)
        if puntos["n"] == int(cual):
            _muere()
        puntos["n"] += 1

    if punto == "copia":
        cambios.append(mock.patch.object(R, "_copia", tras_la_copia))
    elif punto == "entre":
        cambios.append(mock.patch.object(R, "_escribe_minuto", entre_minutos))
    elif punto == "dentro":
        cambios.append(mock.patch.object(OF, "repone_minuto", a_medias))
    cambios.append(mock.patch.object(DI, "_corre", lambda *a, **k: corre_(*a, **k, ahora=datetime.fromisoformat(o["ahora"]))))
    argv = {"diaria": ["x", "--dsn", o["dsn"]], "seco": ["x", "--dsn", o["dsn"], "--seco"],
            "operador": ["x", "--dsn", o["dsn"], "--desde", str(date(2026, 12, 23)), "--hasta", str(date(2026, 12, 24)), "--venue", o["venues"][0], "--escribe"]}
    o.setdefault("que", "diaria")
    if o["que"] not in ("diaria", "seco"):
        os.environ["STATE_DIRECTORY"] = str(copias)
    programa = {"repone-cinta": R, "bordes-cinta": B}.get(o["que"], DI)
    cambios.append(mock.patch.object(sys, "argv", argv.get(o["que"], argv["operador"])))
    for c in cambios:
        c.start()
    return programa.main()


if __name__ == "__main__":
    sys.exit(_hijo(json.loads(sys.argv[1])))

"""OJO3-06 · El cliente promete cinco intentos ante un fallo de red. Si el servidor corta la conexion sin contestar (httpx da
RemoteProtocolError, que no es NetworkError) no hay segundo intento: el ciclo entero se pierde con el proveedor sano."""
from __future__ import annotations

import asyncio
import json
import urllib.parse as url

import httpx
import pytest
from comun_ojo3 import (
    AJUSTES,
    BTC,
    HORA,
    M5,
    TABLAS,
    Pool,
    Proveedor,
    arregla,
    en_punto,
    mercado,
    siembra_velas,
)

from app import ingest
from app.coinalyze import CoinalyzeClient


class Limite:
    usados = 0

    async def acquire(self, units: int) -> None:
        self.usados += units


async def _servidor(primera: str):
    """Un servidor HTTP de verdad en 127.0.0.1. A la primera peticion, `corta` (cierra sin contestar) o `503`; despues, los datos."""
    vistas: list[str] = []

    async def atiende(lee, escribe) -> None:
        peticion = (await lee.readuntil(b"\r\n\r\n")).decode().split(" ")[1]
        vistas.append(peticion)
        ruta = url.urlsplit(peticion)
        q = {k: v[0] for k, v in url.parse_qs(ruta.query).items()}
        cuerpo, estado = b"[]", "503 Service Unavailable"
        if len(vistas) > 1:
            datos = await Proveedor().history(ruta.path.strip("/"), q["symbols"].split(","), interval=q["interval"],
                                              start_ts=int(q["from"]), end_ts=int(q["to"]))
            cuerpo, estado = json.dumps([{"symbol": s, "history": f} for s, f in datos.items()]).encode(), "200 OK"
        if len(vistas) > 1 or primera == "503":
            escribe.write(f"HTTP/1.1 {estado}\r\nContent-Length: {len(cuerpo)}\r\nConnection: close\r\n\r\n".encode() + cuerpo)
            await escribe.drain()
        escribe.close()

    return await asyncio.start_server(atiende, "127.0.0.1", 0), vistas


@pytest.mark.parametrize("primera", ["corta", "503"])
async def test_un_corte_sin_respuesta_se_reintenta(primera, monkeypatch) -> None:
    """`503` (control): la misma averia de un instante, dicha con un codigo, se reintenta y el ciclo guarda sus velas."""
    ahora = en_punto()
    arregla(monkeypatch)
    servidor, vistas = await _servidor(primera)
    puerto = servidor.sockets[0].getsockname()[1]
    async with servidor, mercado(*TABLAS) as conn:
        await siembra_velas(conn, ahora - 25 * HORA, ahora - M5 / 5)
        fallo = None
        async with CoinalyzeClient(f"http://127.0.0.1:{puerto}", "no-es-una-clave", Limite()) as cliente:
            try:
                await ingest.ingest_ohlcv_cycle(Pool(conn), cliente, AJUSTES, now_utc=ahora + M5 / 60)
            except httpx.HTTPError as exc:
                fallo = type(exc).__name__
        ultima = await conn.fetchval("SELECT max(ts) FROM ohlcv WHERE symbol=$1 AND interval='1min'", BTC)
        fotos = await conn.fetchval("SELECT count(*) FROM metrics_snapshot")
        assert (len(vistas), fallo) == (2, None), (
            f"{fallo} a la primera: {len(vistas)} peticion de 5 posibles; la ultima vela es de hace {(ahora - ultima).seconds} s y el ciclo "
            f"publica {fotos} fotos")
        assert ahora - ultima == M5 / 5 and fotos == 3

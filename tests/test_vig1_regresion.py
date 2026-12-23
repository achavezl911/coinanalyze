"""VIG-1, el defecto visto desde fuera: con el latido vivo y una bolsa muerta desde hace horas, el dueno no se enteraba (ni un
aviso del vigia) y /estado decia la edad del latido. Solo usa lo que ya existia (pasada, salud, texto_salud): en el codigo
anterior caen por sus aserciones."""

from __future__ import annotations

import inspect
import json
import os
import pathlib
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import pytest

from app.bot import servicio as sv
from app.bot import vigia

DSN = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="sin TEST_DATABASE_URL")


@pytest.fixture
async def db():
    """El libro de dos bolsas, minuto a minuto; bybit_linear, sin una foto en los ultimos 100 min. El latido, ok y de ahora."""
    conn = await asyncpg.connect(DSN)
    tr = conn.transaction()
    await tr.start()
    try:
        await conn.execute("DELETE FROM bot_estado")
        await conn.execute("DELETE FROM pipeline_heartbeat")
        await conn.execute("INSERT INTO pipeline_heartbeat (service, updated_at, status) VALUES ('libro', now(), 'ok')")
        await conn.execute(
            "INSERT INTO libro_cobertura (ts, venue, symbol, segundos, fotos) SELECT date_trunc('minute', now()) - n * interval '1 minute', v, 'BTC',"
            " CASE WHEN v = 'bybit_linear' AND n < 100 THEN 0 ELSE 60 END, CASE WHEN v = 'bybit_linear' AND n < 100 THEN 0 ELSE 12 END"
            " FROM generate_series(1, 180) n, unnest(ARRAY['binance_usdm', 'bybit_linear']) v")
        yield conn
    finally:
        await tr.rollback()
        await conn.close()


class Prestada:
    def __init__(self, conn) -> None:
        self.conn = conn

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)

    async def close(self) -> None:
        return None


async def test_el_dueno_se_entera_de_la_bolsa_muerta(db, tmp_path: pathlib.Path):
    enviados: list[str] = []

    def responde(r):
        enviados.append(json.loads(r.content)["text"])
        return httpx.Response(200, json={"ok": True})

    async def conecta():
        return Prestada(db)

    kw = {"fuentes": True} if "fuentes" in inspect.signature(vigia.pasada).parameters else {}
    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)}
    ahora = datetime.now(UTC)
    for n in range(3):
        async with httpx.AsyncClient(transport=httpx.MockTransport(responde)) as http:
            await vigia.pasada(e, http, {"ActiveState": "active"}, conecta, tmp_path / "estado.json", ahora + timedelta(seconds=n),
                               disco_libre=10**12, orderflow=True, **kw)
    assert sum("bybit_linear" in t for t in enviados) == 1, "una bolsa muerta desde hace 100 min y ni un aviso"


async def test_estado_no_dice_la_edad_del_latido(db):
    b = sv.Bot.__new__(sv.Bot)

    async def api(_ruta):
        return {"services": [{"service": "ws", "lag_seconds": 4.0}], "informative_services": [
            {"service": "libro", "status": "ok", "lag_seconds": 5.0, "failing": False}]}

    async def cero(*_a):
        return 0.0

    async def nada(*_a):
        return {}

    b.db, b.api, b.gastado_hoy, b.alertas_24h, b.estado_informe = db, api, cero, nada, lambda: "x"
    b.tope, b.esfuerzo, b.cargado = 3.0, "x", True
    b.texto_estructura = b.texto_seguimiento = lambda: ""
    b.estado = {"arranque": "2026-12-22T00:00:00Z", "datos": "sin dato", "bybit": {"activo": False, "error": "x"}, "telegram": "x",
                "validacion": None, "errores": {}}
    texto = b.texto_salud(await b.salud(), "ESTADO")
    assert "ws 4 s" in texto
    assert "libro 5 s" not in texto and "bybit_linear sin lectura buena desde las " in texto

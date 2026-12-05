"""OF-1 ROBUSTO: la vigia avisa si el colector de order-flow deja de escribir (en 140, 2026-12-04: 16 h 30 min callado con
la unidad «running» y nadie lo supo). UN aviso al aparecer y otro al volver, con el antiruido de siempre; si no puede
leerlo, sin juzgar: ni alarma ni resuelve, y la base no se da por caida. Dobles: sin base.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx

from app.bot import vigia

AHORA = datetime(2026, 12, 4, 23, 30, tzinfo=UTC)


class _Db:
    def __init__(self, reloj: dict) -> None:
        self.reloj = reloj

    async def fetchval(self, sql: str, *_a):
        if "orderflow" in sql:
            if isinstance(self.reloj["of"], Exception):
                raise self.reloj["of"]
            return self.reloj["of"]
        if "SELECT ts FROM bot_estado" in sql:
            return self.reloj["ahora"] - timedelta(minutes=1)
        return True if "EXISTS" in sql else None

    async def execute(self, *_a):
        return None

    async def close(self):
        return None


def test_problemas_dice_desde_cuando_no_escribe():
    vivo = {"ActiveState": "active"}
    p = vigia.problemas(AHORA, vivo, None, None, AHORA, True, True, None, orderflow={"ultimo": AHORA - timedelta(minutes=12)})
    assert "no escribe desde hace 12 min" in p["orderflow"]
    assert "orderflow" not in vigia.problemas(AHORA, vivo, None, None, AHORA, True, True, None,
                                              orderflow={"ultimo": AHORA - timedelta(minutes=5)})
    assert "orderflow" in vigia.problemas(AHORA, vivo, None, None, AHORA, True, True, None, orderflow={"ultimo": None})
    assert "orderflow" not in vigia.problemas(AHORA, vivo, None, None, AHORA, True, True, None)  # quien no lo mira


async def test_la_pasada_avisa_una_vez_y_otra_al_volver(tmp_path):
    enviados: list[str] = []

    def responde(r):
        enviados.append(json.loads(r.content)["text"])
        return httpx.Response(200, json={"ok": True})

    reloj = {"ahora": AHORA, "of": AHORA - timedelta(hours=16)}

    async def conecta():
        return _Db(reloj)

    def http():
        return httpx.AsyncClient(transport=httpx.MockTransport(responde))

    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)}
    f, vivo = tmp_path / "estado.json", {"ActiveState": "active"}
    p = await vigia.pasada(e, http(), vivo, conecta, f, AHORA, orderflow=True)
    assert "orderflow" in p["notificados"] and "order-flow" in enviados[-1] and len(enviados) == 1
    reloj["ahora"] = AHORA + timedelta(minutes=5)
    p = await vigia.pasada(e, http(), vivo, conecta, f, reloj["ahora"], orderflow=True)
    assert len(enviados) == 1, "el mismo problema se aviso dos veces"
    reloj["ahora"], reloj["of"] = AHORA + timedelta(minutes=10), asyncpg.InsufficientPrivilegeError("permission denied")
    p = await vigia.pasada(e, http(), vivo, conecta, f, reloj["ahora"], orderflow=True)
    assert "orderflow" in p["notificados"] and "orderflow" in p["sin_juzgar"] and "base" not in p["problemas"]
    assert len(enviados) == 1
    reloj["ahora"], reloj["of"] = AHORA + timedelta(minutes=15), AHORA + timedelta(minutes=14)
    p = await vigia.pasada(e, http(), vivo, conecta, f, reloj["ahora"], orderflow=True)
    assert "orderflow" not in p["notificados"] and len(enviados) == 2 and "resuelto" in enviados[-1]

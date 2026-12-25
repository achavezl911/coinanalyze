"""OJO-7 · 01 · scripts/configure_secrets.sh entero (el que rota una clave) devuelve la retencion a los valores de fabrica.

El guion pregunta por las claves y despues escribe una lista fija encima de lo que hubiera: HARD_DATA_RETENTION_DAYS=14 entre
ellas. En una maquina que guarda 365 dias, la pasada diaria siguiente borra 351 dias de velas, OI, funding y liquidaciones."""

from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "tests"), str(RAIZ)]
pytest.register_assert_rewrite("nginx_banco")
from nginx_banco import Banco  # noqa: E402

AJUSTES = {"HARD_DATA_RETENTION_DAYS": "365", "SNAPSHOT_RETENTION_DAYS": "90", "SCALP_TRADE_RETENTION_HOURS": "12"}
S = "BTCUSDT_PERP.A"


@pytest.fixture
def b(tmp_path):
    b = Banco(tmp_path)
    b.pon_en_el_entorno()
    lineas = [f'{k}="{v}"\n' for k, v in {**AJUSTES, "HTF_DATA_RETENTION_DAYS": "1500"}.items()]
    b.env.write_text(b.env.read_text() + "".join(lineas))
    yield b
    b.cierra()


def _quedan(b) -> dict[str, str]:
    dice = dict(re.findall(r"(?m)^([A-Z_]+)=[\"']?([^\"'\n]*)", b.env.read_text()))
    return {k: dice[k] for k in AJUSTES}


async def _velas_tras_la_poda(dias: int) -> int:
    """La poda de verdad de la pasada diaria, con una vela de 1 min por dia de los 364 ultimos. No deja nada."""
    from app.daily_agg import apply_retention

    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    tr = conn.transaction()
    await tr.start()
    try:
        await conn.execute(
            "INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
            " SELECT now() - make_interval(days => d), $1, '1min', 1, 1, 1, 1, 2, 1, 2, 1 FROM generate_series(1, 364) d", S)
        await apply_retention(conn, dias, 1500, 30, 48, 0)
        return await conn.fetchval("SELECT count(*) FROM ohlcv WHERE symbol = $1 AND interval = '1min'", S)
    finally:
        await tr.rollback()
        await conn.close()


def test_rotar_una_clave_no_cambia_lo_que_se_guarda(b):
    dicho = b.guion()
    assert "RETENTION" not in dicho  # y no lo dice
    assert _quedan(b) == AJUSTES


def test_rotar_una_clave_no_borra_historia(b):
    b.guion()
    assert asyncio.run(_velas_tras_la_poda(int(_quedan(b)["HARD_DATA_RETENTION_DAYS"]))) == 364


def test_control_solo_nginx_respeta_la_retencion(b):
    b.guion("--solo-nginx")
    assert _quedan(b) == AJUSTES
    assert asyncio.run(_velas_tras_la_poda(int(_quedan(b)["HARD_DATA_RETENTION_DAYS"]))) == 364


def test_control_una_retencion_fuera_de_la_lista_sobrevive(b):
    b.guion()
    assert 'HTF_DATA_RETENTION_DAYS="1500"' in b.env.read_text()

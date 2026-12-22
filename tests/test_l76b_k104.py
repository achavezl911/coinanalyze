"""MED-6 item 10 · K104 con el suelo de liquidations_realtime en 2026-11-09 y derivados_vivo declarada.

La falta que escaparia: un suelo un dia de mas taparia una perdida de verdad. El 11-10 es el primer dia que se juzga."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from banco_checks import CHECKS, ROOT, SQL_DE_VERDAD, arnes, corre, esquema

K104 = next(CHECKS.glob("K104-*.sh")).name
PRODSQL = SQL_DE_VERDAD.replace('-c "$1"\n', """-c "$(printf '%s' "$1" | sed "s/nspname='public'/nspname=current_schema()/")"\n""")
# Las variables de retencion las lee por bin/prod del coinalyze.env: una de 4000 dias deja el suelo como unico borde
PROD = """#!/bin/sh
case "$1" in *coinalyze.env*) printf 'LIQ_REALTIME_RETENTION_DAYS=4000\\nDERIVADOS_RETENTION_DAYS=90\\n' ;; esac
"""


async def _censo(tmp_path: Path, dsn: str) -> tuple[int, str]:
    h = tmp_path / "harness"
    (h / "checks").mkdir(exist_ok=True)
    (h / "estado").mkdir(exist_ok=True)
    (h / "checks/K104-tablas.tsv").write_text((CHECKS / "K104-tablas.tsv").read_text(encoding="utf-8"), encoding="utf-8")
    return corre(tmp_path, K104, dsn=dsn)


async def _liquidaciones(con, desde: date) -> None:
    await con.execute(
        "INSERT INTO liquidations_realtime(ts, symbol, exchange, side, notional_usd, price, qty, event_id) "
        "SELECT g + k * interval '1 hour', 'BTCUSDT_PERP.A', 'binance', 'long', 1, 1, 1, g::text || k "
        "FROM generate_series($1::date::timestamptz, now(), interval '1 day') g, generate_series(1, 3) k", desde)


@pytest.mark.parametrize(("dia", "rc_debido"), [("2026-11-08", 0), ("2026-11-09", 0), ("2026-11-10", 1), ("2026-11-11", 1)])
async def test_el_suelo_de_las_liquidaciones(tmp_path, dia, rc_debido):
    arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
    async with esquema("liquidations_realtime") as (con, dsn):
        await _liquidaciones(con, date(2026, 11, 7))
        rc, sale = await _censo(tmp_path, dsn)
        assert rc == 2 and "SEMBRAR la marca de agua" in sale, sale
        rc, sale = await _censo(tmp_path, dsn)
        assert rc == 0, sale
        await con.execute("DELETE FROM liquidations_realtime WHERE ts::date = $1 AND ts::time > '02:30'",
                          date.fromisoformat(dia))
        rc, sale = await _censo(tmp_path, dsn)
    assert rc == rc_debido, sale
    if rc_debido:
        assert "PERDIDA SILENCIOSA" in sale and dia in sale, sale


async def test_derivados_vivo_se_juzga_y_ya_no_sale_sin_declarar(tmp_path):
    arnes(tmp_path, prodsql=PRODSQL, prod=PROD)
    async with esquema("derivados_vivo") as (con, dsn):
        await con.execute(
            "INSERT INTO derivados_vivo(ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, "
            "funding_proximo) SELECT g, g, 'binance_usdm', 'BTC', 1, 1, 1, 1, 0, g FROM "
            "generate_series(now() - interval '9 days', now(), interval '3 hours') g")
        assert (await _censo(tmp_path, dsn))[0] == 2
        rc, sale = await _censo(tmp_path, dsn)
        assert rc == 0 and "1 de 1 tablas" in sale, sale
        dia = (datetime.now(UTC) - timedelta(days=4)).date()
        await con.execute("DELETE FROM derivados_vivo WHERE ts::date = $1", dia)
        rc, sale = await _censo(tmp_path, dsn)
    assert rc == 1 and "derivados_vivo" in sale and str(dia) in sale, sale


def test_ninguna_tabla_del_esquema_se_queda_sin_declarar():
    """El catalogo de sql/schema.sql contra las declaraciones: una tabla nueva sin su linea no la juzga nadie."""
    texto = re.sub(r"--[^\n]*", " ", (ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    tablas = set(re.findall(r"^CREATE TABLE (?:IF NOT EXISTS )?([a-z_0-9]+)\s*\(", texto, re.M))
    lineas = [x.split("\t") for x in (CHECKS / "K104-tablas.tsv").read_text(encoding="utf-8").splitlines()
              if x.strip() and not x.startswith("#")]
    assert len(tablas) > 60 and all(len(x) >= 4 for x in lineas)
    assert tablas - {x[0] for x in lineas} == set()

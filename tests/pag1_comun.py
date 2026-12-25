"""PAG-1 · lo comun: tablas plantadas en una base propia (TEST_DATABASE_URL), el lector de verdad y las funciones de la pagina en node."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
MIN = timedelta(minutes=1)


def t(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


class Mundo:
    """Escribe minutos con la forma en que los deja el colector: celda (si hubo operaciones) y cobertura."""

    def __init__(self, c):
        self.c = c

    async def minuto(self, ts, venue, compra=0, venta=0, nivel=100000, segundos=60, operaciones=None, activo="BTC"):
        if compra or venta:
            await self.c.execute("INSERT INTO orderflow_celda VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)", ts, venue, activo, Decimal(nivel),
                                 Decimal(str(compra)), Decimal(str(venta)), Decimal(str(compra)) * nivel, Decimal(str(venta)) * nivel,
                                 int(bool(compra)), int(bool(venta)))
        await self.c.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,$3,$4,$5,true)",
                             ts, venue, activo, segundos, int(bool(compra)) + int(bool(venta)))


@pytest.fixture
async def mundo():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL no configurada")
    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])  # todo se planta en tablas TEMP
    try:
        for tabla in ("orderflow_celda", "orderflow_cobertura", "orderflow_cinta", "liquidations_realtime", "orderflow_orden",
                      "orderflow_orden_hecha", "orderflow_umbral"):
            await c.execute(f"CREATE TEMP TABLE {tabla} (LIKE public.{tabla} INCLUDING DEFAULTS)")
        yield Mundo(c)
    finally:
        await c.close()


@pytest.fixture
def pagina():
    def corre(guion: str, **datos):
        """Ejecuta `guion` (cuerpo de una funcion con D, F, M, Ayuda) y devuelve su JSON."""
        js = ("const Ayuda = require('" + str(RAIZ / "tests/js/pag1-ayuda.js") + "');"
              "const F = require('" + str(RAIZ / "static/flujo/flujo-calculo.js") + "'); Object.assign(global, F);"
              "const Q = require('" + str(RAIZ / "static/flujo/flujo-liq.js") + "'); Object.assign(global, Q);"
              "const C = require('" + str(RAIZ / "static/libro/libro-calculo.js") + "'); Object.assign(global, C);"
              "const D = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              "console.log(JSON.stringify((() => {" + guion + "})()));")
        p = subprocess.run(["node", "-e", js], input=json.dumps(datos), capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stderr[-2000:]
        return json.loads(p.stdout)
    return corre

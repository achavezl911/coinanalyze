"""OJO-7 · 03 · un hueco de liquidaciones mas largo que lo que la ingesta vuelve a pedir se cierra con un importe corto, o como «sin eventos».

La ingesta pide el agregado de las ultimas 74 h (LIQUIDATION_HISTORY_LOOKBACK_HOURS) y nadie pide lo anterior. Con la maquina parada 100 h,
los cubos de las primeras 26 no se han preguntado nunca, y recupera_huecos los suma como cero: `source_cutoff_ts` solo certifica el final."""

from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / "tests"), str(RAIZ)]
import test_l76a_archivo as A  # noqa: E402
from l76a_base import esquema, nombre  # noqa: E402, F401 -- las fixtures
from test_l76a_archivo import _instante_de_la_prueba  # noqa: E402, F401

from app.ingest import LIQUIDATION_HISTORY_LOOKBACK_HOURS, upsert_liquidations  # noqa: E402

HORA, MIN = timedelta(hours=1), timedelta(minutes=1)


async def _apagon(c, horas: int, con_liquidaciones: range) -> tuple[float, dict]:
    """La maquina parada `horas`, con 10.000 USD liquidados en cada hora de `con_liquidaciones`. Al volver, la ingesta de verdad
    escribe lo que el proveedor contesta a su ventana; pasados nueve dias pasa el archivador de verdad."""
    ini, fin = A.VIEJO, A.VIEJO + horas * HORA
    await c.execute("CREATE TABLE IF NOT EXISTS liq_resto PARTITION OF liquidations_realtime DEFAULT")
    for t in (ini - 4 * MIN, fin + 3 * MIN):
        await A.evento(c, t)
    verdad = {ini - 5 * MIN: 500.0, fin + 5 * MIN: 500.0}
    verdad.update((ini + h * HORA, 10_000.0) for h in con_liquidaciones)
    await A.cubo(c, ini - 5 * MIN)
    corte = int((fin + 10 * MIN).timestamp())
    desde = corte - LIQUIDATION_HISTORY_LOOKBACK_HOURS * 3600
    contesta = [dict(t=int(t.timestamp()), l=usd, s=0) for t, usd in sorted(verdad.items()) if desde <= t.timestamp() <= corte]
    await upsert_liquidations(c, dict([(A.BTC, contesta)]), dict([(A.BTC, A.BTC)]), desde, corte)
    await A.certifica(c, A.AHORA)
    n = await A.hueco_liq(c, ini=ini, fin=fin)
    await A.pasada(c, A.Fuente())
    f = await c.fetchrow("SELECT status, resolution_reason AS razon, recovery_metadata AS m FROM data_gap WHERE id = $1", n)
    return 10_000.0 * len(con_liquidaciones), dict(json.loads(f["m"] or "null") or (), status=f["status"], razon=f["razon"])


DOS = pytest.mark.parametrize("horas", [pytest.param(70, id="control_70h"), pytest.param(100, id="100h")])


@DOS
async def test_el_importe_del_hueco_es_el_de_todo_el_hueco(esquema, horas):  # noqa: F811
    verdad, fila = await _apagon(esquema[1], horas, range(horas))
    assert fila["status"] == "unresolved" or fila["agregado_usd"] == verdad, fila["razon"]


@DOS
async def test_sin_eventos_solo_si_se_ha_preguntado(esquema, horas):  # noqa: F811
    """200.000 USD, todos en las primeras 20 h."""
    _, fila = await _apagon(esquema[1], horas, range(20))
    assert fila.get("method") != "liquidaciones_sin_eventos", (fila["eventos"], fila["agregado_usd"])

"""L62-R, punto 5 · lo que hace de verdad el recuperador en los dos casos que la entrega de L62 contaba mal.

No cambia nada: fija el comportamiento que ahora dicen los comentarios. Por eso pasa tambien en la rama de L62.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import FUNDING, OI, P5, Proveedor, corre, esquema_nuevo, fila, hueco
from test_l62_captura_propia import _captura, _muestras

B = datetime(2026, 12, 12, 9, tzinfo=UTC)


@pytest.fixture
async def base():
    async with esquema_nuevo() as (conn, _):
        await conn.execute("SELECT ensure_temporal_partitions($1, 2, 12)", B)
        yield conn


async def test_con_respuestas_vacias_el_hueco_espera_hasta_las_192_h_con_la_captura_entera(base) -> None:
    gid = await hueco(base, B)
    await _captura(base, _muestras(B))
    p = Proveedor(mudos={OI})
    for i, horas in enumerate((25, 100, 192), start=1):
        await corre(base, p, B + timedelta(hours=horas))
        assert (await fila(base, gid))["status"] == "unresolved" and len(p.pedidas) == 2 * i, horas
    await corre(base, p, B + timedelta(hours=192, minutes=5))
    assert (await fila(base, gid))["recovered_by"] == "captura.derivados_vivo@binance_usdm" and len(p.pedidas) == 6


@pytest.mark.parametrize("feed", ["open_interest_5min", "funding_rate"])
async def test_una_fila_nula_no_se_archiva_sola_pasado_el_horizonte(base, feed) -> None:
    """Sin captura que la cubra: sigue abierta a las 200 y a las 500 h, y ya no se pide."""
    gid = await hueco(base, B, feed=feed)
    p = Proveedor(nulas={(OI, B), (FUNDING, B)})
    await corre(base, p, B + timedelta(hours=30))
    antes, pedidas = await fila(base, gid), len(p.pedidas)
    assert antes["status"] == "unresolved" and pedidas > 0
    for horas in (200, 500):
        await corre(base, p, B + timedelta(hours=horas) + P5)
        assert await fila(base, gid) == antes and len(p.pedidas) == pedidas

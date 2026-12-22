"""L62-R, punto 2 · las 6 h y las 192 h, con los numeros a mano: si alguien cambia la constante, cae una de estas.

Las pruebas de L62 importan APURO_CAPTURA y HORIZONTE_METRICAS, asi que se mueven con ellas (AUD-L62, punto 8).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from l62_apoyo import FUNDING, OI, PREVISTO, Proveedor, corre, esquema_nuevo, fila, hueco
from test_l62_captura_propia import _captura, _muestras

import scripts.recupera_huecos as R

B = datetime(2026, 12, 12, 9, tzinfo=UTC)


@pytest.fixture
async def base():
    async with esquema_nuevo() as (conn, _):
        await conn.execute("SELECT ensure_temporal_partitions($1, 2, 12)", B)
        yield conn


@pytest.mark.parametrize("ahora,estado", [
    # una captura que guarda 10 dias pierde B el 12-22 a las 09:00Z; seis horas antes son las 03:00Z
    (datetime(2026, 12, 22, 3, 0, 0, 0, tzinfo=UTC), "unresolved"),
    (datetime(2026, 12, 22, 3, 0, 0, 1, tzinfo=UTC), "recovered"),
], ids=["quedan_6h", "quedan_6h_menos_1us"])
async def test_a_la_captura_le_quedan_6_horas(base, monkeypatch, ahora, estado) -> None:
    monkeypatch.setattr(R, "HORIZONTE_METRICAS", timedelta(days=30))  # que no sea el horizonte quien decida
    gid = await hueco(base, B)
    await _captura(base, _muestras(B))
    await corre(base, Proveedor(mudos={OI}), ahora, retencion_captura=timedelta(days=10))
    assert (await fila(base, gid))["status"] == estado


@pytest.mark.parametrize("ahora,pedidas,estado", [
    # 8 dias justos despues de B: la fuente aun lo sirve, y se le pregunta (el bucket solo y con sus vecinos)
    (datetime(2026, 12, 20, 9, 0, 0, tzinfo=UTC), 2, "unresolved"),
    # un segundo mas: ya no se pide y se rellena con lo nuestro
    (datetime(2026, 12, 20, 9, 0, 1, tzinfo=UTC), 0, "recovered"),
], ids=["192h", "192h_y_1s"])
async def test_la_fuente_sirve_las_metricas_192_horas(base, ahora, pedidas, estado) -> None:
    propias = [await hueco(base, B), await hueco(base, B, feed="predicted_funding_rate")]
    ajenas = [await hueco(base, B, exchange="bybit"), await hueco(base, B, feed="funding_rate")]  # no salen de la captura
    await _captura(base, _muestras(B))
    p = Proveedor(mudos={OI, PREVISTO, FUNDING})
    await corre(base, p, ahora)
    assert len(p.pedidas) == 4 * pedidas
    assert [(await fila(base, g))["status"] for g in propias] == [estado] * 2
    assert [(await fila(base, g))["status"] for g in ajenas] == ["unresolved"] * 2

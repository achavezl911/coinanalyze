"""OJO-8 · 07: /api/libro/cobertura cuenta como no cubiertos los minutos enteros que tiro la poda.

app/libro.py poda() borra a los LIBRO_RETENTION_DAYS (3) los minutos COMPLETOS y deja los cortos; app/libro_lectura.py cobertura() admite siete dias
y divide por todos sus minutos sin decir que los de antes del corte ya no estan. Lo que queda de esos dias son solo los malos."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from ojo8_util import Base

from app import libro as lb
from app import libro_lectura as ll


@pytest.mark.parametrize("dias", [2, 6], ids=["control", "seis_dias"])
async def test_un_libro_sin_un_solo_fallo_no_sale_a_la_mitad(dias, monkeypatch):
    fin = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=5)
    ini = fin - timedelta(days=dias)
    n = dias * 1440
    async with Base() as base:
        mins = [ini + timedelta(minutes=k) for k in range(n)]
        await base.conn.execute(lb.COBERTURA_SQL, mins, ["bybit_linear"] * n, ["BTC"] * n, [60] * n, [12] * n, [0] * n, [0] * n, [0] * n)
        pool = await base.pool()
        vueltas = []

        async def duerme(s):  # la poda de verdad, una vuelta: su primer sueno pasa y en el segundo se corta
            vueltas.append(s)
            if len(vueltas) > 1:
                raise asyncio.CancelledError

        async def nada(*_a, **_k):
            return None

        monkeypatch.setattr(lb, "asyncio", type("A", (), {"sleep": staticmethod(duerme), "CancelledError": asyncio.CancelledError}))
        monkeypatch.setattr(lb, "apply_temporal_retention", nada)  # las particiones de las fotos, que aqui no hay
        with pytest.raises(asyncio.CancelledError):
            await lb.poda(pool, None)
        r = await ll.cobertura(base.conn, symbol="BTC", desde=ll.iso(ini), hasta=ll.iso(fin), venues="bybit_linear")
        await pool.close()
    v = r["venues"][0]
    dice = any(k for k in (*r, *v) if any(x in k for x in ("reten", "disponible", "dato_desde", "podad")))
    assert v["completos"] == v["minutos_esperados"] or dice, (
        f"todos los minutos fueron de 60 s y la ruta dice completos={v['completos']} de {v['minutos_esperados']}, "
        f"filas={v['filas']}, huecos_declarados={v['huecos_declarados']}; ni una palabra de la retencion en {sorted(r)}")

"""SL-C-R · grandes-capa y grandes-zona no nombran un instante posterior a su corte: el fin de cada umbral no pasa de el, y
la ultima hora marcada es la ultima que acaba en la ventana pedida (null si no hay ninguna)."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta

import pytest
from test_orderflow_l41 import conn, esquema  # noqa: F401 (accesorios)

from app import orderflow_lectura as lec

HORA, US, MS = timedelta(hours=1), timedelta(microseconds=1), timedelta(milliseconds=1)
LUNES = datetime(2026, 12, 21, tzinfo=UTC)
ARRANQUE = datetime(2026, 12, 11, tzinfo=UTC)  # el primer U de sql/schema.sql
AHORA = LUNES + timedelta(hours=9, minutes=17)


@pytest.fixture(autouse=True)
def _reloj(monkeypatch):
    monkeypatch.setattr(lec, "_ahora", lambda: AHORA)


async def marca(c, *horas: datetime, perdida: bool = False) -> None:
    await c.executemany("INSERT INTO orderflow_orden_hecha (ts, symbol, filas, perdida) VALUES ($1, 'BTC', $2, $3)",
                        [(h, None if perdida else 0, perdida) for h in horas])


async def cambia_u(c, desde: datetime) -> None:
    """Lo que escribe recalcula_umbrales: cierra el vigente y abre el nuevo, los dos en `desde`."""
    await c.execute("UPDATE orderflow_umbral SET hasta = $1 WHERE symbol = 'BTC' AND hasta IS NULL", desde)
    await c.execute("INSERT INTO orderflow_umbral (symbol, tipo, nivel, usd, escalon, desde, origen, dias, calibrada, creada)"
                    " SELECT symbol, tipo, nivel, round(power(2::float8, (escalon + 2) / 2.0))::numeric, escalon + 2, $1, 'semanal', 7, true, $1 FROM orderflow_umbral"
                    " WHERE symbol = 'BTC' AND hasta = $1", desde)


async def zona(c, a: datetime, b: datetime) -> dict:
    return await lec.grandes_zona(c, symbol="BTC", desde=a.isoformat(), hasta=b.isoformat(), paso=None)


async def capa(c, a: datetime, b: datetime) -> dict:
    return await lec.grandes_capa(c, symbol="BTC", desde=a.isoformat(), hasta=b.isoformat(), marco="1h", paso=None, venues=None)


def fines(d: dict) -> set:
    return {u["hasta"] for u in d["umbrales"]}


@pytest.mark.parametrize("lee", [zona, capa])
async def test_el_fin_del_umbral_no_pasa_del_corte(conn, lee):  # noqa: F811
    """El U nuevo llega el lunes a las 00:00: en la ventana que acaba antes no se sabia; en la que acaba despues, si."""
    antes = {b: await lee(conn, b - 3 * HORA, b) for b in (LUNES - HORA, LUNES)}
    assert all(fines(d) == {lec.iso(b)} for b, d in antes.items())
    await cambia_u(conn, LUNES)
    for b, d in antes.items():  # justo en el borde (b = LUNES) y una hora antes: la misma respuesta
        assert await lee(conn, b - 3 * HORA, b) == d
    d = await lee(conn, LUNES - HORA, LUNES + HORA)
    assert fines(d) == {lec.iso(LUNES), lec.iso(LUNES + HORA)}


@pytest.mark.parametrize("paso", [-US, timedelta(0), US])
def test_el_borde_exacto_del_fin(paso):
    f = {"usd": 1, "escalon": 1, "desde": ARRANQUE, "hasta": LUNES + paso, "origen": "x", "dias": 7, "calibrada": True}
    assert lec._umbral_json(f, LUNES)["hasta"] == lec.iso(min(LUNES + paso, LUNES))
    assert lec._umbral_json({**f, "hasta": None}, LUNES)["hasta"] == lec.iso(LUNES)
    assert lec._umbral_json({**f, "hasta": None})["hasta"] is None  # sin corte, el vigente no tiene fin
    assert lec._umbral_json(f)["hasta"] == lec.iso(LUNES + paso)


async def test_la_ultima_hora_es_la_de_la_ventana(conn):  # noqa: F811
    h = [ARRANQUE + timedelta(days=2) + k * HORA for k in range(12)]
    await marca(conn, *h[2:5][::-1], h[7], h[9])  # fuera de orden
    await marca(conn, h[5], perdida=True)
    casos = {(0, 2): None, (0, 3): 2, (0, 4): 3, (2, 5): 4, (4, 5): 4, (3, 6): 4, (5, 7): None, (5, 8): 7, (6, 9): 7, (0, 12): 9,
             (10, 12): None}
    # HAL-2 (SLCR-N3): sin ninguna en la ventana, la edad es la de la ultima de antes y sigue creciendo
    antes = {(5, 7): 4, (10, 12): 9}
    for (x, y), k in casos.items():
        d = await zona(conn, h[x], h[0] + y * HORA)
        assert d["ultima_hora"] == (None if k is None else lec.iso(h[k])), (x, y)
        k = antes.get((x, y), k)
        assert d["edad_s"] == (None if k is None else (AHORA - h[k] - HORA).total_seconds())
    quietas = {xy: await zona(conn, h[xy[0]], h[0] + xy[1] * HORA) for xy in casos if xy[1] < 10}
    await marca(conn, h[10], h[11])  # tarde: una marca de despues del corte
    for (x, y), d in quietas.items():
        assert await zona(conn, h[x], h[0] + y * HORA) == d


async def test_sin_ninguna_marca_no_hay_ultima_hora(conn):  # noqa: F811
    d = await zona(conn, LUNES - 3 * HORA, LUNES)
    assert d["ultima_hora"] is None and d["edad_s"] is None


async def test_nada_nombra_un_instante_posterior_al_corte(conn):  # noqa: F811
    """Ventanas al azar, con el umbral cambiado cada pocas horas: ni un `hasta` de umbral ni la ultima hora pasan de b."""
    r = random.Random(5)
    for k in range(6):
        await cambia_u(conn, LUNES + timedelta(hours=k, milliseconds=k))
    await marca(conn, *[LUNES + k * HORA for k in range(-20, 9) if r.random() < 0.7])
    for _ in range(40):
        a = LUNES + r.randint(-20, 7) * HORA
        b = a + r.randint(1, 6) * HORA
        for d in (await zona(conn, a, b), await capa(conn, a, b)):
            assert d["umbrales"] and all(u["desde"] < u["hasta"] <= lec.iso(b) for u in d["umbrales"]), json.dumps(d)[:300]
            assert not d.get("ultima_hora") or lec.iso(a) <= d["ultima_hora"] <= lec.iso(b - HORA)


@pytest.mark.parametrize("lee", [zona, capa])
@pytest.mark.parametrize("paso", [-US, US])
async def test_un_corte_a_un_microsegundo_de_un_instante_servido_se_rechaza(conn, lee, paso):  # noqa: F811
    """Las dos rutas solo admiten cortes en su rejilla: no hay respuesta que pueda nombrar el instante de al lado."""
    with pytest.raises(lec.Peticion):
        await lee(conn, LUNES - 3 * HORA, LUNES + paso)

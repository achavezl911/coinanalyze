"""L41-R · K108 y K112 recalculan los cubos de /api/orderflow/indicadores con la regla de L41: con `hasta` fuera de un borde
de 5 min dan por bueno lo que sirve la ruta, y siguen condenando cada defecto plantado."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from test_orderflow_l41 import (  # noqa: F401
    CINCO,
    HORA,
    LUNES,
    MIN,
    _dsn,
    _puntos,
    _reloj,
    conn,
    esquema,
)

from app import orderflow_lectura as lec

CHECKS = Path(__file__).resolve().parents[1] / "harness" / "checks"


def _juez(fichero: str):
    nombre = f"{fichero[:4].lower()}_{uuid.uuid4().hex[:6]}"
    spec = importlib.util.spec_from_file_location(nombre, CHECKS / fichero)
    m = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture(params=["K108", "K112"])
def juzga(request, esquema, monkeypatch):  # noqa: F811
    """juzga(servido) -> los defectos que ve el juez, contra las tablas de la prueba (por psql, como siempre)."""
    dsn = _dsn()
    dsn += ("&" if "?" in dsn else "?") + f"options=-csearch_path%3D{esquema}%2Cpublic"
    if request.param == "K108":
        k = _juez("K108-orderflow.py")
        return lambda d: k.juzga_indicadores(dsn, "BTC", d)
    k = _juez("K112-indicadores.py")
    monkeypatch.setattr(k, "BASE", "banco")
    monkeypatch.setattr(k, "DB", dsn)
    return lambda d: k.servido_indicadores({"activo": "BTC"}, d)


async def _sirve(conn, monkeypatch, hasta) -> dict:  # noqa: F811
    reloj = LUNES + 3 * HORA
    _reloj(monkeypatch, reloj)
    d = await lec.indicadores(conn, symbol="BTC", desde=lec.iso(hasta - 12 * MIN), hasta=lec.iso(hasta), marco="1m")
    return {**json.loads(json.dumps(d)), "as_of": lec.iso(reloj)}


async def _certifica(conn) -> None:  # noqa: F811
    """El barrido de la ingesta certifica la franja y hay cinco minutos sin fila de liquidaciones a los dos lados del corte."""
    await _puntos(conn, [LUNES + k * CINCO for k in range(-12, 12)])
    await conn.execute("DELETE FROM liquidations WHERE ts IN ($1, $2)", LUNES, LUNES + CINCO)
    await conn.execute(
        "INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES ('ingest:liquidations_history',$1,'ok',$2)",
        LUNES + 2 * HORA, json.dumps({"source_start_ts": int((LUNES - HORA).timestamp()),
                                      "source_cutoff_ts": int((LUNES + HORA).timestamp())}))


async def test_los_jueces_dan_por_bueno_un_hasta_fuera_del_borde(conn, juzga, monkeypatch) -> None:  # noqa: F811
    await _certifica(conn)
    cortados = 0
    for m in range(16):  # en el borde de 5 min y en cada minuto entre dos
        d = await _sirve(conn, monkeypatch, LUNES + m * MIN)
        cortados += d["regla"].endswith(lec.REGLA_CORTE)
        assert juzga(d) == [], m
    assert cortados == 12


async def test_los_jueces_condenan_lo_plantado_en_el_cubo_del_corte(conn, juzga, monkeypatch) -> None:  # noqa: F811
    await _certifica(conn)
    bueno = await _sirve(conn, monkeypatch, LUNES + 7 * MIN)
    assert juzga(bueno) == []
    entero = await _sirve(conn, monkeypatch, LUNES + 10 * MIN)

    def planta(clave: str, **cambios) -> list[str]:
        d = copy.deepcopy(bueno)
        d["series"][clave]["cubos"][-1].update(cambios)
        return juzga(d)
    for s in bueno["series"].values():
        c = s["cubos"][-1]
        assert (c["estado"], c["puntos"], c["ceros"], c["pendientes"], c["valores"]) == ("pendiente", 0, 0, 1, None)
    # la regla vieja: el punto que acaba despues de hasta (o su cero certificado, en las liquidaciones), dado por bueno
    assert entero["series"]["liquidaciones"]["cubos"][-1]["ceros"] == 1
    for clave in bueno["series"]:
        assert any(clave in x for x in planta(clave, **entero["series"][clave]["cubos"][-1])), clave
    assert planta("oi_binance", valores={"oi": "0"})  # pendiente servido como cero
    assert planta("oi_binance", estado="hueco", faltan=1, pendientes=0)
    # y en un cubo que el corte no toca
    for clave, campo in (("oi_binance", "oi"), ("liquidaciones", "largos")):
        d = copy.deepcopy(bueno)
        v = d["series"][clave]["cubos"][0]["valores"]
        v[campo] = str(Decimal(v[campo]) + 1)
        assert juzga(d), clave

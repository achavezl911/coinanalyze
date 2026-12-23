"""T53-B · GET /api/colas y GET /api/excursion sobre sql/schema.sql: el pronóstico de hoy, el de ayer, el de otra versión o ninguno; el
perfil horario que sale de las velas de 5 min, y desde cuándo está el mercado en su tercil. La base es la de
tests/test_volatilidad_postgres.py: la misma pasada que corre en producción escribe el pronóstico."""

from __future__ import annotations

import json
import math
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import HTTPException
from test_volatilidad_postgres import (  # noqa: F401 - la fixture
    BTC,
    CERO,
    DIA,
    HOY,
    MIN,
    SIMBOLOS,
    _Pool,
    a_las,
    base,
    quita,
    velas,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import colas_congela as K  # noqa: E402

from app import colas as c  # noqa: E402
from app import volatilidad as v  # noqa: E402
from app.datos import colas as datos  # noqa: E402
from app.rutas import colas as ruta  # noqa: E402

LAS_14 = CERO + timedelta(hours=14, minutes=37)


def _reloj(ahora: datetime) -> type:
    return type("Reloj", (datetime,), {"now": classmethod(lambda _, tz=None: ahora)})


async def pide(conn, monkeypatch, ahora: datetime, que: str = "colas", **params) -> dict:
    monkeypatch.setattr(ruta, "datetime", _reloj(ahora))
    params = {"symbol": "BTC", **params}
    peticion = SimpleNamespace(query_params=params, app=SimpleNamespace(state=SimpleNamespace(pool=_Pool(conn))))
    return json.loads(json.dumps(await getattr(ruta, que)(peticion, **params), allow_nan=False))


async def con_velas(conn, dias: int = 95, simbolos=(BTC,), pasada: bool = True) -> None:
    await velas(conn, CERO - dias * DIA, CERO, simbolos)
    if pasada:
        await a_las(conn, CERO + MIN, simbolos)


async def pronostico(conn, dia: date, sigma: float, version: str = v.VERSION, symbol: str = BTC) -> None:
    await conn.execute("UPDATE reloj SET t=$1", v.medianoche(dia) + MIN)
    await conn.execute(
        """INSERT INTO volatilidad_pronostico (symbol, dia, metodo, version, f, entrada_varianzas, entrada_retornos, escrito)
           VALUES ($1, $2, 'har', $3, array_fill($4::float8, ARRAY[9]), array_fill($4::float8, ARRAY[30]), array_fill(288::smallint, ARRAY[30]),
                   clock_timestamp())""", symbol, dia, version, sigma ** 2)


# ------------------------------------------------------------------------------------------------- con dato
async def test_la_respuesta_entera_sale_de_la_pasada_y_de_las_velas(base, monkeypatch):  # noqa: F811
    conn = base.c
    await con_velas(conn)
    r = await pide(conn, monkeypatch, LAS_14)
    s = math.sqrt(await conn.fetchval("SELECT f[1] FROM volatilidad_pronostico WHERE symbol=$1 AND metodo='har' AND dia=$2", BTC, HOY))
    assert (r["estado"], r["motivo"], r["hora"], r["dia"], r["sigma_version"]) == ("ok", None, "2026-12-22T14:00:00Z", "2026-12-22", "har-1")
    assert r["sigma_d_pct"] == pytest.approx(100 * s, rel=1e-12) and r["sigma_escrita"] == "2026-12-22T00:01:00Z" and r["sigma_tarde"] is False
    assert r["medicion"] == "medido en historia, no en vivo" and r["perfil"]["horas_enteras"] == r["perfil"]["horas"] == 2160 and r["perfil"]["motivo"] is None
    assert len(r["horizontes"]) == 18 and [x["minutos"] for x in r["maximo"]] == [5, 15, 60, 240, 1440]
    perfil = c.perfil(await datos.horas(conn, BTC, HOY))
    d = c.tabla()["activos"]["BTC"]["movimientos"]["240"]
    f = next(x for x in r["horizontes"] if (x["h"], x["x_pct"]) == (4, 1.0))
    assert (f["desde"], f["hasta"]) == ("2026-12-22T14:00:00Z", "2026-12-22T18:00:00Z")
    assert f["probabilidad"] == pytest.approx(c.parte(d["v"], d["n"], c.NIVELES, 0.01 / (s * math.sqrt(1 / 6 * sum(perfil[0][14:18]) / 4))), rel=1e-9)
    assert {"n", "n_efectivo", "etiqueta", "motivo", "seleccion", "texto"} <= set(f) and f["etiqueta"] in (c.MEDIDO, c.SIN_CALIBRAR)


async def test_el_perfil_de_la_base_es_el_que_se_midio(base):  # noqa: F811
    """El mismo de scripts/colas_congela.py sobre las mismas velas, con tres que faltan: una dentro de su hora, la última de otra (se
    lleva también la siguiente) y la última del día anterior a la ventana."""
    conn = base.c
    await velas(conn, CERO - 95 * DIA, CERO, SIMBOLOS)
    falta = [CERO - 10 * DIA + timedelta(hours=5, minutes=20), CERO - 20 * DIA + timedelta(hours=7, minutes=55), CERO - 90 * DIA - timedelta(minutes=5)]
    await quita(conn, BTC, *falta)
    suyo = await datos.horas(conn, BTC, HOY)
    assert sum(n for n, _ in suyo.values()) == 2160 - 4
    minutos = (HOY - date(2020, 1, 1)).days * 1440
    cierre = np.full(minutos, np.nan)
    for f in await conn.fetch("SELECT ts, close FROM ohlcv WHERE symbol=$1 AND interval='5min'", BTC):
        cierre[int((f["ts"] - v.medianoche(date(2020, 1, 1))) / MIN) + 4] = f["close"]
    horas = K.varianzas(cierre)[2]
    suyo, medido = c.perfil(suyo), K.perfiles(horas)[-1]
    assert np.allclose(suyo, medido, rtol=1e-9) and not np.allclose(suyo[0], 1, rtol=1e-3)


@pytest.mark.parametrize("dia", [HOY - DIA, HOY - 45 * DIA])
async def test_un_dia_con_una_vela_que_falta_no_apaga_el_panel(base, monkeypatch, dia):  # noqa: F811
    conn = base.c
    await velas(conn, CERO - 95 * DIA, CERO, (BTC,))
    await quita(conn, BTC, v.medianoche(dia) + timedelta(hours=9, minutes=30))
    await a_las(conn, CERO + MIN, (BTC,))
    r = await pide(conn, monkeypatch, LAS_14)
    assert r["estado"] == "ok" and r["perfil"]["horas_enteras"] == 2159 and all(x["probabilidad"] is not None for x in r["horizontes"])


# ------------------------------------------------------------------------------------------------- sin dato
async def test_sin_pronostico_da_el_motivo_de_volatilidad_y_ninguna_cifra(base, monkeypatch):  # noqa: F811
    conn = base.c
    for ahora, dice in ((CERO + 5 * MIN, "aún no ha cerrado el 2026-12-21"), (LAS_14, "no tiene varianza guardada")):
        r = await pide(conn, monkeypatch, ahora)
        assert r["estado"] == "sin dato" and dice in r["motivo"] and r["sigma_d_pct"] is None and r["tercil"] is None and r["perfil"] is None
        assert len(r["horizontes"]) == 18 and all(x["probabilidad"] is None and x["motivo"] == r["motivo"] for x in r["horizontes"])
        assert all(x["p99_pct"] is None and x["motivo"] == r["motivo"] for x in r["maximo"])
        e = await pide(conn, monkeypatch, ahora, "excursion", lado="largo", horas=24.0, contra_pct=2.0)
        assert e["estado"] == "sin dato" and e["motivo"] == r["motivo"] and e["edades"] == [] and e["aviso"] is None


@pytest.mark.parametrize(("dia", "version"), [(HOY - DIA, "har-1"), (HOY + DIA, "har-1"), (HOY, "har-2")])
async def test_un_pronostico_de_ayer_de_manana_o_de_otra_version_no_sirve(base, monkeypatch, dia, version):  # noqa: F811
    conn = base.c
    await con_velas(conn, pasada=False)
    await pronostico(conn, dia, 0.03, version)
    r = await pide(conn, monkeypatch, LAS_14)
    assert r["estado"] == "sin dato" and r["motivo"].startswith("sin dato: ") and all(x["probabilidad"] is None for x in r["horizontes"])
    assert (await pide(conn, monkeypatch, LAS_14, "excursion", lado="corto", horas=1.0))["edades"] == []


async def test_la_tabla_de_otra_sigma_no_se_usa_nunca(base, monkeypatch):  # noqa: F811
    conn = base.c
    await con_velas(conn)
    vieja = {**c.tabla(), "sigma_version": "har-0"}
    monkeypatch.setattr(c, "tabla", lambda: vieja)
    for r in (await pide(conn, monkeypatch, LAS_14), await pide(conn, monkeypatch, LAS_14, "excursion", lado="corto", horas=1.0)):
        assert r["motivo"] == "sin dato: colas-1 se hizo para la σ har-0 y el pronóstico que se sirve es har-1" and r["sigma_d_pct"] is None
        assert all(x["probabilidad"] is None for x in r.get("horizontes", []))

    def rota():
        raise ValueError("colas-1.json: a medias")
    monkeypatch.setattr(c, "tabla", rota)
    r = await pide(conn, monkeypatch, LAS_14)
    assert "no se puede leer" in r["motivo"] and r["horizontes"] == r["maximo"] == [] and r["version"] is None


async def test_con_pocos_dias_de_velas_solo_habla_el_dia(base, monkeypatch):  # noqa: F811
    conn = base.c
    await con_velas(conn, 60)
    r = await pide(conn, monkeypatch, LAS_14)
    assert r["estado"] == "ok" and "pide 45 horas enteras" in r["perfil"]["motivo"] and 1400 < r["perfil"]["horas_enteras"] < 1441
    assert [x["probabilidad"] is None for x in r["horizontes"]] == [True] * 12 + [False] * 6
    assert {x["motivo"] for x in r["horizontes"][:12]} == {r["perfil"]["motivo"]}


async def test_lo_que_pasa_hoy_no_cambia_nada_de_hoy(base, monkeypatch):  # noqa: F811
    """Solo datos cerrados: con las velas de hoy, por disparatadas que sean, la respuesta de las 14:37 es la misma."""
    conn = base.c
    await con_velas(conn)
    antes = await pide(conn, monkeypatch, LAS_14)
    await velas(conn, CERO, CERO + DIA, (BTC,), factor=3.0)
    await pronostico(conn, HOY + DIA, 0.2)
    assert await pide(conn, monkeypatch, LAS_14) == antes


# ------------------------------------------------------------------------------------------------- el tercil y desde cuándo
async def test_desde_cuando_esta_en_su_tercil(base, monkeypatch):  # noqa: F811
    conn = base.c
    lo, hi = c.tabla()["activos"]["BTC"]["terciles"]["limites"]
    medio, alto = (lo + hi) / 2, hi * 1.5
    for k, s in enumerate((medio, medio, medio, alto, medio)):
        await pronostico(conn, HOY - k * DIA, s)
    r = await pide(conn, monkeypatch, LAS_14)
    assert (r["tercil"], r["tercil_desde"], r["tercil_desde_antes"]) == ("medio", "2026-12-20", False)
    e = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=24.0)
    assert e["tercil"] == "medio" and e["tercil_limites"]["pct"] == pytest.approx([100 * lo, 100 * hi])


def test_un_dia_sin_pronostico_corta_la_racha_y_se_dice():
    lim, d = [1.0, 2.0], [HOY - k * DIA for k in range(5)]
    assert ruta._desde([(d[0], 1.5), (d[1], 1.5), (d[3], 1.5)], lim, HOY) == (d[1], True)
    assert ruta._desde([(d[0], 1.5)], lim, HOY) == (d[0], True) and ruta._desde([], lim, HOY) == (None, True)
    assert ruta._desde([(d[0], 1.5), (d[1], 2.5)], lim, HOY) == (d[0], False)


# ------------------------------------------------------------------------------------------------- el recorrido en contra
async def test_excursion_nombra_las_edades_que_usa(base, monkeypatch):  # noqa: F811
    conn = base.c
    await pronostico(conn, HOY, 0.02)
    justa = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=24.0, contra_pct=2.0)
    assert [x["horas"] for x in justa["edades"]] == [24] and justa["aviso"] is None and justa["estado"] == "ok"
    x = justa["edades"][0]
    d = c.tabla()["activos"]["BTC"]["contra"]["largo"][justa["tercil"]]["24"]
    assert x["parte"]["parte"] == pytest.approx(c.parte(d["v"], d["n"], c.NIVELES_EDAD, 1.0)) and x["n"] == d["n"] > x["n_efectivo"] == d["n_efectivo"]
    assert 0 < x["p50_pct"] < x["p80_pct"] < x["p95_pct"] < x["p99_pct"] and [q["p"] for q in x["cuantiles"]] == [50, 80, 95, 99]
    entre = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=30.5)
    assert [y["horas"] for y in entre["edades"]] == [24, 72] and "a 30,5 horas no se ha medido" in entre["aviso"] and "24 y 72" in entre["aviso"]
    assert entre["edades"][0]["p95_pct"] == x["p95_pct"] and entre["edades"][0]["parte"] is None
    lejos = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=72.5)
    assert (lejos["estado"], lejos["motivo"], lejos["edades"]) == ("sin dato", "sin dato: solo se ha medido hasta 72 horas", [])


async def test_lo_que_no_se_reconoce_es_422(base, monkeypatch):  # noqa: F811
    with pytest.raises(HTTPException) as e:
        await pide(base.c, monkeypatch, LAS_14, "excursion", lado="arriba", horas=24.0)
    assert e.value.status_code == 422 and "largo, corto" in e.value.detail

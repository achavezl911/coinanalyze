"""T53-B y T53-C · GET /api/colas y GET /api/excursion sobre sql/schema.sql: el pronóstico de hoy, el de ayer, el de otra versión o
ninguno; el perfil horario que sale de las velas de 5 min y se lee una vez al día; las 3 últimas horas, de las velas de 1 min; las dos
preguntas, y desde cuándo está el mercado en su tercil. La base es la de
tests/test_volatilidad_postgres.py: la misma pasada que corre en producción escribe el pronóstico."""

from __future__ import annotations

import asyncio
import json
import math
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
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


@pytest.fixture(autouse=True)
def sin_memoria(monkeypatch):
    """Cada prueba empieza como un proceso recién arrancado."""
    monkeypatch.setattr(ruta, "PERFILES", ruta.Perfiles())


async def minutos(conn, desde: datetime, hasta: datetime, factor: float = 1.0, symbol: str = BTC) -> None:
    """Velas de 1 min con apertura en [desde, hasta), que suben y bajan `factor` por mil cada 5 minutos: cada retorno de 5 min vale eso."""
    await conn.execute(
        """INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
           SELECT t, $3, '1min', p, p, p, p, 10, 5, 1, 1 FROM generate_series($1::timestamptz, $2::timestamptz - interval '1 minute', interval '1 minute') t,
                  LATERAL (SELECT 100 * exp($4::float8 / 1000 * (floor(extract(epoch FROM t) / 300 + 0.2)::bigint % 2)) AS p) x
           ON CONFLICT (symbol, interval, ts) DO UPDATE SET open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low, close = EXCLUDED.close""",
        desde, hasta, symbol, factor)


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
    perfil = c.perfil((await datos.horas(conn, BTC, HOY))[0])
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
    suyo, de_ayer = await datos.horas(conn, BTC, HOY)
    assert de_ayer == 24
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
        e = await pide(conn, monkeypatch, ahora, "excursion", lado="largo", horas=24.0, pregunta="entro", contra_pct=2.0)
        assert e["estado"] == "sin dato" and e["motivo"] == r["motivo"] and e["edades"] == [] and e["aviso"] is None


@pytest.mark.parametrize(("dia", "version"), [(HOY - DIA, "har-1"), (HOY + DIA, "har-1"), (HOY, "har-2")])
async def test_un_pronostico_de_ayer_de_manana_o_de_otra_version_no_sirve(base, monkeypatch, dia, version):  # noqa: F811
    conn = base.c
    await con_velas(conn, pasada=False)
    await pronostico(conn, dia, 0.03, version)
    r = await pide(conn, monkeypatch, LAS_14)
    assert r["estado"] == "sin dato" and r["motivo"].startswith("sin dato: ") and all(x["probabilidad"] is None for x in r["horizontes"])
    assert (await pide(conn, monkeypatch, LAS_14, "excursion", lado="corto", horas=1.0, pregunta="cumple"))["edades"] == []


async def test_la_tabla_de_otra_sigma_no_se_usa_nunca(base, monkeypatch):  # noqa: F811
    conn = base.c
    await con_velas(conn)
    vieja = {**c.tabla(), "sigma_version": "har-0"}
    monkeypatch.setattr(c, "tabla", lambda: vieja)
    for r in (await pide(conn, monkeypatch, LAS_14), await pide(conn, monkeypatch, LAS_14, "excursion", lado="corto", horas=1.0, pregunta="cumple")):
        assert r["motivo"] == "sin dato: colas-2 se hizo para la σ har-0 y el pronóstico que se sirve es har-1" and r["sigma_d_pct"] is None
        assert all(x["probabilidad"] is None for x in r.get("horizontes", []))

    def rota():
        raise ValueError("colas-2.json: a medias")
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


async def test_lo_que_pasa_despues_de_la_ultima_hora_en_punto_no_cambia_nada(base, monkeypatch):  # noqa: F811
    """Solo datos cerrados: cortada la base en las 14:00Z o con lo que venga después, por disparatado que sea, la respuesta de las 14:37 es
    la misma. Y el control: un cierre de antes de las 14:00Z sí la cambia."""
    conn, las_14 = base.c, CERO + timedelta(hours=14)
    await con_velas(conn)
    await minutos(conn, CERO, las_14, 1.0)
    pide_todo = [{"que": "colas"}, *({"que": "excursion", "lado": "largo", "horas": h, "pregunta": p, "contra_pct": 1.0} for h in (1.0, 30.0) for p in c.PREGUNTAS)]
    antes = [await pide(conn, monkeypatch, LAS_14, **x) for x in pide_todo]
    await velas(conn, CERO, CERO + DIA, (BTC,), factor=3.0)
    await minutos(conn, las_14, CERO + DIA, 90.0)
    await pronostico(conn, HOY + DIA, 0.2)
    assert [await pide(conn, monkeypatch, LAS_14, **x) for x in pide_todo] == antes and antes[0]["ultimas_horas"]["cociente"] is not None
    await minutos(conn, las_14 - 6 * MIN, las_14, 90.0)
    assert (await pide(conn, monkeypatch, LAS_14))["ultimas_horas"] != antes[0]["ultimas_horas"]


# ------------------------------------------------------------------------------------------------- las 3 últimas horas
async def test_las_tres_ultimas_horas_contra_lo_previsto(base, monkeypatch):  # noqa: F811
    """36 retornos de 5 min de tanto por mil contra la σ y el perfil de hoy: el factor que da el doble justo, y uno por encima."""
    conn, las_14 = base.c, CERO + timedelta(hours=14)
    await con_velas(conn)
    s = math.sqrt(await conn.fetchval("SELECT f[1] FROM volatilidad_pronostico WHERE symbol=$1 AND metodo='har' AND dia=$2", BTC, HOY))
    previsto = s ** 2 / 24 * sum(c.perfil((await datos.horas(conn, BTC, HOY))[0])[0][11:14])
    for veces, grupo, calla in ((0.3, 0, False), (1.0, 1, False), (1.999, 1, False), (2.001, 2, True), (5.0, 3, True)):
        await minutos(conn, las_14 - timedelta(minutes=181), las_14, 1000 * math.sqrt(veces * previsto / 36))
        r = await pide(conn, monkeypatch, LAS_14)
        u = r["ultimas_horas"]
        assert u["cociente"] == pytest.approx(veces, rel=1e-6) and (u["grupo"], u["motivo"], u["velas"]) == (c.RITMOS[grupo], None, 181)
        assert (u["desde"], u["hasta"]) == ("2026-12-22T11:00:00Z", "2026-12-22T14:00:00Z")
        avisa = c.tabla()["avisa"]["movimientos"]
        assert all((x["motivo"] == c.DEPRISA) == (calla and 60 * x["h"] in avisa) for x in r["horizontes"]) and {60, 240} <= set(avisa)
        e = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=1.0, pregunta="entro")
        assert all((q["motivo"] == c.DEPRISA) == calla for q in e["edades"][0]["cuantiles"]) and e["ultimas_horas"] == u


@pytest.mark.parametrize("falta", [1, 90, 180, 181])
async def test_si_falta_una_vela_de_las_tres_horas_se_dice_y_no_hay_medido(base, monkeypatch, falta):  # noqa: F811
    """La última puede estar aún por llegar; la primera, la 181, es la de antes de empezar."""
    conn, las_14 = base.c, CERO + timedelta(hours=14)
    await con_velas(conn)
    await minutos(conn, las_14 - timedelta(minutes=181), las_14, 1.0)
    assert await conn.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=$2", BTC, las_14 - falta * MIN) == "DELETE 1"
    r = await pide(conn, monkeypatch, LAS_14)
    assert r["ultimas_horas"]["cociente"] is None and "hay 180 de las 181 velas de 1 min" in r["ultimas_horas"]["motivo"] and r["estado"] == "ok"
    assert all(x["etiqueta"] == c.SIN_CALIBRAR and x["probabilidad"] is not None for x in r["horizontes"] if x["h"] < 24)
    assert all(q["etiqueta"] == c.SIN_CALIBRAR for x in r["maximo"][:4] for q in x["cuantiles"])


async def test_velas_repetidas_o_que_llegan_en_desorden_dan_la_misma_respuesta(base, monkeypatch):  # noqa: F811
    """Una vela que llega dos veces no cuenta dos, y el orden de llegada no es el de la cuenta: cada cierre es distinto del de al lado."""
    conn, las_14 = base.c, CERO + timedelta(hours=14)
    await con_velas(conn)
    desde, campos = las_14 - timedelta(minutes=181), "ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx"
    await minutos(conn, desde, las_14, 2.0)
    await conn.execute("UPDATE ohlcv SET (high, close) = (SELECT x, x FROM (SELECT close * (1 + 0.001 * extract(minute FROM ts)) AS x) y) WHERE interval='1min' AND ts >= $1", desde)
    antes = await pide(conn, monkeypatch, LAS_14)
    assert antes["ultimas_horas"]["velas"] == 181 and antes["ultimas_horas"]["cociente"] > 0
    await conn.execute(f"CREATE TEMP TABLE otra AS SELECT {campos} FROM ohlcv WHERE interval='1min' AND ts >= $1", desde)
    await conn.execute("DELETE FROM ohlcv WHERE interval='1min' AND ts >= $1", desde)
    for _ in range(2):
        await conn.execute(f"INSERT INTO ohlcv ({campos}) SELECT * FROM otra ORDER BY extract(minute FROM ts) DESC, ts ON CONFLICT (symbol, interval, ts) DO NOTHING")
        assert await pide(conn, monkeypatch, LAS_14) == antes
    await conn.execute("DROP TABLE otra")


# ------------------------------------------------------------------------------------------------- el perfil, una vez al día
async def test_cuatro_llamadas_a_la_vez_leen_el_perfil_una_vez_y_dejan_paso(base, monkeypatch):  # noqa: F811
    """Con un pool de verdad de 4: mientras se lee el perfil, parado a propósito, hay una sola conexión ocupada y otra ruta entra."""
    conn = base.c
    await con_velas(conn)
    esquema = await conn.fetchval("SELECT current_schema()")
    pool = await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=4, max_size=4,
                                     server_settings={"timezone": "UTC", "search_path": f'"{esquema}", pg_catalog, public', "application_name": esquema})
    lee, lecturas, sigue = datos.horas, [], asyncio.Event()

    async def parada(cx, symbol, dia):
        lecturas.append(symbol)
        await sigue.wait()
        return await lee(cx, symbol, dia)
    monkeypatch.setattr(datos, "horas", parada)
    monkeypatch.setattr(ruta, "datetime", _reloj(LAS_14))
    pide_ = SimpleNamespace(query_params={"symbol": "BTC"}, app=SimpleNamespace(state=SimpleNamespace(pool=pool)))
    try:
        cuatro = [asyncio.create_task(ruta.colas(pide_, symbol="BTC")) for _ in range(4)]
        for _ in range(500):
            if lecturas and pool.get_idle_size() == 3:
                break
            await asyncio.sleep(0.01)
        assert lecturas == [BTC] and pool.get_idle_size() == 3
        sigue.set()
        r = await asyncio.wait_for(asyncio.gather(*cuatro), 30)
        assert all(x == r[0] for x in r) and r[0]["perfil"]["horas_enteras"] == 2160 and lecturas == [BTC]
        monkeypatch.setattr(ruta, "datetime", _reloj(LAS_14 + DIA))
        assert (await ruta.colas(pide_, symbol="BTC"))["estado"] == "sin dato" and lecturas == [BTC]  # sin σ no se lee
        await pronostico(conn, HOY + DIA, 0.02)
        manana = await ruta.colas(pide_, symbol="BTC")
        assert manana["perfil"]["hasta"] == "2026-12-22" and lecturas == [BTC, BTC]  # nunca el de ayer
    finally:
        pool.terminate()


# ------------------------------------------------------------------------------------------------- el tercil y desde cuándo
async def test_desde_cuando_esta_en_su_tercil(base, monkeypatch):  # noqa: F811
    conn = base.c
    lo, hi = c.tabla()["activos"]["BTC"]["terciles"]["limites"]
    medio, alto = (lo + hi) / 2, hi * 1.5
    for k, s in enumerate((medio, medio, medio, alto, medio)):
        await pronostico(conn, HOY - k * DIA, s)
    r = await pide(conn, monkeypatch, LAS_14)
    assert (r["tercil"], r["tercil_desde"], r["tercil_desde_antes"]) == ("medio", "2026-12-20", False)
    e = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=24.0, pregunta="cumple")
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
    justa = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=24.0, pregunta="cumple", contra_pct=2.0)
    assert [x["horas"] for x in justa["edades"]] == [24] and justa["aviso"] is None and justa["estado"] == "ok"
    x = justa["edades"][0]
    d = c.tabla()["activos"]["BTC"]["contra"]["cumple"]["largo"][justa["tercil"]]["24"]
    assert x["parte"]["parte"] == pytest.approx(c.parte(d["v"], d["n"], c.NIVELES_EDAD, 1.0)) and x["n"] == d["n"] > x["n_efectivo"] == d["n_efectivo"]
    assert 0 < x["p50_pct"] < x["p80_pct"] < x["p95_pct"] < x["p99_pct"] and [q["p"] for q in x["cuantiles"]] == [50, 80, 95, 99]
    entre = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=30.5, pregunta="cumple")
    assert [y["horas"] for y in entre["edades"]] == [24, 72] and "a 30,5 horas no se ha medido" in entre["aviso"] and "24 y 72" in entre["aviso"]
    assert entre["edades"][0]["p95_pct"] == x["p95_pct"] and entre["edades"][0]["parte"] is None
    # la hora de la entrada: hace 24 h son las 14Z de ayer; hace 30 h y media, las 08Z
    assert (x["entrada"], x["grupo_de_entrada"]) == ("2026-12-21T14:00:00Z", "13-15Z")
    assert {(y["entrada"], y["grupo_de_entrada"]) for y in entre["edades"]} == {("2026-12-21T08:00:00Z", "08-12Z")}
    lejos = await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=72.5, pregunta="cumple")
    assert (lejos["estado"], lejos["motivo"], lejos["edades"]) == ("sin dato", "sin dato: solo se ha medido hasta 72 horas", [])


async def test_lo_que_no_se_reconoce_es_422(base, monkeypatch):  # noqa: F811
    with pytest.raises(HTTPException) as e:
        await pide(base.c, monkeypatch, LAS_14, "excursion", lado="arriba", horas=24.0)
    assert e.value.status_code == 422 and "largo, corto" in e.value.detail


@pytest.mark.parametrize("pregunta", [None, "", "hoy"])
async def test_sin_decir_que_pregunta_no_se_elige_por_quien_pregunta(base, monkeypatch, pregunta):  # noqa: F811
    with pytest.raises(HTTPException) as e:
        await pide(base.c, monkeypatch, LAS_14, "excursion", lado="largo", horas=24.0, **({} if pregunta is None else {"pregunta": pregunta}))
    assert e.value.status_code == 422 and all(f"{k} = {que}" in e.value.detail for k, que in c.PREGUNTAS.items())


async def test_las_dos_preguntas_se_contestan_distinto(base, monkeypatch):  # noqa: F811
    conn = base.c
    await con_velas(conn, pasada=False)
    await pronostico(conn, HOY, 0.012)
    uno, dos = [await pide(conn, monkeypatch, LAS_14, "excursion", lado="largo", horas=24.0, pregunta=p, contra_pct=3.0) for p in c.PREGUNTAS]
    assert uno["tercil"] == dos["tercil"] == "tranquilo" and (uno["pregunta"], dos["pregunta"]) == ("cumple", "entro")
    assert dos["edades"][0]["p95_pct"] > uno["edades"][0]["p95_pct"] and dos["edades"][0]["entrada"] == "2026-12-22T14:00:00Z"
    for r, dice in ((uno, "que HOY cumplen 24 h"), (dos, "que se abren ahora, a 24 h vista")):
        assert dice in r["edades"][0]["texto"] and dice in r["edades"][0]["parte"]["texto"] and r["medido"].startswith("MEDIDO: ")
    una = await pide(conn, monkeypatch, LAS_14, "excursion", lado="corto", horas=1.0, pregunta="entro")
    a, perfil = c.tabla()["activos"]["BTC"], c.perfil((await datos.horas(conn, BTC, HOY))[0])
    d = a["contra"]["entro"]["corto"]["tranquilo"]["1"]
    assert una["edades"][0]["p95_pct"] == pytest.approx(1.2 * math.sqrt(perfil[0][14] / 24) * c.valor(d, c.NIVELES_EDAD, 95), rel=1e-9)

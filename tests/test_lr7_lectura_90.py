"""LR7 (LR5-N4) · la lectura de CVD de 90 sesiones cuenta una sesion a la que le falta hasta un 0,5 % de sus minutos, si
ninguno es de los 5 de mas volumen de su hora; admite 3 que no cuentan, y dice que falta y cuanto moveria el score."""

from __future__ import annotations

import json
import random
import re
from datetime import date, timedelta

import pytest
import test_l34_series as l34
import test_l35_diario_mascara as l35
from test_lr5_diario import leidas  # noqa: F401 -- fixture: una foto cualquiera

from app import ai_context, metrics
from app.config import WS_SYMBOL_MAP
from app.interpretation import cvd_swing_read
from app.metrics import session_bounds
from app.rutas import contexto

DIA, MIN = timedelta(days=1), timedelta(minutes=1)
HOY = date(2026, 12, 11)
N = 110
SIMBOLOS = list(WS_SYMBOL_MAP)[:3]
BTC = l35.SIMBOLO


def sesion(atras: int, hoy: date = HOY) -> date:
    return hoy - atras * DIA


def valores(n: int = N, hoy: date = HOY) -> list[tuple]:
    azar, precio, filas = random.Random(7), 100.0, []
    for k in reversed(range(n)):
        precio *= 1 + azar.gauss(0, 0.02)
        filas.append((sesion(k, hoy), azar.gauss(0, 1e6), azar.gauss(0, 1e7), precio))
    return filas


async def siembra(c, simbolo=BTC, hoy=HOY) -> None:
    filas = []
    for dia, spot, fut, precio in valores(hoy=hoy):
        esperados = (session_bounds(dia)[1] - session_bounds(dia)[0]) // MIN
        filas.append((dia, simbolo, spot, fut, precio, esperados))
    await c.executemany(
        """INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,price_open,price_close,
             session_expected_minutes,futures_ohlcv_minutes,spot_2v_minutes) VALUES($1,$2,$3,$4,100,$5,$6::int,$6::int,$6::int)""", filas)


async def minutos(c, dia: date, simbolo=BTC, sin_velas=()) -> None:
    """Un dia de minutos: en cada hora los de :00 a :04 son los de mas volumen. El contado mueve -300 .. +200 por minuto."""
    ini, fin = session_bounds(dia)
    n = (fin - ini) // MIN
    ts = [ini + k * MIN for k in range(n)]
    await c.executemany(
        """INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
           VALUES($1,$2,'1min',100,101,100,100,$3,0,1,0)""",
        [(t, simbolo, 1000.0 - t.minute) for t in ts if t not in sin_velas])
    await c.executemany(
        """INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,
             mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds,venue_count)
           VALUES($1,$2,'combined','1min',$3,$4,0,0,0,0,0,0,1,60,2)""",
        [(t, WS_SYMBOL_MAP[simbolo], 5000.0 - t.minute + {30: 100, 31: -150}.get(t.minute, 0),
          5000.0 - t.minute - {30: 100, 31: -150}.get(t.minute, 0)) for t in ts])


async def calla(c, dia: date, cuantos: int, desde: int = 40, feed="spot_trades", simbolo=BTC, **mas) -> None:
    """`cuantos` minutos seguidos, a partir del `desde` de la sesion (que empieza a y 30: 40 es el de :10)."""
    ini = session_bounds(dia)[0] + desde * MIN
    donde = {"market": "spot", "symbol": WS_SYMBOL_MAP[simbolo]} if feed == "spot_trades" else {"symbol": simbolo}
    await l35.hueco(c, ini, ini + cuantos * MIN, feed=feed, **(donde | mas))


async def lee(c, simbolo=BTC) -> dict:
    """La lectura por los dos sitios que la sirven: tienen que decir lo mismo."""
    estado = (await contexto.dashboard_state(l34.peticion(c), WS_SYMBOL_MAP[simbolo]))["cvd_swing"]
    sobre = await ai_context._armar_sobre(c, simbolo, profile="lite", bucket_bps=10, corte_modo="none", corte_razon="prueba")
    assert sobre["cvd_swing_90d"] == estado
    return estado


def aviso(r: dict) -> str:
    assert r["available"], r["reason"]
    return r["warning"]


def cota(r: dict) -> tuple[float, float]:
    bajo, alto = re.search(r"entre (-?[\d.]+) y (-?[\d.]+)", aviso(r)).groups()
    return float(bajo), float(alto)


@pytest.mark.parametrize("feed", ["spot_trades", "ohlcv_1min"])
@pytest.mark.parametrize("cuantos,cuenta", [(1, True), (7, True), (8, False)])
@pytest.mark.parametrize("atras", [90, 45, 0], ids=["primera", "en-medio", "ultima"])
async def test_siete_minutos_cuentan_y_ocho_no(leidas, atras, cuantos, cuenta, feed) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await minutos(c, sesion(atras))
        entera = await lee(c)
        assert entera["available"] and "Cobertura" not in aviso(entera)
        await calla(c, sesion(atras), cuantos, feed=feed)
        r = await lee(c)
        assert set(r) == (set(entera) if cuenta or atras else {"available", "reason"})  # ninguna clave nueva
        if cuenta:
            assert {k: v for k, v in r.items() if k != "warning"} == {k: v for k, v in entera.items() if k != "warning"}
            assert f"a 1 de las 91 sesiones les falta algo; la peor es la {sesion(atras)}: faltan {cuantos} de 1440 minutos" in aviso(r)
            bajo, alto = cota(r)
            assert bajo <= r["score"] <= alto
        elif atras:
            assert f"No cuentan y van sin dato 1 ({sesion(atras)})" in aviso(r) and "faltan 8 de 1440" in aviso(r)
            assert "estaría entre" not in aviso(r), "a las que cuentan no les falta nada"
        else:
            assert r["available"] is False and str(HOY) in r["reason"], "sin la de hoy no hay flujo de 3 sesiones"


@pytest.mark.parametrize("dia,esperados,caben", [(date(2026, 3, 8), 1380, 6), (date(2026, 11, 1), 1500, 7), (date(2026, 12, 1), 1440, 7)])
async def test_el_limite_va_contra_los_minutos_de_esa_sesion(leidas, dia, esperados, caben) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c, hoy=dia + 10 * DIA)
        await calla(c, dia, caben)
        r = await lee(c)
        assert f"faltan {caben} de {esperados} minutos" in aviso(r) and "No cuentan" not in aviso(r)
        await calla(c, dia, 1, desde=200)  # dos huecos en la misma sesion: se suman
        r = await lee(c)
        assert f"faltan {caben + 1} de {esperados} minutos" in aviso(r) and f"van sin dato 1 ({dia})" in aviso(r)


@pytest.mark.parametrize("minuto_de_la_hora,cuenta", [(4, False), (5, True), (59, True), (0, False)])
@pytest.mark.parametrize("feed", ["spot_trades", "ohlcv_1min"])
async def test_un_solo_minuto_de_los_5_de_mas_volumen_deja_fuera_la_sesion(leidas, feed, minuto_de_la_hora, cuenta) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        desde = 30 + minuto_de_la_hora  # la sesion empieza a y 30
        callado = session_bounds(sesion(30))[0] + desde * MIN
        await calla(c, sesion(30), 1, desde=desde, feed=feed)
        assert "No cuentan" not in aviso(await lee(c)), "sin los minutos no se sabe cual era: decide la cuenta"
        await minutos(c, sesion(30), sin_velas={callado} if feed == "ohlcv_1min" else ())
        r = await lee(c)
        assert ("No cuentan" not in aviso(r)) is cuenta and "faltan 1 de 1440" in aviso(r)
        # callados los dos a la vez, de ese minuto no se sabe el volumen
        await calla(c, sesion(30), 1, desde=desde, feed="ohlcv_1min" if feed == "spot_trades" else "spot_trades")
        assert "No cuentan" not in aviso(await lee(c))


@pytest.mark.parametrize("fuera,sale", [([10, 40, 90], True), ([10, 40, 70, 90], False), ([10, 40, 70, 91], True), ([3, 40], False), ([4, 40], True)])
async def test_tres_que_no_cuentan_si_y_cuatro_no(leidas, fuera, sale) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        for k in fuera:
            await calla(c, sesion(k), 600)
        r = await lee(c)
        assert r["available"] is sale
        dentro = [k for k in fuera if k <= 90]
        if sale:
            assert f"van sin dato {len(dentro)} ({', '.join(str(sesion(k)) for k in sorted(dentro, reverse=True))})" in aviso(r)
            # null y no 0: la misma lectura que con la cifra borrada, y no la de una sesion con flujo 0
            await c.execute("DELETE FROM data_gap")
            await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=NULL WHERE session_date=ANY($1)", [sesion(k) for k in fuera])
            borrada = await lee(c)
            assert borrada["evidence"] == r["evidence"] and borrada["score"] == r["score"]
        else:
            assert r["reason"].startswith("La ventana contiene datos incompletos: falta el CVD spot de")


def test_la_ventana_de_una_sesion_que_no_cuenta_sale_de_los_percentiles() -> None:
    """Contra una cuenta aparte: ni suma 0 ni engorda el divisor."""
    filas = valores()
    filas[-40] = (filas[-40][0], None, None, None)
    r = cvd_swing_read([dict(zip(("session_date", "cvd_spot_usd", "cvd_fut_usd", "price_close"), f, strict=True)) for f in filas])
    base = filas[-91:-1]
    for clave, k in (("cvd_spot_percentile_90s", 1), ("cvd_futures_percentile_90s", 2)):
        sumas = [sum(f[k] for f in base[i : i + 3]) for i in range(88) if all(f[k] is not None for f in base[i : i + 3])]
        assert len(sumas) == 85
        assert r["evidence"][clave] == round(sum(s <= sum(f[k] for f in filas[-3:]) for s in sumas) / 85 * 100, 1)


async def test_lo_que_dice_la_cuenta_guardada_aunque_nadie_lo_declare(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        for faltan, texto in ((7, "faltan 7 de 1440"), (8, "van sin dato 1")):
            await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=1440-$2::int WHERE session_date=$1", sesion(20), faltan)
            assert texto in aviso(await lee(c))
        # la cuenta no dice cuales: 5 velas y 5 de contado pueden ser los mismos cinco minutos, y no suman diez
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=1435, futures_ohlcv_minutes=1435 WHERE session_date=$1", sesion(20))
        assert "faltan 5 de 1440" in aviso(await lee(c))
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=NULL, futures_ohlcv_minutes=NULL")  # legado: sin cuenta
        assert "Cobertura" not in aviso(await lee(c))


async def test_la_cota_es_la_del_minuto_mas_extremo_de_su_dia(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await calla(c, sesion(1), 5)
        assert "ya no se guardan" in aviso(await lee(c)), "purgados los minutos, la cota es sin dato y no 0"
        await minutos(c, sesion(1))
        filas = [dict(f) for f in await c.fetch("SELECT * FROM daily_session_agg ORDER BY session_date")]
        await metrics.enmascara_para_leer(c, BTC, filas, lectura_90=True)
        suya = filas[-2]["cobertura_90"]
        spot = suya["valores"]["cvd_spot_usd"]
        assert suya["cota"] == {"cvd_spot_usd": (spot - 5 * 300.0, spot + 5 * 200.0)}
        # las velas del final mueven el cierre; las de en medio, no
        await calla(c, sesion(1), 2, desde=1438, feed="ohlcv_1min")
        filas = [dict(f) for f in await c.fetch("SELECT * FROM daily_session_agg ORDER BY session_date")]
        await metrics.enmascara_para_leer(c, BTC, filas, lectura_90=True)
        suya = filas[-2]["cobertura_90"]
        assert suya["cota"]["price_close"] == pytest.approx((suya["valores"]["price_close"] / 1.01**2, suya["valores"]["price_close"] * 1.01**2))


async def test_la_cota_llega_hasta_la_primera_de_las_91_y_no_mas_atras(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        for atras in (90, 91):
            await minutos(c, sesion(atras))
            await calla(c, sesion(atras), 5)
        filas = [dict(f) for f in await c.fetch("SELECT * FROM daily_session_agg ORDER BY session_date")]
        await metrics.enmascara_para_leer(c, BTC, filas, lectura_90=True)
        assert list(filas[-91]["cobertura_90"]["cota"]) == ["cvd_spot_usd"] and filas[-92]["cobertura_90"]["cota"] == {}


def test_dentro_de_la_cota_cabe_cualquier_mezcla() -> None:
    """La cota se prueba contra la lectura rehecha con cada sesion movida a un sitio cualquiera de su intervalo."""
    azar, vistos = random.Random(90), set()
    for _ in range(60):
        filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
        for k in azar.sample(range(20, N), azar.randrange(1, 12)):
            s, p = filas[k]["cvd_spot_usd"], filas[k]["price_close"]
            filas[k]["cobertura_90"] = {
                "faltan": 3, "esperados": 1440, "cuenta": True, "calla": [], "caben": 7,
                "valores": {"cvd_spot_usd": s, "price_close": p},
                "cota": {"cvd_spot_usd": (s - azar.random() * 6e5, s + azar.random() * 6e5), "price_close": (p * 0.99, p * 1.012)}}
        r = cvd_swing_read(filas)
        bajo, alto = cota(r)
        vistos.add(alto - bajo > 0)
        for modo in ("abajo", "arriba", "azar", "azar", "azar"):
            movidas = []
            for f in filas:
                f = dict(f)
                if m := f.pop("cobertura_90", None):
                    for clave, (a, b) in m["cota"].items():
                        f[clave] = {"abajo": a, "arriba": b}.get(modo, azar.uniform(a, b))
                movidas.append(f)
            assert bajo - 0.05 <= cvd_swing_read(movidas)["score"] <= alto + 0.05
    assert True in vistos


@pytest.mark.parametrize("simbolo", SIMBOLOS)
async def test_cada_moneda_lee_lo_suyo(leidas, simbolo) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c, simbolo)
        antes = json.dumps(await lee(c, simbolo))
        for otro in SIMBOLOS:
            if otro != simbolo:
                await calla(c, sesion(5), 3, simbolo=otro)
        assert json.dumps(await lee(c, simbolo)) == antes
        await calla(c, sesion(5), 3, simbolo=simbolo)
        assert "faltan 3 de 1440" in aviso(await lee(c, simbolo))


async def test_en_desorden_repetido_a_medias_y_cerrado(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        antes = json.dumps(await lee(c))
        ini = session_bounds(sesion(9))[0] + 100 * MIN
        spot = {"feed": "spot_trades", "market": "spot", "symbol": "BTC"}
        await l35.hueco(c, ini + 10 * MIN, ini + 11 * MIN, **spot)
        await l35.hueco(c, ini + MIN / 2, ini + MIN, exchange="bybit", **spot)  # medio minuto es un minuto que falta
        await l35.hueco(c, ini, ini + MIN, exchange="binance", **spot)  # el mismo minuto en la otra bolsa no son dos
        assert "faltan 2 de 1440" in aviso(await lee(c))
        # siete minutos y medio tocan ocho: la sesion no cuenta
        await l35.hueco(c, session_bounds(sesion(8))[0] + 100 * MIN, session_bounds(sesion(8))[0] + 107.5 * MIN, **spot)
        assert "faltan 8 de 1440" in aviso(await lee(c))
        await c.execute("DELETE FROM data_gap WHERE end_ts - start_ts > interval '7 minutes'")
        await l35.hueco(c, ini + 20 * MIN, ini + 60 * MIN, feed="futures_trades")  # la lectura no lo usa
        await l35.hueco(c, ini + 20 * MIN, ini + 60 * MIN, feed="liquidations")
        assert "faltan 2 de 1440" in aviso(await lee(c))
        await c.execute("UPDATE data_gap SET status='recovered', resolved_at=now(), recovered_at=now()")
        assert json.dumps(await lee(c)) == antes, "relleno el minuto, byte a byte la de antes"


async def test_el_hueco_a_caballo_se_reparte_entre_sus_dos_sesiones(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        corte = session_bounds(sesion(12))[1]
        await l35.hueco(c, corte - 7 * MIN, corte + 6 * MIN, feed="spot_trades", market="spot", symbol="BTC")
        r = await lee(c)
        assert f"a 2 de las 91 sesiones les falta algo; la peor es la {sesion(12)}: faltan 7" in aviso(r)
        assert "No cuentan" not in aviso(r)


def test_el_limite_esta_escrito_una_vez() -> None:
    assert [metrics.minutos_que_pueden_faltar(n) for n in (1380, 1399, 1400, 1440, 1500, 1599, 1600)] == [6, 6, 7, 7, 7, 7, 8]

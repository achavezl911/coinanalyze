"""LR7 (LR5-N4) · la lectura de CVD de 90 sesiones cuenta una sesion a la que le falta hasta un 1 % de sus minutos; admite 3
que no cuentan, y dice que falta y cuanto moveria el score. Un minuto fuerte que falta ensancha el margen (LR7-S)."""

from __future__ import annotations

import inspect
import json
import math
import random
import re
import statistics
from datetime import date, timedelta

import pytest
import test_l34_series as l34
import test_l35_diario_mascara as l35
from slc_base import de_la_definicion_de_hoy
from test_lr5_diario import leidas  # noqa: F401 -- fixture: una foto cualquiera

from app import ai_context, interpretation, metrics
from app.config import WS_SYMBOL_MAP
from app.interpretation import cvd_sesiones_de_la_cota, cvd_swing_read
from app.metrics import session_bounds
from app.rutas import contexto, estructura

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
    await de_la_definicion_de_hoy(c)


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


def miles(n: int) -> str:
    return f"{n // 1000}.{n % 1000:03d}"


def cota(r: dict) -> tuple[float, float]:
    bajo, alto = re.search(r"entre (-?[\d.]+) y (-?[\d.]+)", aviso(r)).groups()
    return float(bajo), float(alto)


@pytest.mark.parametrize("feed", ["spot_trades", "ohlcv_1min"])
@pytest.mark.parametrize("cuantos,cuenta", [(1, True), (13, True), (14, True), (15, False)])
@pytest.mark.parametrize("atras", [90, 45, 0], ids=["primera", "en-medio", "ultima"])
async def test_catorce_minutos_cuentan_y_quince_no(leidas, atras, cuantos, cuenta, feed) -> None:  # noqa: F811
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
            assert f"a 1 de las 91 sesiones les falta algo; la peor es la {sesion(atras)}: faltan {cuantos} de 1.440 minutos" in aviso(r)
            bajo, alto = cota(r)
            assert bajo <= r["score"] <= alto
        elif atras:
            assert f"No cuentan y van sin dato 1 ({sesion(atras)})" in aviso(r) and "faltan 15 de 1.440" in aviso(r)
            assert "el score entre" not in aviso(r), "a las que cuentan no les falta nada"
        else:
            assert r["available"] is False and str(HOY) in r["reason"], "sin la de hoy no hay flujo de 3 sesiones"


@pytest.mark.parametrize("dia,esperados,caben", [(date(2026, 3, 8), 1380, 13), (date(2026, 11, 1), 1500, 15), (date(2026, 12, 1), 1440, 14)])
async def test_el_limite_va_contra_los_minutos_de_esa_sesion(leidas, dia, esperados, caben) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c, hoy=dia + 10 * DIA)
        await calla(c, dia, caben)
        r = await lee(c)
        assert f"faltan {caben} de {miles(esperados)} minutos" in aviso(r) and "No cuentan" not in aviso(r)
        await calla(c, dia, 1, desde=200)  # dos huecos en la misma sesion: se suman
        r = await lee(c)
        assert f"faltan {caben + 1} de {miles(esperados)} minutos" in aviso(r) and f"van sin dato 1 ({dia})" in aviso(r)


FUERTE = "En las que cuentan falta 1 minuto, de 1 sesión, y estuvo entre los 5 de más volumen de su hora."


def espera_margen(mueven: list[float], volumenes: list[float], faltan: list[float]) -> float:
    """La cuenta del margen aparte: lo que movio cada minuto que queda, el volumen de esos en la otra pata y el de los que faltan."""
    tipico, medio = statistics.fmean(x * x for x in mueven), statistics.fmean(volumenes)
    fuerte = statistics.fmean(v * v for v in volumenes)
    return 2 * math.sqrt(sum(tipico * max(v * v / fuerte, v / medio) for v in faltan))


@pytest.mark.parametrize("minuto_de_la_hora,fuerte", [(4, True), (5, False), (59, False), (0, True)])
@pytest.mark.parametrize("feed", ["spot_trades", "ohlcv_1min"])
async def test_un_minuto_de_los_5_de_mas_volumen_ya_no_deja_fuera_la_sesion_y_se_dice(leidas, feed, minuto_de_la_hora, fuerte) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        desde = 30 + minuto_de_la_hora  # la sesion empieza a y 30
        callado = session_bounds(sesion(30))[0] + desde * MIN
        await calla(c, sesion(30), 1, desde=desde, feed=feed)
        assert "entre los 5" not in aviso(await lee(c)), "sin los minutos no se sabe cual era"
        await minutos(c, sesion(30), sin_velas={callado} if feed == "ohlcv_1min" else ())
        metrics._BUSCADO.clear()  # los minutos han aparecido sin que cambie ni el hueco ni la fila: aqui no se mira la memoria
        r = await lee(c)
        assert "No cuentan" not in aviso(r) and "faltan 1 de 1.440" in aviso(r)
        assert (FUERTE in aviso(r)) is fuerte and ("más volumen de su hora" in aviso(r)) is fuerte
        # callados los dos a la vez, de ese minuto no se sabe el puesto
        await calla(c, sesion(30), 1, desde=desde, feed="ohlcv_1min" if feed == "spot_trades" else "spot_trades")
        assert "No cuentan" not in aviso(await lee(c)) and "entre los 5" not in aviso(await lee(c))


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
            assert r["reason"].split(" Vuelve con")[0] == ("La ventana contiene datos incompletos: "
                f"a {len(dentro)} sesiones les faltan minutos (la peor, 600 de 1.440, el {sesion(min(dentro))}).")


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
        for faltan, texto in ((14, "faltan 14 de 1.440"), (15, "van sin dato 1")):
            await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=1440-$2::int WHERE session_date=$1", sesion(20), faltan)
            assert texto in aviso(await lee(c))
        # la cuenta no dice cuales: 5 velas y 5 de contado pueden ser los mismos cinco minutos, y no suman diez
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=1435, futures_ohlcv_minutes=1435 WHERE session_date=$1", sesion(20))
        assert "faltan 5 de 1.440" in aviso(await lee(c))
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=NULL, futures_ohlcv_minutes=NULL")  # legado: sin cuenta
        assert "Cobertura" not in aviso(await lee(c))


async def con_cobertura(c, simbolo=BTC) -> list[dict]:
    filas = [dict(f) for f in await c.fetch("SELECT * FROM daily_session_agg WHERE symbol=$1 ORDER BY session_date", simbolo)]
    await metrics.enmascara_para_leer(c, simbolo, filas, lectura_90=cvd_sesiones_de_la_cota)
    return filas


async def su_margen(c, atras: int, simbolo=BTC) -> dict:
    return (await con_cobertura(c, simbolo))[-1 - atras]["cobertura_90"]["margen"]


async def test_el_margen_es_dos_desviaciones_con_el_volumen_de_cada_uno(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await calla(c, sesion(1), 5)
        assert "ya no se guardan" in aviso(await lee(c)), "purgados los minutos, el margen es sin dato y no 0"
        await minutos(c, sesion(1))
        # los minutos de la sesion van de y 30 a y 29; callados estan los de :10 a :14
        reloj = [(30 + k) % 60 for k in range(1440)]
        dentro = [m for k, m in enumerate(reloj) if not 40 <= k < 45]
        neto, velas = {30: 200, 31: -300}, {m: 100 * (1000.0 - m) for m in range(60)}
        # la tabla si tiene los callados: lo que movieron sale de los 1440, y el volumen medio, de los que no se callan
        spot = {"cvd_spot_usd": pytest.approx(espera_margen(
            [neto.get(m, 0) for m in reloj], [velas[m] for m in dentro], [velas[m] for m in range(10, 15)]))}
        assert await su_margen(c, 1) == spot
        # las velas del final mueven el cierre; las de en medio, no
        await c.execute("UPDATE ohlcv SET close=100.5, volume=volume/1.005 WHERE extract(minute FROM ts)=30")
        await calla(c, sesion(1), 2, desde=600, feed="ohlcv_1min")
        assert set(await su_margen(c, 1)) == {"cvd_spot_usd"}
        await calla(c, sesion(1), 2, desde=1438, feed="ohlcv_1min")
        contado = {m: 2 * (5000.0 - m) for m in range(60)}
        con_velas = [m for k, m in enumerate(reloj) if k not in (600, 601, 1438, 1439)]
        margen = await su_margen(c, 1)
        assert margen["price_close"] == pytest.approx(espera_margen(
            [0.005 if m == 30 else 0.0 for m in reloj], [contado[m] for m in con_velas], [contado[28], contado[29]]), rel=2e-3)


def test_un_minuto_fuerte_mueve_en_proporcion_y_uno_flojo_con_su_raiz() -> None:
    mueve = metrics.lo_que_mueven
    # movido2 = 4 (dos dolares por minuto), volumen medio 10, media de cuadrados 400 (20 de raiz): se cruzan en 40
    assert mueve([40.0], 4.0, 10.0, 400.0) == pytest.approx(4.0)
    assert mueve([80.0], 4.0, 10.0, 400.0) == pytest.approx(8.0)  # el doble de volumen, el doble
    assert mueve([10.0], 4.0, 10.0, 400.0) == pytest.approx(2.0)  # un cuarto de volumen, la mitad
    assert mueve([39.0], 4.0, 10.0, 400.0) == pytest.approx(2 * math.sqrt(3.9))
    assert mueve([41.0], 4.0, 10.0, 400.0) == pytest.approx(4.1)
    assert mueve([40.0] * 4, 4.0, 10.0, 400.0) == pytest.approx(8.0) and mueve([0.0], 4.0, 10.0, 400.0) == 0
    assert mueve([10.0] * 9, 4.0, 10.0, 100.0) == pytest.approx(6.0)  # con todos iguales, la raiz de los que faltan


@pytest.mark.parametrize("atras_del_pico,cuenta", [(0, True), (1, True), (19, True), (20, False)])
async def test_si_falta_en_las_dos_patas_pesa_como_el_mas_fuerte_de_esa_hora_en_20_sesiones(leidas, atras_del_pico, cuenta) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        for k in (30, *([30 + atras_del_pico] if atras_del_pico else [])):
            await minutos(c, sesion(k))
        for tabla in ("spot_trades_agg", "ohlcv"):
            await quita_minuto(c, sesion(30), 700, tabla)  # a y 10
        async def flojo_y_pico():
            await c.execute("UPDATE ohlcv SET volume=1e6 WHERE ts=$1", session_bounds(sesion(30 + atras_del_pico))[0] + 715 * MIN)
        reloj = [(30 + k) % 60 for k in range(1440) if k != 700]
        neto, velas = [{30: 200, 31: -300}.get(m, 0) for m in reloj], [100 * (1000.0 - m) for m in reloj]
        assert (await su_margen(c, 30))["cvd_spot_usd"] == pytest.approx(espera_margen(neto, velas, [100_000.0]))
        await flojo_y_pico()
        metrics._BUSCADO.clear()
        if atras_del_pico == 0:
            velas[715 - 1] = 1e8
        assert (await su_margen(c, 30))["cvd_spot_usd"] == pytest.approx(espera_margen(neto, velas, [1e8 if cuenta else 1e5]))
        assert "No cuentan" not in aviso(await lee(c)) and "entre los 5" not in aviso(await lee(c))


async def test_el_que_solo_dice_la_cuenta_pesa_como_el_mas_fuerte_del_dia(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await minutos(c, sesion(30))
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=1438 WHERE session_date=$1", sesion(30))
        reloj = [(30 + k) % 60 for k in range(1440)]
        assert (await su_margen(c, 30))["cvd_spot_usd"] == pytest.approx(espera_margen(
            [{30: 200, 31: -300}.get(m, 0) for m in reloj], [100 * (1000.0 - m) for m in reloj], [100_000.0] * 2))


async def test_el_margen_se_mide_solo_si_la_lectura_sale_y_solo_en_sus_91(leidas, monkeypatch) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        for atras in (91, 90, 40):
            await minutos(c, sesion(atras))
            await calla(c, sesion(atras), 5)
        filas = await con_cobertura(c)
        assert [list(filas[-1 - k]["cobertura_90"]["margen"]) for k in (91, 90, 40)] == [[], ["cvd_spot_usd"], ["cvd_spot_usd"]]
        await calla(c, sesion(2), 15)  # una de las 4 de hoy no cuenta: no hay lectura
        assert (await lee(c))["available"] is False
        assert [f["cobertura_90"]["margen"] for f in await con_cobertura(c) if "cobertura_90" in f] == [{}] * 4


def test_la_fecha_sin_fila_se_nombra_tambien_si_es_la_primera_de_las_91() -> None:
    filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
    quedan = [f for f in filas if f["session_date"] not in {sesion(k) for k in (90, 60, 40, 20)}]
    r = cvd_swing_read(quedan)
    assert r["reason"].split(" Vuelve con")[0] == ("La ventana contiene datos incompletos: falta la fila de 4 sesiones, "
                           f"desde la {sesion(90)} hasta la {sesion(20)}.")


def test_en_el_borde_lo_dice() -> None:
    """Sin mover ninguna cifra: solo crece el margen de la sesion de hoy, y con el lo que cabe."""
    filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
    leidas_ = {}
    for margen in (1e2, 3e6):
        filas[-1]["cobertura_90"] = {"faltan": 3, "esperados": 1440, "cuenta": True, "calla": [], "caben": 14, "fuertes": None, "valores": {},
                                     "margen": {"cvd_spot_usd": margen}}
        leidas_[margen] = r = cvd_swing_read(filas)
        bajo, alto = cota(r)
        lados = [x for x, dentro in (("SHORT", bajo <= -30), ("ESPERAR", bajo < 30 and alto > -30), ("LONG", alto >= 30)) if dentro]
        assert bajo <= r["score"] <= alto and r["signal"] in lados
        assert aviso(r).endswith(f"{bajo:.1f} y {alto:.1f} (la misma señal)." if len(lados) == 1
                                 else f"{bajo:.1f} y {alto:.1f}: la lectura está en el borde, caben {' y '.join(lados)}.")
    assert "en el borde" not in aviso(leidas_[1e2]) and "en el borde" in aviso(leidas_[3e6])
    assert leidas_[1e2]["score"] == leidas_[3e6]["score"]


@pytest.mark.parametrize("atras", [2, 3, 40, 60], ids=["de-hoy", "la-anterior", "de-la-base", "otra-de-la-base"])
def test_que_ventanas_mueve_el_margen_de_una_sesion(atras) -> None:
    """Contra una cuenta aparte: mueve la distancia entre la ventana de hoy y las de la base que no comparten esa sesion."""
    filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
    margen, sitio = 1.5e6, 90 - atras
    filas[-1 - atras]["cobertura_90"] = {"faltan": 3, "esperados": 1440, "cuenta": True, "calla": [], "caben": 14, "fuertes": None, "valores": {},
                                         "margen": {"cvd_spot_usd": margen}}
    r, spot = cvd_swing_read(filas), [f["cvd_spot_usd"] for f in filas[-91:]]
    hoy, precio = sum(spot[-3:]), r["evidence"]["price_percentile_90s"]
    holgura = [margen if (sitio in range(i, i + 3)) != (sitio >= 88) else 0.0 for i in range(88)]
    bajo, alto = (sum(sum(spot[i : i + 3]) + signo * holgura[i] <= hoy for i in range(88)) / 88 * 100 - precio for signo in (1, -1))
    assert cota(r) == (pytest.approx(bajo, abs=0.11), pytest.approx(alto, abs=0.11))
    assert alto - bajo > 1, "si no mueve ninguna, la prueba no mira nada"


@pytest.mark.parametrize("clave", ["cvd_spot_usd", "price_close"])
def test_el_margen_contiene_nueve_de_cada_diez_sorteos(clave) -> None:
    """200 sorteos con semilla: los minutos que faltan, puestos con otros del mismo dia. Y el margen no es el doble de ancho."""
    azar, dentro, total, anchos = random.Random(20261223), 0, 0, []
    for vuelta in range(6):
        filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
        del filas[-1 - vuelta :]
        faltan = {k: azar.randrange(8, 15) for k in azar.sample(range(len(filas) - 91, len(filas)), 48)}
        minuto = {k: [azar.gauss(0, 1e6 / 1440**0.5 if clave == "cvd_spot_usd" else 5e-4) for _ in range(1440)] for k in faltan}
        for k, n in faltan.items():
            filas[k]["cobertura_90"] = {"faltan": n, "esperados": 1440, "cuenta": True, "calla": [], "caben": 14, "fuertes": None, "valores": {},
                                        "margen": {clave: 2 * statistics.stdev(minuto[k]) * n**0.5}}
        bajo, alto = cota(cvd_swing_read(filas))
        sorteos = []
        for _ in range(200):
            otras = [{x: v for x, v in f.items() if x != "cobertura_90"} for f in filas]
            for k, n in faltan.items():
                mueve = sum(azar.choices(minuto[k], k=n))
                otras[k][clave] = otras[k][clave] + mueve if clave == "cvd_spot_usd" else otras[k][clave] * (1 + mueve)
            obs = interpretation._cvd_observation(otras, len(otras) - 1, list(range(1, len(otras) + 1)), [True] * len(otras))
            sorteos.append(obs["score"])
        dentro += sum(bajo - 0.05 <= s <= alto + 0.05 for s in sorteos)
        total += 200
        sorteos.sort()
        anchos.append((alto - bajo, sorteos[194] - sorteos[5]))
    assert dentro / total >= 0.9
    assert 0 < sum(a for a, _ in anchos) <= 2 * sum(b for _, b in anchos)


@pytest.mark.parametrize("con", ["su-volumen", "el-minuto-medio"])
def test_el_margen_contiene_los_sorteos_si_falta_el_minuto_mas_fuerte_del_dia(con) -> None:
    """Minutos con volumen de cola larga, como los de verdad. Con el minuto medio en vez del suyo se quedaria corto."""
    azar, dentro, total = random.Random(20261223), 0, 0
    for vuelta in range(6):
        filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
        del filas[-1 - vuelta :]
        for k in azar.sample(range(len(filas) - 91, len(filas)), 48):
            volumen = [math.exp(azar.gauss(9, 1.2)) for _ in range(1440)]
            fuerte = max(volumen)
            volumen.remove(fuerte)
            usd = fuerte if con == "su-volumen" else statistics.fmean(volumen)
            movido2 = statistics.fmean((0.3 * v) ** 2 for v in volumen)
            filas[k]["cobertura_90"] = {
                "faltan": 1, "esperados": 1440, "cuenta": True, "calla": [], "caben": 14, "valores": {}, "fuertes": 1, "fuerte": fuerte,
                "margen": {"cvd_spot_usd": 2 * metrics.lo_que_mueven(
                    [usd], movido2, statistics.fmean(volumen), statistics.fmean(v * v for v in volumen))}}
        r = cvd_swing_read(filas)
        assert "faltan 48 minutos, de 48 sesiones, y 48 de ellos estuvieron entre los 5" in aviso(r)
        bajo, alto = cota(r)
        for _ in range(200):
            otras = [{**f, "cvd_spot_usd": f["cvd_spot_usd"] + azar.gauss(0, 0.3) * f.get("cobertura_90", {"fuerte": 0})["fuerte"]} for f in filas]
            obs = interpretation._cvd_observation(otras, len(otras) - 1, list(range(1, len(otras) + 1)), [True] * len(otras))
            dentro += bajo - 0.05 <= obs["score"] <= alto + 0.05
            total += 1
    assert (dentro / total >= 0.9) is (con == "su-volumen"), dentro / total


@pytest.mark.parametrize("faltan,fuertes,dicho", [
    ([1], [1], "falta 1 minuto, de 1 sesión, y estuvo"), ([2], [1], "faltan 2 minutos, de 1 sesión, y uno de ellos estuvo"),
    ([2, 1], [None, 1], "faltan 3 minutos, de 2 sesiones, y uno de ellos estuvo"),
    ([12, 9], [2, 1], "faltan 21 minutos, de 2 sesiones, y 3 de ellos estuvieron"), ([5, 9], [0, None], None)])
def test_la_frase_del_minuto_fuerte_solo_cuando_pasa(faltan, fuertes, dicho) -> None:
    filas = [{"session_date": d, "cvd_spot_usd": s, "cvd_fut_usd": f, "price_close": p} for d, s, f, p in valores()]
    for k, (n, m) in enumerate(zip(faltan, fuertes, strict=True)):
        filas[-10 - k]["cobertura_90"] = {"faltan": n, "esperados": 1440, "cuenta": True, "calla": [], "caben": 14, "valores": {},
                                          "fuertes": m, "margen": {"cvd_spot_usd": 1.0}}
    # la que no cuenta no entra en la suma: sus minutos ya estan dichos aparte
    filas[-30]["cobertura_90"] = {"faltan": 600, "esperados": 1440, "cuenta": False, "calla": ["cvd_spot_usd"], "caben": 14,
                                  "valores": {}, "fuertes": None, "margen": {}}
    texto = aviso(cvd_swing_read(filas))
    assert ("más volumen de su hora" in texto) is (dicho is not None)
    assert dicho is None or f" En las que cuentan {dicho} entre los 5 de más volumen de su hora. Con el volumen" in texto


# De aqui abajo, LR7-R: las nueve sesiones que faltaban en produccion el 2026-12-22 (AUD-LR7), minutos de contado.
NUEVE = {date(2026, 10, 5): 8, date(2026, 10, 15): 9, date(2026, 10, 22): 10, date(2026, 10, 27): 33, date(2026, 11, 17): 526,
         date(2026, 11, 24): 9, date(2026, 11, 25): 12, date(2026, 12, 1): 12, date(2026, 12, 22): 130}
ULTIMA_REAL = date(2026, 12, 22)


async def como_en_produccion(c, simbolo=BTC, hoy=ULTIMA_REAL) -> None:
    """Las nueve, con sus minutos: solo dos con hueco declarado, y la del 12-22 sin CVD spot en la tabla."""
    await siembra(c, simbolo, hoy=hoy)
    for dia, faltan in NUEVE.items():
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=spot_2v_minutes-$2::int WHERE session_date=$1 AND symbol=$3",
                        dia, faltan, simbolo)
    await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=NULL WHERE session_date=$1 AND symbol=$2", ULTIMA_REAL, simbolo)
    for dia in (date(2026, 10, 27), date(2026, 11, 17)):
        await calla(c, dia, NUEVE[dia], simbolo=simbolo)


FALTA_HOY = ("falta el CVD spot de la sesión 2026-12-22; a 2 sesiones les faltan minutos (la peor, 526 de 1.440, el 2026-11-17)")


@pytest.mark.parametrize("simbolo", SIMBOLOS)
async def test_las_nueve_de_produccion_dicen_el_motivo_de_verdad(leidas, simbolo) -> None:  # noqa: F811
    async with l35.base() as c:
        await como_en_produccion(c, simbolo)
        assert await lee(c, simbolo) == {"available": False, "reason": f"La ventana contiene datos incompletos: {FALTA_HOY}."
                                         " Vuelve con la sesión 2026-12-26 si las que faltan por llegar vienen enteras."}
        fuera = [f["session_date"] for f in (await con_cobertura(c, simbolo))[-91:]
                 if not f.get("cobertura_90", {"cuenta": True})["cuenta"] or f["cvd_spot_usd"] is None]
        assert fuera == [date(2026, 10, 27), date(2026, 11, 17), date(2026, 12, 22)]


async def test_en_que_fecha_vuelve_a_hablar_sin_huecos_nuevos(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        habla = []
        for dia in (ULTIMA_REAL + k * DIA for k in range(6)):
            await c.execute("DELETE FROM daily_session_agg")
            await c.execute("DELETE FROM data_gap")
            await como_en_produccion(c, hoy=dia)
            habla.append((str(dia), (await lee(c))["available"]))
        assert habla == [("2026-12-22", False), ("2026-12-23", False), ("2026-12-24", False), ("2026-12-25", False),
                         ("2026-12-26", True), ("2026-12-27", True)]
        assert ("a 9 de las 91 sesiones les falta algo; la peor es la 2026-11-17: faltan 526 de 1.440 minutos (caben 14)."
                " No cuentan y van sin dato 3 (2026-10-27, 2026-11-17, 2026-12-22): " + FALTA_HOY + ".") in aviso(await lee(c))


async def quita_minuto(c, dia: date, k: int, tabla="spot_trades_agg") -> None:
    """Borra el minuto `k` de la sesion, y la cuenta guardada lo refleja: es lo que hace un corte que nadie declara."""
    cuenta = "spot_2v_minutes" if tabla == "spot_trades_agg" else "futures_ohlcv_minutes"
    assert await c.execute(f"DELETE FROM {tabla} WHERE ts=$1", session_bounds(dia)[0] + k * MIN) == "DELETE 1"
    await c.execute(f"UPDATE daily_session_agg SET {cuenta}={cuenta}-1 WHERE session_date=$1", dia)


@pytest.mark.parametrize("tabla", ["spot_trades_agg", "ohlcv"])
@pytest.mark.parametrize("minuto_de_la_hora,fuerte", [(4, True), (5, False), (0, True), (59, False)])
async def test_el_minuto_fuerte_que_nadie_declaro_tampoco_deja_fuera(leidas, tabla, minuto_de_la_hora, fuerte) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await minutos(c, sesion(30))
        await quita_minuto(c, sesion(30), 30 + minuto_de_la_hora, tabla)
        r = await lee(c)
        assert "No cuentan" not in aviso(r) and "faltan 1 de 1.440" in aviso(r) and (FUERTE in aviso(r)) is fuerte
        daily = await estructura.daily(l34.peticion(c), "BTC", days=91)
        assert "no cuentan todas" not in daily["coverage_note"]
        # sin la otra pata de ese minuto no se sabe su puesto
        await quita_minuto(c, sesion(30), 30 + minuto_de_la_hora, "ohlcv" if tabla == "spot_trades_agg" else "spot_trades_agg")
        assert "entre los 5" not in aviso(await lee(c)) and "faltan 1 de 1.440" in aviso(await lee(c))


async def test_el_minuto_que_falta_no_entra_en_la_media_con_la_que_se_compara(leidas) -> None:  # noqa: F811
    """Con el dentro, un minuto muy fuerte se mediria en parte contra si mismo, y el margen saldria corto."""
    async with l35.base() as c:
        await siembra(c)
        await minutos(c, sesion(30))
        await quita_minuto(c, sesion(30), 700)  # a y 10
        await c.execute("UPDATE ohlcv SET volume=1e6 WHERE ts=$1", session_bounds(sesion(30))[0] + 700 * MIN)
        reloj = [(30 + k) % 60 for k in range(1440) if k != 700]
        assert (await su_margen(c, 30))["cvd_spot_usd"] == pytest.approx(espera_margen(
            [{30: 200, 31: -300}.get(m, 0) for m in reloj], [100 * (1000.0 - m) for m in reloj], [1e8]))


@pytest.mark.parametrize("desde,mueve", [(1437, True), (1436, False), (600, False)], ids=["las-ultimas", "queda-la-ultima", "en-medio"])
async def test_las_ultimas_velas_que_no_estan_mueven_el_cierre_aunque_nadie_diga_cuales_faltan(leidas, desde, mueve) -> None:  # noqa: F811
    """A la tabla le faltan 3 y la cuenta dice 2: no se sabe cuales eran. Si la que queda no es la del cierre, el cierre se mueve."""
    async with l35.base() as c:
        await siembra(c)
        await minutos(c, sesion(30))
        await c.execute("UPDATE ohlcv SET close=100.5 WHERE extract(minute FROM ts)=30")
        ini = session_bounds(sesion(30))[0]
        assert await c.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", ini + desde * MIN, ini + (desde + 3) * MIN) == "DELETE 3"
        await c.execute("UPDATE daily_session_agg SET futures_ohlcv_minutes=1438 WHERE session_date=$1", sesion(30))
        suya = (await con_cobertura(c))[-31]["cobertura_90"]
        assert suya["faltan"] == 2 and not suya["donde"]["ohlcv_1min"], "no se sabe cuales faltaban"
        reloj = [(30 + k) % 60 for k in range(1440)]
        # sin sitio, cada una pesa como el minuto de contado mas fuerte del dia
        assert suya["margen"] == ({"price_close": pytest.approx(espera_margen(
            [0.005 if m == 30 else 0.0 for m in reloj[:1437]], [2 * (5000.0 - m) for m in reloj], [10_000.0] * 3))} if mueve else {})


async def test_las_dos_puntas_de_la_sesion_y_lo_que_se_suma(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        for atras in (29, 30, 31):  # las horas del borde son de dos sesiones: enteras se sabe cual es fuerte
            await minutos(c, sesion(atras))
        for k in (0, 1439):  # el primero y el ultimo: a y 30 y a y 29, ninguno fuerte
            await quita_minuto(c, sesion(30), k)
        await quita_minuto(c, sesion(30), 700, "ohlcv")  # a y 10
        assert "faltan 3 de 1.440" in aviso(await lee(c)), "la tabla sabe que son tres minutos distintos"
        assert "No cuentan" not in aviso(await lee(c))
        await calla(c, sesion(30), 1, desde=0)  # el mismo, ahora declarado: no es otro
        assert "faltan 3 de 1.440" in aviso(await lee(c))
        # purgada a medias, la tabla no sabe cuales faltaban
        await c.execute("DELETE FROM spot_trades_agg WHERE ts < $1", session_bounds(sesion(30))[0] + 600 * MIN)
        assert "faltan 3 de 1.440" in aviso(await lee(c)), "lo que ya se busco se sabe aunque se purgue"
        metrics._BUSCADO.clear()
        assert "No cuentan" not in aviso(await lee(c)) and "faltan 2 de 1.440" in aviso(await lee(c))


@pytest.mark.parametrize("simbolo", SIMBOLOS)
async def test_la_tarjeta_el_sobre_y_daily_dicen_lo_mismo_en_60_sesiones(leidas, simbolo) -> None:  # noqa: F811
    """Sesion a sesion y palabra por palabra: /api/daily pedida hasta cada una de las 60, contra la lectura de esas filas."""
    async with l35.base() as c:
        await como_en_produccion(c, simbolo)
        await minutos(c, sesion(5, ULTIMA_REAL), simbolo)
        await quita_minuto(c, sesion(5, ULTIMA_REAL), 31, "spot_trades_agg")  # a y 01: fuerte y sin declarar
        daily = await estructura.daily(l34.peticion(c), WS_SYMBOL_MAP[simbolo], days=91)
        dicho = daily["coverage_note"].split("no cuentan todas: ")[1]
        motivo = (await lee(c, simbolo))["reason"].split(" Vuelve con")[0]
        assert motivo == f"La ventana contiene datos incompletos: {dicho}"
        assert dicho.startswith("falta el CVD spot de la sesión 2026-12-22; a 2 sesiones les faltan minutos (la peor, 526")
        servidas = {f["session_date"]: f for f in daily["rows"]}
        filas = (await con_cobertura(c, simbolo))[-60:]
        for k, fila in enumerate(filas):
            dia, suya = fila["session_date"], fila.get("cobertura_90")
            de_dos = await estructura.daily(l34.peticion(c), WS_SYMBOL_MAP[simbolo], days=2, through_session_date=dia)
            esperado = interpretation.cvd_lo_que_falta(filas[k - 1 : k + 1] if k else (await con_cobertura(c, simbolo))[-61:-59])
            assert ("no cuentan todas" in de_dos["coverage_note"]) is bool(esperado)
            assert not esperado or de_dos["coverage_note"].endswith(f"no cuentan todas: {'; '.join(esperado)}.")
            assert "cobertura_90" not in servidas[dia]  # ninguna clave nueva
            if suya and suya["valores"]["cvd_spot_usd"] is None:
                assert servidas[dia]["cvd_spot_usd"] is None and str(dia) in motivo.split(";")[0]
            elif suya and dia not in (date(2026, 10, 27), date(2026, 11, 17)):
                assert servidas[dia]["cvd_spot_usd"] == suya["valores"]["cvd_spot_usd"]  # la sirve: no «falta el CVD spot»
                assert suya["faltan"] == servidas[dia]["session_expected_minutes"] - servidas[dia]["spot_2v_minutes"]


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
        assert "faltan 3 de 1.440" in aviso(await lee(c, simbolo))


async def test_en_desorden_repetido_a_medias_y_cerrado(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        antes = json.dumps(await lee(c))
        ini = session_bounds(sesion(9))[0] + 100 * MIN
        spot = {"feed": "spot_trades", "market": "spot", "symbol": "BTC"}
        await l35.hueco(c, ini + 10 * MIN, ini + 11 * MIN, **spot)
        await l35.hueco(c, ini + MIN / 2, ini + MIN, exchange="bybit", **spot)  # medio minuto es un minuto que falta
        await l35.hueco(c, ini, ini + MIN, exchange="binance", **spot)  # el mismo minuto en la otra bolsa no son dos
        assert "faltan 2 de 1.440" in aviso(await lee(c))
        # catorce minutos y medio tocan quince: la sesion no cuenta
        await l35.hueco(c, session_bounds(sesion(8))[0] + 100 * MIN, session_bounds(sesion(8))[0] + 114.5 * MIN, **spot)
        assert "faltan 15 de 1.440" in aviso(await lee(c)) and "van sin dato 1" in aviso(await lee(c))
        await c.execute("DELETE FROM data_gap WHERE end_ts - start_ts > interval '14 minutes'")
        await l35.hueco(c, ini + 20 * MIN, ini + 60 * MIN, feed="futures_trades")  # la lectura no lo usa
        await l35.hueco(c, ini + 20 * MIN, ini + 60 * MIN, feed="liquidations")
        assert "faltan 2 de 1.440" in aviso(await lee(c))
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
    assert f"más del {metrics.FALTA_MAXIMA_DE_SESION * 100:.0f} % de sus minutos" in inspect.getsource(interpretation)
    assert [metrics.minutos_que_pueden_faltar(n) for n in (1380, 1399, 1400, 1440, 1499, 1500, 1600)] == [13, 13, 14, 14, 14, 15, 16]

"""CAP-3 (CAP1-N4) · quien suma los totales de 5 s de una ventana dice que faltan cuando faltan, y sirve los minutos si estan enteros.

Dos bancos. Con las dos bolsas de COMB1 (tests/comb1_bolsas.py) los colectores de verdad escriben y se lee EN VIVO, a su hora, contra la suma
de la cinta. Y con filas puestas a mano, los bordes de uno en uno."""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from comb1_bolsas import MERCADOS, MONEDAS, Colector, Conexion, Mercado, cinta
from sla_base import CONTADO, CORTE, FUTUROS, MIN, SEG, S, W, cubo, cubos, mercado, minutos
from test_cap1_totales import OTRA, numera
from test_comb1_total import QUE, M, _latido, base, conn  # noqa: F401 -- base y conn son fixtures

from app import scalp_logic as SL
from app.config import WS_SYMBOL_MAP
from app.flujo_ventana import juzga

BOLSAS = ("combined", *MERCADOS)
DE = {"spot": ("spot_trades_realtime", SL.spot_flow_windows), "futuros": ("futures_trades_realtime", SL.futures_flow_windows)}


def simbolo(que: str, moneda: str) -> str:
    return moneda if que == "spot" else f"{moneda}USDT_PERP.A"


# --------------------------------------------------------------------------------------------------- el banco en vivo
class Lector(Colector):
    """Las dos bolsas de COMB1, y a cada hora de `horas` se para todo y se lee: con el reloj de la base ahi, y lo que hay escrito entonces."""

    def __init__(self, monkeypatch, conn, que, mercados, horas, lee) -> None:  # noqa: F811
        super().__init__(monkeypatch, conn, que, mercados, max(horas))
        self.conn, self.lee = conn, lee
        self.eventos = sorted([*self.eventos, *((h, 9, "lee", h) for h in horas)], key=lambda e: e[:2])

    async def _arranca(self) -> None:
        await super()._arranca()
        self.puertas["lee"] = SimpleNamespace(da=self._da)

    async def _da(self, hora) -> None:
        await self.conn.execute("SELECT set_config('cap3.reloj', $1, true)", repr(hora))
        await self.lee(self, datetime.fromtimestamp(hora, UTC))


async def planta_reloj(c) -> None:
    """El clock_timestamp() de la base dice cap3.reloj: sin corte, se lee a esa hora."""
    await c.execute("CREATE SCHEMA cap3; CREATE FUNCTION cap3.clock_timestamp() RETURNS timestamptz LANGUAGE sql STABLE AS "
                    "$$ SELECT to_timestamp(current_setting('cap3.reloj')::float8) $$; SET LOCAL search_path TO cap3,pg_catalog,public")


def de_la_cinta(c: Colector, moneda: str, bolsas, desde: float, hasta: float) -> tuple[int, float, float]:
    """Operaciones, volumen y delta de [desde, hasta)."""
    ops = [o for m in bolsas for o in c.mercados[m].ops if o.moneda == moneda and desde <= o.ms / 1000 < hasta]
    return len(ops), sum(o.usd for o in ops), sum(o.usd if o.compra else -o.usd for o in ops)


def cuadra(c: Colector, moneda: str, bolsa: str, corte: datetime, segundos: int, venues: dict) -> bool:
    """¿La ventana que se dice entera es la de la cinta? El ultimo cubo escrito puede estar a medias: ahi, y solo ahi, hay margen."""
    t, w, bolsas = corte.timestamp(), venues[bolsa], MERCADOS if bolsa == "combined" else (bolsa,)
    ultimo = max(round((t - v["end_gap_seconds"]) / 5) * 5 for k, v in venues.items() if k in (bolsa, "combined") and v["end_gap_seconds"] is not None)
    desde = -(-(t - segundos) // 5) * 5
    menos, mas = (de_la_cinta(c, moneda, bolsas, desde, h) for h in (ultimo, min(ultimo + 5, t + 1e-6)))
    dentro = menos[0] <= w["trades"] <= mas[0] and menos[1] * (1 - 1e-9) <= w["volume"] <= mas[1] * (1 + 1e-9)
    return dentro and (w["trades"] != mas[0] or w["delta"] == pytest.approx(mas[2], abs=1e-3))


async def lo_que_no_se_ve(c: Lector, que: str, moneda: str, bolsa: str, corte: datetime, segundos: int, venues: dict, males) -> bool:
    """¿Lo que le falta a esa cifra es solo lo que el colector no dejo escrito en ningun sitio que faltara? Una fila de 5 s que esta y es corta
    (un corte de menos de 5 s), o una moneda que viene tarde ella sola y cuenta cero mientras no llega la primera tardia (CAP1-N3, CAP1-N5), o
    mientras la otra bolsa calla. Siempre en un minuto que aun no tiene total: en cuanto lo tiene, la cifra es la buena."""
    t, bolsas = corte.timestamp(), MERCADOS if bolsa == "combined" else (bolsa,)
    ultimo = max(round((t - v["end_gap_seconds"]) / 5) * 5 for k, v in venues.items() if k in (bolsa, "combined") and v["end_gap_seconds"] is not None)
    desde, cinta_ = int(-(-(t - segundos) // 5) * 5), c.cinta(moneda, 5)
    tabla, faltan = DE[que][0], 0
    filas = {f["t"]: f["n"] for f in await c.conn.fetch(
        f"SELECT extract(epoch FROM ts)::bigint AS t,trade_count AS n FROM {tabla} WHERE symbol=$1 AND exchange=$2", simbolo(que, moneda), bolsa)}
    totales = {f["t"] for f in await c.conn.fetch(
        f"SELECT extract(epoch FROM ts)::bigint AS t FROM {tabla.replace('realtime', 'agg')} WHERE symbol=$1 AND exchange='combined'", simbolo(que, moneda))}
    for b in range(desde, ultimo, 5):
        falta = sum(cinta_[b][m][2] for m in bolsas) - filas.get(b, 0) if b in cinta_ else 0
        if falta and (b // 60 * 60 in totales or not any(a - 5 <= b <= z + 5 for m, a, z in males if m in bolsas)):
            return False
        faltan += falta
    return de_la_cinta(c, moneda, bolsas, desde, ultimo)[0] - faltan <= venues[bolsa]["trades"]


async def lee_todo(c: Lector, que: str, moneda: str, ventanas, alcanza: float) -> dict:
    """Las que alcanzan las filas de 5 s, por las tres series; en futuros, ademas, todos los que suman por su cuenta: dicen lo mismo."""
    corte = await SL.resolve_matrix_as_of(c.conn)
    ventanas = [(str(s), s) for s in ventanas if corte.timestamp() - s >= alcanza]
    flujos = await DE[que][1](c.conn, simbolo(que, moneda), ventanas)
    for lab, s in ventanas:
        una = await SL._realtime_flow(c.conn, DE[que][0], simbolo(que, moneda), s)
        total = flujos[lab]["combined"]
        assert una["complete"] is total["complete"], (corte, lab, una, total)
        if total["complete"]:
            assert (una["delta"], una["volume"], una["trades"]) == pytest.approx((total["delta"], total["volume"], total["trades"]))
        if que == "futuros":
            vota = await SL._cvd_fut_window(c.conn, simbolo(que, moneda), s)
            assert vota == (pytest.approx(total["delta"]) if total["complete"] and total["trades"] else None), (corte, lab)
    return flujos


async def corre(monkeypatch, c, que, mercados, horas, lee) -> Lector:
    await planta_reloj(c)
    lector = Lector(monkeypatch, c, que, mercados, horas, lee)
    await lector.corre()
    return lector


# --------------------------------------------------------------------------------------------------- la escena de la auditoria
@pytest.mark.parametrize("entera", [False, True], ids=["una-moneda", "la-bolsa"])
@pytest.mark.parametrize("bolsa", MERCADOS)
@pytest.mark.parametrize("que", QUE)
async def test_diez_minutos_60_s_tarde_leida_despues(que, bolsa, entera, conn, monkeypatch):  # noqa: F811
    """ETH de una bolsa -o la bolsa entera- 60 s tarde diez minutos. Al minuto, a los 3, a los 15 y a los 60 de acabar, a cada ventana le sale
    la cifra de la cinta o ninguna; y a los 3 minutos la de 15 se sirve, con los totales de sus minutos, que estan enteros."""
    acaba, ops = 660, {m: _latido("BTC", -400, 4300, 2.0) + _latido("ETH", -400, 4300, 2.0) for m in MERCADOS}
    numera(monkeypatch, ops)
    # la bolsa tiene un solo canal: ella sola se modela con `cruce`, y toda, con `retraso`

    def tarda(o) -> float:
        return 60.0 if M <= o.ms / 1000 < M + 600 else 0.05

    if entera:
        mala = Mercado(ops[bolsa], [Conexion(M - 401)], tarda)
    else:
        mala = Mercado(ops[bolsa], [Conexion(M - 401)], cruce=lambda o: tarda(o) if o.moneda == "ETH" else 0.05)
    vistas: dict = {}

    async def lee(c, corte):
        for moneda in ("ETH", "BTC"):
            f = await lee_todo(c, que, moneda, (60, 180, 900, 3600), M - 395)
            for lab, venues in f.items():
                for ex in BOLSAS:
                    assert not venues[ex]["complete"] or cuadra(c, moneda, ex, corte, int(lab), venues), (moneda, corte, lab, ex, venues[ex])
                vistas[moneda, round(corte.timestamp()) - M - acaba, int(lab)] = venues

    await corre(monkeypatch, conn, que, {bolsa: mala, OTRA[bolsa]: Mercado(ops[OTRA[bolsa]], [Conexion(M - 401)])},
                [M + acaba + s + 1.5 for s in (60, 180, 900, 3600)], lee)
    quince = vistas["ETH", 182, 900]["combined"]
    assert (quince["complete"], quince["source"]) == (True, "agg_1min+realtime")
    assert all(vistas["ETH", 3602, s]["combined"]["source"] == "realtime" and vistas["ETH", 3602, s][ex]["complete"]
               for s in (60, 180, 900, 3600) for ex in BOLSAS)
    assert all(v[OTRA[bolsa]]["complete"] for (moneda, _, _), v in vistas.items() if moneda == "BTC" and not entera)


@pytest.mark.parametrize("que", QUE)
async def test_un_corte_de_40_s_en_medio(que, conn, monkeypatch):  # noqa: F811
    """La ventana que lo toca no tiene cifra, ni recien escrita ni con los totales; la que empieza despues, la suya."""
    ops = {m: _latido("BTC", -400, 700, 1.0) + _latido("ETH", -400, 700, 1.0) for m in MERCADOS}
    numera(monkeypatch, ops)
    visto = {}

    async def lee(c, corte):
        venues = await lee_todo(c, que, "ETH", (60, 180, 300, 600), M - 395)
        for lab, v in venues.items():
            toca = corte.timestamp() - int(lab) < M + 140 + 1
            assert v["combined"]["complete"] is v["binance"]["complete"] is (not toca), (corte, lab, v["combined"])
            assert v["bybit"]["complete"] and all(cuadra(c, "ETH", ex, corte, int(lab), v) for ex in BOLSAS if v[ex]["complete"])
            assert toca or v["combined"]["source"] == "realtime"
            visto[round(corte.timestamp()) - M, lab] = v["combined"]["coverage_reason"]

    await corre(monkeypatch, conn, que, {"binance": Mercado(ops["binance"], [Conexion(M - 401, M + 100), Conexion(M + 140)]),
                                         "bybit": Mercado(ops["bybit"], [Conexion(M - 401)])}, [M + 163, M + 203, M + 420, M + 640], lee)
    assert visto[163, "180"] == visto[163, "300"] == "internal_gap"  # aun sin el total de esos minutos
    assert visto[420, "600"] == "agg_minutes_short" and visto[640, "300"] is None


@pytest.mark.parametrize("callan", [("bybit",), MERCADOS], ids=["en-una-bolsa", "en-las-dos"])
@pytest.mark.parametrize("que", QUE)
async def test_una_moneda_que_no_opero_en_70_s_sigue_entera(que, callan, conn, monkeypatch):  # noqa: F811
    """SOL calla 70 s de verdad -un minuto entero suyo sin una fila- y las demas hablan: todas las ventanas estan enteras."""
    ops = {m: _latido("BTC", -400, 500, 1.0) + _latido("SOL", -400, 500, 1.0) for m in MERCADOS}
    for m in callan:
        ops[m] = [o for o in ops[m] if o.moneda != "SOL" or not M + 55 <= o.ms / 1000 < M + 125]
    numera(monkeypatch, ops)
    ceros = []

    async def lee(c, corte):
        venues = await lee_todo(c, que, "SOL", (15, 60, 180, 300), M - 395)
        for lab, v in venues.items():
            for ex in BOLSAS:
                assert v[ex]["complete"] and cuadra(c, "SOL", ex, corte, int(lab), v), (corte, lab, ex, v[ex])
                ceros.append(v[ex]["trades"] == 0 and v[ex]["delta"] == 0.0)

    await corre(monkeypatch, conn, que, {m: Mercado(ops[m], [Conexion(M - 401)]) for m in MERCADOS},
                [M + 133, M + 150, M + 185, M + 320, M + 480], lee)
    assert not any(ceros)


@pytest.mark.parametrize("que", QUE)
async def test_mientras_calla_en_una_bolsa_es_un_cero_medido(que, conn, monkeypatch):  # noqa: F811
    ops = {m: _latido("BTC", -400, 200, 1.0) + _latido("SOL", -400, 200, 1.0) for m in MERCADOS}
    ops["bybit"] = [o for o in ops["bybit"] if o.moneda != "SOL" or not M <= o.ms / 1000 < M + 90]
    numera(monkeypatch, ops)

    async def lee(c, corte):
        v = (await lee_todo(c, que, "SOL", (60,), M - 395))["60"]
        assert (v["bybit"]["complete"], v["bybit"]["delta"], v["bybit"]["trades"]) == (True, 0.0, 0)
        assert v["combined"]["complete"] and v["combined"]["trades"] == v["binance"]["trades"] >= 50
        matriz = (await SL.cvd_matrix(c.conn, next(k for k, x in WS_SYMBOL_MAP.items() if x == "SOL")))["windows"]["1m"]
        assert matriz["by_venue"]["bybit"]["spot" if que == "spot" else "futures"] == 0.0

    await corre(monkeypatch, conn, que, {m: Mercado(ops[m], [Conexion(M - 401)]) for m in MERCADOS}, [M + 78], lee)


def mezcla(azar: random.Random) -> tuple[dict[str, Mercado], list[tuple[str, float, float]]]:
    """Doce minutos de tres monedas y uno o dos males: un corte, una moneda o la bolsa entera tarde, un silencio de verdad en una o en las dos."""
    ini, fin, callan, tardan, caen = M - 300, M + 420, [], [], {m: [] for m in MERCADOS}
    for _ in range(azar.choice((0, 1, 1, 2))):
        bolsa, moneda, t, mal = azar.choice(MERCADOS), azar.choice(MONEDAS), azar.uniform(ini + 60, fin - 60), azar.randrange(4)
        if mal == 0:
            caen[bolsa].append((t, azar.choice((0.4, 3.0, 12.0, 40.0))))
        elif mal == 1:
            tardan.append((bolsa, azar.choice((moneda, moneda, None)), t, t + azar.uniform(30, 200), azar.choice((20.0, 60.0, 100.0))))
        else:
            callan += [(m, moneda, t, t + azar.uniform(10, 75)) for m in (MERCADOS if mal == 3 else (bolsa,))]
    mercados = {}
    for m in MERCADOS:
        ops = cinta(azar, ini, fin, {"BTC": 1.0, "ETH": 0.8, "SOL": azar.choice((0.2, 0.6))}, [x[1:] for x in callan if x[0] == m])
        conexiones, t = [], ini - 1.0
        for cae, dura in sorted(caen[m]):
            conexiones.append(Conexion(t, max(t, cae)))
            t = max(t, cae) + dura
        conexiones.append(Conexion(t))

        def cruce(o, m=m):
            return max([0.05, *(s for b, moneda, a, z, s in tardan if b == m and moneda in (None, o.moneda) and a <= o.ms / 1000 < z)])

        mercados[m] = Mercado(ops, conexiones, cruce=cruce)
    return mercados, [(m, a, a + s) for m, x in caen.items() for a, s in x] + [(m, a, z) for m, _, a, z, _ in tardan]


@pytest.mark.parametrize("tanda", range(4))
@pytest.mark.parametrize("que", QUE)
async def test_quinientas_ventanas_al_azar_y_ninguna_miente(que, tanda, conn, monkeypatch):  # noqa: F811
    """Cada tanda, mas de seiscientas ventanas leidas en vivo a horas al azar: la que dice «complete» es la cinta. Lo que un lector no
    puede ver mientras el minuto no tenga total (dos minutos) se cuenta aparte, cubo a cubo (`lo_que_no_se_ve`)."""
    azar, cuenta = random.Random(f"cap3{que}{tanda}"), {"enteras": 0, "sin cifra": 0, "aun no se ve": 0}
    for _ in range(4):
        mercados, males = mezcla(azar)
        numera(monkeypatch, {m: x.ops for m, x in mercados.items()})
        tx = conn.transaction()
        await tx.start()

        async def lee(c, corte, males=males):
            for moneda in MONEDAS:
                for lab, v in (await lee_todo(c, que, moneda, sorted(azar.sample(range(15, 420), 4)), M - 290)).items():
                    for ex in BOLSAS:
                        if not v[ex]["complete"]:
                            cuenta["sin cifra"] += 1
                        elif cuadra(c, moneda, ex, corte, int(lab), v):
                            cuenta["enteras"] += 1
                        else:
                            assert await lo_que_no_se_ve(c, que, moneda, ex, corte, int(lab), v, males), (moneda, corte, lab, v[ex])
                            cuenta["aun no se ve"] += 1

        await corre(monkeypatch, conn, que, mercados, sorted(azar.uniform(M - 200, M + 480) for _ in range(6)), lee)
        await tx.rollback()
    print(que, tanda, cuenta)
    assert cuenta["enteras"] > 450 and cuenta["aun no se ve"] <= 0.03 * cuenta["enteras"], cuenta


# --------------------------------------------------------------------------------------------------- los bordes, con filas puestas a mano
C = CORTE + 2 * SEG
PATAS = pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "contado"])
LEE = {"futures": SL.futures_flow_windows, "spot": SL.spot_flow_windows}


async def siembra(c, pata, minutos_atras=20, total_hasta=2, operaciones=24):
    """Cubos de 5 s de los tres (2 operaciones cada uno) hasta el corte, y sus totales de 1 min hasta hace `total_hasta` minutos."""
    await cubos(c, CORTE - minutos_atras * MIN, CORTE, 20, 10, pata=pata)
    await minutos(c, CORTE - minutos_atras * MIN, CORTE - total_hasta * MIN, 240, 120, pata=pata)
    await c.execute(f"UPDATE {pata[0]}_trades_agg SET trade_count=$1", operaciones)


async def quita(c, pata, desde, hasta, bolsas=BOLSAS):
    await c.execute(f"DELETE FROM {pata[0]}_trades_realtime WHERE symbol=$1 AND exchange=ANY($2) AND ts>=$3 AND ts<$4", pata[1], list(bolsas), desde, hasta)


async def una(c, pata, segundos, corte=C, bolsa="combined") -> dict:
    return (await LEE[pata[0]](c, pata[1], [("x", segundos)], corte))["x"][bolsa]


@PATAS
async def test_todo_en_su_sitio_la_misma_cifra(pata):
    async with mercado() as c:
        await siembra(c, pata)
        for s, n in ((60, 11), (300, 59), (900, 179)):
            v = await una(c, pata, s)
            assert (v["complete"], v["source"], v["delta"], v["source_rows"], v["precision_seconds"]) == (True, "realtime", n * 10, n, 1)


@PATAS
@pytest.mark.parametrize(("faltan", "sirve"), [(0, "realtime"), (1, "agg_1min+realtime"), (12, "agg_1min+realtime")])
async def test_un_minuto_con_filas_de_menos_sale_de_su_total(pata, faltan, sirve):
    """El total dice 60 s y tiene mas operaciones que las filas de 5 s juntas: el minuto es el suyo, y lo demas sigue saliendo de los cubos."""
    async with mercado() as c:
        await siembra(c, pata)
        m = CORTE - 8 * MIN
        await quita(c, pata, m + 5 * SEG, m + 5 * SEG + faltan * 5 * SEG)
        v = await una(c, pata, 900)
        assert (v["complete"], v["source"], v["delta"]) == (True, sirve, 179 * 10)
        fila, = await SL.delta_matrix(c, S, [("15m", 900)], as_of=C)
        assert (fila["fut_delta" if pata is FUTUROS else "spot_delta"]) == 1790
        # el mismo minuto, con mas segundos de menos de los que se perdonan: no se sabe, y no hay cifra
        await c.execute(f"UPDATE {pata[0]}_trades_agg SET covered_seconds=41 WHERE ts=$1", m)
        v = await una(c, pata, 900)
        assert (v["complete"], v["coverage_status"], v["coverage_reason"]) == (False, "partial", "agg_minutes_short")


@PATAS
async def test_doce_filas_con_menos_operaciones_que_su_total(pata):
    """Ninguna fila falta y aun asi al minuto le faltan operaciones (la que llego despues del volcado de su cubo): vale su total."""
    async with mercado() as c:
        await siembra(c, pata)
        await c.execute(f"UPDATE {pata[0]}_trades_agg SET trade_count=trade_count+1,buy_vol_usd=buy_vol_usd+7 WHERE ts=$1", CORTE - 8 * MIN)
        v = await una(c, pata, 900)
        assert (v["complete"], v["source"], v["delta"]) == (True, "agg_1min+realtime", 179 * 10 + 7)


@PATAS
@pytest.mark.parametrize(("callan", "entera"), [(175, True), (180, True), (185, False)])
async def test_mas_de_tres_minutos_callada_no_se_cree(pata, callan, entera):
    """Sin totales, y oyendose a otra moneda: el silencio de las dos bolsas se cree 180 s, lo mismo que el colector le cree a una moneda."""
    async with mercado() as c:
        await siembra(c, pata, total_hasta=12)
        await cubos(c, CORTE - 12 * MIN, CORTE, 1, 1, pata=(pata[0], "ETHUSDT_PERP.A" if pata is FUTUROS else "ETH", pata[2]))
        await quita(c, pata, CORTE - 6 * MIN, CORTE - 6 * MIN + callan * SEG)
        assert [(await una(c, pata, 600, bolsa=b))["complete"] for b in BOLSAS] == [entera] * 3


@PATAS
async def test_si_lo_que_falta_es_silencio_las_operaciones_cuadran(pata):
    """Las filas que hay suman ya las del total: en las que faltan no se opero, y no cambia ni la fuente ni la cifra."""
    async with mercado() as c:
        await siembra(c, pata, operaciones=22)
        await quita(c, pata, CORTE - 8 * MIN, CORTE - 8 * MIN + 5 * SEG)
        v = await una(c, pata, 900)
        assert (v["complete"], v["source"], v["delta"]) == (True, "realtime", 1780)


@PATAS
@pytest.mark.parametrize("otra", [True, False], ids=["otra-moneda-habla", "nadie-habla"])
async def test_el_minuto_que_acaba_de_cerrar_y_aun_no_tiene_total(pata, otra):
    """Con sus doce filas, entero. Sin una de las tres series: silencio si otra moneda tiene ahi su total, y si no, no se sabe."""
    async with mercado() as c:
        await siembra(c, pata)
        assert (await una(c, pata, 120))["complete"]
        if otra:
            await cubos(c, CORTE - 5 * MIN, CORTE, 1, 1, pata=(pata[0], "ETHUSDT_PERP.A" if pata is FUTUROS else "ETH", pata[2]))
        await quita(c, pata, CORTE - 40 * SEG, CORTE - 35 * SEG)
        for bolsa in BOLSAS:
            v = await una(c, pata, 120, bolsa=bolsa)
            assert (v["complete"], v["coverage_reason"]) == ((True, None) if otra else (False, "internal_gap")), bolsa


@PATAS
async def test_una_bolsa_con_fila_y_el_total_sin_la_suya_no_es_silencio(pata):
    """De Binance no se sabe nada ahi: ni el total ni ella. Bybit, que tiene la suya, sigue entera."""
    async with mercado() as c:
        await siembra(c, pata)
        await cubos(c, CORTE - 5 * MIN, CORTE, 1, 1, pata=(pata[0], "ETHUSDT_PERP.A" if pata is FUTUROS else "ETH", pata[2]))
        await quita(c, pata, CORTE - 40 * SEG, CORTE - 35 * SEG, ("combined", "binance"))
        assert [(await una(c, pata, 120, bolsa=b))["complete"] for b in BOLSAS] == [False, False, True]
        # y un cubo mudo pegado a ese tampoco lo es: puede ser la misma tardanza
        await quita(c, pata, CORTE - 35 * SEG, CORTE - 30 * SEG)
        await cubo(c, CORTE - 40 * SEG, 20, 10, pata=pata)
        assert [(await una(c, pata, 120, bolsa=b))["complete"] for b in BOLSAS] == [True] * 3
        await quita(c, pata, CORTE - 40 * SEG, CORTE - 35 * SEG, ("combined", "binance"))
        assert not (await una(c, pata, 120))["complete"]


@PATAS
@pytest.mark.parametrize("bolsa", BOLSAS)
async def test_un_hueco_en_cada_borde(pata, bolsa):
    """El primer cubo de la ventana es suyo; el de antes no. El ultimo se espera 30 s, y en una lectura del pasado ya tenia que estar."""
    async with mercado() as c:
        await siembra(c, pata, total_hasta=8)
        principio = C - 300 * SEG  # 5 min y 2 s: el primer cubo que entra es el del :05 siguiente
        primero = principio + 3 * SEG
        await quita(c, pata, primero - 5 * SEG, primero)
        assert (await una(c, pata, 300, bolsa=bolsa))["complete"]
        await quita(c, pata, primero, primero + 5 * SEG)
        v = await una(c, pata, 300, bolsa=bolsa)
        assert (v["complete"], v["coverage_reason"]) == (False, "internal_gap")
        await cubo(c, primero, 20, 10, pata=pata)
        assert (await una(c, pata, 300, bolsa=bolsa))["complete"]
        await quita(c, pata, CORTE - 5 * SEG, CORTE)
        assert not (await una(c, pata, 300, bolsa=bolsa))["complete"]


@pytest.mark.parametrize(("falta", "entera"), [(30, True), (35, False)])
async def test_la_cola_en_vivo_se_espera_treinta_segundos(falta, entera):
    """Lo de siempre: la fila de 5 s tarda lo que el volcado y la prueba del silencio. El hueco del final lo dice end_gap_seconds."""
    ahora = datetime.now(UTC)
    corte = ahora - timedelta(seconds=ahora.second % 5, microseconds=ahora.microsecond)
    async with mercado() as c:
        await cubos(c, corte - 10 * MIN, corte - (falta - 5) * SEG, 20, 10)
        v = await una(c, FUTUROS, 300, corte)
        assert (v["complete"], v["end_gap_seconds"]) == (entera, float(falta))


@PATAS
async def test_una_base_de_antes_de_comb1(pata):
    """Sin los ceros nuevos: el total de 5 s falta donde opero una sola bolsa. Los minutos cerrados salen de su total; la cola, no se sabe."""
    async with mercado() as c:
        await siembra(c, pata)
        await quita(c, pata, CORTE - 10 * MIN + 20 * SEG, CORTE - 10 * MIN + 25 * SEG, ("combined", "bybit"))
        v = await una(c, pata, 900)
        assert (v["complete"], v["source"], v["delta"]) == (True, "agg_1min+realtime", 1790)
        await quita(c, pata, CORTE - 70 * SEG, CORTE - 65 * SEG, ("combined", "bybit"))
        assert not (await una(c, pata, 900))["complete"]


async def test_con_un_minuto_de_menos_no_vota_nadie():
    """Estructura, absorcion, contexto y paneles: sin dato, y no con la suma de lo que hay."""
    async with mercado() as c:
        for pata in (FUTUROS, CONTADO):
            await siembra(c, pata, minutos_atras=300)
        antes = await SL.scalp_absorption(c, S, C), await SL.scalp_context(c, S, C), await SL.passive_flow(c, S, C)
        assert all(f["fut_delta"] is not None for f in antes[0]) and antes[1]["fut_delta_1m"] == 110 and antes[1]["spot_volume_3m"] == 35 * 30
        assert antes[2]["horizons"]["4h"]["fut_delta_usd"] == antes[2]["horizons"]["4h"]["spot_delta_usd"] == (240 * 12 - 1) * 10
        for pata in (FUTUROS, CONTADO):
            await quita(c, pata, CORTE - 50 * SEG, CORTE - 45 * SEG, ("combined", "binance"))
        fila, = await SL.delta_matrix(c, S, [("15m", 900)], as_of=C)
        assert (fila["fut_delta"], fila["coverage_status"], fila["futures_coverage_reason"], fila["spot_coverage_reason"]) == (
            None, "partial", "internal_gap", "internal_gap")
        assert [f["fut_delta"] for f in await SL.scalp_absorption(c, S, C)] == [None] * 4
        ctx = await SL.scalp_context(c, S, C)
        assert {k: ctx[k] for k in ctx if k.startswith(("fut_delta", "fut_volume", "fut_trades", "spot_delta", "spot_volume"))} == dict.fromkeys(
            ("fut_delta_1m", "fut_volume_1m", "fut_trades_1m", "fut_delta_3m", "fut_volume_3m", "spot_delta_3m", "spot_volume_3m"))
        capas = {x["layer"]: x for x in (await SL.market_structure(c, S, C))["layers"]}
        assert "cvd" not in json.dumps([x.get("votes") for x in capas.values()]) or not any(
            v for x in capas.values() for k, v in (x.get("votes") or {}).items() if k.startswith("cvd"))
        tendencia = (await SL.trend_matrix(c, S, C))["timeframes"]
        assert {tendencia[t]["flow_state"] for t in ("15m", "1h", "4h")} == {"sin_datos"}
        pasivo = (await SL.passive_flow(c, S, C))["horizons"]
        assert {(pasivo[t]["fut_delta_usd"], pasivo[t]["coverage_status"]) for t in ("15m", "1h", "4h")} == {(None, "partial")}


async def oidos(c, pata, minuto, segundos) -> None:
    await c.execute(f"UPDATE {pata[0]}_trades_agg SET covered_seconds=$2 WHERE ts=$1", minuto, segundos)


async def todos(c, etiqueta: str, segundos: int, corte=C) -> dict[str, tuple]:
    """Lo que dice cada lector de futuros de esa ventana: su cifra y, si tiene donde decirlo, por que o cuanto le falta."""
    fila, = await SL.delta_matrix(c, S, [(etiqueta, segundos)], as_of=corte)
    dice = {"ventanas": await una(c, FUTUROS, segundos, corte), "matriz": {"delta": fila["fut_delta"], "coverage_reason": fila["futures_coverage_reason"]},
            "tramo": await SL._realtime_flow(c, FUTUROS[0] + "_trades_realtime", S, segundos, corte),
            "voto": {"delta": await SL._cvd_fut_window(c, S, segundos, corte)}}
    if etiqueta in ("1m", "3m"):
        dice["contexto"] = {"delta": (await SL.scalp_context(c, S, corte))[f"fut_delta_{etiqueta}"]}
    if etiqueta in ("1m", "3m", "5m", "15m"):
        dice["absorcion"] = {"delta": next(f for f in await SL.scalp_absorption(c, S, corte) if f["window"] == etiqueta)["fut_delta"]}
    if etiqueta in ("15m", "1h", "4h", "8h"):
        dice["pasivo"] = {"delta": (await SL.passive_flow(c, S, corte))["horizons"][etiqueta]["fut_delta_usd"]}
    if etiqueta in dict(SL._CVD_WINDOWS):
        w = (await SL.cvd_matrix(c, S, corte))["windows"][etiqueta]
        dice["cvd"] = {"delta": w["futures"], "coverage_reason": w["futures_status"]["reason"]}
    return {k: ((v["delta"] if v.get("complete", True) else None), v.get("coverage_reason", "no lo dice")) for k, v in dice.items()}


@pytest.mark.parametrize(("etiqueta", "segundos", "perdona"), [("1m", 60, 1), ("3m", 180, 3), ("5m", 300, 6), ("15m", 900, 18), ("1h", 3600, 72), ("4h", 14400, 288)])
async def test_se_perdona_hasta_el_2_por_ciento_y_todos_dicen_lo_mismo(etiqueta, segundos, perdona):
    """V-12: en minutos cortos y con total, 18 s de 15 min se perdonan y 19 no. Sin tocar una fila, la cifra es la misma, y dice que le faltan."""
    async with mercado() as c:
        await siembra(c, FUTUROS, minutos_atras=segundos // 60 + 5, total_hasta=0)
        entera = (segundos // 5 - 1) * 10
        sanos = await todos(c, etiqueta, segundos)
        assert {d for d, _ in sanos.values()} == {entera} and {r for _, r in sanos.values()} == {None, "no lo dice"}
        uno, otro = CORTE - MIN, CORTE - (1 if segundos == 60 else 2) * MIN  # de uno en uno no pasa de 60
        lejos = [CORTE - n * MIN for n in range(3, 3 + perdona // 60)]
        for m in lejos:
            await oidos(c, FUTUROS, m, 0)
        resto = perdona % 60 if lejos else perdona
        for sobra, vale in ((0, True), (1, False)):
            await oidos(c, FUTUROS, uno, 60 - (resto + sobra) // 2 if uno != otro else 60 - resto - sobra)
            if uno != otro:
                await oidos(c, FUTUROS, otro, 60 - (resto + sobra) + (resto + sobra) // 2)
            dicho = await todos(c, etiqueta, segundos)
            assert {d for d, _ in dicho.values()} == {entera if vale else None}, (sobra, dicho)
            razones = {r for _, r in dicho.values()} - ({"no_rows"} if segundos == 60 else set())  # sin un minuto entero dentro, eso dicen las ventanas
            assert razones == {"agg_minutes_short", "no lo dice"}, (sobra, dicho)


@PATAS
@pytest.mark.parametrize(("oyo", "binance"), [(60, True), (59, False), (50, False)])
async def test_una_bolsa_sin_nada_en_el_minuto_solo_callaba_si_el_total_oyo_los_60_s(pata, oyo, binance):
    """Sin filas ni total de Binance, el total de las dos prueba su silencio si dice 60 s. Con menos, pudo operar en los que nadie oyo."""
    m = CORTE - 5 * MIN
    async with mercado() as c:
        await siembra(c, pata)
        await quita(c, pata, m, m + MIN, ("binance",))
        await quita(c, pata, m + 20 * SEG, m + 30 * SEG)
        await c.execute(f"DELETE FROM {pata[0]}_trades_agg WHERE exchange='binance' AND ts=$1", m)
        await oidos(c, pata, m, oyo)
        assert [(await una(c, pata, 900, bolsa=b))["complete"] for b in BOLSAS] == [True, binance, True]


@PATAS
@pytest.mark.parametrize("bolsa", BOLSAS)
async def test_el_minuto_perdonado_da_su_total_o_sus_filas_y_nunca_los_dos(pata, bolsa):
    m, otro = CORTE - 8 * MIN, CORTE - 5 * MIN
    async with mercado() as c:
        await siembra(c, pata)
        await oidos(c, pata, m, 55)
        await oidos(c, pata, otro, 50)
        await c.execute(f"UPDATE {pata[0]}_trades_agg SET buy_vol_usd=buy_vol_usd+7 WHERE ts=ANY($1)", [m, otro])
        v = await una(c, pata, 900, bolsa=bolsa)  # las doce filas tienen tantas operaciones como el total: ellas
        assert (v["complete"], v["coverage_status"], v["coverage_reason"], v["delta"], v["source"]) == (True, "complete", "agg_minutes_short", 1790, "realtime")
        await quita(c, pata, m + 20 * SEG, m + 30 * SEG)  # ahora el total tiene mas: el, entero, y las diez filas que quedan no se suman
        v = await una(c, pata, 900, bolsa=bolsa)
        assert (v["complete"], v["coverage_reason"], v["delta"], v["source"]) == (True, "agg_minutes_short", 1797, "agg_1min+realtime")
        lee = {"futures": SL.scalp_absorption}.get(pata[0])
        if lee and bolsa == "combined":
            quince = next(f for f in await lee(c, S, C) if f["window"] == "15m")
            assert (quince["fut_delta"], quince["coverage"]["span_seconds"], quince["coverage"]["span_ratio"]) == (1797, 890 - 15, 0.972)


@PATAS
@pytest.mark.parametrize("segundos", [900, 3600, 28800])
async def test_no_se_perdona_lo_que_no_dice_cuanto_oyo(pata, segundos):
    """Un minuto sin total, uno que no sabe cuanto oyo o un hueco en la cola no se perdonan por larga que sea la ventana; con uno corto, tampoco."""
    corto, otro = CORTE - 6 * MIN, CORTE - 9 * MIN
    async with mercado() as c:
        await siembra(c, pata, minutos_atras=segundos // 60 + 5)
        await oidos(c, pata, corto, 58)
        assert (await una(c, pata, segundos))["complete"]
        await oidos(c, pata, otro, None)
        v = await una(c, pata, segundos)
        assert (v["complete"], v["coverage_status"], v["coverage_reason"]) == (False, "partial", "agg_coverage_unknown")
        await c.execute(f"DELETE FROM {pata[0]}_trades_agg WHERE ts=$1", otro)
        assert (await una(c, pata, segundos))["complete"]  # sin total, y con sus doce filas
        await quita(c, pata, otro + 5 * SEG, otro + 10 * SEG)
        v = await una(c, pata, segundos)
        assert (v["complete"], v["coverage_reason"]) == (False, "agg_minutes_missing")
        await cubo(c, otro + 5 * SEG, 20, 10, pata=pata)
        assert (await una(c, pata, segundos))["complete"]
        await quita(c, pata, CORTE - 50 * SEG, CORTE - 45 * SEG)
        assert not (await una(c, pata, segundos))["complete"]


@PATAS
async def test_el_principio_en_un_minuto_corto(pata):
    """La ventana de 15 min empieza en el :02 del suyo. Si sus filas tienen todo lo que se oyo, le faltan como mucho los segundos que el total
    dice, o los 58 que caen dentro; si al total le salen mas operaciones, no se sabe donde, y no se perdona aunque falte uno."""
    primero = CORTE - 15 * MIN
    async with mercado() as c:
        await siembra(c, pata)
        await oidos(c, pata, primero, 42)
        v = await una(c, pata, 900)
        assert (v["complete"], v["coverage_reason"], v["delta"]) == (True, "agg_minutes_short", 1790)
        await oidos(c, pata, primero, 41)
        assert not (await una(c, pata, 900))["complete"]
        corte = CORTE + 50 * SEG  # de ese minuto solo entran 10 s
        await cubos(c, CORTE, corte, 20, 10, pata=pata)
        await oidos(c, pata, primero, 0)
        assert (await una(c, pata, 900, corte))["complete"]
        await oidos(c, pata, primero + MIN, 52)
        assert (await una(c, pata, 900, corte))["complete"]
        await oidos(c, pata, primero + MIN, 51)
        assert not (await una(c, pata, 900, corte))["complete"]
        await oidos(c, pata, primero + MIN, 60)
        await oidos(c, pata, primero, 59)
        await quita(c, pata, primero, primero + 5 * SEG)
        v = await una(c, pata, 900, corte)
        assert (v["complete"], v["coverage_reason"]) == (False, "agg_minutes_short")


async def test_sin_suma_de_futuros_la_pata_no_esta_caida_y_la_absorcion_no_vota():
    """Al resumen le falta un minuto de los tres: ni «pata de futuros caida» -hay filas, y frescas- ni una absorcion «Neutra» que nadie midio."""
    async with mercado() as c:
        await siembra(c, FUTUROS)
        sano = SL.compute_scalp_summary(await SL.scalp_context(c, S, C))
        assert sano["fut_leg_status"] == "ok" and "absorption" not in sano["missing_components"]
        await quita(c, FUTUROS, CORTE - 50 * SEG, CORTE - 45 * SEG)
        s = SL.compute_scalp_summary(await SL.scalp_context(c, S, C))
        assert (s["fut_delta_3m"], s["fut_leg_status"], s["absorption"], s["state"]) == (None, "ok", "No evaluable", "Sin datos suficientes")
        assert {"fut_delta", "spot_fut_divergence", "absorption"} <= set(s["missing_components"]) and "caida" not in s["reason"]
        assert s["evidence_coverage_pct"] <= 45


@PATAS
async def test_donde_no_llegan_los_cubos_sigue_el_098_y_la_cola_se_mira(pata):
    """V-12 (app/metrics.py) manda en lo que se sirve solo con totales; pero si la cola en vivo tiene un hueco, no esta entera."""
    async with mercado() as c:
        await cubos(c, CORTE - 5 * MIN, CORTE, 20, 10, pata=pata)
        await minutos(c, CORTE - 9 * 60 * MIN, CORTE - 2 * MIN, 240, 120, pata=pata, sin=(CORTE - 100 * MIN,))
        v = await una(c, pata, 28800)
        assert (v["complete"], v["source"]) == (True, "agg_1min+realtime")
        await quita(c, pata, CORTE - 50 * SEG, CORTE - 45 * SEG, ("combined", "binance"))
        v = await una(c, pata, 28800)
        assert (v["complete"], v["coverage_reason"]) == (False, "internal_gap")


@PATAS
async def test_el_plan_generico_tambien_lee_minuto_a_minuto(pata):
    """asyncpg deja la sentencia preparada y, a la sexta, PostgreSQL puede quedarse con su plan generico: sin el LIMIT recorria los cubos de
    todas las monedas y los cruzaba despues (80 ms cada vez en vez de 1, medido el 2026-12-24 con la muestra de produccion)."""
    async with mercado() as c:
        await siembra(c, pata)
        await quita(c, pata, CORTE - 50 * SEG, CORTE - 45 * SEG)
        vistas = []

        async def fetch(consulta, *args):
            vistas.append((consulta, args))
            return await c.fetch(consulta, *args)

        await juzga(SimpleNamespace(fetch=fetch), f"{pata[0]}_trades_realtime", pata[1], [900], C)
        (consulta, (simbolo_, minutos_, monedas, bolsas, hasta)), = [v for v in vistas if "bool_or" in v[0]]
        lista = {k: "ARRAY[" + ",".join(f"'{x}'" for x in v) + "]" for k, v in (("m", minutos_), ("s", monedas), ("b", bolsas))}
        await c.execute("SET LOCAL plan_cache_mode=force_generic_plan")
        await c.execute(f"PREPARE cap3_cubos(text,timestamptz[],text[],text[],timestamptz) AS {consulta}")
        try:
            plan = "\n".join(f[0] for f in await c.fetch(
                f"EXPLAIN EXECUTE cap3_cubos('{simbolo_}',{lista['m']}::timestamptz[],{lista['s']},{lista['b']},'{hasta.isoformat()}')"))
        finally:
            await c.execute("DEALLOCATE cap3_cubos")
        assert "Limit" in plan and "Hash Join" not in plan and "Merge Join" not in plan, plan


async def test_las_dos_matrices_dicen_lo_mismo_con_huecos_al_azar():
    """Repetido, desordenado y a la vez: 60 huecos al azar sobre las dos patas, y cvd_matrix, delta_matrix y las ventanas sueltas, iguales."""
    azar = random.Random(3)
    async with mercado() as c:
        for pata in (FUTUROS, CONTADO):
            await siembra(c, pata, minutos_atras=70)
        etiquetas, servidas = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600}, 0
        for _ in range(12):
            for pata in (FUTUROS, CONTADO):
                a = CORTE - azar.randrange(1, 840) * 5 * SEG
                await quita(c, pata, a, a + azar.randrange(1, 9) * 5 * SEG, azar.choice((BOLSAS, ("combined", "binance"), ("combined",))))
            corte = C - azar.randrange(0, 600) * SEG
            cvd = (await SL.cvd_matrix(c, S, corte))["windows"]
            for fila in await SL.delta_matrix(c, S, list(etiquetas.items()), as_of=corte):
                w = cvd[fila["window"]]
                assert (fila["fut_delta"], fila["spot_delta"]) == pytest.approx((w["futures"], w["spot"]), nan_ok=True), (corte, fila["window"])
                assert fila["fut_delta"] is None or fila["fut_delta"] == await SL._cvd_fut_window(c, S, etiquetas[fila["window"]], corte)
                servidas += fila["fut_delta"] is not None
        assert servidas > 10


def test_la_cinta_de_las_pruebas_tiene_las_tres_monedas():
    assert {o.moneda for o in cinta(random.Random(1), 0, 60, dict.fromkeys(MONEDAS, 1.0))} == set(MONEDAS) and W in MONEDAS

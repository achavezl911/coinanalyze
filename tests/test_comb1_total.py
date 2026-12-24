"""COMB1 · el total de los dos mercados no pierde lo de uno cuando el otro calla, y un mercado cortado no pasa por callado.

Dos bolsas falsas con la cinta conocida (tests/comb1_bolsas.py), los dos colectores con sus volcados y Postgres de verdad."""

from __future__ import annotations

import asyncio
import math
import os
import random
import time

import asyncpg
import pytest
from comb1_bolsas import MERCADOS, MONEDAS, TABLAS, Colector, Conexion, Mercado, Op, cinta, filas
from test_lr10_spot import CALMA, UN_DIA, _hora_de, a_mano, banco, ops_de, quita, todo  # noqa: F401 -- a_mano, para pedirla
from test_lr10r_spot import repone

import app.scalp_collector as sc
import app.ws_collector as ws
from app import escucha as oido
from app.datos import spot_trades_agg
from app.escucha import Escucha

M = 1_798_000_020 // 60 * 60  # un minuto en punto
QUE = ("spot", "futuros")


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    yield c
    await c.close()


@pytest.fixture
async def conn(base):
    tx = base.transaction()
    await tx.start()
    await _limpia(base)
    try:
        yield base
    finally:
        await tx.rollback()


async def _limpia(c) -> None:
    for t in ("spot_trades_realtime", "futures_trades_realtime"):
        if not await c.fetchval("SELECT 1 FROM pg_partitioned_table WHERE partrelid=$1::regclass AND partdefid<>0", t):
            await c.execute(f"CREATE TABLE {t}_comb1 PARTITION OF {t} DEFAULT")
    for t in TABLAS.values():
        await c.execute(f"DELETE FROM {t}")


def _por(moneda, *segundos) -> list[Op]:
    return [Op(round((M + s) * 1000), moneda, 100.0, 1.0 + i, i % 2 == 0) for i, s in enumerate(segundos)]


def _latido(moneda="BTC", desde=-20.0, hasta=60.0, cada=1.0) -> list[Op]:
    return _por(moneda, *(desde + i * cada for i in range(int((hasta - desde) / cada))))


async def _corre(monkeypatch, conn, que, binance, bybit, fin, **k) -> Colector:
    c = Colector(monkeypatch, conn, que, {"binance": binance, "bybit": bybit}, fin, **k)
    await c.corre()
    return c


# ------------------------------------------------------------------------------------------- 200 mezclas al azar
def _mezcla(semilla: int, que: str) -> tuple[dict[str, Mercado], float, list[float]]:
    azar = random.Random(f"{que}{semilla}")
    ini, fin = M - 30, M + 150
    mercados = {}
    for m in MERCADOS:
        callan = [(azar.choice((*MONEDAS, "SOL", "SOL")), a := azar.uniform(ini, fin), a + azar.uniform(4, 70)) for _ in range(azar.randint(0, 4))]
        if azar.random() < 0.3:  # la bolsa entera: a veces mas de lo que se cree
            callan.append((None, a := azar.uniform(ini, fin), a + azar.choice((8, 20, 40, 58, 63, 80))))
        ops = cinta(azar, ini, fin, {"BTC": 2.0, "ETH": 0.8, "SOL": azar.choice((0.05, 0.2, 0.6))}, callan)
        conexiones, t = [], ini - 1.0
        for _ in range(azar.choice((0, 0, 1, 1, 2))):
            cae = azar.uniform(t, fin)
            conexiones.append(Conexion(t, cae))
            t = cae + azar.choice((0.0, 0.4, 3.0, 12.0, 40.0))
        conexiones.append(Conexion(t))
        rato = sorted(azar.uniform(ini, fin) for _ in range(2))
        lento = azar.choice((0.0, 0.0, 3.0, 14.0, 19.0, 45.0))

        def retraso(o, rato=rato, lento=lento):
            return lento if rato[0] <= o.ms / 1000 < rato[1] else 0.0

        def cruce(_o, azar=random.Random(semilla * 7 + len(ops))):  # noqa: B008
            return azar.uniform(0.02, 0.15)

        mercados[m] = Mercado(ops, conexiones, retraso, cruce, azar.choice((0.0, 0.0, 0.3, -0.8, 1.4, -1.9, -2.4, 6.0)))
    return mercados, fin + 200, sorted(azar.uniform(ini, fin) for _ in range(azar.choice((0, 0, 1))))


def _juzga(c: Colector, que: str, paso: int, hay: dict, cuenta: dict) -> None:
    """Hay total si, y solo si, cada mercado tiene operaciones en la ventana o se le oyo entera y callaba. Es la suma de lo escrito; y
    si a los dos se les oyo la ventana entera, la suma de lo que se opero en la cinta."""
    for moneda in MONEDAS:
        cinta_ = c.cinta(moneda, paso)
        for t in sorted(set(cinta_) | {x for m, x in hay if m == moneda}):
            fila, que_ventana = hay.get((moneda, t), {}), (que, paso, moneda, t)
            patas = {m: fila[m] for m in MERCADOS if m in fila}
            total = fila.get("combined")
            if not patas:
                assert total is None, que_ventana
                continue
            for m in patas:
                assert cinta_[t][m][2] >= patas[m][2], que_ventana
            entra = all(m in patas or c.callaba(m, moneda, t, paso) for m in MERCADOS)
            puede_faltar = c.para_cerca(t, paso) or any(m not in patas and c.entre_tiradas(m, moneda, t, t + paso) for m in MERCADOS)
            assert total is not None or not entra or (puede_faltar and len(patas) == 1), (*que_ventana, "deberia tener total", fila)
            assert total is None or entra, (*que_ventana, "un mercado que no se oyo entero ha pasado por callado", fila)
            if entra and total is None:
                clase = "se perdio al parar o entre tiradas"
                cuenta[clase] = cuenta.get(clase, 0) + 1
                continue
            clase = "sin total" if not entra else "dos" if len(patas) == 2 else "callado"
            cuenta[clase] = cuenta.get(clase, 0) + 1
            if total is None:
                continue
            assert total[:3] == pytest.approx([sum(p[i] for p in patas.values()) for i in range(3)]), que_ventana
            if paso == 60:
                assert total[3] == min(p[3] for p in patas.values()), que_ventana
            if all(c.oyo_entero(m, moneda, t, t + paso) and not c.tirada(m, moneda, t, t + paso)
                   and not (paso == 5 and (c.tarde(m, moneda, t, t + paso) or c.para_cerca(t, paso))) for m in MERCADOS):
                cuenta["entera"] = cuenta.get("entera", 0) + 1
                assert total[:3] == pytest.approx([sum(cinta_[t][m][i] for m in MERCADOS) for i in range(3)]), que_ventana


@pytest.mark.parametrize("que", QUE)
@pytest.mark.parametrize("tanda", range(20))
async def test_doscientas_mezclas_el_total_es_la_cinta_o_no_hay_total(que, tanda, conn, monkeypatch):
    """Silencio, corte, lectura con retraso, reinicio y reloj corrido, diez mezclas por tanda y colector."""
    cuenta = {5: {}, 60: {}}
    for i in range(10):
        mercados, fin, reinicios = _mezcla(tanda * 10 + i, que)
        await _limpia(conn)
        c = await _corre(monkeypatch, conn, que, mercados["binance"], mercados["bybit"], fin, reinicios=reinicios)
        for paso in (5, 60):
            _juzga(c, que, paso, await filas(conn, que, paso), cuenta[paso])
    print(cuenta)
    # la tanda prueba algo: de las clases que separa esta regla hay muchas
    assert min(cuenta[5].get(k, 0) for k in ("callado", "sin total", "dos", "entera")) > 40, cuenta


# ------------------------------------------------------------------------------------------- uno a uno
@pytest.mark.parametrize("que", QUE)
async def test_el_callado_cuenta_cero_y_no_tiene_fila(que, conn, monkeypatch):
    """SOL no se opera en Bybit entre el :08 y el :22; BTC si, por la misma conexion."""
    await _corre(monkeypatch, conn, que, Mercado(_latido("SOL"), [Conexion(M - 21)]),
                 Mercado(_latido("BTC") + _latido("SOL", hasta=8) + _latido("SOL", desde=22), [Conexion(M - 21)]), M + 80)
    hay = await filas(conn, que, 5)
    for t in (M + 10, M + 15):
        assert set(hay["SOL", t]) == {"binance", "combined"}
        assert hay["SOL", t]["combined"] == hay["SOL", t]["binance"]
    assert set(hay["SOL", M + 20]) == set(hay["SOL", M + 5]) == {"binance", "bybit", "combined"}
    tabla, simbolo = TABLAS[que, 5], "SOL" if que == "spot" else "SOLUSDT_PERP.A"
    dos = [tuple(f) for f in await conn.fetch(
        f"SELECT last_px, last_event_ms FROM {tabla} WHERE ts=to_timestamp($1) AND symbol=$2 ORDER BY exchange", M + 10, simbolo)]
    assert dos[0] == dos[1]


@pytest.mark.parametrize("que", QUE)
@pytest.mark.parametrize("vuelve", [False, True])
@pytest.mark.parametrize("como", ["corte", "canal mudo"])
async def test_una_bolsa_muerta_diez_minutos_no_da_ningun_total(que, vuelve, como, conn, monkeypatch):
    """Cortada, o con el socket abierto y sin una operacion: el total acaba con ella, tambien si luego vuelve."""
    muere, fin = M + 30, M + 630
    viva = _latido("SOL", hasta=900, cada=2.0) + _latido("BTC", hasta=900, cada=2.0)
    otra = [o for o in viva if o.ms < muere * 1000 or (vuelve and o.ms >= fin * 1000)]
    conexiones = [Conexion(M - 21, muere + 0.5), Conexion(fin - 5)] if como == "corte" else [Conexion(M - 21)]
    await _corre(monkeypatch, conn, que, Mercado(viva, [Conexion(M - 21)]), Mercado(otra, conexiones), M + 890, cada_rt=5.0)
    for paso, borde in ((5, 5), (60, 60)):
        hay = await filas(conn, que, paso)
        ventanas = [t for m, t in hay if m == "SOL"]
        muertas = [t for t in ventanas if t + paso > muere and t < fin]
        assert len(muertas) > 600 / paso - 3
        assert [t for t in muertas if "combined" in hay["SOL", t] and "bybit" not in hay["SOL", t]] == []
        assert [t for t in muertas if "bybit" in hay["SOL", t] and t < fin - borde] == ([M] if paso == 60 else [])
        assert all("combined" in hay["SOL", t] for t in ventanas if t + paso <= muere)
        assert any(t > fin and "combined" in hay["SOL", t] for t in ventanas) == vuelve


@pytest.mark.parametrize("que", QUE)
async def test_la_prueba_que_llega_tarde_escribe_el_mismo_total(que, conn, monkeypatch):
    """SOL callada en Bybit del :05 al :15; BTC, por esa conexion, vuelve a operar a tiempo o 40 s despues."""
    dos = []
    for vuelve in (15.5, 55.0):
        await _limpia(conn)
        escritos = {}

        def al_escribir(sql, registros, escritos=escritos):
            if "_realtime" in sql and "'combined'" in sql:
                for r in registros:
                    if r[2]:
                        escritos.setdefault((r[0][:3], int(r[1].timestamp())), time.time())

        otra = _latido("BTC", hasta=9.9) + _latido("BTC", desde=vuelve, hasta=70) + _latido("SOL", hasta=5)
        await _corre(monkeypatch, conn, que, Mercado(_latido("SOL", hasta=70), [Conexion(M - 21)]), Mercado(otra, [Conexion(M - 21)]),
                     M + 90, al_escribir=al_escribir)
        dos.append({t: f for (m, t), f in (await filas(conn, que, 5)).items() if m == "SOL" and t <= M + 10})
        assert M + vuelve + (0 if vuelve > 16 else -1) <= escritos["SOL", M + 10] <= M + vuelve + 5
    assert dos[0] == dos[1]
    assert set(dos[0][M + 10]) == {"binance", "combined"}


@pytest.mark.parametrize("que", QUE)
async def test_el_minuto_tambien_espera_su_prueba(que, conn, monkeypatch):
    """SOL no se opera en Bybit en todo el minuto. Bybit se lee con 100 s de retraso y calla del :50 al :100 siguientes: la prueba
    llega 140 s despues de acabar el minuto, cuando el de Binance ya esta escrito (125 s de gracia)."""
    otra = _latido("SOL", hasta=0) + _latido("BTC", hasta=50) + _latido("BTC", desde=100, hasta=170)
    escritos = []

    def al_escribir(sql, registros):
        if "'1min'" in sql and "'combined'" in sql:
            escritos.extend(time.time() for r in registros if r[0][:3] == "SOL" and r[1].timestamp() == M and r[2])

    c = await _corre(monkeypatch, conn, que, Mercado(_latido("SOL", hasta=170), [Conexion(M - 21)]),
                     Mercado(otra, [Conexion(M - 21)], lambda _o: 100.0), M + 300, al_escribir=al_escribir)
    minuto = (await filas(conn, que, 60))["SOL", M]
    assert set(minuto) == {"binance", "combined"} and minuto["combined"] == minuto["binance"]
    assert minuto["binance"][2:] == (60, 60) and M + 200 < escritos[0] <= M + 207
    assert not c.modulo.ESCUCHA["bybit"]._mudas


@pytest.mark.parametrize("que", QUE)
@pytest.mark.parametrize("oyo", [True, False])
async def test_al_parar_el_minuto_cerrado_lleva_su_total_si_ya_habia_prueba(que, oyo, conn, monkeypatch):
    otra = _latido("SOL", hasta=-5) + _latido("BTC", hasta=70 if oyo else 60)
    await _corre(monkeypatch, conn, que, Mercado(_latido("SOL", hasta=70), [Conexion(M - 21)]), Mercado(otra, [Conexion(M - 21)]),
                 M + 100, reinicios=[M + 68.0])
    minuto = (await filas(conn, que, 60))["SOL", M]
    assert minuto["binance"][2:] == (60, 60)
    assert ("combined" in minuto) is oyo


@pytest.mark.parametrize("que", QUE)
async def test_sin_silencios_y_con_uno_repetido_la_base_no_cambia_una_fila(que, conn, monkeypatch):
    """Con los dos operando en cada ventana, el total es el que daba la sentencia de antes, columna a columna."""
    ops = {m: cinta(random.Random(i), M - 20, M + 60, {x: 4.0 for x in MONEDAS}) for i, m in enumerate(MERCADOS)}
    await _corre(monkeypatch, conn, que, *(Mercado(ops[m], [Conexion(M - 21)]) for m in MERCADOS), M + 260)
    for paso in (5, 60):
        tabla = TABLAS[que, paso]
        extra = "covered_seconds" if paso == 60 else "last_event_ms"
        suma = ("CASE WHEN COUNT(covered_seconds)=COUNT(*) THEN MIN(covered_seconds) END" if paso == 60 else "MAX(last_event_ms)")
        sobra = await conn.fetch(
            f"""WITH v AS (SELECT ts,symbol,SUM(buy_vol_usd) b,SUM(sell_vol_usd) s,SUM(trade_count)::integer n,{suma} x
                 FROM {tabla} WHERE exchange IN ('binance','bybit') GROUP BY ts,symbol HAVING COUNT(DISTINCT exchange)=2),
              c AS (SELECT ts,symbol,buy_vol_usd b,sell_vol_usd s,trade_count n,{extra} x FROM {tabla} WHERE exchange='combined')
              (SELECT * FROM v EXCEPT SELECT * FROM c) UNION ALL (SELECT * FROM c EXCEPT SELECT * FROM v)""")
        assert sobra == []


async def test_un_volcado_que_falla_no_pierde_el_total_que_esperaba(conn, monkeypatch):
    """La base falla justo cuando llega la prueba tardia: el total sale en el volcado siguiente."""
    for que in QUE:
        await _limpia(conn)
        fallos = []

        def al_escribir(sql, registros, fallos=fallos):
            if "'combined'" in sql and any(len(r) == 3 and r[2] for r in registros) and len(fallos) < 2:
                fallos.append(time.time())
                raise asyncpg.QueryCanceledError("la base no contesta")

        otra = _latido("BTC", hasta=9.9) + _latido("BTC", desde=40, hasta=70) + _latido("SOL", hasta=5)
        await _corre(monkeypatch, conn, que, Mercado(_latido("SOL", hasta=70), [Conexion(M - 21)]), Mercado(otra, [Conexion(M - 21)]),
                     M + 90, al_escribir=al_escribir)
        hay = await filas(conn, que, 5)
        assert len(fallos) == 2 and all("combined" in hay["SOL", t] for t in range(M + 5, M + 60, 5))


@pytest.mark.parametrize("que", QUE)
async def test_lo_que_llega_tarde_al_tiempo_real_no_es_silencio(que, conn, monkeypatch):
    """Bybit se lee con 20 s de retraso: sus operaciones estan en el minuto y no en los 5 s. Ahi no hay cero que valga."""
    ops = _latido("SOL") + _latido("BTC")
    await _corre(monkeypatch, conn, que, Mercado(ops, [Conexion(M - 21)]), Mercado(ops, [Conexion(M - 21)], lambda _o: 20.0), M + 260)
    assert not [k for k, f in (await filas(conn, que, 5)).items() if "combined" in f]
    minutos = await filas(conn, que, 60)
    assert minutos["SOL", M]["combined"][2] == 120


@pytest.mark.parametrize("que", QUE)
async def test_lo_que_suelta_el_tope_de_memoria_no_es_silencio(que, conn, monkeypatch):
    modulo = ws if que == "spot" else sc
    almacen = ws.BucketStore() if que == "spot" else sc.TradeStore()
    simbolo = "SOL" if que == "spot" else "SOLUSDT_PERP.A"
    monkeypatch.setattr(time, "time", lambda: M + 20.0)
    for e in modulo.ESCUCHA.values():
        e.corte()
    modulo.ESCUCHA["bybit"].oye(simbolo, (M - 11) * 1000)
    for s in range(-10, 19):
        await almacen.add(simbolo, "binance", (M + s) * 1000, 100.0, 1.0, True)
        modulo.ESCUCHA["binance"].oye(simbolo, (M + s) * 1000)
        modulo.ESCUCHA["bybit"].oye("BTC", (M + s) * 1000)
    fotos = await almacen.realtime_snapshot()
    ventana = (simbolo, M + 5)
    assert (await almacen.callados("realtime", fotos))[ventana] == ["bybit"]
    await almacen.add(simbolo, "bybit", (M + 7) * 1000, 100.0, 1.0, True)
    assert ventana not in await almacen.callados("realtime", fotos)
    for _ in range(40):  # el tope por clave suelta la ventana de Bybit antes de escribirla
        almacen.realtime[(simbolo, "bybit", M + 1000 + _ * 5)] = next(iter(almacen.realtime.values()))
    await almacen.prune()
    assert (simbolo, "bybit", M + 5) not in almacen.realtime
    assert ventana not in await almacen.callados("realtime", fotos)


# ------------------------------------------------------------------------------------------- los bordes de la prueba
def _oida(*cosas) -> Escucha:
    e = Escucha("bybit")
    for c in cosas:
        if c == "corte":
            e.corte()
        else:
            e.oye(c[0], round((M + c[1]) * 1000))
    return e


@pytest.mark.parametrize(("cosas", "calla"), [
    ([], False),  # nadie ha oido nada
    (["corte"], False),
    (["corte", ("BTC", -5)], False),  # no ha vuelto a hablar
    (["corte", ("SOL", -9), ("BTC", -5), ("BTC", 6)], True),
    (["corte", ("SOL", -9), ("BTC", -5), ("BTC", 5.999)], False),  # la otra moneda, a menos de lo que se cruzan
    (["corte", ("SOL", -5), ("SOL", 5)], True),  # una suya prueba sin holgura, y justo en el borde ya es de la siguiente
    (["corte", ("SOL", -5), ("SOL", 4.999)], False),
    (["corte", ("BTC", -1), ("BTC", 9)], False),  # la primera oida toca el borde: en ese milisegundo pudo haber otra
    (["corte", ("BTC", -1), ("SOL", -0.001), ("BTC", 9)], True),  # una suya, antes del borde, si lo prueba
    (["corte", ("SOL", -9), ("BTC", -5), "corte", ("BTC", 9)], False),  # un corte dentro
    (["corte", ("SOL", -9), ("BTC", -5), ("BTC", 6), "corte", ("BTC", 9)], True),  # el corte, despues
    (["corte", ("BTC", 6), ("SOL", -9), ("BTC", -5), ("BTC", 9)], False),  # desordenada: la primera leida es de despues
    (["corte", ("SOL", -9), ("BTC", -5), ("BTC", 9), ("BTC", 9), ("BTC", 6)], True),  # repetidas y desordenadas: no quitan la prueba
    (["corte", ("SOL", -9), ("BTC", -5), ("BTC", 55)], True),
    (["corte", ("SOL", -9), ("BTC", -5), ("BTC", 55.001)], False),  # ha callado de mas la conexion entera
])
def test_los_bordes_de_la_prueba(cosas, calla):
    assert oido.se_oyo_entero(M, M + 5, _oida(*cosas).dudas("SOL")) is calla


def _con_btc(*cosas, desde=-200, hasta=60) -> Escucha:
    """BTC no para de hablar por esa conexion; las otras, cuando se dice."""
    btc = [("BTC", s) for s in range(desde, hasta, 10)]
    return _oida("corte", *sorted([*btc, *cosas], key=lambda c: c[1]))


@pytest.mark.parametrize(("cosas", "desde", "calla"), [
    ([("SOL", -175)], 0, True),  # lo ultimo suyo, 180 s justos antes de que la ventana acabe
    ([("SOL", -175.001)], 0, False),
    ([("SOL", -175)], 5, False),  # y la ventana siguiente ya no
    ([], 0, False),  # por esta conexion no se ha oido nunca
    ([("SOL", -175.001), ("SOL", 7)], 0, False),  # que vuelva no arregla las de en medio
    ([("SOL", -175), ("SOL", 7)], 0, True),
    ([("SOL", -175.001), ("SOL", 7)], 10, True),  # y desde que vuelve, otra vez silencio
    ([("SOL", -175.001), ("SOL", 7), ("SOL", 7), ("SOL", -3)], 10, True),  # repetida y desordenada
    ([("ETH", -1), ("SOL", -175.001)], 0, False),  # que hable otra no vale por ella
])
def test_la_moneda_que_lleva_180_s_sin_operar_no_prueba_que_callaba(cosas, desde, calla):
    assert oido.se_oyo_entero(M + desde, M + desde + 5, _con_btc(*cosas).dudas("SOL")) is calla


def test_tras_un_corte_el_plazo_de_la_moneda_empieza_cuando_vuelve_a_oirse():
    def calla(desde, *cosas):
        e = _oida("corte", ("SOL", -20), ("BTC", -10), ("BTC", 6), "corte", ("BTC", 11), *cosas)
        return oido.se_oyo_entero(M + desde, M + desde + 5, e.dudas("SOL"))
    assert calla(0, ("BTC", 40))  # antes del corte, por la conexion de antes
    assert not calla(15, ("BTC", 40))  # despues, SOL no ha hablado por la nueva
    assert not calla(15, ("SOL", 21), ("BTC", 40))
    assert calla(25, ("SOL", 21), ("BTC", 40))
    # una conexion entera sin una suya, y otra detras
    assert not calla(15, ("BTC", 30), "corte", ("BTC", 41), ("SOL", 42), ("BTC", 60))
    # el plazo que se cumplio antes del corte sigue cumplido despues
    e = _oida("corte", ("SOL", -176), *(("BTC", s) for s in range(-170, 20, 10)), "corte", ("SOL", 21), ("BTC", 40))
    assert not oido.se_oyo_entero(M, M + 5, e.dudas("SOL")) and oido.se_oyo_entero(M - 5, M, e.dudas("SOL"))


@pytest.mark.parametrize("que", QUE)
async def test_una_moneda_que_muere_sola_deja_de_tener_total_a_los_180_s(que, conn, monkeypatch):
    """En Bybit, SOL deja de llegar del :00 al :600 y BTC sigue por la misma conexion: 180 s de ceros como mucho, y no diez minutos."""
    otra = _latido("BTC", hasta=700) + _latido("SOL", hasta=0) + _latido("SOL", desde=600, hasta=700)
    await _corre(monkeypatch, conn, que, Mercado(_latido("SOL", hasta=700, cada=2.0), [Conexion(M - 21)]),
                 Mercado(otra, [Conexion(M - 21)]), M + 900, cada_rt=5.0)
    for paso, ultima in ((5, M + 170), (60, M + 60)):  # lo ultimo de SOL es de M - 1: la ventana que acaba en M + 180 ya no
        hay = await filas(conn, que, paso)
        dentro = [t for m, t in hay if m == "SOL" and M <= t < M + 600]
        assert len(dentro) == 600 // paso and all("bybit" not in hay["SOL", t] for t in dentro)
        assert max(t for t in dentro if "combined" in hay["SOL", t]) == ultima
        assert all("combined" in hay["SOL", t] for t in dentro if t <= ultima)
        assert all("combined" in hay["SOL", t] for m, t in hay if m == "SOL" and M + 600 <= t < M + 690 // paso * paso)


def test_una_tirada_de_esa_moneda_no_deja_decir_que_callaba(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: M + 130.0)
    e = _oida("corte", ("SOL", -9), ("ETH", -9), ("BTC", -5), ("BTC", 9))
    e.tira("ETH", "100", "1", (M + 2) * 1000)
    assert oido.se_oyo_entero(M, M + 5, e.dudas("SOL")) and not oido.se_oyo_entero(M, M + 5, e.dudas("ETH"))
    e.tira(None, None, None, (M + 2) * 1000)  # de no se sabe cual: de todas
    assert not oido.se_oyo_entero(M, M + 5, e.dudas("SOL"))


def test_el_rato_mudo_no_quita_segundos_al_minuto():
    """Es una duda para el cero de otro, no un corte: covered_seconds se cuenta como en LR10-S."""
    e = _oida("corte", ("BTC", -5), ("BTC", 90))
    assert not oido.se_oyo_entero(M, M + 60, e.dudas("BTC"))
    assert oido.segundos_cubiertos(M, M - 100, cortes=e.cortes("BTC")) == 60


def test_la_espera_acaba(monkeypatch):
    """Una ventana cuya prueba ya no puede llegar deja de esperar, y la memoria no crece con una bolsa muerta."""
    reloj = [M + 8.0]
    monkeypatch.setattr(time, "time", lambda: reloj[0])
    t = oido.Totales(5)
    e = {"binance": _oida("corte", ("SOL", -5), ("SOL", 9)), "bybit": _oida("corte", ("SOL", -9), ("BTC", -5))}
    fotos = [(("SOL", "binance", M), None)]
    memoria = {("SOL", "binance", M)}
    assert t.callados(fotos, memoria, e) == {} and t.espera
    reloj[0] = M + 5 + oido.ESPERA_PRUEBA_S - 0.001
    assert t.callados([], {}, e) == {} and t.espera
    e["bybit"].oye("BTC", (M + 20) * 1000)
    assert t.callados([], {}, e) == {("SOL", M): ["bybit"]} and t.espera  # hasta que la base lo confirme
    assert t.callados([], {}, e) == {("SOL", M): ["bybit"]}
    t.sumadas({("SOL", M): ["bybit"]})
    assert not t.espera and t.callados([], {}, e) == {}
    t.callados(fotos, memoria, {**e, "bybit": _oida("corte")})
    reloj[0] = M + 5 + oido.ESPERA_PRUEBA_S
    t.callados([], {}, {**e, "bybit": _oida("corte")})
    assert not t.espera


def test_con_los_dos_en_la_memoria_no_hay_callado(monkeypatch):
    monkeypatch.setattr(time, "time", lambda: M + 8.0)
    e = {m: _oida("corte", ("SOL", -9), ("BTC", -5), ("BTC", 9)) for m in MERCADOS}
    claves = [("SOL", m, M) for m in MERCADOS]
    assert oido.Totales(5).callados([(claves[0], None)], set(claves), e) == {}
    assert oido.Totales(5).callados([(claves[0], None)], {claves[0]}, e) == {("SOL", M): ["bybit"]}
    assert math.isfinite(oido.ESPERA_PRUEBA_S)


# ------------------------------------------------------------------------------------------- repone-spot, sobre un total con callado
@pytest.mark.parametrize("cubiertos", [23, 60])
@pytest.mark.parametrize("con_total", [True, False])
def test_reponer_el_mercado_que_opero_rehace_el_total_en_que_el_otro_callaba(tmp_path, cubiertos, con_total, request):
    """El minuto en calma de Bybit, con el de Binance corto: al reponerlo cambia tambien la suma. Donde no habia total, sigue sin haberlo."""
    request.getfixturevalue("a_mano")

    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, [CALMA])
            ts = _hora_de(b.dia, CALMA)  # del minuto de Binance no llego nada, y cada fila dice los segundos que dice
            await spot_trades_agg.escribe_minuto(b.c, [(ts, "BTC", "binance", 1, "1min", *[0.0] * 8, 0, cubiertos)], [("BTC", ts)],
                                                 {("BTC", ts): ["bybit"]} if con_total else None)
            antes = await todo(b.c)

            async def hay() -> dict:
                return {f["exchange"]: tuple(f)[1:] for f in await b.c.fetch(
                    "SELECT exchange, buy_vol_usd, sell_vol_usd, trade_count, covered_seconds FROM spot_trades_agg WHERE ts=$1", ts)}

            assert await hay() == {m: (0, 0, 0, cubiertos) for m in ("binance", *(["combined"] if con_total else []))}
            assert await repone(b) == 0
            hecha, de_la_cinta = await hay(), [o for o in ops_de("binance", b.dia) if o[0] // 60_000 % 1440 == CALMA]
            assert hecha["binance"][2:] == (len(de_la_cinta), 60)
            assert sum(hecha["binance"][:2]) == pytest.approx(sum(precio * cantidad for _, precio, cantidad, _ in de_la_cinta))
            assert set(hecha) == ({"binance", "combined"} if con_total else {"binance"})
            if con_total:
                assert hecha["combined"] == hecha["binance"]
            await b.deshace()
            assert await todo(b.c) == antes
    asyncio.run(corre())

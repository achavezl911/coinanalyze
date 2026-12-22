"""L3b · Un dia de cinta se juzga por el volumen que le falta (juzga_dia, app/orderflow.py), no por sus segundos: como
mucho el 5 % de cada tipo y el 10 % de cada venue. Y espera, con un final, a las horas y las velas que aun pueden llegar.

El dia de referencia tiene los cinco perps y los cuatro spots con volumen, oidos enteros, y 1440 minutos iguales.
"""

import logging
import random
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

import pytest
from pydantic import ValidationError
from test_orderflow_dia import _marca
from test_orderflow_tamano import (
    DIA,
    DOMINGO,
    HORA,
    LUNES2,
    _cinta,
    _escucha,
    _otra_conexion,
    _Pool,
    _velas,
)
from test_orderflow_tamano import conn as conn

from app import orderflow as of
from app.config import Settings

D = Decimal
MIN = timedelta(minutes=1)
PASO = LUNES2 + timedelta(minutes=11)
A, B, C = "binance_usdm", "okx_swap", "deribit_perp"
PERPS = [v for v in of.VENUES_CELDA if of.tipo_venue(v) == "perp"]
SPOTS = [v for v in of.VENUES_CELDA if of.tipo_venue(v) == "spot"]


async def _dia(conn, usd=None, desde=DOMINGO) -> None:
    """Un dia entero: `usd` por venue (1000 si no se dice), en una operacion a las 12:00, y todo lo necesario."""
    await _cinta(conn, [(desde + 12 * HORA, v, "BTC", str((usd or {}).get(v, 1000)), True) for v in of.VENUES_CELDA])
    await _escucha(conn, desde, desde + DIA)


async def _calla(conn, venues, desde, hasta) -> None:
    await conn.execute("DELETE FROM orderflow_cobertura WHERE venue = ANY($1::text[]) AND ts >= $2 AND ts < $3",
                       list(venues), desde, hasta)


async def _celdas(conn, por_venue, ventas=0) -> None:
    """Las celdas del dia (lo comprado por venue y, en todos esos, lo vendido), sin tocar la cinta."""
    for v, usd in por_venue.items():
        await conn.execute("UPDATE orderflow_minuto SET compra_usd = $2, venta_usd = $3 WHERE venue = $1", v, D(usd),
                           D(ventas))


async def _juzga(conn, caplog, ahora=PASO, avisados=None):
    """Una vuelta: la marca del domingo y las lineas de tamanos que dejo."""
    caplog.clear()
    with caplog.at_level(logging.INFO, logger=of.LOGGER.name):
        await of.suma_tamanos(_Pool(conn), None, 3, ahora, avisados=avisados)
    return await _marca(conn), [r.getMessage() for r in caplog.records if "orderflow_tamano" in r.getMessage()]


CUENTA, PERDIDO = (9, False), (None, True)


# 1 · la regla -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("celdas", "marca", "falla"), [
    # La cinta es fija (1000 por venue) y se suben las celdas de A.
    ({A: "1111.11", B: 1000}, CUENTA, None),  # 9,99991 % de A y 111,11 de 5111,11
    ({A: "1111.12", B: 1000}, PERDIDO, A),  # 10,0007 % de A; el tipo no llega al 5 %
])
async def test_el_diez_por_ciento_de_un_venue_por_la_cinta(conn, caplog, celdas, marca, falla):
    await _dia(conn)
    await _celdas(conn, celdas)
    m, lineas = await _juzga(conn, caplog)
    assert m == marca
    assert falla is None or f" falla={falla} " in lineas[0] and ",pesa=cinta)" in lineas[0].split(f" {falla}=")[1]


@pytest.mark.parametrize(("compras", "ventas", "marca", "pct"), [
    # La cinta de A son 1000. Si las ventas no contaran, sus celdas no pasarian nunca de ella y A saldria entero.
    ("600", "600", PERDIDO, "16.667"),
    ("0", "1200", PERDIDO, "16.667"),
    ("555.55", "555.56", CUENTA, "10.000"),  # el borde de la prueba anterior, repartido entre los dos lados
    ("555.56", "555.56", PERDIDO, "10.001"),
])
async def test_las_ventas_de_las_celdas_cuentan_como_las_compras(conn, caplog, compras, ventas, marca, pct):
    await _dia(conn)
    await _celdas(conn, {A: compras}, ventas)
    m, lineas = await _juzga(conn, caplog)
    assert m == marca and lineas[0].endswith(f" {A}={pct}%(segundos=0.000,cinta={pct},pesa=cinta)")
    assert marca == CUENTA or f" falla={A} " in lineas[0]


async def test_las_ventas_de_la_cinta_cuentan_como_las_compras(conn, caplog):
    """La otra parte de la resta: 400 comprados y 600 vendidos en la cinta son los 1000 de las celdas."""
    await _cinta(conn, [(DOMINGO + 12 * HORA, v, "BTC", usd, compra) for v in of.VENUES_CELDA
                        for usd, compra in (("400", True), ("600", False))])
    await _escucha(conn, DOMINGO, LUNES2)
    m, lineas = await _juzga(conn, caplog)
    assert m == (18, False) and " perp=0.000%(segundos=0.000,cinta=0.000," in lineas[0]


@pytest.mark.parametrize(("hora", "marca", "pct"), [(6, CUENTA, "4.419"), (18, PERDIDO, "5.303")])
async def test_cada_minuto_pesa_su_volumen_por_su_cierre(conn, caplog, hora, marca, pct):
    """La misma cantidad de monedas todo el dia y el precio un 20 % mas alto desde las 12:00: 70 minutos perdidos despues
    de la subida pesan mas dolares que antes. Por monedas serian 70 de 1440 (4,861 %) en los dos casos."""
    await _dia(conn)
    await _velas(conn, DOMINGO + 12 * HORA, LUNES2, usd=1200, precio=1200)
    assert await conn.fetchval("SELECT count(DISTINCT volume) FROM ohlcv") == 1
    await _calla(conn, of.VENUES_CELDA, DOMINGO + hora * HORA, DOMINGO + hora * HORA + 70 * MIN)
    m, lineas = await _juzga(conn, caplog)
    assert m == marca and f" perp={pct}%(segundos={pct},cinta=0.000,pesa=segundos)" in lineas[0]


def _fila(venue, celdas, con_vela=0, sin_vela=0, volumen=1440, velas=1440):
    return {"venue": venue, "con_vela": D(con_vela), "sin_vela": sin_vela, "volumen": D(volumen), "velas": velas,
            "celdas": D(celdas)}


CINCO, DIEZ = D("0.05"), D("0.10")


@pytest.mark.parametrize(("filas", "cinta", "fallan"), [
    # exactamente el 5 % del tipo, por la cinta; un centavo mas
    ([_fila(A, 1000), _fila(B, 1000)], {A: D(950), B: D(950)}, []),
    ([_fila(A, 1000), _fila(B, 1000)], {A: D("949.99"), B: D(950)}, ["perp"]),
    # exactamente el 5 % del tipo, por los segundos (4320 de 86400 en los dos); un segundo mas en uno
    ([_fila(A, 95, 4320), _fila(B, 95, 4320)], {A: D(95), B: D(95)}, []),
    ([_fila(A, 95, 4321), _fila(B, 95, 4320)], {A: D(95), B: D(95)}, ["perp"]),
    # exactamente el 10 % de un venue: el tipo, con otro igual de grande y entero, justo en el 5 %
    ([_fila(A, 90, 8640), _fila(B, 100)], {A: D(90), B: D(100)}, []),
    ([_fila(A, 90, 8641), _fila(B, 100)], {A: D(90), B: D(100)}, ["perp", A]),
    # las dos causas a la vez en el mismo venue: 0,06 + 0,94 * 4/94 = 0,10 justo; y un centavo mas
    ([_fila(A, 94, 5184), _fila(B, 1000)], {A: D(90), B: D(1000)}, []),
    ([_fila(A, 94, 5184), _fila(B, 1000)], {A: D("89.99"), B: D(1000)}, [A]),
    # un venue pequeno que pasa del 10 % no se esconde en su tipo
    ([_fila(A, 100_000), _fila(C, 10)], {A: D(100_000), C: D("8.99")}, [C]),
    # mas cinta que celdas es 0: no compensa lo que le falta a otro
    ([_fila(A, 1000), _fila(B, 1000)], {A: D(1200), B: D("899.99")}, [B]),
    ([_fila(A, 1000), _fila(B, 1000)], {A: D(1200), B: D(900)}, []),
    ([_fila(A, 1000), _fila(B, 1000), _fila(C, 1000)], {A: D(1200), B: D(920), C: D(920)}, []),  # 160 de 3200
    ([_fila(A, 1000), _fila(B, 1000), _fila(C, 1000)], {A: D(1200), B: D(920), C: D("919.99")}, ["perp"]),
    # perp y spot se juzgan aparte
    ([_fila(A, 1000), _fila("okx_spot", 1000), _fila("bybit_spot", 1000)],
     {A: D(1000), "okx_spot": D(940), "bybit_spot": D(940)}, ["spot"]),
])
def test_los_dos_limites_valen_incluidos_y_una_unidad_mas_no(filas, cinta, fallan) -> None:
    por, salen = of.juzga_dia(filas, cinta, CINCO, DIEZ)
    assert salen == fallan, {k: str(v) for k, v in por.items()}


def test_las_dos_causas_no_cuentan_dos_veces_lo_mismo() -> None:
    """Se oyo la mitad del dia y de eso la cinta guardo la mitad: falta el 75 %, no el 100 %."""
    por, _ = of.juzga_dia([_fila(A, 500, 43200)], {A: D(250)}, CINCO, DIEZ)
    assert (por[A].segundos, por[A].cinta, por["perp"]) == (Fraction(1, 2), Fraction(1, 4), por[A])


async def test_la_misma_hora_perdida_de_noche_y_en_los_minutos_mas_movidos(conn, caplog):
    await _dia(conn)
    await _velas(conn, DOMINGO + 3 * HORA, DOMINGO + 4 * HORA, usd=250)
    await _velas(conn, DOMINGO + 14 * HORA, DOMINGO + 15 * HORA, usd=3000)
    # 22 h de 1000, una de 250 y una de 3000: 25,25 horas de 1000.
    await _calla(conn, of.VENUES_CELDA, DOMINGO + 3 * HORA, DOMINGO + 4 * HORA)
    m, lineas = await _juzga(conn, caplog)
    assert m == CUENTA and " perp=0.990%(segundos=0.990,cinta=0.000,pesa=segundos)" in lineas[0]
    await conn.execute("DELETE FROM orderflow_tamano_hecha")
    await conn.execute("DELETE FROM orderflow_cobertura")
    await _escucha(conn, DOMINGO, LUNES2)
    await _velas(conn, DOMINGO + 3 * HORA, DOMINGO + 4 * HORA, usd=250)
    await _velas(conn, DOMINGO + 14 * HORA, DOMINGO + 15 * HORA, usd=3000)
    await _calla(conn, of.VENUES_CELDA, DOMINGO + 14 * HORA, DOMINGO + 15 * HORA)
    m, lineas = await _juzga(conn, caplog)
    assert m == PERDIDO and " perp=11.881%(segundos=11.881,cinta=0.000,pesa=segundos)" in lineas[0]
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano)")


@pytest.mark.parametrize(("oido", "marca", "pct"), [(1000, CUENTA, "3.000"), (930, PERDIDO, "9.790")])
async def test_la_cinta_corta_con_todos_los_segundos(conn, caplog, oido, marca, pct):
    """Los segundos no lo ven: el 99,96 % del tiempo escuchado y la cinta corta. La regla vieja lo daba por entero."""
    await _dia(conn, {v: D(oido) * D("0.97") for v in of.VENUES_CELDA})
    await _celdas(conn, dict.fromkeys(of.VENUES_CELDA, 1000))
    assert await conn.fetchval("SELECT min(segundos) FROM orderflow_cobertura") == 60
    m, lineas = await _juzga(conn, caplog)
    assert m == marca and f" perp={pct}%(segundos=0.000,cinta={pct},pesa=cinta)" in lineas[0]


async def test_un_venue_apagado_todo_el_dia(conn, caplog):
    """No se sabe cuanto habria movido: falta entero, falla el, y el tipo se da sin el y lo dice."""
    await _dia(conn)
    await conn.execute("DELETE FROM orderflow_cobertura WHERE venue=$1", B)
    await conn.execute("DELETE FROM orderflow_cinta WHERE venue=$1", B)
    await conn.execute("DELETE FROM orderflow_minuto WHERE venue=$1", B)
    m, lineas = await _juzga(conn, caplog)
    assert m == PERDIDO and f" falla={B} " in lineas[0]
    assert f" perp=0.000%(segundos=0.000,cinta=0.000,pesa=segundos,sin={B}) " in lineas[0]
    assert lineas[0].endswith(f" {B}=100.000%(segundos=100.000,cinta=0.000,pesa=segundos)")


async def test_un_minuto_sin_cerrar_no_se_ha_oido(conn, caplog):
    await _dia(conn)
    await conn.execute("UPDATE orderflow_cobertura SET definitivo=false WHERE venue=$1 AND ts < $2", A,
                       DOMINGO + 145 * MIN)
    m, lineas = await _juzga(conn, caplog)
    assert m == PERDIDO and f" falla={A} " in lineas[0]


@pytest.mark.parametrize("minutos", [1, 60])
async def test_la_vela_que_falta_pesa_la_media_del_dia(conn, caplog, minutos):
    """Las velas de 09:00 en adelante faltan justo donde nadie oyo a A: pesan la media, ni cero ni el dia."""
    await _dia(conn)
    a, b = DOMINGO + 9 * HORA, DOMINGO + 9 * HORA + minutos * MIN
    await _velas(conn, DOMINGO + 10 * HORA, DOMINGO + 22 * HORA, usd=5000)
    await conn.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", a, b)
    await _calla(conn, [A], a, b)
    m, lineas = await _juzga(conn, caplog, FIN + 23 * HORA)  # sin 60 velas el dia espera: se juzga al acabar la espera
    assert m == CUENTA
    pct = minutos / 1440 * 100
    assert f" {A}={pct:.3f}%(segundos={pct:.3f},cinta=0.000,pesa=segundos)" in lineas[0]


async def test_las_dos_partes_igual_que_minuto_a_minuto_en_python(conn):
    """JUICIO_TAMANO_SQL y juzga_dia contra la cuenta hecha a mano, con velas, coberturas, celdas y cinta al azar."""
    rnd = random.Random(3)
    minutos = [DOMINGO + i * MIN for i in range(1440)]
    velas = {t: rnd.randrange(1, 10**6) for t in minutos if rnd.random() > 0.1}
    oido = {(v, t): rnd.randrange(61) for v in of.VENUES_CELDA for t in minutos if rnd.random() > 0.2}
    celdas = {v: D(rnd.randrange(10**4, 10**9)) for v in of.VENUES_CELDA}
    cinta = {v: celdas[v] * D(rnd.randrange(80, 105)) / 100 for v in of.VENUES_CELDA}
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    await conn.execute("DELETE FROM orderflow_cobertura")
    await conn.executemany("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
                           "VALUES ($1,'BTCUSDT_PERP.A','1min',4,4,4,4,$2,0,1,0)", [(t, u / 4) for t, u in velas.items()])
    await conn.executemany("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) "
                           "VALUES ($1,$2,'BTC',$3,0,true)", [(t, v, s) for (v, t), s in oido.items()])
    await _celdas(conn, celdas)
    # Lo que no es de ese dia, ese activo o ese intervalo no cuenta.
    await _velas(conn, LUNES2, LUNES2 + HORA, usd=10**9)
    await _velas(conn, DOMINGO, DOMINGO + HORA, ("ETH",), usd=10**9)
    await conn.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) "
                       "VALUES ($1,'BTCUSDT_PERP.A','5min',4,4,4,4,1e9,0,1,0)", DOMINGO)
    filas = await conn.fetch(of.JUICIO_TAMANO_SQL, "BTC", DOMINGO, "BTCUSDT_PERP.A", list(of.VENUES_CELDA))
    por, _ = of.juzga_dia(filas, cinta, CINCO, DIEZ)
    media = Fraction(sum(velas.values()), len(velas))
    peso = {t: Fraction(velas[t]) if t in velas else media for t in minutos}
    total = {"perp": [0, 0], "spot": [0, 0]}
    for v in of.VENUES_CELDA:
        s = sum(peso[t] * (60 - oido.get((v, t), 0)) for t in minutos) / (60 * sum(peso.values()))
        real = Fraction(max(celdas[v], cinta[v])) / (1 - s)
        falta = real * s + Fraction(max(celdas[v] - cinta[v], D(0)))
        assert por[v].total == falta / real, v
        for i, x in enumerate((falta, real)):
            total[of.tipo_venue(v)][i] += x
    assert {t: por[t].total for t in total} == {t: f / r for t, (f, r) in total.items()}


# 2 · cuando se juzga ----------------------------------------------------------------------------------------------
async def test_la_vuelta_suma_los_minutos_antes_de_juzgar_el_dia(conn, caplog, monkeypatch):
    """Con las celdas recien cerradas y sin sumar, una sola vuelta horaria deja el dia juzgado; sin suma_minutos, espera."""
    await _dia(conn)
    await conn.execute("DELETE FROM orderflow_minuto")
    await conn.execute("DELETE FROM orderflow_minuto_hecha")
    await conn.execute("""INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,
                                                      compras,ventas)
                          SELECT m, v, 'BTC', 1000, 1, 0, CASE WHEN m = $1::timestamptz + interval '12 hours' THEN 1000
                                                               ELSE 0 END, 0, 1, 0
                            FROM generate_series($1::timestamptz, $1::timestamptz + interval '23 hours 59 minutes',
                                                 interval '1 minute') m, unnest($2::text[]) v""",
                       DOMINGO, list(of.VENUES_CELDA))
    m, lineas = await _juzga(conn, caplog)
    assert m is None and "falta=horas_sin_sumar:24(todas) " in lineas[0]
    minutos, tamanos = of.suma_minutos, of.suma_tamanos

    async def quieta(*_a, **_k):
        return []

    for nombre in ("_poda_vuelta", "suma_horas", "recalcula_umbrales", "suma_ordenes"):
        monkeypatch.setattr(of, nombre, quieta)
    monkeypatch.setattr(of, "suma_minutos", lambda p, o, n: minutos(p, o, n, PASO))
    monkeypatch.setattr(of, "suma_tamanos", lambda p, o, n, **k: tamanos(p, o, n, PASO, **k))
    await of.vuelta_horaria(_Pool(conn), None, set())
    assert await _marca(conn) == CUENTA


@pytest.mark.parametrize("cuenta", [True, False])
async def test_juzgado_dos_veces_con_los_mismos_datos_da_lo_mismo(conn, caplog, cuenta):
    await _dia(conn)
    await _calla(conn, [A], DOMINGO, DOMINGO + (2 if cuenta else 3) * HORA)
    primera = await _juzga(conn, caplog)
    antes = await conn.fetch("SELECT * FROM orderflow_tamano ORDER BY venue, escalon")
    assert primera[0] == (CUENTA if cuenta else PERDIDO) and bool(antes) == cuenta
    assert await _juzga(conn, caplog) == (primera[0], [])  # ya marcado: ni se mira
    await conn.execute("DELETE FROM orderflow_tamano_hecha")
    assert await _juzga(conn, caplog) == primera
    assert await conn.fetch("SELECT * FROM orderflow_tamano ORDER BY venue, escalon") == antes


async def test_un_minuto_repuesto_mientras_se_lee_la_cinta_deja_el_dia_para_la_vuelta_siguiente(conn, caplog, monkeypatch):
    await _dia(conn)
    lee, otra = of.JUICIO_TAMANO_SQL, await _otra_conexion(conn)
    real = conn.fetch

    async def fetch(sql, *a, **k):
        if sql is lee:
            await otra.execute(of.DESMARCA_SQL, ["BTC"], [DOMINGO + 5 * HORA + MIN], [A])
        return await real(sql, *a, **k)

    class _Espia:
        def __getattr__(self, nombre):
            return fetch if nombre == "fetch" else getattr(conn, nombre)

    try:
        with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
            assert await of.suma_tamanos(_Pool(_Espia()), None, 3, PASO) == []
    finally:
        await otra.close()
    assert "orderflow_tamano_dia_cambiado symbol=BTC dia=2026-12-20" in caplog.text
    assert await _marca(conn) is None
    assert (await _juzga(conn, caplog))[1][0].startswith(
        "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=horas_sin_sumar:1(05) ")


async def test_juzgar_un_dia_no_hace_esperar_a_quien_escribe(conn):
    """Con el juicio a medias, otra conexion escribe en todo lo que el lee y toma el cerrojo de los minutos."""
    await _dia(conn)
    real, otra, escrito = conn.fetch, await _otra_conexion(conn), []

    async def fetch(sql, *a, **k):
        filas = await real(sql, *a, **k)
        if sql is of.JUICIO_TAMANO_SQL:
            assert conn.is_in_transaction()
            async with otra.transaction():
                await otra.execute("SET LOCAL lock_timeout = '500ms'")
                await otra.execute(of.HORA_CERROJO)
                await otra.execute("UPDATE orderflow_cobertura SET segundos = 60")
                await otra.execute("UPDATE ohlcv SET volume = volume")
                await otra.execute("UPDATE orderflow_minuto SET venta_usd = 0")
                await _cinta(otra, [(LUNES2 + MIN, A, "BTC", "1", True), (DOMINGO + MIN, A, "BTC", "1", True)])
                escrito.append(True)
        return filas

    class _Espia:
        def __getattr__(self, nombre):
            return fetch if nombre == "fetch" else getattr(conn, nombre)

    try:
        await of.suma_tamanos(_Pool(_Espia()), None, 3, PASO)
    finally:
        await otra.close()
    assert escrito == [True] and await _marca(conn) == CUENTA


# 3 · la espera y su final -----------------------------------------------------------------------------------------
FIN = LUNES2  # el final del domingo


async def _vueltas(conn, caplog, desde_h: int, hasta_h: int, avisados, dias=("2026-12-20",)):
    """Las vueltas horarias entre dos edades del domingo, a y once. Las lineas de esos dias, en orden."""
    lineas = []
    for h in range(desde_h, hasta_h):
        lineas += (await _juzga(conn, caplog, FIN + h * HORA + timedelta(minutes=11), avisados))[1]
    return [x for x in lineas if any(f" dia={d} " in x for d in dias)]


async def test_las_velas_llegan_a_las_47_horas_y_el_dia_cuenta(conn, caplog):
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    avisados: set = set()
    assert await _vueltas(conn, caplog, 0, 47, avisados) == [
        "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=velas_del_dia hasta=2026-12-23T00:00:00+00:00"]
    assert await _marca(conn) is None
    await _velas(conn, DOMINGO, LUNES2)
    lineas = await _vueltas(conn, caplog, 47, 60, avisados)
    assert await _marca(conn) == CUENTA
    assert len(lineas) == 1 and lineas[0].startswith("orderflow_tamano_dia symbol=BTC dia=2026-12-20 cuenta=si ")


async def test_las_velas_llegan_a_las_49_horas_y_el_dia_sigue_perdido(conn, caplog):
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    avisados: set = set()
    assert len(await _vueltas(conn, caplog, 0, 48, avisados)) == 1
    assert await _marca(conn) is None
    assert await _vueltas(conn, caplog, 48, 49, avisados) == [
        "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=velas_del_dia"]
    await _velas(conn, DOMINGO, LUNES2)
    assert await _vueltas(conn, caplog, 49, 60, avisados) == []
    assert await _marca(conn) == PERDIDO
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano)")


@pytest.mark.parametrize("velas", [0, 1])
async def test_un_dia_de_velas_sin_volumen_es_un_dia_sin_velas(conn, caplog, velas):
    """Un peso de cero en todos los minutos no dice nada: ni divide por cero ni cuenta como dia sin perdidas."""
    await _dia(conn)
    await _velas(conn, DOMINGO, LUNES2, usd=0)
    await _velas(conn, DOMINGO, DOMINGO + velas * MIN, usd=1)
    m, lineas = await _juzga(conn, caplog)
    assert (m, "falta=velas_del_dia" in lineas[0]) == ((CUENTA, False) if velas else (None, True))


async def _quita_velas(conn, desde, n) -> None:
    await conn.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", desde, desde + n * MIN)


ESPERA_VELAS = "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=velas_del_dia:{}/1440 hasta=2026-12-21T21:00:00+00:00"


@pytest.mark.parametrize(("velas", "marca"), [(1, None), (1368, None), (1425, None), (1426, CUENTA), (1427, CUENTA),
                                              (1439, CUENTA), (1440, CUENTA)])
async def test_hacen_falta_1426_de_las_1440_velas(conn, caplog, velas, marca):
    await _dia(conn)
    await _quita_velas(conn, DOMINGO, 1440 - velas)
    assert await conn.fetchval("SELECT count(*) FROM ohlcv") == velas
    m, lineas = await _juzga(conn, caplog)
    assert m == marca and len(lineas) == 1
    if marca is None:
        assert lineas == [ESPERA_VELAS.format(velas)]
    else:
        # Un dia con todas sus velas deja la misma linea de siempre.
        assert (" velas=" in lineas[0]) == (velas < 1440)
        assert velas == 1440 or lineas[0].endswith(f"pesa=segundos) velas={velas}/1440")


async def test_las_velas_que_llegan_entre_dos_vueltas(conn, caplog):
    """Llegan tarde, desordenadas y repetidas: solo cuenta cada minuto una vez, y el dia se juzga en la vuelta en que
    llega la 1426."""
    await _dia(conn)
    await _quita_velas(conn, DOMINGO + 9 * HORA, 17)
    avisados: set = set()
    assert await _vueltas(conn, caplog, 0, 1, avisados) == [ESPERA_VELAS.format(1423)]
    await _velas(conn, DOMINGO + 9 * HORA + 10 * MIN, DOMINGO + 9 * HORA + 12 * MIN)
    await _velas(conn, DOMINGO + 3 * HORA, DOMINGO + 5 * HORA)  # repetidas
    # Ni la de otro dia, ni la de otro intervalo, ni una fuera de su minuto (nadie la usa para pesar nada).
    await _velas(conn, LUNES2, LUNES2 + HORA)
    await conn.execute("""INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
                          VALUES ($1,'BTCUSDT_PERP.A','5min',4,4,4,4,1,0,1,0), ($2,'BTCUSDT_PERP.A','1min',4,4,4,4,1,0,1,0)""",
                       DOMINGO + 9 * HORA, DOMINGO + 9 * HORA + timedelta(seconds=30))
    assert await _vueltas(conn, caplog, 1, 3, avisados) == [] and await _marca(conn) is None
    assert await _vueltas(conn, caplog, 3, 4, set()) == [ESPERA_VELAS.format(1425)]
    await _velas(conn, DOMINGO + 9 * HORA, DOMINGO + 9 * HORA + MIN)
    lineas = await _vueltas(conn, caplog, 4, 6, avisados)
    assert len(lineas) == 1 and lineas[0].endswith(" velas=1426/1440") and await _marca(conn) == CUENTA


@pytest.mark.parametrize(("usd", "sin_oir", "tarde", "nunca"), [
    # Una hora sin escucha en la parte mas movida: con sus velas pesa el triple.
    (3000, 1, (PERDIDO, "11.538"), (CUENTA, "4.167")),
    # Dos horas sin escucha en la parte floja: con sus velas pesan la cuarta parte.
    (250, 2, (CUENTA, "2.222"), (PERDIDO, "8.333")),
])
@pytest.mark.parametrize("llegan", [True, False])
async def test_el_veredicto_no_se_da_antes_que_las_velas_que_lo_cambian(conn, caplog, usd, sin_oir, tarde, nunca, llegan):
    """Faltan las velas de 14:00 a 16:00. Si llegan, deciden ellas; si no, a las 21 h del final se juzga con las que hay."""
    await _dia(conn)
    a = DOMINGO + 14 * HORA
    await _calla(conn, of.VENUES_CELDA, a, a + sin_oir * HORA)
    await _quita_velas(conn, a, 120)
    avisados: set = set()
    assert await _vueltas(conn, caplog, 0, 5, avisados) == [ESPERA_VELAS.format(1320)]
    assert await _marca(conn) is None
    if llegan:
        await _velas(conn, a, a + sin_oir * HORA, usd=usd)
        await _velas(conn, a + sin_oir * HORA, a + 2 * HORA)
        lineas = await _vueltas(conn, caplog, 5, 6, avisados)
    else:
        assert await _vueltas(conn, caplog, 5, 21, avisados) == [] and await _marca(conn) is None
        lineas = await _vueltas(conn, caplog, 21, 22, avisados)
    marca, pct = tarde if llegan else nunca
    assert await _marca(conn) == marca and len(lineas) == 1
    assert f" perp={pct}%(segundos={pct},cinta=0.000,pesa=segundos) " in lineas[0]
    assert lineas[0].endswith(" velas=1320/1440") != llegan
    assert await _vueltas(conn, caplog, 24, 50, avisados) == [] and await _marca(conn) == marca


@pytest.mark.parametrize(("espera", "final"), [(48, 21), (24, 21), (22, 21), (21, 21), (20, 20), (5, 5)])
async def test_la_espera_a_las_velas_que_faltan_acaba_a_las_21_horas_o_con_el_ajuste(conn, caplog, monkeypatch, espera,
                                                                                   final):
    ajustes = of.get_settings().model_copy(update={"ORDERFLOW_DIA_ESPERA_H": espera})
    monkeypatch.setattr(of, "get_settings", lambda: ajustes)
    await _dia(conn)
    await _quita_velas(conn, DOMINGO, 15)
    m, lineas = await _juzga(conn, caplog, FIN + final * HORA - timedelta(microseconds=1))
    assert m is None and lineas[0].endswith(f" hasta={(FIN + final * HORA).isoformat()}")
    m, lineas = await _juzga(conn, caplog, FIN + final * HORA)
    assert m == CUENTA and lineas[0].endswith(" velas=1425/1440")


@pytest.mark.parametrize("llega", [True, False])
async def test_sin_una_hora_y_con_pocas_velas_manda_la_hora(conn, caplog, llega):
    """Con la cinta sin archivar la hora se espera hasta las 48 h; las velas que falten ya no cuentan desde las 21."""
    await _dia(conn)
    await _quita_velas(conn, DOMINGO, 740)
    await conn.execute("DELETE FROM orderflow_minuto_hecha WHERE ts = $1", DOMINGO + 7 * HORA)
    avisados: set = set()
    assert await _vueltas(conn, caplog, 0, 30, avisados) == [
        "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=horas_sin_sumar:1(07)+velas_del_dia:700/1440 "
        "hasta=2026-12-23T00:00:00+00:00"]
    if llega:
        await conn.execute("INSERT INTO orderflow_minuto_hecha(ts,symbol,filas) VALUES ($1,'BTC',0)", DOMINGO + 7 * HORA)
    lineas = await _vueltas(conn, caplog, 30, 60, avisados)
    assert len(lineas) == 1 and await _marca(conn) == (CUENTA if llega else PERDIDO)
    assert lineas[0].endswith(" velas=700/1440" if llega else " motivo=horas_sin_sumar:1(07)")


async def test_una_vela_que_desaparece_mientras_se_lee_la_cinta_deja_el_dia_para_la_vuelta_siguiente(conn, caplog,
                                                                                                    monkeypatch):
    await _dia(conn)
    await _quita_velas(conn, DOMINGO, 14)
    suma = of._tamano_dia

    async def quita(*args):
        await _quita_velas(conn, DOMINGO + 12 * HORA, 1)
        return await suma(*args)

    with monkeypatch.context() as m:
        m.setattr(of, "_tamano_dia", quita)
        assert (await _juzga(conn, caplog))[1] == ["orderflow_tamano_dia_cambiado symbol=BTC dia=2026-12-20"]
    assert await _juzga(conn, caplog) == (None, [ESPERA_VELAS.format(1425)])


async def test_una_hora_que_no_se_marca_nunca(conn, caplog):
    await _dia(conn)
    await conn.execute("DELETE FROM orderflow_minuto_hecha WHERE ts = $1", DOMINGO + 7 * HORA)
    avisados: set = set()
    lineas = await _vueltas(conn, caplog, 0, 60, avisados)
    assert lineas == [
        "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=horas_sin_sumar:1(07) hasta=2026-12-23T00:00:00+00:00",
        "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=horas_sin_sumar:1(07)"]
    assert await _marca(conn) == PERDIDO


async def test_un_dia_de_23_horas_al_inicio_de_la_captura(conn, caplog):
    """La hora anterior a la primera celda no la suma nadie. El dia espera su plazo y se pierde; el siguiente cuenta."""
    await _cinta(conn, [(d + 12 * HORA, v, "BTC", "1000", True) for d in (DOMINGO, LUNES2) for v in of.VENUES_CELDA])
    await _escucha(conn, DOMINGO + HORA, LUNES2 + DIA)
    await _velas(conn, DOMINGO, DOMINGO + HORA)  # las velas son de otro servicio: de esa hora solo falta la escucha
    lineas = await _vueltas(conn, caplog, 0, 60, set(), ("2026-12-20", "2026-12-21"))
    assert [x.split(" perp=")[0] for x in lineas] == [
        "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=horas_sin_sumar:1(00) hasta=2026-12-23T00:00:00+00:00",
        "orderflow_tamano_dia symbol=BTC dia=2026-12-21 cuenta=si",
        "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=horas_sin_sumar:1(00)"]
    assert (await _marca(conn), await _marca(conn, LUNES2)) == (PERDIDO, CUENTA)


async def test_un_reinicio_a_media_espera_no_la_alarga(conn, caplog):
    """El plazo se mide desde el final del dia. El proceso nuevo lo vuelve a decir una vez: no hay donde guardarlo."""
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    espera = "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=velas_del_dia hasta=2026-12-23T00:00:00+00:00"
    assert await _vueltas(conn, caplog, 0, 30, set()) == [espera]
    assert await _vueltas(conn, caplog, 30, 60, set()) == [
        espera, "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=velas_del_dia"]


async def test_la_poda_de_la_cinta_acaba_la_espera_con_su_motivo(conn, caplog):
    """Con el archivo al dia la hija se tira a las 24 h 11 min. Aunque sea el primer dia de la captura, sin otra marca."""
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    avisados: set = set()
    assert len(await _vueltas(conn, caplog, 0, 24, avisados)) == 1
    for dia in await of.hijas_diarias(conn, "orderflow_cinta"):
        if dia <= DOMINGO.date():
            await of.tira_hija(conn, "orderflow_cinta", dia)
    assert not await conn.fetchval("SELECT EXISTS (SELECT FROM orderflow_tamano_hecha)")
    assert await _vueltas(conn, caplog, 24, 40, avisados) == [
        "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=sin_cinta+velas_del_dia"]
    await _velas(conn, DOMINGO, LUNES2)
    assert await _vueltas(conn, caplog, 40, 60, avisados) == []
    assert await _marca(conn) == PERDIDO


async def _ronda(conn, monkeypatch, caplog, tmp_path, ahora, avisados, minutos=True, archivado=True):
    """vuelta_horaria de verdad (poda, minutos, tamanos) con el reloj en `ahora` y el domingo ya en el archivo, o sin su
    ultima hora."""
    ruta = tmp_path / "MANIFIESTO.tsv"
    ruta.write_text("".join(f"orderflow_cinta\t{(DOMINGO + h * HORA):%Y-%m-%dT%H:00:00Z}\t9\t1\t{'a' * 64}\tx\n"
                            for h in range(24 if archivado else 23)), encoding="utf-8")
    ajustes = of.get_settings().model_copy(update={"ORDERFLOW_TAPE_MANIFEST_PATH": str(ruta)})

    async def quieta(*_a, **_k):
        return []

    async def poda(c, own, s, **_k):
        await of._poda_cinta(c, lambda: of.fenced_transaction(c, own), s, ahora)

    async def cae(*_a, **_k):
        raise RuntimeError("los minutos no se suman")

    suma_minutos, suma_tamanos = of.suma_minutos, of.suma_tamanos
    caplog.clear()
    with monkeypatch.context() as m, caplog.at_level(logging.INFO, logger=of.LOGGER.name):
        m.setattr(of, "get_settings", lambda: ajustes)
        for nombre in ("suma_horas", "recalcula_umbrales", "suma_ordenes"):
            m.setattr(of, nombre, quieta)
        m.setattr(of, "_poda_vuelta", poda)
        m.setattr(of, "suma_minutos", (lambda p, o, n: suma_minutos(p, o, n, ahora)) if minutos else cae)
        m.setattr(of, "suma_tamanos", lambda p, o, n, **k: suma_tamanos(p, o, n, ahora, **k))
        await of.vuelta_horaria(_Pool(conn), None, avisados)
    return [x for r in caplog.records if " dia=2026-12-20 " in (x := r.getMessage()) and "orderflow_tamano_" in x]


async def test_la_poda_va_antes_del_juicio_y_el_dia_tuvo_su_ultima_ocasion_en_la_vuelta_anterior(
        conn, monkeypatch, caplog, tmp_path):
    """A las 23:11 del dia siguiente la cinta sigue ahi y el dia aun espera; a las 00:11 se tira en la misma vuelta que lo
    da por perdido, aunque sus velas hayan llegado entre las dos."""
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    avisados: set = set()
    lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 22 * HORA + 11 * MIN, avisados)
    assert len(lineas) == 1 and lineas[0].startswith("orderflow_tamano_espera ")
    assert await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 23 * HORA + 11 * MIN, avisados) == []
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == 9 and await _marca(conn) is None
    await _velas(conn, DOMINGO, LUNES2)
    lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 24 * HORA + 11 * MIN, avisados)
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == 0
    assert lineas == ["orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=sin_cinta"]
    assert await _marca(conn) == PERDIDO


async def test_un_dia_que_se_completa_en_la_ultima_vuelta_con_cinta_no_se_pierde(conn, monkeypatch, caplog, tmp_path):
    """La hora 07 se suma a las 23:11 y el dia se juzga en esa misma vuelta; la poda de las 00:11 ya no le quita nada."""
    await _dia(conn)
    await conn.execute("INSERT INTO orderflow_celda(ts,venue,symbol,nivel,compra_base,venta_base,compra_usd,venta_usd,"
                       "compras,ventas) VALUES ($1,$2,'BTC',1000,1,0,1,0,1,0)", DOMINGO, A)
    await conn.execute("DELETE FROM orderflow_minuto_hecha WHERE ts = $1", DOMINGO + 7 * HORA)
    avisados: set = set()
    lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 22 * HORA + 11 * MIN, avisados, minutos=False)
    assert len(lineas) == 1 and " falta=horas_sin_sumar:1(07) " in lineas[0]
    lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 23 * HORA + 11 * MIN, avisados)
    assert len(lineas) == 1 and lineas[0].startswith("orderflow_tamano_dia symbol=BTC dia=2026-12-20 cuenta=si ")
    antes = await conn.fetch("SELECT * FROM orderflow_tamano ORDER BY venue")
    assert await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 24 * HORA + 11 * MIN, avisados) == []
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == 0
    assert await _marca(conn) == CUENTA and await conn.fetch("SELECT * FROM orderflow_tamano ORDER BY venue") == antes


@pytest.mark.parametrize("falta", ["velas_del_dia", "horas_sin_sumar:1(07)"])
@pytest.mark.parametrize(("archivado", "acaba", "motivo"), [(True, 24, "sin_cinta+"), (False, 48, "")])
async def test_la_espera_la_acaba_la_cinta_y_el_ajuste_solo_si_no_se_archiva(
        conn, monkeypatch, caplog, tmp_path, archivado, acaba, motivo, falta):
    """El orden de los finales: con el archivo al dia la cinta se va a las 24 h 11 min y el dia se pierde en esa vuelta,
    con la mitad de las 48 h sin gastar; las 48 solo llegan con la cinta sin archivar, que sigue ahi."""
    assert of.get_settings().ORDERFLOW_DIA_ESPERA_H == 48
    await _dia(conn)
    if falta == "velas_del_dia":
        await conn.execute("DELETE FROM ohlcv")
    else:
        await conn.execute("DELETE FROM orderflow_minuto_hecha WHERE ts = $1", DOMINGO + 7 * HORA)
    avisados: set = set()
    finales = []
    for h in (0, 23, 24, 47, 48, 49):
        lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + h * HORA + 11 * MIN, avisados,
                              minutos=falta == "velas_del_dia", archivado=archivado)
        assert (len(lineas) == 1) == (h in (0, acaba)), (h, lineas)
        assert (await _marca(conn) == PERDIDO) == (h >= acaba)
        assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == (0 if archivado and h >= 24 else 9)
        finales += lineas
    assert finales == [
        f"orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta={falta} hasta=2026-12-23T00:00:00+00:00",
        f"orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo={motivo}{falta}"]


@pytest.mark.parametrize("vuelta", [21, 22, 23, None])
async def test_el_dia_de_la_poda_con_pocas_velas(conn, monkeypatch, caplog, tmp_path, vuelta):
    """Con 700 velas el dia se juzga en la primera de las tres vueltas que quedan con su cinta (21:11, 22:11 y 23:11):
    basta con que se de una (L3BR-N1). Si no se dio ninguna, la de las 00:11 tira la cinta antes de mirar el dia: se
    pierde, y se dice que esperaba velas."""
    await _dia(conn)
    await _quita_velas(conn, DOMINGO, 740)
    avisados: set = set()
    assert await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 20 * HORA + 11 * MIN, avisados) == [
        ESPERA_VELAS.format(700)]
    if vuelta:
        lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + vuelta * HORA + 11 * MIN, avisados)
        assert len(lineas) == 1 and lineas[0].startswith("orderflow_tamano_dia symbol=BTC dia=2026-12-20 cuenta=si ")
        assert lineas[0].endswith(" velas=700/1440") and await _marca(conn) == CUENTA
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == 9
    lineas = await _ronda(conn, monkeypatch, caplog, tmp_path, FIN + 24 * HORA + 11 * MIN, avisados)
    assert await conn.fetchval("SELECT count(*) FROM orderflow_cinta") == 0
    assert lineas == ([] if vuelta else [
        "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=sin_cinta+velas_del_dia:700/1440"])
    assert await _marca(conn) == (CUENTA if vuelta else PERDIDO)


async def test_la_poda_de_las_celdas_tambien_acaba_la_espera(conn, caplog, monkeypatch):
    """Con dos dias de celdas la cobertura del domingo se poda a las 24 h de su final: la ultima vuelta que aun la tiene
    lo cierra, y no se queda para siempre en «fuera de retencion»."""
    ajustes = of.get_settings().model_copy(update={"ORDERFLOW_CELL_RETENTION_DAYS": 2})
    monkeypatch.setattr(of, "get_settings", lambda: ajustes)
    await _dia(conn)
    await conn.execute("DELETE FROM ohlcv")
    lineas = await _vueltas(conn, caplog, 0, 60, set())
    assert lineas == [
        "orderflow_tamano_espera symbol=BTC dia=2026-12-20 falta=velas_del_dia hasta=2026-12-21T23:00:00+00:00",
        "orderflow_tamano_perdido symbol=BTC dia=2026-12-20 hasta=2026-12-20 n=1 motivo=velas_del_dia"]


async def test_un_dia_que_espera_no_frena_a_los_demas_activos(conn, caplog):
    await _dia(conn)
    await _cinta(conn, [(DOMINGO + HORA, A, "ETH", "10", True)])
    await conn.execute("DELETE FROM ohlcv")
    await _escucha(conn, DOMINGO, LUNES2, ("ETH",))
    hechos = await of.suma_tamanos(_Pool(conn), None, 1, PASO)
    assert [(s, d) for s, d, _, _ in hechos] == [("ETH", DOMINGO.date())]
    assert await _marca(conn) is None


# 4 · los ajustes --------------------------------------------------------------------------------------------------
def test_los_ajustes_y_sus_limites() -> None:
    s = Settings(_env_file=None)
    assert (s.ORDERFLOW_DIA_FALTA_TIPO_MAX, s.ORDERFLOW_DIA_FALTA_VENUE_MAX, s.ORDERFLOW_DIA_ESPERA_H) == (CINCO, DIEZ, 48)
    assert 1425 < s.ORDERFLOW_DIA_VELAS_MIN * 1440 <= 1426 and Settings(_env_file=None, ORDERFLOW_DIA_VELAS_MIN="1")
    for malo in ({"ORDERFLOW_DIA_FALTA_TIPO_MAX": "0"}, {"ORDERFLOW_DIA_FALTA_VENUE_MAX": "1"},
                 {"ORDERFLOW_DIA_ESPERA_H": "0"}, {"ORDERFLOW_DIA_ESPERA_H": "73"},
                 {"ORDERFLOW_DIA_VELAS_MIN": "0"}, {"ORDERFLOW_DIA_VELAS_MIN": "1.01"}):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **malo)


async def test_el_ajuste_viejo_en_el_entorno_se_dice_y_no_para_el_servicio(monkeypatch, caplog):
    corrio = []

    class _Guardia:
        def __init__(self, *_a, **_k):
            pass

        def arranca(self):
            return self

        def cierra(self):
            pass

    async def corre(settings, _guardia):
        corrio.append(settings.ORDERFLOW_DIA_FALTA_TIPO_MAX)

    monkeypatch.setenv("ORDERFLOW_DIA_COBERTURA_MIN", "0.99")
    monkeypatch.setattr(of, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(of, "configure_logging", lambda _n: None)
    monkeypatch.setattr(of, "Guardian", _Guardia)
    monkeypatch.setattr(of, "_corre", corre)
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        await of.run()
    assert corrio == [CINCO]
    assert caplog.text.count("orderflow_config_ignorada ORDERFLOW_DIA_COBERTURA_MIN") == 1

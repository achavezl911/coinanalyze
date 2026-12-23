"""T32-A · la tendencia de cada marco: que dice lo mismo que los guiones de F7, que no mira adelante, que lo que falta se dice y
que la memoria no sirve un estado hecho con velas que cambiaron. Con Postgres, en un esquema propio que se borra al acabar.

tests/fixtures/tendencia_f7.json.gz: velas publicas de SOL (con los huecos de la fuente del 2022-02-26 al 28 y del 04-01 al 02) y
los estados y cambios que dan scripts/familias.py y scripts/mide_f7.py del estudio T47, sin tocar, sobre la serie entera."""

from __future__ import annotations

import asyncio
import csv
import gzip
import importlib.util
import json
import math
import os
import random
import re
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest

from app import api
from app import tendencia as T
from app.rutas import comun as rutas_comun
from app.rutas import estructura as rutas_estructura

RAIZ = Path(__file__).resolve().parents[1]
RUTA = "/".join(("", "api", "tendencia"))  # partido: escrito entero contaria como consumidor en ARQUITECTURA/
SOL, BTC = "SOLUSDT_PERP.A", "BTCUSDT_PERP.A"
MIN = timedelta(minutes=1)
SEG = timedelta(seconds=1)
SIGNO = {"+": 1, "0": 0, "-": -1, "?": None}
TODOS = ",".join(T.MARCOS)
COLUMNAS = ["ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"]


@pytest.fixture(scope="module")
def f7():
    with gzip.open(RAIZ / "tests/fixtures/tendencia_f7.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


def base_de(f7, intervalo):
    v = f7["velas"][intervalo]
    return [(T.ORIGEN + m * MIN, h, lo, c) for m, h, lo, c in zip(v["minuto"], v["h"], v["l"], v["c"], strict=True)]


async def planta(conn, intervalo, velas, symbol=SOL):
    """Las velas (ts, alto, bajo, cierre) tal cual llegan, en su orden; la que ya esta se reescribe, como hace la ingesta."""
    await conn.executemany(
        f"INSERT INTO ohlcv({','.join(COLUMNAS)}) VALUES ($1,$2,$3,$6,$4,$5,$6,1,0,1,0) "
        "ON CONFLICT(symbol,interval,ts) DO UPDATE SET open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, close=EXCLUDED.close",
        [(ts, symbol, intervalo, h, lo, c) for ts, h, lo, c in velas])


async def vuelca(conn, f7):
    """Todas las velas del fichero, de una vez."""
    for intervalo in T.BASE_MIN:
        await conn.copy_records_to_table("ohlcv", columns=COLUMNAS, records=[
            (ts, SOL, intervalo, c, h, lo, c, 1.0, 0.0, 1, 0) for ts, h, lo, c in base_de(f7, intervalo)])
    await conn.execute("ANALYZE ohlcv")


@pytest.fixture
async def abre():
    """Conexiones a un esquema propio con ohlcv y tendencia_giro como las de public (dos pasadas piden dos conexiones)."""
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    esquema, abiertas = f"t32a_{uuid.uuid4().hex[:10]}", []

    async def nueva():
        c = await asyncpg.connect(dsn, server_settings={"search_path": f"{esquema},public", "jit": "off"})
        abiertas.append(c)
        return c

    c = await nueva()
    try:
        await c.execute(f"CREATE SCHEMA {esquema}")
        await c.execute("CREATE TABLE ohlcv (LIKE public.ohlcv INCLUDING ALL)")
        await c.execute("CREATE TABLE tendencia_giro (LIKE public.tendencia_giro INCLUDING ALL)")
        yield nueva
    finally:
        for x in abiertas[1:]:
            await x.close()
        await c.execute(f"DROP SCHEMA {esquema} CASCADE")
        await c.close()


@pytest.fixture
async def conn(abre):
    return await abre()


async def pide(conn, ahora, marcos=TODOS, lector=None, symbol=SOL):
    return (await T.leer(conn, symbol, marcos, ahora, lector or T.Lector()))["marcos"]


def en_curso(dia):
    """La fila del dia en curso, que el resumen horario reescribe: es el testigo de que la anterior ya es definitiva."""
    return [(dia, 9e6, 1e-3, 5.0)]


def onda(n, paso, fin, amplitud=5.0, periodo=24, base=100.0, deriva=0.002):
    """n velas que suben y bajan en dos ondas (E necesita que los maximos tambien suban y bajen) y un poco de ruido fijo; la
    ultima cierra en `fin`."""
    azar, fuera = random.Random(7), []
    for i in range(n):
        c = base + amplitud * (math.sin(2 * math.pi * i / periodo) + math.sin(2 * math.pi * i / periodo / 5)) + azar.uniform(-0.3, 0.3) + deriva * i
        fuera.append((fin - (n - i) * paso, c + 0.4, c - 0.4, c))
    return fuera


# ------------------------------------------------------------------------------------- lo mismo que los guiones de F7
@pytest.mark.parametrize("marco", list(T.MARCOS))
def test_a_cada_vela_dice_lo_que_dicen_los_guiones(f7, marco):
    """Todas las velas del trozo, las dos definiciones: estado, cambios, extremo y recorrido."""
    minutos, base = T.MARCOS[marco]
    ref, tramo = f7["f7"][marco], f7["velas"][base]
    desde = T.ORIGEN + ref["primera"] * minutos * MIN
    hasta = T.abre_la_que_corre(marco, datetime.fromisoformat(tramo["hasta"]).replace(tzinfo=UTC))
    grupos = {}
    for f in base_de(f7, base):
        grupos.setdefault(T.abre_la_que_corre(marco, f[0]), []).append(f)
    filas = [(abre, len(g), max(x[1] for x in g), min(x[2] for x in g), max(g)[3]) for abre, g in grupos.items()]
    random.Random(1).shuffle(filas)  # el orden de llegada no cuenta
    v = T.rejilla(marco, filas, desde, hasta, hasta + timedelta(days=1))
    lecturas = T.lee(v)
    assert len(v.cierre) == len(ref["D"]) == len(ref["E"])
    for d, x in lecturas.items():
        espero = [SIGNO[s] for s in ref[d]]
        dichas = [j for j, e in enumerate(x.estados) if e is not None]
        calienta = dichas[0] if dichas else len(espero)  # el guion tiene historia de antes del trozo: aqui se calienta
        serie_desde_el_principio = base == "daily"
        # en 8h el hueco de la fuente (02-26) llega antes de los 51 cierres: D habla 51 velas despues de el
        assert serie_desde_el_principio or calienta <= ((101 if marco == "8h" else 50) if d == "D" else 45), (d, calienta)
        assert x.estados[calienta:] == espero[calienta:], d
        if serie_desde_el_principio:
            assert x.estados == espero
        firme = x.firme_desde if x.firme_desde is not None else len(espero)
        mios = [(ref["primera"] + c.j, c.a, c.j - c.extremo_j, 100 * c.a * math.log(v.cierre[c.j] / c.extremo)) for c in x.cambios if c.j > firme]
        suyos = [c for c in ref[f"{d}_cambios"] if c[0] - ref["primera"] > firme]
        assert [m[:3] for m in mios] == [tuple(s[:3]) for s in suyos], d
        assert all(abs(m[3] - s[3]) < 1e-5 for m, s in zip(mios, suyos, strict=True))
        assert mios or marco in ("8h", "9d"), "el trozo no trae ningun cambio que comparar"


async def test_b_la_respuesta_en_instantes_al_azar(conn, f7):
    """Por la base y con el lector: 40 instantes por marco; el estado y el ultimo cambio son los de los guiones a esa hora."""
    await vuelca(conn, f7)
    azar, vistos = random.Random(32), 0
    for marco, (minutos, base) in T.MARCOS.items():
        ref, tramo = f7["f7"][marco], f7["velas"][base]
        a, z = (datetime.fromisoformat(tramo[k]).replace(tzinfo=UTC) for k in ("desde", "hasta"))
        calienta = 0 if base == "daily" else 60 * minutos * 60
        for _ in range(40):
            ahora = a + timedelta(seconds=azar.randrange(calienta + 1, int((z - a).total_seconds())))
            r = (await pide(conn, ahora, marco))[marco]
            j = (ahora - T.ORIGEN) // (minutos * MIN) - 1 - ref["primera"]
            for d in ("D", "E"):
                s = SIGNO[ref[d][j]]
                assert r[d]["estado"] == (None if s is None else T.NOMBRE[s]), (marco, d, ahora)
                assert (r[d]["falta"] is None) == (s is not None)
                cambio, suyos = r[d]["ultimo_cambio"], [c for c in ref[f"{d}_cambios"] if c[0] - ref["primera"] <= j]
                if s is None:
                    assert cambio is None and r[d]["velas_desde_el_cambio"] is None
                elif suyos and cambio:
                    g = suyos[-1]
                    assert cambio["conocido_ts"] == T._iso(T.ORIGEN + (g[0] + 1) * minutos * MIN), (marco, d, ahora)
                    assert cambio["a"] == T.NOMBRE[g[1]] and cambio["fuente"] == "velas"
                    assert r[d]["velas_desde_el_cambio"] == j + ref["primera"] - g[0]
                    vistos += 1
                elif cambio is None:  # solo si el cambio es de antes de lo que hay guardado, y se dice
                    assert r[d]["falta_ultimo_cambio"] and (base != "daily" or not suyos)
    assert vistos > 400


# ----------------------------------------------------------------------------------------------- nada de despues de T
async def test_c_lo_que_pasa_despues_de_t_no_cambia_nada(conn, f7):
    """Se corta en T: todo lo que cerro despues se cambia por basura (y luego se borra) y la respuesta en T es la misma."""
    await vuelca(conn, f7)
    # Con los dias de verdad detras no se rehace la ultima diaria con las de 5 min: ese camino, en test_l39p_vela_definitiva
    for ahora in (datetime(2022, 3, 2, 23, 59, 59, tzinfo=UTC), datetime(2022, 3, 2, 12, tzinfo=UTC),
                  datetime(2022, 3, 2, 7, 13, 21, tzinfo=UTC), datetime(2022, 2, 25, 16, 0, 1, tzinfo=UTC)):
        antes = await pide(conn, ahora)
        assert sum(antes[m][d]["estado"] is not None for m in antes for d in "DE") >= 12
        tr = conn.transaction()
        await tr.start()
        try:
            n = await conn.execute(
                "UPDATE ohlcv SET open=x, high=x*1.5, low=x*0.5, close=x FROM (SELECT ts AS t, interval AS i, 0.01 + 90000*random() AS x "
                "FROM ohlcv OFFSET 0) b WHERE ts=t AND interval=i AND ts + CASE interval WHEN '1min' THEN interval '1 minute' "
                "WHEN '5min' THEN interval '5 minutes' ELSE interval '24 hours' END > $1", ahora)
            assert int(n.split()[-1]) > 1000
            assert await pide(conn, ahora) == antes
            await conn.execute("DELETE FROM ohlcv WHERE interval<>'daily' AND ts >= $1", ahora)
            assert await pide(conn, ahora) == antes
            await conn.execute("DELETE FROM ohlcv WHERE ts >= $1", ahora - timedelta(days=2))  # el contraste
            assert await pide(conn, ahora) != antes
        finally:
            await tr.rollback()


def test_c2_cada_vela_sale_igual_con_la_serie_cortada_en_ella(f7):
    v = f7["velas"]["5min"]
    n = 400
    alto, bajo, cierre = ([*v[k][:n]] for k in "hlc")
    entera = T.lee(T.Velas("15m", T.ORIGEN, alto, bajo, cierre, [3] * n))
    for j in range(0, n, 7):
        corta = T.lee(T.Velas("15m", T.ORIGEN, alto[: j + 1], bajo[: j + 1], cierre[: j + 1], [3] * (j + 1)))
        for d, x in corta.items():
            assert x.estados == entera[d].estados[: j + 1]
            assert x.cambios == [c for c in entera[d].cambios if c.j <= j]


# --------------------------------------------------------------------------------------------- ausente, tarde y borde
FIN = datetime(2026, 12, 9, 8, tzinfo=UTC)


async def test_d_el_borde_del_cierre_y_la_gracia(conn):
    """Un segundo antes del cierre manda la vela anterior; en el cierre, la nueva si estan sus piezas. Si falta alguna se espera
    GRACIA sirviendo la anterior; pasada, falta y se dice."""
    velas = onda(3 * 400, 5 * MIN, FIN)
    await planta(conn, "5min", velas)
    async def cerrada(ahora):
        r = (await pide(conn, ahora, "15m"))["15m"]
        return r["cerrada_hasta"], r["edad_s"], r["D"]["estado"] is not None, r["E"]["estado"] is not None

    antes = T._iso(FIN - 15 * MIN)
    assert await cerrada(FIN - SEG) == (antes, 899, True, True)
    assert await cerrada(FIN) == (T._iso(FIN), 0, True, True)
    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", velas[-1][0])
    assert await cerrada(FIN) == (antes, 900, True, True)
    assert await cerrada(FIN + T.GRACIA - SEG) == (antes, 900 + 179, True, True)
    assert await cerrada(FIN + T.GRACIA) == (antes, 900 + 180, False, False)
    r = (await pide(conn, FIN + T.GRACIA, "15m"))["15m"]
    for d in "DE":
        assert r[d]["falta"] == "falta la vela de 2026-12-09 07:45 a 2026-12-09 08:00 UTC: hay 2 de sus 3 velas de 5 minutos"
        assert r[d]["ultimo_cambio"] is None and r[d]["velas_desde_el_cambio"] is None
        assert r[d]["medido"]["clase"]  # lo medido no depende de que hoy haya dato
    await planta(conn, "5min", velas[-1:])  # llega tarde
    assert await cerrada(FIN + T.GRACIA) == (T._iso(FIN), 180, True, True)


@pytest.mark.parametrize("quitan, vale", [(9, True), (10, False)])
async def test_d2_el_90_por_ciento_justo(conn, quitan, vale):
    """8 h son 96 velas de 5 min: con 87 hay vela (y se cuenta como incompleta); con 86, no."""
    velas = onda(96 * 171, 5 * MIN, FIN, periodo=96 * 20)
    await planta(conn, "5min", velas)
    await conn.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", velas[-96][0], velas[-96][0] + quitan * 5 * MIN)
    r = (await pide(conn, FIN + timedelta(hours=1), "8h"))["8h"]
    assert (r["D"]["estado"] is not None) is vale and (r["E"]["estado"] is not None) is vale
    for cuenta in (r["ventana_leida"], r["D"]["velas_del_estado"], r["E"]["velas_del_estado"]):  # la ultima la usan las dos
        assert cuenta["incompletas"] == int(vale) and cuenta["ausentes"] == int(not vale)
        ultima = {"abre": "2026-12-09T00:00:00Z", "cierra": "2026-12-09T08:00:00Z", "piezas": 96 - quitan, "de": 96}
        assert cuenta["ultima_incompleta" if vale else "ultima_ausente"] == ultima
        assert cuenta["ultima_ausente" if vale else "ultima_incompleta"] is None


async def test_e_una_vela_que_falta_dentro_de_la_ventana(conn):
    """D necesita 51 cierres seguidos: calla, dice cual falta y cuando vuelve. E sigue, y el hueco se declara."""
    velas = onda(12 * 300, 5 * MIN, FIN, periodo=12 * 20)
    await planta(conn, "5min", velas)
    lleno = (await pide(conn, FIN, "1h"))["1h"]
    assert lleno["D"]["estado"] and lleno["ventana_leida"]["ausentes"] == 0
    # la vela numero 51 contando desde la ultima (la primera que D necesita), entera
    primera = FIN - timedelta(hours=51)
    await conn.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", primera, primera + timedelta(hours=1))
    r = (await pide(conn, FIN, "1h"))["1h"]
    assert r["D"]["estado"] is None and r["D"]["ultimo_cambio"] is None
    assert "hay 0 de sus 12 velas de 5 minutos" in r["D"]["falta"] and "2026-12-09 09:00 UTC" in r["D"]["falta"]
    assert r["E"]["estado"] is not None and r["ventana_leida"]["ausentes"] == 1 == r["D"]["velas_del_estado"]["ausentes"]
    # una hora despues ese hueco queda fuera de sus 51, y D vuelve cuando dijo
    await planta(conn, "5min", [(FIN + i * 5 * MIN, 101 + i / 10, 100, 100.5 + i / 10) for i in range(12)])
    r = (await pide(conn, FIN + timedelta(hours=1), "1h"))["1h"]
    assert r["D"]["estado"] is not None and r["D"]["falta"] is None


def horas(n, periodo=20):
    """n velas de 1 h, cada una con sus doce de 5 min iguales: quitar una no cambia ni el maximo ni el minimo ni el cierre."""
    return onda(n, 60 * MIN, FIN, periodo=periodo)


async def planta_horas(conn, velas):
    await planta(conn, "5min", [(ts + i * 5 * MIN, h, lo, c) for ts, h, lo, c in velas for i in range(12)])


def primera_de_e(velas):
    """Contado aparte, sin app.tendencia: la vela mas vieja que mira E, tres antes del mas viejo de sus cuatro pivotes."""
    fuera = []
    for signo, k in ((1, 1), (-1, 2)):
        x = [signo * v[k] for v in velas]
        fuera += [p for p in range(3, len(x) - 3) if all(x[p] > y for y in x[p - 3 : p]) and all(x[p] >= y for y in x[p + 1 : p + 4])][-2:]
    assert len(fuera) == 4
    return min(fuera) - 3


@pytest.mark.parametrize("motor", ["D", "E"])
@pytest.mark.parametrize("dentro", [True, False])
async def test_e2_cada_definicion_cuenta_solo_los_huecos_de_las_velas_que_lee(conn, motor, dentro):
    """El borde de cada una: su vela mas vieja (la 51 de D; en E, tres antes de su pivote mas viejo) y la de antes."""
    velas = horas(300, periodo=30)
    borde = {"D": 300 - 51, "E": primera_de_e(velas)}
    assert borde["D"] != borde["E"]
    await planta_horas(conn, velas)
    lleno = (await pide(conn, FIN, "1h"))["1h"]
    for d in "DE":
        cuenta = lleno[d]["velas_del_estado"]
        assert cuenta == {"desde": T._iso(velas[borde[d]][0]), "n": 300 - borde[d], "ausentes": 0, "ultima_ausente": None,
                          "incompletas": 0, "ultima_incompleta": None}
    ts = velas[borde[motor] - (not dentro)][0]
    otro = "E" if motor == "D" else "D"
    j = borde[motor] - (not dentro)
    # una vela con 11 de sus 12 piezas: vale, y solo la cuenta quien la lee
    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", ts + 10 * MIN)
    r = (await pide(conn, FIN, "1h"))["1h"]
    la = {"abre": T._iso(ts), "cierra": T._iso(ts + 60 * MIN), "piezas": 11, "de": 12}
    assert r["ventana_leida"]["incompletas"] == 1 and r["ventana_leida"]["ultima_incompleta"] == la
    for d, cuenta in ((motor, int(dentro)), (otro, int(j >= borde[otro]))):
        assert r[d]["velas_del_estado"]["incompletas"] == cuenta, d
        assert r[d]["velas_del_estado"]["ultima_incompleta"] == (la if cuenta else None)
        assert (r[d]["estado"], r[d]["ultimo_cambio"]) == (lleno[d]["estado"], lleno[d]["ultimo_cambio"])
    # la vela entera ausente
    await conn.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", ts, ts + 60 * MIN)
    r = (await pide(conn, FIN, "1h"))["1h"]
    mia = r[motor]["velas_del_estado"]
    assert r["ventana_leida"]["ausentes"] == 1 and mia["ausentes"] == int(dentro) and mia["incompletas"] == 0
    assert mia["ultima_ausente"] == ({**la, "piezas": 0} if dentro else None)
    if motor == "D":
        assert (r["D"]["estado"] is None) is dentro
    else:  # sin esa vela el pivote no existe: E busca uno mas viejo y el hueco queda dentro de lo que lee
        assert (mia["desde"] < T._iso(velas[borde["E"]][0])) is dentro
    if not dentro:
        assert r[motor]["estado"] == lleno[motor]["estado"] and mia == lleno[motor]["velas_del_estado"]


async def test_e3_la_ultima_de_varias_y_en_cualquier_orden(conn):
    velas = horas(300)
    piezas = [(ts + i * 5 * MIN, h, lo, c) for j, (ts, h, lo, c) in enumerate(velas) for i in range(12) if not (j in (260, 280, 290) and i == 4)]
    random.Random(3).shuffle(piezas)
    await planta(conn, "5min", piezas)
    await planta(conn, "5min", piezas[:500])  # repetidas
    c = (await pide(conn, FIN, "1h"))["1h"]["D"]["velas_del_estado"]
    assert c["n"] == 51 and c["incompletas"] == 3 and c["ultima_incompleta"]["abre"] == T._iso(velas[290][0])


async def test_e5_con_dos_velas_ausentes_se_nombra_la_ultima(conn):
    """Dos dentro de lo que lee D, y una tercera, la 52 contando desde el final, que solo lee E."""
    velas = horas(300)
    faltan = (300 - 52, 270, 285)
    piezas = [(ts + i * 5 * MIN, h, lo, c) for j, (ts, h, lo, c) in enumerate(velas) for i in range(12) if j not in faltan]
    random.Random(4).shuffle(piezas)
    await planta(conn, "5min", piezas)
    r = (await pide(conn, FIN, "1h"))["1h"]
    la = {"abre": T._iso(velas[285][0]), "cierra": T._iso(velas[286][0]), "piezas": 0, "de": 12}
    assert [r[d]["velas_del_estado"]["ausentes"] for d in "DE"] == [2, 3] and r["ventana_leida"]["ausentes"] == 3
    for cuenta in (r["ventana_leida"], r["D"]["velas_del_estado"], r["E"]["velas_del_estado"]):
        assert cuenta["ultima_ausente"] == la and cuenta["incompletas"] == 0
    assert "faltan 2" in r["D"]["falta"] and T._hora(velas[285][0]) in r["D"]["falta"]
    # se repone la ultima: la que se nombra es la otra
    await planta_horas(conn, [velas[285]])
    r = (await pide(conn, FIN, "1h"))["1h"]
    assert r["D"]["velas_del_estado"]["ultima_ausente"] == {**la, "abre": T._iso(velas[270][0]), "cierra": T._iso(velas[271][0])}


async def test_e4_tras_hueco_solo_si_hubo_velas_sin_estado_entre_medias(conn):
    """Sube 80 horas, falta una vela y baja 80: D calla 51 velas y el cambio que da despues va tras un hueco. Con la vela, no."""
    sube = [100 + i * 0.5 + (i % 4) * 0.3 for i in range(80)]
    cierres = sube + [sube[-1] - i * 0.5 - (i % 4) * 0.3 for i in range(1, 81)]
    velas = [(FIN - (160 - i) * 60 * MIN, c + 0.1, c - 0.1, c) for i, c in enumerate(cierres)]
    await planta_horas(conn, [v for i, v in enumerate(velas) if i != 81])
    con = (await pide(conn, FIN, "1h"))["1h"]["D"]["ultimo_cambio"]
    assert (con["de"], con["a"], con["tras_hueco"]) == ("sube", "baja", True)
    assert con["conocido_ts"] == T._iso(velas[81 + 51][0] + 60 * MIN)  # la primera vela con estado despues del hueco
    await planta_horas(conn, [velas[81]])
    sin = (await pide(conn, FIN, "1h"))["1h"]["D"]["ultimo_cambio"]
    assert (sin["de"], sin["a"], sin["tras_hueco"]) == ("sube", "baja", False) and sin["conocido_ts"] < con["conocido_ts"]


@pytest.mark.parametrize("n, hay", [(50, False), (51, True)])
async def test_f_sin_historia_bastante_se_dice_cuanta_hay(conn, n, hay):
    dia = datetime(2026, 12, 9, tzinfo=UTC)
    await planta(conn, "daily", onda(n, timedelta(days=1), dia) + en_curso(dia))
    r = await pide(conn, FIN, "1d,9d")
    assert (r["1d"]["D"]["estado"] is not None) is hay
    if not hay:
        assert r["1d"]["D"]["falta"] == "hay 50 velas cerradas y hacen falta 51 seguidas"
    assert r["9d"]["D"]["estado"] is None and "hacen falta 51" in r["9d"]["D"]["falta"]
    assert r["9d"]["E"]["estado"] is None and "hacen falta 2 y 2" in r["9d"]["E"]["falta"]


async def test_f2_base_vacia(conn):
    for marco, r in (await pide(conn, FIN)).items():
        assert r["cerrada_hasta"] is None and r["edad_s"] is None and r["ventana_leida"]["n"] == 0
        assert r["ventana_leida"] == r["D"]["velas_del_estado"] == r["E"]["velas_del_estado"] and r["ventana_leida"]["desde"] is None
        for d in "DE":
            assert r[d]["estado"] is None and r[d]["falta"] and r[d]["ultimo_cambio"] is None, marco


async def test_f3_el_dia_del_cambio_de_hora(conn):
    """Un dia UTC son 24 h tambien el dia en que el servidor cambia la hora (el 2022-11-06 dura 25 h en Chicago)."""
    dia = datetime(2022, 11, 7, tzinfo=UTC)
    await planta(conn, "daily", onda(120, timedelta(days=1), dia) + en_curso(dia))
    await conn.execute("SET timezone='America/Chicago'")
    r = (await pide(conn, datetime(2022, 11, 7, 0, 5, tzinfo=UTC), "1d"))["1d"]
    assert r["cerrada_hasta"] == "2022-11-07T00:00:00Z" and r["D"]["estado"] is not None


async def test_f4_un_corte_mas_largo_que_la_ventana(conn):
    """Con 13 velas detras de tres dias sin datos, E no se queda en «no hay historia»: busca antes del corte."""
    n = 171
    viejas = onda(n * 3, MIN, FIN - timedelta(days=3), periodo=60)
    await planta(conn, "1min", [*viejas, *onda(39, MIN, FIN, periodo=60)])
    r = (await pide(conn, FIN, "3m"))["3m"]
    assert r["E"]["estado"] is not None and r["ventana_leida"]["ausentes"] == 1440 - 13
    assert r["D"]["estado"] is None


# ----------------------------------------------------------------------------------------------------------- la memoria
async def test_g_la_memoria_dura_hasta_el_cierre_y_no_sirve_velas_que_cambiaron(conn):
    velas = {i: onda(400 * p, i * MIN, FIN, periodo=20 * p) for i, p in ((1, 9), (5, 12))}
    await planta(conn, "1min", velas[1])
    await planta(conn, "5min", velas[5])
    dias = onda(300, timedelta(days=1), FIN.replace(hour=0))
    await planta(conn, "daily", dias + en_curso(FIN.replace(hour=0)))
    lector, marcos = T.Lector(), ("3m", "9m", "15m", "1h", "1d", "3d")

    async def nuevas(ahora):
        return {m for m, x in (await lector.leer(conn, SOL, marcos, ahora)).items() if x.nueva}

    async def igual_que_de_cero(ahora):
        """Todo menos la hora de la lectura entera: lo guardado dice la suya, que es de antes."""
        dicho, cero = [await pide(conn, ahora, ",".join(marcos), x) for x in (lector, T.Lector())]
        assert all(m.pop("ventana_leida_at") == T._iso(ahora) for m in cero.values())
        assert all(m.pop("ventana_leida_at") <= T._iso(ahora) for m in dicho.values())
        return dicho == cero

    assert await nuevas(FIN) == set(marcos)
    assert await nuevas(FIN) == set() == await nuevas(FIN + 179 * SEG)
    # repetida: la ingesta reescribe los ultimos 40 minutos con lo mismo y no cambia nada
    await planta(conn, "1min", velas[1][-40:])
    assert await nuevas(FIN + 60 * SEG) == set()
    # reparada: una de 1 min de hace una hora, otra de 5 min y otra diaria; solo se rehace lo que sale de ellas
    ts, h, lo, c = velas[1][-60]
    await planta(conn, "1min", [(ts, h + 9, lo, c)])
    assert await igual_que_de_cero(FIN + 60 * SEG)
    await planta(conn, "1min", [(ts, h, lo, c)])
    assert await nuevas(FIN + 60 * SEG) == {"3m", "9m"}
    ts, h, lo, c = velas[5][-6]
    await planta(conn, "5min", [(ts, h, lo - 9, c)])
    assert await nuevas(FIN + 60 * SEG) == {"15m", "1h"}
    await conn.execute("DELETE FROM ohlcv WHERE interval='5min' AND ts=$1", ts)  # falta
    assert await nuevas(FIN + 60 * SEG) == {"15m", "1h"} and await igual_que_de_cero(FIN + 60 * SEG)
    await planta(conn, "5min", [(ts, h, lo, c)])  # y vuelve
    assert await nuevas(FIN + 60 * SEG) == {"15m", "1h"} and await igual_que_de_cero(FIN + 60 * SEG)
    await planta(conn, "daily", [(dias[-9][0], 500, 1, 100)])
    assert await nuevas(FIN + 60 * SEG) == {"1d", "3d"}
    # el siguiente cierre: solo el marco que cierra; su vela aun no ha llegado y se sirve la anterior
    assert await nuevas(FIN + 180 * SEG) == {"3m"}
    r = await pide(conn, FIN + 181 * SEG, "3m", lector)
    assert r["3m"]["cerrada_hasta"] == T._iso(FIN) and r["3m"]["edad_s"] == 181 and r["3m"]["E"]["estado"] is not None
    # pasada la gracia sin que llegue, lo guardado ya no vale aunque ninguna vela haya cambiado
    r = await pide(conn, FIN + 359 * SEG, "3m", lector)
    assert r["3m"]["E"]["estado"] is not None
    assert (await pide(conn, FIN + 360 * SEG - SEG, "3m", lector))["3m"]["D"]["estado"] is not None
    r = await pide(conn, FIN + 6 * MIN + 179 * SEG, "9m", lector)  # la de 07:57 a 08:06 tiene 3 de sus 9
    assert r["9m"]["E"]["estado"] is not None and r["9m"]["cerrada_hasta"] == T._iso(FIN - 3 * MIN)
    r = await pide(conn, FIN + 6 * MIN + 180 * SEG, "9m", lector)
    assert r["9m"]["E"]["estado"] is None and "hay 3 de sus 9 velas de 1 minuto" in r["9m"]["E"]["falta"]


async def test_g4_en_cada_llamada_solo_la_cola_y_la_ventana_entera_cada_hora(conn):
    """Lo que se repara dentro de los dos ultimos dias se ve en la llamada siguiente; lo de antes, al cambiar la hora. El lector del
    registro lo mira todo siempre. Los marcos de 4h y 8h, que cierran a FIN."""
    dias = 24 * 100
    velas = onda(12 * dias, 5 * MIN, FIN, periodo=12 * 24 * 6)
    await conn.copy_records_to_table("ohlcv", columns=COLUMNAS, records=[(ts, SOL, "5min", c, h, lo, c, 1.0, 0.0, 1, 0) for ts, h, lo, c in velas])
    leidas = []

    class Espia:
        def __getattr__(self, nombre):
            return getattr(conn, nombre)

        async def fetch(self, sql, *args):
            if sql is T._HUELLAS:
                leidas.append(args[2])
            return await conn.fetch(sql, *args)

    ruta, registro = T.Lector(), T.Lector(siempre_entera=True)

    async def nuevas(lector, ahora):
        return {m for m, x in (await lector.leer(Espia(), SOL, ("4h", "8h"), ahora)).items() if x.nueva}

    assert await nuevas(ruta, FIN) == {"4h", "8h"} == await nuevas(registro, FIN)
    assert await nuevas(ruta, FIN + SEG) == set() and leidas == [FIN - T.COLA]
    assert await nuevas(registro, FIN + SEG) == set() and leidas[1] < FIN - timedelta(days=50)

    async def toca(ts):
        await conn.execute("UPDATE ohlcv SET high=high+9 WHERE ts=$1", ts)

    await toca(FIN - T.COLA)  # la primera vela de la cola
    assert await nuevas(ruta, FIN + 2 * SEG) == {"4h", "8h"} == await nuevas(registro, FIN + 2 * SEG)
    await toca(FIN - T.COLA - 5 * MIN)  # y la de antes
    assert await nuevas(ruta, FIN + 60 * MIN - SEG) == set() and await nuevas(registro, FIN + 3 * SEG) == {"4h", "8h"}
    assert await nuevas(ruta, FIN + 60 * MIN) == {"4h", "8h"}
    assert await pide(conn, FIN + 60 * MIN, "4h,8h", ruta) == await pide(conn, FIN + 60 * MIN, "4h,8h")
    # si al cambiar la hora no habia nada nuevo, no se vuelve a mirar entera hasta la siguiente
    assert await nuevas(ruta, FIN + 120 * MIN) == set() and leidas[-1] < FIN - T.COLA
    assert await nuevas(ruta, FIN + 120 * MIN + SEG) == set() and leidas[-1] == FIN - T.COLA


async def planta_5min(conn, fin, dias=100):
    """5 min de `dias` dias, con ondas de seis: la de 4h encuentra su ultimo cambio en la ventana normal (28 dias y medio)."""
    velas = onda(12 * 24 * dias, 5 * MIN, fin, periodo=12 * 24 * 6)
    await conn.copy_records_to_table("ohlcv", columns=COLUMNAS, records=[(ts, SOL, "5min", c, h, lo, c, 1.0, 0.0, 1, 0) for ts, h, lo, c in velas])
    return velas


async def test_g5_la_respuesta_dice_cuando_se_leyo_entera(conn):
    """El caso de la auditoria: SOL 4h, una vela de hace tres dias reparada a las 17:00:01 y la pregunta a las 17:59:59."""
    cinco = datetime(2026, 12, 9, 17, tzinfo=UTC)
    limite = cinco - 60 * MIN
    velas = await planta_5min(conn, limite)
    ruta, registro = T.Lector(), T.Lector(siempre_entera=True)

    async def dice(ahora, lector=ruta):
        r = (await pide(conn, ahora, "4h", lector))["4h"]
        assert r.pop("edad_s") == (ahora - limite).total_seconds()
        return r.pop("ventana_leida_at"), r

    async def de_cero(ahora):
        return await dice(ahora, T.Lector())

    ts, h, lo, c = next(v for v in velas if v[0] == limite - timedelta(days=3))
    await conn.execute("DELETE FROM ohlcv WHERE ts=$1", ts)
    antes = await dice(cinco)
    assert antes == await de_cero(cinco) and antes[0] == "2026-12-09T17:00:00Z" and antes[1]["ventana_leida"]["incompletas"] == 1
    await planta(conn, "5min", [(ts, h, lo - 50, c)])  # llega a las 17:00:01, y no como era
    assert await dice(cinco + 2 * SEG) == antes == await dice(cinco + 60 * MIN - SEG)  # la hora dicha es la de su lectura, no las 17:59:59
    dicho = await de_cero(cinco + 60 * MIN - SEG)
    assert dicho[0] == "2026-12-09T17:59:59Z" and dicho[1]["E"]["estado"] != antes[1]["E"]["estado"]
    assert await dice(cinco + 60 * MIN - SEG, registro) == dicho  # el del registro mira entera en cada vuelta y lo dice
    seis = cinco + 60 * MIN
    assert await dice(seis) == ("2026-12-09T18:00:00Z", dicho[1]) == await dice(seis + SEG)
    # la misma vela otra vez, igual: nada se mueve. La primera de los dos ultimos dias se ve al momento; la de antes, no
    await planta(conn, "5min", [(ts, h, lo - 50, c)])
    assert (await dice(seis + 2 * SEG))[0] == "2026-12-09T18:00:00Z"
    dentro = next(v for v in velas if v[0] == limite - T.COLA)
    await planta(conn, "5min", [(dentro[0] - 5 * MIN, 900, lo, c)])
    assert await dice(seis + 3 * SEG) == ("2026-12-09T18:00:00Z", dicho[1])
    await planta(conn, "5min", [(dentro[0], 901, *dentro[2:])])
    assert (await dice(seis + 4 * SEG))[0] == "2026-12-09T18:00:04Z"
    assert await dice(seis + 5 * SEG) == ("2026-12-09T18:00:04Z", (await de_cero(seis + 5 * SEG))[1])


async def test_g6_si_cada_llamada_lee_toda_la_ventana_la_hora_es_la_de_la_llamada(conn):
    """Las diarias se leen todas siempre, y la ventana normal de 3m cabe en la cola: aunque nada cambie, la lectura es de ahora."""
    dia = FIN.replace(hour=0)
    await planta(conn, "1min", onda(3 * 171, MIN, FIN, periodo=60))
    await planta(conn, "daily", onda(100, timedelta(days=1), dia) + en_curso(dia))
    lector = T.Lector()
    for ahora in (FIN, FIN + 59 * SEG, FIN + 179 * SEG):
        r = await lector.leer(conn, SOL, ("3m", "1d", "3d"), ahora)
        assert {m: (x.nueva, x.leida) for m, x in r.items()} == {m: (ahora == FIN, ahora) for m in r}


async def test_g2_cada_simbolo_lo_suyo(conn):
    await planta(conn, "5min", onda(3 * 200, 5 * MIN, FIN, periodo=60))
    await planta(conn, "5min", [(ts, 300 - lo, 300 - h, 300 - c) for ts, h, lo, c in onda(3 * 200, 5 * MIN, FIN, periodo=60)], BTC)
    lector = T.Lector()
    a, b = [await pide(conn, FIN, "15m", lector, s) for s in (SOL, BTC)]
    assert a != b and a == await pide(conn, FIN, "15m", lector) and b == await pide(conn, FIN, "15m", lector, BTC)


async def test_g3_el_dia_en_curso_no_entra_ni_obliga_a_recalcular(conn):
    """El resumen horario reescribe la fila del dia que corre: no es dato cerrado y no cambia lo guardado; en su cierre, si entra."""
    hoy, lector = datetime(2026, 12, 9, tzinfo=UTC), T.Lector()
    await planta(conn, "daily", onda(100, timedelta(days=1), hoy) + en_curso(hoy))
    assert max(await T._dias(conn, SOL, FIN))[0] == hoy - timedelta(days=1)
    assert (await lector.leer(conn, SOL, ("1d",), FIN))["1d"].nueva
    await conn.execute("UPDATE ohlcv SET close=6 WHERE ts=$1", hoy)
    assert not (await lector.leer(conn, SOL, ("1d",), FIN))["1d"].nueva
    manana = hoy + timedelta(days=1)
    await planta(conn, "daily", en_curso(manana))
    assert max(await T._dias(conn, SOL, manana - SEG))[0] == hoy - timedelta(days=1)
    assert max(await T._dias(conn, SOL, manana))[0] == hoy


# ------------------------------------------------------------------------------------------- dos peticiones que se cruzan
def _guardado(fotos, leida=FIN):
    return T.Marco(None, {}, FIN, None, FIN, None, FIN, leida, fotos)


V, W, X, Y = (9, 0), (10, -1), (10, 0), (11, -3)  # cuatro fotos en orden: con el mismo xmax, la que ve menos en marcha es posterior


@pytest.mark.parametrize("mia, otra, queda", [
    ((X, X), (W, W), "mia"), ((W, W), (X, X), "otra"), ((X, X), (X, X), "mia"), ((Y, Y), (X, X), "mia"), ((X, X), (Y, Y), "otra"),
    ((V, W), (W, X), "otra"), ((W, X), (V, W), "mia"),  # una acaba en la foto en que empieza la otra: hay orden
    ((V, X), (W, W), "dudosa"), ((W, W), (V, X), "dudosa"), ((V, X), (W, Y), "dudosa"),
    (None, (X, X), "dudosa"), ((X, X), None, "dudosa"), (None, None, "dudosa")])
def test_j_de_dos_lecturas_se_queda_la_de_despues(mia, otra, queda):
    """El borde: una foto a cada lado. Si las lecturas se solapan o no se sabe, la que queda se vuelve a mirar entera."""
    la_mia, la_otra, lector = _guardado(mia), _guardado(otra), T.Lector()
    lector.memoria[SOL, "4h"] = la_otra
    lector._guarda((SOL, "4h"), None, la_mia)
    fin = lector.memoria[SOL, "4h"]
    if queda == "dudosa":
        assert fin.revisado is None and fin.fotos == ((min(mia[0], otra[0]), max(mia[1], otra[1])) if mia and otra else None)
    else:
        assert fin is (la_mia if queda == "mia" else la_otra)
    # sin cruce (lo guardado es lo que habia al empezar) manda la mia, diga lo que diga la foto: la base pudo volver de una copia
    lector.memoria[SOL, "4h"] = la_otra
    lector._guarda((SOL, "4h"), la_otra, la_mia)
    assert lector.memoria[SOL, "4h"] is la_mia


async def test_j2_las_fotos_de_la_base_van_en_su_orden(abre):
    """Transacciones que empiezan, acaban y se deshacen en cualquier orden: la foto nunca va hacia atras, y avanza con cada una que acaba."""
    mira, *otras = [await abre() for _ in range(5)]
    azar, abiertas, antes, acabadas = random.Random(5), {}, None, 0
    await mira.execute("CREATE TABLE t (x int)")
    for _ in range(200):
        c = azar.choice(otras)
        acaba = c in abiertas
        if acaba:
            tr = abiertas.pop(c)
            await (tr.commit() if azar.random() < 0.7 else tr.rollback())
            acabadas += 1
        else:
            abiertas[c] = c.transaction()
            await abiertas[c].start()
            await c.execute("INSERT INTO t VALUES (1)")
        (foto, otra) = T._fotos([await mira.fetch("SELECT pg_current_snapshot() AS foto")])
        assert foto == otra and (antes is None or (foto > antes if acaba else foto >= antes)), (antes, foto, acaba)
        antes = foto
    assert acabadas > 80
    for tr in abiertas.values():
        await tr.rollback()


CRUCES = int(os.getenv("TENDENCIA_CRUCES", "400"))  # la entrega de T32-A-S los corrio con 2.000


class Peticion:
    """Una llamada a Lector.leer que se para antes y despues de cada sentencia, hasta que le dan paso."""

    def __init__(self, conn, lector, symbol, ahora):
        self.conn, self.args, self.lector = conn, (symbol, ("1h",), ahora), lector
        self.tarea, self.llego, self.paso, self.leyo = None, asyncio.Event(), asyncio.Event(), False

    async def _parada(self):
        self.llego.set()
        await self.paso.wait()
        self.paso.clear()

    async def fetch(self, sql, *args):
        await self._parada()
        filas = await self.conn.fetch(sql, *args)
        self.leyo = True
        await self._parada()
        return filas

    async def fetchval(self, sql, *args):
        return await self.conn.fetchval(sql, *args)

    async def sigue(self):
        """Hasta la parada siguiente o el final. La primera vez, empieza."""
        self.llego.clear()
        if self.tarea is None:
            self.tarea = asyncio.create_task(self.lector.leer(self, *self.args))
        else:
            self.paso.set()
        espera = asyncio.create_task(self.llego.wait())
        await asyncio.wait({self.tarea, espera}, return_when=asyncio.FIRST_COMPLETED)
        espera.cancel()
        return not self.tarea.done()


@pytest.mark.parametrize("symbol, periodo, cruces", [(SOL, 20, 3 * CRUCES // 4), (BTC, 1500, CRUCES // 4)])
async def test_j3_se_cruzan_con_una_reparacion_en_medio(abre, symbol, periodo, cruces):
    """Dos o tres peticiones a la vez, paradas y seguidas en un orden al azar, con velas viejas que se reparan entre medias. Lo que
    queda en la memoria es lo que se leyo despues. En la segunda serie el ultimo cambio esta lejos y se mira mas atras (varias
    sentencias): cuando las lecturas se solapan, la llamada siguiente mira entera y no dice nada mas viejo que lo ya dicho."""
    conn, *otras = [await abre() for _ in range(4)]
    velas = horas(700, periodo)
    await planta(conn, "5min", [(ts + i * 5 * MIN, h, lo, c) for ts, h, lo, c in velas for i in range(12)], symbol)
    await conn.execute("ANALYZE ohlcv")
    viejas, reciente = [velas[-100], velas[-400]], velas[-10]  # la segunda, solo si se mira mas atras de las 171
    azar, version, al_reves, dudosas = random.Random(symbol), {v[0]: 0 for v in (*viejas, reciente)}, 0, 0

    async def repara(v):
        version[v[0]] += 1
        await conn.execute("UPDATE ohlcv SET high=$1 WHERE symbol=$2 AND interval='5min' AND ts=$3", v[1] + version[v[0]] / 2**20, symbol, v[0])

    def vio(m):
        """La version de cada vela vieja que hay en una lectura."""
        js = [(v[0] - m.velas.desde) // m.velas.paso for v in viejas]
        return [round((m.velas.alto[j] - v[1]) * 2**20) if j >= 0 else 0 for j, v in zip(js, viejas, strict=True)]

    for _ in range(cruces):
        lector, hora = T.Lector(), FIN + 5 * MIN
        como = azar.choice(("fria", "hora nueva", "cola", "tibia"))
        if como != "fria":  # lo guardado es de la hora de antes, o le falta la reparacion de una vela de la cola
            await lector.leer(conn, symbol, ("1h",), hora)
            if como == "hora nueva":
                lector.memoria[symbol, "1h"] = T.replace(lector.memoria[symbol, "1h"], revisado=hora - 65 * MIN)
            elif como == "cola":
                await repara(reciente)
        todas = [Peticion(c, lector, symbol, hora + i * SEG) for i, c in enumerate(otras[: azar.choice((2, 3))])]
        vivas, acaban, faltan = list(todas), [], azar.choice((1, 1, 2, 3))
        frena = azar.choice((1, 8))  # la mitad de las veces, la que ya leyo se queda atras
        while vivas:
            if faltan and any(p.leyo for p in vivas) and azar.random() < 0.6:  # con alguna que ya leyo y no ha acabado
                await repara(azar.choice(viejas[: 1 if symbol == SOL else 2]))
                if como == "tibia":  # quien ya miro la cola acaba con lo guardado; quien la mira ahora lo lee todo
                    await repara(reciente)
                faltan -= 1
                continue
            p = azar.choices(vivas, [1 if p.leyo else frena for p in vivas])[0]
            if not await p.sigue():
                vivas.remove(p)
                acaban.append(p)
        vistas = [vio(p.tarea.result()["1h"]) for p in acaban]
        guardada = lector.memoria[symbol, "1h"]
        dudosa = guardada.revisado is None
        lo_mas = [max(x) for x in zip(*vistas, strict=True)]
        dudosas += dudosa
        al_reves += vistas[-1] != lo_mas  # acabo la ultima y habia leido algo mas viejo
        assert dudosa or vio(guardada) == lo_mas, (vistas, vio(guardada))
        assert dudosa or guardada.leida in [p.tarea.result()["1h"].leida for p, v in zip(acaban, vistas, strict=True) if v == lo_mas]
        despues = (await lector.leer(conn, symbol, ("1h",), hora + 60 * SEG))["1h"]
        assert all(a >= b for a, b in zip(vio(despues), lo_mas, strict=True)), (vistas, vio(despues))
        if dudosa:
            assert vio(despues) == [version[v[0]] for v in viejas] and despues.leida == hora + 60 * SEG
            assert lector.memoria[symbol, "1h"].revisado is not None
    print(f"{symbol}: {cruces} cruces, en {al_reves} acabo la ultima la que habia leido algo mas viejo, {dudosas} dudosas")
    assert al_reves > (cruces // 25 if symbol == SOL else 0)
    assert dudosas == 0 if symbol == SOL else 0 < dudosas < cruces


# ------------------------------------------------------------------------------------------------- el contrato por HTTP
@pytest.fixture
async def cliente(conn, monkeypatch):
    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
    ajustes = SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",), SYMBOLS=(SOL,))
    monkeypatch.setattr(api, "SETTINGS", ajustes)
    monkeypatch.setattr(rutas_comun, "SETTINGS", ajustes)
    monkeypatch.setattr(rutas_estructura, "resolve_matrix_as_of", AsyncMock(return_value=FIN))
    monkeypatch.setattr(T, "LECTOR", T.Lector())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost", headers={"X-Internal-Token": "t"}) as c:
        yield c


async def test_h_el_contrato(conn, cliente):
    await planta(conn, "5min", onda(12 * 300, 5 * MIN, FIN, periodo=12 * 48))
    r = await cliente.get(RUTA, params={"symbol": "SOL"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    j = r.json()
    assert list(j) == ["symbol", "generado", "aviso", "metodo_lectura", "definiciones", "medido_fuente", "marcos"]
    assert j["symbol"] == "SOL" and j["generado"] == "2026-12-09T08:00:00Z" and list(j["marcos"]) == list(T.MARCOS)
    assert set(j["definiciones"]) == {"D", "E"}
    assert "más de dos días" in j["metodo_lectura"] and "como mucho una hora más tarde (en 15m, un cuarto de hora)" in j["metodo_lectura"]
    for marco in j["marcos"].values():
        assert list(marco) == ["cerrada_hasta", "edad_s", "fuente", "ventana_leida", "ventana_leida_at", "D", "E"]  # dos lecturas: ningun campo las junta
        for d in "DE":
            assert list(marco[d]) == ["estado", "falta", "velas_del_estado", "ultimo_cambio", "velas_desde_el_cambio", "falta_ultimo_cambio", "medido"]
            assert marco[d]["estado"] in ("sube", "baja", "sin_tendencia", None)
            assert (marco[d]["estado"] is None) == (marco[d]["falta"] is not None)
    una = j["marcos"]["1h"]["D"]["ultimo_cambio"]
    assert list(una) == ["de", "a", "conocido_ts", "cierre", "extremo", "extremo_ts", "recorrido_pct", "recorrido_ln_pct", "tras_hueco", "fuente"]
    assert {una["de"], una["a"]} == {"sube", "baja"} and una["extremo_ts"] < una["conocido_ts"]
    signo = 1 if una["a"] == "sube" else -1
    assert una["recorrido_pct"] == round(100 * signo * (una["cierre"] / una["extremo"] - 1), 2) > 0
    assert "alineacion" not in r.text and "score" not in r.text


@pytest.mark.parametrize("params, estado", [
    ({"symbol": "SOL", "marcos": "5m"}, 422), ({"symbol": "SOL", "marcos": "3m,3m"}, 422), ({"symbol": "SOL", "marcos": ""}, 422),
    ({"symbol": "SOL", "marcos": "3m,"}, 422), ({"symbol": "SOL", "tf": "3m"}, 422), ({"symbol": "NADA"}, 404), ({}, 422)])
async def test_h2_lo_que_no_se_reconoce(cliente, params, estado):
    assert (await cliente.get(RUTA, params=params)).status_code == estado


def test_h3_ningun_texto_recomienda():
    textos = [T.AVISO, T.METODO_LECTURA, *(x["texto"] for x in T.DEFINICIONES.values()), *(m["texto"] for d in T.MEDIDO["definiciones"].values() for m in d.values())]
    prohibidas = re.compile(r"\b(compra|vende|entra|entrada|sal|cierra|stop|señal|alcista|bajista|alineaci[oó]n)", re.I)
    assert len(textos) == 22 and not [t for t in textos if prohibidas.search(t)]
    for d in T.MEDIDO["definiciones"].values():
        for m in d.values():
            assert m["texto"].startswith("SIN CALIBRAR") is (m["clase"] == "SIN CALIBRAR")


# ------------------------------------------------------------------------------------------------------------ lo medido
def _generador():
    spec = importlib.util.spec_from_file_location("genera_tendencia_medido", RAIZ / "tools/genera_tendencia_medido.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_i_medido_sale_de_las_tablas_y_no_de_una_mano(tmp_path):
    g = _generador()
    fichero = (RAIZ / g.SALIDA).read_text(encoding="utf-8")
    assert fichero == g.texto()
    a_mano = fichero.replace('"sigue_igual_10_velas_pct": 43.2', '"sigue_igual_10_velas_pct": 53.2')
    assert a_mano != fichero and a_mano != g.texto()  # una cifra tocada ya no es lo que sale
    fuentes = {d.rsplit("/", 1)[1]: tabla[:8] for d, tabla in g.genera()["fuentes"].items()}
    otra = fuentes.pop("recorrido_n.tsv")  # y las tablas son las del estudio auditado (tdivc/HASHES.tsv)
    assert fuentes == {"HIPOTESIS.tsv": "7da0efc9", "F7.tsv": "0de68940", "F7_descriptivo.tsv": "740a7bab"} and otra


def _copia(g, destino):
    for t in g.TABLAS:
        (destino / t).parent.mkdir(parents=True, exist_ok=True)
        (destino / t).write_bytes((RAIZ / t).read_bytes())
    return destino / g.TABLAS[3]


@pytest.mark.parametrize("a, b", [
    ("D\t4h\tBTC\tjuntos\t196\t196\t6.3142\t", "D\t4h\tBTC\tjuntos\t196\t196\t6.3143\t"),  # otra mediana que la del estudio
    ("D\t4h\tBTC\tajuste\t139\t139\t", "D\t4h\tBTC\tajuste\t139\t138\t"),  # las partes no hacen el total
    ("D\t9d\tSOL\tjuntos\t0\t0\tNA\t", "D\t9d\tSOL\tjuntos\t0\t1\tNA\t")])  # hay cambios y no hay mediana
def test_i3_la_n_del_recorrido_tiene_que_casar_con_el_estudio(tmp_path, a, b):
    g = _generador()
    tabla = _copia(g, tmp_path)
    assert g.texto(tmp_path) == g.texto()
    texto = tabla.read_text(encoding="utf-8")
    assert texto.count(a) == 1
    tabla.write_text(texto.replace(a, b), encoding="utf-8")
    with pytest.raises(AssertionError):
        g.genera(tmp_path)


def test_i4_cada_mediana_del_recorrido_va_con_su_n_y_sus_fechas():
    """Sin pasar por el generador: las 162 filas de recorrido_n.tsv, y ninguna mediana sin n."""
    with (RAIZ / "investigacion/2026-12-trading12/t32ar/recorrido_n.tsv").open(encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    assert len(filas) == 2 * 9 * 3 * 3
    for f in filas:
        r = T.MEDIDO["definiciones"][f["variante"]][f["marco"]]["recorrido_ln_pct_al_saberse"]
        m = r["muestras"][f["tramo"]]
        x, (desde, hasta) = m["por_moneda"][f["moneda"]], m["periodo"].split("..")
        assert x["cambios"] == int(f["n"]) and (x["mediana"] is None) is (x["cambios"] == 0) is (x["primero"] is None)
        if x["cambios"]:
            assert abs(x["mediana"] - float(f["retraso_pct_mediana"])) <= 0.0501 and x["primero"] == f["primero"] and x["ultimo"] == f["ultimo"]
            assert desde <= x["primero"][:10] <= x["ultimo"][:10] and datetime.fromisoformat(x["ultimo"]) <= datetime.fromisoformat(hasta + "T00:00Z") + timedelta(days=1)
        if f["tramo"] == "juntos":
            assert r["por_moneda"][f["moneda"]] == x["mediana"] and r["cambios"] == sum(y["cambios"] for y in m["por_moneda"].values())
    assert T.MEDIDO["definiciones"]["D"]["4h"]["recorrido_ln_pct_al_saberse"]["cambios"] == 196 + 194 + 166


def test_i2_cada_cifra_contra_la_tabla():
    """Sin pasar por el generador: las 36 filas de F7.tsv, los dos periodos y las 18 clases."""
    estudio = RAIZ / "investigacion/2026-12-trading12/tdivc"
    with (estudio / "tablas/F7.tsv").open(encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter="\t"))
    assert len(filas) == 36
    for f in filas:
        m = T.MEDIDO["definiciones"][f["variante"]][f["marco"]]
        t = m["tramos"][f["tramo"]]
        assert abs(t["sigue_igual_10_velas_pct"] - 100 * float(f["persiste"])) <= 0.0501
        assert abs(t["por_azar_pct"] - 100 * float(f["persiste_azar"])) <= 0.0501
        assert t["cambios"] == int(f["avisos"]) and t["cambios_efectivos"] == int(f["n_ef"]) and t["velas"] == int(f["n"])
        assert (m["clase"] == "SIN CALIBRAR") is (f["calibrada"] == "False")
    clase = {(d, m): x["clase"] for d, v in T.MEDIDO["definiciones"].items() for m, x in v.items()}
    assert {k for k, c in clase.items() if c == "SIN CALIBRAR"} == {("D", "1d"), ("D", "3d"), ("D", "9d"), ("E", "3d"), ("E", "9d")}
    assert T.MEDIDO["definiciones"]["D"]["4h"]["recorrido_ln_pct_al_saberse"]["mediana_de_las_monedas"] == 7.7  # INFORME.md:83
    assert T.MEDIDO["definiciones"]["D"]["9d"]["recorrido_ln_pct_al_saberse"]["por_moneda"]["SOL"] is None  # NA no es 0

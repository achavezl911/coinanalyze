"""VEL-2 · repone-velas saca del fichero `trades` de la bolsa los minutos que a sus aggTrades les faltan.

El mundo de aqui es el del 2026-10-27: los aggTrades se cortan a mitad del minuto 2 y vuelven en el 30, con sus numeros seguidos, y las
operaciones sueltas y las velas de ese dia estan enteras. La verdad de cada vela se calcula aparte, orden a orden. El corte pequeño de los
ficheros reales de las tres monedas va en fixtures/binance_agujero_20261027.json.gz; lo medido con ellos enteros, en la entrega."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import random
import tracemalloc
import zipfile
from pathlib import Path

import pytest
import ses1_mercado as M
import test_vel1_velas as T
from repara_diario_siembra import esquema
from test_cab2_certifica import abre, estados, k04  # noqa: F401  (k04, fixture)
from test_vel1_velas import (  # noqa: F401  (_hoy y web, fixtures)
    BTC,
    PAR,
    RET,
    UN_DIA,
    V,
    _hoy,
    corre,
    filas,
    lotes,
    pisa,
    todo,
    web,
    zip_de,
)

from app.metrics import session_bounds

CUANTAS = 12                                   # operaciones sueltas de cada orden: las 56 del agujero son 672, mas de R.SALTO
SIN = 7                                        # el minuto del agujero en que no hubo nadie
POR_DIA = 1439 * 2                             # ordenes de un dia: los numeros siguen de un dia a otro
CAB_1M = "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,q,ignore"
REAL = json.loads(gzip.decompress((Path(__file__).parent / "fixtures/binance_agujero_20261027.json.gz").read_bytes()))


class Mundo:
    """Un dia de la bolsa: sus ordenes agregadas, las operaciones de cada una y las velas de un minuto que publica."""

    def __init__(self, dia) -> None:
        azar, ini, self.dia, self.ini = random.Random(str(dia)), V._seg(dia) * 1000, dia, V._seg(dia)
        numero, suelta = dia.toordinal() * POR_DIA, dia.toordinal() * POR_DIA * CUANTAS
        self.ordenes, self.sueltas, precio = [], [], 60_000.0
        for m in range(1440):
            for s in () if m == SIN else (azar.randrange(0, 30_000, 50), 59_995 if m % 7 == 3 else azar.randrange(30_000, 59_900, 50)):
                precio = next(x for x in iter(lambda: 60_000 + azar.randrange(5000) / 10, None) if x != precio)
                compra, de = azar.random() < .5, []
                for j in range(CUANTAS):                                  # la orden de las 59,995 acaba en el minuto siguiente
                    de.append((suelta, precio, azar.randrange(1, 900) / 1000, ini + m * 60_000 + s + j, compra))
                    suelta += 1
                self.ordenes.append((numero, precio, round(sum(x[2] for x in de), 3), de[0][0], de[-1][0], de[0][3], compra))
                self.sueltas += de
                numero += 1

    def agregadas(self, corta: bool = True) -> list[str]:
        """Sin las ordenes de despues de la primera del minuto 2 hasta la primera del 30, y los numeros seguidos."""
        fuera = [o[0] for o in self.ordenes if corta and self.ini * 1000 + 120_000 <= o[5] < self.ini * 1000 + 1_860_000][1:-1]
        quitadas = set(fuera)
        return [f"{n - (len(fuera) if fuera and n > fuera[-1] else 0)},{p!r},{q!r},{a},{b},{ms},{'false' if c else 'true'}"
                for n, p, q, a, b, ms, c in self.ordenes if n not in quitadas]

    def operaciones(self) -> list[str]:
        return [f"{i},{p!r},{q!r},{p * q:.4f},{ms},{'false' if c else 'true'}" for i, p, q, ms, c in self.sueltas]

    def velas_1m(self) -> list[str]:
        hechas, por_minuto = [], {}
        for x in self.sueltas:
            por_minuto.setdefault(x[3] // 60_000 * 60, []).append(x)
        for t in range(self.ini, self.ini + 86_400, 60):
            suyas = por_minuto.get(t, [])
            p = [x[1] for x in suyas] or [1.0]
            hechas.append(f"{t * 1000},{p[0]},{max(p)},{min(p)},{p[-1]},{round(sum(x[2] for x in suyas), 3)},{t * 1000 + 59_999},1,"
                          f"{len(suyas)},{round(sum(x[2] for x in suyas if x[4]), 3)},1,0")
        return hechas

    def sin_cruces(self) -> list[str]:
        """Las mismas velas, con la orden que cruza el minuto entera en el de su primera operacion."""
        hechas = []
        for t in range(self.ini, self.ini + 86_400, 60):
            o, h, lo, cierre, v, bv, n, _ = self.verdad(t, 60) or (1., 1., 1., 1., 0., 0., 0, 0)
            hechas.append(f"{t * 1000},{o},{h},{lo},{cierre},{v},{t * 1000 + 59_999},1,{n * CUANTAS},{bv},1,0")
        return hechas

    def verdad(self, t: int, segundos: int) -> tuple | None:
        suyas = [o for o in self.ordenes if t * 1000 <= o[5] < (t + segundos) * 1000]
        if not suyas:
            return None
        p = [o[1] for o in suyas]
        return (p[0], max(p), min(p), p[-1], round(sum(o[2] for o in suyas), 3), round(sum(o[2] for o in suyas if o[6]), 3), len(suyas),
                sum(o[6] for o in suyas))


MUNDOS: dict = {}


def mundo(dia) -> Mundo:
    return MUNDOS.setdefault(dia, Mundo(dia))


def publica(web, dia, *, corta: bool = True, trades: list[str] | None = None, velas: list[str] | None = None) -> Mundo:  # noqa: F811
    m = mundo(dia)
    web.dia(dia, m.agregadas(corta))
    if corta:
        web.pon(f"{PAR}-trades-{dia}", zip_de(f"{PAR}-trades-{dia}", trades if trades is not None else m.operaciones(), V.CABECERA_TRADES))
        web.pon(f"{PAR}-1m-{dia}", zip_de(f"{PAR}-1m-{dia}", velas or m.velas_1m(), CAB_1M))
    return m


async def siembra(c, m: Mundo, *intervalos: str, sin: tuple[int, ...] = ()) -> None:
    """Las velas buenas del dia; sin las de un minuto de `sin`."""
    for i in intervalos or ("1min",):
        paso = V.SEGUNDOS[i]
        await V.ohlcv.upsert(c, [(V._hora(t), BTC, i, *v) for t in range(m.ini, m.ini + 86_400, paso)
                                 if (v := m.verdad(t, paso)) and not (i == "1min" and (t - m.ini) // 60 in sin)])


@pytest.fixture
def D(_hoy):  # noqa: F811
    return T.HOY - 20 * UN_DIA


@pytest.fixture(autouse=True)
def _ajustes():
    yield
    V.get_settings.cache_clear()


def pide(web) -> list[str]:  # noqa: F811
    x = [n.removeprefix(PAR + "-") for n in web.pedido]
    web.pedido.clear()
    return x


# ------------------------------------------------------------------------------------------------- la vela que falta
async def test_la_vela_que_falta_sale_del_trades_y_sus_dos_huecos_se_cierran(web, tmp_path, k04, D):  # noqa: F811
    async with esquema() as c:
        m = publica(web, D)
        t = m.ini + 180
        await siembra(c, m, sin=(3,))
        for i in ("5min", "4hour", "daily"):                              # las que lo contienen, con la suma que dejaba fuera el minuto
            paso, falta = V.SEGUNDOS[i], m.verdad(t, 60)
            await siembra(c, m, i)
            v = m.verdad(t - t % paso, paso)
            await pisa(c, i, t - t % paso, (*v[:4], round(v[4] - falta[4], 3), round(v[5] - falta[5], 3), v[6] - falta[6], v[7] - falta[7]))
        await abre(c, 2, 4, desde=D)
        await c.execute("UPDATE data_gap SET detected_at = start_ts + interval '5 minutes'")
        antes, nombre = await todo(c), await c.fetchval("SELECT current_schema()")
        assert k04(nombre)[0] == 1

        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path)      # en seco lo dice todo y no toca nada
        assert rc == 0 and await todo(c) == antes and not list(tmp_path.glob("repone-velas-*")), dicho
        assert "distintas=0 faltan=1 sobran=0 sin_juzgar=0" in dicho and dicho.count("distinta ") == 3
        assert "minutos_cortados=29 valen=29 al_juntar_iguales=1411/1411 numeros_que_faltan_seguidos=0" in dicho, dicho

        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path, escribe=True)
        assert rc == 0 and len(lotes(dicho)) == 4, dicho
        for i in ("1min", "5min", "4hour", "daily"):
            paso = V.SEGUNDOS[i]
            assert (await filas(c, i))[t - t % paso] == pytest.approx(m.verdad(t - t % paso, paso), abs=1e-6)
        assert (await estados(c))[:2] == [("recovered", None)] * 2        # los dos detectores, por el camino de siempre
        assert k04(nombre)[0] == 0
        marca, = [json.loads(x) for x in await c.fetchval("SELECT array_agg(recovery_metadata->'repone' ORDER BY id) FROM data_gap WHERE feed = 'ohlcv_1min'"
                                                          " AND detection_source = $1", V.FUENTE)]
        assert list(marca["ficheros"]) == [f"{PAR}-aggTrades-{D}.zip"]
        assert marca["trades"]["minutos"] == [V._dice(t)] and set(marca["trades"]["ficheros"]) == {f"{PAR}-trades-{D}.zip", f"{PAR}-1m-{D}.zip"}
        assert marca["trades"]["ficheros"][f"{PAR}-trades-{D}.zip"] == hashlib.sha256(web.hay[f"{PAR}-trades-{D}.zip"]).hexdigest()
        dia, = [json.loads(x) for x in await c.fetchval("SELECT array_agg(recovery_metadata->'repone') FROM data_gap WHERE feed = 'ohlcv_daily'")]
        assert len(dia["trades"]["minutos"]) == 28                         # los del agujero menos el que no tiene ninguna orden

        quedo = await todo(c)
        rc, otra = await corre(c, D, D + UN_DIA, "1min", tmp_path, escribe=True)  # la segunda no escribe
        assert rc == 0 and not lotes(otra) and await todo(c) == quedo and "distintas=0 faltan=0" in otra.splitlines()[-1], otra
        for lote in reversed(lotes(dicho)):
            assert await V.deshace(c, tmp_path / f"{lote}.json.gz", escribe=True, retencion=RET)
        assert await todo(c) == antes                                     # los mismos bytes


async def test_el_minuto_que_el_agujero_corta_sale_entero_y_no_mezclado(web, tmp_path, D):  # noqa: F811
    """El 2 y el 30 tienen ordenes en los aggTrades: la vela no es la suya, ni la suma de los dos ficheros."""
    async with esquema() as c:
        m = publica(web, D)
        await siembra(c, m, sin=(2, 30))
        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path, escribe=True)
        ahora = await filas(c, "1min")
        assert rc == 0 and all(ahora[m.ini + k * 60] == pytest.approx(m.verdad(m.ini + k * 60, 60), abs=1e-6) for k in (2, 30)), dicho
        assert m.ini + SIN * 60 not in ahora                              # sin nadie, no hay vela


@pytest.mark.parametrize(("que", "pide_trades"), [("todas bien", False), ("una mal", True), ("falta una", True), ("una casi bien", False), ("una declarada", True),
                                                  ("un hueco de antes, cerrado", False), ("falta una anterior a la serie", False),
                                                  ("la de la bolsa reparte distinto la orden que cruza", True)])
async def test_solo_se_pide_si_hace_falta(web, tmp_path, que, pide_trades, D):  # noqa: F811
    async with esquema() as c:
        m = publica(web, D, velas=mundo(D).velas_1m() if que.startswith("la de la bolsa") else mundo(D).sin_cruces())
        await siembra(c, m)
        t = m.ini + 720                                                   # ni cruza el minuto una orden suya ni la del de antes
        o, h, lo, cierre, v, bv, *n = m.verdad(t, 60)
        if que == "una mal":
            await pisa(c, "1min", t, (o, h, lo, cierre, v * .98, bv * .98, *n))
        elif que == "una casi bien":
            await pisa(c, "1min", t, (o, h, lo, cierre, v * .995, bv, *n))
        elif que == "falta una":
            await c.execute("DELETE FROM ohlcv WHERE ts = $1", V._hora(t))
        elif que == "una declarada":
            await abre(c, 12, 13, desde=D)
        elif que == "un hueco de antes, cerrado":
            await abre(c, 12, 13, desde=D)
            await c.execute("UPDATE data_gap SET status = 'recovered', resolved_at = now(), recovered_at = now(), recovered_by = 'otro', resolution_reason = 'x'")
        elif que == "falta una anterior a la serie":
            await c.execute("DELETE FROM ohlcv WHERE ts < $1", V._hora(t))
        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path, escribe=True)
        pedido = pide(web)
        assert (f"trades-{D}.zip" in pedido) is pide_trades and pedido.count(f"1m-{D}.zip") == 1, (pedido, dicho)
        assert ("del fichero trades" in dicho) is pide_trades and rc == (0 if que.startswith("la de la bolsa") else 2), dicho
        if not pide_trades:                                               # como antes de VEL-2: sin juzgar, con las mismas palabras
            assert f"sin juzgar {BTC} 1min " in dicho and f": {V.AGUJERO}\n" in dicho + "\n" and not lotes(dicho)
        assert (await filas(c, "1min"))[t][4] == pytest.approx(v * .995 if que == "una casi bien" else v, abs=1e-6)


async def test_un_dia_sin_agujero_pide_lo_mismo_y_guarda_los_mismos_bytes(web, tmp_path, D):  # noqa: F811
    async with esquema() as c:
        m = publica(web, D, corta=False)
        await siembra(c, m, sin=(3,))
        (tmp_path / "c").mkdir()
        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path / "c", escribe=True)
        assert rc == 0 and "trades" not in dicho and pide(web) == [f"aggTrades-{D}.zip.CHECKSUM", f"aggTrades-{D}.zip"]
        assert json.loads(await c.fetchval("SELECT recovery_metadata->>'repone' FROM data_gap WHERE feed = 'ohlcv_1min'")).keys() == {
            "lote", "fuente", "ficheros", "filas"}
        leido, = (tmp_path / "c/leidos").iterdir()
        dice = json.loads(gzip.decompress(leido.read_bytes()))
        assert list(dice) == ["lector", "fichero", "tramo", "sha256", "sumas", "primera", "ultima", "faltas", "minutos"] and dice["lector"] == 1


# ------------------------------------------------------------------------------------------------- lo que no vale
def quita(filas_: list[str], t: int) -> list[str]:
    """Sin una operacion de dentro del minuto t."""
    k = next(i for i, x in enumerate(filas_) if int(x.split(",")[4]) >= t * 1000 + 100) + 2
    return filas_[:k] + filas_[k + 1:]


def salta(filas_: list[str], t: int, cuantos: int) -> list[str]:
    """Las mismas operaciones, y desde una de dentro del minuto t los numeros van `cuantos` por delante."""
    k = next(i for i, x in enumerate(filas_) if int(x.split(",")[4]) >= t * 1000 + 100) + 2
    return filas_[:k] + [f"{int(x.split(',')[0]) + cuantos},{x.split(',', 1)[1]}" for x in filas_[k:]]


@pytest.mark.parametrize(("que", "dice"), [
    ("cortado antes del final", "solo "), ("cortado a mitad del minuto", "solo "), ("sin una operacion del minuto", "no suman lo que dice la vela"),
    ("faltan seis numeros y las sumas salen", "faltan 6 numeros de operacion"), ("faltan seis entre un minuto y otro", "faltan 6 numeros de operacion"),
    ("de otro dia", "no vale"), ("vacio", "no trae ninguna operacion"), ("sin su huella", "no es el del CHECKSUM"), ("sin publicar", "no esta publicado"),
    ("repetida", "no sigue a la"), ("otra cabecera", "cabecera inesperada"), ("un lado que no se entiende", "no vale"),
    ("la vela dice una operacion mas", "no suman lo que dice la vela"), ("la vela dice otro volumen comprador", "no suman lo que dice la vela"),
    ("la vela no habla", "no habla de ese minuto"), ("sin velas publicadas", "el fichero de velas de la bolsa no esta publicado"),
    ("cuatro de cada cien minutos no salen", "solo ")])
async def test_lo_que_no_se_prueba_no_se_escribe_y_se_dice(web, tmp_path, que, dice, D):  # noqa: F811
    async with esquema() as c:
        m = mundo(D)
        t, ops, velas, nombre = m.ini + 180, m.operaciones(), m.velas_1m(), f"{PAR}-trades-{D}"
        if que == "cortado antes del final":
            ops = ops[:len(ops) // 2]
        elif que == "cortado a mitad del minuto":
            ops = [x for x in ops if int(x.split(",")[4]) < t * 1000 + 59_000]
        elif que == "sin una operacion del minuto":
            ops = quita(ops, t)
        elif que == "faltan seis numeros y las sumas salen":
            ops = salta(ops, t, 6)
        elif que == "faltan seis entre un minuto y otro":                  # entre la ultima del 2 y la primera del 3
            k = next(i for i, x in enumerate(ops) if int(x.split(",")[4]) >= t * 1000)
            ops = ops[:k] + [f"{int(x.split(',')[0]) + 6},{x.split(',', 1)[1]}" for x in ops[k:]]
        elif que == "de otro dia":
            ops = mundo(D - UN_DIA).operaciones()
        elif que == "vacio":
            ops = []
        elif que == "repetida":
            ops = ops[:100] + ops[99:]
        elif que == "un lado que no se entiende":
            ops[50] = ops[50].rsplit(",", 1)[0] + ",maybe"
        elif que.startswith("la vela dice") or que == "la vela no habla":
            x = velas[3].split(",")
            x[8], x[9] = (str(int(x[8]) + 1), x[9]) if "operacion" in que else (x[8], f"{float(x[9]) + .001:.3f}")
            velas = velas[:3] + ([] if "habla" in que else [",".join(x)]) + velas[4:]
        elif que.startswith("cuatro"):                                    # otra regla de juntar ese dia: ordenes partidas, y las velas siguen
            ops = [x if i % 600 else x.rsplit(",", 1)[0] + (",true" if x.endswith("false") else ",false") for i, x in enumerate(ops)]
        publica(web, D, trades=ops, velas=velas)
        if que == "sin su huella":
            web.pon(nombre, web.hay[f"{nombre}.zip"], sello="0" * 64)
        elif que == "sin publicar":
            del web.hay[f"{nombre}.zip.CHECKSUM"]
        elif que == "sin velas publicadas":
            del web.hay[f"{PAR}-1m-{D}.zip.CHECKSUM"]
        elif que == "otra cabecera":
            web.pon(nombre, zip_de(nombre, ops, "id,price,qty,time,is_buyer_maker,quote_qty"))
        await siembra(c, m, sin=(3,))
        await abre(c, 2, 4, desde=D)
        antes = await todo(c)
        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path, escribe=True)
        assert rc == 2 and await todo(c) == antes and not lotes(dicho), dicho
        assert any(dice in x for x in dicho.splitlines() if x.startswith("sin juzgar")), dicho


@pytest.mark.parametrize("numeros", [0, 1, 5, 6])
def test_cinco_numeros_seguidos_pueden_faltar_y_seis_no(D, numeros):
    m = mundo(D)
    t, nombre = m.ini + 180, f"{PAR}-trades-{D}.csv"
    with zipfile.ZipFile(io.BytesIO(zip_de(nombre[:-4], salta(m.operaciones(), t, numeros), V.CABECERA_TRADES))) as z:
        o = V.lee_trades(z, nombre, m.ini, m.ini + 86_400)
    buenos = {x: m.verdad(x, 60) for x in range(m.ini, m.ini + 86_400, 60) if m.verdad(x, 60)}
    valen, no, dicho = V.de_trades(buenos, [t, t + 60], D, o, publicadas_de(m))
    assert (sorted(valen), sorted(no)) == (([t, t + 60], []) if numeros < 6 else ([t + 60], [t])) and f"faltan_seguidos={numeros}" in dicho
    assert o.sin_numero == numeros and o.minutos == buenos                # juntar no mira el numero: la orden pasa por encima


def publicadas_de(m: Mundo) -> dict[int, tuple]:
    return {int(x[0]) // 1000: (float(x[5]), int(x[8]), float(x[9]), *map(float, x[1:5])) for x in (y.split(",") for y in m.velas_1m())}


@pytest.mark.parametrize(("mal", "vale"), [(0, True), (1, True), (2, False)])
def test_el_borde_de_los_995_de_cada_mil(mal, vale):
    """Doscientos minutos fuera del agujero: con uno que no sale, el 99,5 % justo, vale; con dos, no."""
    d = T.HOY - 20 * UN_DIA
    ini, f = V._seg(d), (1., 2., 1., 2., 5., 2., 4, 1)
    o = V.Ordenes({ini + k * 60: f for k in range(202)}, (1, ini * 1000, 1), (9, (ini + 203 * 60) * 1000, 9), [],
                  {ini + k * 60: (5., 4, 2., 0) for k in range(204)})
    nuestros = {ini + k * 60: (*f[:6], 3, 1) if k <= mal else f for k in range(1, 202) if k != 100}
    del o.minutos[ini]
    valen, no, _ = V.de_trades(nuestros, [ini + 6000], d, o, {ini + 6000: (5., 4, 2., 1, 1, 1, 1)})
    assert (list(valen) == [ini + 6000]) is vale and bool(no) is not vale


def test_el_primer_minuto_del_dia_y_el_ultimo_no_tienen_con_que_probarse(D):
    m = mundo(D)
    with zipfile.ZipFile(io.BytesIO(zip_de("x", m.operaciones(), V.CABECERA_TRADES))) as z:
        o = V.lee_trades(z, "x.csv", m.ini, m.ini + 86_400)
    buenos = {x: m.verdad(x, 60) for x in range(m.ini, m.ini + 86_400, 60) if m.verdad(x, 60)}
    borde = [m.ini, m.ini + 60, m.ini + 86_400 - 120, m.ini + 86_400 - 60]
    valen, no, _ = V.de_trades(buenos, borde, D, o, publicadas_de(m))
    assert sorted(valen) == borde[1:3] and set(no.values()) == {"el fichero trades no trae una operacion de antes y otra de despues de ese minuto"}


# ------------------------------------------------------------------------------------------------- juntar
@pytest.mark.parametrize(("ops", "ordenes"), [
    ([(0, 10, 1, "a"), (100, 10, 1, "a")], 1), ([(0, 10, 1, "a"), (101, 10, 1, "a")], 2),   # los 100 ms, dentro
    ([(0, 10, 1, "a"), (60, 10, 1, "a"), (120, 10, 1, "a")], 2),                            # desde la primera, no desde la de antes
    ([(0, 10, 1, "a"), (0, 11, 1, "a")], 2), ([(0, 10, 1, "a"), (0, 10, 1, "b")], 2),       # otro precio, otro lado
    ([(0, 10, 1, "a"), (1, 11, 1, "a"), (2, 10, 1, "a")], 3)])                              # la de en medio las separa
def test_que_se_junta_en_una_orden(ops, ordenes):
    crudo = [f"{i + 1},{p},{q},0,{ms},{'true' if lado == 'a' else 'false'}" for i, (ms, p, q, lado) in enumerate(ops)]
    with zipfile.ZipFile(io.BytesIO(zip_de("x", crudo, V.CABECERA_TRADES))) as z:
        o = V.lee_trades(z, "x.csv", 0, 86_400)
    assert o.minutos[0][6] == ordenes and o.minutos[0][4] == len(ops) and o.sueltas == {0: (float(len(ops)), len(ops), float(sum(x[3] == "b" for x in ops)), 0)}


def test_la_orden_que_cruza_el_minuto_es_del_de_su_primera_y_la_suelta_del_suyo():
    crudo = ["1,10,1,0,59990,false", "2,10,2,0,60010,false", "4,10,4,0,240000,true"]
    with zipfile.ZipFile(io.BytesIO(zip_de("x", crudo, None))) as z:      # sin cabecera, como los de antes de 2023
        o = V.lee_trades(z, "x.csv", 0, 86_400)
    assert o.minutos == {0: (10., 10., 10., 10., 3., 3., 1, 1), 240: (10., 10., 10., 10., 4., 0., 1, 0)}
    assert o.sueltas == {0: (1., 1, 1., 0), 60: (2., 1, 2., 1), 120: (0., 0, 0., 1), 180: (0., 0, 0., 1), 240: (4., 1, 0., 1)} and o.sin_numero == 1


@pytest.mark.parametrize("par", list(REAL))
def test_con_lo_real_del_2026_10_27(par):
    """El minuto 1 esta en los dos ficheros y sale igual; el 2, el 3 y sus vecinas suman lo que dice la vela de la bolsa. A los tres les
    faltan numeros sueltos de operacion, como a casi todos los de ese dia, y valen (VEL2-N1); sin una operacion de verdad, el 3 no."""
    d, filas_, i, ms = V.date(2026, 10, 27), [], 0, 0
    ini = V._seg(d)
    for x in REAL[par]["trades"]:
        n, p, q, dt, maker = x.split(",")
        i, ms = i + int(n), ms + int(dt)
        filas_.append(f"{i},{p},{q},0,{ms},{'true' if maker == '1' else 'false'}")
    with zipfile.ZipFile(io.BytesIO(zip_de("x", filas_, V.CABECERA_TRADES))) as z:
        o = V.lee_trades(z, "x.csv", ini, ini + 86_400)
    with zipfile.ZipFile(io.BytesIO(zip_de("x", REAL[par]["aggTrades"]))) as z:
        suyo = V.lee_ordenes(z, "x.csv", ini, ini + 86_400)
    with zipfile.ZipFile(io.BytesIO(zip_de("x", REAL[par]["1m"], CAB_1M))) as z:
        publicadas = V.lee_publicadas(z, "x.csv")
    for borde in (0, 240):
        del o.minutos[ini + borde]                                        # de los dos minutos del borde solo hay una operacion
    assert o.minutos[ini + 60] == suyo.minutos[ini + 60] and all(o.sueltas[t][:3] == x[:3] for t, x in publicadas.items())
    assert o.minutos[ini + 180] == {"BTCUSDT": (80140.0, 80198.9, 80139.9, 80165.6, 58.931, 41.865, 740, 527),
                                    "ETHUSDT": (2323.91, 2325.56, 2323.3, 2324.32, 1926.213, 1305.355, 739, 409),
                                    "SOLUSDT": (100.93, 101.02, 100.9, 100.95, 8498.35, 5479.89, 243, 125)}[par]
    cortados, nuestros = [ini + 120, ini + 180], {ini + 60: suyo.minutos[ini + 60]}
    valen, no, dicho = V.de_trades(nuestros, cortados, d, o, publicadas)
    assert valen == {t: o.minutos[t] for t in cortados} and not no and "seguidos=0" not in dicho    # les faltan de verdad
    k = next(i for i, x in enumerate(filas_) if int(x.split(",")[4]) >= (ini + 180) * 1000 + 20_000)
    with zipfile.ZipFile(io.BytesIO(zip_de("x", filas_[:k] + filas_[k + 1:], V.CABECERA_TRADES))) as z:
        o = V.lee_trades(z, "x.csv", ini, ini + 86_400)
    for borde in (0, 240):
        del o.minutos[ini + borde]
    valen, no, _ = V.de_trades(nuestros, cortados, d, o, publicadas)
    assert list(valen) == cortados[:1] and no == {ini + 180: "las operaciones del fichero trades no suman lo que dice la vela de la bolsa"}


# ------------------------------------------------------------------------------------------------- lo leido, lo recibido y la prueba
async def test_lo_leido_del_trades_sirve_la_segunda_vez_y_solo_si_es_del_mismo_fichero(web, tmp_path, D):  # noqa: F811
    async with esquema() as c:
        m = publica(web, D)
        await siembra(c, m, sin=(3,))
        primera = (await corre(c, D, D + UN_DIA, "1min", tmp_path))[1]
        assert f"trades-{D}.zip" in pide(web)
        assert (await corre(c, D, D + UN_DIA, "1min", tmp_path))[1] == primera
        assert not {f"trades-{D}.zip", f"aggTrades-{D}.zip"} & set(pide(web))
        web.pon(f"{PAR}-trades-{D}", zip_de(f"{PAR}-trades-{D}", quita(m.operaciones(), m.ini + 180), V.CABECERA_TRADES))   # la bolsa lo cambia
        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path)
        assert rc == 2 and f"trades-{D}.zip" in pide(web) and "no suman lo que dice la vela" in dicho


async def test_recibido_sale_lo_mismo_sin_bajar_ordenes_y_la_prueba_lo_compara(web, tmp_path, capsys, D):  # noqa: F811
    m = publica(web, D)
    nombres = [f"{PAR}-{x}-{D}.zip" for x in ("aggTrades", "trades")]
    zips = tmp_path / "zips"
    zips.mkdir()
    for n in nombres:
        (zips / n).write_bytes(web.hay[n])

    def junto(que: list[str], en: str):
        assert V.main(["--lee", *(str(zips / n) for n in que), "--en", str(tmp_path / en)]) == 0
        assert V.main(["--junta", str(tmp_path / en)]) == 0
        tar = tmp_path / f"{en}.tar"
        return V.SES.Recibidos(tar, hashlib.sha256(tar.read_bytes()).hexdigest(), V.CABECERA_LEIDOS)

    async def con(recibidos, copias: str) -> tuple[int, str]:
        dicho: list[str] = []
        (tmp_path / copias).mkdir()
        rc = await V.repone(c, V.S.Despacio(), D, D + UN_DIA, "1min", escribe=False, retencion=RET, copias=tmp_path / copias, symbols=(BTC,),
                            log=dicho.append, recibidos=recibidos)
        return rc, "\n".join(dicho)
    async with esquema() as c:
        await siembra(c, m, sin=(3,))
        los_dos = junto(nombres, "dos")
        pide(web)
        rc, dicho = await con(los_dos, "a")
        assert rc == 0 and not {n.removeprefix(PAR + "-") for n in nombres} & set(pide(web))
        assert dicho == (await con(None, "b"))[1]
        rc, dicho = await con(junto(nombres[:1], "uno"), "c")             # sin el trades en lo recibido no se baja: se dice cual falta
        assert rc == 2 and f"{nombres[1]}: no viene en lo recibido" in dicho
    capsys.readouterr()
    red = V.S.Despacio()
    assert V.prueba(red, los_dos, nombres[1]) == 0 and "igual byte a byte" in capsys.readouterr().out
    monkey = V.Ficheros(red, recibidos=los_dos)
    dice = json.loads(V._abierto(monkey.recibido(nombres[1])))
    for cambia in ({"sin_numero": 1}, {"sueltas": dice["sueltas"][1:]}, {"sueltas": [[t, v + 1, *x] for t, v, *x in dice["sueltas"]]},
                   {"lector": 2}, {"fichero": nombres[0]}):
        with pytest.raises(V.Malo):
            V.de_leido(gzip.compress(json.dumps(dice | cambia).encode()), nombres[1])
    for malo in (f"{PAR}-trades-{D:%Y-%m}.zip", f"XX-trades-{D}.zip"):    # de trades, solo el de un dia y de los nuestros
        with pytest.raises(V.Malo):
            V.tramo_de(malo)


def test_leerlo_no_guarda_las_operaciones(D):
    """Memoria constante: tres veces mas operaciones por minuto no piden mas de lo que pesa un minuto."""
    crudo = zip_de("x", [f"{i + 1},{60_000 + i % 7},0.001,60,{i * 200},{'true' if i % 3 else 'false'}" for i in range(400_000)], V.CABECERA_TRADES)
    tracemalloc.start()
    with zipfile.ZipFile(io.BytesIO(crudo)) as z:
        o = V.lee_trades(z, "x.csv", 0, 86_400)
    pico = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert sum(x[1] for x in o.sueltas.values()) == 400_000 and pico < 3_000_000


# ------------------------------------------------------------------------------------------------- lo que contiene a esos minutos
async def test_la_sesion_que_lo_contiene_tambien_queda_con_su_suma(web, tmp_path, monkeypatch, D):  # noqa: F811
    """Por la regla de CAB-2, sin nada nuevo: el tramo pedido tiene que llevar los dos dias de la sesion."""
    monkeypatch.setenv("DAILY_LOOKBACK_DAYS", "2")
    V.get_settings.cache_clear()
    async with esquema() as c:
        dias = [publica(web, D - UN_DIA, corta=False), publica(web, D)]
        t = dias[1].ini + 180
        for m in dias:
            await siembra(c, m, sin=(3,) if m.dia == D else ())
            quieto = m.verdad(m.ini + SIN * 60 - 60, 60)                  # la bolsa falsa calla un minuto al dia; la sesion se quiere entera
            await pisa(c, "1min", m.ini + SIN * 60, quieto)
        sesion, = [s for s in V.SES.sesiones_de(V._hora(t), V._hora(t + 60))]
        ini, fin = session_bounds(sesion)
        assert ini.date() == D - UN_DIA
        await M.nueva(c, BTC, sesion, 1, price_open=1., price_close=1., price_high=1., price_low=1., volume_usd=1., cvd_fut_usd=1., tx_count=1)
        rc, dicho = await corre(c, D, D + UN_DIA, "1min", tmp_path)
        assert rc == 2 and f"sin mirar: tiene minutos fuera de lo que se ha comprobado; pide del {D - UN_DIA} al {D + UN_DIA}" in dicho, dicho
        rc, dicho = await corre(c, D - UN_DIA, D + UN_DIA, "1min", tmp_path, escribe=True)
        assert rc == 0 and "sesiones que los contienen=1 cambiadas=1 sin_mirar=0" in dicho, dicho
        suma = await c.fetchrow("SELECT sum(volume * close) AS v, sum(tx) AS tx FROM ohlcv WHERE interval = '1min' AND ts >= $1 AND ts < $2", ini, fin)
        hay = await c.fetchrow("SELECT volume_usd, tx_count FROM daily_session_agg WHERE session_date = $1", sesion)
        assert math.isclose(hay["volume_usd"], suma["v"], rel_tol=1e-9) and hay["tx_count"] == suma["tx"]


@pytest.mark.parametrize("intervalo", ["5min", "4hour", "daily"])
async def test_las_velas_mayores_por_su_cuenta(web, tmp_path, intervalo, D):  # noqa: F811
    async with esquema() as c:
        m, paso = publica(web, D), V.SEGUNDOS[intervalo]
        await siembra(c, m, intervalo)
        v = m.verdad(m.ini, paso)
        await pisa(c, intervalo, m.ini, (v[0], v[1] + 5, *v[2:]))         # un maximo que no es
        rc, dicho = await corre(c, D, D + UN_DIA, intervalo, tmp_path, escribe=True)
        assert rc == 0 and (await filas(c, intervalo))[m.ini] == pytest.approx(v, abs=1e-6), dicho


async def test_el_agujero_dentro_del_fichero_del_mes(web, tmp_path):  # noqa: F811
    fin = T.HOY.replace(day=1)
    ini = (fin - UN_DIA).replace(day=1)
    async with esquema() as c:
        dias = [ini + k * UN_DIA for k in range((fin - ini).days)]
        hoyo = dias[4]
        juntas = [x.split(",", 1)[1] for d in dias for x in mundo(d).agregadas(corta=d == hoyo)]
        nombre = f"{PAR}-aggTrades-{ini:%Y-%m}"
        web.pon(nombre, zip_de(nombre, [f"{i},{x}" for i, x in enumerate(juntas)]))   # los numeros de orden, seguidos todo el mes
        m = publica(web, hoyo)
        for d in dias:
            web.hay.pop(f"{PAR}-aggTrades-{d}.zip", None)
        await siembra(c, m, "daily")
        v = m.verdad(m.ini, 86_400)
        await pisa(c, "daily", m.ini, (*v[:4], v[4] * .9, v[5] * .9, *v[6:]))
        rc, dicho = await corre(c, ini, fin, "daily", tmp_path)
        assert rc == 0 and f"distinta {BTC} daily {V._dice(m.ini)}" in dicho and "distintas=1 " in dicho, dicho
        assert f"trades-{hoyo}.zip" in pide(web)

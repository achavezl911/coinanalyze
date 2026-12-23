"""LR8-B · OKX se repone desde sus ficheros diarios: el volumen de cada celda, exacto; la cuenta de operaciones, marcada como de otra
fuente (repone.cuenta_ajena), y ninguna grande nueva. Quien usa la cuenta o el tamano aparta esos minutos; quien usa el volumen, no.
Contra Postgres de verdad."""
from __future__ import annotations

import base64
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import random
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from test_lr2_copia import base, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone import RedOkx, _okx
from test_orderflow_repone_pg import MIN, M, R, bd, dsn, hueco, ms  # noqa: F401 -- bd y dsn son fixtures

from app import flujo_neto
from app import orderflow as OF
from app import orderflow_lectura as OL

RAIZ = Path(__file__).resolve().parents[1]
OKX = ["okx_spot", "okx_swap"]
INST = {v: OF.MERCADOS[v].instrumentos["BTC"] for v in OKX}
MULT = {"okx_spot": D(1), "okx_swap": D("0.01")}                          # ctVal de BTC-USDT-SWAP
CAB = "instrument_name,trade_id,side,price,size,created_time,source"
HORA8 = timedelta(hours=8)
# un minuto en vivo: (precio, base, compra) de cada mensaje, y en que ejecuciones sueltas lo parte el historico
MENSAJES = [("100000", "11", True, ["4", "4", "3"]), ("100000", "0.5", False, ["0.5"]), ("100001", "0.25", True, ["0.05", "0.2"])]


def modulo(nombre: str, ruta: str):
    cargador = importlib.machinery.SourceFileLoader(nombre, str(RAIZ / ruta))
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(nombre, cargador))
    sys.modules[nombre] = m
    cargador.exec_module(m)
    return m


P72 = modulo("puerta72_lr8b", "harness/bin/puerta72")
K108 = modulo("k108_lr8b", "harness/checks/K108-orderflow.py")


def dia_de(t: datetime) -> str:
    return (t + HORA8).date().isoformat()


def sueltas(venue: str, minutos: list[datetime], primero: int = 5000) -> list[dict]:
    """Las ejecuciones de esos minutos, con su tradeId seguido, y una operacion lejos por cada lado."""
    filas = [(minutos[0] - timedelta(hours=2), "99000", "1", "buy")]
    for t in minutos:
        for i, (px, _, compra, partes) in enumerate(MENSAJES):
            filas += [(t + timedelta(seconds=i), px, sz, "buy" if compra else "sell") for sz in partes]
    filas.append((minutos[-1] + timedelta(seconds=90), "99000", "1", "sell"))
    return [_okx(primero + k, ms(t), px, format(D(sz) / MULT[venue], "f"), lado, INST[venue]) for k, (t, px, sz, lado) in enumerate(filas)]


def un_csv(filas: list[dict], dia: str, inst: str) -> str:
    """El fichero de un dia: sus filas y, si no llegan a su primer o a su ultimo minuto, una alli; todas con su id seguido."""
    ini = ms(datetime.fromisoformat(dia).replace(tzinfo=UTC) - HORA8)
    suyas = sorted((x for x in filas if ini <= int(x["ts"]) < ini + 86_400_000), key=lambda x: int(x["tradeId"]))
    i, j = int(suyas[0]["tradeId"]), int(suyas[-1]["tradeId"])
    if int(suyas[0]["ts"]) >= ini + 60_000:
        suyas.insert(0, _okx(i - 1, ini + 50, "99000", "1", "buy", inst))
    if int(suyas[-1]["ts"]) < ini + 86_340_000:
        suyas.append(_okx(j + 1, ini + 86_399_900, "99000", "1", "buy", inst))
    return "\n".join([CAB, *(f"{inst},{x['tradeId']},{x['side']},{x['px']},{x['sz']},{x['ts']},0" for x in suyas)]) + "\n"


def un_zip(csv: str, nombre: str = "x.csv") -> bytes:
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nombre, csv)
    return f.getvalue()


class RedDia:
    """static.okx.com: {(instrumento, dia): bytes}; lo que falta es un 404. `md5`: lo que dice el servidor, si no es la verdad. La API, la
    de RedOkx con `api`."""

    def __init__(self, dias: dict, api: list[dict] | None = None, md5: str | None = None):
        self.dias, self.md5, self.pedidos = dias, md5, []
        self.api = RedOkx(api or [], limite=100)

    def _de(self, url: str) -> bytes | None:
        nombre = url.rsplit("/", 1)[1].removesuffix(".zip")
        inst, dia = nombre.split("-trades-")
        assert url == R.URL_OKX_DIA.format(c=dia.replace("-", ""), i=inst, d=dia)
        self.pedidos.append(nombre)
        return self.dias.get((inst, dia))

    def publicado(self, url: str) -> bool:
        return self._de(url) is not None

    def baja_md5(self, url: str, sitio) -> tuple[str, str] | None:
        datos = self._de(url)
        if datos is None:
            return None
        sitio.write(datos)
        suma = hashlib.md5(datos).hexdigest()
        return suma, suma if self.md5 is None else self.md5

    def json(self, *a, **k):
        return self.api.json(*a, **k)


def red_de(venue: str, filas: list[dict], **k) -> RedDia:
    dias = sorted({dia_de(datetime.fromtimestamp(int(x["ts"]) / 1000, UTC)) for x in filas})
    return RedDia({(INST[venue], d): un_zip(un_csv(filas, d, INST[venue])) for d in dias}, **k)


async def oido(bd, venue: str, t: datetime, *, segundos: int = 60, cuantos: int = 3, cambia=None) -> None:  # noqa: F811
    """El minuto como lo dejo el vivo con los `cuantos` primeros mensajes: una operacion por mensaje, y la de 1,1 M USD entre las grandes."""
    celdas: dict[D, list] = {}
    for px, sz, compra, _ in MENSAJES[:cuantos]:
        c = celdas.setdefault(D(px), [D(0), D(0), D(0), D(0), 0, 0])
        k = 0 if compra else 1
        c[k], c[k + 2], c[k + 4] = c[k] + D(sz), c[k + 2] + D(sz) * D(px), c[k + 4] + 1
    if cambia:
        cambia(celdas)
    await bd.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',$3,$4,true)",
                     t, venue, segundos, sum(c[4] + c[5] for c in celdas.values()))
    await bd.executemany("INSERT INTO orderflow_celda VALUES ($1,$2,'BTC',$3,$4,$5,$6,$7,$8,$9)", [(t, venue, n, *c) for n, c in celdas.items()])
    if cuantos:
        await bd.execute("INSERT INTO orderflow_grande VALUES ($1,$2,'BTC',100000,11,1100000,true,$3,1000000)", t, venue, f"{venue}{t:%d%H%M}")


async def corre(bd, red, venue: str, carpeta=None, escribe=True, n=5, ahora=None, desde=None, hasta=None):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [venue], desde or M - timedelta(hours=1), hasta or M + timedelta(hours=1), contraste_n=n,
                         escribe=escribe, ahora=ahora or M + timedelta(days=3), log=lineas.append, copias=carpeta)
    return inf, "\n".join(lineas)


ANTES = [M - i * MIN for i in (5, 4, 3, 2, 1)]
FALTAN = [M + i * MIN for i in range(4)]                  # el primero oido a medias y tres que nadie oyo
SIGUE = M + 4 * MIN
TODOS = [*ANTES, *FALTAN, SIGUE]


async def corte(bd, venue: str) -> None:  # noqa: F811
    for t in [*ANTES, SIGUE]:
        await oido(bd, venue, t)
    await oido(bd, venue, M, segundos=20, cuantos=1)
    await hueco(bd, venue, M, SIGUE)


async def celdas(bd, venue: str, t: datetime, k: int = 4):  # noqa: F811
    return {f["nivel"]: list(f.values())[1:1 + k] for f in await bd.fetch(
        "SELECT nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda WHERE venue=$1 AND ts=$2", venue, t)}


async def marcas(bd) -> dict:  # noqa: F811
    x = await bd.fetchval("SELECT recovery_metadata->'repone' FROM data_gap WHERE recovery_metadata ? 'repone'")
    return json.loads(x) if x else {}


# ------------------------------------------------------------------------------------------------------- lo que se escribe
@pytest.mark.parametrize("venue", OKX)
async def test_1_el_volumen_es_el_del_vivo_y_la_cuenta_queda_marcada(base, tmp_path, venue):  # noqa: F811
    await corte(base, venue)
    antes, vivo = await todo(base), await celdas(base, venue, ANTES[0])
    red = red_de(venue, sueltas(venue, TODOS))
    inf, log = await corre(base, red, venue, tmp_path, escribe=False)
    assert await todo(base) == antes and inf["cuenta"]["por_escribir"] == 4 and R.codigo(inf) == 0
    inf, log = await corre(base, red, venue, tmp_path)
    assert inf["cuenta"]["hechos"] == 4 and R.codigo(inf) == 0 and "volumen exacto, celda a celda, en 5 de 5 minutos" in log
    for t in FALTAN:
        assert await celdas(base, venue, t) == vivo
    ahora = await todo(base)
    assert ahora["orderflow_grande"] == antes["orderflow_grande"]                      # ni una mas; la oida del minuto a medias, ahi
    assert await base.fetchval("SELECT array_agg(DISTINCT segundos) FROM orderflow_cobertura") == [60]
    nombre = f"{INST[venue]}-trades-{dia_de(M)}.zip"
    x = await marcas(base)
    assert x["cuenta_ajena"] == [[M.isoformat(), (M + MIN).isoformat(), 20, 1, "1100000"],
                                 [(M + MIN).isoformat(), SIGUE.isoformat()]]
    assert x["ficheros"] == {nombre: "md5:" + hashlib.md5(red.dias[INST[venue], dia_de(M)]).hexdigest()}
    assert x["metodo"] == R.SIN_CUENTA[venue] and x["fuente"].startswith("https://static.okx.com/") and x["repuestos"] == 4
    assert await base.fetchval("SELECT status FROM data_gap") == "recovered"
    otra, _ = await corre(base, red, venue, tmp_path)                                   # repetir no hace nada
    assert otra["cuenta"]["hechos"] == 0 and await todo(base) == ahora
    ruta = next(tmp_path.glob("*.jsonl.gz"))
    assert (await R.deshace(base, ruta, escribe=True, log=lambda _: None))[1] == 0 and await todo(base) == antes


async def test_1_un_minuto_suelto_a_medias_deja_su_fila_con_la_marca(base, tmp_path):  # noqa: F811
    for t in [*ANTES, M + MIN]:
        await oido(base, "okx_spot", t)
    await oido(base, "okx_spot", M, segundos=59, cuantos=2)
    antes = await todo(base)
    await corre(base, red_de("okx_spot", sueltas("okx_spot", [*ANTES, M, M + MIN])), "okx_spot", tmp_path)
    assert (await marcas(base))["cuenta_ajena"] == [[M.isoformat(), (M + MIN).isoformat(), 59, 2, "1150000.0"]]
    await R.deshace(base, next(tmp_path.glob("*.jsonl.gz")), escribe=True, log=lambda _: None)
    assert await todo(base) == antes


@pytest.mark.parametrize("como", ["dos ficheros", "el segundo por la API", "aun no acaba su dia"])
async def test_3_un_hueco_a_los_dos_lados_de_las_16(base, tmp_path, como):  # noqa: F811
    """El dia de OKX acaba a las 16:00Z: el minuto de antes sale de un fichero y el de despues, de otro, o de la API si no ha salido."""
    v, h = "okx_swap", M.replace(hour=16)
    previos, faltan = [h - i * MIN for i in range(7, 2, -1)], [h + i * MIN for i in range(-2, 3)]
    for t in [*previos, h + 3 * MIN]:
        await oido(base, v, t)
    await hueco(base, v, h - 2 * MIN, h + 3 * MIN)
    filas = sueltas(v, [*previos, *faltan, h + 3 * MIN])
    red = red_de(v, filas, api=filas)
    if como != "dos ficheros":
        del red.dias[INST[v], dia_de(h)]
    inf, _ = await corre(base, red, v, tmp_path, desde=h - timedelta(hours=1), hasta=h + timedelta(hours=1),
                         ahora=h + timedelta(hours=3) if como == "aun no acaba su dia" else None)
    assert inf["cuenta"]["hechos"] == 5 and R.codigo(inf) == 0
    vivo = await celdas(base, v, previos[0])
    for t in faltan:
        assert await celdas(base, v, t) == vivo and (await celdas(base, v, t, 6))[D(100000)][4:] == [3, 1]    # sueltas, de los dos sitios
    x = await marcas(base)
    assert len(x["ficheros"]) == (2 if como == "dos ficheros" else 1) and x["cuenta_ajena"] == [[faltan[0].isoformat(), (h + 3 * MIN).isoformat()]]
    assert (R.DOC[v] in x["fuente"]) == (como != "dos ficheros")
    assert (f"{INST[v]}-trades-{dia_de(h)}" in red.pedidos) == (como != "aun no acaba su dia")


# ------------------------------------------------------------------------------------------- un fichero que no vale, no escribe
def _csv(f):
    return lambda z, inst, dia: un_zip(f(zipfile.ZipFile(io.BytesIO(z)).read("x.csv").decode(), inst, dia))


def _lineas(f):
    def g(csv, inst, dia):
        cab, *filas = csv.splitlines()
        return "\n".join([cab, *f(filas)]) + "\n"
    return _csv(g)


MALOS = {
    "cortado con su md5": lambda z, inst, dia: z[:len(z) // 2],
    "le falta una operacion": _lineas(lambda f: f[:10] + f[11:]),
    "una repetida": _lineas(lambda f: f[:10] + [f[9]] + f[10:]),
    "una en lugar de otra": _lineas(lambda f: f[:10] + [f[9]] + f[11:]),
    "una fila a medias": _lineas(lambda f: f[:10] + [f[10][:20]] + f[11:]),
    "de otro dia": _csv(lambda csv, inst, dia: "\n".join([CAB, *(
        ",".join([*x.split(",")[:5], str(int(x.split(",")[5]) - 86_400_000), "0"]) for x in csv.splitlines()[1:])])),
    "un ms de otro dia": _lineas(lambda f: [",".join([*f[0].split(",")[:5], str(int(f[0].split(",")[5]) - 51), "0"]), *f[1:]]),
    "otro instrumento": _csv(lambda csv, inst, dia: csv.replace(inst + ",", "ETH-USDT,")),
    "vacio": _csv(lambda csv, inst, dia: ""), "sin filas": _csv(lambda csv, inst, dia: CAB + "\n"),
    "otra cabecera": _csv(lambda csv, inst, dia: csv.replace("trade_id", "id", 1)),
    "sin el principio": _lineas(lambda f: f[2:]),
    "tamano negativo": _lineas(lambda f: [f[0].replace(",1,", ",-1,"), *f[1:]]),
    "lado que no existe": _lineas(lambda f: [f[0].replace(",buy,", ",none,"), *f[1:]]),
    "no es un zip": lambda z, inst, dia: b"<html>",
}


@pytest.mark.parametrize("como", [*MALOS, "otro md5", "sin md5"])
async def test_3_un_fichero_que_no_vale_no_escribe_nada(base, tmp_path, como):  # noqa: F811
    v = "okx_spot"
    await corte(base, v)
    antes = await todo(base)
    red = red_de(v, sueltas(v, TODOS), md5={"otro md5": "0" * 32, "sin md5": ""}.get(como))
    clave = INST[v], dia_de(M)
    red.dias[clave] = MALOS.get(como, lambda z, *_: z)(red.dias[clave], *clave)
    inf, log = await corre(base, red, v, tmp_path)
    ahora = await todo(base)
    assert inf["cuenta"]["hechos"] == 0 and R.codigo(inf) == 1 and "no vale" in log
    assert {t: ahora[t] for t in ahora if t != "data_gap"} == {t: antes[t] for t in antes if t != "data_gap"}
    assert await base.fetchval("SELECT status FROM data_gap") == "unrecoverable" and "cuenta_ajena" not in await marcas(base)


async def test_3_un_fichero_que_acaba_antes_que_su_dia_no_escribe_y_queda_pendiente(base, tmp_path):  # noqa: F811
    """Acaba horas antes de las 16:00, dentro del hueco: el minuto que cierra el hueco no se puede mirar, y sin el no se escribe ninguno."""
    v = "okx_spot"
    await corte(base, v)
    red = red_de(v, sueltas(v, TODOS))
    clave = INST[v], dia_de(M)
    lineas = zipfile.ZipFile(io.BytesIO(red.dias[clave])).read("x.csv").decode().splitlines()
    red.dias[clave] = un_zip("\n".join(x for x in lineas if x is lineas[0] or int(x.split(",")[5]) < ms(M + 2 * MIN)))
    inf, log = await corre(base, red, v, tmp_path)
    assert R.codigo(inf) == 2 and inf["cuenta"]["hechos"] == 0 and "donde acaba su dia" in log


async def test_3_las_filas_pueden_venir_en_cualquier_orden(base, tmp_path):  # noqa: F811
    v = "okx_swap"
    await corte(base, v)
    vivo = await celdas(base, v, ANTES[0])
    red = red_de(v, sueltas(v, TODOS))
    clave = INST[v], dia_de(M)
    red.dias[clave] = _lineas(lambda f: random.Random(8).sample(f, len(f)))(red.dias[clave], *clave)
    await corre(base, red, v, tmp_path)
    assert [await celdas(base, v, t) for t in FALTAN] == [vivo] * 4


async def test_4_al_primer_limite_no_se_pide_mas(base, monkeypatch, tmp_path):  # noqa: F811
    pedidas = []

    def abre(req, timeout):
        pedidas.append(req.full_url)
        raise R.urllib.error.HTTPError(req.full_url, 429, "despacio", {}, None)
    monkeypatch.setattr(R.urllib.request, "urlopen", abre)
    await corte(base, "okx_spot")
    antes = await todo(base)
    inf, log = await corre(base, R.Red(), "okx_spot", tmp_path)
    assert len(pedidas) == 1 and R.codigo(inf) == 2 and inf["cuenta"]["pendientes"] == 4 and await todo(base) == antes


def test_3_la_suma_sale_de_la_cabecera(monkeypatch):
    class Resp(io.BytesIO):
        def __init__(self, datos, cab):
            super().__init__(datos)
            self.headers, self.length = cab, len(datos)

        def read(self, n=-1):
            x = super().read(n)
            self.length -= len(x)
            return x
    datos = b"abc"
    bien = {"Content-MD5": base64.b64encode(hashlib.md5(datos).digest()).decode()}
    for cab, dice in ((bien, hashlib.md5(datos).hexdigest()), ({}, ""), ({"Content-MD5": "%%"}, "")):
        monkeypatch.setattr(R.urllib.request, "urlopen", lambda req, timeout, cab=cab: Resp(datos, cab))
        monkeypatch.setattr(R, "CARPETA_BAJADAS", Path("/tmp"))
        sitio = io.BytesIO()
        assert R.Red().baja_md5("https://static.okx.com/x", sitio) == (hashlib.md5(datos).hexdigest(), dice) and sitio.getvalue() == datos


# ---------------------------------------------------------------------------------------------------- el contraste y el borde
@pytest.mark.parametrize("cual", [0, 2, 4])
async def test_3_los_cinco_minutos_tienen_que_cuadrar(base, tmp_path, cual):  # noqa: F811
    v = "okx_swap"

    def poco(c):
        c[D(100001)][0] -= D("0.00000001")
    for i, t in enumerate(ANTES):
        await oido(base, v, t, cambia=poco if i == cual else None)
    await hueco(base, v, M, SIGUE)
    antes = await todo(base)
    inf, log = await corre(base, red_de(v, sueltas(v, TODOS)), v, tmp_path)
    assert R.codigo(inf) == 1 and "NO CUADRA" in log and "en 4 de 5 minutos" in log and await todo(base) == antes


async def test_3_cada_hueco_con_los_suyos(base, tmp_path):  # noqa: F811
    """El segundo hueco tiene delante un minuto entero al que le falta volumen: ese hueco no se escribe; el primero, si."""
    v, otro = "okx_spot", M + 12 * MIN
    for t in [*ANTES, *(M + i * MIN for i in range(1, 12))]:
        await oido(base, v, t, cambia=(lambda c: c.pop(D(100001))) if t == otro - 2 * MIN else None)
    await hueco(base, v, M, M + MIN)
    await hueco(base, v, otro, otro + MIN)
    inf, log = await corre(base, red_de(v, sueltas(v, [M + i * MIN for i in range(-5, 14)])), v, tmp_path)
    assert [x["ts"] for x in inf["minutos"]] == [M.isoformat()] and R.codigo(inf) == 1
    assert f"en {otro - 2 * MIN:%Y-%m-%dT%H:%M} el volumen no es el del vivo" in log


@pytest.mark.parametrize("borde", ["despues", "antes"])
async def test_5_una_operacion_que_el_vivo_junto_a_los_dos_lados_del_borde(base, tmp_path, borde):  # noqa: F811
    """El vivo apunto en el minuto entero de al lado una ejecucion que en el fichero es del hueco. Reponerlo la contaria dos veces: ni se
    escribe ni se pierde; el hueco sigue abierto y se dice en que minuto esta."""
    v = "okx_swap"

    def de_mas(c):
        c[D(100000)][0] += D("0.03")
        c[D(100000)][2] += D(3000)
    al_lado = SIGUE if borde == "despues" else ANTES[-1]
    for t in [*ANTES, SIGUE]:
        await oido(base, v, t, cambia=de_mas if t == al_lado else None)
    await hueco(base, v, M, SIGUE)
    antes = await todo(base)
    inf, log = await corre(base, red_de(v, sueltas(v, TODOS)), v, tmp_path)
    assert inf["cuenta"]["hechos"] == 0 and R.codigo(inf) == 1 and await todo(base) == antes
    assert ("el que sigue al hueco" in log) == (borde == "despues") and f"{al_lado:%H:%M}" in log


@pytest.mark.parametrize("lado", [-1, 0])
async def test_5_en_el_ms_justo_del_borde(base, tmp_path, lado):  # noqa: F811
    """La ejecucion del ms 0 del minuto que sigue es de el, y la del ultimo ms del hueco, del hueco: una vez cada una."""
    v = "okx_spot"
    await corte(base, v)
    if not lado:
        await base.execute("UPDATE orderflow_celda SET compra_base = compra_base + 2, compra_usd = compra_usd + 200000, compras = compras + 1"
                           " WHERE ts = $1 AND nivel = 100000", SIGUE)
    filas = sueltas(v, TODOS)
    for x in filas:
        x["tradeId"] = str(int(x["tradeId"]) + (int(x["ts"]) >= ms(SIGUE)))
    filas.append(_okx(5000 + sum(int(x["ts"]) < ms(SIGUE) for x in filas), ms(SIGUE, lado), "100000", "2", "buy", INST[v]))
    inf, _ = await corre(base, red_de(v, filas), v, tmp_path)
    assert inf["cuenta"]["hechos"] == 4 and R.codigo(inf) == 0
    assert [(await celdas(base, v, t))[D(100000)][0] for t in (FALTAN[-1], SIGUE)] == [D(11) - 2 * lado, D(13) + 2 * lado]


async def test_2_si_al_fichero_le_falta_algo_de_lo_oido_a_medias_no_se_escribe(base, tmp_path):  # noqa: F811
    v = "okx_spot"
    for t in [*ANTES, SIGUE]:
        await oido(base, v, t)
    await oido(base, v, M, segundos=20, cuantos=1, cambia=lambda c: c[D(100000)].__setitem__(0, D("11.1")))
    await hueco(base, v, M, SIGUE)
    inf, log = await corre(base, red_de(v, sueltas(v, TODOS)), v, tmp_path)
    assert inf["cuenta"]["hechos"] == 3 and "MENOS que el vivo" in log and R.codigo(inf) == 1


# ------------------------------------------------------------------------------------------------------------ la API
class ApiRota(RedOkx):
    def __init__(self, filas, como, cual):
        super().__init__(filas, limite=4)
        self.como, self.cual, self.n = como, cual, 0

    def json(self, url, params, pausa=0):
        r = super().json(url, params, pausa)
        self.n += 1
        if self.n % 7 != self.cual:
            return r
        d = r["data"]
        return {**r, "data": {"vacia": [], "sin la primera": d[1:], "sin una de en medio": d[:1] + d[2:], "sin la ultima": d[:-1],
                              "repetida": d + d[-1:], "al reves": d[::-1]}[self.como]}


@pytest.mark.parametrize("cual", range(1, 7))
@pytest.mark.parametrize("como", ["vacia", "sin la primera", "sin una de en medio", "sin la ultima", "repetida", "al reves"])
def test_3_de_la_api_o_todas_o_ninguna(como, cual):
    v = "okx_spot"
    filas = sueltas(v, TODOS)
    bien = list(R.okx(RedOkx(filas, limite=100), v, "BTC", ms(M), ms(SIGUE)))
    assert len(bien) == 6 * len(FALTAN) and bien == sorted(bien, key=lambda op: op.ts_ms)
    try:
        assert list(R.okx(ApiRota(filas, como, cual), v, "BTC", ms(M), ms(SIGUE))) == bien
    except R.Pendiente:
        assert como not in ("repetida", "al reves")


def test_3_la_api_sin_nada_despues_no_cierra_el_final():
    filas = sueltas("okx_spot", TODOS)[:-7]
    with pytest.raises(R.Pendiente, match="no se sabe si faltan las ultimas"):
        list(R.okx(RedOkx(filas, limite=100), "okx_spot", "BTC", ms(M), ms(SIGUE)))


# --------------------------------------------------------------------------------------------------------- averias al azar
async def test_3_averias_al_azar_ni_un_minuto_falso(base):  # noqa: F811
    """60 aqui; las 1.000, con el guion de la entrega. Lo que se escribe es el volumen del vivo o no se escribe."""
    v = "okx_swap"
    for semilla in range(60):
        r = random.Random(semilla)
        await base.execute("TRUNCATE orderflow_celda, orderflow_cobertura, orderflow_grande, data_gap")
        await corte(base, v)
        vivo = await celdas(base, v, ANTES[0])
        red = red_de(v, sueltas(v, TODOS))
        clave = INST[v], dia_de(M)
        red.dias[clave] = averia(r, red.dias[clave])
        inf, _ = await corre(base, red, v)
        for x in inf["minutos"]:
            assert await celdas(base, v, datetime.fromisoformat(x["ts"])) == vivo, semilla


def averia(r: random.Random, datos: bytes) -> bytes:
    cab, *f = zipfile.ZipFile(io.BytesIO(datos)).read("x.csv").decode().splitlines()
    como, i, j = r.choice(["quita", "repite", "corta", "trozo", "cambia", "bytes", "mueve", "desordena"]), r.randrange(len(f)), r.randrange(len(f))
    if como == "quita":
        del f[i]
    elif como == "repite":
        f.insert(j, f[i])
    elif como == "corta":
        f = f[:i]
    elif como == "trozo":
        del f[min(i, j):max(i, j) + 1]
    elif como == "cambia":
        f[i] = f[j]
    elif como == "mueve":
        c = f[i].split(",")
        f[i] = ",".join([*c[:5], str(int(c[5]) + r.choice([-1, 1]) * 86_400_000), c[6]])
    elif como == "desordena":
        r.shuffle(f)
    z = un_zip("\n".join([cab, *f]) + "\n")
    return z[:r.randrange(len(z))] if como == "bytes" else z


# ------------------------------------------------------------------------------------------------------------- los lectores
class Dos:
    """La conexion, con lo que prepara la fixture."""

    def __init__(self, c):
        self.c = c

    def __getattr__(self, x):
        return getattr(self.c, x)


@pytest.fixture
async def dos(base):  # noqa: F811
    """Una hora de los dos de OKX y de otro venue, con sus sumas; `repone()` la repone y rehace las sumas."""
    for t in ("orderflow_minuto", "orderflow_celda_hora"):
        await base.execute(f"CREATE TABLE IF NOT EXISTS {t}_resto PARTITION OF {t} DEFAULT")
    await base.execute("TRUNCATE orderflow_minuto, orderflow_minuto_hecha, orderflow_celda_hora, orderflow_hora_hecha, orderflow_cinta, ohlcv")
    base = Dos(base)
    ini = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    base.ini, base.dia = ini, ini + timedelta(hours=1)
    minutos = [ini + i * MIN for i in range(60)]
    base.faltan = minutos[20:24]                                    # el primero, a medias
    for v in [*OKX, "binance_spot"]:
        for t in minutos:
            if v not in OKX or t not in base.faltan:
                await oido(base, v, t)
            elif t == base.faltan[0]:
                await oido(base, v, t, segundos=20, cuantos=1)
        if v in OKX:
            await hueco(base, v, base.faltan[0], base.faltan[-1] + MIN)

    async def suma():
        for t in (ini,):
            for tabla in ("orderflow_celda_hora", "orderflow_minuto"):
                await base.execute(f"DELETE FROM {tabla}")
            await base.execute(OF.SUMA_HORA_SQL, "BTC", t)
            await base.execute(OF.MARCA_SQL, "BTC", t, list(OF.VENUES_CELDA))
            await base.execute(OF.SUMA_MINUTO_SQL, "BTC", t)
            await base.execute(OF.MARCA_MINUTO_SQL, "BTC", t, 60)

    async def repone():
        for v in OKX:
            filas = sueltas(v, minutos)
            inf, _ = await corre(base, RedDia({}, api=filas), v, desde=ini, hasta=ini + timedelta(hours=1), ahora=datetime.now(UTC))
            assert inf["cuenta"]["hechos"] == 4
        await suma()
    base.suma, base.repone = suma, repone
    await suma()
    return base


VENTANA = {"desde": lambda b: b.ini.isoformat(), "hasta": lambda b: (b.ini + timedelta(hours=1)).isoformat()}
IGUAL_QUE = [D(100000), D(100001)]


def pide(b, **k):
    return {"symbol": "BTC", **{c: f(b) for c, f in VENTANA.items()}, **k}


async def test_2_el_neto_de_las_grandes_no_se_mueve_y_el_volumen_si(dos):
    antes = (await flujo_neto.neto(dos, symbol="BTC", rango="4h", desde=None))
    await dos.repone()
    ahora = (await flujo_neto.neto(dos, symbol="BTC", rango="4h", desde=None))
    a, b = antes["rangos"]["4h"], ahora["rangos"]["4h"]
    assert a["grandes"] == b["grandes"] and b["cobertura"]["minutos_venue_con_dato"] == a["cobertura"]["minutos_venue_con_dato"] + 6
    por_minuto = 1100000 + D("25000.25")
    assert D(str(b["futuros"]["compra_usd"])) - D(str(a["futuros"]["compra_usd"])) == 4 * por_minuto - 1100000
    assert "repuestos" not in antes["regla"] and "8 en 4h" in ahora["regla"] and {**ahora, "regla": 0, "rangos": 0}.keys() == antes.keys()


async def test_2_una_franja_de_otro_dia_no_pasa_a_valer_en_grandes_por_lo_repuesto():
    def fila(minutos, sin_oir, c):
        return {"venue": "okx_swap", "minutos": minutos, "sin_oir": sin_oir, "ultimo": M, "compra": c, "venta": 0, "compra_grande": c,
                "venta_grande": 0, "minimo": None, "maximo": None}
    entero = 9 * 60
    for sin_oir, validas in ((0, 6), (54, 6), (55, 5)):                              # el 90 % justo de 540 minutos-venue
        dias = [[fila(entero, 0, 9)], [fila(entero, sin_oir, 5)], *([fila(entero, 0, k)] for k in range(1, 6))]
        r = flujo_neto._rango(dias, M, M + timedelta(hours=1), M + timedelta(hours=1), D(1000000))
        assert (r["futuros"]["n_previos"], r["grandes"]["n_previos"]) == (6, validas)
    solo = [[fila(4, 4, 9)], []]
    r = flujo_neto._rango(solo, M, M + timedelta(hours=1), M + timedelta(hours=1), D(1000000))
    assert r["futuros"]["compra_usd"] == 9 and r["grandes"]["compra_usd"] is None      # nadie lo oyo: ni un cero


async def test_2_la_puerta_cuenta_las_que_se_oyeron(dos):
    a, b = (int(x.timestamp()) for x in (dos.ini, dos.ini + timedelta(hours=1)))
    antes = [dict(f) for f in await dos.fetch(P72.q_operaciones(a, b) + " ORDER BY 1, 2, 3")]
    await dos.execute("UPDATE data_gap SET evidence_type = 'disconnect'")
    await dos.repone()
    ahora = [dict(f) for f in await dos.fetch(P72.q_operaciones(a, b) + " ORDER BY 1, 2, 3")]
    vistos = {(f["t"], f["venue"]): f["n"] for f in antes}
    assert {(f["t"], f["venue"]): f["n"] for f in ahora} == vistos and sum(f["ajenos"] for f in ahora if f["t"] is None) == 8
    assert await dos.fetchval("SELECT sum(operaciones) FROM orderflow_cobertura") > sum(f["n"] for f in antes if f["t"])
    await dos.execute("""INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
                         detection_source,status,resolved_at,resolution_reason) VALUES ('orderflow','event_stream','okx_spot','spot','BTC','event',
                         $1,$2,'queue_full','x','app.orderflow','unrecoverable',now(),'x')""", dos.faltan[0] - MIN, dos.faltan[-1] + MIN)
    cola = [f["cola"] for f in await dos.fetch(P72.q_huecos(a, b)[0]) if f["prueba"] == "queue_full"]
    assert cola == [1]                                                                # la oida del minuto a medias, y nada mas


async def test_2_el_juicio_del_dia_no_cuenta_dos_veces_lo_que_falta(dos):
    dia = dos.ini.replace(hour=0)
    await dos.execute("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT $1::timestamptz + k * interval '1 minute',"
                      " 'BTCUSDT_PERP.A', '1min', 1, 1, 1, 1, 10, 5, 2, 1 FROM generate_series(0, 1439) k", dia)
    q = (OF.JUICIO_TAMANO_SQL, "BTC", dia, "BTCUSDT_PERP.A", list(OF.VENUES_CELDA))
    antes = {f["venue"]: dict(f) for f in await dos.fetch(*q)}
    await dos.repone()
    ahora = {f["venue"]: dict(f) for f in await dos.fetch(*q)}
    assert {v: f.pop("ajenos") for v, f in ahora.items() if f["ajenos"]} == dict.fromkeys(OKX, 4)
    assert {v: {k: x for k, x in f.items() if k != "ajenos"} for v, f in ahora.items()} == \
        {v: {k: x for k, x in f.items() if k != "ajenos"} for v, f in antes.items()}


@pytest.mark.parametrize("marco", ["1m", "15m", "1h", "4h"])
@pytest.mark.parametrize("podado", [False, True])
async def test_2_el_footprint_da_el_volumen_entero_y_no_cuenta_sus_operaciones(dos, marco, podado):
    k = pide(dos, marco=marco, paso=None, venues=None, unidad="usd")
    if marco == "4h":
        a = dos.ini.replace(hour=dos.ini.hour // 4 * 4)
        k |= {"desde": a.isoformat(), "hasta": (a + timedelta(hours=4)).isoformat()}
    antes = await OL.footprint(dos, **k)
    await dos.repone()
    if podado:
        if marco in ("1m", "15m"):
            pytest.skip("sin sumas por hora, un marco menor de 1 h no tiene de donde leer lo podado")
        await dos.execute("DELETE FROM orderflow_celda WHERE ts < $1", dos.ini + timedelta(hours=1))
    ahora = await OL.footprint(dos, **k)
    assert ahora.keys() == antes.keys() and "8 minutos de okx_spot, okx_swap se repusieron" in ahora["que"] and "repusieron" not in antes["que"]
    vol, ops = ([sum(D(str(v[c])) for v in x["velas"]) for x in (antes, ahora)] for c in ("total", "operaciones"))
    assert vol[1] - vol[0] == 2 * (4 * D("1175000.25") + 0 - 1100000)
    if podado:
        assert ops == [60 * 3 + 2 * (56 * 3 + 1), 60 * 3]                     # la hora de OKX entera: no se puede partir
    else:
        assert ops == [60 * 3 + 2 * (56 * 3 + 1), 60 * 3 + 2 * 56 * 3]        # menos la oida a medias de cada uno
    for v in ahora["velas"]:
        assert v["operaciones"] == sum(n["operaciones"] for n in v["niveles"]) and all(n["operaciones"] >= 0 for n in v["niveles"])


async def test_2_perfil_sesiones_cobertura_y_grandes(dos):
    async def todas():
        k = {"paso": None, "venues": None, "unidad": None}
        return [await OL.perfil(dos, **pide(dos, **k)), await OL.sesiones(dos, **pide(dos, sesion="dia", **k)),
                await OL.cobertura(dos, **pide(dos, venues=None)), await OL.grandes(dos, **pide(dos, venues=None, limit=500))]
    antes = await todas()
    await dos.repone()
    ahora = await todas()
    for x, y in zip(antes, ahora, strict=True):
        assert "repusieron" not in x["que"] and "8 minutos de okx_spot, okx_swap se repusieron" in y["que"] and x.keys() == y.keys()
    esperadas = 60 * 3 + 2 * 56 * 3
    assert sum(n["operaciones"] for n in ahora[0]["niveles"]) == esperadas
    assert sum(s["operaciones"] for s in ahora[1]["sesiones"]) == esperadas == ahora[1]["compuesto"]["operaciones"]
    assert [v["operaciones"] for v in ahora[2]["venues"]] == [v["operaciones"] for v in antes[2]["venues"]]
    assert ahora[3]["operaciones"] == antes[3]["operaciones"]


async def test_2_k108_recalcula_lo_mismo_que_se_sirve(dos, monkeypatch):
    await dos.repone()
    consultas = []
    monkeypatch.setattr(K108, "sql", lambda destino, q: consultas.append(q) or [])
    K108.recalcula("db", "BTC", dos.ini, dos.ini + timedelta(hours=1), D(1), 60, "usd")
    filas = [[str(x) for x in f.values()] for f in await dos.fetch(consultas[0])]
    cob = [[str(f[0]), str(f[1]), "t" if f[2] else "f"] for f in await dos.fetch(consultas[1])]
    monkeypatch.setattr(K108, "sql", lambda destino, q: filas if "orderflow_celda" in q else cob)
    rec = K108.recalcula("db", "BTC", dos.ini, dos.ini + timedelta(hours=1), D(1), 60, "usd")
    servido = await OL.footprint(dos, **pide(dos, marco="1h", paso=None, venues=None, unidad="usd"))
    assert K108.compara_footprint(servido, rec, dos.ini, 60) == []


async def test_2_sin_nada_repuesto_ninguna_respuesta_cambia_de_texto(dos):
    assert await OL._ajenos(dos, "BTC", ["okx_spot"], dos.ini, dos.dia) == [] and await OL._ajenos(dos, "BTC", ["binance_spot"], dos.ini, dos.dia) == []
    assert OL._sin_ajenos([], "x") == ""

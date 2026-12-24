"""LR2-T · binance_usdm sale de su API o, cuando esa ya no contesta (48 h), del fichero publico del dia.

Antes, un hueco de mas de 48 h se quedaba sin reponer: HTTP 400 y PENDIENTE para siempre. Contra Postgres de verdad; los
ficheros, por HTTP desde esta maquina y con la Red de verdad; la API, con su doble."""
from __future__ import annotations

import contextlib
import gzip
import hashlib
import http.server
import io
import random
import threading
import zipfile
import zlib
from collections import namedtuple
from datetime import datetime, timedelta
from decimal import Decimal as D

import pytest
from hue1_enteras import enteras  # noqa: E402
from test_lr2_copia import base, copias, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone import RedMuestra, es_vela, velas_de
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    DIA,
    MIN,
    M,
    R,
    bd,
    cubre,
    dsn,
    hueco,
    ms,
    oye,
)

V = "binance_usdm"
H = timedelta(hours=1)
MANANA = DIA + timedelta(days=1)
CAB = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"
API, FICHERO = "https://fapi.binance.com/fapi/v1/aggTrades", "https://data.binance.vision/data/futures/um/daily/aggTrades/"
SITIO = namedtuple("SITIO", "total used free")


# --------------------------------------------------------------------------------------------- la fuente
class _Vision(http.server.BaseHTTPRequestHandler):
    """{nombre: bytes | codigo HTTP | ('cortada', bytes)}; lo que no esta, 404. Lo pedido, en `pedidos`."""
    que: dict = {}
    pedidos: list = []

    def do_GET(self):
        nombre = self.path.rsplit("/", 1)[-1]
        self.pedidos.append(nombre)
        x = self.que.get(nombre, 404)
        if isinstance(x, int):
            self.send_error(x)
            return
        entero, cuerpo = (x[1], x[1][:len(x[1]) // 2]) if isinstance(x, tuple) else (x, x)
        self.send_response(200)
        self.send_header("Content-Length", str(len(entero)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


class Dos(R.Red):
    """La Red de verdad para los ficheros; la API, un doble con `filas` o, si `falla`, su codigo."""

    def __init__(self, que: dict, pedidos: list):
        super().__init__(intentos=1)
        self.que, self.pedidos, self.filas, self.falla, self.api, self.velas = que, pedidos, [], None, 0, 0

    def json(self, url, params, pausa=0.0):
        if es_vela(url):
            self.velas += 1
            return velas_de(url, params, self.lo_operado())
        self.api += 1
        if self.falla:
            raise R.Pendiente(f"HTTP {self.falla}")
        return RedMuestra(V, self.filas).json(url, params)

    def lo_operado(self) -> list[tuple]:
        """Lo de los ficheros publicados y lo de la API."""
        ops = [(x["T"], x["q"]) for x in self.filas]
        for x in self.que.values():
            with contextlib.suppress(zipfile.BadZipFile, UnicodeError, TypeError, ValueError, IndexError, zlib.error):
                z = zipfile.ZipFile(io.BytesIO(x))
                ops += [(int(c[5]), D(c[2])) for c in (f.split(",") for f in z.read(z.namelist()[0]).decode().split()[1:])]
        return ops

    def zips(self) -> list[str]:
        return [x[-14:-4] for x in self.pedidos if x.endswith(".zip")]


@pytest.fixture
def red(monkeypatch, tmp_path):
    que, pedidos = {}, []
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), type("F", (_Vision,), {"que": que, "pedidos": pedidos}))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(R, "URL_USDM", f"http://127.0.0.1:{s.server_port}/" + R.URL_USDM.rsplit("/", 1)[-1])
    bajadas = tmp_path / "bajadas"
    bajadas.mkdir()
    monkeypatch.setattr(R, "CARPETA_BAJADAS", bajadas)
    yield Dos(que, pedidos)
    s.shutdown()
    s.server_close()


def filas(ops: list[tuple], desde: int = 1000) -> list[str]:
    """ops = [(ms, precio, base, compra)] -> las filas del CSV, numeradas de una en una."""
    return [f"{desde + i},{p},{q},{2 * i},{2 * i + 1},{t},{'false' if compra else 'true'}" for i, (t, p, q, compra) in enumerate(ops)]


def cada_minuto(dia: datetime, cada: int = 1) -> list[tuple]:
    """Una operacion en los 500 ms de cada minuto del dia: precio y lado cambian con el minuto."""
    return [(ms(dia, i * 60_000 + 500), 100000 + i % 3, 1 + i % 2, i % 2 == 0) for i in range(0, 1440, cada)]


def un_zip(lineas: list[str], dia: datetime, sim: str = "BTC", dentro: str | None = None, fin: str = "\n") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(dentro or f"{sim}USDT-aggTrades-{dia:%Y-%m-%d}.csv", "".join(x + fin for x in lineas))
    return b.getvalue()


def publica(red, dia: datetime, datos: bytes | list[str] | None = None, sim: str = "BTC", desde: int = 1000) -> str:
    """El zip del dia y su .CHECKSUM. Devuelve el nombre."""
    nombre = f"{sim}USDT-aggTrades-{dia:%Y-%m-%d}.zip"
    if datos is None:
        datos = [CAB, *filas(cada_minuto(dia), desde)]
    if isinstance(datos, list):
        datos = un_zip(datos, dia, sim)
    red.que[nombre] = datos
    red.que[nombre + ".CHECKSUM"] = f"{hashlib.sha256(datos).hexdigest()}  {nombre}\n".encode()
    return nombre


def como_api(ops: list[tuple], desde: int = 1000) -> list[dict]:
    return [{"a": desde + i, "p": str(p), "q": str(q), "f": 2 * i, "l": 2 * i + 1, "T": t, "m": not compra}
            for i, (t, p, q, compra) in enumerate(ops)]


# --------------------------------------------------------------------------------------------- lo oido y la corrida
def op(t: datetime) -> tuple:
    i = t.hour * 60 + t.minute
    return (f"{1000 + i}", ms(t, 500), 100000 + i % 3, 1 + i % 2, i % 2 == 0)


async def oidos(bd, *minutos, segundos=60):  # noqa: F811
    for t in minutos:
        await oye(bd, V, t, [op(t)], segundos)


async def corre(bd, red, desde=DIA, hasta=MANANA, *, ahora=None, n=5, escribe=True, **x):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [V], desde, hasta, contraste_n=n, escribe=escribe, ahora=ahora or DIA + timedelta(days=9),
                         log=lineas.append, **x)
    return inf, "\n".join(lineas)


async def marcas(bd) -> list[dict]:  # noqa: F811
    return [f["repone"] for f in await enteras(bd)]            # HUE-1: un hueco a medias son varias filas


async def a_60(bd) -> set:  # noqa: F811
    return {f["ts"] for f in await bd.fetch("SELECT ts FROM orderflow_cobertura WHERE segundos = 60")}


async def suma(bd, t: datetime) -> tuple:  # noqa: F811
    return tuple(await bd.fetchrow("SELECT sum(compra_base), sum(venta_base), sum(compras), sum(ventas) FROM orderflow_celda WHERE ts = $1", t))


def debe(t: datetime) -> tuple:
    """Lo que tiene que quedar en un minuto de `cada_minuto`."""
    _, _, _, q, compra = op(t)
    return (D(q), D(0), 1, 0) if compra else (D(0), D(q), 0, 1)


async def un_hueco(bd, desde=M, minutos=3) -> list[datetime]:  # noqa: F811
    """Un hueco con sus cinco minutos enteros delante."""
    await oidos(bd, *(desde - i * MIN for i in range(1, 6)))
    await hueco(bd, V, desde, desde + minutos * MIN)
    return [desde + i * MIN for i in range(minutos)]


# ------------------------------------------------------------------------------------ 1: que fuente, y lo dice
@pytest.mark.parametrize(("pasa", "fichero"), [(timedelta(0), False), (timedelta(microseconds=1), True), (-H, False), (72 * H, True)])
async def test_1_la_hora_de_lo_mas_viejo_que_se_necesita_elige_la_fuente(base, red, pasa, fichero):  # noqa: F811
    """Lo mas viejo es el primer minuto del contraste, las 08:55. A las 48 h justas contesta la API; un microsegundo despues, el
    fichero. Las dos fuentes dejan las mismas celdas."""
    minutos = await un_hueco(base)
    publica(red, DIA)
    red.filas = como_api(cada_minuto(DIA))
    for escribe in (False, True):
        red.pedidos.clear()
        red.api = 0
        inf, log = await corre(base, red, ahora=M - 5 * MIN + 48 * H + pasa, escribe=escribe)
        assert R.codigo(inf) == 0 and (red.api == 0) == fichero and (red.zips() == ["2026-10-10"]) == fichero
        assert (f"BTC: {3 if fichero else 0} minutos salen del fichero diario y {0 if fichero else 3} de la API") in log
        assert (f"hueco 2026-10-10T09:00 .. 2026-10-10T09:02, {'del fichero diario' if fichero else 'de la API'}: "
                "contraste cuadra (5 de 5 minutos exactos)") in log
    assert [await suma(base, t) for t in minutos] == [debe(t) for t in minutos]
    (k,) = await marcas(base)
    assert k["fuente"] == (FICHERO if fichero else API) and k["repuestos"] == 3
    assert k.get("del_fichero") == ([["2026-10-10T09:00:00+00:00", "2026-10-10T09:03:00+00:00"]] if fichero else None)


async def test_1_el_hueco_dentro_y_su_contraste_fuera_sale_del_fichero(base, red):  # noqa: F811
    """Con solo el hueco dentro de las 48 h no basta: el contraste tambien tiene que salir de la misma fuente."""
    await un_hueco(base)
    publica(red, DIA)
    inf, _ = await corre(base, red, ahora=M - MIN + 48 * H)
    assert R.codigo(inf) == 0 and red.api == 0 and len(inf["minutos"]) == 3


@pytest.mark.parametrize("codigo", [400, 403, 429, 500])
async def test_1_una_api_que_falla_queda_pendiente_y_no_cambia_de_fuente(base, red, codigo):  # noqa: F811
    await un_hueco(base)
    publica(red, DIA)                                                        # esta publicado y serviria
    antes = await todo(base)
    red.falla = codigo
    inf, log = await corre(base, red, ahora=M + 4 * H)
    assert R.codigo(inf) == 2 and red.pedidos == [] and await todo(base) == antes
    assert f"PENDIENTE, sin contraste, HTTP {codigo}: 3 minutos" in log


async def test_1_una_corrida_con_las_dos_fuentes(base, red):  # noqa: F811
    """Un hueco viejo y otro de hoy: cada uno, de la suya. El fichero no trae el segundo y la API no trae el primero."""
    hoy = DIA + timedelta(days=2, hours=9)
    viejo, nuevo = await un_hueco(base), await un_hueco(base, hoy)
    publica(red, DIA)
    red.filas = como_api(cada_minuto(hoy.replace(hour=0)))
    inf, log = await corre(base, red, hasta=hoy + H, ahora=hoy + H)
    assert R.codigo(inf) == 0 and red.zips() == ["2026-10-10"] and "BTC: 3 minutos salen del fichero diario y 3 de la API" in log
    assert [str(t).split(", ")[1] for t in inf["tramos"]] == ["del fichero diario", "de la API"]
    assert [await suma(base, t) for t in viejo + nuevo] == [debe(t) for t in viejo + nuevo]
    assert [k["fuente"] for k in await marcas(base)] == [FICHERO, API]


async def test_1_con_la_api_caida_lo_del_fichero_se_hace(base, red):  # noqa: F811
    hoy = DIA + timedelta(days=2, hours=9)
    await un_hueco(base)
    await un_hueco(base, hoy)
    publica(red, DIA)
    red.falla = 500
    inf, log = await corre(base, red, hasta=hoy + H, ahora=hoy + H)
    assert R.codigo(inf) == 2 and inf["cuenta"] == {"hechos": 3, "por_escribir": 0, "pendientes": 3, "fallidos": 0}
    assert "PENDIENTE, HTTP 500: 3 minutos (2026-10-12T09:00" in log


async def test_1_una_fila_con_minutos_de_las_dos_y_deshacer(base, red, tmp_path):  # noqa: F811
    """Un hueco de dos dias: el fichero del primero esta y el del segundo aun no. Al dia siguiente ese lo da la API. La fila dice las
    dos fuentes, y al deshacer cada copia queda la que sigue siendo verdad."""
    ini = MANANA - 2 * MIN
    await oidos(base, *(ini - i * MIN for i in range(1, 6)))
    await hueco(base, V, ini, MANANA + 2 * MIN)
    antes = await todo(base)
    publica(red, DIA)
    inf, log = await corre(base, red, hasta=MANANA + H, ahora=ini + 49 * H, copias=tmp_path)
    assert R.codigo(inf) == 2 and "PENDIENTE, fichero diario del 2026-10-11: sin publicar: 2 minutos" in log
    (k,) = await marcas(base)
    assert (k["fuente"], k["repuestos"], k["del_fichero"]) == (FICHERO, 2, [["2026-10-10T23:58:00+00:00", "2026-10-11T00:00:00+00:00"]])
    red.filas = como_api(cada_minuto(DIA) + cada_minuto(MANANA))
    inf, _ = await corre(base, red, hasta=MANANA + H, ahora=MANANA + 40 * H, n=2, copias=tmp_path)
    (k,) = await marcas(base)
    assert R.codigo(inf) == 0 and k["fuente"] == f"{API} + {FICHERO}" and (k["repuestos"], len(k["del_fichero"])) == (4, 1)
    uno, _, dos = copias(tmp_path)                                            # la de en medio: el segundo dia, que quedo pendiente
    assert await R.deshace(base, uno, escribe=True, log=lambda x: None) == (2, 0)        # la primera, la del fichero
    (k,) = await marcas(base)
    assert k["fuente"] == API and k["repuestos"] == 2 and "del_fichero" not in k
    assert await R.deshace(base, dos, escribe=True, log=lambda x: None) == (2, 0) and await marcas(base) == [None]
    assert {t: x for t, x in (await todo(base)).items() if t != "data_gap"} == {t: x for t, x in antes.items() if t != "data_gap"}


async def test_1_deshacer_lo_del_fichero_lo_deja_todo_como_estaba(base, red, tmp_path):  # noqa: F811
    minutos = await un_hueco(base)
    await oidos(base, minutos[1], segundos=20)
    publica(red, DIA)
    antes = await todo(base)
    inf, _ = await corre(base, red, copias=tmp_path)
    assert len(inf["minutos"]) == 3 and await todo(base) != antes
    assert await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None) == (3, 0) and await todo(base) == antes


async def test_1_deshacer_un_dia_no_olvida_de_donde_salio_el_otro(base, red, tmp_path):  # noqa: F811
    """Los dos dias, del fichero. Al deshacer el primero, su copia es de antes de los dos: lo que queda sigue siendo del fichero."""
    await un_hueco(base, MANANA - 2 * MIN, 5)
    publica(red, DIA)
    publica(red, MANANA)
    await corre(base, red, hasta=MANANA + H, copias=tmp_path)
    assert await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None) == (2, 0)
    (k,) = await marcas(base)
    assert (k["fuente"], k["repuestos"], k["del_fichero"]) == (FICHERO, 3, [["2026-10-11T00:00:00+00:00", "2026-10-11T00:03:00+00:00"]])


async def test_1_un_minuto_a_medias_sin_fila_dice_su_fuente(base, red):  # noqa: F811
    await oidos(base, *(M - i * MIN for i in range(1, 6)))
    await oidos(base, M, segundos=20)
    publica(red, DIA)
    inf, _ = await corre(base, red)
    (k,) = await marcas(base)
    assert R.codigo(inf) == 0 and (k["fuente"], k["minutos"]) == (FICHERO, 1)


# ------------------------------------------------------------------------------------ 2: que fichero vale
def cambia(lineas: list[str], i: int, columna: int, valor) -> list[str]:
    c = lineas[i].split(",")
    c[columna] = str(valor)
    return [*lineas[:i], ",".join(c), *lineas[i + 1:]]


MALOS = {
    "una fila repetida": (lambda x: x[:700] + [x[699]] + x[700:], "la operacion 1698 no sigue a la 1698"),
    "dos filas cambiadas de sitio": (lambda x: x[:700] + [x[701], x[700]] + x[702:], "la operacion 1699 no sigue a la 1700"),
    "una del dia siguiente": (lambda x: [*x, *filas([(ms(MANANA), 100000, 1, True)], 2440)], "operacion de otro dia"),
    "una del dia anterior": (lambda x: [CAB, *filas([(ms(DIA, -1), 100000, 1, True)], 999), *x[1:]], "operacion de otro dia"),
    "vuelve a un minuto anterior": (lambda x: cambia(x, 701, 5, ms(DIA, 600 * 60_000)), "vuelve a un minuto anterior"),
    "empieza a las 00:10": (lambda x: [CAB, *x[11:]], "empieza 600 s despues de medianoche"),
    "sin cabecera": (lambda x: x[1:], "cabecera inesperada"),
    "otra cabecera": (lambda x: [CAB.replace("price,quantity", "quantity,price"), *x[1:]], "cabecera inesperada"),
    "vacio": (lambda x: [], "esta vacio"),
    "solo la cabecera": (lambda x: x[:1], "no trae ninguna operacion"),
    "una columna de menos": (lambda x: [*x[:700], x[700].rpartition(",")[0], *x[701:]], "no se entiende"),
    "una columna de mas": (lambda x: [*x[:700], x[700] + ",true", *x[701:]], "no se entiende"),
    "un precio NaN": (lambda x: cambia(x, 700, 1, "NaN"), "no se entiende"),
    "una cantidad negativa": (lambda x: cambia(x, 700, 2, "-1"), "no se entiende"),
    "un lado desconocido": (lambda x: cambia(x, 700, 6, "maybe"), "no se entiende"),
    "una fila en blanco": (lambda x: [*x[:700], "", *x[700:]], "no se entiende"),
    "la ultima, cortada": (lambda x: [*x[:-1], x[-1][:30]], "no se entiende"),
    "letras que no son ascii": (lambda x: cambia(x, 700, 1, "cañón"), "no se puede leer entero (UnicodeDecodeError)"),
}


async def no_certifica(bd, red, motivo: str, minutos: list[datetime]) -> None:  # noqa: F811
    """Nada escrito, el motivo en la salida y en la fila; con el fichero bueno, otra corrida lo hace y el motivo desaparece."""
    antes = await todo(bd)
    inf, log = await corre(bd, red, escribe=False)
    assert R.codigo(inf) == 1 and await todo(bd) == antes
    inf, log = await corre(bd, red)
    assert R.codigo(inf) == 1 and inf["minutos"] == [] and "el fichero del 2026-10-10 no vale: " + motivo in log
    ahora = await todo(bd)
    assert {t: x for t, x in ahora.items() if t != "data_gap"} == {t: x for t, x in antes.items() if t != "data_gap"}
    (k,) = await marcas(bd)
    assert (k["fuente"], k["repuestos"]) == (FICHERO, 0) and motivo in k["rechazos"]["2026-10-10"]
    publica(red, DIA)
    inf, _ = await corre(bd, red)
    (k,) = await marcas(bd)
    assert R.codigo(inf) == 0 and [await suma(bd, t) for t in minutos] == [debe(t) for t in minutos] and "rechazos" not in k


@pytest.mark.parametrize("caso", MALOS)
async def test_2_un_fichero_que_no_vale_no_certifica_nada(base, red, caso):  # noqa: F811
    """El defecto cae lejos de lo pedido (las 11:39; el hueco es de las 09:00): el fichero se mira entero antes de usar una fila."""
    minutos = await un_hueco(base)
    toca, motivo = MALOS[caso]
    publica(red, DIA, toca([CAB, *filas(cada_minuto(DIA))]))
    await no_certifica(base, red, motivo, minutos)


@pytest.mark.parametrize("caso", ["otra huella", "la huella de otro fichero", "sin huella", "zip cortado", "no es un zip", "un byte cambiado",
                                  "otro fichero dentro", "dos ficheros dentro"])
async def test_2_un_zip_que_no_vale_no_certifica_nada(base, red, caso):  # noqa: F811
    minutos = await un_hueco(base)
    nombre = publica(red, DIA)
    bueno, sello = red.que[nombre], red.que[nombre + ".CHECKSUM"]
    motivo = "su sha256 no es el de su .CHECKSUM"
    if caso == "otra huella":
        red.que[nombre + ".CHECKSUM"] = b"0" * 64 + sello[64:]
    elif caso == "la huella de otro fichero":
        red.que[nombre + ".CHECKSUM"] = sello.replace(b"BTC", b"ETH")
    elif caso == "sin huella":
        red.que[nombre + ".CHECKSUM"] = b"\xff\n"
    elif caso == "un byte cambiado":
        red.que[nombre] = bueno[:500] + bytes([bueno[500] ^ 1]) + bueno[501:]
    else:                                                                     # su huella es la suya, y aun asi no vale
        motivo = "no se puede leer entero (BadZipFile)"
        x = bueno[:len(bueno) // 2] if caso == "zip cortado" else gzip.compress(b"hola")
        if caso == "otro fichero dentro":
            x, motivo = un_zip([CAB, *filas(cada_minuto(DIA))], DIA, "ETH"), "no trae BTCUSDT-aggTrades-2026-10-10.csv y nada mas"
        if caso == "dos ficheros dentro":
            b = io.BytesIO(bueno)
            with zipfile.ZipFile(b, "a") as z:
                z.writestr("otro.csv", "")
            x, motivo = b.getvalue(), "no trae BTCUSDT-aggTrades-2026-10-10.csv y nada mas"
        publica(red, DIA, x)
    await no_certifica(base, red, motivo, minutos)


@pytest.mark.parametrize("cual", ["", ".CHECKSUM"])
@pytest.mark.parametrize(("que", "motivo"), [(404, "sin publicar"), (403, "HTTP 403"), (500, "HTTP 500"), ("cortada", "bajada cortada (faltan ")])
async def test_2_lo_que_ahora_no_se_puede_bajar_queda_pendiente(base, red, cual, que, motivo):  # noqa: F811
    await un_hueco(base)
    nombre = publica(red, DIA) + cual
    bueno = red.que[nombre]
    red.que[nombre] = ("cortada", bueno) if que == "cortada" else que
    antes = await todo(base)
    for escribe in (False, True):
        red.frenados.clear()                       # cada corrida tiene su Red: el 403 de la anterior no la para (LR8-B-R)
        inf, log = await corre(base, red, escribe=escribe)
        assert R.codigo(inf) == 2 and inf["invalidos"] == [] and await todo(base) == antes
        assert f"PENDIENTE, sin contraste, fichero diario del 2026-10-10: {motivo}" in log and red.api == 0
    red.que[nombre] = bueno
    red.frenados.clear()
    inf, _ = await corre(base, red)
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 3


NOCHE = DIA + timedelta(hours=23, minutes=45)


@pytest.mark.parametrize(("antes_ms", "primero", "hora"), [
    pytest.param(120_000, None, None, id="120 s justos"), pytest.param(120_001, 12, "23:57:59", id="120 s y 1 ms"),
    pytest.param(600_000, 5, "23:50:00", id="acaba a las 23:50")])
async def test_2_donde_acaba_el_fichero(base, red, antes_ms, primero, hora):  # noqa: F811
    """La regla de Bybit: desde el minuto de la ultima operacion no se certifica, si cae a mas de 120 s de medianoche."""
    minutos = await un_hueco(base, NOCHE, 15)
    enteros = await a_60(base)
    ops = [o for o in cada_minuto(DIA) if o[0] < ms(MANANA, -antes_ms)] + [(ms(MANANA, -antes_ms), 100000, 1, True)]
    publica(red, DIA, [CAB, *filas(ops)])
    inf, log = await corre(base, red)
    assert await a_60(base) - enteros == set(minutos[:primero]) and R.codigo(inf) == (2 if primero else 0)
    if primero:
        assert f"el fichero acaba a las {hora} UTC" in log and R.resumen(inf).startswith(f"minutos hechos {primero}, pendientes {15 - primero},")


@pytest.mark.parametrize(("ini_ms", "vale"), [(120_000, True), (120_001, False)])
async def test_2_donde_empieza_el_fichero(base, red, ini_ms, vale):  # noqa: F811
    """Un fichero al que le falta el principio tiene los numeros seguidos: los minutos de antes saldrian con un cero falso."""
    await un_hueco(base)
    publica(red, DIA, [CAB, *filas([(ms(DIA, ini_ms), 100000, 1, True), *(o for o in cada_minuto(DIA) if o[0] > ms(DIA, 180_000))])])
    inf, _ = await corre(base, red)
    assert (R.codigo(inf) == 0) == vale and len(inf["minutos"]) == (3 if vale else 0)


async def test_2_un_minuto_sin_operaciones_se_certifica_con_su_cero(base, red):  # noqa: F811
    minutos = await un_hueco(base)
    publica(red, DIA, [CAB, *filas([o for o in cada_minuto(DIA) if o[0] // 60_000 != ms(minutos[1]) // 60_000])])
    inf, _ = await corre(base, red)
    assert R.codigo(inf) == 0 and [m["operaciones"] for m in inf["minutos"]] == [1, 0, 1]


async def test_2_un_hueco_que_cruza_la_medianoche_lee_los_dos_ficheros(base, red):  # noqa: F811
    minutos = await un_hueco(base, MANANA - 3 * MIN, 6)
    publica(red, DIA)
    publica(red, MANANA, desde=2440)
    inf, log = await corre(base, red, hasta=MANANA + H)
    assert R.codigo(inf) == 0 and red.zips() == ["2026-10-10", "2026-10-11", "2026-10-11"]     # el segundo, primero solo su principio
    assert [await suma(base, t) for t in minutos] == [debe(t) for t in minutos]
    assert "T00:02, del fichero diario: contraste cuadra (el de la corrida, porque empieza con el fichero del dia)" in log
    (k,) = await marcas(base)
    assert k["del_fichero"] == [["2026-10-10T23:57:00+00:00", "2026-10-11T00:03:00+00:00"]]


@pytest.mark.parametrize("con_operaciones", [True, False])
async def test_2_lo_que_empieza_a_las_00_vale_con_el_contraste_de_la_vispera(base, red, con_operaciones):  # noqa: F811
    antes = [MANANA - i * MIN for i in range(1, 6)]
    if con_operaciones:
        await oidos(base, *antes)
    else:
        for t in antes:
            await cubre(base, V, t, 60)
    await hueco(base, V, MANANA, MANANA + 2 * MIN)
    ops = cada_minuto(DIA) if con_operaciones else [*(o for o in cada_minuto(DIA) if o[0] < ms(MANANA, -400_000))]
    publica(red, DIA, [CAB, *filas(ops)] if con_operaciones else [CAB, *filas([*ops, (ms(MANANA, -1), 100000, 1, True)])])
    if not con_operaciones:                                                   # la ultima cae en el minuto del contraste: se oyo
        await base.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", MANANA - MIN)
    publica(red, MANANA)
    inf, log = await corre(base, red, MANANA, MANANA + H, n=5 if con_operaciones else 4)
    if con_operaciones:
        assert R.codigo(inf) == 0 and len(inf["minutos"]) == 2 and red.zips() == ["2026-10-10", "2026-10-11", "2026-10-11"]
    else:
        assert R.codigo(inf) == 1 and inf["minutos"] == [] and "en el contraste de antes no hubo operaciones" in log


async def test_2_el_contraste_de_un_hueco_sale_de_su_fichero(base, red):  # noqa: F811
    """Las 00:03: de sus cinco de antes cuentan los tres del dia. Y si el fichero trae menos que lo oido, no se escribe."""
    await oidos(base, *(MANANA + i * MIN for i in range(-5, 3)))
    await hueco(base, V, MANANA + 3 * MIN, MANANA + 5 * MIN)
    publica(red, DIA)
    publica(red, MANANA)
    inf, log = await corre(base, red, MANANA, MANANA + H, escribe=False)
    assert R.codigo(inf) == 0 and "contraste cuadra (3 de 3 minutos exactos); se escribirian 2 minutos" in log
    await base.execute("UPDATE orderflow_celda SET compras = compras + 1 WHERE ts = $1", MANANA + MIN)
    inf, log = await corre(base, red, MANANA, MANANA + H)
    assert R.codigo(inf) == 1 and inf["minutos"] == [] and "contraste NO CUADRA" in log


# ------------------------------------------------------------------------------------ 3: las mismas filas que el vivo
def test_3_el_fichero_y_la_api_dan_las_mismas_operaciones(red):
    """2.000 al azar, varias en el mismo ms y una en cada borde de lo pedido, con decimales de cola: precio, base, usd, lado, hora
    e id, uno a uno."""
    azar = random.Random(12)
    bordes = [ms(DIA + i * MIN) for i in (1, 100, 101, 600, 700, 1439)]
    ops = sorted((bordes[i] if i < 6 else ms(DIA, azar.randrange(86_400_000)), f"{azar.randrange(9_000_000, 9_100_000) / 100:.2f}",
                  azar.choice(("0.001", "1.50", "12", "0.100")), azar.random() < .5) for i in range(2000))
    ops += [(ops[-1][0], "90000.10", "3", True)] * 2 + [(ms(MANANA, -1), "90000", "1", False)]
    ops[0] = (ms(DIA), *ops[0][1:])
    publica(red, DIA, [CAB, *filas(ops, 77)])
    red.filas = como_api([(ms(DIA, -9), 90000, 1, True), *ops, (ms(MANANA), 90000, 1, True)], 76)
    publica(red, DIA - timedelta(days=1), [CAB, *filas(
        [(ms(DIA - timedelta(days=1), 9), 90000, 1, True), (ms(DIA, -9), 90000, 1, True)], 75)])          # LR8-D: los de al lado prueban los bordes
    publica(red, MANANA, [CAB, *filas([(ms(MANANA), 90000, 1, True)], 77 + len(ops))])
    dias = R.DiasUsdm()
    for a, b in [(0, 1440), (0, 1), (1439, 1440), (600, 700), (100, 101)]:
        lados = ms(DIA + a * MIN), ms(DIA + b * MIN)
        del_dia = list(dias.ops(red, V, "BTC", *lados))
        assert del_dia == list(R.binance(red, V, "BTC", *lados)) and len(del_dia) == sum(lados[0] <= o[0] < lados[1] for o in ops)
    assert red.zips() == ["2026-10-09", "2026-10-10", "2026-10-11"] and red.velas == 0
    dias.close()


async def test_3_las_grandes_llevan_el_id_del_vivo_y_no_se_repiten(base, red):  # noqa: F811
    """El vivo oyo una de las dos grandes del minuto: la otra entra con su agg_trade_id y la oida no se duplica."""
    minutos = await un_hueco(base, minutos=1)
    ops = cada_minuto(DIA)
    i = next(i for i, o in enumerate(ops) if o[0] >= ms(M))
    ops[i:i + 1] = [(ms(M, 7), 100000, 11, True), (ms(M, 7), 100000, 11, True)]
    publica(red, DIA, [CAB, *filas(ops)])
    await oye(base, V, M, [(str(1000 + i), ms(M, 7), 100000, 11, True)], 20)
    inf, _ = await corre(base, red)
    assert R.codigo(inf) == 0 and inf["minutos"][0]["grandes"] == 1 and await suma(base, minutos[0]) == (22, 0, 2, 0)
    assert [f["id"] for f in await base.fetch("SELECT id FROM orderflow_grande ORDER BY id")] == [str(1000 + i), str(1001 + i)]


# ------------------------------------------------------------------------------------ 4: el coste
@pytest.fixture
def temporales(monkeypatch):
    """Los temporales que abre la herramienta, y cuantos hay abiertos a la vez como mucho."""
    abiertos, pico, abre = [], [0], R.tempfile.TemporaryFile

    def apunta(*a, **x):
        abiertos.append(abre(*a, **x))
        pico[0] = max(pico[0], sum(not f.closed for f in abiertos))
        return abiertos[-1]

    monkeypatch.setattr(R.tempfile, "TemporaryFile", apunta)
    return abiertos, pico


async def test_4_cada_fichero_se_baja_una_vez_y_en_disco_hay_uno(base, red, temporales):  # noqa: F811
    """Tres dias con dos huecos cada uno, el contraste y la escritura: tres bajadas, y nunca dos a la vez."""
    dias = [DIA + timedelta(days=i) for i in range(3)]
    for d in dias:
        await un_hueco(base, d + 9 * H)
        await un_hueco(base, d + 15 * H)
        publica(red, d)
    for escribe in (False, True):
        red.pedidos.clear()
        inf, _ = await corre(base, red, hasta=DIA + timedelta(days=3), escribe=escribe)
        assert R.codigo(inf) == 0 and red.zips() == [f"{d:%Y-%m-%d}" for d in dias] and len(red.pedidos) == 6
    assert len(inf["minutos"]) == 18
    abiertos, pico = temporales
    assert len(abiertos) == 6 and pico == [1] and all(f.closed for f in abiertos)
    assert list(R.CARPETA_BAJADAS.iterdir()) == []


async def test_4_con_dos_activos_tampoco_se_baja_dos_veces(base, red, temporales):  # noqa: F811
    """Los contrastes van todos delante de la primera escritura: el fichero de uno no puede soltar el del otro."""
    await un_hueco(base)
    for tabla, columnas in (("orderflow_celda", "nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas"),
                            ("orderflow_cobertura", "segundos, operaciones, definitivo")):
        await base.execute(f"INSERT INTO {tabla}(ts, venue, symbol, {columnas}) SELECT ts, venue, 'ETH', {columnas} FROM {tabla}")
    await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'ETH',10,0,true)", M, V)
    publica(red, DIA)
    publica(red, DIA, [CAB, *filas(cada_minuto(DIA))], "ETH")
    inf, log = await corre(base, red)
    assert R.codigo(inf) == 0 and inf["elegidos"] == {f"{V}/BTC": 3, f"{V}/ETH": 1} and len(inf["minutos"]) == 4
    assert sorted(red.pedidos) == [f"{s}USDT-aggTrades-2026-10-10.zip{x}" for s in ("BTC", "ETH") for x in ("", ".CHECKSUM")]
    assert temporales[1] == [2] and all(f.closed for f in temporales[0])


@pytest.mark.parametrize("como", ["zip cortado", "bajada cortada", "la base se cae", "una fila repetida"])
async def test_4_el_temporal_se_borra_tambien_tras_un_error(base, red, temporales, monkeypatch, como):  # noqa: F811
    await un_hueco(base)
    nombre = publica(red, DIA)
    if como == "bajada cortada":
        red.que[nombre] = ("cortada", red.que[nombre])
    elif como == "zip cortado":
        publica(red, DIA, red.que[nombre][:9000])
    elif como == "una fila repetida":
        publica(red, DIA, [CAB, *filas(cada_minuto(DIA))][:700] + filas(cada_minuto(DIA))[698:])
    else:
        async def cae(*a):
            assert not temporales[0][-1].closed                               # aqui aun lo necesita
            raise ConnectionError("caida")
        monkeypatch.setattr(R, "_escribe_minuto", cae)
        with pytest.raises(ConnectionError):
            await corre(base, red)
    if como != "la base se cae":
        inf, _ = await corre(base, red)
        assert R.codigo(inf) in (1, 2)
    assert len(temporales[0]) == 1 and temporales[0][0].closed and list(R.CARPETA_BAJADAS.iterdir()) == []


@pytest.mark.parametrize(("falta", "cabe"), [(0, True), (1, False)])
async def test_4_sin_sitio_en_el_disco_no_se_baja(base, red, monkeypatch, falta, cabe):  # noqa: F811
    """Tras la bajada tiene que quedar RESERVA libre: justo, vale; un byte menos, PENDIENTE con el motivo."""
    await un_hueco(base)
    grande = len(red.que[publica(red, DIA)])
    monkeypatch.setattr(R.shutil, "disk_usage", lambda p: SITIO(0, 0, R.RESERVA + grande - falta))
    antes = await todo(base)
    inf, log = await corre(base, red)
    assert (R.codigo(inf), len(inf["minutos"])) == ((0, 3) if cabe else (2, 0))
    if not cabe:
        assert f"fichero diario del 2026-10-10: sin sitio para la bajada en {R.CARPETA_BAJADAS}" in log and await todo(base) == antes


async def test_4_lo_que_no_cabe_ni_se_empieza_a_bajar(base, red, monkeypatch):  # noqa: F811
    """Cabe cada trozo de 1 MB, pero no el fichero que se anuncia."""
    await un_hueco(base)
    publica(red, DIA, b"x" * (3 * 2**20))
    monkeypatch.setattr(R.shutil, "disk_usage", lambda p: SITIO(0, 0, R.RESERVA + 2**20))
    inf, log = await corre(base, red)
    assert R.codigo(inf) == 2 and f"hacen falta {R.RESERVA + 3 * 2**20}" in log


async def test_4_sin_carpeta_para_la_bajada_queda_pendiente(base, red):  # noqa: F811
    await un_hueco(base)
    publica(red, DIA)
    R.CARPETA_BAJADAS.rmdir()
    inf, log = await corre(base, red)
    assert R.codigo(inf) == 2 and "no hay donde guardar la bajada" in log


async def test_4_el_disco_que_falla_al_escribir_queda_pendiente(base, red, monkeypatch):  # noqa: F811
    """No es un fichero malo: no se apunta como rechazo."""
    await un_hueco(base)
    publica(red, DIA)

    def lleno(*a, **x):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(R.tempfile, "TemporaryFile", lleno)
    inf, log = await corre(base, red)
    assert R.codigo(inf) == 2 and "no se pudo guardar en" in log and "No space left" in log and await marcas(base) == [None]


async def test_4_un_activo_sin_fichero_no_para_a_los_otros(base, red):  # noqa: F811
    await un_hueco(base)
    await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) "
                       "SELECT ts, venue, 'ETH', segundos, operaciones, definitivo FROM orderflow_cobertura")
    await base.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'ETH',10,0,true)", M, V)
    publica(red, DIA)
    inf, _ = await corre(base, red)
    assert R.codigo(inf) == 2 and inf["cuenta"]["hechos"] == 3 and [p.split(" (")[0] for p in inf["pendientes"]] == [
        "binance_usdm ETH sin contraste, fichero diario del 2026-10-10: sin publicar"]

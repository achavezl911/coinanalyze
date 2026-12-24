"""VEL-1 · tools/archivo/repone_velas.py y K136: las velas que no son las de la bolsa, puestas desde sus ficheros.

Los ficheros los sirve un servidor de mentira, con los nombres y las columnas de los de verdad; la verdad de cada vela se calcula aqui
aparte, orden a orden. Lo medido con produccion y con los ficheros reales va en la entrega.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import http.server
import io
import os
import random
import re
import subprocess
import threading
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from repara_diario_siembra import dsn, esquema, otra

from app.datos import data_gap, long_short_ratio, ohlcv
from app.ingest import upsert_ohlcv
from tools.archivo import repone_velas as V

RAIZ = Path(__file__).resolve().parents[1]
BTC, PAR, UN_DIA = "BTCUSDT_PERP.A", "BTCUSDT", timedelta(days=1)
RET = {"1min": 120, "5min": 1500, "4hour": 1500, "ratio": 120}
CALMA = 700                                    # el minuto del dia sin ninguna orden en la bolsa
POR_DIA = 1439 * 2                             # ordenes de un dia: los numeros siguen de un dia a otro
HOY = DIA = date.min                           # los pone cada prueba al empezar: una corrida puede cruzar las 00:00Z


@pytest.fixture(autouse=True)
def _hoy():
    global HOY, DIA
    HOY = datetime.now(UTC).date()
    DIA = HOY - 5 * UN_DIA


def ops_de(dia: date) -> list[tuple[int, float, float, bool]]:
    azar, ini = random.Random(str(dia)), V._seg(dia) * 1000
    return [(ini + m * 60_000 + s, 60_000 + azar.randrange(5000) / 10, azar.randrange(1, 9000) / 1000, azar.random() < .5)
            for m in range(1440) if m != CALMA for s in sorted(azar.randrange(60_000) for _ in range(2))]


def filas_de(dia: date) -> list[str]:
    n = dia.toordinal() * POR_DIA
    return [f"{n + i},{p!r},{q!r},{300 * (n + i)},{300 * (n + i) + 299},{ms},{'false' if c else 'true'}" for i, (ms, p, q, c) in enumerate(ops_de(dia))]


def verdad(t: int, segundos: int) -> tuple | None:
    ops = [x for x in ops_de(datetime.fromtimestamp(t, UTC).date()) if t * 1000 <= x[0] < (t + segundos) * 1000]
    if not ops:
        return None
    precios, compras = [x[1] for x in ops], [x[2] for x in ops if x[3]]
    return (precios[0], max(precios), min(precios), precios[-1], round(sum(x[2] for x in ops), 3), round(sum(compras), 3), len(ops), len(compras))


def zip_de(nombre: str, filas: list[str], cab: str | None = V.CABECERA) -> bytes:
    crudo = io.BytesIO()
    with zipfile.ZipFile(crudo, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nombre + ".csv", "\n".join(([cab] if cab else []) + filas) + "\n")
    return crudo.getvalue()


class Web:
    """El servidor de ficheros: ruta -> bytes. Apunta lo que le piden."""

    def __init__(self) -> None:
        self.hay: dict[str, bytes] = {}
        self.pedido: list[str] = []

    def pon(self, nombre: str, datos: bytes, sello: str | None = None) -> None:
        self.hay[nombre + ".zip"] = datos
        self.hay[nombre + ".zip.CHECKSUM"] = f"{sello or hashlib.sha256(datos).hexdigest()}  {nombre}.zip\n".encode()

    def dia(self, dia: date, filas: list[str] | None = None, **k) -> None:
        nombre = f"{PAR}-aggTrades-{dia}"
        self.pon(nombre, zip_de(nombre, filas or filas_de(dia), **k))

    def velas_1m(self, dia: date) -> None:
        nombre, ini, filas = f"{PAR}-1m-{dia}", V._seg(dia), []
        for t in range(ini, ini + 86_400, 60):
            if v := verdad(t, 60):
                filas.append(f"{t * 1000},{v[0]},{v[1]},{v[2]},{v[3]},{v[4]},{t * 1000 + 59_999},1,{9 * v[6]},{v[5]},1,0")
        self.pon(nombre, zip_de(nombre, filas, "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,q,ignore"))


@pytest.fixture
def web(monkeypatch, tmp_path):
    w = Web()

    class Contesta(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            nombre = self.path.rsplit("/", 1)[1]
            w.pedido.append(nombre)
            datos = w.hay.get(nombre)
            self.send_response(200 if datos is not None else 404)
            self.send_header("Content-Length", str(len(datos or b"")))
            self.end_headers()
            self.wfile.write(datos or b"")

        def log_message(self, *a) -> None:
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Contesta)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    w.url = f"http://127.0.0.1:{s.server_port}/"
    monkeypatch.setattr(V, "VISION", w.url)
    monkeypatch.setattr(V.R, "CARPETA_BAJADAS", tmp_path)
    monkeypatch.setattr(V.R, "RESERVA", 0)
    for d in range(4):
        w.dia(DIA + d * UN_DIA)
    yield w
    s.shutdown()
    s.server_close()


async def siembra(c, intervalo: str, a: date, b: date) -> dict[int, tuple]:
    """Las velas buenas de [a, b), por la sentencia del vivo."""
    paso = V.SEGUNDOS[intervalo]
    buenas = {t: v for t in range(V._seg(a), V._seg(b), paso) if (v := verdad(t, paso))}
    await ohlcv.upsert(c, [(V._hora(t), BTC, intervalo, *v) for t, v in buenas.items()])
    return buenas


async def todo(c) -> dict[str, list[str]]:
    return {t: [r[0] for r in await c.fetch(f"SELECT row_to_json(x)::text FROM {t} x ORDER BY 1")] for t in ("ohlcv", "long_short_ratio", "data_gap")}


async def filas(c, intervalo: str) -> dict[int, tuple]:
    return {f["t"]: tuple(f)[1:] for f in await c.fetch(
        f"SELECT extract(epoch FROM ts)::bigint AS t, {', '.join(V.VELA)} FROM ohlcv WHERE symbol=$1 AND interval=$2", BTC, intervalo)}


async def corre(c, a: date, b: date, intervalo: str, copias: Path, escribe: bool = False) -> tuple[int, str]:
    dicho: list[str] = []
    rc = await V.repone(c, V.S.Despacio(), a, b, intervalo, escribe=escribe, retencion=RET, copias=copias, symbols=(BTC,), log=dicho.append)
    return rc, "\n".join(dicho)


def lotes(dicho: str) -> list[str]:
    return re.findall(r"lote=(\S+)", dicho)


async def pisa(c, intervalo: str, t: int, v: tuple) -> None:
    await c.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval=$2 AND ts=$3", BTC, intervalo, V._hora(t))
    await ohlcv.upsert(c, [(V._hora(t), BTC, intervalo, *v)])


# ------------------------------------------------------------------------------------------------- lo malo se encuentra
@pytest.mark.parametrize("intervalo", ["1min", "5min", "4hour", "daily"])
async def test_lo_mal_y_lo_que_falta_se_pone_y_nada_mas(web, tmp_path, intervalo):
    a, b, paso = DIA, DIA + 2 * UN_DIA, V.SEGUNDOS[intervalo]
    async with esquema() as c:
        await siembra(c, intervalo, a - UN_DIA, b + UN_DIA)              # fuera del tramo, tambien: no se tocan
        buenas = await filas(c, intervalo)
        ini, quinto = V._seg(a), V._seg(a) + (paso if intervalo != "daily" else 0)
        malas = {quinto: verdad(quinto + 240, 60) if intervalo == "5min" else (*buenas[quinto][:4], buenas[quinto][4] * .98, 0.0, 1, 0)}
        if intervalo == "daily":                                         # la minima que no es, como las del proveedor
            o, h, _, cierre, *resto = buenas[quinto]
            malas[quinto] = (o, h, min(o, cierre), cierre, *resto)
        for t, v in malas.items():
            await pisa(c, intervalo, t, v)
        faltan = [V._seg(b) - paso] if intervalo == "daily" else [ini + k * paso for k in (3, 4, 5)]
        await c.execute("DELETE FROM ohlcv WHERE interval=$1 AND ts = ANY($2)", intervalo, [V._hora(t) for t in faltan])
        sobra = ini + CALMA * 60
        if intervalo == "1min":                                          # una guardada que la bolsa no tiene
            await pisa(c, intervalo, sobra, (1.0, 1.0, 1.0, 1.0, 1.0, 0.0, 1, 0))
        antes, malo = await todo(c), await filas(c, intervalo)

        rc, dicho = await corre(c, a, b, intervalo, tmp_path)
        assert rc == 0 and await todo(c) == antes and not list(tmp_path.glob("*.gz"))
        total = dicho.splitlines()[-1]
        assert f"distintas=1 faltan={len(faltan)} sobran={int(intervalo == '1min')} sin_juzgar=0 " in total, dicho
        assert re.search(rf"^distinta {re.escape(BTC)} {intervalo} {V._dice(quinto)} .*->", dicho, re.M)
        assert re.search(rf"^falta {re.escape(BTC)} {intervalo} {V._dice(faltan[0])} a .*: {len(faltan)}$", dicho, re.M)
        assert ("la bolsa no la tiene, se queda" in dicho) == (intervalo == "1min")

        rc, dicho = await corre(c, a, b, intervalo, tmp_path, escribe=True)
        ahora = await filas(c, intervalo)
        assert rc == 0 and {t for t in ahora if ahora[t] != malo.get(t)} == {quinto, *faltan}
        assert all(ahora[t] == pytest.approx(verdad(t, paso), abs=1e-9) for t in (quinto, *faltan))
        assert "distintas=0 faltan=0" in (await corre(c, a, b, intervalo, tmp_path))[1].splitlines()[-1]

        for lote in reversed(lotes(dicho)):
            ruta = tmp_path / f"{lote}.json.gz"
            hecho = await todo(c)
            assert await V.deshace(c, ruta, escribe=False, retencion=RET) and await todo(c) == hecho
            assert await V.deshace(c, ruta, escribe=True, retencion=RET)
            assert await V.deshace(c, ruta, escribe=True, retencion=RET) == 0
        assert await todo(c) == antes                                    # los mismos bytes


@pytest.mark.parametrize(("campo", "aparta", "que"), [
    ("volume", .0004, "iguales"), ("volume", .0006, "parecidas"), ("volume", -.0499, "parecidas"), ("volume", -.0501, "distintas"),
    ("volume", .0501, "distintas"), ("buy_volume", -.0004, "iguales"), ("buy_volume", -.0499, "parecidas"), ("buy_volume", -.0501, "distintas"),
    ("high", .1, "distintas"), ("low", .1, "distintas"), ("open", 0, "iguales"), ("open", .0499, "parecidas"), ("open", .0501, "distintas"),
    ("close", -.0504, "parecidas"), ("close", -.0506, "distintas"), ("tx", 1, "parecidas"), ("btx", -1, "parecidas")])
def test_que_es_igual_y_que_esta_mal_en_cada_campo(campo, aparta, que):
    suya = (100., 102., 98., 101., 5., 2., 10, 4)
    i = V.VELA.index(campo)
    nuestra = (*suya[:i], suya[i] + aparta, *suya[i + 1:])
    plan = V.planea({BTC: V.Bolsa({0: suya})}, {(BTC, 0): nuestra}, {BTC: 0}, V.VELA, 60, 60)
    assert (plan.iguales, len(plan.parecidas), len(plan.distintas)) == tuple(int(que == x) for x in ("iguales", "parecidas", "distintas"))
    assert plan.pone == ({(BTC, 0): suya} if que == "distintas" else {})  # la fila entera, y no el campo


async def test_los_bordes_del_tramo_y_la_vela_abierta(web, tmp_path):
    async with esquema() as c:
        buenas = await siembra(c, "5min", DIA, DIA + 3 * UN_DIA)
        a, b = V._seg(DIA + UN_DIA), V._seg(DIA + 2 * UN_DIA)
        for t in (a - 300, a, b - 300, b):
            await pisa(c, "5min", t, (*buenas[t][:4], 1.0, 0.5, 1, 1))
        _, dicho = await corre(c, DIA + UN_DIA, DIA + 2 * UN_DIA, "5min", tmp_path, escribe=True)
        ahora = await filas(c, "5min")
        assert [ahora[t][4] == 1.0 for t in (a - 300, a, b - 300, b)] == [True, False, False, True], dicho
    # la vela que acaba justo ahora ya cerro; un segundo antes, no
    suya = (100., 102., 98., 101., 5., 2., 10, 4)
    for ahora, abiertas in ((299, 1), (300, 0)):
        plan = V.planea({BTC: V.Bolsa({0: suya})}, {}, {BTC: 0}, V.VELA, 300, ahora)
        assert (plan.abiertas, len(plan.faltan)) == (abiertas, 1 - abiertas)


async def test_hoy_y_lo_que_no_esta_publicado_no_se_escriben(web, tmp_path):
    async with esquema() as c:
        await siembra(c, "5min", DIA + 3 * UN_DIA, DIA + 4 * UN_DIA)
        antes = await todo(c)
        web.dia(HOY)                                                     # aunque alguien lo sirviera
        rc, dicho = await corre(c, HOY - UN_DIA, HOY + UN_DIA, "5min", tmp_path, escribe=True)
        assert rc == 2 and await todo(c) == antes
        assert f"fichero del {HOY - UN_DIA}: sin publicar" in dicho and f"{PAR}-aggTrades-{HOY}.zip" not in web.pedido


async def test_lo_anterior_a_la_serie_o_a_la_poda_no_falta(web, tmp_path):
    async with esquema() as c:
        t = V._seg(DIA) + 7200
        await ohlcv.upsert(c, [(V._hora(t), BTC, "1min", *verdad(t, 60))])
        _, dicho = await corre(c, DIA, DIA + UN_DIA, "1min", tmp_path)
        assert "anteriores=120 " in dicho.splitlines()[-1] and "faltan=1318 " in dicho.splitlines()[-1]
        limite = (await c.fetchval("SELECT now()")).timestamp() - 3 * 86_400
        plan = V.planea({BTC: V.Bolsa({t: (1.,) * 8 for t in (0, 60)})}, {}, {BTC: 60}, V.VELA, 60, limite)
        assert (plan.viejas, list(plan.faltan)) == (1, [(BTC, 60)])


# ------------------------------------------------------------------------------------------------- los ficheros
def estropea(filas_: list[str], que: str) -> dict:
    n = len(filas_) // 2
    if que == "repetida":
        return {"filas": [*filas_[:n], filas_[n - 1], *filas_[n:]]}
    if que == "otro mes":
        return {"filas": filas_de(DIA - 40 * UN_DIA)}
    if que == "a medias":
        return {"filas": [*filas_[:-1], filas_[-1][:12]]}
    if que == "cantidad cero":
        return {"filas": [*filas_[:n], ",".join([*filas_[n].split(",")[:2], "0", *filas_[n].split(",")[3:]]), *filas_[n + 1:]]}
    return {"filas": filas_, "cab": "id,precio"}


@pytest.mark.parametrize("que", ["repetida", "otro mes", "a medias", "cantidad cero", "cabecera", "cortado", "huella", "sin huella", "otro nombre"])
async def test_un_fichero_que_no_vale_no_escribe_nada(web, tmp_path, que):
    nombre = f"{PAR}-aggTrades-{DIA}"
    bueno = web.hay[nombre + ".zip"]
    if que == "cortado":
        web.pon(nombre, bueno[:-200])
    elif que == "huella":
        web.pon(nombre, bueno, sello="0" * 64)
    elif que == "sin huella":
        del web.hay[nombre + ".zip.CHECKSUM"]
    elif que == "otro nombre":
        web.pon(nombre, zip_de("otro", filas_de(DIA)))
    else:
        web.dia(DIA, **estropea(filas_de(DIA), que))
    async with esquema() as c:
        await siembra(c, "5min", DIA, DIA + UN_DIA)
        await c.execute("DELETE FROM ohlcv WHERE ts > $1", V._hora(V._seg(DIA) + 3600))
        antes = await todo(c)
        rc, dicho = await corre(c, DIA, DIA + UN_DIA, "5min", tmp_path, escribe=True)
        assert rc == 2 and await todo(c) == antes and "sin_juzgar=288 " in dicho.splitlines()[-1], dicho


async def test_sin_cabecera_vale_igual(web, tmp_path):
    web.dia(DIA, cab=None)
    async with esquema() as c:
        await siembra(c, "4hour", DIA, DIA + UN_DIA)
        rc, dicho = await corre(c, DIA, DIA + UN_DIA, "4hour", tmp_path)
        assert rc == 0 and "iguales=6 distintas=0 faltan=0" in dicho


@pytest.mark.parametrize("donde", ["dentro", "con los numeros seguidos", "entre dos dias", "entre dos dias, seguidos", "acaba pronto"])
async def test_si_al_fichero_le_faltan_ordenes_esas_velas_no_se_juzgan(web, tmp_path, donde):
    suyas, manana = filas_de(DIA), DIA + UN_DIA
    if donde == "dentro":                                                # del minuto 100 al 101
        web.dia(DIA, suyas[:201] + suyas[203:])
        sin = [100, 101]
    elif donde == "con los numeros seguidos":                            # como el 2026-10-27: solo lo dicen las operaciones sueltas
        web.dia(DIA, suyas[:201] + [f"{int(x.split(',')[0]) - 2},{x.split(',', 1)[1]}" for x in suyas[203:]])
        web.dia(manana, [f"{int(x.split(',')[0]) - 2},{x.split(',', 1)[1]}" for x in filas_de(manana)])
        sin = [100, 101]
    elif donde == "entre dos dias, seguidos":
        web.dia(manana, [f"{int(x.split(',')[0]) - 2},{x.split(',', 1)[1]}" for x in filas_de(manana)[2:]])
        sin = [1439, 1440, 1441]
    elif donde == "entre dos dias":
        web.dia(manana, filas_de(manana)[1:])
        sin = [1439, 1440]
    else:
        web.dia(DIA, suyas[:-6])                                         # los minutos 1437 a 1439
        sin = [1436, 1437, 1438, 1439, 1440]
    async with esquema() as c:
        await siembra(c, "1min", DIA, manana + UN_DIA)
        antes = await todo(c)
        rc, dicho = await corre(c, DIA, manana + UN_DIA, "1min", tmp_path, escribe=True)
        assert rc == 2 and await todo(c) == antes and f"sin_juzgar={len(sin)} " in dicho.splitlines()[-1], dicho
        assert "le faltan ordenes" in dicho and "distintas=0 " in dicho.splitlines()[-1]


@pytest.mark.parametrize(("salto", "faltas"), [(500, 0), (501, 1)])
def test_el_borde_del_salto_de_operaciones_sueltas(salto, faltas):
    suyas = filas_de(DIA)
    partidas = [x.split(",") for x in suyas]
    movidas = [",".join([p[0], *p[1:3], *(str(int(y) + salto * (i > 99)) for y in p[3:5]), *p[5:]]) for i, p in enumerate(partidas)]
    with zipfile.ZipFile(io.BytesIO(zip_de("x", movidas))) as z:
        assert len(V.lee_ordenes(z, "x.csv", V._seg(DIA), V._seg(DIA + UN_DIA)).faltas) == faltas


async def test_un_mes_cerrado_sale_de_su_fichero_y_si_no_esta_de_los_dias(web, tmp_path):
    fin = HOY.replace(day=1)
    ini = (fin - UN_DIA).replace(day=1)
    dias, mes = V._dias(ini, fin), f"{PAR}-aggTrades-{ini:%Y-%m}"
    async with esquema() as c:
        buenas = await siembra(c, "daily", ini, fin)
        await c.execute("DELETE FROM ohlcv WHERE ts = $1", V._hora(V._seg(ini + 9 * UN_DIA)))
        web.pon(mes, zip_de(mes, [x for d in dias for x in filas_de(d)]))
        rc, dicho = await corre(c, ini, fin, "daily", tmp_path)
        assert rc == 0 and f"iguales={len(buenas) - 1} distintas=0 faltan=1" in dicho and web.pedido == [mes + ".zip.CHECKSUM", mes + ".zip"]
        web.pedido.clear()
        del web.hay[mes + ".zip.CHECKSUM"]
        for d in dias:
            web.dia(d)
        rc, dicho = await corre(c, ini, fin, "daily", tmp_path, escribe=True)
        assert rc == 0 and await filas(c, "daily") == {t: pytest.approx(v, abs=1e-9) for t, v in buenas.items()}
        assert len(web.pedido) == 1 + 2 * len(dias)
        web.pedido.clear()                                               # un mes sin su ultimo dia: por dias
        await corre(c, ini, fin - UN_DIA, "daily", tmp_path)
        assert not [n for n in web.pedido if mes + ".zip" in n]


# ------------------------------------------------------------------------------------------------- que se quede
@pytest.mark.parametrize("intervalo", ["1min", "5min", "4hour", "daily"])
async def test_la_pasada_siguiente_del_proveedor_no_la_pisa(web, tmp_path, intervalo):
    paso = V.SEGUNDOS[intervalo]
    async with esquema() as c:
        buenas = await siembra(c, intervalo, DIA, DIA + 2 * UN_DIA)
        t, vecina = V._seg(DIA + UN_DIA), V._seg(DIA)
        await c.execute("DELETE FROM ohlcv WHERE ts = $1", V._hora(t))
        _, dicho = await corre(c, DIA + UN_DIA, DIA + 2 * UN_DIA, intervalo, tmp_path, escribe=True)
        puesta = (await filas(c, intervalo))[t]
        assert puesta == pytest.approx(buenas[t], abs=1e-9)

        mucho = 1e6                                                      # mas que la puesta: lo que la guarda es la marca

        def suyo(x: int) -> dict:
            return {"t": x, "o": 60_100, "h": 60_200, "l": 60_000, "c": 60_150, "v": mucho, "bv": 1, "tx": 2, "btx": 1}
        await upsert_ohlcv(c, {BTC: [suyo(vecina), suyo(t)]}, {BTC: BTC}, vecina, t + paso, intervalo)
        ahora = await filas(c, intervalo)
        assert ahora[t] == puesta and ahora[vecina][4] == mucho              # la que no se puso sigue siendo la del proveedor
        await ohlcv.quita(c, BTC, intervalo, V._hora(t))
        assert t in await filas(c, intervalo)
        with pytest.raises(V.R.NoDeshace):                               # alguien la cambio a mano: no se deshace nada
            await c.execute("UPDATE ohlcv SET tx = tx + 1 WHERE ts = $1", V._hora(t))
            await V.deshace(c, tmp_path / f"{lotes(dicho)[0]}.json.gz", escribe=True, retencion=RET)
        await c.execute("UPDATE ohlcv SET tx = tx - 1 WHERE ts = $1", V._hora(t))
        await V.deshace(c, tmp_path / f"{lotes(dicho)[0]}.json.gz", escribe=True, retencion=RET)
        await upsert_ohlcv(c, {BTC: [suyo(t)]}, {BTC: BTC}, vecina, t + paso, intervalo)
        assert (await filas(c, intervalo))[t][4] == mucho                # deshecha, vuelve a mandar el proveedor


async def test_una_respuesta_mas_corta_no_pisa_la_vela():
    t = V._seg(DIA)
    async with esquema() as c:
        await ohlcv.upsert(c, [(V._hora(t), BTC, "1min", 10.0, 12.0, 9.0, 11.0, 5.0, 2.0, 7, 3)])
        for volumen, queda in ((4.999, 5.0), (0.0, 5.0), (5.0, 5.0), (5.001, 5.001)):
            await ohlcv.upsert(c, [(V._hora(t), BTC, "1min", 10.0, 12.0, 9.0, 11.5, volumen, 0.0, 6, 0)])
            v = (await filas(c, "1min"))[t]
            assert v == ((10.0, 12.0, 9.0, 11.0, 5.0, 2.0, 7, 3) if volumen < 5 else (10.0, 12.0, 9.0, 11.5, queda, 0.0, 6, 0))


async def test_una_marca_de_otra_fuente_o_de_otra_vela_no_protege():
    t = V._seg(DIA)
    async with esquema() as c:
        v = (60_000.0, 60_000.0, 60_000.0, 60_000.0, 1.0, 1.0, 1, 1)
        await ohlcv.upsert(c, [(V._hora(t), BTC, "5min", *v)])
        for feed, symbol, a, fuente in (("ohlcv_1min", BTC, t, V.FUENTE), ("ohlcv_5min", "ETHUSDT_PERP.A", t, V.FUENTE),
                                        ("ohlcv_5min", BTC, t + 300, V.FUENTE), ("ohlcv_5min", BTC, t - 300, V.FUENTE), ("ohlcv_5min", BTC, t, "otra")):
            assert await data_gap.marca_velas(c, feed, symbol, feed[6:], V._hora(a), V._hora(a + 300), fuente, "{}")
        await ohlcv.upsert(c, [(V._hora(t), BTC, "5min", *v[:4], 2.0, 1.0, 1, 1)])
        assert (await filas(c, "5min"))[t][4] == 2.0


async def test_dos_a_la_vez(web, tmp_path):
    async with esquema() as c:
        buenas = await siembra(c, "5min", DIA, DIA + UN_DIA)
        await c.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", V._hora(V._seg(DIA) + 3600), V._hora(V._seg(DIA) + 7200))
        d = await otra(c)
        try:
            (tmp_path / "uno").mkdir()
            (tmp_path / "dos").mkdir()
            x, y = await asyncio.gather(corre(c, DIA, DIA + UN_DIA, "5min", tmp_path / "uno", escribe=True),
                                        corre(d, DIA, DIA + UN_DIA, "5min", tmp_path / "dos", escribe=True))
        finally:
            await d.close()
        assert x[0] == y[0] == 0 and len(lotes(x[1]) + lotes(y[1])) == 1, (x, y)
        assert await filas(c, "5min") == {t: pytest.approx(v, abs=1e-9) for t, v in buenas.items()}
        assert await c.fetchval("SELECT count(*) FROM data_gap") == 1


async def test_cierra_el_hueco_declarado_cuando_esta_entero_y_deshacer_lo_reabre(web, tmp_path):
    ini = V._seg(DIA)
    async with esquema() as c:
        await siembra(c, "1min", DIA, DIA + UN_DIA)
        await c.execute("DELETE FROM ohlcv WHERE ts >= $1 AND ts < $2", V._hora(ini + 600), V._hora(ini + 1200))
        for a, b in ((ini + 600, ini + 1200), (ini + 660, ini + 720), (ini - 300, ini + 660)):   # el ultimo asoma: sigue sin estar entero
            g = await data_gap.registra(c, "ohlcv_1min", "cadence", "binance", "perpetual", BTC, "1min", V._hora(a), V._hora(b),
                                        timedelta(minutes=1), "missing_interval", "prueba", "prueba")
            if a == ini + 660:
                await data_gap.marca_irrecuperable(c, g, "la fuente ya no lo da")
        antes = await todo(c)
        _, dicho = await corre(c, DIA, DIA + UN_DIA, "1min", tmp_path, escribe=True)
        estados = [tuple(r) for r in await c.fetch("SELECT status, recovered_by FROM data_gap WHERE detection_source='prueba' ORDER BY id")]
        assert estados == [("recovered", V.FUENTE), ("recovered", V.FUENTE), ("unresolved", None)]
        await V.deshace(c, tmp_path / f"{lotes(dicho)[0]}.json.gz", escribe=True, retencion=RET)
        assert await todo(c) == antes


async def test_sin_sitio_para_la_copia_no_se_escribe(web, tmp_path, monkeypatch):
    async with esquema() as c:
        await siembra(c, "daily", DIA, DIA + 2 * UN_DIA)
        await pisa(c, "daily", V._seg(DIA + UN_DIA), (*verdad(V._seg(DIA + UN_DIA), 86_400)[:4], 1.0, 1.0, 1, 1))
        antes = await todo(c)
        with pytest.raises(V.R.SinCopia):
            await corre(c, DIA, DIA + 2 * UN_DIA, "daily", tmp_path / "no-esta", escribe=True)

        def llena(*a) -> None:
            raise OSError("sin sitio")
        monkeypatch.setattr(V.R, "_a_disco", llena)
        with pytest.raises(V.R.SinCopia):
            await corre(c, DIA, DIA + 2 * UN_DIA, "daily", tmp_path, escribe=True)
        assert await todo(c) == antes


# ------------------------------------------------------------------------------------------------- long_short_ratio
def metrics(dia: date, atraso: int = 0) -> bytes:
    """Las 288 lecturas de un dia, desordenadas. Con atraso, la que dice T es la de T + atraso."""
    filas_ = [f"{V._hora(t):%Y-%m-%d %H:%M:%S},{PAR},1,1,1,1,{x_de(t + atraso)},1" for t in range(V._seg(dia), V._seg(dia) + 86_400, 300)]
    random.Random(1).shuffle(filas_)
    return zip_de(f"{PAR}-metrics-{dia}", filas_, "create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,"
                  "sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio")


def x_de(t: int) -> str:
    return f"{1.5 + random.Random(t).random():.8f}"


@pytest.mark.parametrize("atraso", [0, 300])
async def test_ratio_pone_las_que_faltan_en_su_instante(web, tmp_path, atraso):
    ini = V._seg(DIA)
    web.pon(f"{PAR}-metrics-{DIA}", metrics(DIA, atraso))
    async with esquema() as c:
        buenas = {t: V.razon(x_de(t)) for t in range(ini, ini + 86_400, 300)}
        await long_short_ratio.upsert(c, [(V._hora(t), BTC, "5min", *v) for t, v in buenas.items()])
        await c.execute("DELETE FROM long_short_ratio WHERE ts >= $1 AND ts < $2", V._hora(ini + 6000), V._hora(ini + 9000))
        antes = await todo(c)
        rc, dicho = await corre(c, DIA, DIA + UN_DIA, "ratio", tmp_path, escribe=True)
        assert rc == (2 if atraso else 0) and "faltan=10 " in dicho.splitlines()[-1], dicho       # con atraso, la de las 00:00 esta en la vispera
        assert {f["t"]: tuple(f)[1:] for f in await c.fetch(
            "SELECT extract(epoch FROM ts)::bigint AS t, long_pct, short_pct, ratio FROM long_short_ratio")} == buenas
        await V.deshace(c, tmp_path / f"{lotes(dicho)[0]}.json.gz", escribe=True, retencion=RET)
        assert await todo(c) == antes


@pytest.mark.parametrize("que", ["dos que no casan", "tres que no casan", "pocas"])
async def test_ratio_no_se_pone_si_el_dia_no_se_prueba(web, tmp_path, que):
    ini = V._seg(DIA)
    web.pon(f"{PAR}-metrics-{DIA}", metrics(DIA))
    async with esquema() as c:
        cuantas = 200 if que != "pocas" else V.CONTRASTE_MINIMO - 1
        await long_short_ratio.upsert(c, [(V._hora(t), BTC, "5min", *V.razon(x_de(t))) for t in range(ini, ini + cuantas * 300, 300)])
        if que != "pocas":
            await c.execute("UPDATE long_short_ratio SET ratio = ratio + 0.0001 WHERE ts > $1", V._hora(ini + (197 if que[0] == "d" else 196) * 300))
        antes = await todo(c)
        rc, dicho = await corre(c, DIA, DIA + UN_DIA, "ratio", tmp_path, escribe=True)
        if que[0] == "d":                                                # el 99 % justo: se ponen las que faltan, y esas dos se quedan
            assert rc == 0 and " distintas=0 faltan=88 " in dicho.splitlines()[-1] and "parecidas=2 filas=88" in dicho, dicho
            assert set(antes["long_short_ratio"]) < set((await todo(c))["long_short_ratio"])
            return
        assert rc == 2 and await todo(c) == antes and ("solo 197 de 200" if que != "pocas" else "solo 11 filas") in dicho, dicho


@pytest.mark.parametrize(("x", "fila"), [("1.97000439", (66.33, 33.67, 1.97)), ("3.11621803", (75.71, 24.29, 3.1169)),
                                         ("0", None), ("", None), ("NaN", None), ("-1", None), ("99999999", None)])
def test_la_razon_como_la_da_el_proveedor(x, fila):
    assert V.razon(x) == fila


# ------------------------------------------------------------------------------------------------- K136
@contextlib.asynccontextmanager
async def con_check(c, web, tmp_path):
    esquema_ = await c.fetchval("SELECT current_schema()")
    (tmp_path / "bin").mkdir()
    falso = tmp_path / "bin/prodsql"
    falso.write_text(f'#!/bin/sh\nexport PGOPTIONS="-c search_path={esquema_},public -c timezone=UTC"\nexec psql -X -A -t -q "-F|" -v ON_ERROR_STOP=1 '
                     f"-d '{dsn()}' -c \"$*\"\n")
    falso.chmod(0o755)
    guion = tmp_path / "K136-velas.py"                                   # una moneda: las otras dos son lo mismo
    texto = (RAIZ / "harness/checks/K136-velas.py").read_text()
    assert texto.count(f'"{BTC}": "{PAR}", ') == 1
    guion.write_text(re.sub(r"^PARES = .*$", f'PARES = {{"{BTC}": "{PAR}"}}', texto, flags=re.M))

    async def pasa(**entorno) -> tuple[int, str]:
        p = await asyncio.to_thread(subprocess.run, ["python3", "-I", str(guion)], capture_output=True, text=True, timeout=120, env={
            **os.environ, "K136_HARNESS": str(tmp_path), "K136_VISION": web.url, "K136_PAUSA": "0", **entorno})
        return p.returncode, p.stdout + p.stderr
    yield pasa


async def test_k136_la_fina_suma_la_gruesa_y_ayer_es_el_de_la_bolsa(web, tmp_path):
    ayer = HOY - UN_DIA
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        assert (await pasa())[0] == 2                                    # vacia: no es verde
        # sin minutos en calma: una vela que la bolsa no tiene deja la gruesa sin todas sus finas, y no se compara
        t0 = V._seg(HOY - 3 * UN_DIA)
        minutos = {t: verdad(t, 60) or (verdad(t - 60, 60)[3],) * 4 + (0.0, 0.0, 0, 0) for t in range(t0, V._seg(HOY), 60)}
        for iv in ("1min", "5min", "4hour", "daily"):
            paso = V.SEGUNDOS[iv]
            await ohlcv.upsert(c, [(V._hora(t), BTC, iv, *V.velas(minutos, t, paso)) for t in range(t0, V._seg(HOY), paso)])
        web.velas_1m(ayer)
        rc, dicho = await pasa()
        assert rc == 0 and dicho.startswith("VERDE") and f"las del {ayer} contra la bolsa" in dicho, dicho
        del web.hay[f"{PAR}-1m-{ayer}.zip"]                              # aun sin publicar: el dia de antes, y lo dice
        web.velas_1m(ayer - UN_DIA)
        rc, dicho = await pasa()
        assert rc == 0 and f"las del {ayer - UN_DIA} contra la bolsa" in dicho, dicho
        rc, dicho = await pasa(K136_DIA=str(ayer))
        assert rc == 2 and "sin publicar" in dicho

        # (a): una hora con solo el quinto minuto de cada cinco
        malas = range(t0 + 7200, t0 + 10_800, 300)
        buenas = await filas(c, "5min")
        for x in malas:
            await pisa(c, "5min", x, minutos[x + 240])
        rc, dicho = await pasa()
        assert rc == 1 and "1 velas de 4hour no son lo que suman sus 5min" in dicho and "1 velas de daily no son lo que suman sus 5min" in dicho
        assert f"{BTC} 4hour {V._dice(t0)}" in dicho and "12 velas de 5min no son lo que suman sus 1min" in dicho
        for x in malas:
            await pisa(c, "5min", x, buenas[x])
        assert (await pasa())[0] == 0
        # un hueco no es una contradiccion: eso es de K37
        await c.execute("DELETE FROM ohlcv WHERE interval='5min' AND ts=ANY($1)", [V._hora(x) for x in malas])
        assert (await pasa())[0] == 0
        for x in malas:
            await pisa(c, "5min", x, buenas[x])

        # (b): todos los intervalos de casa de acuerdo, y ninguno es el de la bolsa
        web.velas_1m(ayer)
        corto = {x: v if x < V._seg(ayer) or v[2] > min(y[2] for z, y in minutos.items() if z >= V._seg(ayer)) else (v[1],) * 4 + v[4:]
                 for x, v in minutos.items()}
        for iv in ("1min", "5min", "4hour", "daily"):
            paso = V.SEGUNDOS[iv]
            for x in range(V._seg(ayer), V._seg(HOY), paso):
                if (nueva := V.velas(corto, x, paso)) != V.velas(minutos, x, paso):
                    await pisa(c, iv, x, nueva)
        rc, dicho = await pasa()
        assert rc == 1 and "que suman" not in dicho and re.search(rf"{re.escape(BTC)} daily {ayer}T00:00Z: .*low=\S+ y la bolsa", dicho), dicho
        for iv in ("1min", "5min", "4hour", "daily"):
            paso = V.SEGUNDOS[iv]
            await ohlcv.upsert(c, [(V._hora(x), BTC, iv, *V.velas(minutos, x, paso)) for x in range(V._seg(ayer), V._seg(HOY), paso)])
        assert (await pasa())[0] == 0

        await c.execute("DELETE FROM ohlcv WHERE interval='4hour' AND ts=$1", V._hora(V._seg(ayer)))
        rc, dicho = await pasa()
        assert rc == 1 and f"{BTC} 4hour {ayer}T00:00Z: la bolsa la tiene y nosotros no" in dicho
        (tmp_path / "bin/prodsql").write_text("#!/bin/sh\nexit 7\n")
        assert (await pasa())[0] == 2


@pytest.mark.parametrize(("parte", "rojo"), [(.0101, True), (.0099, False)])
async def test_k136_el_borde_del_uno_por_ciento(web, tmp_path, parte, rojo):
    ayer = HOY - UN_DIA
    async with esquema() as c, con_check(c, web, tmp_path) as pasa:
        web.velas_1m(ayer)
        await siembra(c, "daily", ayer, HOY)
        await siembra(c, "4hour", ayer, HOY)
        await c.execute("UPDATE ohlcv SET volume = volume * (1 - $1::float8), buy_volume = buy_volume * (1 - $1::float8) WHERE interval = 'daily'", parte)
        rc, dicho = await pasa(K136_DIA=str(ayer))
        assert (rc == 1) == rojo and (f"{BTC} daily {ayer}T00:00Z: volume=" in dicho) == rojo, dicho


def test_la_copia_dice_de_donde_salio(tmp_path):
    lote = "repone-velas-20261224T010203000004Z-5min-2026-08-05"
    assert V.LOTE.fullmatch(lote) and not V.LOTE.fullmatch(lote + "/../x")
    for mal in (["--desde", "2026-08-05", "--hasta", "2026-08-05", "--intervalo", "5min"], ["--deshace", "x"], ["--deshace", lote, "--desde", "2026-08-05"],
                ["--desde", "2026-08-05", "--hasta", "2026-08-06"], ["--desde", "2026-08-05T10", "--hasta", "2026-08-06", "--intervalo", "5min"]):
        with pytest.raises(SystemExit) as e:
            V.main(mal)
        assert e.value.code == 2

"""LR10 · scripts/spot_repone.py: los minutos de contado que perdieron los cortes, desde los ficheros publicos diarios.

Los ficheros son plantados, con los nombres y las columnas de los de verdad; lo del vivo lo escriben el Bucket y las sentencias del
colector. Los minutos reales (300 por moneda y mercado) y los dias publicos se corren aparte: van en la entrega.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import http.server
import json
import os
import random
import signal
import threading
import time
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from repara_diario_siembra import esquema, otra

from app import daily_agg
from app.datos import data_gap, spot_trades_agg
from app.ws_collector import Bucket
from scripts import orderflow_repone as R
from scripts import spot_repone as S

ps = S.ps
UN_DIA = timedelta(days=1)
CALMA = 700                     # el minuto del dia en que bybit no tuvo ni una operacion
CORTE = range(600, 640)         # lo que se perdio en los dos mercados
CIFRAS = ("cvd_spot_usd", "inst_delta_usd", "spot_2v_minutes")


def elige_dia() -> date:
    return datetime.now(UTC).date() - 5 * UN_DIA


def ops_de(venue: str, dia: date, activo: str = "BTC") -> list[tuple[int, float, float, bool]]:
    """(ms, precio, cantidad, compra): de una a tres por minuto, de los tres tamanos."""
    azar, ini = random.Random(f"{venue}{dia}{activo}"), ps._inicio_ms(dia)
    base = {"BTC": 60_000, "ETH": 1_500, "SOL": 60}[activo]
    return [(ini + m * 60_000 + s, base + azar.randrange(1000) / 100, azar.choice((0.001, 0.2, 9.0)) * (1 + azar.random()), azar.random() < .5)
            for m in range(1440) if (venue, m) != ("bybit", CALMA)
            for s in sorted(azar.randrange(60_000) for _ in range(azar.choice((1, 2, 3))))]


def cuantas(venue: str, dia: date, minuto: int) -> int:
    return sum(ms // 60_000 % 1440 == minuto for ms, *_ in ops_de(venue, dia))


def minutos_de(venue: str, dia: date, activo: str = "BTC") -> dict[int, Bucket]:
    hechos: dict[int, Bucket] = {}
    for ms, p, q, compra in ops_de(venue, dia, activo):
        hechos.setdefault(ms // 60_000 * 60, Bucket()).add(p * q, compra, S.WHALE_TRADE_THRESHOLD[activo])
    return hechos


def filas_de(venue: str, ops: list) -> list[str]:
    if venue == "binance":
        return [f"{1000 + i},{p!r},{q!r},1,1,{t * 1000 + 7},{not c},True" for i, (t, p, q, c) in enumerate(ops)]
    return [f"{i},{t},{p!r},{q!r},{'buy' if c else 'sell'},false" for i, (t, p, q, c) in enumerate(ops, 1)]


def nombre_de(venue: str, dia: date, activo: str = "BTC") -> str:
    return ps.ruta(Path(), venue, activo, dia).name


def fichero(venue: str, dia: date, ops: list | None = None, filas: list[str] | None = None, nombre: str | None = None) -> bytes:
    texto = "\n".join(filas or filas_de(venue, ops or ops_de(venue, dia))) + "\n"
    if venue == "bybit":
        return gzip.compress(("id,timestamp,price,volume,side,rpi\n" + texto).encode())
    crudo = BytesIO()
    with zipfile.ZipFile(crudo, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr((nombre or nombre_de(venue, dia)).replace(".zip", ".csv"), texto)
    return crudo.getvalue()


class Red:
    """Lo que publican las dos bolsas, por nombre de fichero. Apunta cada peticion."""

    def __init__(self, dia: date) -> None:
        self.hay: dict[str, bytes] = {}
        self.pedido: list[str] = []
        for d in (dia - UN_DIA, dia, dia + UN_DIA):
            for v in ps.VENUES:
                self.pon(v, d, fichero(v, d))

    def pon(self, venue: str, dia: date, datos: bytes, sello: bool = True) -> None:
        n = nombre_de(venue, dia)
        self.hay[n] = datos
        if venue == "binance" and sello:
            self.hay[n + ".CHECKSUM"] = f"{hashlib.sha256(datos).hexdigest()}  {n}".encode()

    def baja(self, url: str, sitio) -> str | None:
        n = url.rsplit("/", 1)[1]
        self.pedido.append(n)
        if n not in self.hay:
            return None
        sitio.write(self.hay[n])
        return hashlib.sha256(self.hay[n]).hexdigest()


async def vivo(c, dia: date, minutos=range(1440), cubiertos: int | None = 60, parte: float = 1.0, venues=ps.VENUES) -> None:
    """Esos minutos, escritos con las sentencias del colector. `parte` < 1: solo oyo el principio de cada uno."""
    ini, regs = ps._inicio_ms(dia) // 1000, []
    for v in venues:
        por: dict[int, list] = {}
        for op in ops_de(v, dia):
            por.setdefault(op[0] // 60_000 * 60, []).append(op)
        for m in minutos:
            ops = por.get(ini + m * 60, [])
            b = Bucket()
            for _, p, q, compra in ops[:max(1, int(len(ops) * parte))]:
                b.add(p * q, compra, S.WHALE_TRADE_THRESHOLD["BTC"])
            if ops:
                regs.append((S._hora(ini + m * 60), "BTC", v, 1, "1min", *(getattr(b, x) for x in ps.IMPORTES), b.trade_count, cubiertos))
    await spot_trades_agg.escribe_minuto(c, regs, [("BTC", S._hora(ini + m * 60)) for m in minutos])


async def quita(c, dia: date, minutos, exchanges=("binance", "bybit", "combined")) -> None:
    ini = ps._inicio_ms(dia) // 1000
    await c.execute("DELETE FROM spot_trades_agg WHERE exchange = ANY($1) AND ts = ANY($2)", list(exchanges),
                    [S._hora(ini + m * 60) for m in minutos])


async def todo(c) -> dict[str, list[str]]:
    """Las tres tablas, byte a byte."""
    return {t: [r[0] for r in await c.fetch(f"SELECT row_to_json(x)::text FROM {t} x ORDER BY 1")]
            for t in ("spot_trades_agg", "daily_session_agg", "data_gap")}


async def sesion(c, dia: date) -> tuple:
    return tuple(await c.fetchrow(f"SELECT {', '.join(CIFRAS)} FROM daily_session_agg WHERE session_date=$1", dia))


async def calcula(c, *dias: date) -> None:
    for d in dias:
        assert await daily_agg.compute_session(c, S.SIMBOLO["BTC"], "BTC", d)


class Banco:
    def __init__(self, c, dia: date, red: Red, carpeta: Path) -> None:
        self.c, self.dia, self.red, self.carpeta, self.log = c, dia, red, carpeta, []

    async def repone(self, escribe: bool = True, dias: int = 1, c=None, retencion: int = 365) -> int:
        self.log = []
        return await S.repone(c or self.c, self.red, self.dia, self.dia + dias * UN_DIA, escribe=escribe, retencion=retencion,
                              copias=self.carpeta, log=self.log.append)

    async def deshace(self, lote: Path | None = None, escribe: bool = True):
        return await S.deshace(self.c, lote or self.lotes()[-1], escribe=escribe, retencion=365)

    def lotes(self) -> list[Path]:
        return sorted(self.carpeta.glob("*.json.gz"))


@pytest.fixture(autouse=True)
def a_mano(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "SIMBOLO", {"BTC": S.SIMBOLO["BTC"]})
    monkeypatch.setattr(R, "CARPETA_BAJADAS", tmp_path)
    monkeypatch.setattr(R, "RESERVA", 0)


@asynccontextmanager
async def banco(tmp_path: Path, dias=(-1, 0, 1), cubiertos: int | None = 60):
    """Tres dias que el vivo oyo enteros, con sus sesiones calculadas."""
    dia, carpeta = elige_dia(), tmp_path / "lotes"
    carpeta.mkdir()
    async with esquema() as c:
        async with c.transaction():
            for d in dias:
                await vivo(c, dia + d * UN_DIA, cubiertos=cubiertos)
        yield Banco(c, dia, Red(dia), carpeta)


# ------------------------------------------------------------------------------------------------- repone y deshace
def test_lo_repuesto_es_lo_que_habria_escrito_el_vivo_y_se_deshace_byte_a_byte(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            entera, cifras = await todo(b.c), await sesion(b.c, b.dia)
            assert None not in cifras and cifras[2] == 1440 - 1                                     # el minuto en calma no cuenta
            await b.c.execute("DELETE FROM daily_session_agg")
            await quita(b.c, b.dia, CORTE)
            await quita(b.c, b.dia, range(300, 420))                                                # la sesion baja del 95 %
            await quita(b.c, b.dia, [50], ("bybit", "combined"))
            await quita(b.c, b.dia, [60], ("combined",))
            corto = next(m for m in range(70, 300) if min(cuantas(v, b.dia, m) for v in ps.VENUES) > 1)
            await quita(b.c, b.dia, [corto, 1439])
            await vivo(b.c, b.dia, [corto], cubiertos=23, parte=0.4)                                # el que contiene el corte
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            assert (await sesion(b.c, b.dia))[:2] == (None, None)
            antes = await todo(b.c)

            assert await b.repone(escribe=False) == 0 and await todo(b.c) == antes and not b.lotes()
            ensayo = b.log
            assert await b.repone() == 0
            assert ensayo[0].startswith(f"{b.dia} faltaban={40 * 2 + 120 * 2 + 1 + 2} cortos=2 minutos=164 ") and ensayo[0].endswith("ensayo")
            assert b.log[0].startswith(ensayo[0].removesuffix("ensayo"))
            hecha = await todo(b.c)
            assert hecha["spot_trades_agg"] == entera["spot_trades_agg"]
            assert await sesion(b.c, b.dia) == cifras

            marcas = await b.c.fetch("SELECT *, recovery_metadata->'repone' AS r FROM data_gap ORDER BY exchange, start_ts")
            assert {(m["feed"], m["market"], m["symbol"], m["status"]) for m in marcas} == {("spot_trades", "spot", "BTC", "recovered")}
            de_corte = [m for m in marcas if m["exchange"] == "bybit" and m["start_ts"] == S._hora(ps._inicio_ms(b.dia) // 1000 + 36_000)]
            r, n = json.loads(de_corte[0]["r"]), nombre_de("bybit", b.dia)
            assert r == {"lote": b.lotes()[0].name.removesuffix(".json.gz"), "fuente": "https://public.bybit.com/spot/", "minutos": 40,
                         "fichero": n, "sha256": hashlib.sha256(b.red.hay[n]).hexdigest()}
            assert de_corte[0]["end_ts"] - de_corte[0]["start_ts"] == timedelta(minutes=40)

            assert await b.repone() == 0 and "filas=0" in b.log[0] and "minutos=0" in b.log[0]      # repetida: nada
            assert await todo(b.c) == hecha and len(b.lotes()) == 1
            dia, minutos, filas = await b.deshace(escribe=False)
            assert (dia, await todo(b.c)) == (b.dia, hecha)
            assert (await b.deshace()) == (dia, minutos, filas) and minutos == 40 + 120 + 4
            assert await todo(b.c) == antes
            assert await b.deshace() == (b.dia, 0, 0)
    asyncio.run(corre())


def test_un_minuto_entero_no_se_toca_y_a_uno_de_59_segundos_si(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            minuto = next(m for m in range(200, 400) if cuantas("binance", b.dia, m) == 3)
            for cubiertos, cambia in ((60, False), (59, True)):
                await quita(b.c, b.dia, [minuto])
                await vivo(b.c, b.dia, [minuto], cubiertos=cubiertos, parte=0.4)
                antes = await todo(b.c)
                assert await b.repone() == 0
                assert (await todo(b.c) != antes) is cambia
            # corto de segundos, con todas sus operaciones: no se puede probar corto
            await quita(b.c, b.dia, [minuto])
            await vivo(b.c, b.dia, [minuto], cubiertos=59)
            antes = await todo(b.c)
            assert await b.repone() == 0 and await todo(b.c) == antes
            # y con algo que el fichero no trae, no se sabe quien tiene razon
            await b.c.execute("UPDATE spot_trades_agg SET buy_vol_usd = buy_vol_usd + 1, trade_count = 1 WHERE ts=$1 AND exchange='binance'",
                              S._hora(ps._inicio_ms(b.dia) // 1000 + minuto * 60))
            antes = await todo(b.c)
            assert await b.repone() == 2 and await todo(b.c) == antes
            assert b.log[1] == f"{b.dia} sin reponer BTC binance 1: el vivo tiene operaciones que el fichero no trae"
    asyncio.run(corre())


def test_el_dueno_de_la_tabla_no_pisa_un_minuto_entero_lo_pida_quien_lo_pida(tmp_path):
    async def corre():
        async with banco(tmp_path, dias=(0,)) as b:
            ts, antes = S._hora(ps._inicio_ms(b.dia) // 1000), await todo(b.c)
            await spot_trades_agg.repone(b.c, [(ts, "BTC", "binance", *[9e9] * 4, *[0.0] * 4, 999)], [("BTC", ts)])
            assert await todo(b.c) == antes
    asyncio.run(corre())


@pytest.mark.parametrize(("minuto", "escribe"), [(595, False), (594, True), (644, False), (645, True)])
def test_los_cinco_enteros_de_cada_lado_tienen_que_cuadrar(tmp_path, minuto, escribe):
    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, CORTE)
            await b.c.execute("UPDATE spot_trades_agg SET trade_count = trade_count + 1 WHERE exchange='bybit' AND ts=$1",
                              S._hora(ps._inicio_ms(b.dia) // 1000 + minuto * 60))
            assert await b.repone() == (0 if escribe else 2)
            hay = await b.c.fetch("SELECT exchange, count(*) AS n FROM spot_trades_agg WHERE ts >= $1 AND ts < $2 GROUP BY 1",
                                  *(S._hora(ps._inicio_ms(b.dia) // 1000 + m * 60) for m in (600, 640)))
            assert dict(map(tuple, hay)) == ({"binance": 40, "bybit": 40, "combined": 40} if escribe else {"binance": 40})
    asyncio.run(corre())


async def _acorta(b, venue: str, minuto: int) -> None:
    """Ese minuto sigue diciendo 60 y ha perdido su ultima operacion, como el ultimo antes de un corte."""
    await quita(b.c, b.dia, [minuto], (venue,))
    await vivo(b.c, b.dia, [minuto], parte=0.7, venues=(venue,))
    assert 0 < await b.c.fetchval("SELECT trade_count FROM spot_trades_agg WHERE exchange=$1 AND ts=$2", venue,
                                  _hora_de(b.dia, minuto)) < cuantas(venue, b.dia, minuto)


def _hora_de(dia: date, minuto: int) -> datetime:
    return S._hora(ps._inicio_ms(dia) // 1000 + minuto * 60)


def _con_varias(venue: str, dia: date, minutos) -> int:
    """El primero de esos minutos con mas de una operacion: al que se le puede quitar una."""
    return next(m for m in minutos if cuantas(venue, dia, m) > 1)


@pytest.mark.parametrize("paso", [-1, 1])
def test_un_vecino_que_el_fichero_prueba_corto_se_salta_y_no_se_toca(tmp_path, paso):
    async def corre():
        async with banco(tmp_path) as b:
            corto = _con_varias("bybit", b.dia, range(400, 600))
            await quita(b.c, b.dia, range(corto + 1, corto + 41) if paso < 0 else range(corto - 40, corto))
            await _acorta(b, "bybit", corto)
            suya = "SELECT row_to_json(s)::text FROM spot_trades_agg s WHERE exchange='bybit' AND ts=$1"
            antes = await b.c.fetchval(suya, _hora_de(b.dia, corto))
            assert await b.repone() == 0 and "faltaban=80 cortos=0 minutos=40 " in b.log[0]
            assert await b.c.fetchval(suya, _hora_de(b.dia, corto)) == antes                         # dice 60: sigue como estaba
            await b.deshace()
            # en su lugar cuenta el sexto: si ese tiene algo de mas, no se escribe
            await b.c.execute("UPDATE spot_trades_agg SET trade_count = trade_count + 1 WHERE exchange='bybit' AND ts=$1",
                              _hora_de(b.dia, corto + 5 * paso))
            assert await b.repone() == 2 and b.log[1] == f"{b.dia} sin reponer BTC bybit 40: un minuto entero de al lado no cuadra"
    asyncio.run(corre())


@pytest.mark.parametrize("de_mas", ["trade_count = trade_count + 9",
                                    # 1e7: mas que todo un minuto de ops_de; con 1e6 cabia en la operacion que falta (dia 2026-12-28)
                                    *(f"{lado}_vol_usd = {lado}_vol_usd + 1e7, {talla}_{lado}_usd = {talla}_{lado}_usd + 1e7"
                                      for lado in ("buy", "sell") for talla in ("inst", "mid", "retail"))])
def test_un_vecino_con_algo_que_el_fichero_no_trae_no_se_salta_aunque_le_falte_otra_cosa(tmp_path, de_mas):
    async def corre():
        async with banco(tmp_path) as b:
            corto = _con_varias("bybit", b.dia, range(400, 600))
            await quita(b.c, b.dia, range(corto + 1, corto + 41))
            await _acorta(b, "bybit", corto)
            await b.c.execute(f"UPDATE spot_trades_agg SET {de_mas} WHERE exchange='bybit' AND ts=$1",  # noqa: S608 -- los de arriba
                              _hora_de(b.dia, corto))
            assert await b.repone() == 2 and b.log[1] == f"{b.dia} sin reponer BTC bybit 40: un minuto entero de al lado no cuadra"
    asyncio.run(corre())


@pytest.mark.parametrize(("quedan", "sale"), [(5, True), (4, False)])
def test_saltado_el_corto_siguen_haciendo_falta_cinco_a_ese_lado(tmp_path, monkeypatch, quedan, sale):
    monkeypatch.setattr(S, "VENTANA", timedelta(0))                 # sin salir del dia: a la izquierda hay lo que se deje aqui

    async def corre():
        async with banco(tmp_path, dias=(0,)) as b:
            corto = _con_varias("bybit", b.dia, range(400, 600))
            await quita(b.c, b.dia, [*range(corto - quedan), *range(corto + 1, corto + 41)], ("bybit", "combined"))
            await _acorta(b, "bybit", corto)
            assert await b.repone() == 2                            # el principio del dia no tiene a nadie a su izquierda
            sin = corto - quedan + (0 if sale else 40)
            assert b.log[1:] == [f"{b.dia} sin reponer BTC bybit {sin}: no hay {S.CERCA} minutos enteros a cada lado"]
            hay = "SELECT count(*) FROM spot_trades_agg WHERE exchange='bybit' AND ts > $1 AND ts <= $2"
            assert await b.c.fetchval(hay, _hora_de(b.dia, corto), _hora_de(b.dia, corto + 40)) == (40 if sale else 0)
    asyncio.run(corre())


def test_en_el_borde_del_dia_el_contraste_sale_del_de_al_lado_y_lo_repuesto_no_vale(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, range(0, 30))
            await quita(b.c, b.dia - UN_DIA, range(1400, 1440))
            entero = b.red.hay.pop(nombre_de("bybit", b.dia - UN_DIA))
            assert await b.repone() == 2                                                            # ese fichero no esta: solo binance
            assert "sin reponer BTC bybit 30: contraste: " in b.log[1] and "sin publicar" in b.log[1]
            b.red.hay[nombre_de("bybit", b.dia - UN_DIA)] = entero
            assert await b.repone() == 0
            # el dia de antes: sus vecinos por la derecha son repuestos y se saltan hasta el minuto 30 de este
            b.dia -= UN_DIA
            await b.c.execute("UPDATE spot_trades_agg SET trade_count = trade_count + 1 WHERE exchange='binance' AND ts=$1",
                              S._hora(ps._inicio_ms(b.dia + UN_DIA) // 1000 + 34 * 60))
            assert await b.repone() == 2 and b.log[1] == f"{b.dia} sin reponer BTC binance 40: un minuto entero de al lado no cuadra"
    asyncio.run(corre())


def test_las_filas_de_antes_de_la_marca_sirven_si_el_fichero_las_confirma(tmp_path):
    async def corre():
        async with banco(tmp_path, cubiertos=None) as b:
            entera = await todo(b.c)
            await quita(b.c, b.dia, range(600, 603))
            assert await b.repone() == 0
            filas = [json.loads(x) for x in (await todo(b.c))["spot_trades_agg"]]
            assert {f["covered_seconds"] for f in filas if f["exchange"] != "combined"} == {None, 60} and len(filas) == len(entera["spot_trades_agg"])
            assert sum(f["covered_seconds"] == 60 for f in filas) == 9
    asyncio.run(corre())


def test_lo_que_la_tabla_ya_no_guarda_no_se_escribe():
    dia, vacio = elige_dia(), {}
    ficheros = S.Ficheros(Red(dia))
    ini = ps._inicio_ms(dia) // 1000
    todas = {("BTC", v): {t: S.Fila(b, 60) for d in (dia, dia + UN_DIA) for t, b in minutos_de(v, d).items() if t != ini + 6000}
             for v in ps.VENUES}
    plan = S.planea(dia, todas, vacio, ficheros, S._hora(ini + 6001))
    assert not plan.pone and not plan.sin
    plan = S.planea(dia, todas, vacio, ficheros, S._hora(ini + 6000))
    assert {k: list(x) for k, x in plan.pone.items()} == {("BTC", "binance"): [ini + 6000], ("BTC", "bybit"): [ini + 6000]}


@pytest.mark.parametrize(("mayor", "menor"), [(4.1e7, 0.44), (1.4e7, 0.044), (2.3e7, 0.14), (7.5e6, 0.014), (8.6e6, 0.056), (2.8e6, 0.0056)])
def test_la_operacion_mas_pequena_no_cabe_en_el_redondeo_del_minuto_mas_cargado(mayor, menor):
    """Por moneda y mercado, medido en los ficheros publicos: el mayor importe de un minuto y la operacion mas pequena, en USD."""
    def cubo(importe: float, n: int = 9) -> Bucket:
        return Bucket(buy_vol_usd=importe, retail_buy_usd=importe, trade_count=n)

    assert mayor * ps.REDONDEO < menor / 100
    assert S.juzga(cubo(mayor * (1 + 4e-15)), cubo(mayor)) == "igual"
    for vivo_, fichero_ in ((cubo(mayor + menor), cubo(mayor)), (cubo(mayor + menor, 8), cubo(mayor)), (cubo(mayor), cubo(mayor + menor))):
        assert S.juzga(vivo_, fichero_) == "el vivo tiene operaciones que el fichero no trae"
    assert S.juzga(cubo(mayor, 8), cubo(mayor + menor)) == "corto"


# ------------------------------------------------------------------------------------------------- ficheros que no valen
def _malos(dia: date) -> dict[str, tuple[str, bytes | None, bool]]:
    ops = {v: ops_de(v, dia) for v in ps.VENUES}
    filas = {v: filas_de(v, ops[v]) for v in ps.VENUES}
    bueno = {v: fichero(v, dia) for v in ps.VENUES}
    nombre = nombre_de("binance", dia)
    ajeno = {v: fichero(v, dia, ops_de(v, dia, "ETH")) for v in ps.VENUES}
    otro_dia = {v: fichero(v, dia, ops_de(v, dia - UN_DIA)) for v in ps.VENUES}
    return {
        "binance sin publicar": ("binance", None, True),
        "bybit sin publicar": ("bybit", None, True),
        "binance cortado": ("binance", bueno["binance"][:-5000], False),
        "binance cortado con su huella": ("binance", bueno["binance"][:-5000], True),
        "bybit cortado": ("bybit", bueno["bybit"][:-5000], True),
        "bybit recortado y vuelto a comprimir": ("bybit", fichero("bybit", dia, filas=filas["bybit"][:-9]), True),
        "binance cambiado": ("binance", fichero("binance", dia, ops=[(t, p + 1, q, c) for t, p, q, c in ops["binance"]]), False),
        "binance de otro dia": ("binance", otro_dia["binance"], True),
        "bybit de otro dia": ("bybit", otro_dia["bybit"], True),
        "binance de otra moneda": ("binance", ajeno["binance"], True),
        "bybit de otra moneda": ("bybit", ajeno["bybit"], True),
        "binance con el csv de otra": ("binance", fichero("binance", dia, nombre=nombre.replace("BTC", "ETH")), True),
        "binance sin una operacion": ("binance", fichero("binance", dia, filas=[*filas["binance"][:900], *filas["binance"][901:]]), True),
        "bybit con una repetida": ("bybit", fichero("bybit", dia, filas=[*filas["bybit"][:900], *filas["bybit"][899:]]), True),
        "bybit vacio": ("bybit", b"", True),
        "bybit sin operaciones": ("bybit", gzip.compress(b"id,timestamp,price,volume,side,rpi\n"), True),
    }


@pytest.mark.parametrize("cual", list(_malos(date(2026, 12, 10))))
def test_de_un_fichero_que_no_vale_no_sale_ni_una_fila(tmp_path, cual):
    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, CORTE)
            venue, datos, sello = _malos(b.dia)[cual]
            if datos is None:
                del b.red.hay[nombre_de(venue, b.dia)]
            else:
                b.red.pon(venue, b.dia, datos, sello)
            assert await b.repone() == 2
            assert any(x.startswith(f"{b.dia} sin reponer BTC {venue} ") for x in b.log)
            assert not await b.c.fetchval("SELECT count(*) FROM spot_trades_agg WHERE ts >= $1 AND ts < $2 AND exchange <> $3",
                                          *(S._hora(ps._inicio_ms(b.dia) // 1000 + m * 60) for m in (600, 640)),
                                          "binance" if venue == "bybit" else "bybit")
            if cual in ("binance cambiado", "binance cortado"):                                     # lo dice su huella, no el contraste
                assert "su sha256 no es el del CHECKSUM" in b.log[1]
            pedido = [n for n in b.red.pedido if n == nombre_de(venue, b.dia)]
            assert len(pedido) <= 1                                                                 # cada uno, una vez
    asyncio.run(corre())


def test_leer_segun_llega_da_lo_mismo_que_el_lector_de_publico_spot(tmp_path):
    dia = date(2026, 12, 10)
    for venue in ps.VENUES:
        filas, f = filas_de(venue, ops_de(venue, dia)), ps.ruta(tmp_path, venue, "BTC", dia)
        for vueltas in (filas, [*filas[:50], filas[51], filas[50], *filas[52:]]):                  # la segunda, desordenada
            datos = fichero(venue, dia, filas=vueltas)
            f.write_bytes(datos)
            f.with_name(f.name + ".CHECKSUM").write_text(f"{hashlib.sha256(datos).hexdigest()}  {f.name}")
            assert S._minutos(tmp_path, venue, "BTC", dia) == minutos_de(venue, dia)


# ------------------------------------------------------------------------------------------------- a la vez y a medias
def test_el_vivo_escribe_a_la_vez_y_no_se_dobla_ni_se_pierde(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            entera = await todo(b.c)
            await quita(b.c, b.dia, [*CORTE, 800, 801, 802])
            colector = await otra(b.c)
            trae, veces = S.Ficheros._trae, []

            def con_vivo(yo, *a):                                   # el vivo escribe entre que se mira y se escribe
                veces.append(a)
                return trae(yo, *a)

            async def escribe_el_vivo():
                for m, venues in ((800, ps.VENUES), (801, ("binance",)), (802, ps.VENUES)):
                    async with colector.transaction():              # abierta un rato: la reposicion espera o vuelve a mirar
                        await vivo(colector, b.dia, [m], venues=venues)
                        await asyncio.sleep(0.4)

            try:
                S.Ficheros._trae = con_vivo
                salidas = await asyncio.gather(b.repone(), escribe_el_vivo())
            finally:
                S.Ficheros._trae = trae
                await colector.close()
            assert salidas[0] == 0 and veces
            await b.repone()
            assert (await todo(b.c))["spot_trades_agg"] == entera["spot_trades_agg"]
    asyncio.run(corre())


def test_si_la_tabla_cambia_tras_mirarla_se_vuelve_a_mirar_y_si_esta_ocupada_se_dice(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "CERROJO_S", 1)
    monkeypatch.setattr(S, "VUELTAS", 2)

    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, CORTE)
            colector, mira, veces = await otra(b.c), S._mira, []

            async def mira_y_cambia(conn, dia):
                r = await mira(conn, dia)
                if not veces:
                    await vivo(colector, b.dia, [600])              # con su cobertura entera: lo del vivo manda
                veces.append(dia)
                return r

            monkeypatch.setattr(S, "_mira", mira_y_cambia)
            assert await b.repone() == 0 and len(veces) == 2 and "faltaban=78" in b.log[0]
            await b.deshace()
            antes = await todo(b.c)
            t = colector.transaction()
            await t.start()
            await vivo(colector, b.dia + UN_DIA, [5])
            assert await b.repone() == 2 and b.log[0] == f"{b.dia} sin escribir: la tabla esta ocupada"
            await t.rollback()
            await colector.close()
            assert await todo(b.c) == antes
    asyncio.run(corre())


@pytest.mark.filterwarnings("ignore:.*fork.*:DeprecationWarning")
def test_muerto_en_veinte_momentos_esta_entero_o_no_esta_y_se_deshace(tmp_path):
    """kill -9 al proceso en la operacion k: cada sentencia y cada paso del disco cuentan."""
    async def corre():
        async with banco(tmp_path) as b:
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            await quita(b.c, b.dia, CORTE)
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            antes = await todo(b.c)
            donde = await b.c.fetchval("SELECT current_schema()")

            def hijo(k: int) -> int:
                """La salida del proceso; k = 0: sin morir, y deja escrito cuantas operaciones hubo."""
                pid = os.fork()
                if pid:
                    return os.waitpid(pid, 0)[1]
                n = 0

                def cuenta(f):
                    def g(*a, **kw):
                        nonlocal n
                        n += 1
                        if n == k:
                            os.kill(os.getpid(), signal.SIGKILL)
                        return f(*a, **kw)
                    return g

                async def suya():
                    import asyncpg
                    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
                    await c.execute(f'SET search_path TO "{donde}", public; SET TIME ZONE \'UTC\'')
                    for m in ("execute", "executemany", "fetch", "fetchrow", "fetchval"):
                        setattr(asyncpg.Connection, m, cuenta(getattr(asyncpg.Connection, m)))
                    for m in ("write", "fsync", "replace"):
                        setattr(os, m, cuenta(getattr(os, m)))
                    await b.repone(c=c)

                sale = 9
                try:
                    asyncio.run(suya())
                    (tmp_path / "cuantas").write_text(str(n))
                    sale = 0
                finally:
                    os._exit(sale)

            assert await asyncio.to_thread(hijo, 0) == 0
            total, hecha = int((tmp_path / "cuantas").read_text()), await todo(b.c)
            assert hecha != antes and total >= 20
            await b.deshace()
            assert await todo(b.c) == antes
            vistos = set()
            for k in sorted({1 + i * (total - 1) // 19 for i in range(20)}):
                for f in b.carpeta.iterdir():
                    f.unlink()
                assert await asyncio.to_thread(hijo, k) == signal.SIGKILL
                for _ in range(100):                                # el servidor tarda un poco en soltar lo del muerto
                    if not await b.c.fetchval("SELECT count(*) FROM pg_locks WHERE relation = 'spot_trades_agg'::regclass AND granted"):
                        break
                    await asyncio.sleep(0.05)
                ahora = await todo(b.c)
                entero = ahora["spot_trades_agg"] == hecha["spot_trades_agg"]
                assert entero or ahora == antes, k
                vistos.add(entero)
                for lote in b.lotes():
                    if R._sha256(lote).exists():
                        await b.deshace(lote)
                assert await todo(b.c) == antes, k
            assert False in vistos
    asyncio.run(corre())


# ------------------------------------------------------------------------------------------------- huecos y lotes seguidos
def test_un_hueco_declarado_se_cierra_solo_cuando_estan_todos_sus_minutos(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            ini = ps._inicio_ms(b.dia) // 1000
            await quita(b.c, b.dia, CORTE)
            ids = []
            for a, z in ((600 * 60 + 13, 639 * 60 + 1), (CALMA * 60 - 7, CALMA * 60 + 67), (-90, 20)):
                ids.append(await data_gap.registra(b.c, "spot_trades", "event_stream", "bybit", "spot", "BTC", "event", S._hora(ini + a),
                                                   S._hora(ini + z), None, "collector_outage", "relevo", "ws_collector.relevo"))
            await quita(b.c, b.dia - UN_DIA, [1438])
            antes = await todo(b.c)
            assert await b.repone() == 0
            estado = {r["id"]: r["status"] for r in await b.c.fetch("SELECT id, status FROM data_gap WHERE id = ANY($1)", ids)}
            assert estado == dict(zip(ids, ("recovered", "recovered", "unresolved"), strict=True))
            await b.deshace()
            assert await todo(b.c) == antes
    asyncio.run(corre())


def test_dos_dias_seguidos_comparten_sesion_y_se_deshacen_del_ultimo_al_primero(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            manana = b.dia + UN_DIA
            await quita(b.c, b.dia, range(1200, 1300))
            await quita(b.c, manana, range(100, 200))
            await calcula(b.c, manana)
            antes = await todo(b.c)
            b.red = Red(manana)
            b.red.hay |= Red(b.dia).hay
            assert await b.repone(dias=2) == 0 and len(b.lotes()) == 2
            hecha, (uno, dos) = await todo(b.c), b.lotes()
            assert (await sesion(b.c, manana))[2] >= 1438
            with pytest.raises(R.NoDeshace, match="posterior"):
                await b.deshace(uno)
            assert await todo(b.c) == hecha
            await b.deshace(dos)
            await b.deshace(uno)
            assert await todo(b.c) == antes
            # una fila que ya no es la del lote: no se toca ninguna
            await b.repone()
            await b.c.execute("UPDATE spot_trades_agg SET trade_count = trade_count + 1 WHERE exchange='bybit' AND ts=$1",
                              S._hora(ps._inicio_ms(b.dia) // 1000 + 1250 * 60))
            cambiada = await todo(b.c)
            with pytest.raises(R.NoDeshace, match="ya no son"):
                await b.deshace()
            assert await todo(b.c) == cambiada
            lote = b.lotes()[-1]
            lote.write_bytes(lote.read_bytes()[:-1])
            with pytest.raises(R.NoDeshace, match="sha256"):
                await b.deshace()
    asyncio.run(corre())


def test_sin_donde_guardar_la_copia_no_se_escribe(tmp_path, monkeypatch):
    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, CORTE)
            antes = await todo(b.c)

            def lleno(*_):
                raise OSError(28, "No space left on device")
            monkeypatch.setattr(R, "_a_disco", lleno)
            with pytest.raises(R.SinCopia):
                await b.repone()
            assert await todo(b.c) == antes
    asyncio.run(corre())


def test_de_la_sesion_solo_cambian_las_cifras_de_contado(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            await quita(b.c, b.dia, range(300, 420))
            await calcula(b.c, b.dia)
            await b.c.execute("""INSERT INTO futures_trades_agg(symbol,ts,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,
                                   large_buy_usd,large_sell_usd,trade_count,covered_seconds)
                                 VALUES ($1,$2,'combined',2,'1min',1,1,0,0,2,60)""", S.SIMBOLO["BTC"],
                              S._hora(ps._inicio_ms(b.dia) // 1000))                                # hoy la cuenta de futuros saldria otra
            fila = "SELECT to_jsonb(d) - ARRAY['cvd_spot_usd','inst_delta_usd','spot_2v_minutes','inst_2v_minutes','updated_at'] FROM daily_session_agg d"
            antes = await b.c.fetchval(fila)
            assert (await sesion(b.c, b.dia))[0] is None
            assert await b.repone() == 0
            assert await b.c.fetchval(fila) == antes and None not in await sesion(b.c, b.dia)
            await b.c.execute("UPDATE daily_session_agg SET session_coverage_version = NULL")        # anterior a la cuenta: no se rehace
            assert await daily_agg.rehace_spot_de_sesion(b.c, S.SIMBOLO["BTC"], b.dia) is False
    asyncio.run(corre())


# ------------------------------------------------------------------------------------------------- la red
@pytest.fixture
def servidor():
    """Un servidor propio que contesta los codigos de `dice`, uno por peticion, y apunta a que hora llego cada una."""
    class Oye(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            s.horas.append(time.monotonic())
            codigo = s.dice.pop(0) if s.dice else 200
            self.send_response(codigo)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Oye)
    s.dice, s.horas = [], []
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


@pytest.mark.parametrize(("dice", "peticiones", "sigue"), [
    ([403], 1, False), ([418], 1, False), ([429], 1, False), ([404], 1, True), ([500, 503], 3, True), ([500, 500, 500], 3, True)])
def test_al_primer_freno_no_se_pide_mas_y_lo_demas_se_insiste_poco(servidor, tmp_path, dice, peticiones, sigue):
    url, red = f"http://127.0.0.1:{servidor.server_port}/x", S.Despacio()
    servidor.dice = list(dice)
    if dice == [500, 503]:
        assert red.baja(url, BytesIO()) == hashlib.sha256(b"ok").hexdigest()
    elif dice == [404]:
        assert red.baja(url, BytesIO()) is None
    else:
        with pytest.raises(R.Pendiente):
            red.baja(url, BytesIO())
    assert len(servidor.horas) == peticiones
    if sigue:
        assert red.baja(url, BytesIO()) and len(servidor.horas) == peticiones + 1
    else:
        with pytest.raises(R.Pendiente, match="30 minutos"):
            red.baja(url, BytesIO())
        assert len(servidor.horas) == peticiones


def test_entre_dos_peticiones_al_mismo_servidor_pasa_su_pausa(servidor, monkeypatch):
    assert S.PAUSA_S == {"data.binance.vision": 2.0, "public.bybit.com": 5.0}
    monkeypatch.setitem(S.PAUSA_S, f"127.0.0.1:{servidor.server_port}", 0.4)
    red = S.Despacio()
    for _ in range(3):
        red.baja(f"http://127.0.0.1:{servidor.server_port}/x", BytesIO())
    assert all(b - a >= 0.39 for a, b in zip(servidor.horas, servidor.horas[1:], strict=False))


@pytest.mark.parametrize("args", [
    [], ["--desde", "2026-12-20"], ["--desde", "2026-12-20", "--hasta", "2026-12-20"], ["--desde", "2026-12-20T00", "--hasta", "2026-12-21"],
    ["--deshace", "../x"], ["--deshace", "repone-spot-20261223T061500123456Z-2026-12-20", "--desde", "2026-12-20"]])
def test_argumentos_que_no_valen(args):
    with pytest.raises(SystemExit) as e:
        S.main(args)
    assert e.value.code == 2

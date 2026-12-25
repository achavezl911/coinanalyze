"""CAP-7 · el minuto en que se para un colector de operaciones no se queda sin fila, y el que se le corta en un despliegue acaba entero.
Con Postgres de verdad. Lo del final, con los tres procesos de verdad y unas bolsas falsas (cap7_banco.py)."""

from __future__ import annotations

import asyncio
import os
import random
import re
import socket
import subprocess
import time
from datetime import UTC, datetime, timedelta

import asyncpg
import cap7_banco
import pytest
from base_l61 import base_propia  # noqa: F401

from app import scalp_collector as sc
from app import ws_collector as ws
from app.datos import spot_trades_agg
from app.escucha import Escucha

M = 1_798_100_040 // 60 * 60  # un minuto en punto
TS = datetime.fromtimestamp(M, UTC)
MODULOS = {"spot": (ws, "STORE", "BTC", "spot_trades_agg"), "futuros": (sc, "TRADE_STORE", "BTCUSDT_PERP.A", "futures_trades_agg")}
los_dos = pytest.mark.parametrize("que", list(MODULOS))


@pytest.fixture
async def pool(base_propia, monkeypatch):  # noqa: F811
    p = await asyncpg.create_pool(base_propia, min_size=1, max_size=2, server_settings={"timezone": "UTC"})
    await p.execute("TRUNCATE spot_trades_agg, futures_trades_agg")
    yield p
    await p.close()


class Colector:
    """Un proceso: arranco en `nace` y lee estas (venue, segundo del minuto M, usd, compra). `para` lo apaga en ese segundo."""

    def __init__(self, que: str, monkeypatch, nace: float = -600.0) -> None:
        self.modulo, self.almacen, self.symbol, self.tabla = MODULOS[que]
        self.patch, self.nace = monkeypatch, M + nace
        self.mem = type(getattr(self.modulo, self.almacen))()
        self.oido = {v: Escucha(v) for v in ("binance", "bybit")}
        for e in self.oido.values():
            e.corte()  # como cada consumidor antes de su primera conexion

    def _entra(self, segundo: float) -> None:
        self.patch.setattr(time, "time", lambda: M + segundo)
        for nombre, valor in ((self.almacen, self.mem), ("ESCUCHA", self.oido), ("PROCESO_INICIADO", self.nace)):
            self.patch.setattr(self.modulo, nombre, valor)

    async def lee(self, *ops: tuple[str, float, float, bool]) -> Colector:
        for venue, segundo, usd, compra in ops:
            self._entra(segundo + 0.05)
            await self.mem.add(self.symbol, venue, round((M + segundo) * 1000), 100.0, usd / 100.0, compra)
            self.oido[venue].oye(self.symbol, round((M + segundo) * 1000))
        return self

    async def para(self, pool, segundo: float, tarda: float = 0.5) -> int:
        """SIGTERM en `segundo`; el vaciado llega `tarda` despues."""
        self._entra(segundo)
        for e in self.oido.values():
            e.corte()  # lo que hace cada consumidor al cancelarlo
        self._entra(segundo + tarda)
        vacia = ws.drain_closed_minutes if self.modulo is ws else sc.drenar_minutos
        return await vacia(pool, None, fin=M + segundo)

    async def vuelca(self, pool) -> None:
        """Lo suyo del minuto, a su hora: 185 s despues."""
        self._entra(190.0)
        fotos = await self.mem.minute_snapshot()
        if self.modulo is ws:
            await ws._write_minute(pool, None, fotos)
        else:
            async with pool.acquire() as conn, conn.transaction():
                await sc._write_trade_rows(conn, "futures_trades_agg", fotos, realtime=False)
                await sc._write_combined_minute(conn, fotos, await sc.TRADE_STORE.callados("minute", fotos))
            await self.mem.ack_minute(fotos)

    async def filas(self, pool, minuto: int = 0) -> dict[str, tuple]:
        """venue -> (segundos, operaciones, compra, venta)."""
        return {r[0]: tuple(r)[1:] for r in await pool.fetch(
            f"SELECT exchange, covered_seconds, trade_count, buy_vol_usd, sell_vol_usd FROM {self.tabla} WHERE ts = $1",
            TS + timedelta(minutes=minuto))}


def cada_segundo(desde: int, hasta: int, usd: float = 100.0) -> list[tuple]:
    return [(v, s + 0.2, usd, bool(s % 2)) for s in range(desde, hasta) for v in ("binance", "bybit")]


# ------------------------------------------------------------------------------------------- decision 1: el minuto en curso
@los_dos
async def test_el_minuto_en_curso_se_guarda_con_los_segundos_que_se_oyeron(pool, monkeypatch, que):
    """Lo de las 20:03Z del 2026-12-24: 53 s oidos, y el proceso que siguio arranco ya en el minuto siguiente."""
    c = await Colector(que, monkeypatch).lee(*cada_segundo(-61, 53))
    assert await c.para(pool, 53.4) == 6  # tres minutos, dos bolsas
    assert (await c.filas(pool, -1))["combined"] == (60, 120, 6_000.0, 6_000.0)
    f = await c.filas(pool)
    assert f["binance"] == f["bybit"] == (52, 53, 2_600.0, 2_700.0)  # hasta la ultima oida, siempre por debajo
    assert f["combined"] == (52, 106, 5_200.0, 5_400.0)
    assert not c.mem.minute


@los_dos
@pytest.mark.parametrize("segundo,tarda,dice", [(0.4, 0.1, 0), (59.9, 0.05, 59), (59.9, 3.0, 59), (0.0, 0.5, None), (1.5, 0.5, 1), (60.0, 0.0, 60)])
async def test_los_bordes_de_la_parada(pool, monkeypatch, que, segundo, tarda, dice):
    ops = [o for o in cada_segundo(-61, 60) if o[1] < segundo]
    if segundo > 59:
        ops += [(v, 59.85, 100.0, True) for v in ("binance", "bybit")]
    if segundo == 60.0:  # la primera del minuto siguiente cierra este: se oyo entero
        ops += [(v, 60.0, 100.0, True) for v in ("binance", "bybit")]
    c = await Colector(que, monkeypatch).lee(*ops)
    if segundo == 1.5:
        await c.lee(("binance", 1.45, 100.0, True), ("bybit", 1.45, 100.0, True))
    await c.para(pool, segundo, tarda)
    f = await c.filas(pool)
    assert (f["combined"][0] if f else None) == dice
    assert (await c.filas(pool, -1))["combined"][0] in (59, 60)  # el de antes no depende de esto


@los_dos
async def test_si_una_bolsa_no_opero_en_lo_oido_no_se_inventa_el_total(pool, monkeypatch, que):
    c = await Colector(que, monkeypatch).lee(*[o for o in cada_segundo(-61, 40) if o[0] == "binance" or o[1] < 0])
    await c.para(pool, 40.0)
    assert set(await c.filas(pool)) == {"binance"}


@los_dos
@pytest.mark.parametrize("primero", ["el que se va", "el que llega"])
@pytest.mark.parametrize("viejo,nuevo", [(53, 57), (10, 16), (29, 36), (5, 58)])
async def test_queda_entera_la_fila_del_que_oyo_mas_segundos(pool, monkeypatch, que, viejo, nuevo, primero):
    """El que se va movio 50 veces mas por segundo: antes su fila ganaba aunque hubiera oido 9 s de 60. Y no se suman ni se mezclan."""
    a = await Colector(que, monkeypatch).lee(*cada_segundo(-61, viejo, 5_000.0))
    b = await Colector(que, monkeypatch, nace=nuevo - 0.5).lee(*cada_segundo(nuevo, 65))
    solo_a, solo_b = [(viejo - 1, viejo)], [(59 - nuevo, 60 - nuevo)]
    if primero == "el que se va":
        await a.para(pool, viejo - 0.3)
        await b.vuelca(pool)
    else:
        await b.vuelca(pool)
        await a.para(pool, viejo - 0.3)
    f = await a.filas(pool)
    gana = solo_a if viejo - 1 >= 60 - nuevo else solo_b
    assert [(f[v][0], f[v][1]) for v in ("binance", "bybit")] == gana * 2, f
    assert f["combined"] == (f["binance"][0], *(2 * x for x in f["binance"][1:]))


@los_dos
async def test_las_rezagadas_de_ese_minuto_en_el_proceso_nuevo_no_lo_pisan(pool, monkeypatch, que):
    a = await Colector(que, monkeypatch).lee(*cada_segundo(-61, 53))
    await a.para(pool, 53.4)
    antes = await a.filas(pool)
    b = Colector(que, monkeypatch, nace=61.0)
    await b.lee(("binance", 58.0, 9e6, True), ("bybit", 58.0, 9e6, False), *cada_segundo(61, 65))  # mas dinero que todo el minuto
    await b.vuelca(pool)
    assert await a.filas(pool) == antes


# ------------------------------------------------------------------------------------------- lo que no cambia
def _de_antes(sql: str) -> str:
    """La misma sentencia con el WHERE de antes de CAP-7: los cuatro a la vez."""
    viejo, n = re.subn(r"AND \(\S+?\.covered_seconds < EXCLUDED\.covered_seconds\s+OR \((.*)\)\)\s*$", r"AND \1", sql, flags=re.S)
    assert n == 1, sql
    return viejo


async def test_sin_reinicios_las_filas_son_las_mismas(pool):
    """Un proceso escribe cada minuto una vez, con todo lo suyo; puede repetirlo si no supo que la base lo confirmo, con lo mismo o con
    mas, y otro que arranco despues puede traer un trozo que no escucho. 4.000 escrituras asi, con la regla de antes y con la de ahora."""
    azar = random.Random(7)
    async with pool.acquire() as conn:
        out = []
        for sql in (spot_trades_agg.MINUTO_SQL, _de_antes(spot_trades_agg.MINUTO_SQL)):
            azar.seed(7)
            await conn.execute("TRUNCATE spot_trades_agg")
            filas = []
            for i in range(2_000):
                s = azar.choice((60, 60, 60, 59, 41, 0, None))
                compra, venta = azar.uniform(0, 1e6), azar.uniform(0, 1e6)
                v = [x * parte for parte in (1, 0.5, 0.3, 0.2) for x in (compra, venta)]
                n = azar.randrange(1, 5_000)
                k = (TS + timedelta(minutes=i), "BTC", azar.choice(("binance", "bybit")), 1, "1min")
                filas.append((*k, *v, n, s))
                x = azar.random()
                if x < 0.4:
                    filas.append((*k, *v, n, s))
                elif x < 0.7:
                    filas.append((*k, *(a * 1.01 for a in v), n + 3, s))
                else:
                    por = azar.uniform(0, 3)
                    filas.append((*k, *(a * por for a in v), azar.randrange(1, 9_000), 0 if s else s))
            await conn.executemany(sql, filas)
            out.append(await conn.fetch("SELECT * FROM spot_trades_agg ORDER BY ts, exchange"))
    assert len(out[0]) == 2_000 and out[0] == out[1]


def test_las_dos_tablas_con_la_misma_regla(monkeypatch):
    """Lo que decide que fila queda es lo mismo en contado y en futuros."""
    vistas = []

    class Conn:
        async def executemany(self, sql, _filas):
            vistas.append(sql)

    asyncio.run(sc._write_trade_rows(Conn(), "futures_trades_agg", [], realtime=False))
    donde = [re.sub(r"\s+", " ", s[s.rindex("WHERE"):]).strip().replace(t, "T") for s, t in (
        (vistas[0], "futures_trades_agg"), (spot_trades_agg.MINUTO_SQL, "spot_trades_agg"))]
    assert donde[0] == donde[1]


# ------------------------------------------------------------------------------------------- decision 2: la pregunta del desplegador
MERCADOS = ("binance_spot", "bybit_spot", "binance_usdm", "bybit_linear")


@pytest.mark.parametrize("cambia,desde,rc", [
    ("", 0, 0),
    ("", -59, 0),  # empezo antes de ese minuto: es el primero que ha oido entero
    ("", 1, 1),  # arranco un segundo dentro: ese no lo oyo entero, aunque la fila lo diga
    ("UPDATE orderflow_cobertura SET segundos=59 WHERE venue='bybit_spot' AND symbol='SOL'", 0, 1),
    ("DELETE FROM orderflow_cobertura WHERE venue='binance_usdm' AND symbol='ETH'", 0, 1),
    ("DELETE FROM orderflow_cobertura", 0, 1),
    ("UPDATE orderflow_cobertura SET venue='okx_swap' WHERE venue='bybit_linear'", 0, 1),
    ("UPDATE orderflow_cobertura SET ts=ts + interval '1 minute' WHERE symbol='BTC'", 0, 1),  # doce filas, y ningun minuto con las doce
])
async def test_la_pregunta_del_desplegador_contra_la_tabla_de_verdad(pool, base_propia, cambia, desde, rc):  # noqa: F811
    texto = (cap7_banco.RAIZ / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    sql = re.search(r'^CAPTURAS_SQL=".*?"$', texto, flags=re.M | re.S).group()
    funcion = re.search(r"^orderflow_entero\(\)\{.*?^\}$", texto, flags=re.M | re.S).group()
    await pool.execute("TRUNCATE orderflow_cobertura")
    await pool.executemany("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones) VALUES ($1, $2, $3, 60, 5)",
                           [(TS, v, s) for v in MERCADOS for s in ("BTC", "ETH", "SOL")])
    if cambia:
        await pool.execute(cambia)
    r = await asyncio.to_thread(subprocess.run, [
        "bash", "-c", f'set -Eeuo pipefail\nload_env(){{ :; }}\n{sql}\n{funcion}\nif orderflow_entero {M + desde}; then exit 0; else exit 1; fi'],
        env={**os.environ, "PG_HOST": re.search(r"host=([^&]+)", base_propia).group(1), "PG_USER": await pool.fetchval("SELECT current_user"),
             "PG_DB": await pool.fetchval("SELECT current_database()")}, capture_output=True, text=True, check=False)
    assert (r.returncode, r.stderr) == (rc, "")


# ------------------------------------------------------------------------------------------- decisiones 2 y 3: con los procesos de verdad
async def _despliega(base: str, tmp_path, segundo: float, orden: str):  # noqa: F811
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    conn, otra = [await asyncpg.connect(base, server_settings={"timezone": "UTC"}) for _ in range(2)]
    await conn.execute("TRUNCATE spot_trades_agg, spot_trades_realtime, futures_trades_agg, futures_trades_realtime, orderflow_cobertura, "
                       "orderflow_celda, orderflow_cinta, data_gap")
    b = cap7_banco.Banco(cap7_banco.RAIZ, base, conn, puerto, segundo, tmp_path)
    try:
        await b.prepara()
        mira = cap7_banco.Banco.__new__(cap7_banco.Banco)
        mira.__dict__.update(b.__dict__, conn=otra)
        fotos = asyncio.create_task(mira.fotografia())
        await b.reloj.hasta(b.t0)
        oye = await getattr(b, "como_antes" if orden == "a-la-vez" else "en_dos_pasos")()
        acaba = b.reloj()
        await b.reloj.hasta(acaba + 300)
        fotos.cancel()
        return b, oye, acaba, await b.minutos(int(acaba - b.m0) // 60 + 2)
    finally:
        b.cierra()
        await conn.close()
        await otra.close()


SEGUNDOS = (0, 15, 30, 45, 55) if os.environ.get("CAP7_TODOS") else (45,)  # el 45 es el del 2026-12-24


@pytest.mark.parametrize("segundo", SEGUNDOS)
async def test_un_despliegue_en_dos_pasos_no_le_cuesta_ni_un_minuto_a_ws_ni_a_scalp(base_propia, tmp_path, segundo):  # noqa: F811
    b, oye, acaba, minutos = await _despliega(base_propia, tmp_path, segundo, "en-dos-pasos")
    dice = {k: f and f[0] for k, f in minutos.items()}
    assert oye and acaba - b.t0 < 240, (b.reinicios, dice)
    assert {k: s for k, s in dice.items() if k[0] != "orderflow" and s != 60} == {}, (b.reinicios, dice)
    assert not b.mienten(minutos)
    # orderflow paga el suyo: nadie se lo rehace
    assert None not in dice.values() and {s for k, s in dice.items() if k[0] == "orderflow" and k[2] > (acaba - b.m0) // 60 - 1} == {60}
    for mercado in ("spot", "futuros"):
        fuera = await cap7_banco.ventanas_sin_dato(b.fotos, mercado, "BTC", b.t0, (900, 1080, 1800, 3600))
        assert max(fuera.values()) <= 330, (mercado, fuera)


if os.environ.get("CAP7_TODOS"):  # un minuto por caso
    @pytest.mark.parametrize("segundo", SEGUNDOS)
    async def test_los_tres_a_la_vez_dejan_cortos_y_ninguno_sin_fila(base_propia, tmp_path, segundo):  # noqa: F811
        """Un reinicio a mano o de systemd de los tres (decision 4)."""
        b, _, _, minutos = await _despliega(base_propia, tmp_path, segundo, "a-la-vez")
        assert None not in minutos.values(), (b.reinicios, minutos)
        assert not b.mienten(minutos)

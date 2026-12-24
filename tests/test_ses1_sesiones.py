"""SES-1 · scripts/sesiones_repone.py: daily_session_agg en una sola definicion, contra un Postgres de verdad y ficheros plantados."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import signal
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import asyncpg
import pytest
import ses1_mercado as m
from banco_checks import esquema
from ses1_mercado import BTC, ETH, SOL, UN_DIA

from app import daily_agg
from app.metrics import SESION_COMPARABLE_SQL, ULTIMA_SESION_DIA_UTC, session_bounds
from scripts import sesiones_repone as T

RAIZ = Path(__file__).resolve().parents[1]
ULTIMA, PRIMERA = ULTIMA_SESION_DIA_UTC, ULTIMA_SESION_DIA_UTC + UN_DIA
D1, D2, D3 = date(2026, 3, 3), date(2026, 3, 4), date(2026, 7, 28)
OTONO, PRIMAVERA = date(2025, 11, 2), date(2026, 3, 8)          # 25 y 23 horas en Nueva York


class Banco:
    def __init__(self, c, dsn: str, tmp: Path) -> None:
        self.c, self.dsn, self.copias, self.red, self.dicho = c, dsn, tmp / "copias", m.Red(), []
        self.copias.mkdir()

    async def corre(self, desde: date, hasta: date, *, escribe: bool, conn=None, revisa: int = 13) -> int:
        self.dicho = []
        rc = await T.repone(conn or self.c, self.red, desde, hasta, escribe_=escribe, revisa=revisa, copias=self.copias,
                            log=self.dicho.append)
        print(*self.dicho, sep="\n")
        return rc

    @property
    def lotes(self) -> list[Path]:
        return sorted(self.copias.glob("*.json.gz"))

    def total(self) -> int:
        return int(self.dicho[-1].split("=")[1])


@pytest.fixture(autouse=True)
def bajadas(monkeypatch, tmp_path):
    (tmp_path / "bajadas").mkdir()
    monkeypatch.setattr(T.R, "CARPETA_BAJADAS", tmp_path / "bajadas")
    yield
    assert not list((tmp_path / "bajadas").iterdir())            # la corrida no deja ficheros


@asynccontextmanager
async def banco(tmp_path: Path, *mas: str):
    async with esquema("daily_session_agg", *mas) as (c, dsn):
        yield Banco(c, dsn, tmp_path)


async def fila(c, symbol: str, sesion: date) -> dict:
    return dict(await c.fetchrow("SELECT * FROM daily_session_agg WHERE symbol=$1 AND session_date=$2", symbol, sesion))


# ------------------------------------------------------------------------------------------- la cuenta es la de compute_session


@pytest.mark.parametrize("sesion", [D1, ULTIMA, OTONO, PRIMAVERA], ids=["cualquiera", "la_ultima_utc", "25_horas", "23_horas"])
def test_lo_rehecho_es_lo_que_escribe_compute_session_con_las_mismas_velas(tmp_path, sesion):
    async def caso():
        async with banco(tmp_path, *m.FUENTES) as b:
            await m.en_ohlcv(b.c, BTC, *session_bounds(sesion))
            await m.compute(b.c, BTC, sesion)
            suya = await fila(b.c, BTC, sesion)
            await b.c.execute("DELETE FROM daily_session_agg")
            await m.vieja(b.c, BTC, sesion)
            assert await b.corre(sesion, sesion + UN_DIA, escribe=True) == 0
            nuestra = await fila(b.c, BTC, sesion)
            minutos = {OTONO: 1500, PRIMAVERA: 1380}.get(sesion, 1440)
            assert nuestra["futures_ohlcv_minutes"] == nuestra["session_expected_minutes"] == minutos
            assert nuestra["oi_5m_samples"] == minutos // 5
            distintas = {"created_at", "updated_at", "session_coverage_version", "tx_count"}
            for campo in set(suya) - distintas:
                assert nuestra[campo] == (pytest.approx(suya[campo], rel=1e-12) if isinstance(suya[campo], float) else suya[campo]), campo
            assert (nuestra["session_coverage_version"], nuestra["tx_count"], nuestra["fr_avg"], nuestra["cvd_spot_usd"]) == (1, None, None, None)
    asyncio.run(caso())


# ------------------------------------------------------------------------------------------- (a) (b) (c) y nada mas


async def siembra(c) -> None:
    """De cada mal una, y a su lado una buena de la misma clase."""
    await m.vieja(c, BTC, D1)                                             # (a) y (b), y la ventana
    await m.vieja(c, ETH, ULTIMA)
    await m.nueva(c, BTC, PRIMERA)                                        # buena, sin version
    ini, fin = session_bounds(PRIMERA)
    await m.nueva(c, ETH, PRIMERA, **m.cifras(ETH, ini + 50 * m.MIN, fin))        # (c) la ventana empieza tarde
    await m.nueva(c, SOL, D3, price_close=m.cifras(SOL, *session_bounds(D3))["price_close"] * 1.003)     # (c) el cierre
    await m.nueva(c, BTC, D3, 2)                                          # buena, version 2
    corta = m.cifras(SOL, *session_bounds(D3 - UN_DIA))
    await m.nueva(c, SOL, D3 - UN_DIA, 2, futures_ohlcv_minutes=1408, volume_usd=corta["volume_usd"] * 0.985, price_low=corta["price_low"] * 1.01)


def test_cada_mal_se_encuentra_y_se_repara_nada_mas_cambia_y_se_deshace_byte_a_byte(tmp_path):
    async def caso():
        async with banco(tmp_path) as b:
            await siembra(b.c)
            antes = await m.filas(b.c)
            mira = "SELECT count(*), max(xmin::text) FROM daily_session_agg"
            sello = tuple(await b.c.fetchrow(mira))
            assert await b.corre(D1, D3 + UN_DIA, escribe=False) == 0
            assert (tuple(await b.c.fetchrow(mira)), b.lotes, b.total()) == (sello, [], 5)      # el ensayo no escribe
            ensayo = [x for x in b.dicho if " rehace " in x or " corrige " in x]
            assert await b.corre(D1, D3 + UN_DIA, escribe=True) == 0
            assert [x for x in b.dicho if " rehace " in x or " corrige " in x] == ensayo and b.total() == 5
            despues = await m.filas(b.c)
            assert {c for c in antes if antes[c] != despues[c]} == {(BTC, D1), (ETH, ULTIMA), (ETH, PRIMERA), (SOL, D3), (SOL, D3 - UN_DIA)}

            v = json.loads(despues[BTC, D1])
            ini, fin = session_bounds(D1)
            assert v["price_open"] == m.precio(BTC, int(ini.timestamp()) // 60)
            assert v["oi_open"] == pytest.approx(m.barras(BTC, ini, fin)[0][1], rel=1e-12)
            assert v["oi_chg_usd"] == v["oi_close"] - v["oi_open"] and v["session_coverage_version"] == 1
            assert all(v[c] is None for c in T.A_NULL)

            def cambia(clave):
                a, d = json.loads(antes[clave]), json.loads(despues[clave])
                return {c for c in a if a[c] != d[c]} - {"updated_at", *T.GENERADAS}

            assert cambia((ETH, PRIMERA)) <= {*T.FUTUROS, "tx_count"} and "price_open" in cambia((ETH, PRIMERA))
            assert cambia((SOL, D3)) == {"price_close", "tx_count"}
            assert cambia((SOL, D3 - UN_DIA)) == {"price_low", "volume_usd", "futures_ohlcv_minutes", "tx_count"}
            assert json.loads(despues[SOL, D3 - UN_DIA])["session_coverage_version"] == 2
            assert json.loads(despues[SOL, D3 - UN_DIA])["futures_ohlcv_minutes"] == 1440

            assert await b.corre(D1, D3 + UN_DIA, escribe=False) == 0 and b.total() == 0         # y otra vez: nada
            assert [x.name[-18:-8] for x in b.lotes] == ["2026-03-03", "2026-06-01", "2026-07-01"]          # un lote por mes
            for lote in b.lotes:
                assert await T.deshace(b.c, lote, escribe=False) > 0
            assert await m.filas(b.c) == despues
            assert sum([await T.deshace(b.c, x, escribe=True) for x in b.lotes]) == 5
            assert await m.filas(b.c) == antes
            assert await T.deshace(b.c, b.lotes[0], escribe=True) == 0
    asyncio.run(caso())


@pytest.mark.parametrize(("campo", "factor", "cambia"), [
    ("price_open", 1.00049, False), ("price_open", 1.00051, True), ("price_high", 0.99949, True), ("price_low", 1.00049, False),
    ("volume_usd", 0.9901, False), ("volume_usd", 0.9899, True), ("oi_open", 1.0049, False), ("oi_close", 1.0051, True)])
def test_borde_de_lo_que_cuadra(tmp_path, campo, factor, cambia):
    async def caso():
        async with banco(tmp_path) as b:
            ini, fin = session_bounds(D3)
            oi = m.barras(BTC, ini, fin)
            buena = (m.cifras(BTC, ini, fin) | {"oi_open": oi[0][1], "oi_close": oi[-1][4]})[campo]
            await m.nueva(b.c, BTC, D3, **{campo: buena * factor})
            assert await b.corre(D3, D3 + UN_DIA, escribe=True) == 0
            assert b.total() == int(cambia)
            assert (await fila(b.c, BTC, D3))[campo] == (pytest.approx(buena, rel=1e-12) if cambia else buena * factor)
            assert (await fila(b.c, BTC, D3))["cvd_spot_usd"] is not None
    asyncio.run(caso())


def test_de_una_con_version_ni_el_interes_abierto_ni_el_funding_se_miran(tmp_path):
    async def caso():
        async with banco(tmp_path) as b:
            for version, dia in ((1, D3), (2, D3 + UN_DIA)):
                await m.nueva(b.c, BTC, dia, version, oi_open=1.0, fr_avg=-0.5)
            await m.vieja(b.c, ETH, D1, session_coverage_version=1, session_expected_minutes=1440, session_expected_5m_samples=288,
                          futures_ohlcv_minutes=0, spot_2v_minutes=0, cvd_fut_2v_minutes=0, oi_5m_samples=0, funding_5m_samples=0,
                          **m.cifras(ETH, *session_bounds(D1)))
            antes = await m.filas(b.c)
            assert await b.corre(D1, D3 + 2 * UN_DIA, escribe=True) == 0 and b.total() == 0
            assert await m.filas(b.c) == antes and not [n for n in b.red.pedido if "metrics" in n]
    asyncio.run(caso())


# ------------------------------------------------------------------------------------------- lo publicado


def _cortado(datos: bytes) -> bytes:
    return datos[:len(datos) // 2]


@pytest.mark.parametrize(("que", "cual"), [("1m", "un_minuto_menos"), *(  # una foto menos no invalida: el borde de la cobertura, abajo
    (q, c) for q in ("1m", "metrics") for c in ("cortado", "huella", "404", "de_otro_dia", "no_es_zip"))])
def test_de_un_fichero_que_no_vale_no_sale_nada_y_las_demas_sesiones_si(tmp_path, cual, que):
    async def caso():
        async with banco(tmp_path) as b:
            await m.vieja(b.c, BTC, D1)
            await m.vieja(b.c, ETH, D1)
            antes = await m.filas(b.c)
            n = f"BTCUSDT-{que}-{D1}.zip"
            hace = m.fichero_velas if que == "1m" else m.fichero_fotos
            bueno = hace(BTC, D1, n)
            if cual == "cortado":
                b.red.otros[n] = _cortado(bueno)
            elif cual == "huella":
                b.red.otros[n + ".CHECKSUM"] = b"0" * 64 + f"  {n}\n".encode()
            elif cual == "404":
                b.red.otros[n] = 404
            elif cual == "un_minuto_menos":
                b.red.otros[n] = hace(BTC, D1, n, [i for i in range(1440) if i != 700])
            elif cual == "de_otro_dia":
                b.red.otros[n] = hace(BTC, D2, n)
            else:
                b.red.otros[n] = b"<html>"
            assert await b.corre(D1, D2, escribe=True) == 2
            despues = await m.filas(b.c)
            assert despues[BTC, D1] == antes[BTC, D1] and despues[ETH, D1] != antes[ETH, D1]
            assert any(x.startswith(f"{D1} BTC sin mirar: ") and n in x for x in b.dicho) and "sin_mirar=1" in " ".join(b.dicho)
    asyncio.run(caso())


@pytest.mark.parametrize("codigo", [403, 429])
def test_al_primer_freno_se_para_y_lo_ya_mirado_queda_escrito(tmp_path, codigo):
    async def caso():
        async with banco(tmp_path) as b:
            for dia in (D1, D2, D1 + 40 * UN_DIA):
                await m.vieja(b.c, BTC, dia)
            b.red.otros[f"BTCUSDT-1m-{D2}.zip.CHECKSUM"] = codigo
            assert await b.corre(D1, D1 + 41 * UN_DIA, escribe=True) == 2
            assert b.red.pedido[-1] == f"BTCUSDT-1m-{D2}.zip.CHECKSUM"
            versiones = [json.loads(f)["session_coverage_version"] for f in (await m.filas(b.c)).values()]
            assert versiones == [1, None, 1]                              # abril se escribe antes que marzo
    asyncio.run(caso())


def test_cortada_a_medias_lo_rehecho_queda_pegado_a_lo_nuevo_y_la_misma_orden_acaba(tmp_path, monkeypatch):
    """Del mes mas nuevo al mas viejo: cortada en cualquiera, las sesiones comparables siguen siendo una serie sin meses en medio."""
    async def caso():
        async with banco(tmp_path) as b:
            dias = [ULTIMA - k * UN_DIA for k in (0, 40, 80, 120)]
            for dia in dias:
                await m.vieja(b.c, BTC, dia)
            de_verdad, veces = T.escribe, []

            async def corta(*a):
                veces.append(1)
                if len(veces) == 3:
                    raise ConnectionError("se cayo")
                await de_verdad(*a)

            with monkeypatch.context() as mp:
                mp.setattr(T, "escribe", corta)
                with pytest.raises(ConnectionError):
                    await b.corre(dias[-1], PRIMERA, escribe=True)
            hechas = [f["session_date"] for f in await b.c.fetch(f"SELECT session_date FROM daily_session_agg WHERE {SESION_COMPARABLE_SQL} ORDER BY 1 DESC")]
            assert hechas == dias[:2]
            assert await b.corre(dias[-1], PRIMERA, escribe=True) == 0 and b.total() == 2
            assert await b.corre(dias[-1], PRIMERA, escribe=False) == 0 and b.total() == 0
    asyncio.run(caso())


@pytest.mark.parametrize(("faltan", "muestras", "hay"), [(14, 274, True), (15, 273, False)])
def test_borde_de_la_cobertura_del_interes_abierto(tmp_path, faltan, muestras, hay):
    """288 barras: con 274 sale (95 %) y con 273 no. `faltan` fotos seguidas dejan una barra mas sin hacer que ellas, salvo la del borde."""
    async def caso():
        async with banco(tmp_path) as b:
            await m.vieja(b.c, BTC, D1)
            ini, fin = session_bounds(D1)
            corte = int((ini - m.medianoche(D1 - UN_DIA)).total_seconds()) // 60
            n = f"BTCUSDT-metrics-{D1 - UN_DIA}.zip"
            b.red.otros[n] = m.fichero_fotos(BTC, D1 - UN_DIA, n, [i for i in range(0, 1440, 5) if not corte <= i < corte + faltan * 5])
            assert await b.corre(D1, D2, escribe=True) == 0
            f = await fila(b.c, BTC, D1)
            assert f["oi_5m_samples"] == muestras
            if hay:                                                       # la primera barra que hay, como el array_agg de SESSION_QUERY
                assert f["oi_open"] == pytest.approx(m.barras(BTC, ini, fin)[faltan][1], rel=1e-12)
            else:
                assert [f[c] for c in T.OI] == [None] * 4 and f"{D1} BTC sin interes abierto: 273 barras de 288" in b.dicho
            assert f["price_open"] is not None and f["session_coverage_version"] == 1
    asyncio.run(caso())


# ------------------------------------------------------------------------------------------- la pasada diaria y las otras herramientas


def test_la_pasada_diaria_no_trae_de_vuelta_la_cifra_vieja(tmp_path):
    async def caso():
        async with banco(tmp_path, *m.FUENTES) as b:
            await m.vieja(b.c, BTC, D1)
            await m.nueva(b.c, BTC, D3, 2, futures_ohlcv_minutes=1408, price_open=1.0)
            await b.corre(D1, D3 + UN_DIA, escribe=True)
            hechas = await m.filas(b.c)
            for dia in (D1, D3):                                          # lo que guardamos: menos minutos, y cortos
                ini, fin = session_bounds(dia)
                await m.en_ohlcv(b.c, BTC, ini + timedelta(minutes=30), fin, parte=0.9)
                await m.compute(b.c, BTC, dia)
            otra = await m.filas(b.c)
            for clave in hechas:
                a, d = json.loads(hechas[clave]), json.loads(otra[clave])
                assert all(d[c] == a[c] for c in T.FUTUROS), clave
                assert all(d[c] == pytest.approx(a[c], rel=1e-9) for c in ("oi_open", "oi_close")), clave
                assert d["fr_avg"] == a["fr_avg"]
    asyncio.run(caso())


@pytest.mark.parametrize(("detras", "mira"), [(12, False), (13, True)])
def test_lo_que_la_pasada_diaria_aun_rehace_no_se_toca_y_se_dice(tmp_path, detras, mira):
    """backfill mira latest, latest-1 ... latest-(N-1): con 13, la de 12 dias detras todavia es suya."""
    async def caso():
        async with banco(tmp_path) as b:
            dia = daily_agg.latest_closed_session_date() - detras * UN_DIA
            await m.nueva(b.c, BTC, dia, 2, price_open=1.0)
            assert await b.corre(dia, dia + UN_DIA, escribe=True) == (0 if mira else 2)
            assert ((await fila(b.c, BTC, dia))["price_open"] != 1.0) is mira
            assert any("la pasada diaria aun puede rehacerla" in x for x in b.dicho) is not mira
            assert bool(b.red.pedido) is mira
    asyncio.run(caso())


@pytest.mark.parametrize("primero", ["velas", "sesiones"])
def test_da_lo_mismo_antes_o_despues_de_reparar_las_velas(tmp_path, primero):
    async def caso():
        async with banco(tmp_path, *m.FUENTES) as b:
            await m.nueva(b.c, BTC, D3, 2, futures_ohlcv_minutes=1408, volume_usd=1.0)
            await m.en_ohlcv(b.c, BTC, *session_bounds(D3), parte=0.9)
            repara = "UPDATE ohlcv SET volume = volume / 0.9, buy_volume = buy_volume / 0.9"
            if primero == "velas":
                await b.c.execute(repara)
            assert await b.corre(D3, D3 + UN_DIA, escribe=True) == 0
            if primero == "sesiones":
                await b.c.execute(repara)
            f = await fila(b.c, BTC, D3)
            assert {c: f[c] for c in T.FUTUROS} == {c: pytest.approx(v, rel=1e-12) for c, v in m.cifras(BTC, *session_bounds(D3)).items()}
    asyncio.run(caso())


# ------------------------------------------------------------------------------------------- dos a la vez, cortes y copias


def test_dos_a_la_vez_dejan_lo_que_deja_una(tmp_path):
    async def caso():
        async with banco(tmp_path) as b:
            await siembra(b.c)
            otra = await asyncpg.connect(b.dsn, server_settings={"timezone": "UTC"})
            try:
                rcs = await asyncio.gather(b.corre(D1, D3 + UN_DIA, escribe=True), b.corre(D1, D3 + UN_DIA, escribe=True, conn=otra))
            finally:
                await otra.close()
            assert rcs == [0, 0]
            assert sum(len(T.S._lee_lote(x)["filas"]) for x in b.lotes) == 5           # cada fila, en un solo lote
            assert await b.corre(D1, D3 + UN_DIA, escribe=False) == 0 and b.total() == 0
    asyncio.run(caso())


def test_si_la_fila_cambia_tras_mirarla_se_vuelve_a_mirar_y_si_esta_ocupada_se_dice(tmp_path, monkeypatch):
    async def caso():
        async with banco(tmp_path) as b:
            await m.vieja(b.c, BTC, D1)
            otra = await asyncpg.connect(b.dsn, server_settings={"timezone": "UTC"})
            de_verdad, veces = T.escribe, []

            async def espia(*a):
                veces.append(1)
                if len(veces) == 1:
                    await otra.execute("UPDATE daily_session_agg SET cvd_spot_usd = 7")
                await de_verdad(*a)

            async def sin_espera(_s):
                return None

            monkeypatch.setattr(T, "escribe", espia)
            monkeypatch.setattr(T.asyncio, "sleep", sin_espera)
            try:
                assert await b.corre(D1, D2, escribe=True) == 0 and len(veces) == 2
                assert json.loads(T.S._lee_lote(b.lotes[0])["filas"][0][2])["cvd_spot_usd"] == 7      # la copia es de lo que habia
                assert await T.deshace(b.c, b.lotes[0], escribe=True) == 1
                async with otra.transaction():
                    await otra.execute("SELECT 1 FROM daily_session_agg FOR UPDATE")
                    antes = await m.filas(b.c)
                    assert await b.corre(D1, D2, escribe=True) == 2
                    assert await m.filas(b.c) == antes and any("la tabla esta ocupada" in x for x in b.dicho)
            finally:
                await otra.close()
    asyncio.run(caso())


def test_sin_donde_guardar_la_copia_o_con_la_copia_rota_no_se_escribe(tmp_path, monkeypatch):
    async def caso():
        async with banco(tmp_path) as b:
            await m.vieja(b.c, BTC, D1)
            antes = await m.filas(b.c)

            def lleno(*_):
                raise OSError(28, "No space left on device")

            with monkeypatch.context() as mp:
                mp.setattr(T.R, "_a_disco", lleno)
                with pytest.raises(T.R.SinCopia):
                    await b.corre(D1, D2, escribe=True)
            assert await m.filas(b.c) == antes
            assert await b.corre(D1, D2, escribe=True) == 0
            hecha, lote = await m.filas(b.c), b.lotes[0]
            datos = lote.read_bytes()
            lote.write_bytes(datos[:-9])
            with pytest.raises(T.R.NoDeshace):
                await T.deshace(b.c, lote, escribe=True)
            lote.write_bytes(datos)
            await b.c.execute("UPDATE daily_session_agg SET tx_count = 3")           # alguien la toco despues
            with pytest.raises(T.R.NoDeshace, match="ya no son las que dejo"):
                await T.deshace(b.c, lote, escribe=True)
            await b.c.execute("UPDATE daily_session_agg SET tx_count = NULL")
            assert await m.filas(b.c) == hecha and await T.deshace(b.c, lote, escribe=True) == 1
            assert await m.filas(b.c) == antes
    asyncio.run(caso())


MUERE = """
import asyncio, os, signal, sys
sys.path[:0] = [{raiz!r}, {raiz!r} + "/tests"]
import asyncpg, ses1_mercado as m
from datetime import date
from pathlib import Path
from scripts import sesiones_repone as T
T.R.CARPETA_BAJADAS = Path({bajadas!r})
guarda = T.S._guarda
def muere(*a):
    guarda(*a)
    os.kill(os.getpid(), signal.SIGKILL)
T.S._guarda = muere
async def corre():
    c = await asyncpg.connect({dsn!r}, server_settings={{"timezone": "UTC"}})
    await T.repone(c, m.Red(), date(2026, 3, 1), date(2026, 4, 1), escribe_=True, revisa=13, copias=Path({copias!r}))
asyncio.run(corre())
"""


def test_muerta_con_la_copia_hecha_y_sin_confirmar_no_dejo_nada_y_deshacer_ese_lote_no_toca(tmp_path):
    async def caso():
        async with banco(tmp_path) as b:
            await m.vieja(b.c, BTC, D1)
            antes = await m.filas(b.c)
            suya = tmp_path / "suya"
            suya.mkdir()
            guion = MUERE.format(raiz=str(RAIZ), bajadas=str(suya), dsn=b.dsn, copias=str(b.copias))
            r = await asyncio.to_thread(subprocess.run, [sys.executable, "-c", guion], capture_output=True, text=True, timeout=120, check=False,
                                        env=dict(os.environ))
            assert r.returncode == -signal.SIGKILL, r.stderr
            assert await m.filas(b.c) == antes and len(b.lotes) == 1
            assert await T.deshace(b.c, b.lotes[0], escribe=True) == 0
            assert await b.corre(D1, D2, escribe=True) == 0 and b.total() == 1
    asyncio.run(caso())


# ------------------------------------------------------------------------------------------- los ficheros ya bajados


def _baja(tmp_path: Path, red: m.Red, desde: date, hasta: date) -> tuple[int, Path, list[str]]:
    dicho: list[str] = []
    rc = T.baja(red, tmp_path / "pub", desde, hasta, dicho.append)
    print(*dicho, sep="\n")
    return rc, tmp_path / "pub.tar", dicho


def _suma(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest()


def test_con_los_ficheros_bajados_antes_el_ensayo_y_la_escritura_son_los_de_la_red_sin_pedir_nada(tmp_path):
    async def caso():
        async with banco(tmp_path) as b:
            await siembra(b.c)
            antes = await m.filas(b.c)
            assert await b.corre(D1, D3 + UN_DIA, escribe=False) == 0
            con_red = b.dicho
            rc, junto, dicho = _baja(tmp_path, m.Red(), D1, D3 + UN_DIA)
            assert rc == 0 and dicho[-1].endswith(f"no_valen=0 sha256={_suma(junto)}")
            otra = m.Red()                                                # cortada y repetida: lo que ya esta no se vuelve a pedir
            assert _baja(tmp_path, otra, D1, D3 + UN_DIA)[0] == 0 and otra.pedido == []
            b.red = T.Recibidos(junto, _suma(junto))
            assert await b.corre(D1, D3 + UN_DIA, escribe=False) == 0 and b.dicho == con_red
            assert await b.corre(D1, D3 + UN_DIA, escribe=True) == 0 and b.total() == 5
            despues = await m.filas(b.c)
            assert await b.corre(D1, D3 + UN_DIA, escribe=False) == 0 and b.total() == 0
            for lote in b.lotes:
                await T.deshace(b.c, lote, escribe=True)
            assert await m.filas(b.c) == antes
            b.red = m.Red()
            assert await b.corre(D1, D3 + UN_DIA, escribe=True) == 0
            sin_hora = {c: json.loads(f) | {"updated_at": 0} for c, f in (await m.filas(b.c)).items()}
            assert sin_hora == {c: json.loads(f) | {"updated_at": 0} for c, f in despues.items()}
    asyncio.run(caso())


def test_del_fichero_recibido_no_vale_otra_huella_ni_otro_fichero_y_lo_que_falta_no_se_pide(tmp_path):
    _, junto, _ = _baja(tmp_path, m.Red(), D1, D2)
    with pytest.raises(T.R.SinCopia, match="no es el pedido"):
        T.Recibidos(junto, "0" * 64)
    for crudo in (junto.read_bytes()[len(T.CABECERA_FICHEROS):], b"", T.CABECERA_FICHEROS + b"x" * 700):
        otro = tmp_path / "otro.tar"
        otro.write_bytes(crudo)
        with pytest.raises(T.R.SinCopia):
            T.Recibidos(otro, _suma(otro))
    with pytest.raises(T.R.SinCopia, match="no se puede leer"):
        T.Recibidos(tmp_path / "no_esta", "0" * 64)

    async def caso():
        async with banco(tmp_path) as b:
            await m.vieja(b.c, BTC, D1)
            await m.vieja(b.c, BTC, D2 + UN_DIA)
            b.red = T.Recibidos(junto, _suma(junto))
            assert await b.corre(D1, D2 + 2 * UN_DIA, escribe=True) == 2
            assert (await fila(b.c, BTC, D1))["session_coverage_version"] == 1
            assert (await fila(b.c, BTC, D2 + UN_DIA))["session_coverage_version"] is None
            assert any(x.startswith(f"{D2 + UN_DIA} BTC sin mirar: ") and "404" in x for x in b.dicho)
    asyncio.run(caso())


@pytest.mark.parametrize("codigo", [404, 429])
def test_bajar_dice_lo_que_no_vale_y_a_un_freno_se_para(tmp_path, codigo):
    red = m.Red()
    red.otros[f"ETHUSDT-metrics-{D1}.zip"] = codigo
    rc, junto, dicho = _baja(tmp_path, red, D1, D2)
    assert rc == 2 and any(f"ETHUSDT-metrics-{D1}.zip" in x for x in dicho)
    if codigo == 429:
        assert not junto.exists() and red.pedido[-1] == f"ETHUSDT-metrics-{D1}.zip" and "esperar 30 minutos" in dicho[-1]
    else:                                                                 # dos dias UTC, tres monedas, dos ficheros con su huella
        assert "ficheros=22 " in dicho[-1] and "no_valen=1 " in dicho[-1]
        red.otros.clear()
        antes = len(red.pedido)
        assert _baja(tmp_path, red, D1, D2)[0] == 0
        assert red.pedido[antes:] == [f"ETHUSDT-metrics-{D1}.zip.CHECKSUM", f"ETHUSDT-metrics-{D1}.zip"]


# ------------------------------------------------------------------------------------------- el contado de una ventana a medias


@pytest.mark.parametrize(("volumen", "corre_min", "version", "queda"), [
    (None, 60, None, False), (0.949, 60, None, False), (0.951, 60, None, True), (None, 0, None, True), (0.5, 60, 2, True)],
    ids=["no_dice_cuanto", "no_llega_al_95", "pasa_del_95", "abre_y_cierra_a_su_hora", "con_version_lo_dice_su_cuenta"])
def test_el_contado_de_una_ventana_a_medias_no_se_resta_de_unos_futuros_enteros(tmp_path, volumen, corre_min, version, queda):
    async def caso():
        async with banco(tmp_path) as b:
            ini, fin = session_bounds(D3)
            entera = m.cifras(BTC, ini, fin)["volume_usd"]
            corta = m.cifras(BTC, ini + corre_min * m.MIN, fin) | {"volume_usd": volumen and volumen * entera, "price_high": None}
            await m.nueva(b.c, BTC, D3, version, **corta)
            antes = await fila(b.c, BTC, D3)
            assert await b.corre(D3, D3 + UN_DIA, escribe=True) == 0 and b.total() == 1
            f = await fila(b.c, BTC, D3)
            assert f["volume_usd"] == pytest.approx(entera, rel=1e-12) and f["fr_avg"] == antes["fr_avg"]
            if queda:
                assert (f["cvd_spot_usd"], f["inst_delta_usd"]) == (antes["cvd_spot_usd"], antes["inst_delta_usd"])
            else:
                assert (f["cvd_spot_usd"], f["inst_delta_usd"], f["cvd_diff_usd"]) == (None, None, None)
    asyncio.run(caso())


# ------------------------------------------------------------------------------------------- lo fijo


def test_la_frontera_es_una_y_las_columnas_son_todas():
    assert ULTIMA_SESION_DIA_UTC == T.ro.ULTIMA_SESION_UTC and f"DATE '{ULTIMA_SESION_DIA_UTC}'" in SESION_COMPARABLE_SQL
    check = (RAIZ / "harness/checks/K81-el-bloque-oscuro-de-la-sesion.sh").read_text(encoding="utf-8")
    assert check.count(f"date '{ULTIMA_SESION_DIA_UTC}'") == 1


def test_pon_sesion_escribe_todas_las_columnas_que_no_son_la_clave():
    async def caso():
        async with esquema("daily_session_agg") as (c, _):
            await m.nueva(c, BTC, D3, 2, long_liq_usd=1.5, short_liq_usd=2.5, liquidation_coverage_version=1,
                          liquidation_observed_at=session_bounds(D3)[1], liquidation_source_start_at=session_bounds(D3)[0],
                          liquidation_source_cutoff_at=session_bounds(D3)[1])
            entera = (await m.filas(c))[BTC, D3]
            assert None not in json.loads(entera).values()
            await c.execute("DELETE FROM daily_session_agg")
            await m.inserta(c, BTC, D3, created_at=await c.fetchval("SELECT $1::timestamptz", session_bounds(D3)[0]))
            await daily_agg.pon_sesion(c, BTC, D3, entera)
            assert json.loads((await m.filas(c))[BTC, D3]) | {"created_at": 0} == json.loads(entera) | {"created_at": 0}
    asyncio.run(caso())


@pytest.mark.parametrize("args", [
    [], ["--desde", "2026-03-01"], ["--desde", "2026-03-01", "--hasta", "2026-03-01"], ["--deshace", "../x"],
    ["--deshace", "repone-sesiones-20261223T061500123456Z-2026-03-01", "--desde", "2026-03-01"],
    ["--desde", "2026-03-01", "--hasta", "2026-04-01", "--ficheros", "x"], ["--desde", "2026-03-01", "--hasta", "2026-04-01", "--sha256", "0" * 64],
    ["--desde", "2026-03-01", "--hasta", "2026-04-01", "--baja", "x", "--escribe"], ["--baja", "x"],
    ["--deshace", "repone-sesiones-20261223T061500123456Z-2026-03-01", "--sha256", "0" * 64]])
def test_argumentos_que_no_valen(args):
    with pytest.raises(SystemExit) as e:
        T.main(args)
    assert e.value.code == 2

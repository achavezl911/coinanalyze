"""T57-B · lo que la auditoria de T57 dejo por hacer (app/funding_pago.py, app/funding_bolsas.py, app/derivados.py).

(a) la tasa que la bolsa cambia deja rastro y las rutas lo dicen; (b) un pago tardio se vuelve a pedir pronto; (c) el plazo
entero de cada llamada y los frenos compartidos; (d) okx_swap en derivados_vivo_venue_check, en los dos ordenes; (e) la
cuenta de casos en memoria; (f) las respuestas grabadas; (g) el latido `derivados:funding` y la salud de la API."""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
import test_l68_trimestrales as l68
from t57_bolsas import GRABADAS, Bolsas, H, Pool, base_que_se_deshace, planta, serie
from test_t57_funding_pago import Banco

from app import derivados as d
from app import funding_bolsas as fb
from app import funding_pago as fp

BI, BY, OK = fp.VENUES
T0 = datetime(2026, 12, 14, 8, tzinfo=UTC)
S = timedelta(seconds=1)
DIA = timedelta(days=1)


@pytest.fixture
async def conn():
    async with base_que_se_deshace() as c:
        yield c


async def las_tres(conn, symbol: str, ahora: datetime, dias: int = 7) -> dict[str, dict]:
    return {"funding": await fb.funding_bolsas(conn, symbol, ahora), "base": await fb.base_trimestrales(conn, symbol, ahora),
            "carry": await fb.carry_bolsas(conn, symbol, dias, ahora)}


async def cambia(conn, venue: str, activo: str, ts: datetime, de: str, a: str, visto: datetime) -> None:
    await conn.execute(fp.CORRECCION_SQL, venue, activo, ts, Decimal(de), Decimal(a), visto)


# --------------------------------------------------------------------------------------------- (a)
@pytest.fixture
async def banco(conn):
    b = Banco(conn)
    for v in fp.VENUES:
        for a in fp.ACTIVOS:
            b.bolsas.pagos[v, a] = serie(T0, 12)
    return b


async def correcciones(conn) -> list[tuple]:
    return [(f["venue"], f["symbol"], f["ts"], f["tasa_guardada"], f["tasa_nueva"], f["visto"])
            for f in await conn.fetch("SELECT * FROM funding_pago_correccion ORDER BY visto, venue, symbol, ts")]


async def test_a_una_fila_por_cambio_y_no_una_por_pasada(banco):
    guardada = Decimal("0.0001")
    await banco.pasa(T0 + 90 * S)
    assert await correcciones(banco.conn) == []
    esperadas = []
    for k, tasa in enumerate(("0.0005", "0.0005", "0.0007", "0.00010", "0.0001", "0.0005")):
        banco.bolsas.pagos[BY, "ETH"][T0] = tasa
        ahora = T0 + (k + 1) * H
        estado = await banco.pasa(ahora)
        if k not in (1, 4):  # la misma de la pasada anterior no se repite; volver a la guardada tambien es un cambio
            esperadas.append((BY, "ETH", T0, guardada, Decimal(tasa), ahora))
        assert await correcciones(banco.conn) == esperadas, k
        assert estado[0] == ("ok" if Decimal(tasa) == guardada else "degraded")
    assert (await banco.filas(BY, "ETH"))[-1] == (T0, "0.0001", 8)  # la guardada no se toca


async def test_a_solo_anadir_y_lo_que_no_vale_no_entra(conn):
    await cambia(conn, BI, "BTC", T0, "0.0001", "0.0002", T0 + H)
    for sql in ("UPDATE funding_pago_correccion SET tasa_nueva = 0", "DELETE FROM funding_pago_correccion",
                "TRUNCATE funding_pago_correccion"):
        with pytest.raises(asyncpg.PostgresError, match="solo anadir"):
            async with conn.transaction():
                await conn.execute(sql)
    for mala in (("deribit", "BTC", T0, "0", "0.1"), (BI, "DOGE", T0, "0", "0.1"), (BI, "ETH", T0 + S, "0", "0.1"),
                 (BI, "ETH", T0, "1", "0.1"), (BI, "ETH", T0, "0", "-1"), (BI, "ETH", T0, "0", "NaN")):
        with pytest.raises(asyncpg.CheckViolationError):
            async with conn.transaction():
                await cambia(conn, *mala, T0 + H)


async def test_a_las_rutas_lo_dicen_hoy_a_las_72_h_y_a_los_30_dias(banco):
    """La bolsa cambia el pago el mismo dia. La pasada deja de pedirlo a los 3 dias y el latido se calla; las rutas no,
    mientras el pago siga en su ventana, y todas las cifras son las de la tasa guardada."""
    conn = banco.conn
    for v in fp.VENUES:
        banco.bolsas.pagos[v, "BTC"] = serie(T0, 12) | {T0 + k * 8 * H: "0.0001" for k in range(1, 300)}
    await banco.pasa(T0 + 90 * S)
    antes = await las_tres(conn, "BTC", T0 + H)
    assert not any("corregidos" in r for r in antes.values())
    banco.bolsas.pagos[BY, "BTC"][T0] = "0.0005"
    await banco.pasa(T0 + H)
    ventanas = {"funding": ["media_3d_8h_pct", "percentil_90d"], "base": ["funding_anual_pct"],
                "carry": ["cobrado_pct", "media_3d_8h_pct", "casos"]}
    dicho = (" Bybit ha cambiado un pago ya guardado de los que se usan aquí; el de 2026-12-14T08:00:00Z se guardó con"
             " 0,0100 % y ahora dice 0,0500 %: se usa lo guardado.")
    for que, r in (await las_tres(conn, "BTC", T0 + H)).items():
        c = r.pop("corregidos")
        assert c["n"] == 1 and c["fuente"] == "funding_pago_correccion" and c["unidades"].startswith("% de ese pago")
        assert c["pagos"] == [{"venue": BY, "hora": "2026-12-14T08:00:00Z", "guardada_pct": 0.01, "nueva_pct": 0.05,
                               "visto": "2026-12-14T09:00:00Z", "usa": "guardada", "ventanas": ventanas[que]}]
        assert dicho in r["frase"]
        r["frase"] = r["frase"].replace(dicho, "")
        assert json.dumps(r) == json.dumps(antes[que]), que  # las cifras, las de antes
    await banco.pasa(T0 + 2 * DIA)
    for pasado, salen in ((3 * DIA - S, "funding base carry"), (3 * DIA, "funding carry"), (3 * DIA + H, "funding carry"),
                          (30 * DIA, "funding carry"), (90 * DIA - S, "funding carry"), (90 * DIA, "carry")):
        ahora = T0 + pasado
        r = await las_tres(conn, "BTC", ahora)
        assert [q for q in r if "corregidos" in r[q]] == salen.split(), pasado
        if pasado <= 3 * DIA:  # un segundo antes de las 72 h aun entra en la media; a las 72 h justas, ya no
            assert ("media_3d_8h_pct" in r["funding"]["corregidos"]["pagos"][0]["ventanas"]) is (pasado < 3 * DIA)
        if pasado in (3 * DIA + H, 30 * DIA):  # la pasada ya no lo pide y el latido no lo sabe
            assert "corregido" not in (await banco.pasa(ahora + 90 * S))[1]
        if pasado >= 7 * DIA:  # el carry de 7 dias: ya solo entra en la cuenta de casos, y la frase no lo repite
            assert r["carry"]["corregidos"]["pagos"][0]["ventanas"] == ["casos"] and "ha cambiado" not in r["carry"]["frase"]
    r = (await las_tres(conn, "BTC", T0 + 30 * DIA, 90))["carry"]
    assert r["corregidos"]["pagos"][0]["ventanas"] == ["cobrado_pct", "casos"] and "ha cambiado" in r["frase"]


async def test_a_lo_que_la_bolsa_cambia_a_los_30_dias_lo_ve_la_carga(banco):
    """La pasada pide 3 dias: un cambio mas viejo solo lo encuentra --historia --escribe, y entonces las rutas lo dicen."""
    conn, bolsas = banco.conn, banco.bolsas
    bolsas.pagos[BI, "SOL"] = serie(T0 + 30 * DIA, 120)
    ahora, dichas = T0 + 30 * DIA + H, []
    async with bolsas.cliente() as cliente:
        a = (fp.Historia(cliente), conn, fp.EPOCA, [(BI, "SOL")], ahora)
        await fp.carga(*a, dichas.append)
        bolsas.pagos[BI, "SOL"][T0] = "-0.0002"
        await banco.pasa(ahora)
        assert await correcciones(conn) == []
        assert await fp.carga(*a, dichas.append) == 0 and "corregidos=1" in dichas[-1]
        await fp.carga(*a, dichas.append)
    assert await correcciones(conn) == [(BI, "SOL", T0, Decimal("0.0001"), Decimal("-0.0002"), ahora)]
    c = (await fb.funding_bolsas(conn, "SOL", ahora))["corregidos"]
    assert [(p["hora"], p["nueva_pct"], p["ventanas"]) for p in c["pagos"]] == [("2026-12-14T08:00:00Z", -0.02, ["percentil_90d"])]


async def test_a_manda_lo_ultimo_visto_y_volver_a_lo_guardado_se_calla(conn):
    await planta(conn, BI, "BTC", serie(T0, 30))
    await cambia(conn, BI, "BTC", T0 - 8 * H, "0.0001", "0.0003", T0 + 3 * H)  # desordenadas: la de despues entra antes
    await cambia(conn, BI, "BTC", T0 - 8 * H, "0.0001", "0.0002", T0 + 2 * H)
    await cambia(conn, BI, "BTC", T0, "0.0001", "0.00010001", T0 + 2 * H)

    async def dicen(ahora):
        r = await fb.funding_bolsas(conn, "BTC", ahora)
        return [p["nueva_pct"] for p in r["corregidos"]["pagos"]] if "corregidos" in r else None, r["frase"]

    assert (await dicen(T0 + 2 * H - S))[0] is None  # en T no se sabe lo que se vio despues de T
    assert (await dicen(T0 + 2 * H))[0] == [0.02, 0.010001] and (await dicen(T0 + 3 * H - S))[0] == [0.02, 0.010001]
    nuevas, frase = await dicen(T0 + 3 * H)
    assert nuevas == [0.03, 0.010001] and "2 pagos ya guardados" in frase and "con 0,010000 % y ahora dice 0,010001 %" in frase
    await cambia(conn, BI, "BTC", T0 - 8 * H, "0.0001", "0.0001", T0 + 4 * H)
    assert (await dicen(T0 + 4 * H))[0] == [0.010001] and (await dicen(T0 + 3 * H))[0] == [0.03, 0.010001]
    assert "corregidos" not in await fb.funding_bolsas(conn, "ETH", T0 + 4 * H)


# --------------------------------------------------------------------------------------------- (b)
@pytest.mark.parametrize(("publica_s", "entra_s", "hueco"), [
    (89, 90, None), (90, 90, None), (91, 390, None), (100, 390, None), (390, 390, None), (391, 690, None), (540, 690, None),
    (660, 690, None), (690, 690, None), (691, 990, "recovered")])
async def test_b_un_pago_tardio_se_pide_cada_5_minutos_desde_que_tocaba(banco, publica_s, entra_s, hueco):
    """El reloj lo mueve la propia tarea: cada pasada es a la hora que dejo dicha la anterior."""
    toca = T0 + 8 * H
    await banco.pasa(T0 + 90 * S)
    for v in fp.VENUES:
        for a in fp.ACTIVOS:
            if (v, a) != (OK, "SOL"):
                banco.bolsas.pagos[v, a][toca] = "0.0002"
    banco.pagos.proxima = (toca + 90 * S).timestamp()
    pasadas = []
    while not pasadas or (await banco.filas(OK, "SOL"))[-1][0] != toca:
        assert len(pasadas) < 5, pasadas
        ahora = datetime.fromtimestamp(banco.pagos.proxima, UTC)
        if ahora >= toca + publica_s * S:
            banco.bolsas.pagos[OK, "SOL"][toca] = "0.0002"
        estado, detalle = await banco.pasa(ahora)
        pasadas.append(int((ahora - toca).total_seconds()))
        if pasadas[-1] < publica_s:
            falta = ahora >= toca + fp.GRACIA
            assert estado == ("degraded" if falta else "ok") and ("falta el pago" in detalle) is falta
            assert ("esperan=1" in detalle) is not falta
    assert pasadas == list(range(90, entra_s + 1, 300)) and (estado, "esperan" in detalle) == ("ok", False)
    assert [h[3] for h in await banco.huecos()] == ([hueco] if hueco else [])
    assert banco.pagos.proxima == (toca + H + 90 * S).timestamp()  # y ya no hay prisa


async def test_b_los_5_minutos_cuentan_desde_que_empezo_la_pasada(banco):
    """Una bolsa que tarda no retrasa la peticion siguiente de las otras."""
    banco.bolsas.pagos[BI, "BTC"].pop(T0)
    banco.bolsas.pagos[BI, "BTC"][T0 - 96 * H] = "0.0001"
    t = [(T0 + 90 * S).timestamp()]

    def reloj():
        t[0] += 5
        return t[0]

    await banco.pagos.vuelta(Pool(banco.conn), None, reloj)
    assert banco.pagos.proxima == (T0 + 95 * S).timestamp() + fp.REINTENTO_S and t[0] - T0.timestamp() > 130


@pytest.mark.parametrize(("ahora_s", "espera", "faltan"), [(-1, False, 0), (0, True, 0), (599, True, 0), (600, True, 1)])
async def test_b_espera_desde_la_hora_exacta_y_falta_desde_la_gracia(conn, ahora_s, espera, faltan):
    pagos = [(T0 - k * 4 * H, Decimal("0.0001")) for k in range(5)]
    r = await fp.guarda(conn, BI, "BTC", pagos, T0 - 72 * H, T0 + 4 * H + ahora_s * S)
    assert (r.espera, len(r.faltan)) == (espera, faltan)


# --------------------------------------------------------------------------------------------- (c)
@asynccontextmanager
async def gotea(cada_s: float, durante_s: float):
    """Una bolsa de verdad por TCP: contesta 200 y suelta el cuerpo byte a byte. Da su URL y cuantas llamadas recibio."""
    llamadas = []

    async def atiende(lector, escritor):
        llamadas.append(1)
        try:
            await lector.readuntil(b"\r\n\r\n")
            escritor.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 100000\r\n\r\n[")
            for _ in range(int(durante_s / cada_s)):
                escritor.write(b" ")
                await escritor.drain()
                await asyncio.sleep(cada_s)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            escritor.close()

    servidor = await asyncio.start_server(atiende, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{servidor.sockets[0].getsockname()[1]}", llamadas
    finally:
        servidor.close()


async def test_c_una_bolsa_que_gotea_5_minutos_no_retiene_la_pasada(conn, monkeypatch):
    """Cada byte llega a tiempo para el plazo de lectura; el de la llamada entera la corta y las otras dos bolsas entran."""
    assert fp.PLAZO_S * len(fp.VENUES) * len(fp.ACTIVOS) < fp.REINTENTO_S  # con las nueve goteando, la siguiente es a su hora
    monkeypatch.setattr(fp, "PLAZO_S", 0.4)
    bolsas = Bolsas()
    for v in fp.VENUES:
        for a in fp.ACTIVOS:
            bolsas.pagos[v, a] = serie(T0, 12)
    async with gotea(0.05, 300) as (url, llamadas), httpx.AsyncClient() as real, bolsas.cliente() as cliente:
        historia = fp.Historia(cliente, urls={BI: url})

        async def get(u, **k):
            return await (real if u.startswith(url) else cliente).get(u, **k)

        historia.cliente = SimpleNamespace(get=get)
        pagos = fp.Pagos(historia)
        t = time.monotonic()
        await pagos.vuelta(Pool(conn), None, lambda: (T0 + 90 * S).timestamp())
        assert 1.2 <= time.monotonic() - t < 10 and len(llamadas) == 3
    estado, detalle = pagos.estado()
    assert estado == "degraded" and "binance_usdm BTC: SinAcabar: no acabo de contestar" in detalle and "series=6/9" in detalle
    assert await conn.fetchval("SELECT count(DISTINCT (venue, symbol)) FROM funding_pago WHERE venue <> $1", BI) == 6
    assert pagos.proxima == (T0 + 390 * S).timestamp()
    dichas = []  # y la primera carga lo dice en vez de reventar
    async with gotea(0.05, 300) as (url, _), httpx.AsyncClient() as real:
        assert await fp.carga(fp.Historia(real, urls={BI: url}), None, fp.EPOCA, [(BI, "BTC")], T0, dichas.append) == 1
    assert "NO LEIDA" in dichas[0] and "SinAcabar" in dichas[0]


async def test_c_frenada_por_otro_colector_no_se_le_pide_nada(banco):
    ahora = T0 + 90 * S
    banco.pagos.historia.frenos = lambda: [{BI: ahora.timestamp() + 5}]
    estado, detalle = await banco.pasa(ahora)
    assert estado == "degraded" and "binance_usdm BTC: venue frenado (418/429), 5 s" in detalle
    assert {p[0] for p in banco.bolsas.pedidas} == {BY, OK} and await banco.filas(BI) == []


@pytest.mark.parametrize("okx", [False, True])
async def test_c_el_servicio_da_a_los_pagos_los_frenos_de_todos(monkeypatch, okx):
    """_corre de verdad: un 429 a los perpetuos, a los trimestrales o al previsto de OKX frena los pagos de esa casa."""
    from test_l68_trimestrales import servicio

    vistos: dict[str, object] = {}

    def espia(clase):
        real = clase.__init__

        def init(self, *a, **k):
            real(self, *a, **k)
            vistos[clase.__name__] = self

        monkeypatch.setattr(clase, "__init__", init)

    espia(d.Trimestrales)
    espia(d.OkxPrevisto)

    async def vuelta(self, pool, own, reloj=None):
        self.proxima = float("inf")
        vistos["historia"] = self.historia

    async def nada(*_):
        await asyncio.Event().wait()

    monkeypatch.setattr(d.get_settings(), "DERIVADOS_OKX_PREVISTO", okx)
    monkeypatch.setattr(fp.Pagos, "vuelta", vuelta)
    monkeypatch.setattr(d, "okx_previsto", nada)
    async with servicio(monkeypatch), asyncio.timeout(30):
        while "historia" not in vistos:
            await asyncio.sleep(0.02)
        h, tri = vistos["historia"], vistos["Trimestrales"]
        casos = [(tri.perpetuos.frena, BI, BI), (tri.perpetuos.frena, BY, BY), (tri.frena, BI, BI), (tri.frena, "bybit_inverse", BY)]
        if okx:
            casos.append((vistos["OkxPrevisto"].frena, OK, OK))
        assert ("OkxPrevisto" in vistos) is okx
        for frena, de, casa in casos:
            assert {v: h.frenada(v, 1000.0) for v in fp.VENUES} == {v: h.frena[v] - 1000.0 for v in fp.VENUES}
            frena[de] = 1070.0
            assert h.frenada(casa, 1000.0) == 70.0 and all(h.frenada(v, 1000.0) <= 0 for v in fp.VENUES if v != casa)
            frena[de] = 0.0


# --------------------------------------------------------------------------------------------- (d)
VIEJA = "('binance_usdm', 'bybit_linear', 'bybit_inverse')"
NUEVA = "('binance_usdm', 'bybit_linear', 'bybit_inverse', 'okx_swap')"


@pytest.fixture
async def base():
    async with l68.esquema(l68.SCHEMA_SQL) as c:
        yield c


def sql_del_manual() -> str:
    """El SQL que el operador copia de docs/OPERATIONS.md, tal cual."""
    texto = (l68.ROOT / "docs/OPERATIONS.md").read_text(encoding="utf-8")
    (bloque,) = re.findall(r"-- T57 >>> okx_swap.*?-- <<< T57\n", texto, re.S)
    return bloque


@pytest.mark.parametrize("orden", [("esquema",), ("sql", "esquema"), ("esquema", "sql"), ("sql", "esquema", "sql", "esquema")])
async def test_d_okx_entra_en_la_tabla_en_cualquier_orden_y_sin_tocar_sus_filas(base, orden):
    """Una base de antes de T57-B, con filas en sus particiones: acaba igual que una nueva por los dos caminos."""
    nueva = [tuple(f) for f in await base.fetch(l68.RESTRICCIONES_SQL)]
    antes = l68.SCHEMA_SQL.replace(NUEVA, VIEJA, 1).replace(f"CHECK (venue IN {NUEVA})$ddl$", f"CHECK (venue IN {VIEJA})$ddl$")
    assert antes.count(NUEVA) == 0 and l68.SCHEMA_SQL.count(NUEVA) == 2
    async with l68.esquema(antes) as conn:
        ahora = await l68.reloj_base(conn)
        for k in range(50):
            for v, s in ((BI, "BTC"), (BY, "SOL")):
                await conn.execute(d.FILA_SQL, *l68.fila(v, s, ahora - 60 * k, True))
        await conn.execute(d.FILA_SQL, *l68.fila("bybit_inverse", "BTCUSDH27", ahora))
        filas = await conn.fetch("SELECT ctid, xmin, * FROM derivados_vivo ORDER BY ts, venue")
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(d.FILA_SQL, *l68.fila(OK, "BTC", ahora, True))
        avisos: list[str] = []
        conn.add_log_listener(lambda _, m: avisos.append(m.message))
        for k, paso in enumerate(orden):
            avisos.clear()
            await conn.execute(l68.SCHEMA_SQL if paso == "esquema" else sql_del_manual())
            await asyncio.sleep(0)
            tocada = [a for a in avisos if "derivados_vivo" in a and "aplica" in a]
            assert len(tocada) == (1 if (k, paso) == (0, "esquema") else 0), (orden, k, tocada)  # tras el SQL no hay nada que hacer
            assert [tuple(f) for f in await conn.fetch(l68.RESTRICCIONES_SQL)] == nueva, (orden, k)  # y todas validadas
        assert await conn.fetch("SELECT ctid, xmin, * FROM derivados_vivo ORDER BY ts, venue") == filas and len(filas) == 101
        await conn.execute(d.FILA_SQL, *l68.fila(OK, "BTC", ahora, True))
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(d.FILA_SQL, *l68.fila("deribit", "BTC", ahora, True))


async def test_d_un_hueco_del_previsto_de_okx_pasa_por_k04_y_una_fila_dentro_lo_desmiente(base, tmp_path):
    ahora = await l68.reloj_base(base)
    for minutos in (40, 20):
        await base.execute(d.FILA_SQL, *l68.fila(OK, "BTC", ahora - 60 * minutos, True))
    series = tuple((OK, a) for a in d.ACTIVOS)
    assert await d.declara_parada_anterior(Pool(base), None, ahora, series, d.OkxPrevisto) == 1
    prodsql = tmp_path / "bin/prodsql"
    prodsql.parent.mkdir()
    prodsql.write_text('#!/bin/sh\nexec psql -X -q -At -v ON_ERROR_STOP=1 -d "$TEST_DATABASE_URL" -c "$1"\n')
    prodsql.chmod(0o755)
    nombre = await base.fetchval("SELECT current_schema()")

    def k04() -> int:
        return subprocess.run(["bash", str(l68.ROOT / "harness/checks/K04-huecos.sh")], capture_output=True, text=True, env={
            **os.environ, "K04_HARNESS": str(tmp_path), "PGOPTIONS": f"-c search_path={nombre},public -c timezone=UTC"}).returncode

    assert k04() == 0
    await base.execute("UPDATE data_gap SET exchange = 'deribit'")  # la rama es solo de OKX
    assert k04() == 1
    await base.execute("UPDATE data_gap SET exchange = 'okx_swap'")
    await base.execute(d.FILA_SQL, *l68.fila(OK, "BTC", ahora - 600, True))
    assert k04() == 1


# --------------------------------------------------------------------------------------------- (e)
@pytest.fixture(autouse=True)
def memoria_vacia():
    fb.MEMORIA.clear()
    yield
    fb.MEMORIA.clear()


class Cuenta:
    """La conexion, apuntando de que bolsas se trae la historia entera."""

    def __init__(self, conn) -> None:
        self.conn, self.leidas = conn, []

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)

    def cursor(self, sql, *a):
        self.leidas += a[0]
        return self.conn.cursor(sql, *a)


async def test_e_la_historia_se_lee_una_vez_y_otra_solo_si_llega_un_pago(conn):
    for v in (BI, BY):
        await planta(conn, v, "BTC", serie(T0, 400, 8, "0.0003"))
    await planta(conn, BI, "ETH", serie(T0, 30))
    c, ahora = Cuenta(conn), T0 + H

    async def pide(symbol="BTC", cuando=ahora, dias=7):
        c.leidas.clear()
        r = await fb.carry_bolsas(c, symbol, dias, cuando)
        return c.leidas[:], {b["venue"]: b["casos"]["pagos"] for b in r["bolsas"]}, r

    assert (await pide())[:2] == ([BI, BY], {BI: 400, BY: 400})
    primera = (await pide())[2]
    assert (await pide())[0] == [] and (await pide(dias=90))[0] == [] and (await pide(cuando=ahora + H))[0] == []
    assert (await pide("ETH"))[:2] == ([BI], {BI: 30}) and (await pide())[0] == []  # cada moneda, la suya
    primera["bolsas"][0]["casos"]["pagos"] = -1  # lo servido no es la memoria
    await cambia(conn, BI, "BTC", T0, "0.0003", "0.0009", ahora)  # una tasa cambiada se dice al momento y no mueve la cuenta
    leidas, pagos, r = await pide()
    assert (leidas, pagos, r["corregidos"]["n"]) == ([], {BI: 400, BY: 400}, 1)
    await planta(conn, BY, "BTC", {T0 + 8 * H: "0.0001"})
    assert (await pide(cuando=T0 + 8 * H + 89 * S))[0] == []  # aun no se habia recibido
    assert (await pide(cuando=T0 + 8 * H + 90 * S))[:2] == ([BY], {BI: 400, BY: 401})
    await planta(conn, BY, "BTC", {T0 - 5000 * H: "0.0001"}, recibido=T0 + 9 * H)  # uno viejo que llega tarde
    assert (await pide(cuando=T0 + 9 * H))[:2] == ([BY], {BI: 400, BY: 402})
    assert (await pide())[1] == {BI: 400, BY: 400}  # preguntar por antes no ve lo de despues


async def test_e_la_memoria_dice_lo_mismo_que_la_historia_entera(conn):
    """Al azar: intervalos que cambian, pagos que faltan, que llegan tarde y series paradas; contra la cuenta sin memoria."""
    azar = random.Random(57)
    for vuelta in range(12):
        symbol = fp.ACTIVOS[vuelta % 3]
        venue = fp.VENUES[vuelta // 3 % 3]
        horas = [T0 - 200 * DIA]
        while len(horas) < 500:
            horas.append(horas[-1] + azar.choice((8, 8, 8, 4, 4, 2, 16)) * H)
        async with base_que_se_deshace() as c:
            guardados: list[datetime] = []
            for tramo in (300, 100, 60, 40):
                nuevos, horas = horas[:tramo], horas[tramo:]
                for ts in nuevos:
                    if azar.random() < 0.03:
                        horas.append(ts)  # este llega tarde
                    else:
                        guardados.append(ts)
                        h = (azar.choice((None, None, 8)) if azar.random() < 0.1 else 8)
                        await planta(c, venue, symbol, {ts: f"0.000{azar.randrange(5)}"}, horas=h)
                ultimo = max(guardados)
                for ahora in (ultimo + 90 * S, ultimo + 9 * H, ultimo + 85 * DIA, ultimo + 400 * DIA):
                    entera = (await fb.pagos_por_bolsa(c, symbol, ahora, fb.PRIMERO))[venue]
                    h = (await fb.historia_por_bolsa(c, symbol, ahora))[venue]
                    assert h.casos == fb.casos_de_la_regla(entera) and h.casos["pagos"] == len(entera)
                    assert fb.atrasado(h.cola, ahora) == fb.atrasado(entera, ahora)
                    for dias in (1, 3, 7, 90):
                        assert fb.ventana(h.cola, ahora, dias) == fb.ventana(entera, ahora, dias)
                horas = sorted(horas)


async def test_e_la_cuenta_cede_el_bucle(monkeypatch):
    """Otra peticion entra entre trozo y trozo: ninguno pasa de TROZO pagos."""
    monkeypatch.setattr(fb, "TROZO", 100)
    filas = [{"ts": T0 + 8 * k * H, "tasa": 0.0002, "intervalo_h": 8 if k else None} for k in range(1000)]
    turnos = 0

    async def otra():
        nonlocal turnos
        while True:
            turnos += 1
            await asyncio.sleep(0)

    tarea = asyncio.create_task(otra())
    h = await fb._historia(filas, (1000, 0))
    tarea.cancel()
    assert turnos >= 20 and h.casos == fb.casos_de_la_regla([fb.Cobro(f["ts"], f["tasa"], f["intervalo_h"]) for f in filas])
    assert len(h.cola) == 270


# --------------------------------------------------------------------------------------------- (f)
def z(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def test_f_lo_grabado_de_las_tres_bolsas_se_lee_tal_cual():
    horas = [z("2026-12-21T08:00"), z("2026-12-21T16:00"), z("2026-12-22T00:00")]
    leido = {v: fp.lee(v, r, "BTC") for v, r in GRABADAS["historia"].items()}
    assert leido[BI] == list(zip(horas, map(Decimal, ("0.00001263", "0.00004443", "-0.00000905")), strict=True))  # 1 ms de mas en la hora
    assert leido[BY] == list(zip([z("2026-12-22T00:00"), z("2026-12-22T08:00"), z("2026-12-22T16:00")],
                                 map(Decimal, ("-0.00001961", "0.00002135", "0.00008697")), strict=True))
    assert [t for t, _ in leido[OK]] == [t for t, _ in leido[BY]] and leido[OK][-1][1] == Decimal("0.0000646769480443")


def test_f_sol_cambia_de_intervalo_en_noviembre_de_2022_y_sin_precio_de_marca():
    """Las filas viejas de Binance traen markPrice vacio: no se lee, y no puede tirar la respuesta."""
    binance, bybit = GRABADAS["sol_2022"][BI], GRABADAS["sol_2022"][BY]
    assert {f["markPrice"] for f in binance} == {""}
    pagos = fp.lee(BI, binance, "SOL")
    assert [t for t, _ in pagos] == [z(f"2022-11-{x}:00") for x in ("09T16", "09T20", "10T00", "10T04", "10T06")]
    assert fp.intervalos([t for t, _ in pagos]) == [None, 4, 4, 4, 2] and pagos[0][1] == Decimal("-0.015")
    assert fp.intervalos([t for t, _ in fp.lee(BY, bybit, "SOL")]) == [None, 2, 2, 2, 2]


def test_f_el_tipo_de_tasa_de_binance():
    """rateType es «Regular» en todo lo grabado. Las respuestas de antes no lo traian y las hay sin el: se leen igual. Dos
    tasas para la misma hora, sean del tipo que sean, no son un pago que se sepa cual es."""
    filas = GRABADAS["historia"][BI]
    assert {f["rateType"] for r in (filas, GRABADAS["sol_2022"][BI]) for f in r} == {"Regular"}
    sin = [{k: x for k, x in f.items() if k != "rateType"} for f in filas]
    assert fp.lee(BI, sin, "BTC") == fp.lee(BI, filas, "BTC")
    with pytest.raises(fp.Rota, match="dos tasas"):
        fp.lee(BI, [*filas, {**filas[-1], "fundingRate": "0.0040", "rateType": "Special"}], "BTC")


def test_f_vacias_y_errores_grabados():
    """Binance contesta una lista vacia a un simbolo que no existe: quien pide lo dice («contesto sin ningun pago»)."""
    for v, r in (*GRABADAS["vacia"].items(), (BI, GRABADAS["simbolo_que_no_existe"][BI])):
        assert fp.lee(v, r, "BTC") == []
    for v, dice in ((BY, "Symbol Invalid"), (OK, "Instrument ID")):
        with pytest.raises(fp.Rota, match=dice):
            fp.lee(v, GRABADAS["simbolo_que_no_existe"][v], "BTC")


def test_f_el_previsto_de_okx_grabado():
    r = GRABADAS["previsto_okx"]
    m = d.okx(*(r[k] for k in ("funding-rate", "open-interest", "mark-price", "index-tickers")), "BTC", 1797980017.0)
    assert (m.venue, m.symbol, m.funding_previsto, m.oi_base) == (OK, "BTC", Decimal("0.0001"), Decimal("30686.6355000001252"))
    assert datetime.fromtimestamp(m.funding_proximo_ms / 1000, UTC) == z("2026-12-23T00:00")

"""T32-A · el registro de los cambios de tendencia: a su hora, tarde, reparado, dos pasadas a la vez y solo-anadir."""

from __future__ import annotations

import asyncio
import os
import tempfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
from test_tendencia import BTC, FIN, MIN, SEG, SOL, abre, conn, onda, pide, planta  # noqa: F401 - fixtures

from app import tendencia as T
from app import tendencia_registro
from app.daily_agg import apply_retention
from app.ingest import seconds_until_aligned_run
from app.tendencia_registro import A_SU_HORA, Registro

RAIZ = Path(__file__).resolve().parents[1]
CUARTO = 15 * MIN
CLAVE = ("symbol", "marco", "definicion", "conocido_ts")


async def filas(c, extra=""):
    return [dict(f) for f in await c.fetch(f"SELECT * FROM tendencia_giro {extra} ORDER BY symbol, marco, definicion, conocido_ts, version")]


def cambios(velas, marco="15m"):
    """Lo que dicen las velas enteras, sin base: (definicion, conocido_ts, a, cierre, extremo)."""
    paso = T.MARCOS[marco][0] * MIN
    grupos = {}
    for f in velas:
        grupos.setdefault(T.abre_la_que_corre(marco, f[0]), []).append(f)
    datos = [(k, len(g), max(x[1] for x in g), min(x[2] for x in g), max(g)[3]) for k, g in grupos.items()]
    v = T.rejilla(marco, datos, min(grupos), max(grupos) + paso, max(grupos) + 9 * paso)
    return {(d, v.cierra(c.j), T.NOMBRE[c.a], v.cierre[c.j], c.extremo)
            for d, x in T.lee(v).items() for c in x.cambios if c.j > x.firme_desde}


def dichos(tabla, marco="15m"):
    return {(f["definicion"], f["conocido_ts"], f["a"], f["cierre"], f["extremo"]) for f in tabla if f["marco"] == marco and f["vale"]}


async def test_a_primera_pasada_y_repetida(conn):  # noqa: F811
    """Con la tabla nueva entra lo que hay en la ventana, marcado como tarde; repetir no anade nada."""
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 60)
    await planta(conn, "5min", velas)
    r = Registro()
    n = await r.vuelta(conn, (SOL, BTC), FIN + 20 * SEG)
    tabla = await filas(conn)
    assert n == len(tabla) > 10 and {f["symbol"] for f in tabla} == {SOL}
    assert dichos(tabla) == cambios(velas)
    assert all(f["version"] == 1 and f["vale"] and f["de"] != f["a"] and f["extremo_ts"] < f["conocido_ts"] <= f["escrito_at"] for f in tabla)
    viejas = [f for f in tabla if FIN - f["conocido_ts"] > A_SU_HORA]
    assert viejas and all(f["motivo"] == "tarde" for f in viejas)
    assert await r.vuelta(conn, (SOL, BTC), FIN + 80 * SEG) == 0
    assert await Registro().vuelta(conn, (SOL,), FIN + 80 * SEG) == 0  # y tras un arranque, tampoco
    assert await filas(conn) == tabla


async def test_b_a_su_hora_y_las_horas_que_faltan(conn):  # noqa: F811
    """Pasada cada cuarto: a su hora. Se para cinco horas y vuelve: esos cierres entran como tarde, y los de despues a su hora."""
    velas = onda(3 * 400, 5 * MIN, FIN, periodo=3 * 40, deriva=0)
    corte = 3 * 280
    await planta(conn, "5min", velas[:corte])
    r, ahora = Registro(), velas[corte][0]
    await r.vuelta(conn, (SOL,), ahora + 20 * SEG)
    antes = len(await filas(conn))
    parada = (ahora + 40 * CUARTO, ahora + 60 * CUARTO)
    for i in range(corte, len(velas), 3):
        await planta(conn, "5min", velas[i : i + 3])
        ahora += CUARTO
        if not parada[0] < ahora <= parada[1]:
            await r.vuelta(conn, (SOL,), ahora + 20 * SEG)
    tabla = await filas(conn)
    assert dichos(tabla) == cambios(velas)
    nuevas = [f for f in tabla if f["marco"] == "15m" and f["conocido_ts"] > velas[corte][0]]
    assert len(tabla) > antes and {f["definicion"] for f in nuevas} == {"D", "E"} and all(f["version"] == 1 for f in tabla)
    en_parada = [f for f in nuevas if parada[0] < f["conocido_ts"] <= parada[1]]
    assert en_parada and {f["motivo"] for f in en_parada} == {"tarde"}
    assert {f["motivo"] for f in nuevas if f not in en_parada} == {"a_su_hora"}


@pytest.mark.parametrize("demora, motivo", [(A_SU_HORA, "a_su_hora"), (A_SU_HORA + SEG, "tarde")])
async def test_b2_el_borde_de_a_su_hora(conn, demora, motivo):  # noqa: F811
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 40)
    ts = max(c[1] for c in cambios(velas))
    await planta(conn, "5min", [v for v in velas if v[0] < ts])
    await Registro().vuelta(conn, (SOL,), ts + demora)
    assert [f["motivo"] for f in await filas(conn) if f["marco"] == "15m" and f["conocido_ts"] == ts] in ([motivo], [motivo] * 2)


async def test_c_una_vela_reparada_anade_y_no_reescribe(conn):  # noqa: F811
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 60)
    await planta(conn, "5min", velas)
    r = Registro()
    await r.vuelta(conn, (SOL,), FIN + 20 * SEG)
    tabla = await filas(conn)
    # el cierre de un cambio de 15m de hace dos horas largas se corrige unas milesimas: mismo cambio, otro cierre
    f = max((x for x in tabla if x["marco"] == "15m" and x["conocido_ts"] < FIN - timedelta(hours=2)), key=lambda x: x["conocido_ts"])
    ts, h, lo, c = next(v for v in velas if v[0] == f["conocido_ts"] - 5 * MIN)
    await planta(conn, "5min", [(ts, h, lo, c + 0.001)])
    assert await r.vuelta(conn, (SOL,), FIN + 80 * SEG) >= 1
    ahora = await filas(conn)
    assert [x for x in ahora if x in tabla] == tabla  # lo escrito, intacto
    nuevas = [x for x in ahora if x not in tabla]
    assert {x["motivo"] for x in nuevas} == {"reparada"} and {x["version"] for x in nuevas} == {2}
    mia = next(x for x in nuevas if x["marco"] == "15m" and x["definicion"] == f["definicion"])
    assert mia["conocido_ts"] == f["conocido_ts"] and mia["vale"] and mia["cierre"] == c + 0.001
    assert await r.vuelta(conn, (SOL,), FIN + 140 * SEG) == 0
    # ahora la vela sale disparada: ese cambio ya no existe, o pasa a otra hora; las viejas quedan y la nueva lo dice
    velas = [v if v[0] != ts else (ts, 400.0, 1.0, 400.0 if f["a"] == "baja" else 1.0) for v in velas]
    await planta(conn, "5min", [v for v in velas if v[0] == ts])
    assert await r.vuelta(conn, (SOL,), FIN + 150 * SEG) >= 1
    ultimas = {}
    for x in await filas(conn):
        ultimas[tuple(x[k] for k in CLAVE)] = x
    anulada = ultimas[tuple(f[k] for k in CLAVE)]
    assert anulada["version"] == 3 and not anulada["vale"] and anulada["motivo"] == "reparada"
    assert dichos(ultimas.values()) == cambios(velas)  # lo vigente es lo que dicen las velas de ahora


async def test_c2_un_cierre_ya_juzgado_que_ahora_si_es_un_cambio(conn):  # noqa: F811
    """La ultima vela se juzgo sin cambio y un minuto despues se corrige: el cambio nuevo es de una reparacion, no de su hora."""
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 60)
    await planta(conn, "5min", velas)
    r = Registro()
    await r.vuelta(conn, (SOL,), FIN + 20 * SEG)
    ultimo = (await filas(conn, "WHERE marco='15m' AND definicion='D'"))
    ultimo = max(ultimo, key=lambda x: x["conocido_ts"])
    assert ultimo["conocido_ts"] < FIN
    ts = velas[-1][0]
    await planta(conn, "5min", [(ts, 400.0, 1.0, 400.0 if ultimo["a"] == "baja" else 1.0)])
    assert await r.vuelta(conn, (SOL,), FIN + 80 * SEG) >= 1
    nueva = await filas(conn, "WHERE marco='15m' AND definicion='D' AND conocido_ts > '2026-12-09 07:59:59+00'")
    assert [(x["conocido_ts"], x["version"], x["motivo"]) for x in nueva] == [(FIN, 1, "reparada")]


async def test_c3_el_registro_ve_en_su_vuelta_lo_reparado_de_hace_dias(conn):  # noqa: F811
    """La ruta mira en cada llamada dos dias; el registro, la ventana entera: una vela de hace cinco dias se apunta al minuto siguiente."""
    velas = onda(12 * 300, 5 * MIN, FIN, periodo=12 * 40)
    await planta(conn, "5min", velas)
    r = Registro()
    await r.vuelta(conn, (SOL,), FIN + 20 * SEG)
    f = max((x for x in await filas(conn, "WHERE marco='1h'") if x["conocido_ts"] < FIN - timedelta(days=3)), key=lambda x: x["conocido_ts"])
    assert f["conocido_ts"] > FIN - timedelta(hours=T.VENTANA - 60)
    ts, h, lo, c = next(v for v in velas if v[0] == f["conocido_ts"] - 5 * MIN)
    await planta(conn, "5min", [(ts, h, lo, c + 0.001)])
    await r.vuelta(conn, (SOL,), FIN + 80 * SEG)
    nuevas = [x for x in await filas(conn, "WHERE marco='1h'") if x["conocido_ts"] == f["conocido_ts"] and x["definicion"] == f["definicion"]]
    assert [(x["version"], x["motivo"], x["cierre"]) for x in nuevas] == [(1, "tarde", c), (2, "reparada", c + 0.001)]


async def test_d_un_hueco_que_se_rellena_dias_despues(conn):  # noqa: F811
    """La fuente no da seis horas y la pasada sigue viva. Cuando se reponen, sus cambios nadie los juzgo: tarde. Los de velas ya
    juzgadas que ahora salen distintos: reparada. Y el repaso de cada hora llega mas atras que la ventana normal."""
    velas = onda(3 * 900, 5 * MIN, FIN, periodo=3 * 40)
    a, z = FIN - 760 * CUARTO, FIN - 736 * CUARTO  # fuera de la ventana normal, 171 velas o 684 si ahi no hay cambio
    await planta(conn, "5min", [v for v in velas if not a <= v[0] < z])
    r = Registro()
    await r.vuelta(conn, (SOL,), FIN + 20 * SEG)
    hueco = [v for v in velas if a <= v[0] < z]
    await planta(conn, "5min", hueco)
    antes = await filas(conn, "WHERE marco='15m'")
    await r.vuelta(conn, (SOL,), FIN + 80 * SEG)
    assert await filas(conn, "WHERE marco='15m'") == antes  # la ventana normal de 15m no llega; el repaso, si
    assert await r.vuelta(conn, (SOL,), FIN + timedelta(hours=1, seconds=20)) > 0
    ultimas = {}
    for x in await filas(conn, "WHERE marco='15m'"):
        ultimas[tuple(x[k] for k in CLAVE)] = x
    assert dichos(ultimas.values()) == cambios(velas)
    # D no tuvo estado en el hueco ni en las 50 velas de despues
    dentro = [x for x in ultimas.values() if a < x["conocido_ts"] <= z + 50 * CUARTO and x["definicion"] == "D"]
    assert dentro and {x["motivo"] for x in dentro} == {"tarde"}


async def test_e_dos_pasadas_a_la_vez(abre):  # noqa: F811
    """Dos procesos: uno escribe y el otro no hace nada; ni filas dobles ni versiones de mas. Y cada uno con su arranque."""
    c1, c2, c3 = await abre(), await abre(), await abre()
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 40)
    await planta(c1, "5min", velas)
    for vuelta in range(4):
        escritas = await asyncio.gather(*(Registro().vuelta(c, (SOL,), FIN + (20 + vuelta) * SEG) for c in (c1, c2, c3)))
        assert vuelta == 0 or escritas == [0, 0, 0]
    tabla = await filas(c1)
    assert dichos(tabla) == cambios(velas) and {f["version"] for f in tabla} == {1}
    # con el cerrojo en manos de otra pasada, esta no lee ni escribe
    await planta(c1, "5min", [(velas[-1][0], 400.0, 300.0, 350.0)])
    async with c2.transaction():
        await c2.fetchval("SELECT pg_advisory_xact_lock(hashtext('tendencia_giro'))")
        r = Registro()
        assert await r.vuelta(c1, (SOL,), FIN + 90 * SEG) == 0 and r.repasado is None and not r.lector.memoria


async def test_f_un_fallo_no_sale_de_la_pasada_y_no_pierde_nada(conn, caplog):  # noqa: F811
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 40)
    await planta(conn, "5min", velas)

    class Falla:
        def __getattr__(self, nombre):
            return getattr(conn, nombre)

        async def fetchval(self, sql, *args):
            return ahora if "clock_timestamp" in sql else await conn.fetchval(sql, *args)

        async def executemany(self, *_, **__):
            raise asyncpg.PostgresError("la base no deja escribir")

    class Bien(Falla):
        async def executemany(self, *args, **mas):
            return await conn.executemany(*args, **mas)

    def pool(c):
        @asynccontextmanager
        async def acquire():
            yield c
        return SimpleNamespace(acquire=acquire)

    ahora = FIN + 20 * SEG
    r, ajustes = Registro(), SimpleNamespace(SYMBOLS=(SOL,))
    await r.vuelta_segura(pool(Falla()), ajustes)
    assert "tendencia_registro_failed" in caplog.text and await filas(conn) == []
    await r.vuelta_segura(pool(Bien()), ajustes)
    assert dichos(await filas(conn)) == cambios(velas)
    # y a media hora, sin repaso que lo arregle: el cambio que no se pudo escribir se escribe al minuto siguiente, como tarde
    mas = onda(3 * 340, 5 * MIN, FIN + 40 * CUARTO, periodo=3 * 40)
    await conn.execute("DELETE FROM ohlcv")
    await planta(conn, "5min", mas)
    ts = next(t for _, t, *_ in sorted(cambios(mas), key=lambda x: x[1]) if t > FIN + timedelta(hours=2) and t.minute)
    r = Registro()
    for cuando, c in ((ts - 40 * SEG, Bien()), (ts + 20 * SEG, Falla()), (ts + 80 * SEG, Bien())):
        ahora = cuando
        await r.vuelta_segura(pool(c), ajustes)
    assert [x["motivo"] for x in await filas(conn, "WHERE marco='15m'") if x["conocido_ts"] == ts] == ["tarde"]
    assert r.fallo is None  # la vuelta que acaba bien cierra el asunto: los cierres de despues van a su hora


class Tubo:
    """Entre asyncpg y Postgres. Mudo: la conexion sigue abierta y no pasa nada, tampoco en las que se abran entonces."""

    def __init__(self, destino, carpeta):
        self.destino, self.carpeta = destino, carpeta
        self.habla, self.calla_al_ver, self.tras_pasarlo, self.tareas, self.salidas = asyncio.Event(), None, False, set(), []
        self.habla.set()

    async def abre(self):
        self.servidor = await asyncio.start_unix_server(self._une, f"{self.carpeta}/.s.PGSQL.5432")
        return self

    async def _une(self, r, w):
        d = self.destino
        r2, w2 = await (asyncio.open_unix_connection(d) if isinstance(d, str) else asyncio.open_connection(*d))
        self.salidas += [w, w2]
        for origen, fin, sube in ((r, w2, True), (r2, w, False)):
            t = asyncio.create_task(self._pasa(origen, fin, sube))
            self.tareas.add(t)

    async def _pasa(self, origen, fin, sube):
        try:
            while dato := await origen.read(65536):
                corta = sube and self.calla_al_ver is not None and self.calla_al_ver in dato
                if corta and not self.tras_pasarlo:
                    self.habla.clear()
                await self.habla.wait()
                if corta and self.tras_pasarlo:
                    self.habla.clear()
                fin.write(dato)
                await fin.drain()
        except ConnectionError:
            pass
        finally:
            fin.close()

    async def cierra(self):
        self.habla.set()
        self.servidor.close()
        for w in self.salidas:
            w.close()
        await asyncio.wait(self.tareas, timeout=5) if self.tareas else None


@pytest.fixture
async def por_tubo(abre):  # noqa: F811
    """Un pool como el de la ingesta que llega a la base por un Tubo, y su reloj: el que ponga la prueba."""
    c = await abre()
    esquema = await c.fetchval("SELECT current_schema()")
    await c.execute("CREATE TABLE reloj AS SELECT now() AS t")
    await c.execute(f"CREATE FUNCTION {esquema}.clock_timestamp() RETURNS timestamptz LANGUAGE sql AS 'SELECT t FROM {esquema}.reloj'")
    with tempfile.TemporaryDirectory(prefix="tubo") as carpeta:
        tubo = await Tubo(c._addr, carpeta).abre()
        pool = await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], host=carpeta, port=5432, min_size=1, max_size=2, command_timeout=30,
                                         server_settings={"search_path": f"{esquema},public,pg_catalog", "jit": "off"})
        try:
            yield c, tubo, pool
        finally:
            tubo.habla.set()
            pool.terminate()
            await tubo.cierra()


async def suelta(c):
    """Espera a que el servidor cierre la sesion cortada: hasta entonces tiene el cerrojo de la pasada."""
    for _ in range(200):
        if await c.fetchval("SELECT pg_try_advisory_lock(hashtext('tendencia_giro'))"):
            await c.execute("SELECT pg_advisory_unlock(hashtext('tendencia_giro'))")
            return
        await asyncio.sleep(0.05)
    raise AssertionError("la sesion cortada sigue con el cerrojo")


@pytest.mark.parametrize("cuando", ["antes de empezar", "al escribir", "al confirmar"])
async def test_f2_una_conexion_muda_no_cuelga_la_pasada(por_tubo, monkeypatch, caplog, cuando):
    """La base deja de contestar: la pasada acaba en su limite, la conexion se corta, y al volver lo que falto entra una vez y tarde."""
    c, tubo, pool = por_tubo
    monkeypatch.setattr(tendencia_registro, "PASADA_S", 4.0)
    monkeypatch.setattr(tendencia_registro, "ESCRITURA_S", 1.0)
    monkeypatch.setattr(tendencia_registro, "CORTE_S", 2.0)
    velas = onda(3 * 340, 5 * MIN, FIN + 40 * CUARTO, periodo=3 * 40)
    await planta(c, "5min", velas)
    giros = sorted({t for _, t, *_ in cambios(velas)})
    ts = next(t for t in giros if t > FIN + timedelta(hours=2) and t.minute)
    otro = next(t for t in giros if t > ts and t.minute)
    r, ajustes = Registro(), SimpleNamespace(SYMBOLS=(SOL,))

    async def pasa(ahora):
        await c.execute("UPDATE reloj SET t=$1", ahora)
        t0 = asyncio.get_running_loop().time()
        await r.vuelta_segura(pool, ajustes)
        return asyncio.get_running_loop().time() - t0

    async def del_cierre(t):
        return [(x["version"], x["motivo"]) for x in await filas(c, "WHERE marco='15m'") if x["conocido_ts"] == t]

    await pasa(ts - 40 * SEG)
    antes = await filas(c)
    assert antes and r.fallo is None and await del_cierre(ts) == []
    if cuando == "antes de empezar":
        tubo.habla.clear()
    else:
        tubo.calla_al_ver, tubo.tras_pasarlo = {"al escribir": (b"a_su_hora", False), "al confirmar": (b"COMMIT", True)}[cuando]

    def tareas():  # las de la prueba y el pool, sin las del propio tubo
        return {t for t in asyncio.all_tasks() if not t.get_coro().__qualname__.startswith("Tubo.")}

    habia = tareas()
    assert 3.5 < await pasa(ts + 20 * SEG) < 7
    assert not tubo.habla.is_set() and "la pasada no acabo en 4 s" in caplog.text and "colgada" not in caplog.text
    assert pool.get_size() == pool.get_idle_size() and tareas() <= habia  # ni conexion ni tarea perdidas
    # sin base no hay hora de la base: vale la del proceso (aqui, la de verdad, muy posterior a la plantada)
    assert (r.fallo == ts + 20 * SEG) is (cuando != "antes de empezar") and r.fallo > ts
    assert 3.5 < await pasa(ts + 80 * SEG) < 7  # sigue muda: tampoco la siguiente se cuelga
    assert r.fallo > ts + 80 * SEG
    tubo.calla_al_ver = None
    tubo.habla.set()
    await suelta(c)
    ya = await filas(c)
    assert (ya == antes) is (cuando != "al confirmar")
    assert await pasa(ts + 140 * SEG) < 3
    n = len(await del_cierre(ts))
    assert n and await del_cierre(ts) == [(1, "a_su_hora" if cuando == "al confirmar" else "tarde")] * n and r.fallo is None
    tabla = await filas(c)
    assert [x for x in tabla if x in antes] == antes and {x["version"] for x in tabla} == {1}
    assert await pasa(ts + 200 * SEG) < 3 and await filas(c) == tabla  # una vez
    await pasa(otro + 20 * SEG)
    assert {m for _, m in await del_cierre(otro)} == {"a_su_hora"}


async def test_f3_parar_el_servicio_con_la_base_muda(por_tubo, monkeypatch):
    """La ingesta cancela sus vueltas al parar: esta no espera a su limite ni deja la conexion tomada."""
    c, tubo, pool = por_tubo
    monkeypatch.setattr(tendencia_registro, "CORTE_S", 2.0)
    tubo.habla.clear()
    t = asyncio.create_task(Registro().vuelta_segura(pool, SimpleNamespace(SYMBOLS=(SOL,))))
    await asyncio.sleep(0.3)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(t, 3)
    assert pool.get_size() == pool.get_idle_size()


async def test_f4_el_borde_de_lo_que_dejo_la_pasada_que_fallo(conn):  # noqa: F811
    """El cierre a la hora justa de la pasada que fallo es suyo (tarde); el de un segundo despues, no."""
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 40)
    ts = max(c[1] for c in cambios(velas))
    await planta(conn, "5min", [v for v in velas if v[0] < ts])
    for fallo, motivo in ((ts, "tarde"), (ts - SEG, "a_su_hora")):
        r = Registro()
        r.fallo = fallo
        await r.vuelta(conn, (SOL,), ts + 60 * SEG)
        assert {f["motivo"] for f in await filas(conn) if f["marco"] == "15m" and f["conocido_ts"] == ts} == {motivo}
        await conn.execute("DELETE FROM tendencia_giro")


async def test_f6_una_escritura_lenta_vence_sola_y_no_deja_media_pasada(por_tubo, monkeypatch, caplog):
    """La base contesta, pero escribir tarda: vence ESCRITURA_S mucho antes que la pasada, no queda ninguna fila y la conexion sirve."""
    c, _, pool = por_tubo
    monkeypatch.setattr(tendencia_registro, "ESCRITURA_S", 1.0)
    velas = onda(3 * 300, 5 * MIN, FIN, periodo=3 * 40)
    ts = max(x[1] for x in cambios(velas))
    await planta(c, "5min", [v for v in velas if v[0] < ts])
    await c.execute("UPDATE reloj SET t=$1", ts + 20 * SEG)
    await c.execute("CREATE FUNCTION lenta() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN PERFORM pg_sleep(2); RETURN NEW; END'")
    await c.execute("CREATE TRIGGER lenta BEFORE INSERT ON tendencia_giro FOR EACH ROW EXECUTE FUNCTION lenta()")
    r, ajustes = Registro(), SimpleNamespace(SYMBOLS=(SOL,))
    t0 = asyncio.get_running_loop().time()
    await r.vuelta_segura(pool, ajustes)
    assert asyncio.get_running_loop().time() - t0 < 10 and "tendencia_registro_failed" in caplog.text and "la pasada no acabo" not in caplog.text
    assert await filas(c) == [] and r.fallo == ts + 20 * SEG and pool.get_size() == pool.get_idle_size() == 1
    await c.execute("DROP TRIGGER lenta ON tendencia_giro")
    await c.execute("UPDATE reloj SET t=$1", ts + 80 * SEG)
    await r.vuelta_segura(pool, ajustes)
    tabla = await filas(c)
    assert {f["motivo"] for f in tabla} == {"tarde"} and dichos(tabla) >= {x for x in cambios(velas) if x[1] == ts}


def test_f5_los_limites_caben_en_la_cadencia():
    """La pasada cortada acaba dentro de su minuto: run_aligned_feed no se salta la vuelta siguiente."""
    R = tendencia_registro
    assert R.ESCRITURA_S < R.PASADA_S and R.PASADA_S + R.CORTE_S <= R.CADENCIA_S - R.DESFASE_S
    acaba = 1_800_000_000 + R.DESFASE_S + R.PASADA_S + R.CORTE_S - 0.001
    assert acaba + seconds_until_aligned_run(acaba, R.CADENCIA_S, R.DESFASE_S) == pytest.approx(1_800_000_000 + R.CADENCIA_S + R.DESFASE_S)


async def test_g_la_ruta_acude_al_registro_si_el_cambio_es_mas_viejo_que_las_velas(conn):  # noqa: F811
    """El precio solo sube en lo que hay guardado: no se ve ningun cambio. Lo da el registro si casa con el estado; si no, se dice."""
    dia = FIN.replace(hour=0)
    await planta(conn, "daily", [(dia - timedelta(days=80 - i), 101.4 + i + i % 3, 100.6 + i, 101 + i + i % 3 / 4) for i in range(81)])
    r = (await pide(conn, FIN, "1d"))["1d"]["D"]
    assert r["estado"] == "sube" and r["ultimo_cambio"] is None and r["velas_desde_el_cambio"] is None
    assert r["falta_ultimo_cambio"] == "en las 80 velas cerradas que hay no se ve ningún cambio de tendencia"
    pon = ("INSERT INTO tendencia_giro(symbol, marco, definicion, conocido_ts, version, vale, de, a, cierre, extremo, extremo_ts, motivo, logica) "
           "VALUES ($1, '1d', 'D', $2, $3, $4, $5, $6, 100, 80, $2::timestamptz - interval '9 days', $7, 'x')")
    t1, t2 = dia - timedelta(days=100), dia - timedelta(days=95)
    await conn.execute(pon, SOL, t1, 1, True, "baja", "sube", "tarde")
    r = (await pide(conn, FIN, "1d"))["1d"]["D"]
    assert r["ultimo_cambio"]["fuente"] == "registro" and r["ultimo_cambio"]["conocido_ts"] == T._iso(t1)
    assert r["velas_desde_el_cambio"] == 100 and r["ultimo_cambio"]["recorrido_pct"] == 25.0 and r["falta_ultimo_cambio"] is None
    await conn.execute(pon, SOL, t2, 1, True, "sube", "baja", "tarde")  # el ultimo apuntado va al otro lado: falta uno, no se sirve
    assert (await pide(conn, FIN, "1d"))["1d"]["D"]["ultimo_cambio"] is None
    await conn.execute(pon, SOL, t2, 2, False, "sube", "baja", "reparada")  # anulado: vuelve a valer el anterior
    assert (await pide(conn, FIN, "1d"))["1d"]["D"]["ultimo_cambio"]["conocido_ts"] == T._iso(t1)


async def test_h_solo_se_anade_y_ninguna_poda_la_toca():
    """En la tabla de verdad: UPDATE, DELETE y TRUNCATE se rechazan, y la poda diaria deja una fila de hace seis anos."""
    dsn = os.getenv("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    c = await asyncpg.connect(dsn)
    tr = c.transaction()
    await tr.start()
    try:
        await c.execute("INSERT INTO market_assets(base_asset) VALUES ('SOL') ON CONFLICT DO NOTHING")
        await c.execute("INSERT INTO symbols(symbol, base_asset) VALUES ($1, 'SOL') ON CONFLICT DO NOTHING", SOL)
        viejo = datetime(2020, 5, 1, tzinfo=UTC)
        pon = ("INSERT INTO tendencia_giro VALUES ($1, '1d', 'D', $2, 1, true, 'baja', $3, 100, 80, $2::timestamptz - interval '9 days', "
               "'tarde', 'x', $4)")
        await c.execute(pon, SOL, viejo, "sube", viejo + MIN)
        for sql in ("UPDATE tendencia_giro SET cierre=1", "DELETE FROM tendencia_giro", "TRUNCATE tendencia_giro"):
            with pytest.raises(asyncpg.ObjectNotInPrerequisiteStateError, match="append-only"):
                async with c.transaction():
                    await c.execute(sql)
        for a, escrito in (("baja", viejo), ("sube", viejo - SEG)):  # al mismo lado, o sabido antes del cierre
            with pytest.raises(asyncpg.CheckViolationError):
                async with c.transaction():
                    await c.execute(pon, SOL, viejo + timedelta(days=1), a, escrito)
        await apply_retention(c, 14, 30, 30, 2, 30)
        assert await c.fetchval("SELECT count(*) FROM tendencia_giro WHERE conocido_ts=$1", viejo) == 1
    finally:
        await tr.rollback()
        await c.close()
    linea = next(x for x in (RAIZ / "harness/checks/K104-tablas.tsv").read_text(encoding="utf-8").splitlines() if x.startswith("tendencia_giro\t"))
    assert linea.split("\t")[1:3] == ["escrito_at", "sin_poda"]


def test_i_corre_en_la_ingesta_fuera_de_lo_critico():
    texto = (RAIZ / "app/ingest.py").read_text(encoding="utf-8")
    assert texto.count("tendencias.vuelta_segura(") == 1
    extras = texto[texto.index("tendencias = tendencia_registro.Registro()") : texto.index("await wait_for_stop_or_lock_loss(")]
    assert "extras += (" in extras and "critical_tasks=tasks" in texto

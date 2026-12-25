"""CAP-9 · 3 y 4: el escritor del libro no se para por un COMMIT sin respuesta ni por un minuto malo, y la rejilla del fotografo no retrocede.

Con PostgreSQL de verdad. La regla de todas: lo que queda en la base es lo mismo que sin el fallo, o el minuto se declara."""

from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from cap9_util import Base, Corte
from lg1_mundo import corre

from app import libro as lb

VENUES = ("bybit_linear", "okx_swap")


def _salud() -> dict:
    return {"caidas": Counter(), "mal_formados": Counter(), "reconexiones": {}, "avisos": 0, "avisos_fallidos": 0}


def _libros(desde: float) -> list[lb.Libro]:
    out = []
    for v in VENUES:
        lib = lb.Libro(v, "BTC")
        lib.carga({D("81000.0"): D(1), D("80950.0"): D(2)}, {D("81000.1"): D(3), D("81100.0"): D(4)}, 1, int(desde * 1000), 0)
        lib.valida(desde)
        out.append(lib)
    return out


def _mundo(minutos: int, valido: bool = True, m: int | None = None):
    m = m or int(time.time()) // 60 * 60 - 7200
    libros, alm = _libros(m - 30.0), lb.Almacen(m)
    for g in range(m, m + 60 * minutos, lb.FOTO_S) if valido else ():
        for lib in libros:
            lib.ts_ms = lib.rx_ms = g * 1000
        lb.fotografia(libros, alm, g)
    if not valido:  # segundos y reconexiones, y ni una foto
        for lib in libros:
            lib.cob.cierra(m + 4.0)
            lib.invalida(m + 4.0, "la conexion se cerro", "disconnect")
    return m, libros, alm


async def _todo(c) -> dict:
    """Lo que queda en la base, sin el instante en que se escribio."""
    return {"fotos": [tuple(f) for f in await c.fetch("SELECT ts, venue, symbol, ts_libro, compra, venta FROM libro_foto ORDER BY 1, 2, 3")],
            "cobertura": [tuple(f) for f in await c.fetch("SELECT ts, venue, symbol, segundos, fotos, saltos, resincronizaciones, reconexiones "
                                                          "FROM libro_cobertura ORDER BY 1, 2, 3")],
            "huecos": [tuple(f) for f in await c.fetch("SELECT exchange, start_ts, end_ts, evidence_type, detection_reason FROM data_gap "
                                                       "WHERE feed='libro' ORDER BY 1, 2, 3")]}


async def _escribe(como: str | None, valido: bool, salta: int = 0, minutos: int = 3, estropea=None, m: int | None = None):
    async with Base() as base, Corte() as cable:
        pool = await cable.pool(base)
        m, libros, alm = _mundo(minutos, valido, m)
        salud = _salud()
        salud["reconexiones"] = {(v, m): 2 for v in VENUES}
        if estropea:
            estropea(alm, m)
        cable.arma(como, salta)
        vueltas = []
        for k in range(minutos + 2):
            vueltas.append(await lb.vuelca(pool, None, alm, libros, m + 60 * minutos + 3.0 + k, m, salud))
        assert cable.cortados == int(como is not None)
        todo = await _todo(base.conn)
        await pool.close()
        return todo, m, alm, vueltas


@pytest.mark.parametrize("valido", [True, False], ids=["con_fotos", "sin_ninguna_foto"])
@pytest.mark.parametrize("salta", [0, 1])
@pytest.mark.parametrize("como", ["antes", "despues"])
async def test_un_commit_cortado_deja_lo_mismo_que_uno_bueno(como, salta, valido):
    """Con fotos la clave chocaba; sin ellas la cobertura se sumaba dos veces y nadie lo veia."""
    bueno, m0, *_ = await _escribe(None, valido)
    todo, m, alm, vueltas = await _escribe(como, valido, salta, m=m0)
    assert todo == bueno and alm.proximo == m + 180 and vueltas.count(False) == 1
    assert len(todo["cobertura"]) == 6


async def test_la_parada_en_medio_del_commit_no_pierde_ni_repite_el_minuto():
    async with Base() as base, Corte() as cable:
        pool = await cable.pool(base)
        m, libros, alm = _mundo(2)
        cable.arma("colgado")
        t = asyncio.create_task(lb.vuelca(pool, None, alm, libros, m + 63.0, m, _salud()))
        await asyncio.wait_for(cable.visto.wait(), 10)
        t.cancel()  # SIGTERM: el servidor ya confirmo y nadie lo sabe
        await asyncio.sleep(0.2)
        cable.suelta.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(t, 10)
        assert alm.proximo == m
        assert await lb.vuelca(pool, None, alm, libros, m + 90.0, m, _salud(), apagando=True) is None
        filas = [(f["segundos"], f["fotos"]) for f in await base.conn.fetch("SELECT segundos, fotos FROM libro_cobertura ORDER BY ts, venue")]
        await asyncio.wait_for(pool.close(), 10)
    assert filas == [(60, 12), (60, 12), (30, 12), (30, 12)] or filas == [(60, 12), (60, 12), (30, 7), (30, 7)], filas


async def test_si_la_base_aun_no_ha_acabado_ni_se_repite_ni_se_da_por_escrito():
    async with Base() as base:
        pool = await base.pool()
        m, libros, alm = _mundo(1)
        otra = await pool.acquire()
        tr = otra.transaction()
        await tr.start()
        await lb.escribe_minuto(otra, alm, libros, m, m + 63.0, m, _salud())  # mandada, sin respuesta, y sigue abierta
        assert await lb.vuelca(pool, None, alm, libros, m + 64.0, m, _salud()) is False and alm.proximo == m
        await tr.commit()
        assert await lb.vuelca(pool, None, alm, libros, m + 65.0, m, _salud()) is None and alm.proximo == m + 60
        assert await base.conn.fetchval("SELECT count(*) FROM libro_foto") == 24
        await pool.release(otra)
        await pool.close()


@pytest.mark.parametrize("tirado", [False, True], ids=["el_que_toca", "uno_ya_tirado"])
async def test_una_transaccion_de_otra_base_no_se_lleva_minutos_buenos(tirado):
    """La base volvio a una copia de antes: el id de lo que se mando es de su futuro. Sin tirar nada mas que lo que ya no esta."""
    async with Base() as base:
        pool = await base.pool()
        m, libros, alm = _mundo(3)
        alm.tanteo = (m, "99999999999", 2, 24)
        if tirado:
            alm.descartados, alm.proximo = [m], m + 60
        assert await lb.vuelca(pool, None, alm, libros, m + 183.0, m, _salud()) is None and alm.proximo == m + 180
        todo = await _todo(base.conn)
        await pool.close()
    assert all(f[3:5] == (60, 12) for f in todo["cobertura"]) and len(todo["cobertura"]) == (4 if tirado else 6)
    assert [h[3] for h in todo["huecos"]] == (["queue_full"] * 2 if tirado else []) and not alm.descartados


def _repite_foto(*cuales: int):
    def estropea(alm, m):
        for k in cuales:
            alm.fotos[m + 60 * k].append(alm.fotos[m + 60 * k][0])
    return estropea


@pytest.mark.parametrize("malos", [(0,), (1,), (0, 1), (1, 2), (2,)])
async def test_un_minuto_malo_se_aparta_se_declara_y_los_demas_entran(malos):
    todo, m, alm, vueltas = await _escribe(None, True, minutos=4, estropea=_repite_foto(*malos))
    dentro = [k for k in range(4) if k not in malos]
    assert {int(f[0].timestamp()) - m for f in todo["cobertura"]} == {60 * k for k in dentro}
    assert all(f[3:5] == (60, 12) for f in todo["cobertura"]) and len(todo["fotos"]) == 24 * len(dentro)
    declarados = {(v, k) for v, a, b, *_ in todo["huecos"] for k in range((int(a.timestamp()) - m) // 60, (int(b.timestamp()) - m) // 60)}
    assert declarados == {(v, k) for v in VENUES for k in malos}
    assert all(h[3] == "source_failure" and "UniqueViolationError" in h[4] for h in todo["huecos"])
    assert False not in vueltas and not alm.corto and alm.proximo == m + 240


async def test_mientras_se_apartan_minutos_el_latido_lo_dice():
    """Antes el escritor se paraba y el latido lo decia a los 2 min; ahora sigue, y si los rechaza todos nadie lo veria."""
    async with Base() as base:
        pool = await base.pool()
        m, libros, alm = _mundo(3)
        salud, t = {**_salud(), "caidas": Counter()}, m + 183.0
        alm.escrito = t
        assert lb.estado(libros, alm, salud, t)[0] == "ok"
        _repite_foto(0, 1, 2)(alm, m)
        assert await lb.vuelca(pool, None, alm, libros, t, m, salud) is None and alm.proximo == m + 180
        await lb.vuelca(pool, None, alm, libros, t + 1, m, salud)
        alm.escrito = t + 121
        estado, detalle = lb.estado(libros, alm, salud, t + 121)
        assert estado == "degraded" and "escritor=aparta" in detalle
        alm.escrito = t + 123
        assert lb.estado(libros, alm, salud, t + 123)[0] == "ok"
        await pool.close()


async def test_el_ultimo_minuto_malo_tambien_se_declara_en_la_parada():
    async with Base() as base:
        pool = await base.pool()
        m, libros, alm = _mundo(1)
        _repite_foto(0)(alm, m)
        await lb.vuelca(pool, None, alm, libros, m + 59.0, m, _salud(), apagando=True)
        assert [f["evidence_type"] for f in await base.conn.fetch("SELECT evidence_type FROM data_gap WHERE feed='libro'")] == ["source_failure"] * 2
        await pool.close()


async def test_sin_particion_el_minuto_espera_y_no_se_tira():
    """Crearla es de otro servicio: no es culpa del minuto. Entra cuando la haya."""
    async with Base() as base:
        pool = await base.pool()
        m, libros, alm = _mundo(1)
        dia = datetime.fromtimestamp(m, UTC)
        hija = f"libro_foto_p{dia:%Y%m%d}"
        limites = await base.conn.fetchval("SELECT pg_get_expr(relpartbound, oid) FROM pg_class WHERE oid = to_regclass($1)", hija)
        await base.conn.execute(f"ALTER TABLE libro_foto DETACH PARTITION {hija}")
        for k in range(3):
            assert await lb.vuelca(pool, None, alm, libros, m + 63.0 + k, m, _salud()) is False
        assert alm.proximo == m and not alm.corto
        await base.conn.execute(f"ALTER TABLE libro_foto ATTACH PARTITION {hija} {limites}")
        assert await lb.vuelca(pool, None, alm, libros, m + 70.0, m, _salud()) is None
        assert await base.conn.fetchval("SELECT count(*) FROM libro_foto") == 24 and not await base.conn.fetchval("SELECT count(*) FROM data_gap")
        await pool.close()


async def test_el_minuto_que_entro_y_se_tiro_por_el_tope_no_se_declara(monkeypatch):
    """La base confirma, se pierde la respuesta y despues esta media hora sin contestar: el minuto se tira de la memoria, pero esta escrito."""
    monkeypatch.setattr(lb, "MINUTOS_TOPE", 2)
    async with Base() as base, Corte() as cable:
        pool = await cable.pool(base)
        m, libros, alm = _mundo(5)
        cable.arma("despues")
        assert await lb.vuelca(pool, None, alm, libros, m + 63.0, m, _salud()) is False

        class Caida:
            def acquire(self):
                raise ConnectionRefusedError

        assert await lb.vuelca(Caida(), None, alm, libros, m + 243.0, m, _salud()) is False
        assert alm.descartados == [m] and alm.proximo == m + 60
        assert await lb.vuelca(pool, None, alm, libros, m + 303.0, m, _salud()) is None
        todo = await _todo(base.conn)
        await pool.close()
    assert len(todo["cobertura"]) == 10 and all(f[3:5] == (60, 12) for f in todo["cobertura"]) and todo["huecos"] == []


# ------------------------------------------------------------------------------------------------ el reloj
def _corre_reloj(monkeypatch, paso: float, dura: float, vuelve: float | None = None):
    """El fotografo y vuelca() de verdad, con un salto del reloj a los 90,5 s (en la mitad del segundo minuto)."""
    m = int(time.time()) // 60 * 60 - 7200
    libros, alm, salud = _libros(m - 5.0), lb.Almacen(m), _salud()
    escritos, avisos = {}, []

    class Conn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

        def acquire(self):
            return self

        transaction = acquire

        async def fetchval(self, sql, *_a):
            return "1" if "current_xact" in sql else "aborted"

        async def executemany(self, _sql, filas):
            ts = [f[:3] for f in filas]
            assert len(set(ts)) == len(ts) and not set(ts) & {k for k in escritos if len(k) == 3}, "una foto repetida"
            escritos.update(dict.fromkeys(ts, 1))

        async def execute(self, sql, *a):
            if "INSERT INTO libro_cobertura" in sql:
                for ts, v, _s, seg, n, *_ in zip(*a, strict=True):
                    escritos[v, int(ts.timestamp()) - m] = (seg, n)
            elif "UPDATE libro_cobertura" in sql:
                for ts, menos in zip(a[0], a[1], strict=True):
                    for v in VENUES:
                        k = (v, int(ts.timestamp()) - m)
                        if k in escritos:
                            escritos[k] = (min(escritos[k][0], 60 - menos), escritos[k][1])
            elif "data_gap" in sql:
                avisos.append((a[0], int(a[4].timestamp()) - m, int(a[5].timestamp()) - m, a[6]))

    conn = Conn()

    async def principal(reloj):
        async def bolsa():
            while True:
                for lib in libros:
                    lib.ts_ms = lib.rx_ms = int(reloj.time() * 1000)
                await asyncio.sleep(0.1)

        async def escribe():
            while True:
                await asyncio.sleep(1)
                assert await lb.vuelca(conn, None, alm, libros, reloj.time(), m, salud) is not False

        tareas = [asyncio.create_task(x) for x in (lb.fotografo(libros, alm), bolsa(), escribe())]
        await asyncio.sleep(91.5)
        reloj.salta(paso)
        if vuelve is not None:
            await asyncio.sleep(vuelve)
            reloj.salta(-paso)
        await asyncio.sleep(dura)
        for t in tareas:
            assert not t.done() or t.exception() is None, t
        assert not any(t.done() for t in tareas)

    corre(lb, monkeypatch, m - 1.0, principal)
    monkeypatch.undo()
    cob = {k: v for k, v in escritos.items() if len(k) == 2}
    fotos = sorted(int(k[0].timestamp()) - m for k in escritos if len(k) == 3 and k[1] == VENUES[0])
    return cob, fotos, [a for a in avisos if a[0] == VENUES[0]]


@pytest.mark.parametrize("paso", [0.0, -1.0, -2.0, -5.0])
def test_un_paso_atras_pequeno_no_quita_ni_repite_nada(monkeypatch, paso):
    """El borde: hasta PASO_ATRAS_S se espera y no se dice."""
    cob, fotos, avisos = _corre_reloj(monkeypatch, paso, 150)
    assert [cob[VENUES[0], 60 * k] for k in range(3)] == [(60, 12)] * 3 and avisos == []
    assert fotos == list(range(0, fotos[-1] + 1, 5))


def test_uno_mayor_se_declara_en_el_minuto_que_aun_no_se_ha_escrito(monkeypatch):
    cob, fotos, avisos = _corre_reloj(monkeypatch, -6.0, 150)
    assert cob[VENUES[0], 60] == (54, 12) and cob[VENUES[1], 60] == (54, 12) and cob[VENUES[0], 0] == cob[VENUES[0], 120] == (60, 12)
    assert [a[1:3] for a in avisos] == [(60, 120)] and "retrocedio 6 s" in avisos[0][3]
    assert fotos == list(range(0, fotos[-1] + 1, 5))
    cob, _, avisos = _corre_reloj(monkeypatch, -30.0, 150)
    assert cob[VENUES[0], 60][0] == 30 and [a[1:3] for a in avisos] == [(60, 120)]


def test_un_paso_de_una_hora_se_dice_y_se_declara_entero_sin_esperar_a_que_pase(monkeypatch):
    """Los minutos ya escritos a los que vuelve el reloj dejan de decir 60 s; la declaracion sale en el acto y no una hora despues."""
    cob, fotos, avisos = _corre_reloj(monkeypatch, -3600.0, 30)
    assert cob[VENUES[0], 0] == (0, 12)  # escrito antes del paso: sus 60 s pasan otra vez
    (_, desde, hasta, motivo), = avisos
    assert (desde, hasta) == (-3540, 60) and re.search("retrocedio 360[01] s", motivo) and fotos[-1] == 55  # la del minuto 60 espera a escribirse
    cob, fotos, _ = _corre_reloj(monkeypatch, -3600.0, 3600 + 100)
    assert cob[VENUES[0], 60] == (29, 12) and cob[VENUES[0], 120] == (60, 12)  # y despues sigue solo, desde el segundo 91
    assert fotos == list(range(0, fotos[-1] + 1, 5))


def test_si_el_reloj_vuelve_antes_el_fotografo_vuelve_con_el(monkeypatch):
    """Una hora atras y a los 20 s otra vez en su sitio: no se queda dormido la hora entera."""
    _, fotos, _ = _corre_reloj(monkeypatch, -3600.0, 120, vuelve=20.0)
    assert fotos[-1] == 175 and [b - a for a, b in zip(fotos, fotos[1:], strict=False) if b - a > 5] == [25]


def test_un_paso_adelante_sigue_declarandose_como_antes(monkeypatch):
    cob, fotos, avisos = _corre_reloj(monkeypatch, 30.0, 150)
    assert cob[VENUES[0], 60][0] < 60 and [a[1:3] for a in avisos if a[1] == 60] == [(60, 120)] and len(set(fotos)) == len(fotos)


async def test_con_el_reloj_atras_y_la_base_sana_el_guardian_no_reinicia(monkeypatch):
    """Nada que cerrar hasta que vuelva: la base contesta, y eso es progreso. Con la base muda, no."""
    for contesta in (True, False):
        async def sonda(*_a, _c=contesta):
            return _c
        llamadas = []
        monkeypatch.setattr(lb, "base_contesta", sonda)
        alm = lb.Almacen(time.time() + 3600)
        guardia = type("G", (), {"progreso": lambda _s: llamadas.append("progreso"), "intento": lambda _s, *a: llamadas.append(a)})()  # noqa: B023
        t = asyncio.create_task(lb.escritor(None, None, alm, [], time.time(), _salud(), guardia))
        await asyncio.sleep(1.3)
        t.cancel()
        assert llamadas == (["progreso"] if contesta else [])


async def test_lo_que_declara_el_paso_atras_cuadra_en_la_base():
    """La prueba que hace K04: ningun minuto con hueco dice 60 s. Y con el COMMIT cortado no se declara dos veces."""
    for como in (None, "antes", "despues"):
        async with Base() as base, Corte() as cable:
            pool = await cable.pool(base)
            m, libros, alm = _mundo(3)
            assert await lb.vuelca(pool, None, alm, libros, m + 183.0, m, _salud()) is None
            lb.repetido(alm, m + 30.0, m + 181.0)
            cable.arma(como)
            for k in range(3):
                await lb.vuelca(pool, None, alm, libros, m + 183.0 + k, m, _salud())
            c = base.conn
            assert [f["segundos"] for f in await c.fetch("SELECT segundos FROM libro_cobertura WHERE venue=$1 ORDER BY ts", VENUES[0])] == [30, 0, 0]
            huecos = await c.fetch("SELECT exchange, start_ts, end_ts, evidence_type FROM data_gap ORDER BY 1")
            assert [(h["exchange"], int(h["start_ts"].timestamp()) - m, int(h["end_ts"].timestamp()) - m) for h in huecos] == [(v, 0, 180) for v in VENUES]
            assert set(alm.corto) == {m + 180}  # el que aun no se ha escrito lo lleva al escribirse
            await pool.close()

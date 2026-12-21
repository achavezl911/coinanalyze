"""L9. El cierre solo puntua con todos sus importes y se revisa al recuperar la lectura."""

import asyncio
import json
import os
from unittest.mock import AsyncMock

import asyncpg
import pytest
from test_bot import base  # noqa: F401
from test_bot_r3 import ENTORNO, _mundo, _op, _pos
from test_bot_r4 import M, _t0, _tic
from test_bot_r7 import _FallaCierre

from app.bot.servicio import Bot
from app.bot.vidas import ESPERA_MS, HORIZONTE_MS, Libro

HORA = 60 * M
T = 1797200000000


def test_cierre_sin_importe_no_se_puntua():
    t = 1797200000000
    libro = Libro()
    libro.lee(t, [dict(clave="SOLUSDT:Buy", cantidad=1, entrada=100, actualizada=t)])
    libro.decide(t)
    libro.fila(dict(orden="o1", symbol="SOLUSDT", b=t+20000, h=t+40000,
                    e=100, x=103, q=1, pnl=None))
    libro.lee(t+60000, [])
    libro.decide(t+60000)
    fin = t+60000+ESPERA_MS
    libro.lee(fin, [])
    [(_, cierre)] = libro.decide(fin)["resultados"]
    assert cierre["ordenes"] == ["o1"]
    assert cierre["pnl"] is None, cierre


def hay_correccion(horas):
    t = 1797200000000
    libro = Libro()
    libro.lee(t, [dict(clave="SOLUSDT:Buy", cantidad=1, entrada=100, actualizada=t)])
    libro.decide(t)

    def fila(orden, ms):
        return dict(orden=orden, symbol="SOLUSDT", b=t+ms-10000, h=t+ms+10000,
                    e=100, x=103, q=1, pnl=2.88)

    libro.fila(fila("o1", 50000))
    libro.lee(t+60000, [])
    libro.decide(t+60000)
    libro.lee(t+2400000, [])
    [(vida, res)] = libro.decide(t+2400000)["resultados"]
    assert res["pnl"] == 2.88
    ahora = t+horas*3600000
    libro.lee(ahora, [])
    libro.fila(fila("o2", 30000))
    cambios = libro.decide(ahora)["correcciones"]
    return any(i == vida and c["pnl"] is None for i, c in cambios)


def test_no_olvida_tardia_despues_de_una_caida_de_un_dia():
    assert hay_correccion(23)
    assert hay_correccion(25)


def _fila(orden, b, pnl, q=1):
    return dict(orden=orden, symbol="SOLUSDT", b=T+b, h=T+b+20_000, e=100, x=103, q=q, pnl=pnl)


def _cerrada(*filas):
    libro = Libro()
    libro.lee(T, [dict(clave="SOLUSDT:Buy", cantidad=1, entrada=100, actualizada=T)])
    libro.decide(T)
    for f in filas:
        libro.fila(f)
    for t in range(T + M, T + M + ESPERA_MS + 1, M):
        libro.lee(t, [])
        r = libro.decide(t)
    [(vida, res)] = r["resultados"]
    return libro, vida, res, t


@pytest.mark.parametrize("exceso", [0, 1])
def test_horizonte_desde_el_fin_inclusivo_incluso_al_reiniciar(exceso):
    libro, vida, res, _ = _cerrada(_fila("fin", 40_000, 2.88))
    assert res["pnl"] == 2.88
    guardado = json.loads(json.dumps({"libro": libro.estado()}))
    libro, avisos = Libro.desde(guardado, {}, [])
    assert avisos == []
    ahora = T + 40_000 + HORIZONTE_MS + exceso
    libro.lee(ahora, [])
    tardia = _fila("tardia", 20_000, 2.88)
    libro.fila(tardia)
    cambios = libro.decide(ahora)["correcciones"]
    if exceso:
        assert cambios == []
    else:
        assert len(cambios) == 1
        [(i, c)] = cambios
        assert i == vida and c["pnl"] is None and c["pnl_antes"] == 2.88
        assert c["orden"] == "tardia"
    libro.fila(tardia)
    assert libro.decide(ahora)["correcciones"] == []


def test_sin_ceguera_se_conserva_el_limite_de_un_dia():
    libro, _, _, t = _cerrada(_fila("fin", 40_000, 2.88))
    for ahora in range(t + M, T + 25 * HORA, M):
        libro.lee(ahora, [])
    libro.fila(_fila("tardia", 20_000, 2.88))
    assert libro.decide(ahora)["correcciones"] == []


def test_dos_importes_ausentes_solo_corrige_al_llegar_el_ultimo():
    a, b = _fila("o-a", 20_000, None, .5), _fila("o-b", 40_000, None, .5)
    libro, vida, res, t = _cerrada(b, a)
    assert res["pnl"] is None and "o-a" in res["nota"] and "o-b" in res["nota"]
    libro.fila(a | {"pnl": 1.5})
    assert libro.decide(t + M)["correcciones"] == []
    libro.fila(b | {"pnl": 1.25})
    [(i, c)] = libro.decide(t + 2 * M)["correcciones"]
    assert i == vida and c["pnl"] == 2.75 and c["pnl_antes"] is None
    assert c["orden"] == "o-b"
    libro.fila(b | {"pnl": 1.25})
    assert libro.decide(t + 3 * M)["correcciones"] == []


def test_una_contradiccion_invalida_tambien_el_cierre_por_completar():
    f = _fila("fin", 40_000, None)
    libro, _, res, t = _cerrada(f)
    assert res["pnl"] is None
    libro.fila(_fila("otra", 20_000, 2.88))
    assert libro.decide(t + M)["correcciones"] == []
    libro.fila(f | {"pnl": 2.88})
    assert libro.decide(t + 2 * M)["correcciones"] == []


@pytest.mark.parametrize("veredicto", ["A FAVOR", "EN CONTRA"])
async def test_parcial_vacio_se_concilia_sin_reescribir_ni_repetir(base, monkeypatch, veredicto):  # noqa: F811
    t, ops, cuenta = _t0(), [], {}
    bot = Bot(ENTORNO, base, _mundo([[_pos(110000, t)], []], ops, cuenta, veredicto))
    await _tic(bot, monkeypatch, t)
    parcial = _op("parcial", 110000, 110500, "", t + 30_000) | {"closedSize": "0.002"}
    final = _op("final", 110000, 109500, -1, t + 50_000) | {"closedSize": "0.002"}
    ops.extend([final, parcial])
    await _tic(bot, monkeypatch, t + M)
    fin = t + M + ESPERA_MS
    await _tic(bot, monkeypatch, fin)
    sql = "SELECT pnl_usd, acierto, detalle FROM bot_evaluacion WHERE tipo = 'cierre' ORDER BY ts"
    [primera] = await base.fetch(sql)
    assert tuple(primera[:2]) == (None, None)
    detalle = json.loads(primera["detalle"])
    assert detalle["ordenes"] == ["parcial", "final"] and "parcial" in detalle["nota"]
    assert detalle["medicion"]["acierto_decide"] is None
    assert (await bot.cifras_semana())["evaluaciones"]["puntuadas"] == 0
    assert any(s.startswith("CERRADA") and "sin puntuar" in s for s in cuenta["textos"])

    # Reinicio antes del siguiente latido periodico. La misma orden vuelve con importe y falla el primer INSERT.
    otro = Bot(ENTORNO, _FallaCierre(base, [True]), _mundo([[]], ops, cuenta))
    await otro.carga()
    parcial["closedPnl"] = "1.000001"
    ops.append(dict(parcial))
    ahora = fin + 25 * HORA
    await _tic(otro, monkeypatch, ahora)
    assert await base.fetch(sql) == [primera] and len(otro.correcciones_pendientes) == 1
    await otro.latido()
    ultimo = Bot(ENTORNO, base, _mundo([[]], ops, cuenta))
    await ultimo.carga()
    await _tic(ultimo, monkeypatch, ahora + M)
    await _tic(ultimo, monkeypatch, ahora + HORA)
    original, corregida = await base.fetch(sql)
    assert original == primera
    assert corregida["pnl_usd"] == pytest.approx(0.000001)
    assert corregida["acierto"] is (veredicto == "A FAVOR")
    d = json.loads(corregida["detalle"])
    assert d["correccion"] == {"orden": "parcial", "pnl_antes": None}
    assert d["medicion"]["acierto_decide"] is True
    assert await base.fetchval("SELECT pnl_usd IS NULL FROM bot_operacion WHERE orden = 'parcial'")
    assert (await ultimo.cifras_semana())["evaluaciones"]["puntuadas"] == 1
    [mensaje] = [s for s in cuenta["textos"] if s.startswith("CORRECCION")]
    assert "sin puntuar ->" in mensaje and not ultimo.correcciones_pendientes
    # Incluso despues del reintento, otra orden puede contradecir el volumen que se acaba de puntuar.
    ops.append(_op("otra", 110000, 110500, 1.5, t + 25_000))
    await _tic(ultimo, monkeypatch, ahora + 2 * HORA)
    assert [tuple(r[:2]) for r in await base.fetch(sql)] == [(None, None), tuple(corregida[:2]), (None, None)]


async def test_dos_instancias_una_sola_correccion(base):  # noqa: F811
    i = "SOLUSDT:Buy:1797200000000"
    await base.execute("INSERT INTO bot_evaluacion (tipo, posicion, veredicto, pnl_usd, acierto)"
                       " VALUES ('cierre', $1, 'A FAVOR', 2.88, true)", i)
    c = dict(id=i, orden="tardia", ordenes=["fin", "tardia"], pnl_antes=2.88, pnl=None, nota="ambigua")
    ajustes = {"search_path": await base.fetchval("SHOW search_path")}
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=2, max_size=2, server_settings=ajustes) as pool:
        bots = [Bot({}, pool, None) for _ in range(2)]
        await asyncio.gather(*(bot.correccion("k", c) for bot in bots))
        assert await base.fetchval("SELECT count(*) FROM bot_evaluacion WHERE detalle ? 'correccion'") == 1


def test_importe_antes_de_la_espera_y_cero_real():
    f = _fila("fin", 40_000, None) | {"x": 100}
    libro, _, res, t = _cerrada(f, f | {"pnl": 1.25}, f)
    assert res["pnl"] == 1.25 and res["nota"] is None
    assert libro.decide(t + M)["correcciones"] == []
    libro, _, res, t = _cerrada(f)
    assert res["pnl"] is None
    libro.fila(f | {"pnl": 0.0})
    [(_, correccion)] = libro.decide(t + M)["correcciones"]
    assert correccion["pnl"] == 0.0
    assert libro.decide(t + M)["correcciones"] == []


@pytest.mark.parametrize("solo_cierres", [False, True])
async def test_orden_contradictoria_tras_25_h_retira_la_cifra_una_vez(base, monkeypatch, solo_cierres):  # noqa: F811
    t, ops, cuenta = _t0(), [], {}
    bot = Bot(ENTORNO, base, _mundo([[_pos(110000, t)], []], ops, cuenta))
    await _tic(bot, monkeypatch, t)
    ops.append(_op("total", 110000, 110500, 1.5, t + 50_000))
    await _tic(bot, monkeypatch, t + M)
    fin = t + M + ESPERA_MS
    await _tic(bot, monkeypatch, fin)
    sql = "SELECT pnl_usd, acierto, detalle->'correccion'->>'orden' FROM bot_evaluacion WHERE tipo = 'cierre' ORDER BY ts"
    assert [tuple(r) for r in await base.fetch(sql)] == [(1.5, True, None)]
    if solo_cierres:  # siguen entrando posiciones, pero falla la consulta de cierres
        bot.bybit.get = AsyncMock(return_value={"retCode": 10016})
        await bot.operaciones()
        for ahora in range(fin + M, fin + 25 * HORA, M):
            bot.libro.lee(ahora, [])
    await bot.latido()
    otro = Bot(ENTORNO, base, _mundo([[]], ops, cuenta))
    await otro.carga()
    ops.extend([_op("tardia", 110000, 110500, 1.5, t + 30_000)] * 2)
    await _tic(otro, monkeypatch, fin + 25 * HORA)
    await _tic(otro, monkeypatch, fin + 26 * HORA)
    assert [tuple(r) for r in await base.fetch(sql)] == [(1.5, True, None), (None, None, "tardia")]
    assert sum(s.startswith("CORRECCION") for s in cuenta["textos"]) == 1
    assert (await otro.cifras_semana())["evaluaciones"]["puntuadas"] == 0

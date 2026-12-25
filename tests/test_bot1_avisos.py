"""BOT-1 (OJO5-02, Z1-03): el aviso del stop y el de la liquidacion son de una VIDA. PostgreSQL y el Bot de verdad."""

import json
import time

import httpx
import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401

from app.bot import al_dia, vidas


def _t0():
    return int(time.time() * 1000) // M * M - 240 * M


async def _bot(db, mundo):
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    return bot


def _del_stop(mundo):
    return [x for x in mundo.textos if "del stop" in x]


def _op(orden, ms, entrada=150):
    return {"symbol": "SOLUSDT", "orderId": orden, "side": "Sell", "closedSize": "3", "avgEntryPrice": str(entrada), "avgExitPrice": "148",
            "closedPnl": "-6.0", "leverage": "50", "createdTime": str(ms), "updatedTime": str(ms)}


@pytest.mark.parametrize("reinicios", [(), (3,), (2, 3, 4, 5)])
async def test_la_misma_vida_no_lo_repite_aunque_cambie_su_updated_time(base, monkeypatch, reinicios):  # noqa: F811
    """El funding y un cierre parcial mueven updatedTime (y el tamano) sin cambiar de vida: un aviso, con reinicios en medio."""
    t, mundo = _t0(), Mundo([])
    bot = await _bot(base, mundo)
    for n in range(1, 7):
        mundo.posiciones = [pos(150, t + (n - 1) * M, marca=148.1, stop=148, cantidad="3" if n < 4 else "2")]
        if n in reinicios:
            bot = await _bot(base, mundo)
        await tic(bot, monkeypatch, t + n * M)
    assert len(_del_stop(mundo)) == 1


@pytest.mark.parametrize("reinicio", [False, True])
async def test_reabierta_a_los_diez_minutos_avisa_aunque_el_libro_la_crea_la_misma(base, monkeypatch, reinicio):  # noqa: F811
    """Cierra en el stop y diez minutos despues entra otra a la misma entrada, antes de los 35 min de espera de closed-pnl: el
    libro no la parte (S4), pero falto de cuatro lecturas seguidas o mas y para un aviso es otra posicion."""
    t, mundo = _t0(), Mundo([pos(150, _t0(), marca=148.1, stop=148)])
    bot = await _bot(base, mundo)
    await tic(bot, monkeypatch, t + M)
    mundo.posiciones = []
    mundo.ops.append(_op("o1", t + M + 30_000))
    for n in range(2, 11):
        await tic(bot, monkeypatch, t + n * M)
    await bot.latido()
    bot = await _bot(base, mundo) if reinicio else bot
    mundo.posiciones = [pos(150, t + 10 * M + 30_000, marca=148.1, stop=148)]
    for n in range(11, 14):
        await tic(bot, monkeypatch, t + n * M)
    assert len(_del_stop(mundo)) == 2


async def test_una_lista_vacia_falsa_no_lo_repite(base, monkeypatch):  # noqa: F811
    t = _t0()
    mundo = Mundo([])
    bot = await _bot(base, mundo)
    for n in range(1, 30):
        mundo.posiciones = [] if n in (5, 6, 7) or 15 <= n < 21 else [pos(150, t, marca=148.1, stop=148)]
        await tic(bot, monkeypatch, t + n * M)
    assert len(_del_stop(mundo)) == 1  # tambien tras seis vacias seguidas: vuelve con el mismo updatedTime


async def test_telegram_rechaza_el_de_la_segunda_vida_y_sale_una_vez(base, monkeypatch):  # noqa: F811
    t, mundo = _t0() - 24 * 60 * M, Mundo([])
    bot = await _bot(base, mundo)
    mundo.posiciones = [pos(150, t, marca=148.1, stop=148)]
    await tic(bot, monkeypatch, t + M)
    mundo.posiciones = []
    mundo.ops.append(_op("o1", t + M + 30_000))
    for n in range(2, 45):
        await tic(bot, monkeypatch, t + n * M)
    malas = [httpx.Response(502), httpx.Response(429, json={"parameters": {"retry_after": 1}})]
    mundo.falla.append(lambda ruta, r: malas.pop() if malas and b"del stop" in r.content else None)
    t += 60 * M
    for n in range(1, 8):
        mundo.posiciones = [pos(150, t, marca=148.1, stop=148)]
        await tic(bot, monkeypatch, t + n * M)
    assert not malas and len(_del_stop(mundo)) == 2


@pytest.mark.parametrize("con_hora", [True, False])
async def test_primer_arranque_con_las_filas_de_la_version_de_antes(base, monkeypatch, con_hora):  # noqa: F811
    """Un despliegue con la posicion abierta y su aviso dado por la version de antes: no se repite. Con la fila que esa version
    escribe (la posicion entera, con `actualizada`) y con una que no la lleve, que se fecha por su `ts`."""
    t = _t0()
    mundo = Mundo([pos(150, t, marca=148.1, stop=148)])
    bot = await _bot(base, mundo)
    await tic(bot, monkeypatch, t + M)
    await bot.latido()
    d = json.loads(await base.fetchval("SELECT detalle FROM bot_evento WHERE tipo = 'stop'"))
    await base.execute("ALTER TABLE bot_evento DISABLE TRIGGER USER")
    await base.execute("DELETE FROM bot_evento WHERE tipo = 'stop'")
    await base.execute("UPDATE bot_estado SET estado = estado - 'cierres_dichos' - 'centinela_desde'")
    if not con_hora:
        del d["entradas"]["posicion"]["actualizada"]
    await base.execute("INSERT INTO bot_evento (tipo, symbol, enviada, detalle, ts) VALUES ('stop', 'SOLUSDT', true, $1::jsonb,"
                       " to_timestamp($2::bigint / 1000.0))", json.dumps(d), t + M)
    mundo.cuenta["textos"].clear()
    bot = await _bot(base, mundo)
    for n in range(2, 6):
        await tic(bot, monkeypatch, t + n * M)
    assert _del_stop(mundo) == []


def _libro(*runs, ausente=None):
    lib = vidas.Libro()
    lib.claves["S:Buy"] = {"runs": [list(r) for r in runs], "ausente": ausente}
    return lib


def test_inicio_de_la_vida():
    def run(u, i, vacias=None):
        return [u + 5, u + 60_005, 1.0, 150.0, u, u, i, [u - 9, vacias, None, None] if vacias else None, None]
    assert al_dia.inicio_vida(vidas.Libro(), "S:Buy") is None  # ausente
    assert al_dia.inicio_vida(_libro(run(1000, "S:Buy:1000")), "S:Buy") == 1000
    assert al_dia.inicio_vida(_libro(run(1000, "S:Buy:1000"), run(5000, "S:Buy:5000")), "S:Buy") == 5000
    assert al_dia.inicio_vida(_libro(run(1000, "S:Buy:1000"), run(5000, "S:Buy:1000", 3)), "S:Buy") == 1000  # tres pueden ser falsas
    assert al_dia.inicio_vida(_libro(run(1000, "S:Buy:1000"), run(5000, "S:Buy:1000", 4)), "S:Buy") == 5000  # cuatro, no (S3)
    assert al_dia.inicio_vida(_libro(run(1000, "S:Buy:1000"), run(5000, "S:Buy:1000", 4), run(9000, "S:Buy:1000")), "S:Buy") == 5000
    assert al_dia.inicio_vida(_libro(run(1000, None)), "S:Buy") is None  # leida y aun sin decidir
    assert al_dia.inicio_vida(_libro(run(1000, "S:Buy:1000"), ausente=[1, 2, 1, None]), "S:Buy") is None


@pytest.mark.parametrize("u, vale", [(4999, False), (5000, True), (5001, True)])
def test_borde_exacto_entre_dos_vidas(u, vale):
    bot = sv.Bot(ENTORNO, None, None)
    bot.libro = _libro([5005, 65_005, 1.0, 150.0, 5000, 5000, "S:Buy:5000", None, None])
    bot.da_por_avisado({"clave": "S:Buy", "actualizada": u}, "x", "stop")
    assert bot.ya_avisado({"clave": "S:Buy"}, "x", "stop") is vale and not bot.ya_avisado({"clave": "S:Buy"}, "y", "stop")


def test_avisos_dados_repetidos_desordenados_y_sin_hora():
    filas = [("a", "stop", "900", 1), ("a", "stop", "300", 2), ("b", "stop", None, 77), (None, "stop", "5", 5), ("c", "stop", "x1", 8)]
    assert al_dia.avisos_dados(filas) == {("a", "stop"): 900, ("b", "stop"): 77, ("c", "stop"): 8}


async def test_ojo5_13_las_dos_abiertas_van_en_una_sola_llamada_y_se_nombran(base, monkeypatch):  # noqa: F811
    from test_ojo5_13 import _rafaga
    textos, pedidos = await _rafaga(base, monkeypatch, ["Buy", "Sell"])
    assert [x.split("\n")[0] for x in textos] == ["ESCALADO SOLUSDT LARGO y CORTO (propuesta, no orden):"] and len(pedidos) == 1
    assert "SOLUSDT:Buy" in pedidos[0] and "SOLUSDT:Sell" in pedidos[0]


@pytest.mark.parametrize("lado, dice", [("Buy", "LARGO"), ("Sell", "CORTO")])
async def test_ojo5_13_un_stop_cerca_con_las_dos_abiertas_dice_de_cual_es(base, monkeypatch, lado, dice):  # noqa: F811
    t = _t0()
    mundo = Mundo([pos(150, t, stop=140 if x == "Buy" else 160, marca=150 if x != lado else (140.5 if x == "Buy" else 159.5), lado=x)
                   for x in ("Buy", "Sell")])
    bot = await _bot(base, mundo)
    por_hacer = []  # de una en una: aqui todas las tareas comparten la unica conexion de la prueba
    monkeypatch.setattr(bot, "lanza", lambda coro, _nombre: por_hacer.append(coro))
    await tic(bot, monkeypatch, t + M)
    for coro in por_hacer:
        await coro
    assert [x.split("\n")[0] for x in mundo.textos if x.startswith("ESCALADO")] == [f"ESCALADO SOLUSDT {dice} (propuesta, no orden):"]

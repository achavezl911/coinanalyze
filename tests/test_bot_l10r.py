"""L10-R. La lectura de closed-pnl no se queda atascada: ni en una pagina que nunca trae lista, ni en una cadena de cursores
sin fin; y ningun latido borra un error de esa lectura antes de que una pasada llegue al final."""

import asyncio
import logging

import pytest
from test_bot import base  # noqa: F401
from test_bot_l10 import _estado, _filas, _pagina
from test_bot_r3 import ENTORNO, _mundo
from test_bot_r4 import M, _t0, _tic

from app.bot import servicio as sv

SIN_LISTA = {"retCode": 0, "result": {}}


class Bolsa:
    """closed-pnl por cursor sobre la bolsa de mentira de test_bot_r3: `paginas` {cursor: respuesta}, `fallos` {cursor:
    cuantas veces vuelve sin lista}. Apunta los cursores pedidos y las esperas del bot."""

    def __init__(self, monkeypatch, paginas, fallos=None):
        self.paginas, self.fallos = paginas, dict(fallos or {})
        self.pedidos, self.esperas, self.al_esperar = [], [], None

        async def duerme(s):
            self.esperas.append(s)
            if self.al_esperar:
                raise self.al_esperar
        monkeypatch.setattr(sv.asyncio, "sleep", duerme)

    def bot(self, db):
        bot = sv.Bot(ENTORNO, db, _mundo([[]], [], {}))
        get = bot.bybit.get

        async def lee(ruta, **kw):
            if not ruta.endswith("/closed-pnl"):
                return await get(ruta, **kw)
            assert "startTime" not in kw and kw["limit"] == 100
            c = kw.get("cursor")
            self.pedidos.append(c)
            if self.fallos.get(c, 0) > 0:
                self.fallos[c] -= 1
                return SIN_LISTA
            return self.paginas(c) if callable(self.paginas) else self.paginas[c]
        bot.bybit.get = lee
        return bot


def _tres(t):
    """Tres paginas de dos ordenes; cada una repite ademas la ultima de la anterior (Bybit corre la lista si cierra otra)."""
    return {None: _pagina(_filas(t, 0, 2), "dos"), "dos": _pagina(_filas(t, 1, 4), "tres"), "tres": _pagina(_filas(t, 3, 6))}


async def _registradas(db) -> list:
    """Las ordenes de la base; su lectura cruda sale una sola vez por orden (nada se registra dos veces)."""
    ordenes = sorted(int(r[0]) for r in await db.fetch("SELECT orden FROM bot_operacion"))
    crudas = sorted(int(r[0]) for r in await db.fetch("SELECT detalle->>'orderId' FROM bot_crudo WHERE tipo = 'fila'"))
    assert crudas == ordenes
    return ordenes


def _abiertos(errores: dict) -> list:
    return [x["texto"] for x in errores.values() if x["op"] == "closed-pnl" and not x["resuelto"]]


# ---------------------------------------------------------------------------------------------- a. la pagina sin lista
UNA = [None, "dos", "tres"]


@pytest.mark.parametrize("donde, veces, tics", [
    # la primera no tiene cursor: se pide otra vez en el tic siguiente, como siempre
    (None, 1, [[None], UNA]),
    (None, 3, [[None], [None], [None], UNA]),
    ("dos", 1, [[None, "dos", "dos", "tres"]]),
    ("dos", 2, [[None, "dos", "dos", "dos", "tres"]]),
    ("dos", 3, [[None, "dos", "dos", "dos"], UNA]),  # a la tercera, desde la primera
    ("dos", 4, [[None, "dos", "dos", "dos"], [None, "dos", "dos", "tres"]]),
    ("tres", 1, [[None, "dos", "tres", "tres"]]),
    ("tres", 2, [[None, "dos", "tres", "tres", "tres"]]),
    ("tres", 3, [[None, "dos", "tres", "tres", "tres"], UNA]),
])
async def test_una_pagina_sin_lista_se_pide_tres_veces_y_luego_desde_la_primera(base, monkeypatch, donde, veces, tics):  # noqa: F811
    t = _t0()
    bolsa = Bolsa(monkeypatch, _tres(t), {donde: veces})
    bot = bolsa.bot(base)
    for n, pedidos in enumerate(tics):
        bolsa.pedidos.clear()
        bolsa.esperas.clear()
        await _tic(bot, monkeypatch, t + n * M)
        assert bolsa.pedidos == pedidos
        assert bolsa.esperas == [15] * sum(a == b for a, b in zip(pedidos, pedidos[1:], strict=False))
        ultimo = n == len(tics) - 1
        assert bot.libro.sin_cierres is not ultimo
        assert bool(_abiertos((await _estado(base))["errores"])) is not ultimo
    assert await _registradas(base) == list(range(6)) and len(bot.libro.ordenes) == 6


async def test_una_pagina_que_nunca_trae_lista_no_se_pide_sola_para_siempre(base, monkeypatch, caplog):  # noqa: F811
    t = _t0()
    bolsa = Bolsa(monkeypatch, _tres(t), {"dos": 10**6})
    bot = bolsa.bot(base)
    with caplog.at_level(logging.INFO, "app.bot"):
        for n in range(5):
            await _tic(bot, monkeypatch, t + n * M)
    assert bolsa.pedidos == [None, "dos", "dos", "dos"] * 5
    assert bolsa.esperas == [15, 15] * 5
    lineas = [r.getMessage() for r in caplog.records if "closed-pnl" in r.getMessage()]
    assert sum("vuelve a la primera" in x for x in lineas) == 5 and len(lineas) == 10  # una al empezar y una al volver
    assert await _registradas(base) == [0, 1]
    estado = await _estado(base)
    assert _abiertos(estado["errores"]) == ["closed-pnl: pagina ilegible"] and estado["libro"]["sin_cierres"]
    # vuelve a traerla: la pasada termina, con todas
    bolsa.fallos.clear()
    await _tic(bot, monkeypatch, t + 5 * M)
    assert await _registradas(base) == list(range(6)) and not _abiertos((await _estado(base))["errores"])


async def test_dos_paginas_que_tropiezan_no_alargan_el_tic_mas_de_dos_esperas(base, monkeypatch):  # noqa: F811
    """La espera retrasa la siguiente lectura de position/list, y con ella los avisos de stop: como mucho 30 s por tic."""
    t = _t0()
    bolsa = Bolsa(monkeypatch, _tres(t), {"dos": 2, "tres": 2})
    bot = bolsa.bot(base)
    await _tic(bot, monkeypatch, t)
    assert bolsa.pedidos == [None, "dos", "dos", "dos", "tres"] and bolsa.esperas == [15, 15]
    assert (await _estado(base))["cursor_cierres"] == "tres"
    await _tic(bot, monkeypatch, t + M)  # y las veces seguidas de «tres» siguen contando
    assert bolsa.pedidos[5:] == ["tres", "tres"] and bolsa.esperas == [15, 15, 15]
    assert await _registradas(base) == list(range(6)) and not bot.libro.sin_cierres


@pytest.mark.parametrize("cursor", ["dos", "tres"])
async def test_reinicio_mientras_espera_a_pedirla_otra_vez(base, monkeypatch, cursor):  # noqa: F811
    t = _t0()
    bolsa = Bolsa(monkeypatch, _tres(t), {cursor: 4})
    bolsa.al_esperar = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await _tic(bolsa.bot(base), monkeypatch, t)
    bolsa.al_esperar = None
    bolsa.pedidos.clear()
    otro = bolsa.bot(base)
    await otro.carga()
    await _tic(otro, monkeypatch, t + M)
    assert bolsa.pedidos == [cursor] * 3 and otro.cursor_cierres is None
    await _tic(otro, monkeypatch, t + 2 * M)
    assert bolsa.pedidos[3:] == UNA
    assert await _registradas(base) == list(range(6)) and not otro.libro.sin_cierres


async def test_una_fila_ilegible_no_es_una_pagina_sin_lista(base, monkeypatch):  # noqa: F811
    """La pagina trae su lista y una fila sin orden: se repite en el tic siguiente, sin esperas y sin perder el cursor."""
    t = _t0()
    paginas = _tres(t)
    mala = paginas["dos"]
    paginas["dos"] = _pagina([_filas(t, 2, 3)[0] | {"orderId": ""}], "tres")
    bolsa = Bolsa(monkeypatch, paginas)
    bot = bolsa.bot(base)
    for n in range(4):
        await _tic(bot, monkeypatch, t + n * M)
    assert bolsa.pedidos == [None] + ["dos"] * 4 and not bolsa.esperas and bot.cursor_cierres == "dos"
    paginas["dos"] = mala
    await _tic(bot, monkeypatch, t + 4 * M)
    assert await _registradas(base) == list(range(6))


# ------------------------------------------------------------------------------------------ b. la cadena sin fin
def _cadena(t, total=None):
    """Una orden por pagina y un cursor distinto en cada una; con `total`, la ultima no lleva cursor."""
    def pagina(cursor):
        n = int(cursor or 0)
        return _pagina(_filas(t, n, n + 1), "" if n + 1 == total else str(n + 1))
    return pagina


def _cursores(desde, hasta) -> list:
    return [str(n) if n else None for n in range(desde, hasta)]


async def _hasta_el_fin(bot, monkeypatch, t, tics) -> list:
    """Un tic por minuto; tras cada uno, los textos de los errores de closed-pnl abiertos en la base."""
    vistos = []
    for n in range(tics):
        await _tic(bot, monkeypatch, t + n * M)
        vistos.append(_abiertos((await _estado(bot.db))["errores"]))
    return vistos


TOPE = "closed-pnl: 50 paginas sin llegar a la ultima"


@pytest.mark.parametrize("total", [49, 50])
async def test_una_pasada_de_hasta_cincuenta_paginas_termina_bien(base, monkeypatch, total):  # noqa: F811
    t = _t0()
    bolsa = Bolsa(monkeypatch, _cadena(t, total))
    bot = bolsa.bot(base)
    assert await _hasta_el_fin(bot, monkeypatch, t, 5) == [[]] * 5
    assert bolsa.pedidos == _cursores(0, total) and not bot.libro.sin_cierres
    assert await _registradas(base) == list(range(total))


@pytest.mark.parametrize("total", [51, 60, None])
async def test_una_cadena_de_cursores_distintos_abre_error_y_la_siguiente_empieza_de_cero(base, monkeypatch, total):  # noqa: F811
    t = _t0()
    bolsa = Bolsa(monkeypatch, _cadena(t, total))
    bot = bolsa.bot(base)
    assert await _hasta_el_fin(bot, monkeypatch, t, 5) == [[]] * 4 + [[TOPE]]
    estado = await _estado(base)
    assert estado["cursor_cierres"] is None and estado["libro"]["sin_cierres"]
    await _tic(bot, monkeypatch, t + 5 * M)
    assert bolsa.pedidos == _cursores(0, 50) + _cursores(0, 10)
    assert await _registradas(base) == list(range(50))  # las repetidas no se registran otra vez
    # la bolsa vuelve a terminar su cadena: la pasada llega al final y cierra el error
    bolsa.paginas = _cadena(t, 12)
    await _tic(bot, monkeypatch, t + 6 * M)
    assert bolsa.pedidos[-2:] == ["10", "11"] and not bot.libro.sin_cierres
    assert not _abiertos((await _estado(base))["errores"])


async def test_reinicio_a_mitad_de_la_cadena(base, monkeypatch):  # noqa: F811
    """El reinicio sigue por el cursor guardado y cuenta de cero: la cadena se corta igual, un tope despues."""
    t = _t0()
    bolsa = Bolsa(monkeypatch, _cadena(t))
    await _hasta_el_fin(bolsa.bot(base), monkeypatch, t, 2)
    otro = bolsa.bot(base)
    await otro.carga()
    assert (await _hasta_el_fin(otro, monkeypatch, t + 2 * M, 5))[3:] == [[], [TOPE]]
    await _tic(otro, monkeypatch, t + 7 * M)
    assert bolsa.pedidos == _cursores(0, 70) + _cursores(0, 10)
    assert await _registradas(base) == list(range(70))

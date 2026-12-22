"""L36 (Z4-22) · las plazas del libro vivo: se reservan antes del primer await y se devuelven por toda salida."""

from __future__ import annotations

import asyncio
import random
from contextlib import asynccontextmanager
from decimal import Decimal

import pytest

from app import libro_lectura as lec

TOPE = lec.TOPE_CLIENTES


class Plazas(set):
    """El conjunto de clientes, que comprueba la cuenta en CADA cambio."""

    maximo = 0

    def add(self, x):
        super().add(x)
        self.maximo = max(self.maximo, len(self))
        assert len(self) <= TOPE

    def discard(self, x):
        antes = len(self)
        super().discard(x)
        assert antes - 1 <= len(self) <= antes


@pytest.fixture
def relevo(monkeypatch):
    r = lec.Relevo()
    r.clientes = Plazas()
    monkeypatch.setattr(r, "arranca", lambda _dsn: None)
    monkeypatch.setattr(lec, "RELEVO", r)

    async def pasos(_conn):
        await asyncio.sleep(0)
        return {"BTC": Decimal(1)}

    monkeypatch.setattr(lec, "pasos", pasos)
    return r


class Pool:
    def __init__(self, falla: BaseException | None = None):
        self.falla = falla

    @asynccontextmanager
    async def _coge(self):
        await asyncio.sleep(0)
        if self.falla:
            raise self.falla
        yield None

    def acquire(self):
        return self._coge()


class Ws:
    """Un websocket de mentira: `accept` espera a su puerta y, si se le dice, falla; ya dentro, `corta` lo cierra."""

    def __init__(self, query=None, acepta: BaseException | None = None):
        self.query_params = query or {"symbol": "BTC"}
        self.falla, self.puerta, self.corta = acepta, asyncio.Event(), asyncio.Event()
        self.dentro, self.enviado, self.rechazo = False, [], None

    async def send_denial_response(self, r):
        await asyncio.sleep(0)
        self.rechazo = r.status_code

    async def accept(self):
        await self.puerta.wait()
        if self.falla:
            raise self.falla
        self.dentro = True

    async def send_json(self, d):
        self.enviado.append(d)
        await self.corta.wait()
        raise lec.WebSocketDisconnect()


def alta(ws, pool=None, prohibido=None):
    return asyncio.create_task(lec.vivo(ws, pool or Pool(), "", prohibido))


async def cede(n=20):
    for _ in range(n):
        await asyncio.sleep(0)


async def test_dos_altas_a_la_vez_por_la_ultima_plaza_entra_una(relevo):
    relevo.clientes.update(lec.Cliente("BTC", []) for _ in range(TOPE - 1))
    a, b = Ws(), Ws()
    tareas = [alta(a), alta(b)]
    await cede()
    assert (a.rechazo, b.rechazo) == (None, 503) and len(relevo.clientes) == TOPE
    for ws in (a, b):
        ws.puerta.set()
        ws.corta.set()
    await asyncio.gather(*tareas)
    assert a.dentro and not b.dentro and len(relevo.clientes) == TOPE - 1


@pytest.mark.parametrize("ocupadas", [TOPE - 1, TOPE])
async def test_borde_exacto_del_tope(relevo, ocupadas):
    relevo.clientes.update(lec.Cliente("BTC", []) for _ in range(ocupadas))
    ws = Ws()
    ws.puerta.set()
    ws.corta.set()
    await alta(ws)
    assert (ws.dentro, ws.rechazo) == ((True, None) if ocupadas < TOPE else (False, 503))
    assert len(relevo.clientes) == ocupadas


async def test_la_plaza_esta_cogida_antes_del_primer_await(relevo):
    """Un paso de la corrutina, hasta donde cede el control por primera vez: la plaza ya cuenta."""
    corrutina = lec.vivo(Ws(), Pool(), "", None)
    corrutina.send(None)
    assert len(relevo.clientes) == 1
    corrutina.close()  # GeneratorExit: tambien es una salida
    assert not relevo.clientes


@pytest.mark.parametrize("fallo", [RuntimeError("cerrado"), ConnectionError("roto"), lec.WebSocketDisconnect(),
                                   asyncio.CancelledError()])
async def test_un_accept_que_falla_devuelve_la_plaza_y_el_fallo_sale_como_salia(relevo, fallo):
    ws = Ws(acepta=fallo)
    ws.puerta.set()
    with pytest.raises(type(fallo)):
        await alta(ws)
    assert not relevo.clientes and not ws.enviado


@pytest.mark.parametrize("cuando", ["pool", "accept", "dentro"])
async def test_una_conexion_cancelada_devuelve_la_plaza(relevo, cuando):
    ws = Ws()
    if cuando == "dentro":
        ws.puerta.set()
    tarea = alta(ws)
    await cede(1 if cuando == "pool" else 20)
    assert len(relevo.clientes) == 1 and ws.dentro is (cuando == "dentro")
    tarea.cancel()
    with pytest.raises(asyncio.CancelledError):
        await tarea
    assert not relevo.clientes


async def test_las_salidas_sin_aceptar_devuelven_la_plaza_y_la_403_no_la_toca(relevo):
    ws = Ws()
    await alta(ws, prohibido="Forbidden")
    assert ws.rechazo == 403 and relevo.clientes.maximo == 0
    ws = Ws({"symbol": "DOGE"})
    await alta(ws)
    assert ws.rechazo == 422 and not relevo.clientes
    with pytest.raises(OSError):
        await alta(Ws(), Pool(OSError("sin base")))
    assert not relevo.clientes
    # sin plaza, unos parametros malos se siguen diciendo antes que el tope
    relevo.clientes.update(lec.Cliente("BTC", []) for _ in range(TOPE))
    ws = Ws({"symbol": "DOGE"})
    await alta(ws)
    assert ws.rechazo == 422 and len(relevo.clientes) == TOPE


async def test_una_plaza_reservada_sin_aceptar_no_recibe_avisos(relevo):
    ws = Ws()
    tarea = alta(ws)
    await cede()
    reservada, = relevo.clientes
    relevo._aviso(None, 0, "libro", '{"s": "BTC", "v": "okx_swap", "x": "viejo"}')
    relevo._aviso(None, 0, "libro", '{"v": "okx_swap"}')
    assert not reservada.pendientes and not reservada.hay.is_set()
    ws.puerta.set()
    ws.corta.set()
    await tarea
    assert ws.enviado[0]["tipo"] == "inicio" and not relevo.clientes


@pytest.mark.parametrize("semilla", range(20))
async def test_cincuenta_conexiones_en_orden_al_azar(relevo, semilla):
    """Llegan, se aceptan, fallan, se cancelan y se cierran en cualquier orden. En cada paso: nunca mas del tope, y las
    plazas son exactamente las de las conexiones vivas que no se rechazaron. Al final, ninguna."""
    azar = random.Random(semilla)
    fallos = [None, None, None, RuntimeError("cerrado"), ConnectionError("roto"), lec.WebSocketDisconnect()]
    wss = [Ws({"symbol": "DOGE"} if azar.random() < 0.08 else None, acepta=azar.choice(fallos)) for _ in range(50)]
    por_llegar, tareas = list(wss), {}
    entraron = rechazadas = canceladas = 0
    while por_llegar or any(not t.done() for t in tareas.values()):
        vivas = [w for w, t in tareas.items() if not t.done()]
        accion = azar.choice(["llega", "llega", "acepta", "corta", "cancela"])
        if accion == "llega" and por_llegar:
            for _ in range(min(azar.randrange(1, 9), len(por_llegar))):  # varias en la misma vuelta del bucle
                w = por_llegar.pop()
                tareas[w] = alta(w, Pool(OSError("sin base")) if azar.random() < 0.05 else None)
        elif vivas and accion == "cancela" and azar.random() < 0.4:
            tareas[azar.choice(vivas)].cancel()
            canceladas += 1
        elif vivas and accion in ("acepta", "corta"):
            w = azar.choice(vivas)
            (w.puerta if accion == "acepta" else w.corta).set()
        await cede(azar.choice([0, 1, 2, 20]))
        assert 0 <= len(relevo.clientes) <= TOPE
        assert sum(w.dentro and not t.done() for w, t in tareas.items()) <= TOPE
        if azar.random() < 0.3:
            await cede()
            quedan = [w for w, t in tareas.items() if not t.done()]
            assert len(relevo.clientes) == len(quedan) and all(w.rechazo is None for w in quedan)
    await asyncio.gather(*tareas.values(), return_exceptions=True)
    assert len(tareas) == 50 and not relevo.clientes
    for w in wss:
        entraron += w.dentro
        rechazadas += w.rechazo == 503
        assert not (w.dentro and w.rechazo)
    assert entraron and rechazadas and relevo.clientes.maximo == TOPE, (entraron, rechazadas, canceladas)

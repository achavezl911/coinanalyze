"""L73-S · esperar sitio en la cinta tiene fin, y entra primero quien antes llego.

`escucha` y `Cinta` de verdad con el reloj de la prueba (lg1_mundo): 100 s de rafaga duran lo que tardan sus cuentas. Las bolsas
son guiones: a que hora manda cada una cada operacion."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from lg1_mundo import _Bucle, corre

from app import orderflow as of

T0 = 1_792_000_020.0
PASO = 0.03  # una mirada de espera_sitio y pico
VENUES = list(of.MERCADOS)


class _Bolsa:
    """`plan`: las horas (segundos desde T0) a las que manda sus operaciones; `fechas`, las que llevan escritas (las mismas)."""

    def __init__(self, reloj, plan: list[float], fechas: list[float] | None = None) -> None:
        self.reloj, self.plan, self.fechas, self.i, self.leidas = reloj, plan, fechas or plan, 0, []

    async def __aenter__(self) -> _Bolsa:
        return self

    async def __aexit__(self, *_a) -> bool:
        return False

    async def send(self, _x) -> None:
        pass

    async def ping(self):
        pong = asyncio.get_running_loop().create_future()
        pong.set_result(0.0)
        return pong

    async def recv(self) -> str:
        if self.i == len(self.plan):
            await asyncio.sleep(10**6)
        if (falta := self.plan[self.i] - asyncio.get_running_loop().time()) > 0:
            await asyncio.sleep(falta)
        self.i += 1
        self.leidas.append(self.reloj.time() - T0)
        return f"{self.i} {self.fechas[self.i - 1]}"

    def tarde(self) -> list[float]:
        return [round(leida - fecha, 3) for leida, fecha in zip(self.leidas, self.fechas, strict=False)]


def _interpreta(_venue: str, raw: str) -> list[of.Op]:
    i, t = raw.split()
    return [of.Op("BTC", round((T0 + float(t)) * 1000), D("100.10"), D("0.500"), D("50.05"), True, i)]


def _mundo(monkeypatch, planes: dict, segundos: float, mientras, tope=(2_000, 1_800), hay: int = 0) -> tuple:
    """Las bolsas de `planes` leidas durante `segundos`; `mientras(alm, reloj)` es la base. Devuelve (almacen, bolsas, caidas)."""
    monkeypatch.setattr(of, "CINTA_TOPE", tope[0])
    monkeypatch.setattr(of, "FRENA_DESDE", tope[1])
    monkeypatch.setattr(of, "SILENCIO_S", 10.0**6)  # el guion que se acaba calla para siempre
    monkeypatch.setattr(of, "interpreta", _interpreta)
    monkeypatch.setattr(of, "senal_de_vida", lambda *_a: None)
    sale = {}

    async def principal(reloj) -> None:
        bolsas = {v: _Bolsa(reloj, *(p if isinstance(p, tuple) else (p,))) for v, p in planes.items()}
        monkeypatch.setattr(of, "connect", lambda url, **_k: next(b for v, b in bolsas.items() if of.MERCADOS[v].url == url))
        monkeypatch.setattr(of, "MERCADOS", {v: SimpleNamespace(**{**{c: getattr(of.MERCADOS[v], c) for c in (
            "suscribir", "vida", "ping", "cada", "instrumentos", "mercado")}, "url": f"ws://{v}"}) for v in VENUES})
        alm = of.Almacen(dict.fromkeys(of.ACTIVOS, D(1)), dict.fromkeys(of.ACTIVOS, D(10**12)), T0)
        alm.cinta.textos += [f"0\x1fx\x1fBTC\x1f1\x1f1\x1f1\x1fTrue\x1f{i}" for i in range(hay)]
        salud = {"ultimo": {}, "caidas": defaultdict(int), "mal_formados": defaultdict(int)}
        tareas = [asyncio.create_task(of.escucha(v, alm, salud)) for v in planes]
        tareas.append(asyncio.create_task(mientras(alm, reloj)))
        await asyncio.sleep(segundos)  # las que sigan vivas las para `corre`
        sale.update(alm=alm, bolsas=bolsas, caidas=dict(salud["caidas"]))
    corre(of, monkeypatch, T0, principal)
    return sale["alm"], sale["bolsas"], sale["caidas"]


async def _no_saca_nada(_alm, _reloj) -> None:
    """La base no ha fallado, pero lo que saca lo vuelve a llenar otra: para quien espera, la cinta esta siempre llena."""


# ------------------------------------------------------------------------------------------- el plazo
@pytest.mark.parametrize("llega", [0.0, 30.0, 44.9, 45.0, 46.0])
def test_cada_espera_acaba_a_los_45_s_y_quien_ya_va_45_tarde_no_espera(monkeypatch, llega):
    """La cinta no baja nunca. Una bolsa que ya iba `llega` s tarde espera 45 y vuelve a leer; las siguientes, que ya van a 45, nada."""
    plan = [0.0, *[1.0 + llega + i / 1000 for i in range(5)]]
    fechas = [0.0, *[1.0] * 5]
    _, bolsas, caidas = _mundo(monkeypatch, {"binance_spot": (plan, fechas)}, 120, _no_saca_nada, hay=1_798)
    leidas = bolsas["binance_spot"].leidas  # la primera deja la cinta a falta de una; la segunda, la que llega tarde, la llena
    assert len(leidas) == 6 and caidas == {}
    assert leidas[1] == pytest.approx(1 + llega) and leidas[2] == pytest.approx(
        1 + llega + (of.FRENA_S if llega < of.FRENA_S else 0), abs=PASO)
    assert leidas[-1] - leidas[2] <= PASO


def test_lo_que_sigue_abierto_dos_esperas_seguidas_llevan_a_90_s_de_retraso(monkeypatch):
    """L73S-N1. 200 operaciones, una por segundo, con la cinta llena: la segunda espera empieza yendo 44 s tarde. Se leen todas y la
    conexion no se corta, pero binance_spot cuelga al minuto sin pong. Antes de L73-S la primera espera no acababa nunca. Quien cierre
    N1 baja esta cifra."""
    _, bolsas, caidas = _mundo(monkeypatch, {"binance_spot": [float(i) for i in range(200)]}, 300, _no_saca_nada, hay=1_800)
    tarde = bolsas["binance_spot"].tarde()
    assert len(tarde) == 200 and caidas == {}
    assert 60 < 2 * of.FRENA_S - 2 <= max(tarde) <= 2 * of.FRENA_S + PASO < of.TARDE_S


def test_una_con_fecha_atrasada_no_alarga_la_espera_de_las_demas(monkeypatch):
    """Fuera de orden: una con la hora de 5 s antes no espera, y las siguientes, a su hora, tampoco: ya van mas de 45 s tarde."""
    fechas = [0.0, 1.0, -5.0, 3.0, 3.0, 4.0]
    _, bolsas, _ = _mundo(monkeypatch, {"okx_spot": ([0.0, 1.0, 2.0, 3.0, 3.0, 4.0], fechas)}, 200, _no_saca_nada, hay=1_800)
    leidas = bolsas["okx_spot"].leidas
    assert len(leidas) == 6
    assert leidas[1] == pytest.approx(45, abs=PASO) and leidas[2] == pytest.approx(90, abs=2 * PASO)
    assert leidas[5] - leidas[2] <= PASO and bolsas["okx_spot"].tarde()[2] < of.TARDE_S


def test_si_el_reloj_retrocede_la_espera_tampoco_pasa_de_su_plazo(monkeypatch):
    """El reloj de pared vuelve una hora atras a mitad de la espera: esa se cuenta con el del bucle, que no salta, y la siguiente
    empieza de cero en el reloj nuevo. Dos esperas para treinta operaciones, y ninguna de mas de 45 s."""
    esperas, real = [], of.Cinta.espera_sitio

    async def mide(self, *a):
        esperas.append(await real(self, *a))
        return esperas[-1]

    async def salta(_alm, reloj) -> None:
        await asyncio.sleep(20)
        reloj.salta(-3600)
    monkeypatch.setattr(of.Cinta, "espera_sitio", mide)
    _, bolsas, _ = _mundo(monkeypatch, {"binance_spot": [0.0] * 30}, 120, salta, hay=1_800)
    assert len(bolsas["binance_spot"].leidas) == 30
    assert esperas == pytest.approx([of.FRENA_S] * 2, abs=PASO)


# ------------------------------------------------------------------------------------------- nueve a la vez
def _base(filas: int, cada: float):
    """La base confirma `filas` filas cada `cada` segundos."""
    async def escribe(alm, _reloj) -> None:
        while True:
            await asyncio.sleep(cada)
            del alm.cinta[:filas]
    return escribe


def test_nueve_bolsas_y_una_que_desborda_ninguna_puntual_espera_sin_fin(monkeypatch):
    """okx_swap manda 1.000 por segundo durante 40 s y la base escribe 200: a los pocos segundos la cinta esta en su tope y no baja.
    Las ocho puntuales, 5 por segundo. Antes de L73-S esperaban hasta que la grande acababa. Lo leido es lo mandado, y lo que no cupo
    esta contado en su minuto."""
    planes = {v: [i / 5 + n / 100 for i in range(500)] for n, v in enumerate(VENUES)}
    planes["okx_swap"] = [5 + i / 1000 for i in range(40_000)]
    alm, bolsas, caidas = _mundo(monkeypatch, planes, 170, _base(100, 0.5))
    assert caidas == {}
    assert {v: len(b.leidas) for v, b in bolsas.items()} == {v: len(p) for v, p in planes.items()}
    peor = {v: max(b.tarde()) for v, b in bolsas.items()}
    assert max(peor.values()) <= 2 * of.FRENA_S + 0.5 + PASO < of.TARDE_S, peor  # dos esperas y una escritura (L73S-N1)
    assert alm.perdidas_cinta == sum(alm.rota.values()) > 0
    # mientras la grande aun espera (hasta que va 45 s tarde), las puntuales pasan por turno: nunca mas de nueve escrituras
    antes = {v: max(t for t, x in zip(b.tarde(), b.leidas, strict=False) if x < 45) for v, b in bolsas.items() if v != "okx_swap"}
    assert max(antes.values()) <= 9 * 0.5 + PASO, antes


def test_entra_primero_quien_antes_llego_y_quien_entra_se_pone_la_ultima():
    """Nueve lectores que siempre tienen algo que leer y sitio de una en una: tres vueltas en el mismo orden."""
    bucle, orden = _Bucle(), []

    async def nueve() -> None:
        cinta = of.Cinta()
        cinta.textos += ["x"] * 10

        async def lector(n: int) -> None:
            await asyncio.sleep(n / 1000 if n != 4 else 0.02)  # la quinta llega la ultima
            while True:
                await cinta.espera_sitio(10, 45.0)
                cinta.textos.append("x")
                orden.append(n)
        tareas = [asyncio.create_task(lector(n)) for n in range(9)]
        await asyncio.sleep(0.5)
        assert orden == []
        for _ in range(27):
            del cinta[:1]
            await asyncio.sleep(0.05)
        for t in tareas:
            t.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
        assert cinta.esperan == []
    bucle.run_until_complete(nueve())
    bucle.close()
    assert orden == [0, 1, 2, 3, 5, 6, 7, 8, 4] * 3


@pytest.mark.parametrize("como", ["cancelada", "cumplida"])
def test_quien_se_va_de_la_cola_no_la_deja_parada(como):
    """La primera de la cola se va sin entrar (la parada, o su plazo): la segunda entra en cuanto hay sitio."""
    bucle = _Bucle()

    async def dos() -> float:
        cinta = of.Cinta()
        cinta.textos += ["x"] * 10
        primera = asyncio.create_task(cinta.espera_sitio(10, 1.0 if como == "cumplida" else 45.0))
        await asyncio.sleep(0.01)
        segunda = asyncio.create_task(cinta.espera_sitio(10, 45.0))
        await asyncio.sleep(1.5)
        assert primera.done() == (como == "cumplida")
        primera.cancel()
        await asyncio.gather(primera, return_exceptions=True)
        del cinta[:1]
        return await segunda
    assert bucle.run_until_complete(dos()) == pytest.approx(1.51, abs=2 * PASO)
    bucle.close()


@pytest.mark.parametrize("plazo", [0.0, 0.005, 0.02, 0.021, 44.999])
def test_el_borde_del_plazo_no_se_pasa_por_una_mirada(plazo):
    bucle = _Bucle()
    cinta = of.Cinta()
    cinta.textos += ["x"] * 10
    assert bucle.run_until_complete(cinta.espera_sitio(10, plazo)) == pytest.approx(plazo, abs=1e-6)
    bucle.close()

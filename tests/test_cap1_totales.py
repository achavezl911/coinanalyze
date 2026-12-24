"""CAP-1 · los totales de 5 s y de un minuto de futuros y contado cuando falta una operacion o una moneda llega tarde.

CIN2-N4: los futuros de Binance miran el numero de cada operacion. CIN2-N5: el silencio de una moneda numerada lo prueba su siguiente.
CIN2-N7: un mensaje con varias desordenadas. L73T-N5: una moneda tarde ella sola no esta callada. L73T-N6: la fila de 5 s se completa con
lo que llega tarde. L73T-N7: el latido dice de cuando es lo ultimo leido.

Las bolsas son las de COMB1 (tests/comb1_bolsas.py): los dos consumidores de verdad, sus volcados y Postgres. Aqui numeran: `t` en el trade
de futuros de Binance, `a` en su aggTrade, `i` seguido solo en BTC del contado de Bybit y un uuid en el lineal, que es lo que mandan."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import comb1_bolsas
import pytest
from comb1_bolsas import MERCADOS, Colector, Conexion, Mercado, Op, filas
from test_cin2_saltos import VARIAS, Dado, ritmo, suelto
from test_cin2_saltos import M as M_CIN2
from test_comb1_total import QUE, M, _latido, _por, base, conn  # noqa: F401 -- base y conn son fixtures
from test_l30_ventana_tardia import Banco, _w0, banco, colector  # noqa: F401 -- banco y colector son fixtures

import app.escucha as oido

ORIGINAL = comb1_bolsas.mensaje
OTRA = {"binance": "bybit", "bybit": "binance"}
FIXTURE = Path(__file__).with_name("fixtures") / "binance_usdm_20261219_btc.json.gz"
BTC = "BTCUSDT_PERP.A"


def numera(monkeypatch, cintas: dict[str, list[Op]]) -> None:
    """Cada moneda de cada bolsa, de una en una sobre su cinta ENTERA: lo que luego no se sirva deja su salto."""
    numero, va = {}, {}
    for mercado, ops in cintas.items():
        for o in sorted(ops, key=lambda o: o.ms):
            va[mercado, o.moneda] = numero[mercado, o] = va.get((mercado, o.moneda), 7_000_000) + 1

    def mensaje(mercado: str, o: Op) -> str:
        m, n = json.loads(ORIGINAL(mercado, o)), numero.get((mercado, o))
        if mercado == "binance":
            m["data"] |= {"a": n, "t": n}
        else:
            m["data"][0]["i"] = str(n) if n is not None and o.moneda == "BTC" and CONTADO[0] else str(uuid.UUID(int=n or 0))
        return json.dumps(m)

    monkeypatch.setattr(comb1_bolsas, "mensaje", mensaje)


CONTADO = [False]


async def corre(monkeypatch, conn, que, mercados, fin, **k) -> tuple[Colector, dict]:  # noqa: F811
    CONTADO[0] = que == "spot"
    c = Colector(monkeypatch, conn, que, mercados, fin, **k)
    await c.corre()
    return c, {(paso, *k): f for paso in (5, 60) for k, f in (await filas(conn, que, paso)).items()}


def juzga(c: Colector, hay: dict, moneda: str, paso: int = 5) -> dict[str, list[int]]:
    """Los totales de una moneda contra la cinta entera, sin mirar nada del colector: enteros, con un cero falso o cortos."""
    cuenta: dict[str, list[int]] = {"entero": [], "cero falso": [], "corto": [], "sin total": []}
    for t, f in c.cinta(moneda, paso).items():
        fila = hay.get((paso, moneda, t), {})
        total, de = fila.get("combined"), sum(f[m][2] for m in MERCADOS)
        falso = total is not None and any(m not in fila and f[m][2] for m in MERCADOS)
        cuenta["sin total" if total is None else "cero falso" if falso else "entero" if total[2] == de else "corto"].append(t)
    return cuenta


# ------------------------------------------------------------------------------------------- las escenas (tambien las usa el banco de medidas)
def tarde_ella_sola(o: Op, moneda="ETH", desde=0.0, hasta=600.0, tarda=60.0) -> float:
    """`moneda` empieza a salir `tarda` s tarde; al acabar llega de golpe lo que quedaba y vuelve a su hora. Las otras, a la suya."""
    t = o.ms / 1000 - M
    if o.moneda != moneda or not desde <= t < hasta + tarda:
        return 0.05
    return tarda if t < hasta else max(0.05, hasta + tarda - t)


def escena_n5(monkeypatch, bolsa: str, corte: float | None = None, dura: float = 700.0) -> dict[str, Mercado]:
    ops = {m: _latido("BTC", -110, dura + 60, 0.5) + _latido("ETH", -110, dura + 60, 0.5) for m in MERCADOS}
    # un silencio de verdad de ETH en esa bolsa, mientras llega tarde: ahi el cero es bueno
    ops[bolsa] = [o for o in ops[bolsa] if o.moneda != "ETH" or not M + 300 <= o.ms / 1000 < M + 320]
    numera(monkeypatch, ops)
    con = [Conexion(M - 111)] if corte is None else [Conexion(M - 111, M + corte), Conexion(M + corte + 3)]
    cruce = tarde_ella_sola if corte is None else lambda o: tarde_ella_sola(o) if o.ms / 1000 < M + corte else 0.05
    return {bolsa: Mercado(ops[bolsa], con, cruce=cruce), OTRA[bolsa]: Mercado(ops[OTRA[bolsa]], [Conexion(M - 111)])}


def escena_n6(monkeypatch, cada: float = 20.0) -> dict[str, Mercado]:
    """Entre 13 y 17 s de retraso doce minutos: `cada` s en subir y otros tantos en bajar."""
    def va_y_viene(o: Op) -> float:
        t = o.ms / 1000 - M
        return 13 + 4 * abs((t / cada) % 2 - 1) if 0 <= t < 720 else 0.05

    ops = {m: _latido("BTC", -110, 800, 0.4) for m in MERCADOS}
    numera(monkeypatch, ops)
    return {"binance": Mercado(ops["binance"], [Conexion(M - 111)], va_y_viene), "bybit": Mercado(ops["bybit"], [Conexion(M - 111)])}


# ------------------------------------------------------------------------------------------- CIN2-N7 · varias en un mensaje, revueltas
@pytest.mark.parametrize("venue", VARIAS)
@pytest.mark.parametrize("orden", [(0, 1, 2), (1, 2, 0), (2, 1, 0), (1, 1, 2, 0)])
def test_n7_un_mensaje_revuelto_no_deja_un_tramo_que_no_falta(monkeypatch, venue, orden):
    f = ritmo()
    i = next(i for i, (t, _) in enumerate(f["BTC"]) if t >= M_CIN2 + 70)
    juntas = f["BTC"][i:i + 3]
    resto = [x for x in suelto(f) if x[1] != "BTC" or x[2][0] not in juntas]
    w = Dado(monkeypatch, venue, [*resto, (juntas[-1][0], "BTC", [juntas[k] for k in orden])], inicio=M_CIN2 - 26)
    assert w.seg("BTC", M_CIN2 + 60) == 60 and not w.alm.numeros[venue, "BTC"].perdidas


@pytest.mark.parametrize("orden", [(0, 1, 2), (1, 2, 0), (2, 0, 1)])
def test_n7_y_en_el_contado_de_bybit_tampoco(orden, monkeypatch):
    monkeypatch.setattr(oido, "time", SimpleNamespace(time=lambda: M + 60.0, monotonic=lambda: 60.0))
    e = oido.Escucha("bybit")
    e.corte()
    for i in range(400):
        e.oye("BTC", (M - 60) * 1000 + i * 200, 1000 + i)
    for k in orden:
        e.oye("BTC", (M + 20) * 1000 + k, 1400 + k)
    e.oye("BTC", (M + 61) * 1000, 1403)
    assert oido.segundos_cubiertos(M, 0, cortes=e.cortes("BTC")) == 60

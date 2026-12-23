"""LR6-R (nota 2 de la auditoria de LR6) · un pong prueba la conexion, no el canal de operaciones. Con `escucha` y `vuelca` de verdad
y los dobles de tests/lr6_bolsa.py, a los que aqui se les puede callar el canal: las operaciones dejan de llegar y los pongs y los
avisos de Deribit, no."""

from __future__ import annotations

import random
from datetime import UTC, datetime
from decimal import Decimal as D

import lr6_bolsa
import pytest
from lr6_bolsa import Bolsa, Mundo, Tarde, flujo

from app import orderflow as of
from app import orderflow_cobertura as oc

A_TIEMPO = Tarde()
NUMERAN = ("binance_spot", "binance_usdm", "bybit_spot", "okx_spot", "okx_swap", "coinbase_spot", "deribit_perp")
NO_NUMERAN = ("bitget_usdt", "bybit_linear")


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    global M
    M = int(datetime.now(UTC).replace(minute=0, second=0, microsecond=0).timestamp()) - 3600


def mundo(monkeypatch, venue, inicio, dura, ops, retraso, cortes=(), mudo=(), guion=None) -> Mundo:
    """Un Mundo cuyo canal de operaciones no entrega las fechadas en los tramos (desde, hasta] de `mudo`."""
    class Muda(Bolsa):
        async def abre(self, c) -> None:
            await super().abre(c)
            manda = c.manda

            def filtra(raw):
                if isinstance(raw, str) and mudo:
                    ops = of.interpreta(self.nombre, raw)
                    if ops and any(a < ops[-1].ts_ms / 1000 <= b for a, b in mudo):
                        return
                manda(raw)
            c.manda = filtra

    monkeypatch.setattr(lr6_bolsa, "Bolsa", Muda)
    return Mundo(monkeypatch, venue, inicio, dura, ops, retraso, cortes, guion)


def perdidas(w: Mundo) -> dict[tuple[str, int], int]:
    """El programa sencillo: por activo y minuto, cuantas de las operaciones de la bolsa no estan en la cinta que se guardo."""
    tiene, hubo = {}, {}
    for f in w.base.cinta:
        ts_ms, _venue, activo, _resto = f[0].split("\x1f", 3)  # L73: cada fila de cinta viaja en un texto
        k = activo, int(ts_ms) // 60_000 * 60
        tiene[k] = tiene.get(k, 0) + 1
    for t, que, a, _n in w.bolsa.eventos:
        if que == "op":
            k = a, int(round(t * 1000)) // 60_000 * 60
            hubo[k] = hubo.get(k, 0) + 1
    return {k: n - tiene.get(k, 0) for k, n in hubo.items()}


def juzga(w: Mundo) -> tuple[int, int]:
    """Ningun minuto cerrado dice 60 s con una operacion perdida, y todo el que dice menos esta declarado."""
    falta, malos, cortos = perdidas(w), [], 0
    for (a, m), (seg, _n) in w.finales().items():
        if m < w.inicio:
            continue
        assert (w.base.huecos[w.nombre, a, m] > 0) is (seg < 60), (a, m - M, seg)
        cortos += seg < 60
        if seg == 60 and falta.get((a, m), 0):
            malos.append((w.nombre, a, m - M, falta[a, m]))
    assert malos == []
    return cortos, sum(n for k, n in falta.items() if k in w.finales())


# ------------------------------------------------------------------------------------- 1 · lo que encontro la auditoria
@pytest.mark.parametrize("venue", ["okx_swap", "okx_spot", "bybit_spot"])
def test_1_el_canal_calla_los_pongs_siguen_y_el_corte_llega_antes_de_60_s(monkeypatch, venue):
    """257 operaciones en el minuto, se oyen 29 y el canal calla; la conexion contesta a los pings y se corta a los 58 s de la
    ultima. El parche solo daba 60 s y ningun hueco: el pong al ping de +121,5 tapaba lo que quedaba de minuto."""
    por_activo = {"BTC": 129, "ETH": 86, "SOL": 42}
    dentro = sorted((round(M + 60 + (i + 0.5) * 60 / 257, 3), a) for i, a in enumerate(
        a for _i, a in sorted(((k + 0.5) / n, a) for a, n in por_activo.items() for k in range(n))))
    assert len(dentro) == 257
    calla = dentro[28][0]
    resto = [(float(M + s), a) for s in (*range(60), *range(120, 420)) for a in of.ACTIVOS]
    w = mundo(monkeypatch, venue, M + 1.5, 420, sorted(dentro + resto), lambda t: A_TIEMPO, [calla + 58], [(calla, calla + 58)])
    f = w.finales()
    assert sum(f[a, M + 60][1] for a in of.ACTIVOS) == 29
    assert [f[a, M + 60][0] for a in of.ACTIVOS] == [pytest.approx(calla - M - 60, abs=1.3)] * 3 and calla - M - 60 < 7
    juzga(w)


@pytest.mark.parametrize("venue", list(of.MERCADOS))
def test_2_cortes_con_el_canal_mudo(monkeypatch, venue):
    """23 casos con semilla por venue, 207 en total: el canal calla de 1 a 59 s antes de un corte -o de los dos-, con un retraso de 0,
    1, 5 o 20 s al leer. Ninguno dice 60 s con una operacion perdida."""
    azar, cortos, perdidas_ = random.Random(f"lr6r-{venue}"), 0, 0
    for caso in range(23):
        inicio, dura = M + azar.uniform(0, 60), 400
        ops = flujo(azar, inicio - 5, inicio + dura, {"BTC": 2.0, "ETH": 0.7, "SOL": azar.choice((0.05, 0.3))})
        cortes = sorted(azar.uniform(inicio + 60, inicio + 260) for _ in range(azar.choice((1, 2))))
        mudo = [(t - azar.uniform(1, 59), t) for t in cortes]
        tope, desde = (0, 1, 5, 20)[caso % 4], inicio + azar.uniform(0, 60)
        w = mundo(monkeypatch, venue, inicio, dura, ops, lambda t, d=desde, x=tope: Tarde(x, d, 1), cortes, mudo)
        assert w.salud["caidas"][venue] >= 1
        c, p = juzga(w)
        cortos, perdidas_ = cortos + c, perdidas_ + p
    assert cortos >= 23 and perdidas_ > 500


def test_2_deribit_ni_su_aviso_prueba_que_lleguen_las_operaciones(monkeypatch):
    """El canal de operaciones calla en +105 y el de avisos sigue; todas van al mismo precio, asi que ningun aviso lo delata. El
    corte es en +130."""
    monkeypatch.setattr(lr6_bolsa, "mensaje", lambda v, a, ms, n, de=lr6_bolsa.mensaje: de(v, a, ms, n).replace(
        f'"price": {float(lr6_bolsa.PRECIO[a] + n % 9)}', f'"price": {float(lr6_bolsa.PRECIO[a])}'))
    monkeypatch.setattr(lr6_bolsa, "aviso", lambda a, ms, _p, de=lr6_bolsa.aviso: de(a, ms, float(lr6_bolsa.PRECIO[a])))
    ops = [(float(M + s), a) for s in range(400) for a in of.ACTIVOS]
    w = mundo(monkeypatch, "deribit_perp", M, 400, ops, lambda t: A_TIEMPO, [M + 130], [(M + 105, M + 130)])
    assert [w.finales()[a, M + 60][0] for a in of.ACTIVOS] == [45] * 3
    juzga(w)


# -------------------------------------------------------------------------------------- 3 · cuando no se perdio nada
@pytest.mark.parametrize("venue", list(of.MERCADOS))
def test_3_si_los_id_siguen_no_se_perdio_nada(monkeypatch, venue):
    """Nadie opera de +99 a +140 y la conexion se corta en +130. Donde el venue numera de uno en uno, la primera de despues lleva el
    id siguiente: 60 s y ningun hueco. En Bitget y bybit_linear no hay modo de saberlo: 39 s y el hueco."""
    ops = [(float(M + s), a) for s in (*range(100), *range(140, 400)) for a in of.ACTIVOS]
    w = mundo(monkeypatch, venue, M, 400, ops, lambda t: A_TIEMPO, [M + 130])
    segundos = {w.finales()[a, m][0] for a in of.ACTIVOS for m in (M + 60, M + 120)}
    assert segundos == {60} if venue in NUMERAN else {w.finales()[a, M + 60][0] for a in of.ACTIVOS} == {39}
    assert set(NUMERAN) | set(NO_NUMERAN) == set(of.MERCADOS)
    juzga(w)


@pytest.mark.parametrize(("primera", "seg"), [(100, 60), (99, 60), (101, 39), (98, 39)])
def test_3_el_id_de_la_primera_siguiente_repetido_saltado_y_desordenado(primera, seg):
    """La ultima de antes lleva el 99. El 100 la sigue y el 99 la repite; con el 101 falta una, y un 98 que no se tiene no dice nada."""
    alm, v = _almacen(), "coinbase_spot"
    _conexion(alm, v, 0, [(s, s) for s in range(98)] + [(99, 99)])
    alm.pong(v, 25.0)
    assert alm.hasta(v, M + 130) == M + 99 + 25 - oc.CRUCE_S                    # abierta, el pong vale
    alm.cierra(v, M + 130)
    _conexion(alm, v, 135, [(136, primera), *((s, 1000 + s) for s in range(137, 200))])
    assert alm.segundos(v, "BTC", M + 60, M + 200) == seg


# -------------------------------------------------------------------------------------------------- 4 · los bordes
@pytest.mark.parametrize("cierre", ["corte", "silencio", "parada"])
@pytest.mark.parametrize(("ultima", "seg"), [(119.999, 59), (120.0, 60), (120.001, 60)])
def test_4_la_ultima_operacion_un_milisegundo_a_cada_lado_del_minuto(cierre, ultima, seg):
    """Con pongs contestados despues, se acabe la conexion como se acabe: el minuto de +60 llega hasta la ultima operacion."""
    alm, v = _almacen(), "bybit_linear"
    _conexion(alm, v, 0, [(s, s) for s in range(119)] + [(ultima, 119)])
    alm.pong(v, 20.0)
    alm.cierra(v, {"corte": M + 145, "silencio": M + ultima, "parada": M + 141}[cierre])
    assert alm.segundos(v, "BTC", M + 60, M + 200) == seg and alm.segundos(v, "BTC", M + 120, M + 200) == 0


def test_4_una_conexion_que_solo_trajo_pongs_no_oyo_nada():
    alm, v = _almacen(), "okx_spot"
    alm.abre(v, M, M)
    alm.pong(v, 20.0)
    alm.cierra(v, M + 59)
    assert alm.segundos(v, "BTC", M, M + 200) == 0
    alm.cierra("okx_swap", M + 59)                                              # y cerrar una que no llego a abrir no rompe
    assert alm.segundos("okx_swap", "BTC", M, M + 200) == 0


def test_4_el_corte_que_llega_con_el_minuto_ya_cerrado_lo_baja(monkeypatch):
    """Se lee 20 s tarde: la ultima, de +115, en +135, y el pong al ping de +160 en +180. El minuto se cierra en +190 con 60 s y la
    conexion se corta en +193: baja a 55, una vez."""
    ops = [(M + s / 2, a) for s in range(1000) for a in of.ACTIVOS]
    w = mundo(monkeypatch, "bybit_linear", M, 420, ops, lambda t: Tarde(20, M + 20, 1) if t < M + 60 else A_TIEMPO, [M + 193],
              [(M + 115, M + 193)])
    assert w.base.rebajas == [("bybit_linear", a, M + 60, 60, 55) for a in of.ACTIVOS]
    juzga(w)


def test_4_mientras_vive_nada_cambia(monkeypatch):
    """SOL calla 50 s con BTC operando y los tres callan 40 s con la conexion abierta: ningun hueco."""
    ops = sorted([(M + s / 2, a) for s in range(1000) for a in ("BTC", "ETH") if not 200 <= s / 2 < 240]
                 + [(float(M + s), "SOL") for s in range(0, 500, 50)])
    for venue in of.MERCADOS:
        w = mundo(monkeypatch, venue, M, 500, ops, lambda t: A_TIEMPO)
        assert {s for (_a, m), (s, _n) in w.finales().items() if m >= M + 60} == {60}, venue


def _almacen() -> of.Almacen:
    return of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**12)), M)


def _conexion(alm, venue: str, abre: float, filas) -> None:
    """Una conexion con las operaciones de BTC (segundo, id) de `filas`."""
    alm.abre(venue, M + abre, M + abre)
    for s, i in filas:
        op = of.Op("BTC", round((M + s) * 1000), D(100), D(1), D(100), True, str(i))
        alm.anade(venue, [op], M + s, alm.lee(venue, [op], M + s))


def test_5_los_id_grabados_de_cada_venue_son_como_dice_seguidas():
    """La forma del id de cada venue, con uno de la hora de cinta del 2026-12-14 y el que vendria detras."""
    casos = {"binance_spot": ("4166653258", "4166653259", True), "bybit_spot": ("2290000001304991534", "2290000001304991535", True),
             "coinbase_spot": ("1185505496", "1185505497", True), "okx_swap": ("3284020186", "3284020187", True),
             "deribit_perp": ("USDC-182902804", "USDC-182902805", True), "bitget_usdt": ("1516362210327937024", "1516362210327937026", False),
             "bybit_linear": ("4fe67d7c-c4bc-5d0c-a1b6-e06326d0e291", "4fe67d7c-c4bc-5d0c-a1b6-e06326d0e292", False)}
    for venue, (a, b, si) in casos.items():
        assert oc._seguidas(a, b) is si, venue

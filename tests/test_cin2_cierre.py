"""CIN-2, el cierre de su auditoria, con Postgres de verdad y el servicio de verdad: una linea por moneda y pasada (C7), un hueco partido se
cuenta una vez (N9), la puerta de 72 h no da por calma un salto (N8), y el minuto ya cerrado que baja por un salto lo dice."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from test_cin2_base import OPS, T0, segundos, vive
from test_cin2_saltos import NUMERAN, Dado, ritmo, suelto
from test_cin2_saltos import M as M0
from test_lr2_copia import base  # noqa: F401 -- fixture
from test_orderflow import _Pool
from test_orderflow_repone_pg import MIN, M, R, V, bd, dsn  # noqa: F401 -- dsn y bd son fixtures
from test_puerta72 import banco, causas, corre  # noqa: F401 -- banco y corre son fixtures

import orderflow_bordes as B  # isort: skip  -- scripts/ esta en sys.path desde test_orderflow_repone_pg
from app import orderflow as of
from app import orderflow_cobertura as oc
from app.escucha import RACHA_MIN, Numeros
from tests.puerta72_banco import A, p72

POR = "faltan operaciones con la conexion abierta"
SALUD = {"escrito": T0, "caidas": {}, "mal_formados": {}}


def _almacen(venue: str = V, activo: str = "BTC", tramos=()) -> of.Almacen:
    """Un proceso con la cuenta de esa moneda probada y esos tramos sin oir: [(desde, hasta, cuantas)]."""
    alm = of.Almacen({}, {}, T0)
    alm.numeros[venue, activo] = c = Numeros()
    for i in range(RACHA_MIN + 5):
        c.sigue(1000 + i, 1, T0 - 100, T0 - 100)
    c.faltan = [(10 * i, 10 * i + n - 1, d, h, n) for i, (d, h, n) in enumerate(tramos, 1)]
    return alm


def _saltos(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("orderflow_salto ")]


# ------------------------------------------------------------------------------------------------- C7 · una linea
def test_mil_tramos_una_linea_y_uno_solo_la_de_siempre(caplog):
    caplog.set_level(logging.WARNING)
    alm = _almacen(tramos=[(T0 + 5.5, T0 + 8.25, 15)])
    alm._pierde(T0 + 60)
    uno = f"orderflow_salto venue={V} moneda=BTC faltan=15 desde={of._ts(T0 + 5).isoformat()} hasta={of._ts(T0 + 8).isoformat()}"
    assert _saltos(caplog) == [uno]
    caplog.clear()
    # mil, en desorden, y uno que aun puede llegar; ETH, la suya
    mil = [(T0 + 1 + i * 0.05, T0 + 1.04 + i * 0.05, 1 + i % 3) for i in range(1000)]
    alm = _almacen(tramos=[*mil[500:], *mil[:500], (T0 + 59, T0 + 61, 7)])
    alm.numeros["okx_swap", "ETH"] = _almacen(tramos=[(T0 + 2, T0 + 3, 4), (T0 + 4, T0 + 9, 5)]).numeros[V, "BTC"]
    alm._pierde(T0 + 60)
    assert _saltos(caplog) == [
        f"orderflow_salto venue={V} moneda=BTC faltan={sum(x[2] for x in mil)} desde={of._ts(T0 + 1).isoformat()} "
        f"hasta={of._ts(T0 + 50).isoformat()} tramos=1000",
        f"orderflow_salto venue=okx_swap moneda=ETH faltan=9 desde={of._ts(T0 + 2).isoformat()} hasta={of._ts(T0 + 9).isoformat()} tramos=2"]
    assert alm.numeros[V, "BTC"].de_un_dia(T0 + 70) == 1000  # el latido los sigue contando uno a uno
    alm._pierde(T0 + 60)
    assert len(_saltos(caplog)) == 2


async def test_por_el_servicio_cada_minuto_con_saltos_deja_una_linea(base, caplog):  # noqa: F811
    """Una de cada diez operaciones no llega en dos minutos: 60 tramos, dos lineas, y suman las que faltan."""
    caplog.set_level(logging.WARNING)
    fuera = [x for i, x in enumerate(OPS) if T0 <= x[1] / 1000 < T0 + 120 and i % 10 == 5]
    await vive(base, [(ms / 1000 + 0.1, n, ms) for n, ms in OPS if (n, ms) not in fuera])
    assert len(fuera) == 60 and len(_saltos(caplog)) == 2
    assert sum(int(x.split("faltan=")[1].split()[0]) for x in _saltos(caplog)) == 60


# ------------------------------------------------------------------------------------------------- N9 · un hueco partido es uno
async def _hereda(db, ahora) -> dict:
    alm = of.Almacen({}, {}, 0)
    await oc.hereda_saltos(_Pool(db), alm, ahora.timestamp())
    return alm.numeros


async def _cuenta(db, ahora) -> dict:
    return {k: c.de_un_dia(ahora.timestamp()) for k, c in (await _hereda(db, ahora)).items()}


async def _hueco(db, desde: int, minutos: int, activo: str = "BTC", salto: bool = True) -> None:
    motivo = _almacen(V, activo, [(T0 + 60 * desde + 1, T0 + 60 * desde + 3, 15)] if salto else ()).motivo(V, activo, T0 + 60 * desde, 57)
    assert (oc.CON_ELLA_ABIERTA in motivo) is salto
    await of.declara_hueco(db, V, activo, T0 + 60 * desde, T0 + 60 * (desde + minutos), "disconnect", motivo)


async def _cubre(db, minutos, activo: str = "BTC") -> None:
    await db.executemany("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,$3,60,10,true) "
                         "ON CONFLICT (symbol,ts,venue) DO UPDATE SET segundos = 60", [(M + i * MIN, V, activo) for i in minutos])


async def test_un_salto_partido_cuenta_uno_y_dos_huecos_cuentan_dos(base, tmp_path):  # noqa: F811
    """Siete minutos en una fila; se reponen tres sueltos y quedan cuatro trozos abiertos y tres repuestos: al arrancar es uno. Lo mismo si
    al reves lo que queda abierto es viejo, y si se repone entera. Otro hueco de la misma moneda, y el de otra, son otros."""
    await base.execute("DELETE FROM data_gap")
    await base.execute("DELETE FROM orderflow_cobertura")
    await _hueco(base, 0, 7)
    luego = M + 20 * MIN
    assert await _cuenta(base, luego) == {(V, "BTC"): 1}
    await _cubre(base, (1, 3, 5))
    await R.parte(base, [V], escribe=True, copias=tmp_path)
    assert await base.fetchval("SELECT count(*) FROM data_gap") == 7
    assert await _cuenta(base, luego) == {(V, "BTC"): 1}
    await _hueco(base, 10, 1)
    await _hueco(base, 12, 1, "ETH")
    await _hueco(base, 14, 1, "SOL", salto=False)  # un corte corriente no es un salto
    assert await _cuenta(base, luego) == {(V, "BTC"): 2, (V, "ETH"): 1}
    # de donde a donde iba el original, y el que antes acaba delante: es el primero que sale de la cuenta
    assert [*(await _hereda(base, luego))[V, "BTC"].perdidas] == [(T0, T0 + 420, 0), (T0 + 600, T0 + 660, 0)]
    # se repone el ultimo abierto: la fila entera sigue acabando donde acababa, aunque ese trozo ya no sea de app.orderflow
    await _cubre(base, (4, 6))
    await R.parte(base, [V], escribe=True, copias=tmp_path)
    fin = M + 7 * MIN + timedelta(days=1)
    assert [(await _cuenta(base, fin + d))[V, "BTC"] for d in (-timedelta(seconds=1), timedelta(0))] == [2, 1]
    await _cubre(base, range(7))
    await R.parte(base, [V], escribe=True, copias=tmp_path)
    assert await _cuenta(base, luego) == {(V, "BTC"): 2, (V, "ETH"): 1}


# ------------------------------------------------------------------------------------------------- N8 · la puerta de 72 h
def _con_salto(b, venue: str, activo: str, t: int, s: int) -> None:
    """El minuto y su hueco, con el motivo que escribe el servicio."""
    b.falta("orderflow", venue, activo, t, s, None)
    b.hueco("orderflow", venue, activo, t, t + 60, "disconnect", _almacen(venue, activo, [(t + 5, t + 5 + s, 15)]).motivo(venue, activo, t, 60 - s))


@pytest.mark.parametrize("venue,activo", [("deribit_perp", "ETH"), ("deribit_perp", "BTC"), ("okx_swap", "BTC"), ("binance_usdm", "SOL")])
def test_un_salto_es_nuestro_en_cualquier_bolsa(corre, banco, venue, activo):  # noqa: F811
    t = A + 7200
    _con_salto(banco, venue, activo, t, 3)
    assert causas(corre()[1]) == {("nuestro", POR): 3}
    banco.cae("orderflow", venue, t + 30)  # y se corto ademas en ese minuto
    assert causas(corre()[1]) == {("nuestro", POR): 3}


def test_deribit_callado_sigue_sin_ser_de_nadie_al_lado_de_un_salto(corre, banco):  # noqa: F811
    t = A + 7200
    banco.falta("orderflow", "deribit_perp", "ETH", t, 60)
    _con_salto(banco, "deribit_perp", "ETH", t + 60, 4)
    banco.falta("orderflow", "deribit_perp", "ETH", t + 120, 35)
    banco.falta("orderflow", "okx_spot", "ETH", t + 600, 50)  # fuera de Deribit, como estaba
    assert causas(corre()[1]) == {("nadie", "sin operaciones que oir"): 95, ("nuestro", POR): 4, ("nuestro", "sin clasificar"): 50}


def test_sin_diario_un_salto_se_sabe_y_un_minuto_callado_no():
    c, corriente = p72.Corte("orderflow", "deribit_perp", "ETH", A, 3), "orderflow: minuto con 57 s de 60 cubiertos por la conexion de deribit_perp"
    for motivo, debe in ((_almacen("deribit_perp", "ETH", [(A + 5, A + 8, 15)]).motivo("deribit_perp", "ETH", A, 57), ("nuestro", POR)),
                         (corriente, ("sin saber", "falta la fuente que lo diria"))):
        x = p72.Contexto(cortes={("orderflow", A): {("deribit_perp", "ETH"): c}}, diario=False,
                         huecos={("orderflow", "deribit_perp", "ETH"): [p72.Hueco(A, A + 60, "disconnect", m) for m in (corriente, motivo)]})
        assert p72.de_quien(c, x) == debe


# ------------------------------------------------------------------------------------------------- lo que se sabe con el minuto ya cerrado
@pytest.mark.parametrize("venue", NUMERAN)
def test_un_minuto_cerrado_que_baja_por_un_salto_lo_dice(monkeypatch, venue):
    """Leyendo 40 s tarde, BTC salta de +115 a +152 con ETH y SOL llegando: a los +190 su minuto se cierra con 60. Al leer la de +152
    baja, y su hueco dice que bajo y por que: el proceso siguiente lo cuenta y la puerta sabe de quien es."""
    dichos, declara = {}, of.declara_hueco

    async def apunta(conn, v, a, desde, hasta, evidencia, motivo, *metodo):
        dichos[v, a, desde] = motivo
        await declara(conn, v, a, desde, hasta, evidencia, motivo, *metodo)

    monkeypatch.setattr(of, "declara_hueco", apunta)
    f = ritmo()
    fuera = [n for t, n in f["BTC"] if M0 + 115 < t < M0 + 152]
    w = Dado(monkeypatch, venue, [(t + 40, a, ops) for t, a, ops in suelto(f, lambda a, _t, n: a == "BTC" and n in fuera)], inicio=M0 - 26)
    assert w.w.base.rebajas == [(venue, "BTC", M0 + 60, 60, 55)]
    assert dichos[venue, "BTC", M0 + 60].startswith(f"orderflow: minuto con 55 s de 60 cubiertos por la conexion de {venue}, y no 60; "
                                                    f"{oc.CON_ELLA_ABIERTA}{len(fuera)} operaciones de BTC en un tramo, de ")


# ------------------------------------------------------------------------------------------------- cada motivo, en su fila
async def test_un_salto_y_un_minuto_callado_seguidos_no_comparten_fila(base):  # noqa: F811
    """La fila guarda el motivo del primero: juntos, el salto que va detras de un minuto callado se leeria como calma, y al reves."""
    await base.execute("DELETE FROM data_gap")
    for _ in range(2):  # declararlo todo otra vez no cambia nada
        for minuto, salto in enumerate((False, False, True, True, False)):
            await _hueco(base, minuto, 1, salto=salto)
        filas = await base.fetch("SELECT start_ts, end_ts, strpos(detection_reason, $1) > 0 AS salto FROM data_gap ORDER BY 1", oc.CON_ELLA_ABIERTA)
        assert [((f["start_ts"] - M) // MIN, (f["end_ts"] - M) // MIN, f["salto"]) for f in filas] == [(0, 2, False), (2, 4, True), (4, 5, False)]


async def test_un_salto_que_se_sabe_con_su_primer_minuto_ya_cerrado_y_corto_no_se_pierde(base):  # noqa: F811
    """Solo opera BTC y se lee 40 s tarde: el minuto se cierra con 55 y el motivo corriente antes de llegar la de despues del salto. Al
    llegar pasa a decirlo (CAP-2), y el siguiente alarga su fila: una, como si se hubiera sabido a tiempo."""
    fuera = [x for x in OPS if T0 + 115 < x[1] / 1000 < T0 + 152]
    alm = await vive(base, [(ms / 1000 + 40, n, ms) for n, ms in OPS if (n, ms) not in fuera])
    assert await segundos(base) == [60, 60, 55, 27]
    filas = await base.fetch("SELECT * FROM data_gap ORDER BY start_ts")
    assert [((f["start_ts"] - M) // MIN, (f["end_ts"] - M) // MIN, oc.CON_ELLA_ABIERTA in f["detection_reason"]) for f in filas] == [(1, 3, True)]
    assert alm.numeros[V, "BTC"].de_un_dia(T0 + 400) == 1 and await _cuenta(base, M + 10 * MIN) == {(V, "BTC"): 1}


# ------------------------------------------------------------------------------------------------- con CIN-1: el minuto bajado por su fichero
def _filas(filas) -> list[tuple[int, int, bool]]:
    return [((f["start_ts"] - M) // MIN, (f["end_ts"] - M) // MIN, oc.CON_ELLA_ABIERTA in f["detection_reason"]) for f in filas]


@pytest.mark.parametrize("orden", [("salto", "fichero"), ("fichero", "salto")])
async def test_un_salto_y_los_minutos_bajados_por_su_fichero_cuentan_uno(base, tmp_path, orden):  # noqa: F811
    """El salto es del minuto 1. orderflow_bordes baja el 0 y el 2, que decian 60 s, y declara el 3, que no tenia ni fila ni hueco. En el
    latido, que es lo que lee K92c, es un salto; y lo sigue siendo si se repone, que ya no se baja otra vez (L73-R)."""
    await base.execute("DELETE FROM data_gap")
    await base.execute("DELETE FROM orderflow_cobertura")
    await _cubre(base, (0, 1, 2, 4))

    async def baja(*minutos: int) -> list[bool]:
        return [await B._escribe(base, V, "BTC", M + i * MIN, B.Juicio("corto", 40, "12 de las 20 operaciones de su fichero", fila=i != 3, guardadas=12))
                for i in minutos]

    async def latido() -> str:
        alm, ahora = of.Almacen({}, {}, 0), M + 20 * MIN
        await oc.hereda_saltos(_Pool(base), alm, ahora.timestamp())
        return of.estado(alm, SALUD, ahora.timestamp())[1].split("saltos_24h=")[1].split()[0]

    for que in orden:
        if que == "fichero":
            assert await baja(0, 2, 3) == [True] * 3
        else:
            await base.execute("UPDATE orderflow_cobertura SET segundos = 57 WHERE ts = $1", M + MIN)
            await _hueco(base, 1, 1)
    assert await baja(1) == [False]  # el del salto ya no dice 60: su fichero no lo vuelve a declarar
    abiertas = "SELECT * FROM data_gap WHERE status = 'unrecoverable' ORDER BY start_ts"
    assert _filas(await base.fetch(abiertas)) == [(0, 1, False), (1, 2, True), (2, 4, False)]
    assert await latido() == f"{V}/BTC:1"
    await _cubre(base, (1,))
    await R.parte(base, [V], escribe=True, copias=tmp_path)
    assert _filas(await base.fetch(abiertas)) == [(0, 1, False), (2, 4, False)] and await latido() == f"{V}/BTC:1"
    assert await baja(1) == [False] and await base.fetchval("SELECT count(*) FROM data_gap") == 3

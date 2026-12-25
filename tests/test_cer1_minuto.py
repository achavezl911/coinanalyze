"""CER-1 · «celdas enteras» solo si se comprobo, el minuto de 60 s que se queda sin confirmar, la lista de los cortos y el nivel de la parada.

Un minuto que perdio cinta por su tope decia siempre «celdas enteras». Del 2026-12-15 al 20 lo dijeron cuatro que no lo estaban: a los cortos
que decian 60 s les seguia un minuto cortado (9 de 9, CAP4-N11). Contra Postgres: lo que decide es lo que queda escrito."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from l76a_base import ayer, esquema, k04, nombre  # noqa: F401 -- las fixtures
from test_l73r_rafagas import _Pool

from app import orderflow as of
from scripts import orderflow_repone as R

V = "binance_usdm"
RAIZ = Path(__file__).resolve().parents[1]
ROTA = "orderflow: 5 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE)"


@pytest.fixture(autouse=True)
def _instante() -> None:
    global T0
    T0 = ayer() + 7 * 3600


def _alm(**antes) -> of.Almacen:
    return of.Almacen(dict.fromkeys(of.ACTIVOS, D(1)), dict.fromkeys(of.ACTIVOS, D(10**12)), T0)


def _oye(alm, desde: float, hasta: float) -> None:
    if not alm.coberturas[V].abierta():
        alm.coberturas[V].abre(desde)
    for x in range(int(desde), int(hasta) + 1, 5):
        for a in of.ACTIVOS:
            alm._oye(V, a, x)


def _pon(alm, minuto: int = 0, activo: str = "BTC", n: int = 5) -> None:
    t = T0 + 60 * minuto + 30
    alm.anade(V, [of.Op(activo, int(t * 1000), D(100), D(1), D(100), True, f"{activo}{minuto}")], t + 1)
    alm.rota[V, activo, T0 + 60 * minuto] = n


async def _filas(c, activo: str = "BTC") -> list[tuple]:
    return [(int((f["start_ts"] - of._ts(T0)) / timedelta(minutes=1)), f["evidence_type"], json.loads(f["recovery_metadata"])["method"],
             f["detection_reason"]) for f in await c.fetch(
                 "SELECT * FROM data_gap WHERE exchange=$1 AND symbol=$2 ORDER BY start_ts, evidence_type", V, activo)]


async def _seg(c, activo: str = "BTC") -> list[int]:
    return [f[0] for f in await c.fetch("SELECT segundos FROM orderflow_cobertura WHERE venue=$1 AND symbol=$2 ORDER BY ts", V, activo)]


async def _corre(c, alm, *ts, **k) -> None:
    for t in ts:
        assert await of.vuelca(_Pool(c), None, alm, T0 + t, T0, **k)


async def test_el_corto_que_decia_60_se_queda_sin_confirmar_con_su_hueco(esquema, k04):  # noqa: F811
    """Los de F6: perdio cinta, dice 60 s y en el minuto siguiente se corta la conexion."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 70)
    _pon(alm)
    alm.cierra(V, T0 + 70)
    _oye(alm, T0 + 75, T0 + 200)
    await _corre(c, alm, 131)
    assert await _seg(c) == [60, 55]  # el siguiente aun no se ha cerrado
    assert await _filas(c) == [(0, "queue_full", of.TOPE, ROTA)]  # y sus celdas ya no se dan por enteras
    await _corre(c, alm, 191)
    assert (await _seg(c))[:2] == [59, 55]
    sin = "orderflow: minuto sin confirmar: perdio cinta por su tope y la conexion de binance_usdm se corto en el siguiente (55 s de 60)"
    assert [x for x in await _filas(c) if x[0] == 0] == [(0, "disconnect", of.SIN_COBERTURA, sin), (0, "queue_full", of.SIN_COBERTURA, ROTA)]
    # la reposicion lo toma: es corto y su hueco es de los que ella cierra
    assert "disconnect" in R.COBERTURA and not alm.por_confirmar and alm.firmes[V, "BTC", T0] == 59
    assert [x[1] for x in await _filas(c, "ETH")] == ["disconnect"] and await _seg(c, "ETH") == [60, 55, 60]  # ETH no perdio cinta: no se toca
    antes = await _filas(c)
    await _corre(c, alm, 192, 251)
    assert await _filas(c) == antes and (await _seg(c))[:2] == [59, 55]  # repetido, nada cambia
    rc, texto = k04()
    assert rc == 0, texto


@pytest.mark.parametrize(("corte", "marca"), [(59.9, False), (60.0, True), (60.1, True), (119.0, True), (120.0, False), (125.0, False)])
async def test_solo_un_corte_en_el_minuto_siguiente_y_en_su_borde(esquema, corte, marca):  # noqa: F811
    """Antes, el minuto ya sale corto por si mismo; despues, el siguiente se oyo entero."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + corte)
    _pon(alm)
    for a in of.ACTIVOS:
        alm._oye(V, a, T0 + corte)
    alm.cierra(V, T0 + corte)
    _oye(alm, T0 + corte + 3, T0 + 260)
    await _corre(c, alm, 131, 191, 251)
    motivos = [x[3] for x in await _filas(c) if x[0] == 0]
    assert any("sin confirmar" in x for x in motivos) == marca
    assert (await _seg(c))[0] == (59 if corte <= 119 else 60)
    assert any(of.ENTERAS in x for x in motivos) == (corte >= 120)


@pytest.mark.parametrize(("cierre", "marca"), [(None, False), (59.9, False), (60.0, True), (119.9, True), (120.0, False)])
def test_el_siguiente_corto_por_otra_cosa_no_marca(cierre, marca):
    """Le faltan segundos por un activo mudo o por un salto en los numeros, con la conexion abierta: eso no dice nada del de antes."""
    alm = _alm()
    alm.coberturas[V].tramos = [(T0, None if cierre is None else T0 + cierre)]
    alm.proximo_final = T0 + 180
    alm.por_confirmar = {(V, "BTC", T0)}
    alm.cierre = {(V, "BTC", T0 + 60): 55}
    alm.por_resolver()
    assert bool(alm.sin_confirmar) == marca and not alm.por_confirmar


@pytest.mark.parametrize("tarde", [140, 200, 260, 330, 390])
async def test_con_la_escritura_atrasada_tambien_se_marca(esquema, tarde):  # noqa: F811
    """La cinta se pierde cuando la base va atrasada, y entonces se cierran varios minutos de una vez: el corte se mira antes de podarlo."""
    _, c = esquema
    alm = _alm()
    alm.proximo_primera = alm.proximo_final = T0
    _oye(alm, T0, T0 + 70)
    _pon(alm)
    alm.cierra(V, T0 + 70)
    _oye(alm, T0 + 75, T0 + tarde)
    await _corre(c, alm, tarde, tarde + 1)
    assert (await _seg(c))[:2] == [59 if tarde > 190 else 60, 55]  # y en la vuelta de despues, sin nada que cerrar, tampoco baja mas
    _oye(alm, T0 + tarde, T0 + 530)
    await _corre(c, alm, 465, 525)
    assert (await _seg(c))[:7] == [59, 55, 60, 60, 60, 60, 60] and not alm.sin_confirmar  # y a ningun otro se le quita nada
    assert [x[1] for x in await _filas(c) if x[0] == 0] == ["disconnect", "queue_full"]


async def test_si_la_base_cae_al_bajarlo_se_baja_en_la_siguiente(esquema, monkeypatch):  # noqa: F811
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 70)
    _pon(alm)
    alm.cierra(V, T0 + 70)
    _oye(alm, T0 + 75, T0 + 200)
    await _corre(c, alm, 131)
    rebaja = of.rebaja_minuto

    async def cae(*a):
        await rebaja(*a)
        raise ConnectionError("a medias")
    with monkeypatch.context() as p:
        p.setattr(of, "rebaja_minuto", cae)
        assert not await of.vuelca(_Pool(c), None, alm, T0 + 191, T0)
    assert (await _seg(c))[0] == 60 and alm.firmes[V, "BTC", T0] == 60  # deshecho en la base, y la memoria no dice otra cosa
    await _corre(c, alm, 196)
    assert (await _seg(c))[0] == 59 and alm.firmes[V, "BTC", T0] == 59 and not alm.sin_confirmar


async def test_entero_y_con_el_siguiente_entero_dice_lo_de_siempre(esquema):  # noqa: F811
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 260)
    _pon(alm)
    await _corre(c, alm, 131, 191)
    assert await _filas(c) == [(0, "queue_full", of.TOPE, ROTA + of.ENTERAS)] and (await _seg(c))[:2] == [60, 60]


async def test_corto_por_si_mismo_no_dice_que_sus_celdas_esten_enteras(esquema):  # noqa: F811
    """El del 2026-12-10 13:30Z en la muestra: 51 s y «celdas enteras»."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0 + 9, T0 + 260)
    _pon(alm)
    await _corre(c, alm, 131, 191)
    assert (await _seg(c))[0] == 51 and [x[3] for x in await _filas(c) if x[1] == "queue_full"] == [ROTA]


@pytest.mark.parametrize(("para", "vuelca"), [(90, 90), (119.5, 125)])  # el siguiente, a medias o ya cerrado en la misma parada
async def test_una_parada_nuestra_no_es_un_corte(esquema, para, vuelca):  # noqa: F811
    """En la muestra, de cinco minutos seguidos de un arranque nuestro, los cinco estaban enteros. No se marca, y tampoco se afirma."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + para)
    _pon(alm)
    alm.cierra(V, T0 + para)
    await _corre(c, alm, vuelca, apagando=True)
    assert (await _seg(c))[0] == 60 and [x for x in await _filas(c) if x[0] == 0] == [(0, "queue_full", of.TOPE, ROTA)]


async def test_lo_repuesto_no_se_vuelve_a_bajar(esquema):  # noqa: F811
    """Entre que se cierra y que se sabe del siguiente, una reposicion lo dejo entero: su hueco de cobertura ya lo dice (REBAJA_SQL)."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 70)
    _pon(alm)
    alm.cierra(V, T0 + 70)
    _oye(alm, T0 + 75, T0 + 200)
    await _corre(c, alm, 131)
    await of.declara_hueco(c, V, "BTC", T0, T0 + 60, "disconnect", "repuesto")
    await _corre(c, alm, 191)
    assert (await _seg(c))[0] == 60 and not any("sin confirmar" in x[3] for x in await _filas(c)) and not alm.por_confirmar


async def test_el_que_lo_comprobo_y_el_que_no_no_comparten_fila(esquema):  # noqa: F811
    """Una fila guarda el motivo de su primer minuto: alargada, diria «celdas enteras» de uno del que no se sabe."""
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 145)
    _pon(alm, 0), _pon(alm, 1)
    alm.cierra(V, T0 + 145)
    _oye(alm, T0 + 150, T0 + 260)
    await _corre(c, alm, 131, 191)
    assert [x for x in await _filas(c) if x[1] == "queue_full"] == [(0, "queue_full", of.TOPE, ROTA + of.ENTERAS), (1, "queue_full", of.TOPE, ROTA)]


async def test_el_que_baja_despues_deja_de_decir_que_sus_celdas_estan_enteras(esquema):  # noqa: F811
    _, c = esquema
    alm = _alm()
    _oye(alm, T0, T0 + 260)
    _pon(alm)
    await _corre(c, alm, 131)
    assert await of.rebaja_minuto(c, V, "BTC", T0, 60, 40, "disconnect", "orderflow: se supo despues")
    assert [x[2:] for x in await _filas(c) if x[1] == "queue_full"] == [(of.SIN_COBERTURA, ROTA)]


# --------------------------------------------------------------------------------------------- la lista para la reposicion


async def test_la_lista_de_los_cortos_contra_la_vela(esquema):  # noqa: F811
    """En el formato que lee --lista, con la cabecera que pide --recibe. Sale el que suma menos que la vela; no el del borde, ni el que la vela
    trae de menos, ni el que no dice 60, ni el de una hora sin sumar, ni una bolsa sin vela. Se pregunta dia a dia: los dos minutos de una
    medianoche salen, y una vez, tambien con la zona horaria de produccion."""
    nom, c = esquema
    casos = {  # minuto -> (venue, segundos, operaciones, lo que suma o None, la vela)
        0: (V, 60, 9, "72", 100), 1: (V, 60, 9, "99.9", 100), 2: (V, 60, 9, "99.89", 100), 3: (V, 60, 9, "110", 100), 4: (V, 59, 9, "10", 100),
        5: (V, 60, 9, None, 100), 6: (V, 60, 0, None, 100), 7: ("bybit_linear", 60, 9, "10", 100), 8: (V, 60, 0, None, 0),
        -421: (V, 60, 0, None, 100), -420: (V, 60, 0, None, 100)}
    for m, (venue, seg, n, suma, vela) in casos.items():
        ts = of._ts(T0 + 60 * m)
        for activo in ("BTC", "ETH"):  # dos monedas en el mismo minuto son una linea
            await c.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES($1,$2,$3,$4,$5,true)",
                            ts, venue, activo, seg, n)
            if suma:
                await c.execute("INSERT INTO orderflow_minuto(ts,venue,symbol,compra_base,venta_base,compra_usd,venta_usd,compras,ventas,"
                                "compra_grande_usd,venta_grande_usd,compras_grandes,ventas_grandes) VALUES($1,$2,$3,$4,0,1,0,1,0,0,0,0,0)", ts, venue, activo, D(suma))
            await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',1,1,1,1,$3,0,1,0) "
                            "ON CONFLICT DO NOTHING", ts, f"{activo}USDT_PERP.A", float(vela))
    guion = (RAIZ / "tools/minutos_cortos.sql").read_text(encoding="utf-8")

    def psql(que: str) -> str:
        return subprocess.run(["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-d", os.environ["TEST_DATABASE_URL"]], text=True, capture_output=True,
                              input=f"SET search_path TO \"{nom}\", public; SET TIME ZONE 'America/Mexico_City';\n{que}", check=True).stdout
    sale = psql(guion)
    salen = [of._ts(T0 + 60 * m) for m in (-421, -420, 0, 2, 6)]
    assert sale == "venue\tminuto\n" + "".join(f"{V}\t{t:%Y-%m-%dT%H:%M}\n" for t in salen)
    assert R.lee_lista(sale) == ({V: salen}, 0)
    assert "[lista-cinta]=$'" + sale.splitlines()[0].replace("\t", "\\t") + "'" in (RAIZ / "deploy/140/coin-op").read_text(encoding="utf-8")
    # cada consulta lleva escrito su dia, y juntos no dejan hueco: es lo que le permite ir por la clave
    dias = re.findall(r"c\.ts >= '([^']+)' AND c\.ts < '([^']+)'", psql(guion.replace("\\gexec", ";")))
    assert len(dias) >= 40 and all(a[1] == b[0] for a, b in zip(dias, dias[1:], strict=False)) and dias[0][0] == "2026-11-10 18:00:00-06"


# --------------------------------------------------------------------------------------------- el nivel de la parada


async def _tarda() -> None:
    await asyncio.sleep(30)


async def _dice(x: bool) -> bool:
    return x


async def test_solo_es_un_error_lo_que_no_se_guarda(caplog):
    """15 de 15 paradas dejaban un ERROR por las tareas que tardan, con todo guardado."""
    caplog.set_level(logging.INFO, "app.orderflow")
    for que in ("tareas", "pool", "cerrojo", "vuelca"):
        assert await of._acota(_tarda(), 0.01, que) is False
    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        *(("WARNING", f"orderflow_apagado {q} no acabo en 0.0 s") for q in ("tareas", "pool", "cerrojo")),
        ("ERROR", "orderflow_apagado vuelca no acabo en 0.0 s")]
    assert await of._acota(_dice(True), 1, "vuelca") is True and await of._acota(_dice(False), 1, "vuelca") is False
    assert await of._acota(asyncio.sleep(0), 1, "pool") is True  # un paso que no dice nada, acaba bien


@pytest.mark.parametrize("guarda", [True, False])
async def test_la_parada_entera(monkeypatch, caplog, guarda):
    from test_orderflow_robusto import APAGADO, _Base, _Own, _run_con_dobles
    from test_orderflow_robusto import _Pool as PoolParada

    async def terca(*_a, **_k):  # una tarea que no se deja cancelar en su plazo, como la de cada socket en 140
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            await asyncio.sleep(1)

    async def cae(*_a, **_k):
        await asyncio.sleep(0.05)
        raise RuntimeError("a proposito")

    base = _Base()
    _run_con_dobles(monkeypatch, PoolParada(base), _Own(base), latido=cae)
    monkeypatch.setattr(of, "poda", terca)
    monkeypatch.setattr(of, "vuelca", lambda *_a, **_k: _dice(guarda))
    for n in APAGADO:
        monkeypatch.setattr(of, n, 0.2, raising=False)
    caplog.set_level(logging.INFO, "app.orderflow")
    with pytest.raises(RuntimeError, match="a proposito"):
        await of.run()
    dichos = {(r.levelname, r.getMessage()) for r in caplog.records if "orderflow_apagado" in r.getMessage()}
    assert ("WARNING", "orderflow_apagado tareas no acabo en 0.2 s") in dichos
    assert {x for x in dichos if x[0] == "ERROR"} == (set() if guarda else {("ERROR", "orderflow_apagado lo pendiente NO se guardo entero")})

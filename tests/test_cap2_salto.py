"""CAP-2 (CIN2-N10) · un salto que se sabe con su primer minuto ya cerrado, y corto: el hueco de ese minuto pasa a decirlo, y la puerta de 72 h
cuenta esos segundos como nuestros. Postgres de verdad, el servicio de verdad y puerta72 leyendo con sus propias consultas."""
from __future__ import annotations

import pytest
from test_cin2_base import T0
from test_cin2_cierre import _almacen, _cuenta, _hueco
from test_cin2_saltos import NO_NUMERAN, NUMERAN
from test_lr2_copia import base  # noqa: F401 -- fixture
from test_orderflow import _Pool
from test_orderflow_repone_pg import MIN, M, V, bd, dsn  # noqa: F401 -- dsn y bd son fixtures

from app import orderflow as of
from app import orderflow_cobertura as oc
from app.escucha import Numeros
from tests.puerta72_banco import p72

POR = "faltan operaciones con la conexion abierta"
OPS = [(7_000_001 + i, (T0 - 70) * 1000 + 200 * i) for i in range(5 * 420)]  # (numero, ms): cinco por segundo
FALTAN = [x for x in OPS if T0 + 115 < x[1] / 1000 < T0 + 152]                 # del :55 del minuto 1 al :32 del 2


async def vive(bd, venue: str, tarde: float, faltan=FALTAN, ops_=OPS) -> of.Almacen:  # noqa: F811
    """El servicio con solo BTC en `venue`, leyendo `tarde` segundos tarde; escribe cada 5 s."""
    alm = of.Almacen(dict.fromkeys(of.ACTIVOS, of.Decimal(1)), dict.fromkeys(of.ACTIVOS, of.Decimal(10**7)), T0 - 70)
    alm.abre(venue, T0 - 70, T0 - 70)
    escrito, numera = T0 - 60, venue in NUMERAN
    leidas = [(ms / 1000 + tarde, n, ms) for n, ms in ops_ if (n, ms) not in faltan]
    for t, n, ms in sorted(leidas):
        while escrito + 5 <= t:
            escrito += 5
            assert await of.vuelca(_Pool(bd), None, alm, escrito, T0 - 600)
        ops = [of.Op("BTC", ms, of.Decimal(100000), of.Decimal(1), of.Decimal(100000), True, str(n), n if numera else 0, 1 if numera else 0)]
        alm.anade(venue, ops, t, alm.lee(venue, ops, t))
    for _ in range(2):                                                       # la misma escritura otra vez no cambia nada
        assert await of.vuelca(_Pool(bd), None, alm, escrito + 1, T0 - 600)
    for tabla in ("data_gap WHERE exchange", "orderflow_cobertura WHERE venue"):
        await bd.execute(f"DELETE FROM {tabla} <> $1 OR symbol <> 'BTC'", venue)
    await bd.execute("DELETE FROM orderflow_cobertura WHERE ts < $1 OR ts >= $2", M, M + 4 * MIN)
    await bd.execute("DELETE FROM data_gap WHERE end_ts <= $1", M)
    return alm


async def puerta(bd, venue: str) -> dict[int, tuple[str, str, int]]:  # noqa: F811
    """{minuto: (dueno, por que, segundos)} segun puerta72, que lee las dos tablas con sus consultas."""
    huecos = [p72.Hueco(f["desde"], f["hasta"], f["prueba"], f["motivo"], f["recuperado"], f["repone"])
              for f in await bd.fetch(p72.q_huecos(T0, T0 + 600)[0])]
    cortes = [p72.Corte("orderflow", f["venue"], f["symbol"], f["t"], 60 - f["s"])
              for f in await bd.fetch(p72.q_cobertura("orderflow", T0, T0 + 600)[0]) if f["s"] < 60]
    x = p72.Contexto(cortes={("orderflow", c.t): {(venue, "BTC"): c} for c in cortes}, huecos={("orderflow", venue, "BTC"): huecos})
    return {(c.t - T0) // 60: (*p72.de_quien(c, x), c.s) for c in cortes}


async def filas(bd) -> list[tuple[int, int, bool]]:  # noqa: F811
    return [((f["start_ts"] - M) // MIN, (f["end_ts"] - M) // MIN, oc.CON_ELLA_ABIERTA in f["detection_reason"])
            for f in await bd.fetch("SELECT * FROM data_gap ORDER BY start_ts, end_ts, evidence_type")]


# El minuto 1 se cierra en el volcado de los +190 s, y la que descubre el salto es de los +152: leida 37,9 s tarde llega antes; a los 38,1 no.
@pytest.mark.parametrize("tarde", [0.1, 37.9, 38.1, 40.0])
@pytest.mark.parametrize("venue", NUMERAN)
async def test_el_minuto_que_ya_estaba_cerrado_tambien_lo_dice(base, venue, tarde):  # noqa: F811
    alm = await vive(base, venue, tarde)
    segundos = [f["segundos"] for f in await base.fetch("SELECT segundos FROM orderflow_cobertura ORDER BY ts")]
    assert segundos[:3] == [60, 55, 27]
    assert await filas(base) == [(1, 3, True)]                               # una fila, como si se hubiera sabido a tiempo
    motivo = await base.fetchval("SELECT detection_reason FROM data_gap")
    assert motivo.startswith(f"orderflow: minuto con 55 s de 60 cubiertos por la conexion de {venue}; {oc.CON_ELLA_ABIERTA}{len(FALTAN)} "
                             "operaciones de BTC en un tramo, de ")
    assert await puerta(base, venue) == {1: ("nuestro", POR, 5), 2: ("nuestro", POR, 33)}
    # y un proceso nuevo cuenta un salto, no dos
    cuenta = alm.numeros[venue, "BTC"]
    assert cuenta.de_un_dia(T0 + 400) + len(cuenta.faltan) == 1 and await _cuenta(base, M + 10 * MIN) == {(venue, "BTC"): 1}


@pytest.mark.parametrize("venue", NO_NUMERAN)
async def test_quien_no_numera_se_queda_como_estaba(base, venue):  # noqa: F811
    await vive(base, venue, 40.0)
    assert not any(salto for *_, salto in await filas(base))


async def test_deribit_callado_de_verdad_sigue_sin_ser_de_nadie(base):  # noqa: F811
    """Ninguna operacion en ese rato y la siguiente lleva el numero siguiente: no falta nada."""
    quietas = [ms for n, ms in OPS if (n, ms) not in FALTAN]
    await vive(base, "deribit_perp", 40.0, [], [(7_000_001 + i, ms) for i, ms in enumerate(quietas)])
    assert not any(salto for *_, salto in await filas(base))
    assert {x[0] for x in (await puerta(base, "deribit_perp")).values()} <= {"nadie"}


async def test_si_ademas_bajan_los_segundos_lo_dice_igual(base):  # noqa: F811
    """El minuto 1 se cerro con 55 por el salto que no se sabia, y al saberse baja: la base bajaba la cuenta y dejaba el motivo de antes."""
    alm = _cerrado([(T0 + 100.5, T0 + 125.0, 80)], 3)
    await _cobertura(base, {1: 45})
    alm.firmes = {(V, "BTC", T0 + 60): 45}
    alm.segundos = lambda v, a, m, ahora: 40                                  # type: ignore[method-assign]
    await _hueco(base, 1, 1, salto=False)
    await vuelca(base, alm)
    assert await filas(base) == [(1, 2, True)]
    assert "minuto con 40 s de 60" in await base.fetchval("SELECT detection_reason FROM data_gap")
    assert await base.fetchval("SELECT segundos FROM orderflow_cobertura") == 40


# ------------------------------------------------------------------------------------------------- la fila que junta varios minutos
def _cerrado(tramos, hasta: int) -> of.Almacen:
    """Un proceso con los minutos de antes de `hasta` cerrados y esos tramos sin oir."""
    alm = _almacen(tramos=tramos)
    alm.primer_minuto, alm.proximo_primera, alm.proximo_final = T0 - 600, T0 + 60 * hasta + 60, T0 + 60 * hasta
    alm.coberturas = {V: alm.coberturas[V]}
    return alm


async def vuelca(bd, alm) -> None:  # noqa: F811
    assert await of.vuelca(_Pool(bd), None, alm, alm.proximo_final + 100, T0 - 600)


async def _cobertura(bd, segundos: dict[int, int]) -> None:  # noqa: F811
    await bd.executemany("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) VALUES ($1,$2,'BTC',$3,1,true)",
                         [(M + i * MIN, V, s) for i, s in segundos.items()])


def _tramo(a: float, b: float) -> tuple[float, float, int]:
    return T0 + 60 * a, T0 + 60 * b, 9


@pytest.mark.parametrize(("hueco", "tramos", "queda"), [
    pytest.param((0, 4), [_tramo(2.5, 3.5)], [(0, 2, False), (2, 4, True)], id="los dos ultimos"),
    pytest.param((0, 4), [_tramo(0.5, 0.6)], [(0, 1, True), (1, 4, False)], id="el primero"),
    pytest.param((0, 4), [_tramo(1.5, 1.6)], [(0, 1, False), (1, 2, True), (2, 4, False)], id="uno de en medio"),
    pytest.param((0, 4), [_tramo(0.5, 0.6), _tramo(2.5, 2.6)], [(0, 1, True), (1, 2, False), (2, 3, True), (3, 4, False)], id="dos sueltos"),
    pytest.param((1, 3), [_tramo(0.5, 9)], [(1, 3, True)], id="entera, y el salto llega a un minuto sin cerrar"),
    pytest.param((0, 2), [_tramo(2, 2.5)], [(0, 2, False)], id="el salto empieza donde acaba la fila"),
    pytest.param((2, 4), [(T0 + 60, T0 + 120 - 0.001, 9)], [(2, 4, False)], id="acaba en el ultimo ms de antes"),
    pytest.param((2, 4), [(T0 + 60, T0 + 120, 9)], [(2, 3, True), (3, 4, False)], id="acaba en su primer ms"),
])
async def test_cada_minuto_en_una_fila_y_ninguno_dice_lo_que_no_le_paso(base, hueco, tramos, queda):  # noqa: F811
    await base.execute("DELETE FROM data_gap")
    await base.execute("DELETE FROM orderflow_cobertura")
    await _cobertura(base, {i: 10 + i for i in range(5)})
    await _hueco(base, hueco[0], hueco[1] - hueco[0], salto=False)
    alm = _cerrado(tramos, 4)
    await vuelca(base, alm)
    assert await filas(base) == queda
    for f in await base.fetch("SELECT * FROM data_gap WHERE start_ts > $1", M + hueco[0] * MIN):    # el primer minuto de cada fila, con lo suyo
        assert f"minuto con {10 + (f['start_ts'] - M) // MIN} s de 60" in f["detection_reason"]
    antes = [tuple(f) for f in await base.fetch("SELECT * FROM data_gap ORDER BY id")]
    alm.dichos.clear()                                                        # como si el COMMIT se hubiera quedado sin respuesta
    await vuelca(base, alm)
    assert [tuple(f) for f in await base.fetch("SELECT * FROM data_gap ORDER BY id")] == antes


async def _uno(bd) -> of.Almacen:  # noqa: F811
    await bd.execute("DELETE FROM data_gap")
    await bd.execute("DELETE FROM orderflow_cobertura")
    await _cobertura(bd, {1: 50})
    await _hueco(bd, 1, 1, salto=False)
    return _cerrado([_tramo(1.8, 3.5)], 3)


async def test_si_la_base_falla_se_vuelve_a_mirar(base, monkeypatch):  # noqa: F811
    alm = await _uno(base)

    async def cae(*_a):
        raise OSError("sin base")
    monkeypatch.setattr(of, "dice_salto", cae)
    assert await of.vuelca(_Pool(base), None, alm, alm.proximo_final + 100, T0 - 600) is False and not alm.dichos
    assert alm.por_decir()[0] == [(V, "BTC", T0 + 60, T0 + 180)]


async def test_el_cierre_que_hay_que_repetir_ya_tiene_su_hueco_y_tambien_lo_dice(base):  # noqa: F811
    """El minuto 1 se cerro detras de uno que cambio entretanto: su cierre se repite, pero no vuelve a declarar su hueco."""
    alm = await _uno(base)
    alm.proximo_final, alm.cerrados = T0, {T0 + 60}
    assert alm.por_decir()[0] == [(V, "BTC", T0 + 60, T0 + 120)]
    await vuelca(base, alm)
    assert (1, True) in [(a, salto) for a, _, salto in await filas(base)]


async def test_un_tramo_se_mira_una_vez_y_se_olvida_con_su_minuto(base, monkeypatch):  # noqa: F811
    alm, veces, dice = await _uno(base), [], of.dice_salto

    async def cuenta(*a):
        veces.append(a[2:6])
        await dice(*a)
    monkeypatch.setattr(of, "dice_salto", cuenta)
    for _ in range(3):
        await vuelca(base, alm)
    assert veces == [(V, "BTC", T0 + 60, T0 + 180)] and await filas(base) == [(1, 2, True)]
    alm.cerrados_hasta(set(), T0 + 211)
    assert not alm.dichos


async def test_sin_probar_que_numera_no_se_dice_nada_y_al_probarse_si(base):  # noqa: F811
    alm = await _uno(base)
    cuenta, faltan = alm.numeros[V, "BTC"], alm.numeros[V, "BTC"].faltan
    alm.numeros[V, "BTC"] = nueva = Numeros()
    nueva.faltan = faltan
    await vuelca(base, alm)
    assert await filas(base) == [(1, 2, False)]
    alm.numeros[V, "BTC"] = cuenta
    await vuelca(base, alm)
    assert await filas(base) == [(1, 2, True)]


@pytest.mark.parametrize("cambio", ["status = 'recovered', recovered_at = now()", "recovery_metadata = recovery_metadata || '{\"partido\": {\"id\": 1}}'",
                                    "evidence_type = 'queue_full'"])
async def test_lo_repuesto_y_la_falta_de_cinta_no_se_tocan(base, cambio):  # noqa: F811
    alm = await _uno(base)
    await base.execute(f"UPDATE data_gap SET {cambio}")
    antes = [tuple(f) for f in await base.fetch("SELECT * FROM data_gap")]
    await vuelca(base, alm)
    assert [tuple(f) for f in await base.fetch("SELECT * FROM data_gap")] == antes


async def test_dos_filas_pisadas_no_tiran_el_volcado(base):  # noqa: F811
    """De antes de L32-P puede haber dos corrientes que empiezan igual: recortar una a los minutos de la otra chocaria con la clave unica."""
    alm = await _uno(base)
    await base.execute("""INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,
        detection_source,status,resolved_at) SELECT feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts+interval '3 min',evidence_type,
        detection_reason,detection_source,status,resolved_at FROM data_gap""")
    alm.numeros[V, "BTC"].faltan = [(10, 18, T0 + 100, T0 + 110, 9)]
    await vuelca(base, alm)
    assert (1, 2, True) in await filas(base)

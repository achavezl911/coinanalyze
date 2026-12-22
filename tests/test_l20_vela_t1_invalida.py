"""L20 (hallazgo Z1-13): la vela de 1 min que cruza T1 puede ser tambien la ultima de una vela del perfil que cierra en
contra. El lote sale en T1 igual, pero el plan acaba con esa vela: un T2 o un T3 posterior ya no es suyo. L20-R: lo
mismo si esa vela, tras abrir mas alla de T1, toca el stop.

Mismo plan y mismas velas de prueba que test_entradas_resolutor.py: referencia 100, stop 99, T1 102 / T2 103 / T3 104,
nivel 99.5, tolerancia 1.5 bps. El corto es el largo reflejado alrededor de 100, con precios positivos.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta

import pytest
from test_entradas_resolutor import espejo_fila, espejo_velas, fila, tarde, velas

from app.entradas import resolutor as RES

LADOS = ("largo", "corto")
# la ultima vela de 1 min de una vela del perfil, y una hora posterior antes de caducar
ULTIMA = {"intradia": "2026-10-12T20:29", "swing": "2026-10-12T23:59"}
LUEGO = {"intradia": "2026-10-12T21:00", "swing": "2026-10-13T01:00"}
T1_EN_CONTRA = (100.0, 102.5, 99.2, 99.3)      # cruza T1, no toca el stop y cierra bajo el nivel
T1_A_FAVOR = (100.0, 102.5, 99.2, 101.0)       # la misma vela con otro cierre
T2_Y_T3 = (101.0, 104.5, 101.0, 104.0)


def _caso(lado: str, perfil: str, cambios: dict, quita: tuple[str, ...] = ()) -> tuple[dict, list[dict]]:
    f = fila(perfil)
    vs = velas(f, cambios, quita)
    if lado == "largo":
        return f, vs
    g = espejo_fila(f)
    p = g["foto"]["plan"]
    p["stop"]["precio"] += 200
    p["objetivos"] = [x + 200 for x in p["objetivos"]]
    p["invalidacion"]["nivel"] += 200
    p["entrada"]["referencia"]["precio"] += 200
    return g, [{k: (x if k == "ts" else x + 200) for k, x in v.items()} for v in espejo_velas(vs)]


def _resuelve(lado: str, perfil: str, cambios: dict, ahora: datetime | None = None, quita: tuple[str, ...] = ()) -> dict:
    f, vs = _caso(lado, perfil, cambios, quita)
    return RES.resolver(f, vs, ahora or tarde(f))


def _z(hora: str) -> str:
    return hora + ":00Z"


def _cruces(r: dict) -> list[tuple]:
    return [(r[t]["cruzado"], r[t]["instante"]) for t in ("t2", "t3")]


NADA = (False, None)


def test_invalida_en_el_mismo_minuto_que_t1():
    """La prueba del hallazgo, tal cual: largo a 100, T1 104 y T2 106; la vela de las 12:14 llega a 105 y cierra en
    98.8, bajo el nivel 99, al acabar su vela de 15 min. El 107 de las 12:16 salia como T2 cruzado."""
    t = datetime(2026, 12, 1, 12, tzinfo=UTC)
    plan = {"entrada": {"tipo": "mercado", "banda_pesimista_bps": 0}, "stop": {"precio": 98}, "objetivos": [104, 106],
            "invalidacion": {"nivel": 99}, "caducidad": {"caduca_en": t + timedelta(hours=4)},
            "distancias_bps": {"stop": 200},
            "costes": {k: {"componentes_bps": {"taker": 5.5}, "total_bps": 5.5} for k in ("entrada", "objetivo", "stop")}}
    f = {"lado": "largo", "perfil": "intradia", "estado": "DISPARADO", "vela_cierre": t,
         "registered_at": t + timedelta(seconds=135),
         "foto": {"plan": plan, "parametros": {"comun": {"perfiles": {"intradia": {"vela_min": 15}}}}}}
    vs = [{"ts": t + timedelta(minutes=m), "open": 100, "low": 100, "high": 100, "close": 100} for m in range(17)]
    vs[14].update(high=105, low=98.5, close=98.8)
    vs[15].update(open=98.8, low=98.8)
    vs[16].update(high=107)
    r = RES.resolver(f, vs, t + timedelta(hours=1))
    assert r["salida"] == RES.OBJETIVO
    assert r["t2"]["cruzado"] is False, r["t2"]


@pytest.mark.parametrize("perfil", ULTIMA)
@pytest.mark.parametrize("lado", LADOS)
def test_la_vela_de_t1_que_invalida_acaba_el_plan_y_no_mueve_la_salida(lado, perfil):
    luego = {LUEGO[perfil]: T2_Y_T3}
    r = _resuelve(lado, perfil, {ULTIMA[perfil]: T1_EN_CONTRA, **luego})
    assert (r["salida"], r["instante"], r["precio"]) == (RES.OBJETIVO, _z(ULTIMA[perfil]), 102.0 if lado == "largo" else 98.0)
    assert _cruces(r) == [NADA, NADA]
    # con otro cierre en esa vela el plan sigue y los cruza; la salida es la misma en todo lo demas
    sigue = _resuelve(lado, perfil, {ULTIMA[perfil]: T1_A_FAVOR, **luego})
    assert _cruces(sigue) == [(True, _z(LUEGO[perfil]))] * 2
    for k in ("salida", "instante", "precio", "entrada", "pnl", "excursion", "a_favor", "funding", "estado"):
        assert r[k] == sigue[k], k


@pytest.mark.parametrize("perfil", ULTIMA)
@pytest.mark.parametrize("lado", LADOS)
def test_se_sabe_en_la_vela_de_t1_sin_esperar_a_las_siguientes(lado, perfil):
    """Asienta con la vela de T1 (+1 min de cierre, +42), y no le hace falta ninguna posterior."""
    f, vs = _caso(lado, perfil, {ULTIMA[perfil]: T1_EN_CONTRA})
    m_t1 = datetime.fromisoformat(ULTIMA[perfil]).replace(tzinfo=UTC)
    hasta_t1 = [v for v in vs if v["ts"] <= m_t1]
    listo = m_t1 + RES.MINUTO + RES.ASENTAMIENTO
    for ahora, firmeza in ((m_t1 + RES.MINUTO, RES.PROVISIONAL), (listo - timedelta(seconds=1), RES.PROVISIONAL),
                           (listo, RES.FINAL)):
        r = RES.resolver(f, hasta_t1, ahora)
        assert (r["firmeza"], r["asentado_en"], r["sabido_hasta"], r["motivo"]) == (firmeza, RES.iso(listo), None, None)
        assert _cruces(r) == [NADA, NADA]


@pytest.mark.parametrize("lado", LADOS)
@pytest.mark.parametrize("hora, vela_t1", [
    pytest.param("2026-10-12T20:28", T1_EN_CONTRA, id="no-es-la-ultima-de-su-vela"),
    pytest.param("2026-10-12T20:29", (100.0, 102.5, 99.2, 99.5), id="cierra-justo-en-el-nivel"),
])
def test_si_la_vela_de_t1_no_invalida_t2_y_t3_se_siguen(lado, hora, vela_t1):
    r = _resuelve(lado, "intradia", {hora: vela_t1, "2026-10-12T21:00": T2_Y_T3})
    assert (r["salida"], r["instante"]) == (RES.OBJETIVO, _z(hora))
    assert _cruces(r) == [(True, "2026-10-12T21:00:00Z")] * 2
    assert r["asentado_en"] == "2026-10-12T21:43:00Z"     # la ultima que se mira es la de las 21:00


@pytest.mark.parametrize("lado", LADOS)
def test_t2_cruzado_dentro_de_la_vela_de_t1_que_invalida_se_queda(lado):
    r = _resuelve(lado, "intradia", {"2026-10-12T20:29": (100.0, 103.5, 99.2, 99.3), "2026-10-12T21:00": T2_Y_T3})
    assert r["salida"] == RES.OBJETIVO
    assert _cruces(r) == [(True, "2026-10-12T20:29:00Z"), NADA]
    assert r["asentado_en"] == "2026-10-12T21:12:00Z"


@pytest.mark.parametrize("lado", LADOS)
@pytest.mark.parametrize("vela_t1", [T1_EN_CONTRA, (102.3, 102.5, 98.9, 100.0)])
def test_resolver_dos_veces_da_lo_mismo(lado, vela_t1):
    f, vs = _caso(lado, "intradia", {"2026-10-12T20:29": vela_t1, "2026-10-12T21:00": T2_Y_T3})
    f0, vs0 = copy.deepcopy(f), copy.deepcopy(vs)
    una = RES.resolver(f, vs, tarde(f))
    assert RES.resolver(f, vs, tarde(f)) == una
    assert (f, vs) == (f0, vs0)                            # y no toca lo que recibe
    # pasada la gracia da lo mismo que en cuanto se asento
    assert RES.resolver(f, vs, datetime(2026, 10, 12, 21, 12, tzinfo=UTC)) == una


@pytest.mark.parametrize("lado", LADOS)
def test_la_vela_de_t1_que_toca_el_stop_acaba_el_plan(lado):
    """La convencion «misma_vela» no se mueve: si la apertura no decide, cuenta el STOP, aunque ademas cierre en contra;
    si la vela ABRE mas alla de T1, T1 fue primero y es OBJETIVO. Pero ese stop, posterior y dentro de la misma vela,
    acaba el plan: hasta L20-R esta prueba esperaba T2 y T3 cruzados media hora despues, y la convencion «t2_t3» dice
    que se informan «hasta el fin del plan -su stop...». Una vela posterior que toca el stop ya lo acababa."""
    luego = {"2026-10-12T21:00": T2_Y_T3}
    r = _resuelve(lado, "intradia", {"2026-10-12T20:29": (100.0, 102.5, 98.9, 99.3), **luego})
    assert (r["salida"], r["instante"]) == (RES.MISMA_VELA, "2026-10-12T20:29:00Z")
    assert r["a_favor"]["salida"] == RES.OBJETIVO and r["pnl"]["r_neto"] < 0
    assert _cruces(r) == [NADA, NADA]
    abre_en_t1 = _resuelve(lado, "intradia", {"2026-10-12T20:29": (102.3, 102.5, 98.9, 100.0), **luego})
    assert abre_en_t1["salida"] == RES.OBJETIVO
    assert _cruces(abre_en_t1) == [NADA, NADA]
    # asienta con esa vela, no con la de las 21:00; la salida y su P&L son los de la vela que no vuelve al stop
    assert abre_en_t1["asentado_en"] == "2026-10-12T21:12:00Z"
    sin_stop = _resuelve(lado, "intradia", {"2026-10-12T20:29": (102.3, 102.5, 99.6, 100.0), **luego})
    assert _cruces(sin_stop) == [(True, "2026-10-12T21:00:00Z")] * 2
    for k in ("salida", "instante", "precio", "entrada", "pnl", "excursion", "a_favor", "funding", "estado"):
        assert abre_en_t1[k] == sin_stop[k], k


@pytest.mark.parametrize("lado", LADOS)
@pytest.mark.parametrize("minimo, sigue", [
    pytest.param(98.9, False, id="lo-cruza"),
    pytest.param(99.0148, False, id="lo-toca-dentro-de-la-tolerancia"),    # 99 x (1 + 1.5 bps) = 99.01485
    pytest.param(99.0149, True, id="se-queda-fuera-de-la-tolerancia"),
])
def test_el_borde_del_stop_en_la_vela_de_t1(lado, minimo, sigue):
    r = _resuelve(lado, "intradia", {"2026-10-12T20:29": (102.3, 102.5, minimo, 100.0), "2026-10-12T21:00": T2_Y_T3})
    # el corto es el largo reflejado alrededor de 100 mas 200: su stop es 101 y su tolerancia, un poco mayor
    if lado == "largo":
        assert _cruces(r) == [(True, "2026-10-12T21:00:00Z") if sigue else NADA] * 2
    assert r["salida"] == RES.OBJETIVO


@pytest.mark.parametrize("lado", LADOS)
@pytest.mark.parametrize("vela_t1, cruces", [
    pytest.param((103.3, 103.5, 98.9, 100.0), [(True, "2026-10-12T20:29:00Z"), NADA], id="abre-mas-alla-de-t2"),
    pytest.param((104.3, 104.5, 98.9, 100.0), [(True, "2026-10-12T20:29:00Z")] * 2, id="abre-mas-alla-de-t3"),
    pytest.param((102.3, 104.5, 98.9, 100.0), [(True, "2026-10-12T20:29:00Z")] * 2, id="t3-y-stop-en-la-vela-de-t1"),
])
def test_lo_cruzado_dentro_de_la_vela_de_t1_que_toca_el_stop_se_queda(lado, vela_t1, cruces):
    """La convencion «t2_t3» cuenta la vela de T1. Lo posterior no: el plan acabo con ella."""
    r = _resuelve(lado, "intradia", {"2026-10-12T20:29": vela_t1, "2026-10-12T21:00": T2_Y_T3})
    assert r["salida"] == RES.OBJETIVO and _cruces(r) == cruces
    assert r["asentado_en"] == "2026-10-12T21:12:00Z"


@pytest.mark.parametrize("lado", LADOS)
@pytest.mark.parametrize("vela, cruces", [
    pytest.param((98.5, 98.9, 98.4, 98.8), [NADA, NADA], id="abre-ya-mas-alla-del-stop"),
    pytest.param((101.0, 104.5, 98.9, 100.0), [(True, "2026-10-12T20:40:00Z")] * 2, id="t3-y-stop-en-la-misma-vela"),
    pytest.param((101.0, 103.5, 98.9, 100.0), [(True, "2026-10-12T20:40:00Z"), NADA], id="t2-y-stop-en-la-misma-vela"),
])
def test_una_vela_posterior_a_t1_que_toca_el_stop_acaba_el_plan(lado, vela, cruces):
    """Sin cambios: la acaba y, por la convencion escrita, «cuenta tambien la vela que toca el stop»."""
    r = _resuelve(lado, "intradia", {"2026-10-12T20:29": T1_A_FAVOR, "2026-10-12T20:40": vela, "2026-10-12T21:00": T2_Y_T3})
    assert (r["salida"], r["instante"]) == (RES.OBJETIVO, "2026-10-12T20:29:00Z")
    assert _cruces(r) == cruces
    assert r["asentado_en"] == "2026-10-12T21:23:00Z"


@pytest.mark.parametrize("lado", LADOS)
def test_abre_mas_alla_de_t1_y_cierra_en_contra(lado):
    r = _resuelve(lado, "intradia", {"2026-10-12T20:29": (102.3, 102.5, 98.9, 99.3), "2026-10-12T21:00": T2_Y_T3})
    assert r["salida"] == RES.OBJETIVO
    assert _cruces(r) == [NADA, NADA]

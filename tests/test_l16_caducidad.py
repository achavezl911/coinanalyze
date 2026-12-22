"""L16 · Z1-07: una limite sin llenar caduca con las velas de SU vigencia; la que empieza en `caduca` no hace falta."""
from __future__ import annotations

import pytest

from app.diario import __main__ as cli
from app.diario import libro as lb
from app.diario import marcador as mc
from app.diario import resuelve as rs

T0 = 28800 * 100
PLANA = (100.0, 101.0, 99.0, 100.0)
LADOS = {"largo": {"lado": "largo", "entrada": 98.0, "stop": 95.0, "objetivo": 104.0},
         "corto": {"lado": "corto", "entrada": 102.0, "stop": 105.0, "objetivo": 96.0}}
TOCA = {"largo": (100.0, 101.0, 98.0, 100.0), "corto": (100.0, 102.0, 99.0, 100.0)}


def _p(lado: str, caduca: int, **kw) -> dict:
    return {"id": "r:1", "fuente": "fable", "activo": "SOL", "orden": "limite", "caduca": T0 + caduca, "plazo_s": 3600,
            "riesgo_usd": 5.0, "sello": T0, "porque": "x", **LADOS[lado], **kw}


def _v(*inicios, **otras) -> dict:
    return {**{T0 + t: PLANA for t in inicios}, **{T0 + int(k[1:]): v for k, v in otras.items()}}


def _mira(p: dict, velas: dict, ahora: int):
    r = rs.resuelve(p, velas, T0 + ahora)
    if r["estado"] == "resuelta":
        return r["resultado"]["salida"]
    return "pendiente" if r["hueco"] is None else r["hueco"] - T0


@pytest.mark.parametrize("lado", LADOS)
@pytest.mark.parametrize("caso, caduca, inicios, ahora, sale", [
    ("en la marca, sin la vela que empieza en ella", 900, (300, 600), 900, "caducada"),
    ("en la marca, un segundo antes", 900, (300, 600), 899, "pendiente"),
    ("en la marca, con hueco justo en ella", 900, (300, 600, 1200), 1500, "caducada"),
    ("en la marca, con la vela que empieza en ella", 900, (300, 600, 900), 1200, "caducada"),
    ("hueco justo antes de caducar", 900, (300, 900, 1200), 1500, 600),
    ("hueco en la primera", 900, (600, 900), 1500, 300),
    ("la ultima de su vigencia aun no llega", 900, (300,), 900, "pendiente"),
    ("fuera de la marca: la vela que contiene `caduca` cuenta", 1000, (300, 600), 1000, "pendiente"),
    ("fuera de la marca: esa vela sigue abierta", 1000, (300, 600, 900), 1199, "pendiente"),
    ("fuera de la marca: esa vela cerro", 1000, (300, 600, 900), 1200, "caducada"),
    ("fuera de la marca: esa vela falta", 1000, (300, 600, 1200), 1500, 900),
    ("un segundo tras la marca: hace falta la de la marca", 901, (300, 600), 1500, "pendiente"),
    ("un segundo antes de la marca", 899, (300, 600), 900, "caducada"),
    ("un segundo antes de la marca, a su hora", 899, (300, 600), 899, "pendiente"),
    ("vigencia sin ninguna vela", 200, (), 200, "caducada"),
    ("vigencia sin ninguna vela, un segundo antes", 200, (), 199, "pendiente"),
    ("sin velas", 900, (), 5000, "pendiente"),
])
def test_caducidad_en_su_borde(lado, caso, caduca, inicios, ahora, sale):
    assert _mira(_p(lado, caduca), _v(*inicios), ahora) == sale, caso


@pytest.mark.parametrize("lado", LADOS)
def test_el_llenado_no_cambia(lado):
    """Tocada en la ultima vela de su vigencia se llena; tocada en la que empieza al caducar, no."""
    r = rs.resuelve(_p(lado, 900), _v(300, 900, _600=TOCA[lado]), T0 + 1200)
    assert r["estado"] == "pendiente" and r["hueco"] is None  # llenada en la de 600, viva
    r = rs.resuelve(_p(lado, 900, plazo_s=600), _v(300, 900, _600=TOCA[lado]), T0 + 1200)["resultado"]
    assert r["llenada"] and r["t_llenado"] == T0 + 600 and r["salida"] == "plazo"
    assert _mira(_p(lado, 900), _v(300, 600, _900=TOCA[lado]), 1200) == "caducada"
    # llenada, `caduca` ya no pinta nada: el hueco posterior deja pendiente
    assert _mira(_p(lado, 900), _v(300, 1200, _600=TOCA[lado]), 1500) == 900


def test_la_de_mercado_no_caduca_aqui():
    assert _mira(_p("largo", 200, orden="mercado"), {}, 5000) == "pendiente"


@pytest.mark.parametrize("lado", LADOS)
def test_el_resultado_es_el_de_siempre_y_el_marcador_la_cuenta(tmp_path, lado):
    """Con o sin la vela de `caduca`, el mismo resultado; a los tres dias ya no es indecidible y entra en el llenado."""
    con = rs.resuelve(_p(lado, 900), _v(300, 600, 900), T0 + 1200)
    assert con == rs.resuelve(_p(lado, 900), _v(300, 600), T0 + 1200)
    assert con["resultado"] == {"id": "r:1", "llenada": False, "px_llenado": None, "t_llenado": None, "salida": "caducada",
                                "px_salida": None, "t_salida": T0 + 900, "r_neto": 0.0, "usd_neto": 0.0, "coste": {}}
    L = lb.Libro(str(tmp_path / "e.jsonl"))
    L.anade("propuesta", _p(lado, 900), T0)
    v5 = {"SOL": _v(300, 600, 1200)}
    assert cli.huecos_abiertos(L.lee(), v5, T0 + 1500) == {}  # ni se pide al volcado publico
    assert cli.resuelve_todo(L, L.lee(), v5, T0 + 1200 + rs.INDECIDIBLE_S) == (1, [])
    m = mc.calcula(L.lee())["fable"]
    assert (m["resueltas"], m["indecidibles"], m["tasa_llenado"]) == (1, 0, 0.0)

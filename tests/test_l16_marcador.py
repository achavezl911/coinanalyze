"""L16 · Z1-08: el intervalo contra la rejilla pide N_DIAS dias PROPIOS de la fuente; la rejilla no los suple."""
from __future__ import annotations

import pytest

from app.diario import marcador as mc

F = "regla:D:imp1:v0:A"


def _ops(fuente: str, dias, r, por_dia: int = 1) -> list[dict]:
    out = []
    for d in dias:
        for k in range(por_dia):
            i, rr = f"{fuente}-{d}-{k}", r(d) if callable(r) else r
            out += [{"tipo": "propuesta", "id": i, "activo": "SOL", "lado": "largo", "sello": d * mc.DIA + k, "fuente": fuente},
                    {"tipo": "resultado", "id": i, "salida": "plazo", "llenada": True, "t_salida": d * mc.DIA + 600 + k,
                     "r_neto": rr, "usd_neto": 5 * rr}]
    return out


def _dias(n: int, ultimo: int) -> list[int]:
    """n dias distintos entre el 1 y `ultimo`, los dos incluidos."""
    return [1 + (ultimo - 1) * k // (n - 1) for k in range(n)]


def _linea(filas: list[dict]) -> str:
    t = mc.texto(filas, {"n": 1, "sha256": "x"}, 0).splitlines()
    return t[t.index(next(x for x in t if x.startswith(F))) + 1]


@pytest.mark.parametrize("rejilla", [10, 30])
@pytest.mark.parametrize("propios, con", [(2, False), (9, False), (10, True)])
def test_el_minimo_es_de_dias_propios(propios, con, rejilla):
    filas = _ops(F, _dias(propios, rejilla), lambda d: 1.0 if d % 2 else -0.5) + _ops("rejilla", range(1, rejilla + 1), -1.0)
    x = mc.calcula(filas)[F]
    c = x["contra_rejilla"]
    assert x["dias"] == propios and x["sin_n"] is not con and (c["ic"] is not None) is con
    assert c["dif"] == round(x["r_medio"] + 1.0, 4) and (c["dias_con_datos"], c["n_rejilla"]) == (rejilla, rejilla)
    lin = _linea(filas)
    if con:
        assert " · SIN N (" not in lin and f"] ({rejilla} d, {rejilla} de rejilla)" in lin and c["ic"][0] < c["ic"][1]
    else:
        assert f"contra la rejilla {c['dif']:+.2f} R · SIN N ({propios} d, {rejilla} de rejilla)" in lin and "[" not in lin


def test_muchas_operaciones_en_pocos_dias_siguen_sin_n():
    filas = _ops(F, range(1, 10), 0.5, por_dia=5) + _ops("rejilla", range(1, 31), -1.0)
    x = mc.calcula(filas)[F]
    assert x["llenadas"] == 45 and x["contra_rejilla"]["ic"] is None


def test_sin_rejilla_y_con_la_rejilla_fuera_de_su_periodo():
    for rej in ([], _ops("rejilla", range(40, 60), -1.0)):
        filas = _ops(F, range(1, 11), 0.5) + rej
        c = mc.calcula(filas)[F]["contra_rejilla"]
        assert c == {"dias": 10, "dias_con_datos": 0, "dias_rejilla": 0, "n_rejilla": 0, "dif": None, "ic": None}
        assert _linea(filas).endswith("contra la rejilla: sin rejilla llenada en sus 10 d")


def test_el_orden_de_las_filas_no_cambia_nada():
    filas = _ops(F, _dias(10, 30), lambda d: 1.0 if d % 2 else -0.5) + _ops("rejilla", range(1, 31), -1.0)
    assert mc.calcula(filas[::-1])[F]["contra_rejilla"]["ic"] is not None
    assert mc.calcula(filas[::-1])[F] == mc.calcula(filas)[F]


@pytest.mark.parametrize("suyos, con", [(1, False), (9, False), (10, True)])
def test_la_rejilla_tambien_pide_sus_dias(suyos, con):
    filas = _ops(F, range(1, 31), lambda d: 1.0 if d % 2 else -0.5) + _ops("rejilla", _dias(suyos, 30) if suyos > 1 else [15], -1.0, 3)
    c, lin = mc.calcula(filas)[F]["contra_rejilla"], _linea(filas)
    assert c["dias_rejilla"] == suyos and (c["ic"] is not None) is con
    assert (f" · SIN N ({suyos} d, {3 * suyos} de rejilla)" in lin) is not con

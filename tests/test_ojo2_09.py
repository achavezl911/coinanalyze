"""OJO2-14 · K108 (d): el footprint de 5 min que sirve cero velas, o la mitad, sale «servidos == recalculados». El de 1 h si lo ve.
Se corren los brazos del check tal cual (servido() y horas()), con la base y la ruta puestas en memoria."""

import ast
import importlib.util
import sys
import textwrap
import urllib.parse
from datetime import UTC, datetime, timedelta

import pytest
from banco_ojo2 import RAIZ

sys.path.insert(0, str(RAIZ))
FICHERO = RAIZ / "harness/checks/K108-orderflow.py"
spec = importlib.util.spec_from_file_location("k108_ojo2", FICHERO)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
FIN, PRIMERO = datetime(2026, 12, 25, 2, 0, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC)


def _brazo(nombre, quita):
    """(rojos, info) del brazo `nombre` cuando la ruta sirve solo las velas que deja `quita`."""
    texto = FICHERO.read_text(encoding="utf-8")
    nodo = next(n for n in ast.walk(ast.parse(texto)) if isinstance(n, ast.FunctionDef) and n.name == nombre)
    codigo = textwrap.dedent("\n".join(texto.splitlines()[nodo.lineno - 1:nodo.end_lineno]))
    q0 = {}

    def sql(_db, q):
        if "orderflow_paso" in q:
            return [[a, "1"] for a in K.ACTIVOS]
        if "to_regclass" in q or "count(*)" in q:
            return [["1"]]
        if "orderflow_cobertura" in q:
            return []
        t, filas = q0["desde"], []
        while t < q0["hasta"]:  # una operacion de compra y otra de venta cada minuto
            filas.append([str(int(t.timestamp())), "100", "2", "1", "200", "100", "1", "1"])
            t += timedelta(minutes=1)
        return filas

    def api(ruta):
        q = dict(urllib.parse.parse_qsl(ruta.split("?")[1]))
        q0.update(desde=K._dt(q["desde"]), hasta=K._dt(q["hasta"]))
        marco = {"1h": 60}.get(q.get("marco"), K.MARCO_D)
        if "perfil" in ruta:
            n = int((q0["hasta"] - q0["desde"]).total_seconds() // 60)
            return {"poc": "100", "value_area": {"val": "100", "vah": "100", "volumen": str(300 * n)},
                    "niveles": [{"nivel": "100", "compra": str(200 * n), "venta": str(100 * n), "operaciones": 2 * n}]}
        velas, t = [], q0["desde"]
        while t < q0["hasta"]:
            c = {"compra": str(2 * marco), "venta": str(marco), "delta": str(marco), "total": str(3 * marco)}
            velas.append({"ts": K._iso(t), "poc": "100", "niveles": [{"nivel": "100", "operaciones": 2 * marco, **c}], **c,
                          "cobertura": {"minutos_esperados": marco * len(K.VENUES), "minutos_con_fila": 0, "minutos_completos": 0, "segundos": 0}})
            t += timedelta(minutes=marco)
        return {"paso": q["paso"], "velas": quita(velas)}

    espacio = {**vars(K), "db": "x", "fin": FIN, "primero": PRIMERO, "rojos": [], "nomed": [], "info": [], "api": api}
    antes, K.sql = K.sql, sql
    espacio["sql"] = sql
    try:
        exec(compile(codigo, str(FICHERO), "exec"), espacio)
        espacio[nombre]()
    finally:
        K.sql = antes
    assert not espacio["nomed"], espacio["nomed"]
    return espacio["rojos"], espacio["info"]


@pytest.mark.parametrize("nombre", ["servido", "horas"])
def test_control_las_velas_enteras_cuadran(nombre):
    rojos, info = _brazo(nombre, lambda v: v)
    assert not rojos and "0 velas" not in info[0], (rojos, info)


def test_control_una_vela_con_otra_cifra_es_roja():
    rojos, _ = _brazo("servido", lambda v: [{**v[0], "total": "7"}, *v[1:]])
    assert len(rojos) == 3 and "totales o POC servidos != recalculados" in rojos[0], rojos


def test_control_el_de_una_hora_ve_que_no_hay_velas():
    rojos, _ = _brazo("horas", lambda v: [])
    assert len(rojos) == 3 and "sin vela servida" in rojos[0], rojos


@pytest.mark.parametrize("quita", [lambda v: [], lambda v: v[:len(v) // 2]], ids=["ninguna", "la_mitad"])
def test_el_de_cinco_minutos_sin_velas_no_es_igual_a_lo_recalculado(quita):
    rojos, info = _brazo("servido", quita)
    assert rojos, f"la base tiene velas y la ruta no las sirve, y K108 dice: {info[0][:130]}"

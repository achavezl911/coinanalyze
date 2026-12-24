"""HAL-3 · el peso de /api/mesa/entradas que admite K106 (E8) sale de las filas que la respuesta trae.

Las respuestas las compone app/entradas/vista.py con fotos de verdad: las de K107-copia.json, el registro de produccion del
2026-10-15. Sin base ni navegador: se llama a juzga() con el peso de cada respuesta y se miran sus hallazgos de peso.
"""

import copy
import importlib.util
import json
from datetime import timedelta
from pathlib import Path

import entradas_vista_banco as EB
import pytest

from app.entradas import vista as V

RAIZ = Path(__file__).resolve().parents[1]
CHECKS = RAIZ / "harness/checks"
RUTA = "/api" + "/mesa/entradas"
VACIO = {k: [] for k in ("nodos", "planes", "avisos", "bloques", "calc", "colores", "palabras", "relaciones", "tops")}


@pytest.fixture(scope="module")
def sonda():
    spec = importlib.util.spec_from_file_location("k106_vista", CHECKS / "K106-vista.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def pesa(respuesta) -> int:
    """Lo que ocupa en el cable, como lo escribe FastAPI."""
    return len(json.dumps(respuesta, ensure_ascii=False, separators=(",", ":")).encode())


def de_peso(sonda, respuesta, bytes_=None):
    peticion = {"camino": RUTA, "bytes": pesa(respuesta) if bytes_ is None else bytes_, "estado": 200, "fin": 1.0}
    dom = {**VACIO, "literal": "", "alto": 0, "existe": True}
    hallazgos = sonda.juzga(dom, respuesta, {"estado": 200, "disponible": True}, 0.0, [peticion])
    return [h for h in hallazgos if h.startswith("E8") and "pesa" in h]


def _fotos():
    """Una foto real por estado, tal como la guarda el registro."""
    filas = json.loads((CHECKS / "K107-copia.json").read_text())["registro"]
    return {f["estado"]: json.loads(f["foto"]) for f in filas}


def respuesta(sombras=0, vigilando=0, disparados=0, foto_entera=False, **kw):
    """La del banco, con `sombras`, `vigilando` y `disparados` de mas, cada uno con su foto real y su registro_id."""
    registro, fotos = EB.registro(**kw), _fotos()
    largo = registro["por_lado"]["largo"]
    vela = EB.AS_OF.replace(minute=0, second=0) - timedelta(hours=2)
    for i in range(sombras):
        largo["ventana"]["sombras"].append({**EB.fila(1000 + i, vela, version=("v1", "v2")[i % 2]), "foto": fotos["SOMBRA"]})
    for i in range(vigilando):
        largo["vivos"]["vigilando"].append({**EB.fila(2000 + i, vela, "VIGILANDO"), "foto": fotos["VIGILANDO"]})
    for i in range(disparados):
        caduca = EB.AS_OF + timedelta(hours=1)
        fila = {**EB.fila(3000 + i, vela, "DISPARADO", caduca=caduca), "foto": fotos["DISPARADO"],
                "resultado": EB.resultado(vela, caduca)}
        largo["vivos"]["disparados"].append(fila)
        largo["ventana"]["disparados"].append(fila)
    precio = {"valor": 102.0, "instante": EB.AS_OF.isoformat(), "fuente": V.PRECIO_FUENTE, "motivo": None}
    r = V.componer(registro, symbol="BTCUSDT_PERP.A", activo="BTC", precio=precio, decide=EB.decide("LONG"),
                   decide_error=None, doc=V.R.cargar_valido())
    if foto_entera:
        for bloque in r["reciente"]["por_version"]:
            for s in bloque["sombras"]:
                s["foto"] = fotos["SOMBRA"]
    return r


def test_un_activo_con_mas_planes_pesa_mas_y_no_es_un_defecto(sonda):
    """El rojo del 2026-12-23: BTC, 44 planes, 49 344 B contra una cifra sola de 48 000."""
    r = respuesta(sombras=26, vigilando=6, disparados=3)
    planes = sum(len(b[k]) for b in r["reciente"]["por_version"] for k in ("sombras", "disparados")) + sum(
        len(v[k]) for c in r["vivo"]["celdas"] for v in c["por_version"] for k in ("vigilando", "disparados"))
    assert planes >= 44 and pesa(r) > 48_000, (planes, pesa(r))
    assert de_peso(sonda, r) == []


@pytest.mark.parametrize("filas", [{}, {"sombras": 1}, {"sombras": 200}, {"vigilando": 60}, {"disparados": 12},
                                   {"sombras": 150, "vigilando": 20, "disparados": 10}])
def test_ninguna_respuesta_sana_pasa_de_lo_suyo(sonda, filas):
    r = respuesta(**filas)
    assert de_peso(sonda, r) == [], (pesa(r), sonda.presupuesto(r))


def test_borde_un_byte_a_cada_lado(sonda):
    r = respuesta(sombras=5)
    toca, filas = sonda.presupuesto(r)
    assert {k: n for k, n in filas.items() if n} == {"disparados": 2, "vigilando": 2, "sombras": 9, "operaciones": 1}
    assert toca == sonda.FIJO_B + sum(sonda.FILA_B[k] * n for k, n in filas.items())
    assert de_peso(sonda, r, toca) == []
    malas = de_peso(sonda, r, toca + 1)
    assert len(malas) == 1 and f"pesa {toca + 1} B: pasa del presupuesto de {toca} B" in malas[0], malas


def test_mutante_la_foto_entera_en_cada_sombra_es_roja(sonda):
    """El programa roto: la ruta deja de elegir campos y manda la foto de cada plan."""
    r = respuesta(sombras=26, foto_entera=True)
    assert de_peso(sonda, r), (pesa(r), sonda.presupuesto(r))
    assert de_peso(sonda, respuesta(foto_entera=True)), "tambien con las cuatro sombras del banco"


def test_mutante_el_registro_entero_es_rojo(sonda):
    r = respuesta(sombras=26)
    r["registro_entero"] = [{"foto": "x" * 3800} for _ in range(60)]
    assert de_peso(sonda, r)


def test_las_filas_repetidas_no_compran_peso(sonda):
    r = respuesta(sombras=26)
    antes = sonda.presupuesto(r)
    for bloque in r["reciente"]["por_version"]:
        bloque["sombras"] = bloque["sombras"] * 6
    assert sonda.presupuesto(r) == antes
    assert de_peso(sonda, r), (pesa(r), antes)


def test_las_filas_de_fuera_de_la_ventana_no_compran_peso(sonda):
    """Una ruta que olvida su ventana de 24 h manda el pasado entero: no se paga con planes que la pantalla no pidio."""
    r = respuesta(sombras=2)
    antes = sonda.presupuesto(r)
    vieja = copy.deepcopy(r["reciente"]["por_version"][0]["sombras"][0])
    for i in range(150):
        r["reciente"]["por_version"][0]["sombras"].append({**vieja, "registro_id": 9000 + i, "vela_cierre": "2026-10-01T00:00:00+00:00"})
    assert sonda.presupuesto(r) == antes and de_peso(sonda, r), (pesa(r), antes)


@pytest.mark.parametrize(("lista", "tope"), [("saltados", 20), ("pendientes", 20), ("operaciones", 20)])
def test_borde_los_topes_de_la_cuenta_de_papel(sonda, lista, tope):
    r = respuesta()
    base = sonda.presupuesto(r)[0] - sonda.presupuesto(r)[1][lista] * sonda.FILA_B[lista]
    for n in (tope - 1, tope, tope + 1):
        r["papel"]["por_version"][0][lista] = [{"registro_id": i} for i in range(n)]
        assert sonda.presupuesto(r)[0] == base + min(n, tope) * sonda.FILA_B[lista]


def test_sin_cuerpo_o_sin_registro_solo_toca_la_parte_fija(sonda):
    for r in (None, {}, {"disponible": False}):
        assert sonda.presupuesto(r)[0] == sonda.FIJO_B


def test_cada_fila_cabe_en_lo_que_se_le_da(sonda):
    """La fila mas gorda que la vista compone hoy cabe en su parte, y ninguna parte es mas del triple de lo que pesa la suya."""
    r = respuesta(sombras=1, vigilando=1, disparados=1)
    por_clase = {"disparados": [], "vigilando": [], "sombras": []}
    for v in [v for c in r["vivo"]["celdas"] for v in c["por_version"]] + r["reciente"]["por_version"]:
        for k, filas in por_clase.items():
            filas += [pesa(p) for p in v.get(k, [])]
    for k, pesos in por_clase.items():
        assert max(pesos) <= sonda.FILA_B[k] <= 3.2 * max(pesos), (k, max(pesos))
    sin_filas = pesa(r) - sum(map(sum, por_clase.values()))
    assert 0.6 * sonda.FIJO_B <= sin_filas <= sonda.FIJO_B, sin_filas

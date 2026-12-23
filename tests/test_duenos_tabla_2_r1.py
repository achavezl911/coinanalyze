"""Quien escribe y quien lee cada tabla es lo que dice la foto (tests/fixtures/duenos_hechos.json) mas las lineas de
tests/duenos_declarados.txt, y nada mas. Las reglas estan en tests/duenos_hechos.py.

El generador corre en proceso sobre app/ y sql/ (sin consumidores ni campos, que no entran en estos hechos). No usa el
historial de git: corre igual con un clon de profundidad 1.
(a) los hechos del arbol: que tablas escribe cada funcion, cuales lee cada ruta y que llamadas llevan a una escritora;
    la cota por tabla que publica el generador, derivada aparte de esos hechos; y sus controles.
(b) averias puestas en una copia del arbol: cada una pide SU linea y ninguna mas.
(c) las lineas: que valen, que sobra, mudanzas, orden y repeticion, y las cinco ramas de verdad que cambiaron algo.
(d) la orden del operador: asienta la foto y vacia las lineas en un commit, o no toca nada.

Hasta el 2026-12-23 aqui se guardaban la cota y las rutas de cada funcion del lote 3: una lectora nueva las movia a
docenas, y que una funcion dejara de escribir una tabla no se veia si la escribia otra a dos saltos.
"""

from __future__ import annotations

import ast
import itertools
import os
import re
import shutil
import subprocess
from pathlib import Path

import duenos_hechos as D
import pytest

RAIZ = D.RAIZ
A = "/" + "api" + "/"  # partido: un camino entero escrito en tests/ contaria como consumidor de la ruta en ARQUITECTURA/
GENERADOR = D.generador()


@pytest.fixture(scope="module")
def rama() -> D.Medida:
    return D.mide(GENERADOR, RAIZ)


def _lineas(faltan) -> list[str]:
    return [linea for _, linea in faltan]


# ------------------------------------------------------------------------------------------------------------ (a)
def test_a_los_hechos_son_la_foto_mas_lo_declarado(rama):
    faltan, sobran = D.juzga(D.lee_foto(), D.declaradas(), rama.hechos, rama.sitio)
    if faltan or sobran:
        pytest.fail(D.mensaje(faltan, sobran), pytrace=False)


def test_a_la_cota_del_generador_es_la_que_sale_de_los_hechos(rama):
    foto, lineas = D.lee_foto(), D.declaradas()
    if any(D.juzga(foto, lineas, rama.hechos)):
        pytest.fail("la cota se deriva de los hechos y estos no cuadran: primero, test_a_los_hechos", pytrace=False)
    publicada = rama.derivada["impacto"]["funciones"]
    derivada = D.cota(D.esperado(foto, lineas, rama.hechos), rama.hechos["llamadas"])
    assert set(publicada) <= set(derivada) and len(publicada) > 0
    distintas = {}
    for f, suya in derivada.items():
        dice = {k: publicada[f][k] for k in suya} if f in publicada else {**suya, "por_tabla": []}
        if dice != suya:
            distintas[f] = [(k, dice[k], suya[k]) for k in suya if dice[k] != suya[k]]
    assert not distintas, (len(distintas), dict(itertools.islice(distintas.items(), 3)))


# Escritoras que hoy no llama nadie. SOLO ENCOGE: una que se queda sin llamador se quita («funcion F retirada»).
SIN_LLAMADOR = {"app.db.mark_feed_connected"}


def test_a_quien_escribe_tiene_quien_la_llame(rama):
    solas = D.sin_quien_la_nombre(RAIZ, rama) - SIN_LLAMADOR
    assert not solas, {f: sorted(rama.hechos["funciones"][f]) for f in solas}


def test_a_controles_del_generador(rama):
    c = rama.derivada["controles"]
    lectoras = sorted(r for r, tablas in rama.hechos["rutas"].items() if "metrics_snapshot" in tablas)
    assert c["compute_snapshot"]["cuadra"] is True and c["compute_snapshot"]["por_tabla"] == lectoras
    assert A + "snapshot" in lectoras
    assert c["write_minute_k0"]["cuadra"] is True and c["todos_cuadran"] is True


# Mutante que vive: en `mide`, quedarse con las tablas del ultimo metodo de un camino. Hoy ningun camino tiene dos.
# ------------------------------------------------------------------------------------------------------------ (b)
# Las averias de la auditoria. (funcion, tabla) que empieza a escribirla: siete de app.orderflow, con y sin rutas que la
# lean, y tres de fuera que escriben la suma por minuto del order-flow.
EMPIEZAN = [("app.orderflow.suma_ordenes", "orderflow_minuto"), ("app.orderflow.suma_minutos", "orderflow_orden"),
            ("app.orderflow.suma_horas", "orderflow_grande"), ("app.orderflow.vuelca", "ohlcv"),
            ("app.orderflow.poda", "metrics_snapshot"), ("app.orderflow.hereda_minuto", "orderflow_umbral"),
            ("app.orderflow._umbrales_activo", "liquidations_realtime"),
            ("app.libro.vuelca", "orderflow_minuto"), ("app.daily_agg.cycle", "orderflow_minuto"),
            ("app.scalp_collector.flush_trades", "orderflow_minuto")]
# y cinco que dejan de escribirla, aunque otra a dos saltos la siga escribiendo
DEJAN = [("app.orderflow.suma_minutos", "orderflow_minuto_hecha"), ("app.orderflow.suma_ordenes", "orderflow_orden_hecha"),
         ("app.orderflow.suma_horas", "orderflow_hora_hecha"), ("app.orderflow._poda_vuelta", "orderflow_minuto_hecha"),
         ("app.orderflow.vuelca", "orderflow_cobertura")]
MINUTO = ("app.ws_collector._write_minute", "ohlcv")  # y la del control write_minute_k0
# y doce llamadas que se pierden: el SQL sigue en su sitio y la tabla deja de escribirse. Nueve no las ve ninguna otra prueba.
CALLAN = [("app.daily_agg._corre", "app.daily_agg.cycle"), ("app.daily_agg.cycle", "app.daily_agg.backfill"),
          ("app.daily_agg.cycle", "app.daily_agg.rollup_open_interest_daily"), ("app.ingest._corre", "app.ingest.ingest_ohlcv_cycle"),
          ("app.ingest.publish_snapshot", "app.metrics.compute_and_store_all"), ("app.scalp_collector._corre", "app.scalp_collector.flush_trades"),
          ("app.scalp_collector.persist_scalp_signals", "app.signal_visibility.run_certification_cycle"),
          ("app.ws_collector._corre", "app.ws_collector.flush_minute"), ("app.libro._corre", "app.libro.poda"),
          ("app.libro._corre", "app.libro.declara_parada_anterior"), ("app.derivados._corre", "app.derivados.escritor"),
          ("app.ratio_posiciones.vuelta_segura", "app.ratio_posiciones.vuelta")]


def _averias(m: D.Medida) -> tuple[list, list]:
    """EMPIEZAN y DEJAN en el arbol de hoy. La que ya no tiene sentido (se mudo, se retiro, ya la escribe o ya no) deja su
    sitio a otra parecida: cambiar a proposito una de estas funciones se declara en una linea, y no toca esta prueba."""
    escribe = m.hechos["funciones"]
    con_otra_dentro = {f.rsplit(".", 1)[0] for f in escribe}
    sueltas = [f for f in sorted(escribe) if not m.sitio[f].startswith("app/datos/") and f not in con_otra_dentro
               and f.rsplit(".", 1)[0] not in escribe]
    todas = sorted({t for tablas in escribe.values() for t in tablas})
    empiezan = [(f, t) for f, t in EMPIEZAN if f in escribe and t in todas and t not in escribe[f]]
    empiezan += [(f, "orderflow_minuto") for f in sueltas if escribe[f] and "orderflow_minuto" not in escribe[f]
                 and f not in {g for g, _ in [*empiezan, MINUTO]}][:len(EMPIEZAN) - len(empiezan)]
    dejan = [(f, t) for f, t in DEJAN if t in escribe.get(f, ())]
    dejan += [(f, t) for f in sueltas for t in sorted(escribe[f]) if (f, t) not in dejan and _quien(m, f, t)
              and all(e["origen"].startswith(("literal", "constante ")) for e in _quien(m, f, t))
              and not any(t in escribe[g] for g in m.hechos["llamadas"][f] if m.sitio[g].startswith("app/datos/"))
              and f not in {g for g, _ in [*empiezan, *dejan, MINUTO]}][:len(DEJAN) - len(dejan)]
    return empiezan, dejan


def _callan(m: D.Medida) -> list[tuple[str, str]]:
    """CALLAN en el arbol de hoy; la que ya no este deja su sitio a otra."""
    llama = D.de_escritura(m.hechos)["llamadas"]
    callan = [(f, g) for f, g in CALLAN if g in llama.get(f, ())]
    otras = [(f, g) for f in sorted(llama) for g in sorted(llama[f]) if (f, g) not in callan and f.count(".") == g.count(".") == 2
             and f.rsplit(".", 1)[0] == g.rsplit(".", 1)[0]]
    return callan + otras[:len(CALLAN) - len(callan)]


def _quien(m: D.Medida, f: str, t: str) -> list[dict]:
    """Las sentencias con que `f`, en su propio cuerpo, escribe `t`."""
    d = m.derivada
    escritores = d["tablas"][t]["escritores_del_arbol"] if t in d["tablas"] else d["tablas_sin_ruta"][t]["escritores"]
    return [e for e in escritores if e["funcion"] == f]


def _nodo(arbol: Path, m: D.Medida, f: str) -> tuple[Path, str, ast.AST]:
    fichero = m.sitio[f].split(":")[0]
    ruta = arbol / fichero
    texto = ruta.read_text()
    nodo = ast.parse(texto)
    for nombre in f.removeprefix(fichero.removesuffix(".py").replace("/", ".") + ".").split("."):
        nodo = next(n for n in nodo.body if getattr(n, "name", "") == nombre)
    return ruta, texto, nodo


def _mete(arbol: Path, m: D.Medida, f: str, sentencia: str) -> None:
    """`sentencia`, la ultima de la funcion."""
    ruta, texto, nodo = _nodo(arbol, m, f)
    lineas = texto.splitlines(keepends=True)
    lineas.insert(nodo.end_lineno, " " * nodo.body[-1].col_offset + sentencia + "\n")
    ruta.write_text("".join(lineas))


def _quita(arbol: Path, m: D.Medida, f: str, t: str) -> None:
    """Cada sentencia con que `f` escribe `t` pasa a ser «SELECT 1»: el literal, o el nombre de la constante que lo lleva."""
    constantes = {e["origen"].removeprefix("constante ") for e in _quien(m, f, t) if e["origen"].startswith("constante ")}
    ruta, texto, nodo = _nodo(arbol, m, f)
    crudo = texto.encode().splitlines(keepends=True)
    trozos = [n for n in ast.walk(nodo) if isinstance(n, ast.Name) and n.id in constantes or
              isinstance(n, ast.Constant) and isinstance(n.value, str)
              and re.search(rf"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(ONLY\s+)?{t}\b", n.value, re.I)]
    assert trozos, (f, t)
    for n in sorted(trozos, key=lambda n: (n.lineno, n.col_offset), reverse=True):
        antes, despues = crudo[n.lineno - 1][:n.col_offset], crudo[n.end_lineno - 1][n.end_col_offset:]
        crudo[n.lineno - 1:n.end_lineno] = [antes + b'"SELECT 1"' + despues]
    ruta.write_bytes(b"".join(crudo))


def _calla(arbol: Path, m: D.Medida, f: str, g: str) -> None:
    """Donde `f` llama a `g` llama ahora a print: lo demas de la funcion, como estaba."""
    ruta, texto, nodo = _nodo(arbol, m, f)
    crudo = texto.encode().splitlines(keepends=True)
    nombre = g.rsplit(".", 1)[1]
    trozos = [n.func for n in ast.walk(nodo) if isinstance(n, ast.Call) and nombre in (getattr(n.func, "id", ""), getattr(n.func, "attr", ""))]
    assert trozos, (f, g)
    for n in sorted(trozos, key=lambda n: (n.lineno, n.col_offset), reverse=True):
        antes, despues = crudo[n.lineno - 1][:n.col_offset], crudo[n.end_lineno - 1][n.end_col_offset:]
        crudo[n.lineno - 1:n.end_lineno] = [antes + b"print" + despues]
    ruta.write_bytes(b"".join(crudo))


@pytest.fixture(scope="module")
def averiado(tmp_path_factory, rama) -> D.Medida:
    """El arbol con todas las averias a la vez: cada una es un hecho distinto, asi que se piden todas y solo esas."""
    arbol = tmp_path_factory.mktemp("averiado")
    for sub in ("app", "sql"):
        shutil.copytree(RAIZ / sub, arbol / sub, ignore=shutil.ignore_patterns("__pycache__"))
    empiezan, dejan = _averias(rama)
    for f, t in dejan:
        _quita(arbol, rama, f, t)
    for f, g in _callan(rama):
        _calla(arbol, rama, f, g)
    for f, t in [*empiezan, MINUTO]:
        _mete(arbol, rama, f, f'await conn.execute("DELETE FROM {t} WHERE false")')
    guarda = _guarda(rama)  # y una pura nueva cuyo valor guarda quien escribe metrics_snapshot
    _mete(arbol, rama, guarda, "_pura_r1(None)")
    with (arbol / rama.sitio[guarda].split(":")[0]).open("a") as fichero:
        fichero.write("\n\ndef _pura_r1(snap):\n    return snap\n")
    return D.mide(GENERADOR, arbol)


def _guarda(m: D.Medida) -> str:
    return min(f for f, tablas in m.hechos["funciones"].items() if "metrics_snapshot" in tablas and not m.sitio[f].startswith("app/datos/"))


def test_b_cada_averia_pide_su_linea_y_ninguna_mas(rama, averiado):
    empiezan, dejan = _averias(rama)
    callan = _callan(rama)
    assert (len(empiezan), len(dejan), len(callan)) == (10, 5, 12)
    # contra el arbol sin averiar y no contra la foto: lo que tu rama tenga por declarar es cosa de (a)
    faltan, sobran = D.juzga(D.de_escritura(rama.hechos), [], averiado.hechos, averiado.sitio)
    assert sobran == {}
    assert sorted(_lineas(faltan)) == sorted([f"funcion {f} escribe {t}" for f, t in [*empiezan, MINUTO]]
                                             + [f"funcion {f} ya no escribe {t}" for f, t in dejan]
                                             + [f"funcion {f} ya no llama a {g}" for f, g in callan])


def test_b_pura_nueva_guardada_por_quien_escribe_la_foto(rama, averiado):
    i = averiado.derivada["impacto"]["funciones"][_guarda(rama).rsplit(".", 1)[0] + "._pura_r1"]
    assert i["tablas_k0"] == []
    assert set(i["por_tabla"]) >= {r for r, tablas in rama.hechos["rutas"].items() if "metrics_snapshot" in tablas} != set()


def test_b_write_minute_k0_ve_su_escritura_propia(averiado):
    assert "ohlcv" in averiado.derivada["impacto"]["funciones"]["app.ws_collector._write_minute"]["tablas_k0"]
    assert averiado.derivada["controles"]["write_minute_k0"]["cuadra"] is False


# ------------------------------------------------------------------------------------------------------------ (c)
def _h(funciones: str = "", rutas: str = "", llamadas: str = "") -> D.Hechos:
    """«a.F:t1,t2 a.G» -> {a.F: {t1, t2}, a.G: {}}. En las llamadas, a quien llama cada una."""
    def lee(texto):
        return {k: set(filter(None, v.split(","))) for k, _, v in (x.partition(":") for x in texto.split())}
    return {"funciones": lee(funciones), "rutas": lee(rutas), "llamadas": lee(llamadas)}


FOTO = _h("a.F:t a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia")
CASOS = {  # nombre: (el arbol, las lineas declaradas, las que se piden, las que sobran)
    "igual": (FOTO, [], [], []),
    # ausente: el hecho esta y la linea no
    "escribe": (_h("a.F:t,u a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), [], ["funcion a.F escribe u"], []),
    "ya no escribe": (_h("a.F a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), [], ["funcion a.F ya no escribe t"], []),
    "cambia de tabla": (_h("a.F:u a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), [],
                        ["funcion a.F escribe u", "funcion a.F ya no escribe t"], []),
    "nueva que escribe": (_h("a.F:t a.F.dentro a.G:u a.H b.N:t,u", "/r:t,u /s:t /vacia"), [],
                          ["funcion b.N escribe t", "funcion b.N escribe u"], []),
    "nueva que no escribe": (_h("a.F:t a.F.dentro a.G:u a.H b.N", "/r:t,u /s:t /vacia"), [], [], []),
    "retirada": (_h("a.F:t a.F.dentro a.G:u", "/r:t,u /s:t /vacia"), [], ["funcion a.H retirada"], []),
    "retirada con las de dentro": (_h("a.G:u a.H", "/r:t,u /s:t /vacia"), [], ["funcion a.F retirada"], []),
    "mudada con las de dentro": (_h("b.F:t b.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), [], ["funcion a.F pasa a b.F"], []),
    "mudada, y la de dentro no va": (_h("b.F:t a.G:u a.H", "/r:t,u /s:t /vacia"), [],
                                     ["funcion a.F pasa a b.F", "funcion a.F.dentro retirada"], []),
    "mudada y cambiada": (_h("b.F:t,u b.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), [],
                          ["funcion a.F pasa a b.F", "funcion b.F escribe u"], []),
    "la nueva hace otra cosa": (_h("b.F:u b.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), [],
                                ["funcion a.F retirada", "funcion b.F escribe u"], []),
    "dos nuevas iguales": (_h("b.F:t c.F:t a.G:u a.H", "/r:t,u /s:t /vacia"), [],
                           ["funcion a.F retirada", "funcion b.F escribe t", "funcion c.F escribe t"], []),
    "lee": (_h("a.F:t a.F.dentro a.G:u a.H", "/r:t,u /s:t,u /vacia"), [], ["ruta /s lee u"], []),
    "ya no lee": (_h("a.F:t a.F.dentro a.G:u a.H", "/r:t /s:t /vacia"), [], ["ruta /r ya no lee u"], []),
    "ruta nueva": (_h("a.F:t a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia /n:t"), [], ["ruta /n lee t"], []),
    "ruta nueva sin tablas": (_h("a.F:t a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia /n"), [], [], []),
    "ruta retirada": (_h("a.F:t a.F.dentro a.G:u a.H", "/s:t"), [], ["ruta /r retirada", "ruta /vacia retirada"], []),
    # tarde: la linea se queda cuando la foto ya lo dice, o cuando el cambio se deshizo
    "ya en la foto": (FOTO, ["funcion a.F escribe t", "ruta /s lee t"], [], ["funcion a.F escribe t", "ruta /s lee t"]),
    "deshecho": (FOTO, ["funcion a.F ya no escribe t", "funcion a.H retirada", "funcion a.F pasa a b.F", "ruta /s ya no lee t"], [],
                 ["funcion a.F pasa a b.F", "funcion a.F ya no escribe t", "funcion a.H retirada", "ruta /s ya no lee t"]),
    "no existe": (FOTO, ["funcion a.Z escribe t", "funcion a.Z ya no escribe t", "funcion a.Z retirada", "funcion a.Z pasa a a.Y",
                         "ruta /z lee t", "ruta /z ya no lee t", "ruta /z retirada", "funcion a.F escribe zz"], [],
                  ["funcion a.F escribe zz", "funcion a.Z escribe t", "funcion a.Z pasa a a.Y", "funcion a.Z retirada",
                   "funcion a.Z ya no escribe t", "ruta /z lee t", "ruta /z retirada", "ruta /z ya no lee t"]),
    "no se entiende": (FOTO, ["a.F escribe t", "funcion a.F lee t", "ruta /r escribe t", "funcion a.F escribe", "ruta /r pasa a /s"], [],
                       ["a.F escribe t", "funcion a.F escribe", "funcion a.F lee t", "ruta /r escribe t", "ruta /r pasa a /s"]),
    # una linea dice lo contrario de lo que hay: ella sobra y la buena se pide
    "al reves": (_h("a.F:t,u a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F ya no escribe u"],
                 ["funcion a.F escribe u"], ["funcion a.F ya no escribe u"]),
    "las dos a la vez": (_h("a.F:t,u a.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"),
                         ["funcion a.F escribe u", "funcion a.F ya no escribe u"], [], ["funcion a.F ya no escribe u"]),
    # mudanzas y lineas de otra rama, con el nombre viejo o con el nuevo
    "nombre viejo": (_h("b.F:t,u b.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"),
                     ["funcion a.F pasa a b.F", "funcion a.F escribe u"], [], []),
    "nombre nuevo": (_h("b.F:t,u b.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"),
                     ["funcion a.F pasa a b.F", "funcion b.F escribe u"], [], []),
    "dos mudanzas seguidas": (_h("c.F:t c.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"),
                              ["funcion b.F pasa a c.F", "funcion a.F pasa a b.F"], [], []),
    "mudada y luego retirada": (_h("a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F", "funcion b.F retirada"], [], []),
    "deja de escribir y luego se retira": (_h("a.G:u a.H", "/r:t,u /s:t /vacia"),
                                           ["funcion a.F ya no escribe t", "funcion a.F retirada"], [], []),
    "a una que ya estaba": (_h("a.G:u,t a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a a.G", "funcion a.G escribe t"],
                            ["funcion a.F retirada"], ["funcion a.F pasa a a.G"]),
    "copiada y no mudada": (_h("a.F:t a.F.dentro b.F:t a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F"],
                            ["funcion b.F escribe t"], ["funcion a.F pasa a b.F"]),
    "a dos sitios": (_h("b.F:t b.F.dentro a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F", "funcion a.F pasa a c.F"],
                     [], ["funcion a.F pasa a c.F"]),
    "dos a la misma": (_h("b.F:t,u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F", "funcion a.G pasa a b.F"],
                       ["funcion a.F retirada", "funcion a.G retirada", "funcion b.F escribe t", "funcion b.F escribe u"],
                       ["funcion a.F pasa a b.F", "funcion a.G pasa a b.F"]),
    "retirada con el nombre viejo": (_h("a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F", "funcion a.F retirada"],
                                     [], ["funcion a.F pasa a b.F"]),
    "en redondo": (_h("a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F", "funcion b.F pasa a a.F"],
                   ["funcion a.F retirada"], ["funcion a.F pasa a b.F", "funcion b.F pasa a a.F"]),
    "a una que no esta": (_h("a.G:u a.H", "/r:t,u /s:t /vacia"), ["funcion a.F pasa a b.F"], ["funcion a.F retirada"],
                          ["funcion a.F pasa a b.F"]),
}
# F escribe t; G la llama, y H a las dos; D escribe t por app/datos, que es a quien llama
FOTO_LL = _h("a.F:t a.G a.H a.D:t app.datos.t.pon:t", "", "a.G:a.F a.H:a.F,a.G a.D:app.datos.t.pon")
DE_LLAMADAS = {
    "llamadas iguales, y una nueva": (_h("a.F:t a.G a.H a.D:t app.datos.t.pon:t a.N", "",
                                         "a.G:a.F,a.N a.H:a.F,a.G a.D:app.datos.t.pon,a.F a.N:a.F"), [], [], []),
    "llamada perdida": (_h("a.F:t a.G a.H a.D:t app.datos.t.pon:t", "", "a.G:a.F a.H:a.F a.D:app.datos.t.pon"), [],
                        ["funcion a.H ya no llama a a.G"], []),
    "todas las de una": (_h("a.F:t a.G a.H a.D:t app.datos.t.pon:t", "", "a.G:a.F a.H: a.D:app.datos.t.pon"),
                         ["funcion a.H ya no llama a a.G"], ["funcion a.H ya no llama a a.F"], []),
    "llamada que sigue": (FOTO_LL, ["funcion a.H ya no llama a a.G"], [], ["funcion a.H ya no llama a a.G"]),
    "llamada que nunca hubo": (FOTO_LL, ["funcion a.F ya no llama a a.H", "funcion a.Z ya no llama a a.F", "funcion a.G ya no llama a a.Z",
                                         "ruta /r ya no llama a a.F"], [],
                               ["funcion a.F ya no llama a a.H", "funcion a.G ya no llama a a.Z", "funcion a.Z ya no llama a a.F",
                                "ruta /r ya no llama a a.F"]),
    "se retira la que llamaba": (_h("a.F:t a.G a.D:t app.datos.t.pon:t", "", "a.G:a.F a.D:app.datos.t.pon"), [], ["funcion a.H retirada"], []),
    "se retira la llamada": (_h("a.F:t a.H a.D:t app.datos.t.pon:t", "", "a.H:a.F a.D:app.datos.t.pon"), [], ["funcion a.G retirada"], []),
    "una rama la calla y otra la retira": (_h("a.F:t a.H a.D:t app.datos.t.pon:t", "", "a.H:a.F a.D:app.datos.t.pon"),
                                           ["funcion a.H ya no llama a a.G", "funcion a.G retirada"], [], []),
    "se mudan las dos": (_h("a.F:t b.G b.H a.D:t app.datos.t.pon:t", "", "b.G:a.F b.H:a.F,b.G a.D:app.datos.t.pon"), [],
                         ["funcion a.G pasa a b.G", "funcion a.H pasa a b.H"], []),
    "se muda y la callan": (_h("a.F:t b.G a.H a.D:t app.datos.t.pon:t", "", "b.G:a.F a.H:a.F a.D:app.datos.t.pon"), [],
                            ["funcion a.G pasa a b.G", "funcion a.H ya no llama a b.G"], []),
    "se muda la que llama, y calla": (_h("a.F:t a.G b.H a.D:t app.datos.t.pon:t", "", "a.G:a.F b.H:a.F a.D:app.datos.t.pon"), [],
                                      ["funcion a.H pasa a b.H", "funcion b.H ya no llama a a.G"], []),
    "la callan con el nombre viejo": (_h("a.F:t b.G a.H a.D:t app.datos.t.pon:t", "", "b.G:a.F a.H:a.F a.D:app.datos.t.pon"),
                                      ["funcion a.G pasa a b.G", "funcion a.H ya no llama a a.G"], [], []),
    # la escritura de app/datos es de quien la llama: una linea y no dos; si por otra la sigue escribiendo, la de la llamada
    "la de app/datos": (_h("a.F:t a.G a.H a.D app.datos.t.pon:t", "", "a.G:a.F a.H:a.F,a.G a.D:"), [], ["funcion a.D ya no escribe t"], []),
    "la de app/datos, y la sigue escribiendo": (_h("a.F:t a.G a.H a.D:t app.datos.t.pon:t", "", "a.G:a.F a.H:a.F,a.G a.D:"), [],
                                                ["funcion a.D ya no llama a app.datos.t.pon"], []),
    "la llamada deja de escribir": (_h("a.F a.G a.H a.D:t app.datos.t.pon:t", "", "a.G:a.F a.H:a.F,a.G a.D:app.datos.t.pon"), [],
                                    ["funcion a.F ya no escribe t"], []),
}
# dejar de escribir una tabla no tapa otra llamada perdida: ni la de otra tabla de app/datos, ni la que no es de app/datos
FOTO_DOS = _h("a.F:t a.G:t a.D:t,u app.datos.t.pon:t app.datos.u.pon:u", "", "a.G:a.F a.D:app.datos.t.pon,app.datos.u.pon")
TODOS = {**{c: (FOTO, *x) for c, x in CASOS.items()}, **{c: (FOTO_LL, *x) for c, x in DE_LLAMADAS.items()},
         "deja de escribir y de llamar": (FOTO_DOS, _h("a.F:t a.G a.D:u app.datos.t.pon:t app.datos.u.pon:u", "", "a.G: a.D:"), [],
                                          ["funcion a.D ya no escribe t", "funcion a.G ya no escribe t",
                                           "funcion a.D ya no llama a app.datos.u.pon", "funcion a.G ya no llama a a.F"], [])}


@pytest.mark.parametrize("caso", TODOS)
def test_c_que_se_pide_y_que_sobra(caso):
    foto, arbol, lineas, pide, sobra = TODOS[caso]
    for orden in itertools.islice(itertools.permutations(lineas), 24):  # el orden da igual, y repetir una linea tambien
        faltan, sobran = D.juzga(foto, [*orden, *orden], arbol)
        assert (_lineas(faltan), sorted(sobran)) == (pide, sobra), orden
    assert D.juzga(foto, [x for x in lineas if x not in sobra] + pide, arbol) == ([], {})  # haciendole caso, verde


@pytest.mark.parametrize("caso", [c for c, (*_, pide, _) in TODOS.items() if pide])
def test_c_el_mensaje_lleva_la_linea_exacta(caso):
    foto, arbol, lineas, pide, sobra = TODOS[caso]
    m = D.mensaje(*D.juzga(foto, lineas, arbol))
    assert [x.strip() for x in m.splitlines() if x.startswith("      ")][:len(pide)] == pide
    assert "tests/duenos_declarados.txt" in m and "regener" not in m.lower() and "asienta" not in m


# Lo que cambiaron de verdad las cinco ramas que esta prueba paro: (la foto y el arbol de cada una, solo en lo que
# difieren; las lineas que se le piden hoy). LR8-R no toca app/: ninguna.
FLUJO = A + "impacto-flujo"
RAMAS = {
    "T33-A": (_h(), _h("", f"{FLUJO}:ohlcv,orderflow_cobertura,orderflow_minuto,orderflow_minuto_hecha"),
              [f"ruta {FLUJO} lee {t}" for t in ("ohlcv", "orderflow_cobertura", "orderflow_minuto", "orderflow_minuto_hecha")]),
    "L67": (_h("app.libro.Lado.pon app.libro.Libro.pon"), _h("app.libro_reposicion.escribe:libro_reposicion app.libro.LadoContado.aplica"),
            ["funcion app.libro.Lado.pon retirada", "funcion app.libro.Libro.pon retirada",
             "funcion app.libro_reposicion.escribe escribe libro_reposicion"]),
    "LR6": (_h("app.orderflow.Almacen._desde app.orderflow.Almacen.hasta app.orderflow.Almacen.poda_mudos"),
            _h("app.orderflow_cobertura.Lectura._desde app.orderflow_cobertura.Lectura.hasta app.orderflow.rebaja_minuto:orderflow_cobertura"),
            ["funcion app.orderflow.Almacen._desde pasa a app.orderflow_cobertura.Lectura._desde",
             "funcion app.orderflow.Almacen.hasta pasa a app.orderflow_cobertura.Lectura.hasta",
             "funcion app.orderflow.Almacen.poda_mudos retirada",
             "funcion app.orderflow.rebaja_minuto escribe orderflow_cobertura"]),
    "LR8-R": (_h(), _h(), []),
    "T32-A": (_h("", f"{A}tendencia:"), _h("app.tendencia_registro.Registro.vuelta:tendencia_giro", f"{A}tendencia:tendencia_giro"),
              ["funcion app.tendencia_registro.Registro.vuelta escribe tendencia_giro", f"ruta {A}tendencia lee tendencia_giro"]),
}


@pytest.mark.parametrize("nombre", RAMAS)
def test_c_las_cinco_ramas_piden_una_linea_por_hecho(nombre):
    foto, arbol, lineas = RAMAS[nombre]
    assert _lineas(D.juzga(foto, [], arbol)[0]) == lineas
    hechos = sum(1 if k not in arbol[de] else len(foto[de].get(k, set()) ^ arbol[de][k])
                 for de in foto for k in foto[de] | arbol[de])
    assert len(lineas) <= hechos


@pytest.mark.parametrize("una, otra", list(itertools.permutations([r for r in RAMAS if r != "LR8-R"], 2)))
def test_c_dos_ramas_se_juntan_con_las_lineas_de_las_dos(una, otra):
    juntos = [{de: {**RAMAS[una][i][de], **RAMAS[otra][i][de]} for de in ("funciones", "rutas", "llamadas")} for i in (0, 1)]
    lineas = RAMAS[una][2] + RAMAS[otra][2]
    assert D.juzga(juntos[0], lineas, juntos[1]) == ([], {})
    for i, linea in enumerate(lineas):  # y sin una cualquiera, se pide esa
        assert _lineas(D.juzga(juntos[0], lineas[:i] + lineas[i + 1:], juntos[1])[0]) == [linea]


def test_c_la_mudada_es_la_que_mas_se_parece():
    dos = D.juzga(_h("a.F:t,u,v b.F:t"), [], _h("c.F:t"))[0]
    assert _lineas(dos) == ["funcion a.F retirada", "funcion b.F pasa a c.F"]
    assert "pasa a <la nueva>" in dos[0][0]  # y si no era esa, el mensaje dice como se declara


def test_c_si_se_va_la_que_llamaba_el_mensaje_dice_a_quien():
    arbol = _h("a.F:t a.G a.D:t app.datos.t.pon:t", "", "a.G:a.F a.D:app.datos.t.pon")
    assert "a.H ya no esta (llamaba a a.F; llamaba a a.G)" in D.mensaje(*D.juzga(FOTO_LL, [], arbol))


def test_c_la_foto_guarda_solo_las_llamadas_que_llevan_a_una_escritora(tmp_path):
    h = _h("e:t uno dos nada otra", "/r:t", "dos:uno,nada uno:e,uno nada:otra otra:")  # nada y otra no llevan a ninguna; uno se llama a si misma
    assert D.de_escritura(h)["llamadas"] == {"dos": {"uno"}, "uno": {"e"}}
    (tmp_path / D.FOTO).parent.mkdir(parents=True)
    (tmp_path / D.FOTO).write_text(D.texto_de_foto(h))
    assert D.lee_foto(tmp_path) == D.de_escritura(h)
    assert {'  ["dos", "uno"],', '  ["uno", "e"]'} <= set((tmp_path / D.FOTO).read_text().splitlines())  # una por linea


def test_c_como_se_lee_el_fichero():
    assert D.lineas_de("# nota\n\n  función  a.F   escribe t  # por que\nruta /r lee u\n") == ["funcion a.F escribe t", "ruta /r lee u"]
    assert (RAIZ / D.DECLARADOS).read_text().count(D.MARCA) == 1
    assert not D.lineas_de(D._cabecera((RAIZ / D.DECLARADOS).read_text()))  # los ejemplos de la cabecera no declaran nada


def test_c_la_cota_sube_dos_llamadores_y_ni_uno_mas():
    # pura <- uno <- dos <- tres; cada una llama a otra que escribe su tabla
    llama = {"pura": set(), "uno": {"pura", "e1"}, "dos": {"uno", "e2"}, "tres": {"dos", "e3"}, "e1": set(), "e2": set(), "e3": set()}
    c = D.cota(_h("pura uno dos tres e1:t1 e2:t2 e3:t3", "/r1:t1 /r2:t2 /r3:t3 /otra:zz"), llama)
    assert c["pura"] == {"tablas_k0": [], "por_tabla_k0": [], "tablas_escritas": {"t1": ["e1"], "t2": ["e2"]}, "por_tabla": ["/r1", "/r2"]}
    assert c["uno"]["por_tabla"] == ["/r1", "/r2", "/r3"] and c["e1"]["por_tabla_k0"] == ["/r1"]


def test_c_una_escritora_a_la_que_ya_no_llama_nadie(tmp_path):
    fuentes = {
        "app/uno.py": "def F():\n    G()\n\n\ndef G():\n    pass\n\n\ndef H():\n    H()\n\n\ndef K():\n    pass\n\n\nclass C:\n    def m(self):\n        pass\n",
        "app/otro.py": "def H():\n    pass\n\n\nH()\nx.m()\n",  # la H de aqui no es la de uno, que solo se llama a si misma
        "tools/t.py": "from app import uno\n\nuno.F()\n",
    }
    for f, texto in fuentes.items():
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_text(texto)
    sitio = {f"app.uno.{f}": "app/uno.py:1" for f in ("F", "G", "H", "K", "C.m")} | {"app.otro.H": "app/otro.py:1"}
    m = D.Medida(_h(" ".join(f"{f}:t" for f in sitio)), sitio, {})
    assert D.sin_quien_la_nombre(tmp_path, m) == {"app.uno.H", "app.uno.K"}
    m.hechos["funciones"]["app.uno.K"] = set()  # la que no escribe no se mira
    assert D.sin_quien_la_nombre(tmp_path, m) == {"app.uno.H"}


# ------------------------------------------------------------------------------------------------------------ (d)
@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Un repo pequeno con el arbol fijo de K88, la foto de ayer y una linea declarada."""
    for k, v in {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_AUTHOR_NAME": "op", "GIT_AUTHOR_EMAIL": "op@x",
                 "GIT_COMMITTER_NAME": "op", "GIT_COMMITTER_EMAIL": "op@x"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(D, "RAIZ", tmp_path)
    monkeypatch.setattr(D, "PRUEBAS", ("tests/test_mini.py",))
    monkeypatch.setattr(D, "generador", lambda _de=D.generador: _de(RAIZ / "harness/bin/arquitectura"))
    for sub in ("app", "sql"):
        shutil.copytree(RAIZ / "harness/checks/K88-datos" / sub, tmp_path / sub, ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "tests/fixtures").mkdir(parents=True)
    (tmp_path / "tests/test_mini.py").write_text("def test_mini():\n    assert True\n")
    (tmp_path / ".gitignore").write_text("__pycache__/\n")
    hechos = D.mide(D.generador(), tmp_path).hechos
    f = next(f for f, tablas in sorted(hechos["funciones"].items()) if tablas)
    t = min(hechos["funciones"][f])
    ayer = {**hechos, "funciones": {**hechos["funciones"], f: hechos["funciones"][f] - {t}}}
    (tmp_path / D.FOTO).write_text(D.texto_de_foto(ayer))
    (tmp_path / D.DECLARADOS).write_text(f"# ayuda\n{D.MARCA}# la de mi rama\nfuncion {f} escribe {t}  # a proposito\n")
    assert D.juzga(D.lee_foto(tmp_path), D.declaradas(tmp_path), hechos) == ([], {})
    assert D._git("init", "-q").returncode == D._git("add", "-A").returncode == D._git("commit", "-qm", "ayer").returncode == 0
    return tmp_path, hechos, f"funcion {f} escribe {t}"


def _estado(repo: Path) -> tuple[str, ...]:
    return (D._git("rev-parse", "HEAD").stdout, D._git("status", "--porcelain").stdout, (repo / D.FOTO).read_text(),
            (repo / D.DECLARADOS).read_text())


def test_d_asienta_en_un_commit(repo, monkeypatch, capsys):
    raiz, hechos, linea = repo
    monkeypatch.setattr(D, "declaradas", lambda _de=D.declaradas: _de(raiz))
    assert D.asienta() == 0, capsys.readouterr().out
    assert D.lee_foto(raiz) == D.de_escritura(hechos) and (raiz / D.DECLARADOS).read_text() == "# ayuda\n" + D.MARCA
    assert D._git("status", "--porcelain").stdout == ""
    assert D._git("diff", "--name-only", "HEAD~1", "HEAD").stdout.split() == [str(D.DECLARADOS), str(D.FOTO)]
    assert linea in D._git("log", "-1", "--format=%b").stdout.splitlines()
    antes = _estado(raiz)
    assert D.asienta() == 0 and _estado(raiz) == antes  # otra vez: nada que asentar, y ningun commit


@pytest.mark.parametrize("quien", ["nadie", "sin correo", "otro"])
def test_d_firma_el_operador_si_git_no_tiene_a_nadie(repo, monkeypatch, quien):
    raiz, _, _ = repo
    monkeypatch.setattr(D, "declaradas", lambda _de=D.declaradas: _de(raiz))
    for k in ("AUTHOR_NAME", "AUTHOR_EMAIL", "COMMITTER_NAME", "COMMITTER_EMAIL"):
        monkeypatch.delenv(f"GIT_{k}")
    monkeypatch.delenv("EMAIL", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)  # la de esta maquina, si la hay, no cuenta
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k, v in {"nadie": {}, "sin correo": {"user.name": "x"}, "otro": {"user.name": "x", "user.email": "x@y"}}[quien].items():
        D._git("config", k, v)
    config = (raiz / ".git/config").read_text()
    assert D.asienta() == 0
    firma = "x <x@y>" if quien == "otro" else "operador <operador@coinalyze.local>"
    assert D._git("log", "-1", "--format=%an <%ae>|%cn <%ce>").stdout.strip() == f"{firma}|{firma}"
    assert (raiz / ".git/config").read_text() == config


@pytest.mark.parametrize("donde", ["_identidad", "_trae"])  # antes del commit; y con el hecho y los dos ficheros sin traer
def test_d_si_muere_a_medias_la_misma_orden_lo_termina(repo, monkeypatch, donde):
    raiz, hechos, _ = repo
    monkeypatch.setattr(D, "declaradas", lambda _de=D.declaradas: _de(raiz))
    inicio = _estado(raiz)

    def muere(*_a):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(D, donde, muere)
        with pytest.raises(KeyboardInterrupt):
            D.asienta()
    if donde == "_identidad":
        assert _estado(raiz) == inicio
    else:
        # lo que alguien escriba entretanto en uno de los dos no se pisa
        suyo = (raiz / D.DECLARADOS).read_text()
        (raiz / D.DECLARADOS).write_text(suyo + "ruta /mia retirada\n")
        medio = _estado(raiz)
        assert D.asienta() == 1 and _estado(raiz) == medio
        (raiz / D.DECLARADOS).write_text(suyo)
    assert D.asienta() == 0
    assert D.lee_foto(raiz) == D.de_escritura(hechos) and not D.declaradas()
    assert D._git("status", "--porcelain").stdout == "" and D._git("rev-list", "--count", "HEAD").stdout.strip() == "2"


@pytest.mark.parametrize("estorbo", ["modificado", "sin seguir", "en el indice", "pruebas rojas", "sin pruebas", "git no deja",
                                     "merge a medias"])
def test_d_no_asienta_ni_toca_nada(repo, monkeypatch, capsys, estorbo):
    raiz, _, _ = repo
    monkeypatch.setattr(D, "declaradas", lambda _de=D.declaradas: _de(raiz))
    if estorbo == "modificado":
        (raiz / "tests/test_mini.py").write_text("def test_mini():\n    assert 1\n")
    elif estorbo in ("sin seguir", "en el indice"):
        (raiz / "otro.txt").write_text("x\n")
        if estorbo == "en el indice":
            D._git("add", "otro.txt")
    elif estorbo in ("pruebas rojas", "sin pruebas"):
        (raiz / "tests/test_mini.py").write_text("def test_mini():\n    assert False\n" if estorbo == "pruebas rojas" else "")
        D._git("commit", "-qam", estorbo)
    elif estorbo == "merge a medias":
        (raiz / ".git/MERGE_HEAD").write_text(D._git("rev-parse", "HEAD").stdout)
    else:
        gancho = raiz / ".git/hooks/pre-commit"
        gancho.parent.mkdir(exist_ok=True)
        gancho.write_text("#!/bin/sh\nexit 1\n")
        gancho.chmod(0o755)
    antes = _estado(raiz)
    assert D.asienta() == 1 and _estado(raiz) == antes
    assert "NO SE ASIENTA" in capsys.readouterr().out


def test_d_la_orden_sin_nombre_no_escribe(tmp_path):
    p = subprocess.run([D.sys.executable, str(RAIZ / "tests/duenos_hechos.py"), "--asiento"], capture_output=True, text=True, cwd=tmp_path)
    assert p.returncode == 2 and "--asienta" in p.stdout

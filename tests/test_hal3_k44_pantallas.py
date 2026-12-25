"""HAL-3 · K44 no carga a la mesa lo que pide otra pantalla nuestra, y sigue rojo si lo pide la mesa.

El 2026-12-23 K44 dijo «la mesa pide FUERA de su contrato» por 1 691 peticiones de la cinta que hacia el footprint. Aqui se
planta el log de nginx de esa hora (un navegador, una peticion por segundo, sin referer) y se corre el check entero.
"""

import datetime as dt
import gzip
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = "harness/checks/K44-el-sobre-que-nadie-pide.sh"
A = "/api"  # las rutas van partidas: escritas enteras, bin/arquitectura contaria esta prueba como consumidora
CINTA = A + "/orderflow/cinta?symbol=BTC&venues=binance_usdm&minutos=1&limit=1000"
TERMINAL = "/static/terminal.html"
AHORA = 1_790_960_000
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:156.0) Gecko/20100101 Firefox/156.0"
MESA = "2" * 40


def linea(seg, ruta, estado=200, ip="10.10.100.101"):
    hora = dt.datetime.fromtimestamp(AHORA + seg, dt.timezone(dt.timedelta(hours=-6))).strftime("%d/%b/%Y:%H:%M:%S -0600")
    return f'{ip} - operator [{hora}] "GET {ruta} HTTP/1.1" {estado} 100 "-" "{UA}"'


def la_mesa(desde=-10_790):
    """Una carga de la mesa en `/` y lo que pide: su nucleo, una parte y 40 refrescos."""
    lineas = ["C " + linea(desde - 10, "/"), "A " + linea(desde, A + "/mesa/decide?frame=scalp"),
              "A " + linea(desde + 1, A + "/scalp/signals?symbol=X")]
    return lineas + ["A " + linea(desde + 15 * k, A + "/mesa/decide?frame=scalp") for k in range(1, 41)]


def cada_segundo(desde, n, ruta=CINTA):
    return ["A " + linea(desde + k, ruta) for k in range(n)]


def arbol(tmp_path, cambia=None):
    """Una copia de lo que K44 lee del arbol, con los cambios {fichero: (de, a)} puestos."""
    copia = tmp_path / "arbol"
    for d in ("static", "app/rutas"):
        shutil.copytree(RAIZ / d, copia / d, ignore=shutil.ignore_patterns("__pycache__", "*.pdf"))
    shutil.copy(RAIZ / "app/api.py", copia / "app/api.py")
    (copia / "harness/checks").mkdir(parents=True)
    for f in (RAIZ / "harness/checks").glob("K4[34]*"):
        shutil.copy(f, copia / "harness/checks" / f.name)
    for fichero, (de, a) in (cambia or {}).items():
        texto = (copia / fichero).read_text(encoding="utf-8")
        assert de in texto, (fichero, de)
        (copia / fichero).write_text(texto.replace(de, a, 1), encoding="utf-8")
    return copia


def k44(tmp_path, lineas, repo=RAIZ):
    log = tmp_path / "log"
    log.write_text("\n".join([f"AHORA {AHORA}", *lineas, f"D 2026-09-01T00:00:00Z current -> /opt/coinalyze/releases/{MESA}",
                              f"R {MESA} mesa.html", "K44-FIN"]) + "\n")
    r = subprocess.run(["bash", str(repo / CHECK)], capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, REPO=str(repo), K44_LOG_FICHERO=str(log)))
    return r.returncode, r.stdout


@pytest.mark.parametrize(("pagina", "dice"), [(TERMINAL, "terminal"), ("/libro", "libro"), ("/flujo", "footprint")])
def test_la_cinta_de_otra_pantalla_no_se_carga_a_la_mesa(tmp_path, pagina, dice):
    """El caso del 23 de diciembre: 1 691 peticiones de la cinta, una por segundo, con la mesa abierta al lado."""
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, pagina), *cada_segundo(-8990, 1691)])
    assert rc == 0, salida
    assert "NADA fuera de su contrato" in salida.splitlines()[0], salida
    assert f"  {dice} · 1691 peticion(es) a sus rutas" in salida and "SIN ATRIBUIR" not in salida, salida


@pytest.mark.parametrize("ruta", ["/orderflow/grandes-zona?symbol=BTC", "/orderflow/grandes-capa?x=1", "/libro/mapa?s=BTC",
                                  "/libro/ultimo?symbol=BTC", "/orderflow/perfil?symbol=BTC"])
def test_todo_lo_de_la_terminal_es_suyo(tmp_path, ruta):
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, TERMINAL), *cada_segundo(-8990, 7, A + ruta)])
    assert rc == 0 and "  terminal · 7 peticion(es)" in salida, salida


def test_el_footprint_que_pide_el_libro_es_del_libro(tmp_path):
    """La misma falta en otra ruta: /libro pide el footprint y sin /flujo delante se le cargaba a la mesa."""
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, "/libro"),
                                *cada_segundo(-8990, 9, A + "/orderflow/footprint?symbol=BTC")])
    assert rc == 0 and "  libro · 9 peticion(es)" in salida, salida


def test_dos_pantallas_que_piden_lo_mismo_se_nombran_las_dos_y_se_cuentan_una_vez(tmp_path):
    cargas = ["C " + linea(-9000, TERMINAL), "C " + linea(-8999, TERMINAL), "C " + linea(-8998, "/libro")]
    rc, salida = k44(tmp_path, [*la_mesa(), *cargas, *cada_segundo(-8990, 11)])
    assert rc == 0 and "  libro o terminal · 11 peticion(es) a sus rutas, suyas" in salida, salida


def test_sin_la_carga_de_su_pantalla_se_le_sigue_cargando_a_la_mesa(tmp_path):
    rc, salida = k44(tmp_path, [*la_mesa(), *cada_segundo(-8990, 1691)])
    assert rc == 1 and f"pide FUERA de su contrato (K44-contrato-mesa.tsv): {A}/orderflow/cinta(1691)" in salida, salida


@pytest.mark.parametrize(("carga", "rc"), [(-8990, 0), (-8989, 1)])
def test_borde_la_peticion_del_mismo_segundo_que_la_carga(tmp_path, carga, rc):
    """La peticion del segundo de la carga es de la pantalla; la de un segundo antes, no."""
    r, salida = k44(tmp_path, [*la_mesa(), *cada_segundo(-8990, 1), "C " + linea(carga, TERMINAL)])
    assert r == rc, salida


def test_una_carga_que_no_se_sirvio_no_cuenta(tmp_path):
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, TERMINAL, 401), *cada_segundo(-8990, 3)])
    assert rc == 1, salida


def test_la_carga_de_otro_navegador_no_cuenta(tmp_path):
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, TERMINAL, ip="10.10.100.99"), *cada_segundo(-8990, 3)])
    assert rc == 1, salida


def test_una_terminal_abierta_hace_cinco_dias_ya_no_es_la_duena(tmp_path):
    """HAL3-R: valia toda la que el log conserva, y con eso un /flujo de hace diez dias tapaba lo que la mesa pidiera hoy. Si de
    verdad es una pestana vieja, el ROJO lo dice."""
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-5 * 86_400, TERMINAL), *cada_segundo(-8990, 20)])
    assert rc == 1 and f"FUERA de su contrato (K44-contrato-mesa.tsv): {A}/orderflow/cinta(20)" in salida, salida
    assert ("  OJO · 20 de las peticiones de la mesa son de rutas que solo pide la terminal, que ese navegador abrio hace mas de 48 h"
            in salida), salida


@pytest.mark.parametrize("pagina", [TERMINAL, "/libro", "/flujo"])
@pytest.mark.parametrize(("carga", "rc"), [(-48 * 3600, 0), (-48 * 3600 - 1, 1)])
def test_borde_las_48_horas_valen_tambien_para_las_otras_pantallas(tmp_path, pagina, carga, rc):
    r, salida = k44(tmp_path, [*la_mesa(), "C " + linea(carga, pagina), *cada_segundo(-8990, 20)])
    assert r == rc and ("  OJO · 20 " in salida) is bool(rc), salida


@pytest.mark.parametrize(("carga", "dice"), [(-48 * 3600, "la mesa (static/mesa.html, cargada por"), (-48 * 3600 - 1, "SIN ATRIBUIR")])
def test_borde_las_48_horas_de_la_mesa_no_cambian(tmp_path, carga, dice):
    _, salida = k44(tmp_path, ["C " + linea(carga, "/mesa"), "A " + linea(-100, A + "/mesa/decide?frame=scalp")])
    assert dice in salida, salida


def test_mutante_la_mesa_empieza_a_pedir_la_cinta_y_es_rojo(tmp_path):
    """El programa roto de verdad: aunque la terminal este abierta, la cinta ya no es solo de las otras pantallas."""
    roto = arbol(tmp_path, {"static/mesa/mesa-app.js": ("'use strict';", f"'use strict';\npedir('{A}/orderflow/cinta', {{}});")})
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, TERMINAL), *cada_segundo(-8990, 1691)], roto)
    assert rc == 1 and f"FUERA de su contrato (K44-contrato-mesa.tsv): {A}/orderflow/cinta(1691)" in salida, salida


# --- HAL3-R: la mesa escribe entera la ruta que pide, y si no, no hay VERDE --------------------------------------------------
COMPUESTAS = {
    "suma": f"pedir('{A}' + '/orderflow/cinta', {{}});",
    "plantilla": "pedir(`${R9}/cinta`, {});",
    "variable": "pedir(RUTA9, {});",
    "corta y sigue": f"pedir('{A}/order' + 'flow/cinta', {{}});",
    "solo la raiz": f"fetch('{A}/' + X9);",
    "websocket": "new WebSocket(base9 + '/orderflow/cinta');",
    "otro nombre": "const p9 = pedir; p9(RUTA9);",
}


@pytest.mark.parametrize("forma", COMPUESTAS)
@pytest.mark.parametrize("hace", [9000, 10 * 86_400])
def test_una_ruta_compuesta_en_la_mesa_no_es_verde(tmp_path, forma, hace):
    """El programa roto: la mesa pide la cinta sin que static/ lo diga, y ese navegador abrio /flujo. Era VERDE, a nombre del footprint."""
    roto = arbol(tmp_path, {"static/mesa/mesa-app.js": ("'use strict';", f"'use strict';\n{COMPUESTAS[forma]}")})
    linea_js = (roto / "static/mesa/mesa-app.js").read_text(encoding="utf-8").split("\n").index(COMPUESTAS[forma]) + 1
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-hace, "/flujo"), *cada_segundo(-8990, 1691)], roto)
    assert rc == (2 if hace == 9000 else 1), salida
    assert "NO MEDIDO: la mesa pide sin escribir la ruta entera" in salida.splitlines()[0], salida
    assert f"static/mesa/mesa-app.js:{linea_js} «{COMPUESTAS[forma]}»" in salida, salida


def test_una_ruta_compuesta_no_es_verde_aunque_nadie_mire_la_mesa(tmp_path):
    roto = arbol(tmp_path, {"static/mesa/mesa-app.js": ("'use strict';", "'use strict';\npedir(RUTA9);")})
    rc, salida = k44(tmp_path, ["C " + linea(-9000, "/flujo"), *cada_segundo(-8990, 5)], roto)
    assert rc == 2 and salida.startswith("NO MEDIDO: la mesa pide sin escribir"), salida


def test_un_guion_de_la_mesa_que_no_se_sabe_seguir_no_es_verde(tmp_path):
    roto = arbol(tmp_path, {"static/mesa.html": ('<script src="/static/mesa/mesa-app.js">', '<script src="flujo/flujo-app.js"></script>\n'
                                                 '    <script src="/static/mesa/mesa-app.js">')})
    rc, salida = k44(tmp_path, [*la_mesa(), "C " + linea(-9000, "/flujo"), *cada_segundo(-8990, 9)], roto)
    assert rc == 2 and "static/mesa.html:" in salida and 'src="flujo/flujo-app.js"' in salida.splitlines()[0], salida


def test_si_las_sueltas_no_se_pueden_leer_no_se_juzga(tmp_path):
    roto = arbol(tmp_path, {"harness/checks/K44-pantallas.py": ('if sys.argv[2:] == ["sueltas"]:', 'if sys.argv[2:]:\n        raise SystemExit(9)')})
    rc, salida = k44(tmp_path, la_mesa(), roto)
    assert rc == 2 and salida.startswith("NO MEDIDO: no se pudo leer en") and "rc=9" in salida, salida


def test_la_mesa_escribe_enteras_sus_rutas():
    """Si cae, aqui estan el fichero y la linea: la ruta va entera y literal en la llamada, '/api/...'. Si lo que cambio es la
    puerta (`pedir`, `pideRed` y `pideOtraVez`, en static/mesa/mesa-datos.js), se mira y se pone al dia PUERTAS en harness/checks/K44-pantallas.py."""
    assert _derivador().sueltas_de_la_mesa(RAIZ) == []


@pytest.mark.parametrize(("js", "lineas"), [
    ("pedir('@/b')", []),
    ("x = 1;\npedir( \n '@/b' , {a: 1})", []),
    ("fetch(`@/b?s=${s}`)", []),
    ("fetch(\"@/b?s=\" + s)", []),
    ("// pedir(x)\n/* fetch(y) */ const t = 'pedir(z)'; pedirVarias(z)", []),
    ("fetch(`@/b${s}`)", [1]),
    ("a;\npedir('@/b' + c)", [2]),
    ("pedir('@/b'.concat(c))", [1]),
    ("pedir(q ? '@/a' : '@/b')", [1]),
    ("pedir('@/')", [1]),
    ("pedir('/otra' + c)", [1]),
    ("`${pedir(x)}`", [1]),
    ("['@/a'].map(pedir);\nfetch.call(null, x);\nimport(m);\nnavigator.sendBeacon(u)", [1, 2, 3, 4]),
    ("async function pedir(ruta, params) {\n  return fetch(ruta);\n}", [1, 2]),
    ("pideOtraVez('@/b')", []),
    ("pideRed(u);\npideOtraVez('@/b' + c)", [1, 2]),
])
def test_que_peticion_dice_su_ruta_entera(js, lineas):
    assert [n for n, _ in _derivador().sueltas(js.replace("@", A))] == lineas


def test_una_pantalla_que_empieza_a_pedir_una_ruta_nueva_es_su_duena_sin_tocar_el_check(tmp_path):
    nuevo = arbol(tmp_path, {"static/libro/libro-app.js": ("'use strict';", f"'use strict';\nconst NUEVA = '{A}/libro/nueva';")})
    ventana = [*la_mesa(), "C " + linea(-9000, "/libro"), *cada_segundo(-8990, 4, A + "/libro/nueva?x=1")]
    rc, salida = k44(tmp_path, ventana, nuevo)
    assert rc == 0 and "  libro · 4 peticion(es)" in salida, salida
    assert k44(tmp_path, ventana)[0] == 1


def test_sin_static_no_se_juzga(tmp_path):
    roto = arbol(tmp_path)
    shutil.rmtree(roto / "static")
    rc, salida = k44(tmp_path, la_mesa(), roto)
    assert rc == 2 and salida.startswith("NO MEDIDO: no se pudo sacar de"), salida


def _derivador():
    spec = importlib.util.spec_from_file_location("k44_pantallas", RAIZ / "harness/checks/K44-pantallas.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_lo_derivado_de_la_mesa_es_su_contrato():
    """El derivador, contra una lista que no sale de el: el contrato declarado, ruta a ruta."""
    contrato = [ln.split("\t")[0] for ln in (RAIZ / "harness/checks/K44-contrato-mesa.tsv").read_text().splitlines()
                if ln.startswith(A)]
    todas = _derivador().pantallas(RAIZ)
    assert todas["mesa.html"]["rutas"] == sorted(contrato) and "/" in todas["mesa.html"]["urls"]
    assert todas["terminal.html"]["urls"] == [TERMINAL]
    assert todas["libro.html"]["urls"] == ["/libro", "/static/libro.html"]


def test_toda_ruta_que_pide_una_pantalla_existe_y_tiene_duena():
    """Cada ruta que nombra el codigo de static/ sale en alguna pantalla: un guion que ninguna carga quedaria sin duena."""
    d = _derivador()
    todas = d.pantallas(RAIZ)
    con_duena = {r for p in todas.values() for r in p["rutas"]}
    sueltas = {f"{js.relative_to(RAIZ)}: {r}" for js in (RAIZ / "static").rglob("*.js") if "vendor" not in js.parts
               for r in d.rutas(js.read_text(encoding="utf-8")) - con_duena}
    assert not sueltas


@pytest.mark.parametrize(("js", "rutas"), [
    ("// pedir('@/a')\npedir('@/b');", {"@/b"}),
    ("/* '@/a' */ x = \"@/b?c=1\"", {"@/b"}),
    ("const r = /['\"`/]/g; pedir('@/b')", {"@/b"}),
    ("const x = a / b; pedir('@/b'); y = c / d", {"@/b"}),
    ("f(`x ${g(`y ${h} // z`)} '`); pedir('@/b')", {"@/b"}),
    ("fetch(`@/b?s=${s}`)", {"@/b"}),
    ("fetch(`@/lib/${x}`)", {"@/lib/*"}),
    ("return '@/g-' + id + '?' + q;", {"@/g-*"}),
    ("const t = 'mira @/a en el manual';", set()),
    ("const u = 'http://x'; pedir('@/b')", {"@/b"}),
])
def test_solo_cuenta_lo_que_el_codigo_pide(js, rutas):
    assert _derivador().rutas(js.replace("@", A)) == {r.replace("@", A) for r in rutas}


def test_la_orden_que_corre_en_140_trae_la_carga_de_la_terminal(tmp_path):
    """La orden REAL sobre un access.log de mentira: la carga de la terminal sale tambien del comprimido de hace cinco
    dias; sus hojas de estilo y guiones no son cargas."""
    b, logs = tmp_path / "b", tmp_path / "logs"
    (b / "bin").mkdir(parents=True)
    logs.mkdir()
    (b / "env").write_text("")
    (logs / "access.log.6.gz").write_bytes(gzip.compress((linea(-5 * 86_400, TERMINAL + "?a=1") + "\n").encode()))
    (logs / "access.log.2.gz").write_bytes(gzip.compress((linea(-100_000, "/static/terminal/terminal.css") + "\n").encode()))
    (logs / "access.log").write_text("\n".join([linea(-50, "/libro"), linea(-49, "/espacio"), linea(-48, "/static/x.html")]) + "\n")
    prod = b / "bin/prod"
    prod.write_text(f"#!/bin/bash\nsh -c \"${{1//\\/var\\/log\\/nginx/{str(logs).replace('/', chr(92) + '/')}}}\" | tee {b}/visto\n")
    prod.chmod(0o755)
    check = tmp_path / "K44.sh"
    check.write_text((RAIZ / CHECK).read_text().replace("B=/srv/coinanalyze/harness; ", f"B={b}; ", 1))
    env = {k: v for k, v in os.environ.items() if not k.startswith("K44_")}
    subprocess.run(["bash", str(check)], capture_output=True, text=True, timeout=120, env=dict(env, REPO=str(RAIZ)))
    visto = [ln for ln in (b / "visto").read_text().splitlines() if ln.startswith("C ")]
    assert [ln.split('"')[1].split()[1] for ln in visto] == [TERMINAL + "?a=1", "/libro"], visto

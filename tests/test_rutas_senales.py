"""LAS RUTAS DE SCALP Y SENALES A app/rutas/ (fase 2, PR 26a · T16c), Y LOS AYUDANTES COMUNES A app/rutas/comun.py.

La particion entera de lo que quedaba en app/api.py (73 GET, decidida por el operador) va en GRUPOS: 26a (este PR,
scalp y senales), 26b1 (estructura y niveles), 26b2 (contexto, derivados y flujo) y 27 (operacion, salud, ia, mesa y
paginas). 26b1, 26b2 y 27 salen A LA VEZ de esta rama: por eso, antes de mover ninguna ruta, cada ayudante de app/api.py
que usan rutas de dos o mas grupos (directa o transitivamente) pasa a app/rutas/comun.py (C0b), y ninguno de esos PR
tiene que tocar el de otro. Aqui se fija:
  (a0) el censo AST sobre app/api.py: ningun ayudante de 2+ grupos queda en api.py;
  (a) las 15 se sirven desde app.rutas.scalp y app.rutas.senales; las demas, donde estaban; el contrato, el de la base;
  (b) el comparador de PR 24, LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico y
      tests/compara_rutas_senales.json: rc 0, 0 diferencias, 0 sin juicio; y una diferencia plantada en una ruta
      movida sale (rc 1);
  (c) cada parche que se movio muerde en app.rutas.scalp, y devuelto a app.api no;
  (d) cada lector que solo miraba app/api.py y ahora cubre app/rutas/ caza su marca plantada alli;
  (e) K20 enumera las 15 desde app/rutas/;
  (f) ni app/api.py ni ningun modulo de app/rutas/ pasa de 2000 lineas.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402

GRUPOS: dict[str, tuple[str, ...]] = {
    "26a": tuple(f"/api/scalp/{r}" for r in (
        "summary", "delta-matrix", "execution-cost", "orderbook", "absorption", "liquidations", "alerts", "signals",
        "basis", "liquidation-levels")) + tuple(f"/api/signals/{r}" for r in (
        "ledger", "outcomes", "execution", "replay", "visibility")),
    "26b1": tuple(f"/api/{r}" for r in (
        "profile", "volume-profile", "delta-profile", "price-barriers", "zone/analysis", "range/validate",
        "level/breakout", "wyckoff", "rango/estructura", "reference-levels", "structure-detail", "structure",
        "market-memory", "setup", "swing-score", "trend-matrix", "verdicts", "divergences", "hypothesis", "daily")),
    "26b2": tuple(f"/api/{r}" for r in (
        "snapshot", "carry/matriz", "market-impact", "positioning", "desk/state", "baselines", "flow/spot-vs-perp",
        "funding-context", "liquidation-map", "context-metadata", "cross-asset", "oi-context", "volatility",
        "passive-flow", "cvd-matrix", "macro-context", "external-macro", "data-confidence", "dashboard/state",
        "flujo/neto")),
    "27": tuple(f"/api/{r}" for r in (
        "symbols", "quality/feeds", "healthz", "stream", "ai/context", "ai/context/bundle", "ai/profiles",
        "mesa/decide", "mesa/entradas", "entradas", "posicion")) + ("/metrics", "/mesa", "/panel", "/flujo",
                                                                     "/espacio", "/libro", "/"),
}
GRUPO_DE = {camino: g for g, caminos in GRUPOS.items() for camino in caminos}
METODOS = {"get", "post", "put", "delete", "patch", "api_route"}


def _ruta(nodo: ast.AST) -> str | None:
    """El camino de `@app.<metodo>("...")`, o None."""
    for d in getattr(nodo, "decorator_list", ()):
        if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODOS
                and isinstance(d.func.value, ast.Name) and d.func.value.id == "app" and d.args
                and isinstance(d.args[0], ast.Constant)):
            return d.args[0].value
    return None


def _nombres(nodo: ast.AST) -> set[str]:
    """Los nombres libres de `nodo`: en una funcion, sin sus parametros ni lo que asigna (una variable local que se
    llama como una ruta, p. ej. `snapshot`, no es una llamada a esa ruta)."""
    usados, locales, globales = set(), set(), set()
    for n in ast.walk(nodo):
        if isinstance(n, ast.Name):
            (usados if isinstance(n.ctx, ast.Load) else locales).add(n.id)
        elif isinstance(n, ast.Global):
            globales.update(n.names)
        elif isinstance(n, ast.arg):
            locales.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not nodo:
            locales.add(n.name)
    if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return usados | locales
    return (usados - locales) | globales


def censo(fuente: str) -> tuple[dict[str, set[str]], set[tuple[str, str]], set[str]]:
    """({ayudante de nivel superior de app/api.py: grupos cuyas rutas lo usan, directa o transitivamente},
    {(ruta, ruta de OTRO grupo a la que llama)}, {ayudantes que usa tambien lo que se queda en api.py}).

    Ayudante: una funcion, clase o constante de nivel superior que no es una ruta ni `app` ni un import. El recorrido
    pasa por los ayudantes y se para en las rutas: lo que usa otra ruta es de su grupo, que se la lleva con ella."""
    arbol = ast.parse(fuente)
    definidos: dict[str, list[ast.AST]] = {}
    rutas: dict[str, str] = {}  # nombre del manejador -> camino
    raices_resto: list[ast.AST] = []  # el middleware, el websocket, el arranque y lo que se ejecuta al importar
    for nodo in arbol.body:
        if isinstance(nodo, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            camino = _ruta(nodo)
            if camino is not None:
                rutas[nodo.name] = camino
            elif nodo.decorator_list:
                raices_resto.append(nodo)
            definidos.setdefault(nodo.name, []).append(nodo)
        elif isinstance(nodo, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            objetivos = nodo.targets if isinstance(nodo, ast.Assign) else [nodo.target]
            nombres = [t.id for t in objetivos if isinstance(t, ast.Name)]
            for nombre in nombres:
                definidos.setdefault(nombre, []).append(nodo)
            if "app" in nombres or not nombres:
                raices_resto.append(nodo)
        else:
            raices_resto.append(nodo)
    ayudantes = set(definidos) - set(rutas) - {"app"}

    def alcanza(nodos: list[ast.AST]) -> tuple[set[str], set[str]]:
        vistos, otras, pila = set(), set(), [n for nodo in nodos for n in _nombres(nodo)]
        while pila:
            nombre = pila.pop()
            if nombre in rutas:
                otras.add(nombre)
            if nombre in vistos or nombre not in ayudantes:
                continue
            vistos.add(nombre)
            pila.extend(n for nodo in definidos[nombre] for n in _nombres(nodo))
        return vistos, otras

    tabla: dict[str, set[str]] = {}
    cruces = set()
    for manejador, camino in rutas.items():
        grupo = GRUPO_DE.get(camino)
        assert grupo, f"{camino}: ruta de app/api.py fuera de la particion"
        usados, otras = alcanza(definidos[manejador])
        for nombre in usados:
            tabla.setdefault(nombre, set()).add(grupo)
        cruces |= {(camino, rutas[o]) for o in otras if o != manejador and GRUPO_DE[rutas[o]] != grupo}
    resto, _ = alcanza(raices_resto)
    return tabla, cruces, resto


# ----------------------------------------------------------------------------------------------------------- (a0)
def test_ningun_ayudante_de_dos_o_mas_grupos_queda_en_app_api():
    tabla, _, _ = censo((RAIZ / "app" / "api.py").read_text(encoding="utf-8"))
    comunes = {n: sorted(g) for n, g in tabla.items() if len(g) >= 2}
    assert not comunes, comunes


# ----------------------------------------------------------------------------------------------------------- (a)
SCALP = tuple(c for c in GRUPOS["26a"] if c.startswith("/api/scalp/"))
SENALES = tuple(c for c in GRUPOS["26a"] if c.startswith("/api/signals/"))


def test_las_15_viven_en_app_rutas_y_las_demas_donde_estaban():
    from test_rutas_mercado import _modulo_esperado, _montadas

    vistas = _montadas()
    assert {c: vistas[f"GET {c}"] for c in SCALP} == dict.fromkeys(SCALP, "app.rutas.scalp")
    assert {c: vistas[f"GET {c}"] for c in SENALES} == dict.fromkeys(SENALES, "app.rutas.senales")
    mal = {k: m for k, m in vistas.items() if m != _modulo_esperado(k)}
    assert not mal, mal
    # lo que queda en app.api, contado en el contrato con la particion declarada (lote 5, C1: sin cifra a mano)
    from test_rutas_mercado import esperado_por_modulo

    assert sum(1 for m in vistas.values() if m == "app.api") == esperado_por_modulo()["app.api"]
    fuente = (RAIZ / "app" / "api.py").read_text(encoding="utf-8")
    assert not re.search(r'@app\.\w+\("/api/(scalp|signals)/', fuente)


# El contrato igual al de la base: tests/test_lote5.py::test_a_el_contrato_es_el_de_la_base (lote 5: la base,
# origin/impl/f2-lote-4, no trae tests/contrato_rutas.json; se calcula de su arbol con tools/contrato_rutas.py --arbol).


URLS_SENALES = RAIZ / "tests" / "compara_rutas_senales.json"


def test_las_url_de_scalp_y_senales_son_las_15_con_sus_valores():
    entradas = json.loads(URLS_SENALES.read_text(encoding="utf-8"))
    urls, declarados = cr.urls_de_mas(entradas, {}, "2026-12-14T14:28:00+00:00")
    assert urls == [e if isinstance(e, str) else e["url"] for e in entradas]  # ninguna lleva ventana de VENTANA_TABLA
    assert {u.split("?")[0] for u in urls} == set(GRUPOS["26a"])
    assert len(urls) == 124 and len(declarados) == 52
    assert {e for e, _ in declarados.values()} == {404, 422}
    assert {u.split("?")[0] for u, (e, _) in declarados.items() if e == 404} == set(GRUPOS["26a"])  # simbolo invalido


# ----------------------------------------------------------------------------------------------------------- (b)
def _arbol(tmp_path: Path, base: Path = RAIZ) -> Path:
    """Un arbol con app/ copiada (para plantar) y lo demas enlazado."""
    for hijo in base.iterdir():
        if hijo.name not in ("app", ".git", ".env"):
            (tmp_path / hijo.name).symlink_to(hijo)
    shutil.copytree(base / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def _planta(fichero: Path, viejo: str, nuevo: str) -> None:
    texto = fichero.read_text(encoding="utf-8")
    assert texto.count(viejo) >= 1, (fichero, viejo)
    fichero.write_text(texto.replace(viejo, nuevo, 1), encoding="utf-8")


LEDGER_TOPE = '"ventana_maxima_h": int(LEDGER_MAX_WINDOW.total_seconds() // 3600),'


def test_el_comparador_la_base_contra_este_arbol_y_una_diferencia_plantada(capsys, monkeypatch, tmp_path):
    """LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico, las URL del contrato y
    las de tests/compara_rutas_senales.json: rc 0, 0 diferencias, 0 sin juicio. Y el control: con el ledger plantado
    en app/rutas/senales.py (ventana_maxima_h + 1), el comparador da rc 1 y nombra el campo."""
    base, muestra = os.environ.get("RUTAS_BASE"), os.environ.get("MUESTRA_MERCADO")
    if not base or not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("hacen falta RUTAS_BASE (arbol de la base) y MUESTRA_MERCADO")
    from test_compara_rutas import _base, _borra, _carga_muestra, _con_base
    from test_rutas_mercado import _modulo_esperado

    pedidas: list[str] = []
    corre = cr.corre

    def corre_y_apunta(arbol, dsn, reloj, urls):
        if not pedidas:
            pedidas.extend(urls)
        return corre(arbol, dsn, reloj, urls)

    monkeypatch.setattr(cr, "corre", corre_y_apunta)
    plantado = _arbol(tmp_path)
    _planta(plantado / "app" / "rutas" / "senales.py", LEDGER_TOPE, LEDGER_TOPE.replace("3600),", "3600) + 1,"))
    origen, nombre = _base("rutas_senales", lambda c: _carga_muestra(c, Path(muestra)))
    try:
        dsn = _con_base(origen, nombre)
        rc = cr.main([base, str(RAIZ), "--dsn", dsn, "--urls", str(URLS_SENALES)])
        salida = capsys.readouterr().out
        rc_plantado = cr.main([base, str(plantado), "--dsn", dsn, "--urls", str(URLS_SENALES),
                               "--solo", "^/api/signals/ledger"])
        salida_plantado = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no estables, .* 0 con diferencias; .*"
                     r"; 52 con su error declarado$", resumen), resumen
    sin = set(re.findall(r"^(?:SIN DATO|ERROR DECLARADO) (\S+):", salida, re.M))
    cuentas: dict[str, list[int]] = {}
    for u in pedidas:
        c = cuentas.setdefault(_modulo_esperado("GET " + u.split("?")[0]), [0, 0])
        c[0] += 1
        c[1] += u not in sin
    sys.stderr.write("".join(f"(b) {m}: {n} pedidas y comparadas, {d} con dato\n"
                             for m, (n, d) in sorted(cuentas.items())) + f"(b) {resumen}\n")
    assert cuentas["app.rutas.scalp"][1] > 0 and cuentas["app.rutas.senales"][1] > 0, cuentas
    # el control: la diferencia plantada sale (las URL del ledger que responden 200) y nombra el campo
    sys.stderr.write("(b) plantado: " + salida_plantado.splitlines()[-1] + "\n")
    assert rc_plantado == 1, salida_plantado
    difs = re.search(r"^ARBOL \S+: (\d+) URL con diferencias$", salida_plantado, re.M)
    assert difs and int(difs[1]) > 0, salida_plantado
    assert "ventana_maxima_h" in salida_plantado


# ----------------------------------------------------------------------------------------------------------- (c)
PARCHES = {  # fichero de pruebas: [(el parche en el modulo nuevo, el mismo parche devuelto a app.api)]
    "test_pr22_cvd_semantics.py": [('monkeypatch.setattr(ventana_corta, "delta_matrix", fake_delta)\n    result = await rutas_scalp.scalp_delta_matrix(',
                                    'monkeypatch.setattr(api, "delta_matrix", fake_delta)\n    result = await rutas_scalp.scalp_delta_matrix('),
                                   ('monkeypatch.setattr(rutas_scalp, "resolve_matrix_as_of", fixed_as_of)',
                                    'monkeypatch.setattr(api, "resolve_matrix_as_of", fixed_as_of)')],
    "test_p1_timeframes_and_spot.py": [("    ventana_corta.delta_matrix = fake_delta_matrix",
                                        "    api_module.delta_matrix = fake_delta_matrix")],
}
CASOS_PARCHE = [(f, i) for f, cambios in sorted(PARCHES.items()) for i in range(len(cambios))]


@pytest.mark.parametrize("fichero,i", CASOS_PARCHE)
def test_cada_parche_muerde_en_su_modulo_nuevo_y_devuelto_a_api_no(fichero, i, tmp_path):
    from test_rutas_mercado import _pytest_de

    bien = _pytest_de(tmp_path / "bien", fichero, None)
    assert bien.returncode == 0 and " passed" in bien.stdout, bien.stdout[-1500:]
    mal = _pytest_de(tmp_path / "mal", fichero, PARCHES[fichero][i])
    assert mal.returncode == 1 and " failed" in mal.stdout, mal.stdout[-1500:]


# ----------------------------------------------------------------------------------------------------------- (d)
def _carga(nombre: str):
    spec = importlib.util.spec_from_file_location(f"_plantado_{nombre}", RAIZ / "tests" / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


ABSORCION = "        return await scalp_absorption_read(conn, selected)"
LECTORES = {  # caso: (prueba, funcion, fichero de app/rutas/ donde se planta, lo que se cambia, por que)
    "absorcion": ("test_metrics_endpoint", "test_absorption_has_a_single_definition", "scalp.py", ABSORCION,
                  "        assert 0.02\n" + ABSORCION),
    "ventana_movil": ("test_p1_timeframes_and_spot", "test_la_matriz_distingue_ventana_movil_de_vela_cerrada",
                      "scalp.py", '        ("1d", 86400),\n', '        ("1d", 86400),\n        ("3d", 259200),\n'),
    "basis": ("test_p3_impact_and_alerts", "test_el_basis_no_utilizable_se_avisa", "scalp.py",
              'summary.get("basis_status") in {"STALE", "UNAVAILABLE"}', 'summary.get("basis_status") == "STALE"'),
    "diario": ("test_daily_semantics", "test_api_exposes_provenance_for_the_daily_table", "comun.py",
               '"sources": DAILY_SOURCES', '"sources": {}'),
}


@pytest.mark.parametrize("caso", sorted(LECTORES))
def test_cada_lector_ampliado_caza_su_marca_plantada_en_app_rutas(caso, tmp_path, monkeypatch):
    nombre, funcion, fichero, viejo, nuevo = LECTORES[caso]
    arbol = _arbol(tmp_path)
    modulo = _carga(nombre)
    monkeypatch.setattr(modulo, "ROOT", arbol)
    getattr(modulo, funcion)()  # el arbol copiado, limpio: verde
    _planta(arbol / "app" / "rutas" / fichero, viejo, nuevo)
    with pytest.raises(AssertionError):
        getattr(modulo, funcion)()


def test_el_cuerpo_de_daily_data_se_lee_en_app_rutas_comun(tmp_path, monkeypatch):
    modulo = _carga("test_pr24_daily_historical_integrity")
    arbol = _arbol(tmp_path)
    monkeypatch.setattr(modulo.comun, "__file__", str(arbol / "app" / "rutas" / "comun.py"))
    modulo.test_daily_zero_classification_precedes_price_missing_and_direction()
    _planta(arbol / "app" / "rutas" / "comun.py", "WHEN s.cvd_spot_usd IS NULL OR s.cvd_fut_usd IS NULL THEN 'sin_dato'",
            "WHEN s.cvd_spot_usd IS NULL THEN 'sin_dato'")
    with pytest.raises(AssertionError):
        modulo.test_daily_zero_classification_precedes_price_missing_and_direction()


def _k96(arbol: Path) -> subprocess.CompletedProcess:
    entorno = {**os.environ, "K96_REPO": str(arbol), "K96_HARNESS": str(RAIZ / "harness"), "VENV_PY": sys.executable}
    return subprocess.run(["bash", str(RAIZ / "harness" / "checks" / "K96-la-auditoria-no-inventa.sh")],
                          capture_output=True, text=True, env=entorno, timeout=120)


def test_k96_lee_las_columnas_de_las_senales_en_app_rutas(tmp_path):
    """K96 leia LEDGER_COLUMNS ... VISIBILITY_COLUMNS de app/api.py: sin leer app/rutas/, NO MEDIDO. Una columna que el
    panel lee, renombrada en app/rutas/senales.py: ROJO."""
    r = _k96(RAIZ)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "no pinta ninguno inventado" in r.stdout
    arbol = _arbol(tmp_path)
    _planta(arbol / "app" / "rutas" / "senales.py", "s.spread_bps,", "s.spread_bps_v2,")
    r = _k96(arbol)
    assert r.returncode == 1 and "NO publica" in r.stdout and "spread_bps" in r.stdout, r.stdout + r.stderr


# ----------------------------------------------------------------------------------------------------------- (e)
def test_k20_enumera_las_15_desde_app_rutas(tmp_path):
    from test_k20_rutas_release import PROD_FALSO, enumera, harness_falso, release

    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, RAIZ)
    e = enumera(b, rel)
    assert e.returncode == 0, e.stdout
    assert {f"GET {c}" for c in GRUPOS["26a"]} <= set(e.stdout.splitlines())
    # y salen de app/rutas/: sin scalp.py ni senales.py en el release, K20 no las resuelve (NO MEDIDO)
    (rel / "app" / "rutas" / "scalp.py").unlink()
    (rel / "app" / "rutas" / "senales.py").unlink()
    sin = enumera(b, rel)
    assert sin.returncode == 2 and "NO MEDIDO" in sin.stdout, sin.stdout


# ----------------------------------------------------------------------------------------------------------- (f)
def test_ni_api_ni_app_rutas_pasan_de_2000_lineas():
    tamanos = {str(p.relative_to(RAIZ)): len(p.read_text(encoding="utf-8").splitlines())
               for p in [RAIZ / "app" / "api.py", *(RAIZ / "app" / "rutas").glob("*.py")]}
    assert {"app/rutas/scalp.py", "app/rutas/senales.py"} <= set(tamanos), tamanos
    assert max(tamanos.values()) < 2000, tamanos

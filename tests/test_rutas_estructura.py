"""LAS RUTAS DE ESTRUCTURA Y NIVELES A app/rutas/estructura.py (fase 2, PR 26b1 · T16c), SIN CAMBIAR NINGUNA RESPUESTA.

Las 20 del grupo 26b1 de la particion (tests/test_rutas_senales.py, GRUPOS) y lo que solo usan ellas
(DELTA_PROFILE_INTERVALS, _session_window, sella_respuesta) salen de app/api.py a un APIRouter que api.py monta con
include_router. Aqui se fija:
  (a) las 20 se sirven desde app.rutas.estructura; las demas, donde estaban; el contrato, el de la base;
  (b) el comparador de PR 24, LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico y
      tests/compara_rutas_26b1.json: rc 0, 0 diferencias, 0 sin juicio; y una diferencia plantada en una ruta
      movida sale (rc 1);
  (c) cada parche que se movio muerde en app.rutas.estructura, y devuelto a app.api no;
  (d) cada lector que solo miraba app/api.py y ahora cubre app/rutas/ caza su marca plantada en estructura.py;
  (e) K20 enumera las 20 desde app/rutas/;
  (f) ni app/api.py ni app/rutas/estructura.py pasan de 2000 lineas.
"""

from __future__ import annotations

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
from test_rutas_senales import GRUPOS  # noqa: E402

ESTRUCTURA = GRUPOS["26b1"]


# ----------------------------------------------------------------------------------------------------------- (a)
def test_las_20_viven_en_app_rutas_estructura_y_las_demas_donde_estaban():
    from test_rutas_mercado import _modulo_esperado, _montadas

    vistas = _montadas()
    assert {c: vistas[f"GET {c}"] for c in ESTRUCTURA} == dict.fromkeys(ESTRUCTURA, "app.rutas.estructura")
    mal = {k: m for k, m in vistas.items() if m != _modulo_esperado(k)}
    assert not mal, mal
    fuente = (RAIZ / "app" / "api.py").read_text(encoding="utf-8")
    assert not [c for c in ESTRUCTURA if re.search(rf'@app\.\w+\("{re.escape(c)}"', fuente)]
    # sin reexportar: app.api no tiene ninguno de los nombres movidos
    import app.api as api

    assert not [n for n in ("DELTA_PROFILE_INTERVALS", "_session_window", "sella_respuesta", "verdicts", "daily",
                            "hypothesis", "setup", "structure", "trading_profile") if hasattr(api, n)]


def test_el_contrato_es_el_de_la_base():
    base = os.environ.get("RUTAS_BASE")
    if not base:
        pytest.skip("hace falta RUTAS_BASE (arbol de la base)")
    nombre = Path("tests", "contrato_rutas.json")
    assert (RAIZ / nombre).read_bytes() == (Path(base) / nombre).read_bytes()


URLS_26B1 = RAIZ / "tests" / "compara_rutas_26b1.json"


def test_las_url_de_estructura_son_las_20_con_sus_valores():
    entradas = json.loads(URLS_26B1.read_text(encoding="utf-8"))
    urls, declarados = cr.urls_de_mas(entradas, {}, "2026-12-14T14:28:00+00:00")
    assert urls == [e if isinstance(e, str) else e["url"] for e in entradas]  # ninguna lleva ventana de VENTANA_TABLA
    assert {u.split("?")[0] for u in urls} == set(ESTRUCTURA)
    assert len(urls) == 188 and len(declarados) == 69
    assert {e for e, _ in declarados.values()} == {400, 404, 422}
    assert {u.split("?")[0] for u, (e, _) in declarados.items() if e == 404} == set(ESTRUCTURA)  # simbolo invalido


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
    assert texto.count(viejo) == 1, (fichero, viejo)
    fichero.write_text(texto.replace(viejo, nuevo), encoding="utf-8")


FILAS_VEREDICTO = '        "rows": filas,\n        "coverage": {"served_window": cobertura},\n'


def test_el_comparador_la_base_contra_este_arbol_y_una_diferencia_plantada(capsys, monkeypatch, tmp_path):
    """LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico, las URL del contrato y
    las de tests/compara_rutas_26b1.json: rc 0, 0 diferencias, 0 sin juicio. Y el control: con /api/verdicts plantado
    en app/rutas/estructura.py (la clave rows renombrada), el comparador da rc 1 y nombra el campo."""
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
    _planta(plantado / "app" / "rutas" / "estructura.py", FILAS_VEREDICTO, FILAS_VEREDICTO.replace('"rows"', '"filas"'))
    origen, nombre = _base("rutas_estructura", lambda c: _carga_muestra(c, Path(muestra)))
    try:
        dsn = _con_base(origen, nombre)
        rc = cr.main([base, str(RAIZ), "--dsn", dsn, "--urls", str(URLS_26B1)])
        salida = capsys.readouterr().out
        rc_plantado = cr.main([base, str(plantado), "--dsn", dsn, "--urls", str(URLS_26B1), "--solo", "^/api/verdicts"])
        salida_plantado = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no estables, .* 0 con diferencias; .*"
                     r"; 69 con su error declarado$", resumen), resumen
    sin = set(re.findall(r"^(?:SIN DATO|ERROR DECLARADO) (\S+):", salida, re.M))
    cuentas: dict[str, list[int]] = {}
    for u in pedidas:
        c = cuentas.setdefault(_modulo_esperado("GET " + u.split("?")[0]), [0, 0])
        c[0] += 1
        c[1] += u not in sin
    sys.stderr.write("".join(f"(b) {m}: {n} pedidas y comparadas, {d} con dato\n"
                             for m, (n, d) in sorted(cuentas.items())) + f"(b) {resumen}\n")
    assert cuentas["app.rutas.estructura"][1] > 0, cuentas
    # el control: la diferencia plantada sale y nombra el campo
    sys.stderr.write("(b) plantado: " + salida_plantado.splitlines()[-1] + "\n")
    assert rc_plantado == 1, salida_plantado
    difs = re.search(r"^ARBOL \S+: (\d+) URL con diferencias$", salida_plantado, re.M)
    assert difs and int(difs[1]) > 0, salida_plantado
    assert "cuerpo.filas" in salida_plantado


# ----------------------------------------------------------------------------------------------------------- (c)
_LLAMADA = "    _patch_api_bundle(monkeypatch, cutoff, seen, {})\n    result = await rutas_estructura.{}("
PARCHES = {  # caso: (fichero de pruebas, (el parche en el modulo nuevo, el mismo parche devuelto a app.api))
    "profile": ("test_pr22_cvd_semantics.py", (_LLAMADA.format("rutas_estructura", "trading_profile"),
                                               _LLAMADA.format("api", "trading_profile"))),
    "hypothesis": ("test_pr22_cvd_semantics.py", (_LLAMADA.format("rutas_estructura", "hypothesis"),
                                                  _LLAMADA.format("api", "hypothesis"))),
}


@pytest.mark.parametrize("caso", sorted(PARCHES))
def test_cada_parche_muerde_en_su_modulo_nuevo_y_devuelto_a_api_no(caso, tmp_path):
    from test_rutas_mercado import _pytest_de

    fichero, cambio = PARCHES[caso]
    bien = _pytest_de(tmp_path / "bien", fichero, None)
    assert bien.returncode == 0 and " passed" in bien.stdout, bien.stdout[-1500:]
    mal = _pytest_de(tmp_path / "mal", fichero, cambio)
    assert mal.returncode == 1 and " failed" in mal.stdout, mal.stdout[-1500:]


# ----------------------------------------------------------------------------------------------------------- (d)
def _carga(nombre: str):
    spec = importlib.util.spec_from_file_location(f"_plantado_{nombre}", RAIZ / "tests" / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


LECTORES = {  # caso: (prueba, funcion, lo que se cambia en app/rutas/estructura.py)
    "retorno_7s": ("test_pr21_point_in_time", "test_pr21_forward_return_uses_observation_reference_price",
                   "d7.return_pct AS fwd_return_7s_pct", "NULL AS fwd_return_7s_pct"),
    "procedencia": ("test_pr21_point_in_time", "test_pr21_verdict_api_exposes_snapshot_provenance",
                    "v.session_coverage_version,v.regime_logic_version,", "v.regime_logic_version,"),
    "fechas_a_medias": ("test_range_validate", "test_endpoint_accepts_dates_or_a_rolling_window_but_not_half_a_pair",
                        '"start_date and end_date must come together"', '"faltan fechas"'),
}


@pytest.mark.parametrize("caso", sorted(LECTORES))
def test_cada_lector_ampliado_caza_su_marca_plantada_en_estructura(caso, tmp_path, monkeypatch):
    nombre, funcion, viejo, nuevo = LECTORES[caso]
    arbol = _arbol(tmp_path)
    modulo = _carga(nombre)
    monkeypatch.setattr(modulo, "ROOT", arbol)
    getattr(modulo, funcion)()  # el arbol copiado, limpio: verde
    _planta(arbol / "app" / "rutas" / "estructura.py", viejo, nuevo)
    with pytest.raises(AssertionError):
        getattr(modulo, funcion)()


def _k02(arbol: Path) -> subprocess.CompletedProcess:
    entorno = {**os.environ, "REPO": str(arbol), "VENV_PY": sys.executable}
    return subprocess.run(["bash", str(RAIZ / "harness" / "checks" / "K02-cobertura-hueco.sh")],
                          capture_output=True, text=True, env=entorno, timeout=300)


def test_el_g3_de_k15_gate_control_planta_en_estructura_y_k02_da_rojo(tmp_path):
    """G3 de K15-gate-control quita el data_gaps de la primera ruta de serie que lo monta a mano (/api/daily). Leia solo
    app/api.py: sin /api/daily alli no plantaba nada y G3 no media. Su plantado, sacado del propio control, cae en
    app/rutas/estructura.py, deja app/api.py como estaba, y K02 lo da ROJO."""
    texto = (RAIZ / "harness" / "checks" / "K15-gate-control.bash").read_text(encoding="utf-8")
    g3 = re.search(r'ROTO2=.*?python3 - "\$ROTO2" <<\'PY\'\n(.*?)\nPY\n', texto, re.S)
    assert g3, "no encuentro el plantado de G3 en K15-gate-control.bash"
    arbol = _arbol(tmp_path)
    assert _k02(arbol).returncode == 0
    api_antes = (arbol / "app" / "api.py").read_bytes()
    r = subprocess.run([sys.executable, "-", str(arbol)], input=g3[1], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert (arbol / "app" / "api.py").read_bytes() == api_antes
    assert 'result["zzz_sin_gaps"] = {' in (arbol / "app" / "rutas" / "estructura.py").read_text(encoding="utf-8")
    roto = _k02(arbol)
    assert roto.returncode == 1, roto.stdout + roto.stderr


# ----------------------------------------------------------------------------------------------------------- (e)
def test_k20_enumera_las_20_desde_app_rutas(tmp_path):
    from test_k20_rutas_release import PROD_FALSO, enumera, harness_falso, release

    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, RAIZ)
    e = enumera(b, rel)
    assert e.returncode == 0, e.stdout
    assert {f"GET {c}" for c in ESTRUCTURA} <= set(e.stdout.splitlines())
    # y salen de app/rutas/: sin estructura.py en el release, K20 no las resuelve (NO MEDIDO)
    (rel / "app" / "rutas" / "estructura.py").unlink()
    sin = enumera(b, rel)
    assert sin.returncode == 2 and "NO MEDIDO" in sin.stdout, sin.stdout


# ----------------------------------------------------------------------------------------------------------- (f)
def test_ni_api_ni_estructura_pasan_de_2000_lineas():
    tamanos = {str(p.relative_to(RAIZ)): len(p.read_text(encoding="utf-8").splitlines())
               for p in (RAIZ / "app" / "api.py", RAIZ / "app" / "rutas" / "estructura.py")}
    assert max(tamanos.values()) < 2000, tamanos

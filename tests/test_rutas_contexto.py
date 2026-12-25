"""LAS RUTAS DE CONTEXTO, DERIVADOS Y FLUJO A app/rutas/contexto.py (fase 2, PR 26b2 · T16c), SIN CAMBIAR NI UNA RESPUESTA.

Las 20 GET del grupo 26b2 de la particion (tests/test_rutas_senales.py, GRUPOS) y lo que solo usan ellas (la tasa base
de la senal: signal_base_rate y sus siete constantes) salen de app/api.py, que las monta con include_router. Ningun
ayudante que usen lo comparte lo que se queda en api.py: app/rutas/comun.py no cambia. Aqui se fija:
  (a) las 20 se sirven desde app.rutas.contexto; las demas, donde estaban; el contrato, el de la base;
  (b) el comparador de PR 24, LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico y
      tests/compara_rutas_26b2.json: rc 0, 0 diferencias, 0 sin juicio; y una diferencia plantada en
      app/rutas/contexto.py sale (rc 1);
  (c) cada parche que se movio muerde en app.rutas.contexto, y devuelto a app.api no;
  (d) cada lector de estas rutas que solo miraba app/api.py caza su marca plantada en app/rutas/contexto.py;
  (e) K20 enumera las 20 desde app/rutas/;
  (f) ni app/api.py ni app/rutas/contexto.py pasan de 2000 lineas.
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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402
from test_rutas_senales import GRUPOS, censo  # noqa: E402

from app.signal_replay import SCALP_SIGNAL_LOGIC_VERSION  # noqa: E402

CONTEXTO = GRUPOS["26b2"]
URLS_26B2 = RAIZ / "tests" / "compara_rutas_26b2.json"
EXCLUSIVOS = ("BASE_RATE_ALCANCE_SQL", "BASE_RATE_DIAS", "BASE_RATE_HORIZONTE_MIN", "BASE_RATE_SQL", "BASE_RATE_TTL_S",
              "SUPERVIVENCIA_SQL", "_BASE_RATE_CACHE", "signal_base_rate")


# ----------------------------------------------------------------------------------------------------------- (a)
def test_las_20_viven_en_app_rutas_contexto_y_las_demas_donde_estaban():
    from test_rutas_mercado import _modulo_esperado, _montadas

    vistas = _montadas()
    assert {c: vistas[f"GET {c}"] for c in CONTEXTO} == dict.fromkeys(CONTEXTO, "app.rutas.contexto")
    mal = {k: m for k, m in vistas.items() if m != _modulo_esperado(k)}
    assert not mal, mal
    fuente = (RAIZ / "app" / "api.py").read_text(encoding="utf-8")
    assert not [c for c in CONTEXTO if f'@app.get("{c}")' in fuente]
    # sus ayudantes exclusivos se fueron con ellas, y no queda en api.py ninguno que solo usaran ellas
    tabla, _, _ = censo(fuente)
    assert not {n for n, g in tabla.items() if "26b2" in g}, tabla
    assert not [n for n in EXCLUSIVOS if re.search(rf"^{n}\b|^(async )?def {n}\(", fuente, re.M)]
    import app.rutas.contexto as contexto

    assert all(hasattr(contexto, n) for n in EXCLUSIVOS)


# El contrato igual al de la base: tests/test_lote5.py::test_a_el_contrato_es_el_de_la_base (lote 5: la base,
# origin/impl/f2-lote-4, no trae tests/contrato_rutas.json; se calcula de su arbol con tools/contrato_rutas.py --arbol).


def test_las_url_de_26b2_son_las_20_con_sus_valores():
    entradas = json.loads(URLS_26B2.read_text(encoding="utf-8"))
    urls, declarados = cr.urls_de_mas(entradas, {}, "2026-12-14T14:28:00+00:00")
    assert urls == [e if isinstance(e, str) else e["url"] for e in entradas]  # ninguna lleva ventana de VENTANA_TABLA
    assert {u.split("?")[0] for u in urls} == set(CONTEXTO)
    assert len(urls) == 116 and len(declarados) == 33
    assert {e for e, _ in declarados.values()} == {404, 422}
    # cada una con su simbolo fuera del catalogo (404), salvo carry/matriz, que no lleva simbolo, y flujo/neto (activo)
    assert {u.split("?")[0] for u, (e, _) in declarados.items() if e == 404} == set(CONTEXTO) - {
        "/api/carry/matriz", "/api/flujo/neto"}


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


UMBRAL = '"fallback_min_ratio": ABSORPTION_MIN_RATIO,'


def test_el_comparador_la_base_contra_este_arbol_y_una_diferencia_plantada(capsys, monkeypatch, tmp_path):
    """LA BASE (RUTAS_BASE) contra este arbol, con la muestra (MUESTRA_MERCADO), el sintetico, las URL del contrato y
    las de tests/compara_rutas_26b2.json: rc 0, 0 diferencias, 0 sin juicio. Y el control: con /api/baselines
    plantada en app/rutas/contexto.py (fallback_min_ratio + 1), el comparador da rc 1 y nombra el campo."""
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
    _planta(plantado / "app" / "rutas" / "contexto.py", UMBRAL, UMBRAL.replace("RATIO,", "RATIO + 1,"))
    origen, nombre = _base("rutas_contexto", lambda c: _carga_muestra(c, Path(muestra)))
    try:
        dsn = _con_base(origen, nombre)
        rc = cr.main([base, str(RAIZ), "--dsn", dsn, "--urls", str(URLS_26B2)])
        salida = capsys.readouterr().out
        rc_plantado = cr.main([base, str(plantado), "--dsn", dsn, "--urls", str(URLS_26B2), "--solo", "^/api/baselines"])
        salida_plantado = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    assert rc == 0, salida
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no estables, .* 0 con diferencias; .*"
                     r"; 33 con su error declarado$", resumen), resumen
    sin = set(re.findall(r"^(?:SIN DATO|ERROR DECLARADO) (\S+):", salida, re.M))
    cuentas: dict[str, list[int]] = {}
    for u in pedidas:
        c = cuentas.setdefault(_modulo_esperado("GET " + u.split("?")[0]), [0, 0])
        c[0] += 1
        c[1] += u not in sin
    sys.stderr.write("".join(f"(b) {m}: {n} pedidas y comparadas, {d} con dato\n"
                             for m, (n, d) in sorted(cuentas.items())) + f"(b) {resumen}\n")
    assert cuentas["app.rutas.contexto"][1] > 0, cuentas
    # el control: la diferencia plantada sale y nombra el campo
    sys.stderr.write("(b) plantado: " + salida_plantado.splitlines()[-1] + "\n")
    assert rc_plantado == 1, salida_plantado
    difs = re.search(r"^ARBOL \S+: (\d+) URL con diferencias$", salida_plantado, re.M)
    assert difs and int(difs[1]) > 0, salida_plantado
    assert "fallback_min_ratio" in salida_plantado


# ----------------------------------------------------------------------------------------------------------- (c)
PARCHES = [  # (fichero de pruebas, el parche en el modulo nuevo, el mismo parche devuelto a app.api)
    ("test_pr22_cvd_semantics.py", "_patch_api_bundle(monkeypatch, cutoff, seen, rutas_contexto)",
     "_patch_api_bundle(monkeypatch, cutoff, seen, api)"),
    ("test_pr22_cvd_semantics.py", 'monkeypatch.setattr(rutas_contexto, "data_quality", fake_quality)',
     'monkeypatch.setattr(api, "data_quality", fake_quality)'),
]


@pytest.mark.parametrize("i", range(len(PARCHES)))
def test_cada_parche_muerde_en_su_modulo_nuevo_y_devuelto_a_api_no(i, tmp_path):
    from test_rutas_mercado import _pytest_de

    fichero, nuevo, viejo = PARCHES[i]
    bien = _pytest_de(tmp_path / "bien", fichero, None)
    assert bien.returncode == 0 and " passed" in bien.stdout, bien.stdout[-1500:]
    mal = _pytest_de(tmp_path / "mal", fichero, (nuevo, viejo))
    assert mal.returncode == 1 and " failed" in mal.stdout, mal.stdout[-1500:]


# ----------------------------------------------------------------------------------------------------------- (d)
def _sonda(arbol: Path, nombre: str):
    """La prueba `nombre` copiada a <arbol>/sonda/: su Path(__file__).parents[1] es el arbol plantado."""
    (arbol / "sonda").mkdir()
    shutil.copy(RAIZ / "tests" / f"{nombre}.py", arbol / "sonda" / f"{nombre}.py")
    spec = importlib.util.spec_from_file_location(f"_sonda_{nombre}", arbol / "sonda" / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_ai_context_lee_data_confidence_en_app_rutas(tmp_path):
    """test_ai_context buscaba `await data_confidence_row(conn, selected)` (/api/data-confidence) solo en app/api.py."""
    arbol = _arbol(tmp_path)
    modulo = _sonda(arbol, "test_ai_context")
    modulo.test_spot_venue_confidence_uses_fresh_rows_for_the_selected_symbol()
    _planta(arbol / "app" / "rutas" / "contexto.py", "await data_confidence_row(conn, selected)",
            "await data_confidence_row(conn, selected, None)")
    with pytest.raises(AssertionError):
        modulo.test_spot_venue_confidence_uses_fresh_rows_for_the_selected_symbol()


def test_desk_snapshot_lee_desk_state_en_app_rutas(tmp_path, monkeypatch):
    """test_v150_desk_snapshot contaba las llamadas de desk_state en la fuente de app.api: ahora en app.rutas.contexto.
    Con una segunda `await data_quality(` plantada en app/rutas/contexto.py: ROJO."""
    import test_v150_desk_snapshot as v150

    v150.test_los_componentes_compartidos_se_calculan_una_sola_vez()
    arbol = _arbol(tmp_path)
    fichero = arbol / "app" / "rutas" / "contexto.py"
    calidad = "        quality = await data_quality(conn, selected)\n"
    _planta(fichero, calidad, calidad * 2)
    spec = importlib.util.spec_from_file_location("_contexto_plantado", fichero)
    plantado = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plantado)
    monkeypatch.setattr(v150, "rutas_contexto", plantado)
    with pytest.raises(AssertionError):
        v150.test_los_componentes_compartidos_se_calculan_una_sola_vez()


# K95 · la tasa base: su brazo A saca BASE_RATE_SQL del arbol y la corre en 140 contra otra escrita a mano. Aqui, con
# un arnes falso (bin/api sin el bloque: SIN_BLOQUE; bin/prodsql = psql contra un esquema propio de la base de prueba
# con 150 bloques de una hora sembrados), el check corre de verdad.
K95 = RAIZ / "harness" / "checks" / "K95-la-tasa-base-que-se-pinta.sh"
ESQUEMA_K95 = "k95_falso"
SIEMBRA_K95 = f"""
DROP SCHEMA IF EXISTS {ESQUEMA_K95} CASCADE;
CREATE SCHEMA {ESQUEMA_K95};
CREATE TABLE {ESQUEMA_K95}.signal_observation (observation_id bigint PRIMARY KEY, symbol text, is_periodic boolean,
  direction text, actionable boolean, reference_price float8, observed_at timestamptz,
  logic_version text DEFAULT '{SCALP_SIGNAL_LOGIC_VERSION}');  -- SEN1-N12: K95 mide solo la regla en vigor
CREATE TABLE {ESQUEMA_K95}.signal_outcome (observation_id bigint, status text, horizon_minutes int, end_price float8,
  directional_return_pct float8, market_return_pct float8, window_start timestamptz, finalized_at timestamptz,
  outcome_version smallint, entry_reference_price float8, final_reason text,
  outcome_id bigint GENERATED ALWAYS AS IDENTITY, window_end timestamptz, due_at timestamptz, max_high float8,
  min_low float8, up_excursion_pct float8, down_excursion_pct float8, mfe_pct float8, mae_pct float8);
CREATE TABLE {ESQUEMA_K95}.signal_execution_snapshot (observation_id bigint, exchange text, status text, reason text,
  mid_px float8);
INSERT INTO {ESQUEMA_K95}.signal_observation
SELECT h * 4 + k, 'BTCUSDT_PERP.A', true, (ARRAY['long','short','neutral','neutral'])[k + 1], k < 2,
       50000 + 40 * sin(h) + 7 * k * cos(h * 3), date_trunc('hour', now()) - make_interval(hours => h) + interval '10 min'
FROM generate_series(2, 151) h, generate_series(0, 3) k;
-- L56-R: el punto medio de Binance queda a unos bp del ultimo cruce. Las 40 horas mas nuevas estan guardadas con la
-- version 2 (parten del punto medio) y el resto con la 1 (parten del ultimo cruce). A una neutral de cada cinco horas
-- le falta el libro: las dos versiones la dejan no evaluable.
INSERT INTO {ESQUEMA_K95}.signal_execution_snapshot
SELECT o.observation_id, v.exchange, CASE WHEN v.exchange = 'binance' AND o.observation_id % 20 = 3 THEN 'unavailable'
       ELSE 'valid' END, CASE WHEN v.exchange = 'binance' AND o.observation_id % 20 = 3 THEN 'book_missing' END,
       CASE WHEN v.exchange = 'bybit' THEN o.reference_price * 1.01
            WHEN o.observation_id % 20 <> 3 THEN o.reference_price
              * (1 + CASE o.direction WHEN 'long' THEN 0.0003 WHEN 'short' THEN -0.0002 ELSE 0 END) END
FROM {ESQUEMA_K95}.signal_observation o, (VALUES ('binance'), ('bybit')) v(exchange);
INSERT INTO {ESQUEMA_K95}.signal_outcome (observation_id, status, horizon_minutes, end_price, directional_return_pct,
  market_return_pct, window_start, finalized_at, outcome_version, entry_reference_price, final_reason)
SELECT o.observation_id, CASE WHEN x.parte IS NULL THEN 'not_evaluable' ELSE 'evaluated' END, 60,
       CASE WHEN x.parte IS NOT NULL THEN x.fin END,
       CASE o.direction WHEN 'long' THEN 1 WHEN 'short' THEN -1 END * 100 * (x.fin - x.parte) / x.parte,
       100 * (x.fin - x.parte) / x.parte, o.observed_at, o.observed_at + interval '61 min', x.version, x.parte,
       CASE WHEN x.parte IS NULL THEN 'own_market_book_unavailable:book_missing' END
FROM {ESQUEMA_K95}.signal_observation o
JOIN {ESQUEMA_K95}.signal_execution_snapshot b ON b.observation_id = o.observation_id AND b.exchange = 'binance',
     LATERAL (SELECT CASE WHEN o.observation_id / 4 <= 41 THEN 2 ELSE 1 END AS version,
                     CASE WHEN o.observation_id / 4 <= 41 THEN b.mid_px ELSE o.reference_price END AS parte,
                     o.reference_price * (1 + 0.001 * sin(o.observation_id)) AS fin) x;
"""


def _k95_falso(tmp_path: Path, dsn: str, check: Path = K95) -> Path:
    b = tmp_path / "arnes"
    (b / "bin").mkdir(parents=True)
    (b / "env").write_text("", encoding="utf-8")
    (b / "bin" / "api").write_text("#!/bin/sh\necho '{}'\n", encoding="utf-8")
    (b / "bin" / "prodsql").write_text(
        f"#!/bin/sh\nPGOPTIONS='-c search_path={ESQUEMA_K95},public -c timezone=UTC' "
        f"exec psql -X -d '{dsn}' -A -F'|' -t -q -v ON_ERROR_STOP=1 -c \"$*\"\n", encoding="utf-8")
    for f in (b / "bin").iterdir():
        f.chmod(0o755)
    copia = tmp_path / check.name
    texto = check.read_text(encoding="utf-8")
    assert texto.count("B=/srv/coinanalyze/harness;") == 1
    copia.write_text(texto.replace("B=/srv/coinanalyze/harness;", f"B={b};"), encoding="utf-8")
    return copia


def _psql(dsn: str, sql: str) -> None:
    subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", dsn, "-c", sql], check=True,
                   capture_output=True, text=True, timeout=120)


def _corre(check: Path, arbol: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(check)], capture_output=True, text=True, timeout=300,
                          env={**os.environ, "K95_REPO": str(arbol), "VENV_PY": sys.executable})


# SEN1-N12: la lectura nombra tambien la regla; sin ella, 140 corre el codigo anterior.
CON_REGLA = f"frase · regla {SCALP_SIGNAL_LOGIC_VERSION} desde el 2026-12-25 10:00 UTC · resultado version 2, desde"
ENTRADA = ("(CASE WHEN p.direction='long' THEN 1 ELSE -1 END)\n"
           "             * 100.0*(p.reference_price - m.pm)/m.pm")


def test_k95_lee_la_tasa_base_en_app_rutas_contexto(tmp_path):
    """K95 sacaba BASE_RATE_SQL de app/api.py: sin leer app/rutas/, NO MEDIDO. Con el coste de entrada mal firmado
    en app/rutas/contexto.py (el P1 de K95-control): ROJO, y nombra el campo."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn or not shutil.which("psql"):
        pytest.skip("hace falta TEST_DATABASE_URL y psql")
    _psql(dsn, SIEMBRA_K95)
    try:
        check = _k95_falso(tmp_path, dsn)
        sano = _corre(check, RAIZ)
        (tmp_path / "plantado").mkdir()
        arbol = _arbol(tmp_path / "plantado")
        _planta(arbol / "app" / "rutas" / "contexto.py", ENTRADA, ENTRADA.replace("ELSE -1 END", "ELSE 1 END"))
        roto = _corre(check, arbol)
        # L56-R: el payload vivo. Si no dice la version del arbol, 140 corre el codigo anterior y no se compara; si la
        # dice, sus cifras tienen que ser las de la consulta.
        cifras = dict(re.findall(r"(bruta|neta|entrada) (-?[\d.]+)", sano.stdout))

        def con_payload(lectura: str, bruta: str) -> subprocess.CompletedProcess:
            hoy = datetime.now(UTC)
            bloque = {"available": True, "ventana_pedida_desde": (hoy - timedelta(days=30)).isoformat(),
                      "ventana_pedida_hasta": hoy.isoformat(), "as_of": hoy.isoformat(), "horizonte_min": 60,
                      "ventaja_bruta_pct": bruta, "ventaja_neta_pct": cifras["neta"], "coste_entrada_pct": cifras["entrada"],
                      "n_efectiva": 150, "observaciones": 300, "lectura": lectura}
            (tmp_path / "arnes" / "bin" / "api").write_text(
                f"#!/bin/sh\ncat <<'FIN'\n{json.dumps({'signal_base_rate': bloque})}\nFIN\n", encoding="utf-8")
            return _corre(check, RAIZ)

        anterior = con_payload("frase", "9.9999")
        vivo = con_payload(CON_REGLA, cifras["bruta"])
        falso = con_payload(CON_REGLA, "9.9999")
        # L56-R: el arbol parte otra vez del precio de la version 1 pero sigue diciendo «version 2»
        (tmp_path / "parte").mkdir()
        otro = _arbol(tmp_path / "parte")
        partida = "WHEN sto.status='evaluated' AND falta.motivo IS NULL THEN "
        _planta(otro / "app" / "signal_outcomes.py", partida + "libro.mid_px", partida + "sto.entry_reference_price")
        parte = _corre(check, otro)
        _planta(otro / "app" / "rutas" / "contexto.py", "BASE_RATE_OUTCOME_VERSION = 2", "BASE_RATE_OUTCOME_VERSION = 9")
        rara = _corre(check, otro)
        base = os.environ.get("RUTAS_BASE")
        viejo = _corre(_k95_falso(tmp_path / "base", dsn, Path(base) / K95.relative_to(RAIZ)), RAIZ) if base else None
    finally:
        _psql(dsn, f"DROP SCHEMA IF EXISTS {ESQUEMA_K95} CASCADE")
    assert sano.returncode == 0 and "coinciden sobre 150 bloques y 300 observaciones" in sano.stdout, sano.stdout
    # 600 filas de las que 30 no tienen libro; de las 570 que quedan, 152 guardadas con la 2 (8 de las 160 van sin libro)
    assert "resultado version 2: 570 filas, 152 guardadas con ella y 418 calculadas sobre filas de la 1; 30 sin libro" \
        in sano.stdout, sano.stdout
    assert roto.returncode == 1 and "NO coincide" in roto.stdout and "coste_entrada" in roto.stdout, roto.stdout
    assert anterior.returncode == 0 and "declara version 'ninguna' y no la 2: falta DESPLEGAR" in anterior.stdout, anterior.stdout
    assert vivo.returncode == 0 and "por los DOS caminos" in vivo.stdout, vivo.stdout
    assert falso.returncode == 1 and "payload_bruta(9.9999!=" in falso.stdout, falso.stdout
    assert parte.returncode == 1 and "ventaja_bruta" in parte.stdout, parte.stdout
    assert rara.returncode == 2 and "no existe la version 9 del resultado" in rara.stdout, rara.stdout
    if viejo is not None:  # el K95 de la base, sobre este arbol: ciego
        assert viejo.returncode == 2 and "no define BASE_RATE_SQL" in viejo.stdout, viejo.stdout


# ----------------------------------------------------------------------------------------------------------- (e)
def test_k20_enumera_las_20_desde_app_rutas(tmp_path):
    from test_k20_rutas_release import PROD_FALSO, enumera, harness_falso, release

    b, rel = harness_falso(tmp_path, PROD_FALSO), release(tmp_path, RAIZ)
    e = enumera(b, rel)
    assert e.returncode == 0, e.stdout
    assert {f"GET {c}" for c in CONTEXTO} <= set(e.stdout.splitlines())
    # y salen de app/rutas/: sin contexto.py en el release, K20 no las resuelve (NO MEDIDO)
    (rel / "app" / "rutas" / "contexto.py").unlink()
    sin = enumera(b, rel)
    assert sin.returncode == 2 and "NO MEDIDO" in sin.stdout, sin.stdout


# ----------------------------------------------------------------------------------------------------------- (f)
def test_ni_api_ni_contexto_pasan_de_2000_lineas():
    tamanos = {str(p.relative_to(RAIZ)): len(p.read_text(encoding="utf-8").splitlines())
               for p in [RAIZ / "app" / "api.py", *(RAIZ / "app" / "rutas").glob("*.py")]}
    assert "app/rutas/contexto.py" in tamanos, tamanos
    assert max(tamanos.values()) < 2000, tamanos

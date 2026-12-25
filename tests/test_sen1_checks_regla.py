"""SEN1-N12 · K90 y K95 recuentan solo la regla de la señal en vigor, la misma que publica la ruta.

Tras una vuelta atras y otra instalacion, la ventana publicada lleva filas de la otra regla EN MEDIO: por fecha no se separan. El
juez es la misma cuenta con esas filas borradas. Y TAB1-N18: con mediana de volumen, lo que falta es el volumen de ahora."""
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest
import test_rutas_contexto as trc

from app.setups import build_setup_context, evaluate_setup
from app.signal_replay import SCALP_SIGNAL_LOGIC_VERSION as VIGENTE

K90 = trc.RAIZ / "harness" / "checks" / "K90-la-senal-no-dura-su-rotulo.sh"
OTRA = "scalp-summary-v2"
FILTRO_K90, FILTRO_K95 = " AND logic_version = '$REGLA'", " AND s.logic_version='$REGLA'"


@pytest.fixture
def dsn():
    d = os.environ.get("TEST_DATABASE_URL")
    if not d or not shutil.which("psql"):
        pytest.skip("hace falta TEST_DATABASE_URL y psql")
    yield d
    trc._psql(d, f"DROP SCHEMA IF EXISTS {trc.ESQUEMA_K95} CASCADE")


def _sin_filtro(check, filtro, veces, tmp_path):
    texto = check.read_text(encoding="utf-8")
    assert texto.count(filtro) == veces
    ciego = tmp_path / f"ciego-{check.name}"
    ciego.write_text(texto.replace(filtro, ""), encoding="utf-8")
    return ciego


def _api(arnes, cuerpo):
    (arnes / "bin" / "api").write_text(f"#!/bin/sh\ncat <<'FIN'\n{json.dumps(cuerpo)}\nFIN\n", encoding="utf-8")


def test_k95_con_las_reglas_intercaladas(tmp_path, dsn):
    trc._psql(dsn, trc.SIEMBRA_K95)
    e = trc.ESQUEMA_K95
    # las horas 60 a 90 son de la otra regla, y su ventaja es otra: entre dos tramos de la vigente
    trc._psql(dsn, f"UPDATE {e}.signal_observation SET logic_version='{OTRA}' WHERE observation_id / 4 BETWEEN 60 AND 90;"
                   f"UPDATE {e}.signal_outcome SET end_price = end_price * 1.02 "
                   "WHERE observation_id / 4 BETWEEN 60 AND 90 AND observation_id % 4 = 0")
    check = trc._k95_falso(tmp_path, dsn)
    ciego = trc._k95_falso(tmp_path / "c", dsn, _sin_filtro(trc.K95, FILTRO_K95, 3, tmp_path))
    mezclado = trc._corre(check, trc.RAIZ)
    sin_filtro = trc._corre(ciego, trc.RAIZ)
    cifras = dict(trc.re.findall(r"(bruta|neta|entrada) (-?[\d.]+)", mezclado.stdout))
    hoy = datetime.now(UTC)
    bloque = {"available": True, "ventana_pedida_desde": (hoy - timedelta(days=30)).isoformat(),
              "ventana_pedida_hasta": hoy.isoformat(), "as_of": hoy.isoformat(), "horizonte_min": 60,
              "ventaja_bruta_pct": cifras["bruta"], "ventaja_neta_pct": cifras["neta"], "coste_entrada_pct": cifras["entrada"],
              "n_efectiva": 119, "observaciones": 238}

    def con(**cambios):
        _api(tmp_path / "arnes", {"signal_base_rate": {**bloque, **cambios}})
        return trc._corre(check, trc.RAIZ)

    vivo = con(lectura=f"frase · regla {VIGENTE} desde el 2026-12-25 10:00 UTC · resultado version 2, desde")
    otra = con(lectura=f"frase · regla {OTRA} desde el 2026-12-25 10:00 UTC · resultado version 2, desde", ventaja_bruta_pct="9.9")
    pocos = con(available=False, motivo="pocos casos: 7 bloques")
    _api(tmp_path / "arnes", {})
    trc._psql(dsn, f"DELETE FROM {e}.signal_outcome WHERE observation_id / 4 BETWEEN 60 AND 90")
    juez = trc._corre(check, trc.RAIZ)
    assert mezclado.returncode == 0 and "coinciden sobre 119 bloques y 238 observaciones" in mezclado.stdout, mezclado.stdout
    assert dict(trc.re.findall(r"(bruta|neta|entrada) (-?[\d.]+)", juez.stdout)) == cifras and len(cifras) == 3, juez.stdout
    assert sin_filtro.returncode == 1 and "NO coincide" in sin_filtro.stdout, sin_filtro.stdout
    assert vivo.returncode == 0 and "por los DOS caminos" in vivo.stdout, vivo.stdout
    assert otra.returncode == 0 and f"declara la regla '{OTRA}' y no {VIGENTE}: falta DESPLEGAR" in otra.stdout, otra.stdout
    assert pocos.returncode == 2 and "pocos casos: 7 bloques" in pocos.stdout, pocos.stdout


def test_k90_con_las_reglas_intercaladas(tmp_path, dsn):
    """La vigente dura 2 minutos y la otra 8. Diez dias, y los tres de en medio son de la otra."""
    e = trc.ESQUEMA_K95
    trc._psql(dsn, f"""DROP SCHEMA IF EXISTS {e} CASCADE; CREATE SCHEMA {e};
        CREATE TABLE {e}.signal_observation AS
        SELECT 'BTCUSDT_PERP.A'::text AS symbol, true AS is_periodic, date_trunc('minute', now()) - make_interval(mins => m) AS observed_minute,
               CASE WHEN m BETWEEN 4320 AND 8639 THEN '{OTRA}' ELSE '{VIGENTE}' END AS logic_version,
               CASE WHEN m BETWEEN 4320 AND 8639 THEN m % 20 < 8 ELSE m % 10 < 2 END AS actionable
        FROM generate_series(1, 14399) m""")
    trc._k95_falso(tmp_path, dsn)  # solo por su arnes: bin/prodsql contra la base de prueba
    arnes, js = tmp_path / "arnes", tmp_path / "panel.js"
    js.write_text("      name: 'Corto plazo', time: shortHorizon, action: shortAction,\n", encoding="utf-8")
    _api(arnes, {"scalp_persistence": {"available": True, "mediana_min": 2, "p90_min": 2, "p90_no_accionable_min": 8, "dias": 10}})

    def corre(check):
        return subprocess.run(["bash", str(check)], capture_output=True, text=True, timeout=120, env={
            **os.environ, "REPO": str(trc.RAIZ), "K90_APPJS": str(js), "K90_API": str(arnes / "bin" / "api"),
            "K90_PRODSQL": str(arnes / "bin" / "prodsql"), "VENV_PY": sys.executable})

    vigente, ciego = corre(K90), corre(_sin_filtro(K90, FILTRO_K90, 1, tmp_path))
    trc._psql(dsn, f"DELETE FROM {e}.signal_observation WHERE logic_version = '{VIGENTE}'")
    ninguna = corre(K90)
    assert vigente.returncode == 0 and "coincide con lo medido" in vigente.stdout, vigente.stdout
    assert ciego.returncode == 1 and "p90" in ciego.stdout, ciego.stdout
    assert ninguna.returncode == 2 and f"de la regla {VIGENTE}" in ninguna.stdout, ninguna.stdout


@pytest.mark.parametrize("volumen,mediana,multiplo,texto", [
    (None, 5e6, None, "sin volumen medido de los ultimos 15 min"),
    (4e6, None, None, "sin baseline de volumen"),
    (None, None, None, "sin baseline de volumen"),
    (5e6, 5e6, 1.0, "1.00x la mediana de 15 m (minimo 1x)"),
])
def test_el_volumen_de_empuje_dice_que_falta(volumen, mediana, multiplo, texto):
    barreras = {"available": True, "current_price": 100.0, "live_pressure": {
        "volume_15m_usd": volumen, "normal_volume_15m_usd": mediana, "volume_multiple_15m": multiplo}}
    ctx = build_setup_context({}, {}, None, barreras, direction="long", setup="ruptura")
    req = next(r for r in evaluate_setup("ruptura", "long", ctx)["requisitos"] if r["requisito"] == "volumen de empuje")
    assert (req["detalle"], req["estado"]) == (texto, "no_evaluable" if multiplo is None else "cumple")

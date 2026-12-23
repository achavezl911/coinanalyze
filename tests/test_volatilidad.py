"""T24-A · las cuentas del pronóstico de volatilidad (app/volatilidad.py), contra m1.py y en sus bordes.

tests/fixtures/volatilidad_m1.json lo hace tests/volatilidad_m1_genera.py importando m1.py tal cual sobre la cinta."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app import volatilidad as v

RAIZ = Path(__file__).resolve().parents[1]
M1 = json.loads((RAIZ / "tests/fixtures/volatilidad_m1.json").read_text(encoding="utf-8"))
ACTIVOS = ("BTC", "ETH", "SOL")
DIA = date(2026, 12, 21)
MICRO = timedelta(microseconds=1)


def _cierres(dia: date = DIA, dias: int = 1) -> dict[datetime, float]:
    """Cierres de `dias` días hasta `dia`, y el último del día anterior."""
    ini = v.medianoche(dia - timedelta(days=dias - 1)) - v.PASO
    return {ini + k * v.PASO: 100 * math.exp(0.001 * math.sin(k * k)) for k in range(288 * dias + 1)}


# ---------------------------------------------------------------------------------------------------------- contra m1.py
@pytest.mark.parametrize("activo", ACTIVOS)
def test_pronostico_y_rivales_como_m1(activo):
    a = M1["activos"][activo]
    primero = date.fromisoformat(a["primer_dia"])
    logs = [v.log_usable(x, 0 if x is None else 288, v.ESTUDIO) for x in a["varianzas"]]
    estado, hechos = a["ewma_previa"], 0
    por_dia = {f[0]: f[1:] for f in a["m1"]}
    for i, log in enumerate(logs):
        dia = str(primero + timedelta(days=i))
        if dia in por_dia:
            f = v.camino(logs[i - 30:i], a["pesos"][dia[:7]], v.ESTUDIO)
            mio = (f[0], v.sigma(f, 3) ** 2, v.sigma(f, 9) ** 2, math.exp(logs[i - 1]), math.exp(estado))
            assert mio == pytest.approx(por_dia[dia], rel=1e-9, abs=0), dia
            assert v.camino(logs[i - 30:i], a["pesos"][dia[:7]], v.CORTOS) == f  # con los 30 enteros, la misma cuenta
            hechos += 1
        estado = v.ewma_log([log], estado)
    assert hechos == len(por_dia) == 469


@pytest.mark.parametrize("activo", ACTIVOS)
def test_varianza_del_dia_como_m1(activo):
    a = M1["activos"][activo]
    ini = datetime.fromisoformat(a["cierres_desde"]).replace(tzinfo=UTC)
    cierres = {ini + k * v.PASO: c for k, c in enumerate(a["cierres"]) if c is not None}
    enteros = 0
    for dia, suya in a["varianza_de_los_cierres"].items():
        mia, n = v.varianza_dia(cierres, date.fromisoformat(dia))
        assert (n == 288) == (suya is not None)
        if suya is not None:
            assert mia == pytest.approx(suya, rel=1e-9, abs=0)
            enteros += 1
    assert enteros == 2 and a["varianza_de_los_cierres"]["2025-08-29"] is None  # el de en medio, corto en la propia cinta


# -------------------------------------------------------------------------------------------------- la varianza del día
def test_el_primer_retorno_va_contra_el_cierre_de_ayer():
    c = _cierres()
    varianza, n = v.varianza_dia(c, DIA)
    ordenados = [c[t] for t in sorted(c)]
    assert n == 288 and varianza == pytest.approx(sum(math.log(b / a) ** 2 for a, b in zip(ordenados, ordenados[1:], strict=False)), rel=1e-12)
    del c[v.medianoche(DIA) - v.PASO]
    assert v.varianza_dia(c, DIA)[1] == 287


def test_una_vela_que_falta_se_lleva_dos_retornos_y_no_se_salta_el_hueco():
    c, t = _cierres(), v.medianoche(DIA) + 100 * v.PASO
    entera = v.varianza_dia(c, DIA)[0]
    dos = math.log(c[t] / c[t - v.PASO]) ** 2 + math.log(c[t + v.PASO] / c[t]) ** 2
    for falta in ("ausente", 0.0, float("nan"), -1.0):
        d = dict(c)
        d.pop(t) if falta == "ausente" else d.__setitem__(t, falta)
        varianza, n = v.varianza_dia(d, DIA)
        assert n == 286 and varianza == pytest.approx(entera - dos, rel=1e-9)
    d = dict(c)
    del d[v.medianoche(DIA) + 287 * v.PASO]  # la última: solo uno, y el otro lo pierde mañana
    assert v.varianza_dia(d, DIA)[1] == 287


def test_sin_velas_no_hay_dia_y_el_precio_parado_no_da_logaritmo():
    assert v.varianza_dia({}, DIA) == (None, 0)
    quieto = dict.fromkeys(_cierres(), 100.0)
    assert v.varianza_dia(quieto, DIA) == (0.0, 288)
    assert v.log_usable(0.0, 288, v.CORTOS) is None


def test_ni_el_orden_ni_lo_que_cae_fuera_del_dia_o_de_la_rejilla_cambian_nada():
    c = _cierres()
    espera = v.varianza_dia(c, DIA)
    revuelto = {t: c[t] for t in sorted(c, key=lambda t: (t.minute, t))}
    revuelto[v.medianoche(DIA) + timedelta(minutes=2, seconds=30)] = 1e9
    revuelto[v.medianoche(DIA) - 2 * v.PASO] = 1e9
    revuelto[v.medianoche(DIA + timedelta(days=1))] = 1e9
    assert v.varianza_dia(revuelto, DIA) == espera


# --------------------------------------------------------------------------------------------------- los días cortos
def test_el_dia_corto_cuenta_desde_276_y_escalado():
    assert v.log_usable(0.001, 276, v.CORTOS) == pytest.approx(math.log(0.001 * 288 / 276))
    assert v.log_usable(0.001, 275, v.CORTOS) is None
    assert v.log_usable(0.001, 288, v.CORTOS) == math.log(0.001)
    assert v.log_usable(0.001, 287, v.ESTUDIO) is None
    assert v.log_usable(None, 0, v.CORTOS) is None


def test_hacen_falta_27_de_30_y_ayer():
    logs = [-7 + 0.1 * math.sin(k) for k in range(30)]
    w = v.coeficientes()["activos"]["BTC"]["w"]
    con = lambda *faltan: [None if k in faltan else x for k, x in enumerate(logs)]  # noqa: E731
    assert v.camino(con(0, 25, 28), w, v.CORTOS) is not None
    assert v.camino(con(0, 5, 25, 28), w, v.CORTOS) is None
    assert v.camino(con(29), w, v.CORTOS) is None
    assert v.camino(con(0), w, v.ESTUDIO) is None
    semana = [x for k, x in enumerate(logs) if k >= 23 and k != 25]
    mes = [x for k, x in enumerate(logs) if k != 25]
    f1 = math.exp(w[0] + w[1] * logs[29] + w[2] * sum(semana) / 6 + w[3] * sum(mes) / 29)
    assert v.camino(con(25), w, v.CORTOS)[0] == pytest.approx(f1, rel=1e-12)
    with pytest.raises(ValueError):
        v.camino(logs[1:], w, v.CORTOS)


def test_un_dia_que_no_existe_no_mueve_la_ewma():
    assert v.ewma_log([]) is None
    assert v.ewma_log([-7.0, None, -6.0]) == pytest.approx(0.9 * -7 + 0.1 * -6)
    assert v.ewma_log([None, -6.0], -7.0) == pytest.approx(v.ewma_log([-6.0], v.ewma_log([-7.0])))


# ------------------------------------------------------------------------------------------------- solo dato cerrado
def test_el_corte_no_cambia_nada_de_lo_anterior():
    """Con los cierres cortados en las 00:00Z de cada día, su pronóstico es el mismo que con todo lo que vino después."""
    c = _cierres(DIA, 45)
    w = v.coeficientes()["activos"]["ETH"]["w"]

    def pronostico(cierres, dia):
        return v.camino([v.log_usable(*v.varianza_dia(cierres, dia - timedelta(days=k)), v.CORTOS) for k in range(30, 0, -1)], w, v.CORTOS)

    for k in range(12):
        dia = DIA - timedelta(days=k)
        corte = v.medianoche(dia)
        cortados = {t: x for t, x in c.items() if t + v.PASO <= corte}  # una vela se conoce cuando cierra
        assert len(cortados) < len(c)
        otro_futuro = {t: x if t + v.PASO <= corte else 7 * x for t, x in c.items()}
        assert pronostico(cortados, dia) == pronostico(c, dia) == pronostico(otro_futuro, dia) != None  # noqa: E711


# ------------------------------------------------------------------------------------------------- el fichero congelado
def test_el_fichero_congelado_es_el_de_su_programa_y_el_de_m1():
    doc = v.coeficientes("har-1")
    huella = lambda r: hashlib.sha256((RAIZ / r["ruta"]).read_bytes()).hexdigest()  # noqa: E731
    assert huella(doc["programa"]) == doc["programa"]["sha256"], "el programa cambió: un reajuste es har-2.json"
    assert huella(doc["fuente_estudio"]) == doc["fuente_estudio"]["sha256"]
    with open(RAIZ / doc["fuente_estudio"]["ruta"], encoding="utf-8") as fh:
        m1 = {(f["activo"], f["modelo"]): f for f in csv.DictReader(fh, delimiter="\t")
              if (f["fuente"], f["tramo"], f["metrica"]) == ("cinta", "G", "QLIKE")}
    for activo in ACTIVOS:
        a = doc["activos"][activo]
        for mio, suyo in (("har", "HAR"), ("ayer", "ayer"), ("ewma", "EWMA")):
            assert a["estudio"]["qlike"][mio] == float(m1[activo, suyo]["valor"])
        assert a["estudio"]["n"] == int(m1[activo, "HAR"]["N"]) == 469
        assert a["ajuste"]["hasta"] <= "2026-11-12" and a["ajuste"]["filas"] >= 365
        assert a["w"] == pytest.approx(M1["activos"][activo]["pesos_con_todo"], rel=1e-10, abs=0)
        assert 0 < sum(a["w"][1:]) < 1  # vuelve a su media: el camino no se dispara


def test_un_fichero_a_medias_no_vale(tmp_path):
    doc = json.loads((v.CONFIG / "har-1.json").read_text(encoding="utf-8"))
    (tmp_path / "har-9.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="dice ser"):
        v.coeficientes("har-9", tmp_path)
    doc["version"], doc["activos"]["SOL"]["pesos"]["ayer"] = "har-9", float("nan")
    (tmp_path / "har-9.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="no finitos"):
        v.coeficientes("har-9", tmp_path)
    del doc["activos"]["SOL"]["pesos"]["ayer"]
    (tmp_path / "har-9.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(KeyError):
        v.coeficientes("har-9", tmp_path)


# ------------------------------------------------------------------------------------------------ la distancia a un nivel
AHORA = datetime(2026, 12, 22, 9, 30, tzinfo=UTC)
F = tuple(0.0004 + 0.00001 * k for k in range(9))
P = v.Pronostico(AHORA.date(), F, "har-1", datetime(2026, 12, 22, 0, 1, tzinfo=UTC), 12)


def test_distancia_en_sigma_de_su_plazo():
    for horas, varianza in ((24, F[0]), (48, sum(F[:2])), (72, sum(F[:3])), (216, sum(F))):
        d = v.distancia(98.0, 100.0, horas, P, AHORA)
        assert d["distancia_sigma"] == pytest.approx(abs(math.log(0.98)) / math.sqrt(varianza)) and d["marca"] is None
        assert d["sigma_pct"] == pytest.approx(100 * math.sqrt(varianza))
    arriba = v.distancia(100 / 0.98, 100.0, 24, P, AHORA)
    assert arriba["distancia_sigma"] == pytest.approx(v.distancia(98.0, 100.0, 24, P, AHORA)["distancia_sigma"])  # sin signo
    assert (arriba["version"], arriba["sigma_escrita"], arriba["dia"]) == ("har-1", "2026-12-22T00:01:00Z", "2026-12-22")
    assert arriba["calibracion"] == {"estado": "SIN CALIBRAR", "n": 12, "motivo": "12 días puntuados en vivo; hacen falta 30"}
    assert v.distancia(100.0, 100.0, 24, P, AHORA)["distancia_sigma"] == 0  # en el nivel: un 0 medido


def test_menos_de_un_dia_sin_perfil_horario():
    d = v.distancia(98.0, 100.0, 6, P, AHORA)
    assert d["distancia_sigma"] == pytest.approx(abs(math.log(0.98)) / (math.sqrt(F[0]) / 2)) and d["marca"] == "sin perfil horario"
    assert v.distancia(98.0, 100.0, 23.999, P, AHORA)["marca"] == "sin perfil horario"


@pytest.mark.parametrize("horas", (24.001, 30, 217, 240, 0, -1, float("nan"), float("inf")))
def test_un_plazo_sin_sigma_no_se_interpola(horas):
    d = v.distancia(98.0, 100.0, horas, P, AHORA)
    assert d["distancia_sigma"] is None and d["sigma_pct"] is None and d["motivo"].startswith("sin dato")


def test_sin_sigma_de_hoy_no_hay_distancia():
    assert v.distancia(98.0, 100.0, 24, None, AHORA)["motivo"] == "sin dato: no hay pronóstico de hoy"
    fin = datetime(2026, 12, 23, tzinfo=UTC)
    assert v.distancia(98.0, 100.0, 24, P, fin - MICRO)["distancia_sigma"] > 0
    vieja = v.distancia(98.0, 100.0, 24, P, fin)
    assert vieja["distancia_sigma"] is None and "2026-12-22" in vieja["motivo"] and "2026-12-23" in vieja["motivo"]
    assert v.distancia(98.0, 100.0, 24, P, P.escrito)["distancia_sigma"] > 0
    assert "después" in v.distancia(98.0, 100.0, 24, P, P.escrito - MICRO)["motivo"]
    # las 20:00 del 22 en Ciudad de México ya son el 23 en UTC: el día es el UTC
    assert v.distancia(98.0, 100.0, 24, P, datetime.fromisoformat("2026-12-22T20:00:00-06:00"))["distancia_sigma"] is None


@pytest.mark.parametrize("nivel,precio", ((0, 100), (-1, 100), (98, 0), (float("nan"), 100), (98, float("inf")), (None, 100)))
def test_un_nivel_o_un_precio_imposible_no_da_distancia(nivel, precio):
    assert v.distancia(nivel, precio, 24, P, AHORA)["distancia_sigma"] is None


def test_calibracion_desde_treinta():
    assert [v.calibracion(n)["estado"] for n in (0, 29, 30)] == ["SIN CALIBRAR", "SIN CALIBRAR", "MEDIDO"]


def test_qlike_y_sigma():
    assert v.qlike(2.0, 2.0) == 0 and v.qlike(2.0, 1.0) == pytest.approx(1 - math.log(2))
    for dias in (0, 10):
        with pytest.raises(ValueError):
            v.sigma(F, dias)

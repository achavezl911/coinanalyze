"""T6-A (fase 1, PR 5): disco_pct (<20 % libre en /) y disco_dias (< 14 dias al ritmo de la MISMA FASE del dia). La serie
horaria vive en disco.jsonl (15 d); el ritmo compara la ultima muestra con la de su misma hora hace k*24 h, para que el
diente de sierra de los volcados (el .enc diario y los predeploy) no lo dispare. Menos de 24 h de serie: SIN JUZGAR (P2).
Nucleo puro con reloj plantado (P7). Con main los kwargs nuevos se filtran y la prueba cae por sintoma (P16), no por TypeError.
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, datetime, timedelta

from app.bot import vigia

AHORA = datetime(2026, 12, 7, 12, 3, tzinfo=UTC)
LATIDO = AHORA - timedelta(minutes=1)
GB = 10**9


def _kw(f, **kw) -> dict:
    return {k: v for k, v in kw.items() if k in inspect.signature(f).parameters}


def _serie(usado_en, horas: int) -> list:
    """Una muestra por hora hasta AHORA, de hace `horas` h; usado_en(t) = bytes usados a esa hora."""
    return [{"ts": (AHORA - timedelta(hours=h)).isoformat(), "usado": int(usado_en(AHORA - timedelta(hours=h)))}
            for h in range(horas, -1, -1)]


def _lineal(libre_hoy: float, gb_dia: float, total: float = 132):
    usado_hoy = (total - libre_hoy) * GB
    return lambda t: usado_hoy - gb_dia * GB * (AHORA - t).total_seconds() / 86400


def _disco(libre_gb: float, serie: list, total: float = 132) -> dict:
    return {"libre": int(libre_gb * GB), "usado": int((total - libre_gb) * GB), "serie": serie}


def _p(d: dict) -> dict:
    f = vigia.problemas
    return f(AHORA, {"ActiveState": "active"}, None, None, LATIDO, True, True, None,
             **_kw(f, disco_libre=d["libre"], disco=d))


def _sj(d: dict) -> frozenset:
    f = vigia.sin_juzgar
    return f(AHORA, LATIDO, None, **_kw(f, disco_libre=d["libre"], disco=d))


def test_70_gb_perdiendo_6_al_dia_es_disco_dias():
    d = _disco(70, _serie(_lineal(70, 6), 8 * 24))
    p = _p(d)
    assert "disco_dias" in p, p
    assert "11.7 dias" in p["disco_dias"] and "6.0 GB/dia" in p["disco_dias"] and "umbral 14 dias" in p["disco_dias"]
    assert "disco_pct" not in p and "disco" not in p  # 70 de 132 libres: ni el % ni los 5 GB


def test_a_3_gb_al_dia_nada():
    d = _disco(70, _serie(_lineal(70, 3), 8 * 24))
    assert not {"disco_dias", "disco_pct"} & set(_p(d)) and "disco_dias" not in _sj(d)


def test_bajando_o_quieto_nada():
    for gb_dia in (0, -4):
        d = _disco(20, _serie(_lineal(20, gb_dia), 3 * 24))
        assert "disco_dias" not in _p(d) and "disco_dias" not in _sj(d)


def test_serie_de_20_h_es_sin_juzgar():
    d = _disco(70, _serie(_lineal(70, 60), 20))  # aunque el ritmo de 20 h fuera de alarma
    assert "disco_dias" not in _p(d)
    assert "disco_dias" in _sj(d)
    causa = vigia.sin_leer(d["libre"], None, **_kw(vigia.sin_leer, ahora=AHORA, disco=d)).get("disco_dias", "")
    assert "hace 24 h" in causa


def test_19_por_ciento_libre_es_disco_pct():
    d = _disco(0.19 * 132, _serie(_lineal(0.19 * 132, 0), 2 * 24))
    p = _p(d)
    assert "disco_pct" in p and "19 %" in p["disco_pct"] and "umbral 20 %" in p["disco_pct"]
    assert "disco_pct" not in _p(_disco(0.21 * 132, d["serie"]))


def test_un_volcado_de_5_gb_a_mitad_del_dia_no_dispara():
    """El diente de sierra: cada dia aparece un volcado de 5 GB a las 03 y se va a las 15. A las 12, la ultima hora tiene
    5 GB mas que hace 9 h; contra la misma hora de ayer (tambien con volcado) el ritmo es el de fondo (1 GB/dia)."""
    fondo = _lineal(30, 1)
    serie = _serie(lambda t: fondo(t) + (5 * GB if 3 <= t.hour < 15 else 0), 8 * 24)
    d = _disco(30, serie)
    assert not {"disco_dias", "disco_pct"} & set(_p(d)) and "disco_dias" not in _sj(d)
    # el mismo volcado medido contra hace 9 h (fase distinta) seria 13 GB/dia y 30 GB duran 2 dias: alarma falsa
    r, k = vigia.ritmo_disco(serie)
    assert k == vigia.DISCO_FASES and abs(r / GB - 1) < 0.01


def test_la_ultima_muestra_contra_la_misma_hora_aunque_falten_dias():
    serie = [m for m in _serie(_lineal(70, 6), 8 * 24) if not AHORA - timedelta(days=7, hours=1) < vigia._hora(m["ts"])
             < AHORA - timedelta(days=2, hours=-1)]  # hueco de 7 a 2 dias: queda la de hace 1 d
    r, k = vigia.ritmo_disco(serie)
    assert k == 1 and abs(r / GB - 6) < 0.01


def test_lo_ilegible_no_alarma():
    for d in (None, {"libre": None, "usado": 1, "serie": []}):
        f = vigia.problemas
        p = f(AHORA, {"ActiveState": "active"}, None, None, LATIDO, True, True, None, **_kw(f, disco=d))
        assert not {"disco_dias", "disco_pct"} & set(p)
        assert {"disco_dias", "disco_pct"} <= set(vigia.sin_leer(1, None, **_kw(vigia.sin_leer, disco=d)))


def test_un_umbral_una_definicion():
    assert (vigia.DISCO_PCT, vigia.DISCO_DIAS, vigia.DISCO_MIN_GB) == (20, 14, 5)
    assert vigia.DISCO_SERIE.days == 15


def test_apunta_una_por_hora_y_poda_a_15_dias():
    s = []
    for m in range(0, 16 * 24 * 60, 5):  # el timer de 5 min durante 16 dias
        s = vigia.apunta_disco(AHORA - timedelta(days=16) + timedelta(minutes=m), s, m)
    assert len(s) == 15 * 24  # la ultima pasada es AHORA - 5 min: 360 horas en 15 dias
    ts = [vigia._hora(m["ts"]) for m in s]
    assert all(t.minute == 3 for t in ts)  # la primera pasada de cada hora: misma fase cada dia


def test_mide_disco_escribe_la_serie_y_sobrevive_a_lineas_rotas(tmp_path):
    f = tmp_path / "disco.jsonl"
    f.write_text('{"ts": "basura"\n' + json.dumps({"ts": (AHORA - timedelta(hours=1)).isoformat(), "usado": 5}) + "\n")

    class Uso:
        free, used = 70 * GB, 62 * GB
    d = vigia.mide_disco(f, AHORA, Uso)
    assert d["libre"] == 70 * GB and d["usado"] == 62 * GB and len(d["serie"]) == 2
    assert [json.loads(x)["usado"] for x in f.read_text().splitlines()] == [5, 62 * GB]
    assert len(vigia.mide_disco(f, AHORA + timedelta(minutes=5), Uso)["serie"]) == 2  # misma hora: no apunta
    assert vigia.mide_disco(f, AHORA, None) is None

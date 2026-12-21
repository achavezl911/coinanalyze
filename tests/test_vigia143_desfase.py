"""L17-R3 · el vigia de 143 deja de salir a la vez que coinalyze-libretas (medido en 143: 828 pares, mediana 2 ms) y no
juzga unidad_vieja sobre una corrida en curso. Aqui: (1) su linea de timer frente a las de las demas unidades de 143, y
(2) el nucleo con corridas simuladas de libretas (duraciones medidas y averias) a lo largo de horas."""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vigia143_l17_pruebas_r3", ROOT / "tests/test_vigia143_unidades.py")
l17 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(l17)
LIB = l17.LIB
DIA = 86400


# ---- 1 · los timers de 143 ----
def _timer(u: str) -> Path:
    f = ROOT / "deploy/143" / f"{u}.timer"
    return f if f.exists() else ROOT / "deploy/systemd" / f"{u}.timer"


def _instantes(expr: str) -> set[int]:
    """Segundos del dia (UTC) de un OnCalendar de los de 143 (el dia de la semana no cuenta: como si fuera todos)."""
    hora = re.sub(r"^((Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?\*-\*-\* ", "", expr.removesuffix(" UTC"))
    partes = hora.split(":")
    if len(partes) == 2:  # *:0/5
        partes.append("00")
    hs = range(24) if partes[0] == "*" else [int(partes[0])]
    desde, _, paso = partes[1].partition("/")
    ms = range(int(desde), 60, int(paso)) if paso else [int(desde)]
    return {h * 3600 + m * 60 + int(partes[2]) for h in hs for m in ms}


def _ventana(u: str) -> tuple[set[int], int]:
    """-> (instantes nominales, AccuracySec en segundos: systemd arranca en [instante, instante + AccuracySec))."""
    texto = _timer(u).read_text(encoding="utf-8")
    acc = re.findall(r"^AccuracySec=(.*)$", texto, re.M)
    return (set().union(*(_instantes(e) for e in re.findall(r"^OnCalendar=(.*)$", texto, re.M))),
            int(l17._segundos(acc[0]).total_seconds()) if acc else 60)


def test_1_el_vigia_sale_cada_5_min_a_los_2_min_30_s_de_libretas():
    vigia, precision = _ventana("coinalyze-vigia143")
    libretas, holgura = _ventana(LIB)
    assert vigia == {(t + 150) % DIA for t in libretas} and len(vigia) == 288 and precision == 1
    # la corrida mas larga medida (103 s), arrancada al final de su ventana, ya acabo cuando sale el vigia
    assert holgura + 103 < 150


def test_1_ningun_timer_de_143_tiene_un_instante_del_vigia_y_solo_una_ventana_lo_contiene():
    vigia, _ = _ventana("coinalyze-vigia143")
    dentro = {}
    for f in [*sorted((ROOT / "deploy/143").glob("*.timer")), _timer(LIB)]:
        if f.stem == "coinalyze-vigia143":
            continue
        ins, acc = _ventana(f.stem)
        assert not ins & vigia, f.stem
        dentro[f.stem] = sorted({t for t in vigia for i in ins if i <= t < i + acc})
    assert len(dentro) == 7
    # la de diario-dia es [00:07:00, 00:08:00) y contiene las 00:07:30: por eso AccuracySec=1s en el vigia
    assert {u: d for u, d in dentro.items() if d} == {"coinalyze-diario-dia": [7 * 60 + 30]}


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="sin systemd-analyze")
def test_1_systemd_analyze_calendar_de_la_linea_del_timer():
    expr = re.findall(r"^OnCalendar=(.*)$", _timer("coinalyze-vigia143").read_text(encoding="utf-8"), re.M)
    assert len(expr) == 1
    r = subprocess.run(["systemd-analyze", "calendar", "--base-time=2026-12-22 00:00:00 UTC", "--iterations=13", expr[0]],
                       capture_output=True, text=True, timeout=60, check=False,
                       env={"PATH": "/usr/bin:/bin", "TZ": "UTC", "LC_ALL": "C"})
    assert r.returncode == 0, r.stderr
    horas = re.findall(r"2026-12-22 (\d\d:\d\d:\d\d) UTC", r.stdout)
    assert horas == [f"{(m + 2) // 60:02d}:{(m + 2) % 60:02d}:30" for m in range(0, 65, 5)]

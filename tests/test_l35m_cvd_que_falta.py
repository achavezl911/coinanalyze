"""L37-P · cuando la lectura CVD de 90 sesiones no se puede hacer, su motivo dice que falta y desde cuando.

La tarjeta «Mediano plazo» copia ese motivo (tests/js/tarjetas_sin_dato.test.js, con las respuestas de aqui: el
fichero tests/js/fixtures/l35m_cvd_swing.json se comprueba contra cvd_swing_read y se rehace con
`python tests/test_l35m_cvd_que_falta.py`).
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(RAIZ))

from app.interpretation import CVD_LOOKBACK_SESSIONS, _cvd_missing, cvd_swing_read  # noqa: E402

DIA = timedelta(days=1)
HOY = date(2026, 12, 11)
# LR7: hasta 3 de las 91 pueden no contar; una sola apaga la lectura si es una de las 4 de hoy (el flujo de 3 y su cierre)
PREFIJO = "La ventana contiene datos incompletos: falta "
PATAS = {"cvd_spot_usd": "el CVD spot", "cvd_fut_usd": "el CVD de futuros", "price_close": "el cierre"}
# PAN-4: detras del motivo va con que sesion vuelve la lectura; un «sin dato» sin fecha no decia hasta cuando
VUELVE = " Vuelve con la sesión {} si las que faltan por llegar vienen enteras."
FIXTURE = RAIZ / "tests" / "js" / "fixtures" / "l35m_cvd_swing.json"


def filas(n: int = 120, ultimo_spot: float = 0.0, ultimo_cierre: float = 100.3) -> list[dict]:
    """Serie sin nada raro; el contado de las tres ultimas sesiones y el ultimo cierre deciden el lado."""
    salida = []
    for i in range(n):
        tarde = i >= n - 3
        salida.append({
            "session_date": HOY - (n - 1 - i) * DIA,
            "cvd_spot_usd": ultimo_spot if tarde else float((i * 7) % 11 - 5),
            "cvd_fut_usd": float((i * 5) % 13 - 6),
            "price_close": ultimo_cierre if tarde else 100.0 + ((i * 3) % 7) * 0.1,
        })
    return salida


def anula(serie: list[dict], atras: list[int], campo: str, valor=None) -> list[dict]:
    dias = {HOY - a * DIA for a in atras}
    return [{**f, campo: valor} if f["session_date"] in dias else f for f in serie]


@pytest.mark.parametrize("campo", PATAS)
@pytest.mark.parametrize("valor", [None, float("nan")])
def test_una_pata_sin_medir_se_nombra_con_su_sesion(campo, valor):
    r = cvd_swing_read(anula(filas(), [2], campo, valor))
    assert r == {"available": False, "reason": f"{PREFIJO}{PATAS[campo]} de la sesión 2026-12-09." + VUELVE.format("2026-12-13")}


def test_un_cierre_que_no_es_un_precio_es_un_cierre_que_falta():
    for valor, disponible in ((0.0, False), (-1.0, False), (0.01, True)):
        r = cvd_swing_read(anula(filas(), [2], "price_close", valor))
        assert r["available"] is disponible
        if not disponible:
            assert r["reason"] == f"{PREFIJO}el cierre de la sesión 2026-12-09." + VUELVE.format("2026-12-13")


def test_varias_sesiones_y_varias_patas_dicen_desde_cuando_hasta_cuando():
    serie = anula(anula(filas(), [8, 1, 4], "cvd_spot_usd"), [2], "price_close")
    assert cvd_swing_read(serie)["reason"] == (
        f"{PREFIJO}el CVD spot de 3 sesiones, desde la 2026-12-03 hasta la 2026-12-10; el cierre de la sesión 2026-12-09."
        # son 4 y caben 3: vuelve cuando la 2026-12-03 sale de las 91
        + VUELVE.format("2027-03-04"))


@pytest.mark.parametrize("campo", PATAS)
def test_borde_la_sesion_90_atras_cuenta_y_la_91_no(campo):
    tres = [20, 30, 40]
    dentro = cvd_swing_read(anula(filas(), [CVD_LOOKBACK_SESSIONS, *tres], campo))
    assert dentro["reason"] == (f"{PREFIJO}{PATAS[campo]} de 4 sesiones, desde la {HOY - CVD_LOOKBACK_SESSIONS * DIA} "
                                f"hasta la {HOY - 20 * DIA}." + VUELVE.format(HOY + DIA))
    assert cvd_swing_read(anula(filas(), [CVD_LOOKBACK_SESSIONS + 1, *tres], campo))["available"] is True


def test_tarde_repetido_y_en_desorden():
    serie = anula(filas(), [2], "cvd_spot_usd")
    esperado = cvd_swing_read(serie)
    barajada = random.Random(37).sample(serie, len(serie))
    assert cvd_swing_read(barajada) == cvd_swing_read(barajada) == esperado
    assert cvd_swing_read(filas())["available"] is True  # al llegar la cifra, vuelve la lectura


def test_una_fecha_sin_fila_se_nombra():
    # aqui se llama a la frase: que una fecha sin fila deje sin lectura lo decide L37 (sesiones seguidas)
    serie = [f for f in filas() if f["session_date"] not in (HOY - 8 * DIA, HOY - 5 * DIA)]
    assert _cvd_missing(serie) == f"{PREFIJO}la fila de 2 sesiones, desde la 2026-12-03 hasta la 2026-12-06."
    assert _cvd_missing(filas()) == "La ventana contiene datos incompletos."


def test_historia_corta_dice_cuantas_hay_y_desde_cuando():
    assert cvd_swing_read(filas(20)) == {
        "available": False, "sessions": 20,
        "reason": "Se necesitan al menos 93 sesiones completas y hay 20, desde la 2026-11-22."}
    assert cvd_swing_read([])["reason"] == "Se necesitan al menos 93 sesiones completas y hay 0."
    assert [cvd_swing_read(filas(n))["available"] for n in (92, 93)] == [False, True]


def casos() -> dict:
    return {
        "entera": cvd_swing_read(filas()),
        "largo": cvd_swing_read(filas(ultimo_spot=50.0)),
        "corto": cvd_swing_read(filas(ultimo_spot=-50.0, ultimo_cierre=103.0)),
        "sin_una_sesion": cvd_swing_read(anula(filas(), [2], "cvd_spot_usd")),
        "historia_corta": cvd_swing_read(filas(20)),
    }


def test_las_respuestas_que_usa_la_prueba_de_node_son_las_de_hoy():
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == json.loads(json.dumps(casos()))
    assert [casos()[c]["signal"] for c in ("entera", "largo", "corto")] == ["ESPERAR", "LONG", "SHORT"]


if __name__ == "__main__":
    FIXTURE.write_text(json.dumps(casos(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

"""OJO5-11. El diario pierde el aviso de una regla si la lectura de 5 min falla en la primera corrida: `sella` escribe un rechazo
«sin precio de 140» con el id del aviso, y a los 15 min, con el canal bien y el aviso aun fresco (FRESCO_S, 1 h), ya esta
«visto». El buzon, con el mismo fallo, espera (fuentes.sella_buzon)."""

import json

import pytest

from app.diario import __main__ as dm
from app.diario import publico as pb
from app.diario import velas as vl

H4 = 14400
T = 1_798_000_000 // H4 * H4  # el cierre de una vela de 4 h
CELDA = "regla:H:imp6:v1:D"


def _h4():
    """130 velas planas de 1 % de rango; la ultima sube 6 %: la regla H:imp6:v1:D se enciende en su cierre."""
    out = {T - H4 * k: (100.0, 100.5, 99.5, 100.0) for k in range(130, 0, -1)}
    out[T - H4] = (100.0, 106.5, 99.5, 106.0)
    return out


def _corrida(monkeypatch, carpeta, ahora, falla5):
    def pide(act, iv, limite=2000):
        if iv == "4hour":
            return _h4() if act == "SOL" else {}
        if falla5:
            raise RuntimeError("api SOL 5min rc=1: timeout")
        return {t: (106.0, 106.1, 105.9, 106.0) for t in range(T - 3600, ahora - 299, 300)}

    def baja(url):
        raise OSError("sin red")
    monkeypatch.setattr(vl, "pide", pide)
    monkeypatch.setattr(pb, "_baja", baja)
    return dm.corre("cuarto", str(carpeta), ahora, True, False)


def _del_aviso(carpeta):
    filas = [json.loads(x) for x in (carpeta / "entradas.jsonl").read_text().splitlines()]
    return [(f["tipo"], f.get("motivo")) for f in filas if f.get("fuente") == CELDA]


def test_control_con_el_canal_bien_se_sella(tmp_path, monkeypatch):
    _corrida(monkeypatch, tmp_path, T + 320, False)
    assert _del_aviso(tmp_path) == [("propuesta", None)]


@pytest.mark.parametrize("minutos", [15, 30])
def test_un_fallo_de_la_primera_lectura_no_pierde_el_aviso(tmp_path, monkeypatch, minutos):
    _corrida(monkeypatch, tmp_path, T + 320, True)
    _corrida(monkeypatch, tmp_path, T + 320 + minutos * 60, False)
    assert ("propuesta", None) in _del_aviso(tmp_path), f"a los {minutos} min, con el canal bien: {_del_aviso(tmp_path)}"

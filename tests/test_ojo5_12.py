"""OJO5-12. El diario sella un MERCADO del buzon con el objetivo ya cruzado por el precio (fuentes.valida solo mira el stop) y lo
resuelve como salida «objetivo» con R negativo: el libro dice que llego a su objetivo una operacion que solo pudo perder."""

import json

from app.diario import __main__ as dm
from app.diario import velas as vl

T = 1_798_000_200 // 300 * 300


def _corre(tmp_path, monkeypatch, px):
    """Largo a mercado con referencia 100, stop 97 y objetivo 106; el precio de 140 al sellar es `px`."""
    b = tmp_path / "buzon"
    b.mkdir()
    (b / "uno.json").write_text(json.dumps({"formato": "diario-entradas/1", "corrida": "x", "propuestas": [
        {"id": "a1", "activo": "SOL", "lado": "largo", "orden": "mercado", "entrada": 100, "stop": 97, "objetivo": 106,
         "caduca": T + 7200, "riesgo_usd": 5, "porque": "p"}]}))
    monkeypatch.setattr(vl, "pide", lambda act, iv, lim=2000: {} if iv == "4hour" else {
        t: (px, px + 0.1, px - 0.1, px) for t in range(T - 1800, T + 1501, 300)})
    for ahora in (T + 20, T + 920):
        dm.corre("cuarto", str(tmp_path), ahora, True, False)
    filas = [json.loads(x) for x in (tmp_path / "entradas.jsonl").read_text().splitlines()]
    return [f for f in filas if f["id"] == "fable:a1"]


def test_control_con_el_stop_ya_cruzado_se_rechaza(tmp_path, monkeypatch):
    f, = _corre(tmp_path, monkeypatch, 96.5)
    assert f["tipo"] == "rechazo" and "stop ya cruzado" in f["motivo"]


def test_un_objetivo_no_se_cuenta_como_alcanzado_perdiendo(tmp_path, monkeypatch):
    filas = _corre(tmp_path, monkeypatch, 107.0)
    malas = [(f["salida"], f["px_llenado"], f["px_salida"], f["r_neto"]) for f in filas
             if f["tipo"] == "resultado" and f["salida"] == "objetivo" and f["r_neto"] < 0]
    assert not malas, f"(salida, llenado, salida a, R neto): {malas}"

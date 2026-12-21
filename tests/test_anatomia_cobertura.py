"""A5 (DATOS A, F3-F3): en la extraccion de la anatomia, un minuto sin filas de la cinta era 0.0 aunque nadie
estuviera escuchando ese venue. Ahora es cero solo si orderflow_cobertura certifica que todos los venues de la clase
se oyeron el minuto entero; si no, None. Sin numpy: corre siempre."""
import gzip
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import anatomia_extrae as X  # noqa: E402

from app import anatomia as A  # noqa: E402

DIA, H = "2026-10-21", 4
TODOS = A.VENUES_PERP + A.VENUES_SPOT


def _gz(ruta: Path, filas):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(ruta, "wt") as f:
        f.writelines("\t".join(map(str, x)) + "\n" for x in filas)


def _archivo(tmp_path: Path, cobertura=None) -> Path:
    """Una hora de cinta con BTC en binance_usdm solo los minutos 0-39 (una compra de 100 USD por minuto)."""
    arch = tmp_path / "archivo"
    _gz(arch / "cinta" / DIA / f"orderflow_cinta-20261021T{H:02d}Z.tsv.gz",
        [(f"{DIA} {H:02d}:{m:02d}:01+00", "binance_usdm", "BTC", 100, 1, 100, "t", m) for m in range(40)])
    if cobertura is not None:
        _gz(arch / X.COBERTURA[0] / DIA / f"{X.COBERTURA[1]}-20261021T{H:02d}Z.tsv.gz",
            [(f"{DIA} {H:02d}:{m:02d}:00+00", v, s, seg, 0, 0, 0, 0, "t", f"{DIA} 05:00:00+00")
             for (m, v, s), seg in cobertura.items()])
    return arch


def _col(d, s, m, c):
    return d.m[s][H * 60 + m][X.COL[c]]


def test_sin_cobertura_un_minuto_sin_filas_no_es_cero(tmp_path):
    d = X.Dia(_archivo(tmp_path), DIA).corre()

    assert _col(d, "ETH", 10, "dp") is None          # main: 0.0 (ETH no tiene ni una fila en la hora)
    assert _col(d, "BTC", 45, "dp") is None          # BTC sin filas desde el 40
    assert _col(d, "BTC", 10, "vol_spot") is None    # ningun spot oido
    assert _col(d, "BTC", 45, "vol_ref") is None
    assert (_col(d, "BTC", 10, "dp"), _col(d, "BTC", 10, "np")) == (100.0, 1)   # lo oido se queda
    assert _col(d, "BTC", 10, "vol_ref") == 100.0
    assert d.sin_cert == {"BTC": 60, "ETH": 60, "SOL": 60}


def test_con_cobertura_entera_el_minuto_sin_filas_es_cero(tmp_path):
    cob = {(m, v, "BTC"): 60 for m in range(40, 60) for v in TODOS}
    cob[(50, "bybit_linear", "BTC")] = 30            # un venue perp que se oyo medio minuto
    cob.update({(0, v, "ETH"): 60 for v in TODOS})
    d = X.Dia(_archivo(tmp_path, cob), DIA).corre()

    assert (_col(d, "BTC", 45, "dp"), _col(d, "BTC", 45, "ds"), _col(d, "BTC", 45, "vol_ref")) == (0.0, 0.0, 0.0)
    assert _col(d, "BTC", 50, "dp") is None          # perp no certificado
    assert _col(d, "BTC", 50, "ds") == 0.0           # spot si
    assert _col(d, "BTC", 50, "vol_ref") == 0.0      # binance_usdm si se oyo entero
    assert _col(d, "ETH", 0, "dp") == 0.0 and _col(d, "ETH", 1, "dp") is None
    assert d.sin_cert["BTC"] == 40 + 1               # 0-39 sin spot oido, y el 50


def test_extrae_cuenta_los_minutos_sin_certificar(tmp_path):
    hu = X.extrae(_archivo(tmp_path), tmp_path / "salida", desde=DIA, log=lambda *a: None)
    assert hu["minutos_flujo_sin_certificar"] == {"BTC": 60, "ETH": 60, "SOL": 60}


def test_la_suma_de_48_de_60_minutos_lo_dice():
    v = [1.0] * 48 + [None] * 12
    assert A.suma_ventana_n(v) == (48.0, 48)         # suma, y cuantos minutos la sostienen
    assert A.suma_ventana(v) == 48.0                 # la de siempre no cambia
    assert A.suma_ventana_n([1.0] * 47 + [None] * 13) == (None, 47)


# ---------------------------------------------------------------- Z5-17: el directorio de la cobertura y la cache
def test_la_cobertura_se_lee_donde_la_escribe_el_archivador():
    guion = (Path(__file__).resolve().parents[1] / "tools" / "archivo" / "archiva.sh").read_text()
    d, tabla = X.COBERTURA
    assert re.findall(r"\[" + tabla + r"\]=([\w-]+)", guion) == [d]     # antes: cobertura-flujo, que nadie escribe


def _dia_entero(tmp_path: Path, cobertura=None) -> Path:
    """Un dia con las 24 horas de cinta (solo la hora H trae filas) y, si se da, la cobertura de la hora H."""
    arch = _archivo(tmp_path, cobertura)
    for h in range(24):
        if h != H:
            _gz(arch / "cinta" / DIA / f"orderflow_cinta-20261021T{h:02d}Z.tsv.gz", [])
    return arch


def _extrae(arch, salida, monkeypatch):
    """Corre extrae sin exigir los demas directorios; devuelve los dias que ha rehecho."""
    monkeypatch.setattr(X.C, "ESPERADO_DESDE", {"cinta": DIA})
    hechos = []
    X.extrae(arch, salida, desde=DIA, log=hechos.append)
    return hechos


def _np(salida, m, s="BTC"):
    with gzip.open(salida / f"base-{s}.tsv.gz", "rt") as f:
        cab = f.readline().rstrip("\n").split("\t")
        fila = f.readlines()[H * 60 + m].rstrip("\n").split("\t")
    return fila[cab.index("np")]


def test_un_dia_en_cache_de_la_ruta_mala_se_rehace(tmp_path, monkeypatch):
    arch = _dia_entero(tmp_path, {(45, v, "BTC"): 60 for v in TODOS})
    salida = tmp_path / "salida"
    assert len(_extrae(arch, salida, monkeypatch)) == 1
    assert _np(salida, 45) == "0" and _np(salida, 46) == ""
    meta = salida / "dias" / f"{DIA}.json"
    mt = json.loads(meta.read_text())
    assert mt["completo"] and mt["version"] == X.VERSION_DIA
    assert _extrae(arch, salida, monkeypatch) == []                       # el de esta version no se rehace
    for vieja in ({}, {"version": X.VERSION_DIA - 1}, {"version": X.VERSION_DIA + 1}, {"version": None}):
        # el dia que dejo la version anterior: completo, con su cuenta de sin certificar y el minuto 45 vacio
        meta.write_text(json.dumps({**{k: v for k, v in mt.items() if k != "version"}, **vieja}))
        X.escribe_gz(salida / "dias" / "BTC" / f"{DIA}.tsv.gz", [[None] * X.NCOL for _ in range(1440)])
        assert len(_extrae(arch, salida, monkeypatch)) == 1, vieja
        assert _np(salida, 45) == "0", vieja


def test_cobertura_ausente_repetida_desordenada_y_al_borde(tmp_path):
    def hora(filas):
        _gz(arch / X.COBERTURA[0] / DIA / f"{X.COBERTURA[1]}-20261021T{H:02d}Z.tsv.gz",
            [(f"{DIA} {H:02d}:{m:02d}:00+00", v, "BTC", seg, 0, 0, 0, 0, "t", f"{DIA} 05:00:00+00") for m, v, seg in filas])
        return X.Dia(arch, DIA).corre()
    arch = _archivo(tmp_path)
    assert _col(X.Dia(arch, DIA).corre(), "BTC", 50, "np") is None         # sin fichero: no se sabe
    base = [(m, v, 60) for m in (50, 51, 52) for v in TODOS]
    d = hora([*reversed(base), *base])                                    # repetida y del reves: lo mismo
    assert [_col(d, "BTC", m, "np") for m in (49, 50, 51, 52, 53)] == [None, 0, 0, 0, None]
    d = hora([(m, v, 59 if (m, v) == (51, TODOS[0]) else 60) for m, v, _ in base])   # 59 s de un venue: no certifica
    assert [_col(d, "BTC", m, "np") for m in (50, 51, 52)] == [0, None, 0]
    d = hora([x for x in base if x[:2] != (52, TODOS[0])])                # falta un venue
    assert [_col(d, "BTC", m, "np") for m in (50, 51, 52)] == [0, 0, None]

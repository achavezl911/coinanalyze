"""A5 (DATOS A, F3-F3): en la extraccion de la anatomia, un minuto sin filas de la cinta era 0.0 aunque nadie
estuviera escuchando ese venue. Ahora es cero solo si orderflow_cobertura certifica que todos los venues de la clase
se oyeron el minuto entero; si no, None. Sin numpy: corre siempre."""
import gzip
import json
import re
import sys
from pathlib import Path

import pytest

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


# ---------------------------------------------------------------- L55-R1: rehacer un dia no le quita horas que ya tenia
DIAS = ("2026-10-20", "2026-10-21", "2026-10-22")


def _hora(arch: Path, d: str, dia: str, h: int) -> Path:
    return X.fichero(arch, d, dia, h)


def _guarda(tmp_path, monkeypatch, dias=(DIA,), faltan=(), esperado=("cinta",)):
    """Archivo de `dias` con cinta en las 24 horas (30 minutos con precio por hora) menos `faltan`, ya extraido, y los
    dias marcados como los dejo la version anterior. Devuelve (archivo, salida)."""
    arch, salida = tmp_path / "archivo", tmp_path / "salida"
    for dia in dias:
        for h in range(24):
            if (dia, h) not in faltan:
                _cinta(arch, dia, h)
    monkeypatch.setattr(X.C, "ESPERADO_DESDE", {d: DIAS[0] for d in esperado})
    X.extrae(arch, salida, desde=dias[0], log=lambda *a: None)
    for dia in dias:
        _envejece(salida, dia)
    return arch, salida


def _cinta(arch, dia, h):
    _gz(_hora(arch, "cinta", dia, h),
        [(f"{dia} {h:02d}:{m:02d}:01+00", "binance_usdm", "BTC", 100, 1, 100, "t", m) for m in range(0, 60, 2)])


def _envejece(salida, dia):
    meta = salida / "dias" / f"{dia}.json"
    meta.write_text(json.dumps({k: v for k, v in json.loads(meta.read_text()).items() if k != "version"}))


def _bytes(salida):
    return {str(p.relative_to(salida)): p.read_bytes() for p in sorted(salida.rglob("*")) if p.is_file()}


def _con_precio(salida, dia=DIA, s="BTC"):
    return sum(1 for f in X.lineas(salida / "dias" / s / f"{dia}.tsv.gz") if f[X.COL["c"]])


def _para(arch, salida, capsys, desde=DIAS[0]) -> str:
    """Corre el script: sale con 1, no toca ni un byte de la salida y no dice que haya hecho nada. Devuelve el aviso."""
    antes = _bytes(salida)
    with pytest.raises(SystemExit) as e:
        X.main([str(arch), str(salida), "--desde", desde])
    assert isinstance(e.value.code, str) and e.value.code      # un texto: python lo da por stderr y sale con 1
    assert _bytes(salida) == antes
    assert "hecho" not in capsys.readouterr().out
    return e.value.code


def _lineas_de_dias(aviso):
    return [ln.strip() for ln in aviso.splitlines() if ln.startswith("  ")]


@pytest.mark.parametrize("horas", [range(12), [7], range(24)], ids=["doce", "una", "el dia"])
def test_no_se_rehace_un_dia_completo_con_menos_horas(tmp_path, monkeypatch, capsys, horas):
    arch, salida = _guarda(tmp_path, monkeypatch)
    assert _con_precio(salida) == 720
    for h in horas:
        _hora(arch, "cinta", DIA, h).unlink()
    aviso = _para(arch, salida, capsys)
    assert _lineas_de_dias(aviso) == [f"{DIA}: cinta " + " ".join(f"{h:02d}" for h in horas)]
    assert _con_precio(salida) == 720                          # antes: 360, 690 y 0, con salida 0


def test_se_miran_todos_los_dias_antes_de_escribir_el_primero(tmp_path, monkeypatch, capsys):
    arch, salida = _guarda(tmp_path, monkeypatch, DIAS)
    _hora(arch, "cinta", DIAS[2], 23).unlink()
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIAS[2]}: cinta 23"]
    _hora(arch, "cinta", DIAS[0], 0).unlink()                  # y los dice todos, no solo el primero
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIAS[0]}: cinta 00", f"{DIAS[2]}: cinta 23"]
    for dia, h in ((DIAS[0], 0), (DIAS[2], 23)):
        _cinta(arch, dia, h)
    X.main([str(arch), str(salida), "--desde", DIAS[0]])        # con las horas de vuelta, los tres
    assert capsys.readouterr().out.count("hecho, horas faltantes: 0") == 3


def test_un_dia_incompleto_mejora_pero_no_empeora(tmp_path, monkeypatch, capsys):
    arch, salida = _guarda(tmp_path, monkeypatch, faltan={(DIA, 3), (DIA, 4)})
    assert _con_precio(salida) == 660
    X.main([str(arch), str(salida), "--desde", DIA])            # igual de incompleto: se rehace, como siempre
    _cinta(arch, DIA, 3)
    X.main([str(arch), str(salida), "--desde", DIA])            # mejora: llega la 03
    assert _con_precio(salida) == 690 and capsys.readouterr().out.count("hecho") == 2
    _cinta(arch, DIA, 4)
    _hora(arch, "cinta", DIA, 9).unlink()                      # gana la 04 y perderia la 09: tambien para
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIA}: cinta 09"]
    assert _con_precio(salida) == 690


def test_un_dia_sin_guardar_se_hace_aunque_le_falten_horas(tmp_path, monkeypatch, capsys):
    arch, salida = _guarda(tmp_path, monkeypatch)
    _hora(arch, "cinta", DIA, 7).unlink()
    (salida / "dias" / f"{DIA}.json").unlink()                 # lo que dice el aviso para aceptar la perdida
    X.main([str(arch), str(salida), "--desde", DIA])
    assert _con_precio(salida) == 690 and "horas faltantes: 1" in capsys.readouterr().out


def test_un_dia_de_esta_version_no_se_rehace_ni_se_queja(tmp_path, monkeypatch, capsys):
    arch, salida = _guarda(tmp_path, monkeypatch)
    X.main([str(arch), str(salida), "--desde", DIA])
    _hora(arch, "cinta", DIA, 7).unlink()
    X.main([str(arch), str(salida), "--desde", DIA])
    assert _con_precio(salida) == 720 and capsys.readouterr().out.count("hecho") == 1


# (directorio, fila que deja huella). Ninguno se espera aqui, como el precio de respaldo, el oi agregado o la cobertura
# siempre y los demas antes de su fecha: el .json no cuenta sus horas y antes se perdian con «horas faltantes: 0»
_T = f"{DIA} 05:00:00+00"
_FOTO = ("binance_usdm", "BTC", _T, 99.9, 100.1, 0.1, 99.9, "{5,5}", 100.1, "{5,5}", 98, 102)
SUELTAS = {
    "cinta": (_T, "bybit_linear", "ETH", 100, 1, 100, "t", 1),
    "futuros-realtime": (_T, "BTCUSDT", "binance", 1, 1, 0, 0, 2, 100, 0, "x"),
    "libro-l1": (_T, "BTCUSDT", "binance", 99, 101, 100),
    "liquidaciones-realtime": (_T, "BTCUSDT", "binance", "long", 10, 100, 1, "e"),
    "libro": (_T, *_FOTO),
    "liquidaciones-5min": (_T, "BTCUSDT_PERP.A", "5min", 1, 2),
    "oi-bybit": (_T, "BTCUSDT.6", "5min", 1, 1, 1, 1),
    "oi": (_T, "SOLUSDT_PERP.A", "5min", 1, 1, 1, 1),
    "funding": (_T, "BTCUSDT_PERP.A", "5min", 1, 1, 1, 1),
    "funding-previsto": (_T, "BTCUSDT_PERP.A", "5min", 1, 1, 1, 1),
    "largos-cortos": (_T, "BTCUSDT_PERP.A", "5min", 60, 40, 1.5),
    "spot-agregado": (_T, "BTC", "combined", "5min", 3, 1, 0, 0, 0, 0, 0, 0, 2),
}


def test_estan_todos_los_directorios():
    assert set(SUELTAS) == set(X.C.TABLAS) == set(X._COLUMNA) | set(X._FUENTE)


@pytest.mark.parametrize("d", SUELTAS)
def test_la_hora_de_un_directorio_que_no_se_espera_tampoco_se_pierde(tmp_path, monkeypatch, capsys, d):
    arch, salida = tmp_path / "archivo", tmp_path / "salida"
    monkeypatch.setattr(X.C, "ESPERADO_DESDE", {})
    _gz(_hora(arch, d, DIA, 5), [SUELTAS[d]])
    X.main([str(arch), str(salida), "--desde", DIA])
    _envejece(salida, DIA)
    X.main([str(arch), str(salida), "--desde", DIA])            # con su hora, se rehace
    _envejece(salida, DIA)
    assert capsys.readouterr().out.count("hecho") == 2
    _hora(arch, d, DIA, 5).unlink()
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIA}: {d} 05"]


@pytest.mark.parametrize("venues", [A.VENUES_PERP, A.VENUES_SPOT, (A.VENUE_REF,)], ids=["perp", "spot", "referencia"])
def test_la_cobertura_que_certifico_un_cero_tampoco_se_pierde(tmp_path, monkeypatch, capsys, venues):
    arch, salida = _dia_entero(tmp_path, {(45, v, "BTC"): 60 for v in venues}), tmp_path / "salida"
    _extrae(arch, salida, monkeypatch)
    _envejece(salida, DIA)
    _hora(arch, X.COBERTURA[0], DIA, H).unlink()
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIA}: {X.COBERTURA[0]} {H:02d}"]
    meta = salida / "dias" / f"{DIA}.json"                      # antes de A5 ese cero no lo certificaba nadie: se rehace
    meta.write_text(json.dumps({k: v for k, v in json.loads(meta.read_text()).items()
                                if k != "minutos_flujo_sin_certificar"}))
    X.main([str(arch), str(salida), "--desde", DIA])
    assert _np(salida, 45) == ""


def _futuros(arch, volumen):
    _gz(_hora(arch, "futuros-realtime", DIA, H),
        [(f"{DIA} {H:02d}:45:01+00", "BTCUSDT", "binance", volumen, 0, 0, 0, 2, 100, 0, "x")])


def test_el_cero_certificado_se_ve_aunque_el_precio_sea_de_respaldo(tmp_path, monkeypatch, capsys):
    arch, salida = _dia_entero(tmp_path, {(45, v, "BTC"): 60 for v in A.VENUES_PERP}), tmp_path / "salida"
    _futuros(arch, 7)                                          # el volumen de referencia del minuto ya no es 0
    _extrae(arch, salida, monkeypatch)
    _envejece(salida, DIA)
    _hora(arch, X.COBERTURA[0], DIA, H).unlink()
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIA}: {X.COBERTURA[0]} {H:02d}"]


def test_un_volumen_de_respaldo_a_cero_no_es_una_cobertura_perdida(tmp_path, monkeypatch):
    arch, salida = _dia_entero(tmp_path), tmp_path / "salida"  # nunca hubo cobertura: no se puede perder
    _futuros(arch, 0)
    _extrae(arch, salida, monkeypatch)
    _envejece(salida, DIA)
    assert len(_extrae(arch, salida, monkeypatch)) == 1


def test_una_hora_esperada_y_sin_filas_tambien_se_tenia(tmp_path, monkeypatch, capsys):
    arch, salida = _dia_entero(tmp_path), tmp_path / "salida"
    _extrae(arch, salida, monkeypatch)
    _envejece(salida, DIA)
    _hora(arch, "cinta", DIA, 7).unlink()                      # su fichero estaba, vacio: no era un hueco
    assert _lineas_de_dias(_para(arch, salida, capsys)) == [f"{DIA}: cinta 07"]


def test_un_dia_guardado_con_otras_columnas_se_rehace(tmp_path, monkeypatch):
    arch, salida = _guarda(tmp_path, monkeypatch)
    X.escribe_gz(salida / "dias" / "BTC" / f"{DIA}.tsv.gz", [[1, 2, 3]] * 1440)       # no se sabe que columna es cual
    X.main([str(arch), str(salida), "--desde", DIA])
    assert _con_precio(salida) == 720


def test_cada_fichero_se_escribe_al_lado_y_se_renombra(tmp_path, monkeypatch):
    arch, salida = _guarda(tmp_path, monkeypatch)
    puestos = []
    real = X.os.replace
    monkeypatch.setattr(X.os, "replace", lambda a, b: (puestos.append((Path(a).parent, Path(b))), real(a, b))[1])
    X.main([str(arch), str(salida), "--desde", DIA])
    assert sorted(str(b.relative_to(salida)) for _, b in puestos) == sorted(_bytes(salida))      # todos, y sin restos
    assert all(a == b.parent for a, b in puestos)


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


@pytest.mark.parametrize(("np", "ns", "es"), [("3", "", True), ("", "3", True), ("3", "4", True), ("", "", False)])
def test_una_hora_de_cinta_solo_con_spot_tambien_deja_huella(np, ns, es):
    f = [""] * X.NCOL
    f[X.COL["np"]], f[X.COL["ns"]] = np, ns
    assert X.deja_huella("cinta", f, False) is es

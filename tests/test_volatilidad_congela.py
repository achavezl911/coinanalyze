"""T24-B · el programa que congela los pesos (scripts/volatilidad_congela.py), sin la cinta: de dónde sale el cierre de un minuto
sin dato, qué hace que se niegue y qué dice el fichero de su cinta. Leer la cinta de verdad pide duckdb y se corre a mano."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "scripts"))

import toques_tabla as G  # noqa: E402
import volatilidad_congela as vc  # noqa: E402

DIAS = [datetime(2025, 6, 30), datetime(2025, 7, 1), datetime(2025, 7, 2)]  # uno de antes del tramo y dos de dentro


def _estudio(tmp_path, monkeypatch, har="0.30", ayer="0.40", ewma="0.35", n=2, otras=()):
    """Un M1_REPARADA.tsv con lo justo para los tres activos."""
    filas = [(a, "cinta", "G", "QLIKE", m, n, 1, q) for a in vc.ACTIVOS for m, q in (("HAR", har), ("ayer", ayer), ("EWMA", ewma))]
    ruta = tmp_path / "M1_REPARADA.tsv"
    with open(ruta, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(("activo", "fuente", "tramo", "metrica", "modelo", "N", "meses", "valor"))
        w.writerows([*filas, *otras])
    monkeypatch.setattr(vc, "M1", ruta)
    monkeypatch.setattr(vc, "RAIZ", tmp_path)


@pytest.fixture
def cinta(tmp_path, monkeypatch):
    """Un fichero por moneda y las velas publicadas; el ajuste recibe tres días y una recta que no depende de la lectura."""
    for a in vc.ACTIVOS:
        (tmp_path / f"velas_1m/bolsa=binance/mercado=perpetuo/simbolo={a}/mes=2026-01").mkdir(parents=True)
        (tmp_path / f"velas_1m/bolsa=binance/mercado=perpetuo/simbolo={a}/mes=2026-01/datos.parquet").write_bytes(a.encode())
    (tmp_path / "precio_vela").mkdir()
    (tmp_path / G.PUBLICADAS).write_bytes(b"velas")

    def cierres(activo, raiz, publicados):
        publicados[activo] = len(activo)
        return activo

    monkeypatch.setattr(vc, "cierres", cierres)
    monkeypatch.setattr(vc, "varianza_diaria", lambda c: c)
    x = np.array([[1.0, -7, -7, -7], [1, -6, -7, -8], [1, -8, -7, -6], [1, -5, -6, -7]])
    monkeypatch.setattr(vc, "filas_del_ajuste", lambda rv: (x, x @ [-0.5, 0.4, 0.3, 0.2], DIAS))
    _estudio(tmp_path, monkeypatch)
    return tmp_path


# ---------------------------------------------------------------------------------------------- el minuto sin dato
def test_sin_las_velas_publicadas_se_niega(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "lee_cinta", lambda *a: pytest.fail("ha leído la cinta sin las velas publicadas"))
    with pytest.raises(SystemExit, match="no trae precio_vela/datos.parquet"):
        vc._minutos("BTC", tmp_path, None)


def test_lee_con_la_lectura_de_la_tabla_de_toques_hasta_el_fin_del_ultimo_dia(cinta, monkeypatch):
    pedidos = []

    def lee(raiz, moneda, fin, publicados):
        pedidos.append((raiz, moneda, fin))
        publicados[moneda] = 7
        return {"o": np.array([1.0]), "h": np.array([4.0]), "l": np.array([0.5]), "c": np.array([2.0])}

    monkeypatch.setattr(G, "lee_cinta", lee)
    cuantos: dict[str, int] = {}
    assert vc._minutos("SOL", cinta, cuantos).tolist() == [2.0] and cuantos == {"SOL": 7}
    assert pedidos == [(cinta, "SOL", datetime(2026, 11, 13, tzinfo=UTC))]  # sin incluirlo: el 12 es el último día


def test_el_estudio_lee_con_esta_misma_funcion_y_no_pisa_su_primera_tabla():
    fuente = (RAIZ / "investigacion/2026-12-revision/scripts/m1.py").read_text(encoding="utf-8")
    assert "from volatilidad_congela import cierre_por_minuto" in fuente and "u['c']=cierre_por_minuto(s,D).reindex(u.index)" in fuente
    assert "write(rows,'M1_REPARADA')" in fuente and "write(rows,'M1')" not in fuente


@pytest.mark.parametrize("corte", [3, 4, 5])
def test_lo_de_despues_del_corte_no_cambia_ningun_cierre_de_antes(corte):
    """El minuto 4 no tiene dato y lo pone su vela publicada. Con lo de después del corte quitado o cambiado, en la cinta y en
    las velas, los cierres de antes son los mismos, hueco incluido si su vela aún no se conoce."""
    m = np.arange(10)
    x = np.tile(100.0 + m, (4, 1))
    x[:, [4, 8]] = np.nan
    mp, xp = np.array([4, 8]), np.tile([50.0, 60.0], (4, 1))
    entero = G.con_publicadas(m, x, mp, xp)[1][3]
    assert entero.tolist() == [100, 101, 102, 103, 50, 105, 106, 107, 60, 109]  # la suya, nunca la del vecino
    cortado = G.con_publicadas(m[:corte], x[:, :corte], mp[mp < corte], xp[:, mp < corte])[1][3]
    otro = G.con_publicadas(m, np.where(m < corte, x, 7 * x), mp, np.where(mp < corte, xp, 7 * xp))[1][3]
    assert np.array_equal(cortado, entero[:corte]) and np.array_equal(otro[:corte], entero[:corte])


# ---------------------------------------------------------------------------------------------- cuándo se niega
def test_congela_dice_su_cinta_y_dos_veces_da_los_mismos_bytes(cinta):
    uno = vc.congela(cinta)
    doc = json.loads(uno)
    lista = G.ficheros(cinta)
    assert vc.congela(cinta) == uno and doc["version"] == "har-1"
    assert doc["cinta"] == {"ficheros": {"n": 4, "sha256": hashlib.sha256(lista.encode()).hexdigest()},
                            "minutos_de_la_vela_publicada": dict.fromkeys(vc.ACTIVOS, 3)}
    assert "precio_vela/datos.parquet" in lista
    a = doc["activos"]["BTC"]
    assert list(a["pesos"].values()) == pytest.approx([-0.5, 0.4, 0.3, 0.2])
    assert a["ajuste"] == {"desde": "2025-06-30", "hasta": "2025-07-02", "filas": 3}
    assert a["estudio"] == {"desde": "2025-07-01", "hasta": "2025-07-02", "n": 2, "meses": 1, "qlike": {"har": 0.3, "ayer": 0.4, "ewma": 0.35}}
    (cinta / G.PUBLICADAS).write_bytes(b"otras")
    assert json.loads(vc.congela(cinta))["cinta"]["ficheros"]["sha256"] != doc["cinta"]["ficheros"]["sha256"]


def test_si_la_cinta_cambia_mientras_se_lee_no_congela(cinta, monkeypatch):
    lee = vc.cierres

    def cambia(activo, raiz, publicados):
        if activo == "SOL":
            (cinta / G.PUBLICADAS).write_bytes(b"a medio cambiar")
        return lee(activo, raiz, publicados)

    monkeypatch.setattr(vc, "cierres", cambia)
    with pytest.raises(SystemExit, match="ha cambiado mientras se leía"):
        vc.congela(cinta)


@pytest.mark.parametrize("n", [1, 3])
def test_un_dia_de_mas_o_de_menos_que_el_estudio_no_vale(cinta, monkeypatch, n):
    _estudio(cinta, monkeypatch, n=n)
    with pytest.raises(SystemExit, match=f"2 días fuera de muestra y M1_REPARADA.tsv dice {n}"):
        vc.congela(cinta)


@pytest.mark.parametrize("ayer,ewma,vale", [("0.3000000001", "0.31", True), ("0.31", "0.3000000001", True), ("0.30", "0.31", False),
                                            ("0.31", "0.30", False), ("0.2999999999", "0.31", False), ("0.31", "0.2999999999", False)])
def test_tiene_que_ganar_a_ayer_y_a_la_ewma(cinta, monkeypatch, ayer, ewma, vale):
    otras = [("BTC", "vela", "G", "QLIKE", "HAR", 9, 9, "9"), ("BTC", "cinta", "S", "QLIKE", "HAR", 9, 9, "9"), ("BTC", "cinta", "G", "MAE", "HAR", 9, 9, "9")]
    _estudio(cinta, monkeypatch, ayer=ayer, ewma=ewma, otras=otras)
    if vale:
        assert json.loads(vc.congela(cinta))["activos"]["BTC"]["estudio"]["n"] == 2
    else:
        with pytest.raises(SystemExit, match="no gana a «ayer» y a la EWMA"):
            vc.congela(cinta)


def test_un_fichero_que_ya_existe_no_se_pisa(cinta, monkeypatch, capsys):
    monkeypatch.setattr(vc, "SALIDA", cinta / "har-1.json")
    monkeypatch.setattr(sys, "argv", ["volatilidad_congela.py", "--cinta", str(cinta)])
    assert vc.main() == 0
    bytes_ = (cinta / "har-1.json").read_bytes()
    assert vc.main() == 0 and (cinta / "har-1.json").read_bytes() == bytes_
    (cinta / "har-1.json").write_bytes(bytes_ + b" ")
    assert vc.main() == 1 and (cinta / "har-1.json").read_bytes() == bytes_ + b" " and "ya existe y es otro" in capsys.readouterr().err
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--comprueba"])
    assert vc.main() == 1 and "DISTINTO" in capsys.readouterr().out


# ---------------------------------------------------------------------------------------------- el fichero del repo
def test_el_fichero_del_repo_dice_de_que_cinta_salio():
    doc = json.loads((RAIZ / "config/volatilidad/har-1.json").read_text(encoding="utf-8"))
    assert doc["cinta"]["ficheros"]["n"] == 83 + 83 + 75 + 1 and len(doc["cinta"]["ficheros"]["sha256"]) == 64
    assert doc["cinta"]["minutos_de_la_vela_publicada"] == {"BTC": 90, "ETH": 93, "SOL": 718}
    assert "reparada" in doc["fuente_ajuste"] and "vela publicada" in doc["fuente_ajuste"]
    for a in doc["activos"].values():
        assert a["estudio"]["qlike"]["har"] < min(a["estudio"]["qlike"]["ayer"], a["estudio"]["qlike"]["ewma"])


def test_la_huella_de_la_cinta_de_har_1_es_la_de_la_cinta_reparada():
    """Escrita a mano a propósito: la lista de los 242 ficheros tal como están en /datos/derivados/v2 desde el 2026-12-23. Sin
    esto solo la ve `volatilidad_congela.py --comprueba`, que pide la cinta y no corre en la CI."""
    doc = json.loads((RAIZ / "config/volatilidad/har-1.json").read_text(encoding="utf-8"))
    assert doc["cinta"]["ficheros"] == {"n": 242, "sha256": "042701a95e73fa10b3406b1ce3748b4f859413f4b6bae3092cdc5231545f25ce"}

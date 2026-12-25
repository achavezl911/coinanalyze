"""BOT-1 (OJO5-11, 12 y 15): el diario no apunta lo que no paso. Su libro y sus ordenes de verdad, sin red."""

import json
import os

import pytest
from test_ojo5_11 import CELDA, T, _corrida, _del_aviso

from app.diario import __main__ as dm
from app.diario import fuentes as fu
from app.diario import libro as lb
from app.diario import velas as vl

T5 = 1_798_000_200 // 300 * 300


# ---------------------------------------------------------------------------------------------------- 11
@pytest.mark.parametrize("segundos, sellado", [(3599, True), (3600, True), (3601, False)])
def test_11_borde_de_lo_fresco(tmp_path, monkeypatch, segundos, sellado):
    for t in (T + 320, T + 1220, T + 2120):  # tres corridas sin precio: ni una linea del aviso
        est = _corrida(monkeypatch, tmp_path, t, True)
        assert _filas(tmp_path) == [] and any(x.startswith(f"{CELDA}:SOL:{T}: sin precio de 140") for x in est["notas"])
    _corrida(monkeypatch, tmp_path, T + segundos, False)
    assert [f["tipo"] for f in _filas(tmp_path) if f.get("fuente") == CELDA] == (["propuesta"] if sellado else [])


def test_11_sellado_una_vez_aunque_se_repita_la_corrida(tmp_path, monkeypatch):
    _corrida(monkeypatch, tmp_path, T + 320, True)
    for t in (T + 1220, T + 1220, T + 2120):
        _corrida(monkeypatch, tmp_path, t, False)
    assert _del_aviso(tmp_path) == [("propuesta", None)]


def test_11_solo_espera_por_el_precio(tmp_path):
    """Con precio y el stop ya cruzado, el aviso de la regla deja su rechazo como antes: no se queda esperando en silencio."""
    p = fu.propuesta("regla:x", "regla:x:SOL:1", "SOL", 1, "mercado", 100, 97, 106, T + 9999, 9999, T, "p")
    L, esperan = lb.Libro(str(tmp_path / "l.jsonl")), []
    assert dm.sella(L, [p], {"SOL": {T - 300: (96.0,) * 4}}, T, set(), esperan) == (0, 1) and esperan == []
    assert L.lee()[-1]["motivo"].startswith("stop ya cruzado")


def test_11_la_rejilla_sin_precio_se_rechaza_como_antes(tmp_path):
    p = fu.propuesta("rejilla", "rejilla:x", "SOL", 1, "limite", 98, 95, 104, T + 9999, 9999, T, "p")
    assert dm.sella(lb.Libro(str(tmp_path / "l.jsonl")), [p], {"SOL": {}}, T, set()) == (0, 1)


# ---------------------------------------------------------------------------------------------------- 12
@pytest.mark.parametrize("lado, px, motivo", [
    ("largo", 105.99, None), ("largo", 106, "objetivo ya cruzado al sellar (precio 106)"), ("largo", 106.01, "objetivo ya cruzado"),
    ("largo", 97, "stop ya cruzado"), ("largo", 97.01, None), ("largo", None, fu.SIN_PRECIO),
    ("corto", 94.01, None), ("corto", 94, "objetivo ya cruzado al sellar (precio 94)"), ("corto", 93.99, "objetivo ya cruzado")])
def test_12_borde_del_objetivo(lado, px, motivo):
    s = 1 if lado == "largo" else -1
    p = fu.propuesta("fable", "a", "SOL", s, "mercado", 100, 100 - 3 * s, 100 + 6 * s, T + 9999, 9999, T, "p")
    r = fu.valida(p, px, T, set())
    assert r is None if motivo is None else r.startswith(motivo)


def test_12_un_limite_no_cambia():
    p = fu.propuesta("fable", "a", "SOL", 1, "limite", 100, 97, 106, T + 9999, 9999, T, "p")
    assert fu.valida(p, 107.0, T, set()) is None


# ---------------------------------------------------------------------------------------------------- 15
def _filas(d):
    f = d / "entradas.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


def _p(i, **kw):
    return {"id": i, "activo": "SOL", "lado": "largo", "orden": "limite", "entrada": 98, "stop": 95, "objetivo": 104, "caduca": T5 + 86400,
            "riesgo_usd": 5, "porque": "p"} | kw


def _deja(d, nombre, *ps):
    (d / "buzon").mkdir(exist_ok=True)
    (d / "buzon" / nombre).write_text(json.dumps({"formato": fu.FORMATO, "corrida": "x", "propuestas": list(ps)}))


def _corre(d, monkeypatch, ahora, corta_en=None):
    """Una corrida; con corta_en, el proceso muere al ir a escribir esa linea del libro (contando desde 0)."""
    monkeypatch.setattr(vl, "pide", lambda act, iv, lim=2000: {} if iv == "4hour" else {
        t: (100.0, 100.1, 99.9, 100.0) for t in range(T5 - 1800, T5 + 3601, 300)})
    if corta_en is None:
        return dm.corre("cuarto", str(d), ahora, True, False)
    anade = lb.Libro.anade

    def muere(self, *a, **kw):
        if len(_filas(d)) >= corta_en:
            raise KeyboardInterrupt
        return anade(self, *a, **kw)
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(lb.Libro, "anade", muere)
        dm.corre("cuarto", str(d), ahora, True, False)


LOTE = [_p("a1"), _p("a1"), _p("b", stop=99), 7, _p("c")]  # una buena, la misma repetida, una mal hecha, una sin forma y otra buena


def _dice(d):
    return [(f["tipo"], f["id"], (f.get("motivo") or "")[:12]) for f in _filas(d)]


@pytest.mark.parametrize("cortes", [(0,), (1,), (2,), (3,), (4,), (1, 1, 3), (0, 2, 4)])
def test_15_cortada_por_donde_sea_deja_las_mismas_lineas(tmp_path, monkeypatch, cortes):
    """Las lineas son las de una corrida sin cortes: cada propuesta una, y la repetida DE VERDAD se sigue diciendo."""
    entera, partida = tmp_path / "e", tmp_path / "p"
    for d in (entera, partida):
        d.mkdir()
        _deja(d, "uno.json", *LOTE)
    _corre(entera, monkeypatch, T5 + 20)
    for k, corte in enumerate(cortes):
        _corre(partida, monkeypatch, T5 + 20 + k, corte)
    antes = (partida / "entradas.jsonl").read_bytes() if (partida / "entradas.jsonl").exists() else b""
    _deja(partida, "aa.json", _p("nueva"))  # llega otro, que por nombre iria antes: el de a medias se acaba primero
    _corre(partida, monkeypatch, T5 + 920)
    assert _dice(partida)[:5] == _dice(entera) and _dice(partida)[5:] == [("propuesta", "fable:nueva", "")]
    assert (partida / "entradas.jsonl").read_bytes().startswith(antes) and lb.verifica(str(partida / "entradas.jsonl")) == []
    assert sorted(os.listdir(partida / "buzon")) == ["leidos"]


def test_15_una_repetida_en_otro_fichero_se_dice_aunque_sea_identico(tmp_path, monkeypatch):
    for k in range(2):
        _deja(tmp_path, f"f{k}.json", _p("a1"))
        _corre(tmp_path, monkeypatch, T5 + 20 + 900 * k)
    assert _dice(tmp_path) == [("propuesta", "fable:a1", ""), ("rechazo", "fable:a1", "id vacio o r")]


def test_15_si_tras_el_corte_el_fichero_es_otro_no_se_salta_nada(tmp_path, monkeypatch):
    _deja(tmp_path, "uno.json", _p("a1"), _p("b"))
    _corre(tmp_path, monkeypatch, T5 + 20, 1)
    _deja(tmp_path, "uno.json", _p("a1"), _p("d"))
    _corre(tmp_path, monkeypatch, T5 + 920)
    assert _dice(tmp_path) == [("propuesta", "fable:a1", ""), ("rechazo", "fable:a1", "id vacio o r"), ("propuesta", "fable:d", "")]


def test_15_un_fichero_ilegible_cortado_deja_un_solo_rechazo(tmp_path, monkeypatch):
    (tmp_path / "buzon").mkdir()
    (tmp_path / "buzon" / "malo.json").write_text("{")
    mueve = os.replace
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        def replace(a, z):
            if str(a).endswith("malo.json"):
                raise KeyboardInterrupt
            return mueve(a, z)
        m.setattr(fu.os, "replace", replace)
        _corre(tmp_path, monkeypatch, T5 + 20)
    _corre(tmp_path, monkeypatch, T5 + 920)
    assert [f["id"] for f in _filas(tmp_path)] == ["fichero:malo.json"]


@pytest.mark.parametrize("marca", ["", "{", "[]", '{"fichero": 3}', '{"fichero": "uno.json", "sha256": null, "n": 0}'])
def test_15_una_marca_ilegible_no_para_el_buzon(tmp_path, monkeypatch, marca):
    _deja(tmp_path, "uno.json", _p("a1"))
    (tmp_path / "buzon" / fu.EN_CURSO).write_text(marca)
    _corre(tmp_path, monkeypatch, T5 + 20)
    assert _dice(tmp_path) == [("propuesta", "fable:a1", "")]

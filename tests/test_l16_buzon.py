"""L16 · Z1-09: una propuesta mal formada del buzon es UN rechazo con su motivo; el resto del fichero y los demas siguen."""
from __future__ import annotations

import json
import random
from collections import Counter

import pytest

from app.diario import fuentes as fu
from app.diario import libro as lb
from app.diario import marcador as mc

AHORA = 1_800_000_000
PRECIOS = {"BTC": 90000.0, "ETH": 3000.0, "SOL": 100.0}
BUENA = {"activo": '"SOL"', "lado": '"largo"', "orden": '"limite"', "entrada": "98", "stop": "95", "objetivo": "104",
         "caduca": str(AHORA + 3600), "plazo_h": "240", "riesgo_usd": "5", "porque": '"soporte"'}
# Literales JSON (el modulo json de Python lee NaN e Infinity, y 1e999 como infinito)
HONDO = "[" * 300 + "]" * 300
MALOS = ["[]", '["SOL"]', "{}", '{"a": [1, {"b": NaN}]}', HONDO, "null", "true", "false", "0", "9" * 400, "-" + "9" * 400,
         "9" * 5000, "-" + "9" * 5000, "1e999", "NaN", "Infinity", "-Infinity", '""', '"  "', '"x\\ny"', '"\\ud800"']
# lo que en ese campo SI es valido o no dice nada
SIN = {"porque": {'""', '"  "', '"x\\ny"', '"\\ud800"'}}


def _json(**campos) -> str:
    return "{" + ", ".join(f'"{k}": {v}' for k, v in campos.items()) + "}"


def _malas() -> list[tuple[str, str | None]]:
    """(literal, id del libro si se puede saber) de cada propuesta mal formada."""
    out = []
    for campo in fu.CAMPOS:
        for v in MALOS:
            if v in SIN.get(campo, ()):
                continue
            i = f"m{len(out)}"
            out.append((_json(id=f'"{i}"', **{**BUENA, campo: v}), f"fable:{i}") if campo != "id" else
                       (_json(**{**BUENA, "id": v}), None))
    for campo in ("id", "activo", "lado", "orden", "entrada", "stop", "objetivo", "caduca"):  # ausente
        i = f"m{len(out)}"
        c = {k: v for k, v in {"id": f'"{i}"', **BUENA}.items() if k != campo}
        out.append((_json(**c), None if campo == "id" else f"fable:{i}"))
    out += [(v, None) for v in MALOS if not v.startswith("{") and v != "{}"]  # ni siquiera un objeto
    out += [(_json(id=f'"{x}"', **{**BUENA, "caduca": str(c)}), f"fable:{x}") for x, c in (
        ("ms", (AHORA + 3600) * 1000), ("siglo", 253402300800), ("neg", -5), ("tarde", '"9999-12-31T23:59:59-14:00x"'))]
    return out


@pytest.fixture
def bz(tmp_path):
    (tmp_path / "buzon").mkdir()
    return tmp_path / "buzon"


def _escribe(bz, nombre: str, propuestas: list[str]) -> None:
    (bz / nombre).write_text(f'{{"formato": "{fu.FORMATO}", "corrida": {{"n": 1e999}}, "propuestas": [{", ".join(propuestas)}]}}')


def _sella(tmp_path, bz, ahora=AHORA) -> tuple[dict, list[dict]]:
    """Como una corrida: `vistos` sale del libro. Devuelve el recuento y las lineas nuevas."""
    L = lb.Libro(str(tmp_path / "e.jsonl"))
    antes = L.lee()
    n = fu.sella_buzon(L, str(bz), PRECIOS, ahora, {f["id"] for f in antes})
    assert lb.verifica(L.ruta) == []
    return n, L.lee()[len(antes):]


@pytest.mark.parametrize("semilla", range(5))
def test_cientos_de_mal_formadas_entre_validas(tmp_path, bz, semilla):
    az = random.Random(semilla)
    malas = _malas()
    assert len(malas) >= 200
    buenas = [(_json(id=f'"b{k}"', **BUENA), f"fable:b{k}") for k in range(40)]
    todas = malas + buenas
    az.shuffle(todas)
    for k in range(4):
        _escribe(bz, f"{k}.json", [t for t, _ in todas[k::4]])
    n, filas = _sella(tmp_path, bz)
    assert n == {"selladas": len(buenas), "rechazadas": len(malas), "ficheros": 4}
    cuenta = Counter((f["tipo"], f["id"]) for f in filas if not f["id"].startswith("fichero:"))
    assert cuenta == Counter([("propuesta", i) for _, i in buenas] + [("rechazo", i) for _, i in malas if i])
    sueltas = [f for f in filas if f["id"].startswith("fichero:")]
    assert len(sueltas) == sum(i is None for _, i in malas) and {f["tipo"] for f in sueltas} == {"rechazo"}
    assert all(f["motivo"] and len(f["motivo"]) <= 300 for f in filas if f["tipo"] == "rechazo")
    assert sorted(x.name for x in bz.iterdir()) == ["leidos"]
    mc.texto(filas, {"n": 1, "sha256": "x"}, AHORA).encode()  # el marcador se escribe con lo que quedo en el libro


@pytest.mark.parametrize("campo, valor, motivo", [
    ("activo", '["SOL"]', "activo es una lista o un objeto"),
    ("activo", "null", "activo None fuera de BTC/ETH/SOL"),
    ("lado", "3", "lado 3 u orden 'limite' fuera de lista"),
    ("entrada", "9" * 400, "falta entrada (o no es un numero positivo)"),
    ("stop", "NaN", "falta stop (o no es un numero positivo)"),
    ("caduca", "Infinity", "falta caduca (o no es un numero positivo)"),
    ("caduca", str((AHORA + 3600) * 1000), "falta caduca (o no es un numero positivo)"),
    ("plazo_h", "1e999", "plazo no valido"), ("plazo_h", "NaN", "plazo no valido"), ("plazo_h", "1e308", "plazo no valido"),
    ("riesgo_usd", "Infinity", "riesgo inf fuera de (0, 5] USD"),
    ("porque", "null", "porque no es un texto"),
    ("id", "true", "id no es un texto de una linea de 200 caracteres como mucho"), ("id", '""', "id vacio o repetido"),
], ids=lambda x: str(x)[:30])
def test_cada_motivo_dice_el_campo(tmp_path, bz, campo, valor, motivo):
    _escribe(bz, "a.json", [_json(**{"id": '"1"', **BUENA, campo: valor})])
    _, (f,) = _sella(tmp_path, bz)
    assert (f["tipo"], f["motivo"], f["id"]) == ("rechazo", motivo, "fichero:a.json" if campo == "id" else "fable:1")


def test_la_cruda_queda_en_el_libro_y_la_normal_no_cambia(tmp_path, bz):
    normal = {"id": "1", "activo": "DOGE", "entrada": 1.5, "otra": [1, {"b": [None, True, "ñ"]}]}
    _escribe(bz, "a.json", [json.dumps(normal), _json(id='"2"', **{**BUENA, "stop": "NaN", "objetivo": "-Infinity"}),
                            _json(id='"3"', **{**BUENA, "lado": '"x"', "porque": '"y"', "otra": HONDO})])
    _, (a, b, c) = _sella(tmp_path, bz)
    assert a["cruda"] == normal and (b["cruda"]["stop"], b["cruda"]["objetivo"]) == ("nan", "-inf")
    assert json.dumps(c["cruda"]["otra"]).count("[") == fu.HONDO_MAX - 1 and "(recortado)" in json.dumps(c["cruda"])


@pytest.mark.parametrize("quita", [(), ("plazo_h", "riesgo_usd", "porque")])
def test_lo_que_se_sellaba_se_sella_igual(tmp_path, bz, quita):
    c = {k: v for k, v in BUENA.items() if k not in quita}
    _escribe(bz, "a.json", [_json(id="7", **c), _json(id='"é 8"', **{**c, "caduca": '"2027-01-15T09:00:00Z"'})])
    _, (a, b) = _sella(tmp_path, bz)
    assert (a["id"], a["caduca"], b["id"], b["caduca"]) == ("fable:7", AHORA + 3600, "fable:é 8", AHORA + 3600)
    assert a["plazo_s"] == 864000 and a["riesgo_usd"] == 5 and a["porque"] == ("" if quita else "soporte")


@pytest.mark.parametrize("contenido", [
    json.dumps({"formato": fu.FORMATO, "propuestas": {"id": "1"}}), json.dumps({"formato": fu.FORMATO, "propuestas": None}),
    json.dumps({"formato": fu.FORMATO}), '{"formato": ["x"], "propuestas": []}', "[]", "null", "", "[" * 200_000, "\udcff",
], ids=["objeto", "null", "sin-lista", "formato", "lista", "nada", "vacio", "hondo", "no-utf8"])
def test_un_fichero_que_no_vale_es_un_rechazo_y_los_demas_siguen(tmp_path, bz, contenido):
    (bz / "a.json").write_bytes(contenido.encode("utf-8", "surrogateescape"))
    _escribe(bz, "b.json", [_json(id='"1"', **BUENA)])
    n, (r, p) = _sella(tmp_path, bz)
    assert n == {"selladas": 1, "rechazadas": 1, "ficheros": 2}
    assert (r["tipo"], r["id"], p["tipo"], p["id"]) == ("rechazo", "fichero:a.json", "propuesta", "fable:1")


def test_un_fichero_ilegible_es_un_rechazo_y_los_demas_siguen(tmp_path, bz, monkeypatch):
    for x in "abc":
        _escribe(bz, f"{x}.json", [_json(id=f'"{x}"', **BUENA)])

    real = open

    def abre(ruta, *a, **kw):
        if str(ruta).endswith("b.json"):
            raise PermissionError(13, "Permission denied")
        return real(ruta, *a, **kw)
    monkeypatch.setattr("builtins.open", abre)
    n, filas = _sella(tmp_path, bz)
    assert n == {"selladas": 2, "rechazadas": 1, "ficheros": 3}
    assert [f["id"] for f in filas] == ["fable:a", "fichero:b.json", "fable:c"] and "PermissionError" in filas[1]["motivo"]


def test_el_mismo_fichero_dos_veces_no_sella_dos(tmp_path, bz):
    """Y lo mismo si la corrida muere tras sellar una parte y antes de mover el fichero: se relee entero."""
    ps = [_json(id='"1"', **BUENA), _json(id='"2"', **{**BUENA, "activo": '["SOL"]'}), _json(id='"3"', **BUENA)]
    _escribe(bz, "a.json", ps[:2])
    assert _sella(tmp_path, bz)[0] == {"selladas": 1, "rechazadas": 1, "ficheros": 1}
    _escribe(bz, "a.json", ps)
    n, filas = _sella(tmp_path, bz, AHORA + 900)
    assert n == {"selladas": 1, "rechazadas": 2, "ficheros": 1}
    assert [(f["tipo"], f["id"], f.get("motivo")) for f in filas] == [
        ("rechazo", "fable:1", "id vacio o repetido"), ("rechazo", "fable:2", "activo es una lista o un objeto"),
        ("propuesta", "fable:3", None)]
    assert len(list((bz / "leidos").iterdir())) == 2

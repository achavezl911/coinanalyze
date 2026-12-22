"""L16 · Z1-06: la hora de ADMISION del diario. Una por corrida, leida tras refrescar, resolver y leer el buzon: nada se
sella con una hora anterior a su llegada, y con ella se juzgan el precio y la caducidad. Reloj simulado, sin red."""
from __future__ import annotations

import json
import os

import pytest

from app.diario import __main__ as cli
from app.diario import fuentes as fu
from app.diario import libro as lb
from app.diario import resuelve as rs

D0 = 1_800_000_000 - 1_800_000_000 % 86400  # 00:00Z
B = D0 + 10 * 3600 + 900                    # una marca de 5 min lejos de cualquier cierre de 4 h
H4 = 14400


@pytest.fixture
def reloj(monkeypatch):
    r = [float(B + 20)]
    monkeypatch.setattr(cli.time, "time", lambda: r[0])
    return r


def _cruda(i="1", **kw) -> dict:
    return {"id": i, "activo": "SOL", "lado": "largo", "orden": "mercado", "entrada": 100, "stop": 97, "objetivo": 106,
            "caduca": B + 86400, **kw}


def _deja(carpeta, nombre, *crudas, llegada=None):
    os.makedirs(carpeta / "buzon", exist_ok=True)
    r = carpeta / "buzon" / nombre
    r.write_text(json.dumps({"formato": fu.FORMATO, "propuestas": list(crudas)}))
    if llegada is not None:
        os.utime(r, (llegada, llegada))


def _v5(fin: int, n: int = 12) -> dict:
    """n velas de 5 min planas a 100, la ultima cerrada en `fin`."""
    return {a: {fin - 300 * k: (100.0, 100.0, 100.0, 100.0) for k in range(1, n + 1)} for a in cli.vl.ACTIVOS}


def _senal(T: int, dias: int = 40) -> dict:
    """Velas de 4 h de BTC planas y un salto del 5 % en la que cierra en T: enciende la regla de 4 h."""
    n = 6 * dias
    v = {T - H4 * (n - k): (100.0, 100.5, 99.5, 100.0) for k in range(n)}
    v[T - H4] = (100.0, 105.0, 99.5, 105.0)
    return {"BTC": v}


def _refresca(monkeypatch, reloj, hasta, v5, v4=None, al_llegar=None):
    """El refresco dura hasta `hasta`; `al_llegar` pasa durante el."""
    def f(cache, ahora, red, errores):
        if al_llegar:
            al_llegar()
        reloj[0] = float(hasta)
        return v5, v4 or {}
    monkeypatch.setattr(cli, "refresca", f)


def _corre(tmp_path, orden="cuarto") -> dict:
    """Una corrida en vivo por la linea de ordenes: su estado.json y su rc."""
    rc = cli.main([orden, "--dir", str(tmp_path), "--sin-red", "--sin-entrega"])
    return {**json.loads((tmp_path / "estado.json").read_text()), "rc": rc}


def _filas(tmp_path, tipo=None) -> list[dict]:
    f = lb.Libro(str(tmp_path / "entradas.jsonl")).lee()
    return [x for x in f if tipo in (None, x["tipo"])]


@pytest.mark.parametrize("fase", ["refresco", "resolucion"])
@pytest.mark.parametrize("llegada", [B + 299, B + 300, B + 301])
def test_lo_que_llega_durante_la_corrida_no_se_llena_antes_de_llegar(tmp_path, monkeypatch, reloj, fase, llegada):
    """Un segundo antes, en la marca de 5 min y un segundo despues; durante el refresco y durante la resolucion."""
    def llega():
        _deja(tmp_path, "p.json", _cruda(), llegada=llegada)
    admision = llegada  # el peor caso: se admite en el segundo en que llega
    if fase == "refresco":
        _refresca(monkeypatch, reloj, admision, _v5(B), al_llegar=llega)
    else:
        _refresca(monkeypatch, reloj, B + 40, _v5(B))
        real = cli.resuelve_todo

        def lenta(*a):
            out = real(*a)
            llega()
            reloj[0] = float(admision)
            return out
        monkeypatch.setattr(cli, "resuelve_todo", lenta)
    e = _corre(tmp_path)
    assert e["rc"] == 0 and e["buzon"] == {"selladas": 1, "rechazadas": 0, "ficheros": 1}
    p, = _filas(tmp_path, "propuesta")
    assert p["sello"] == p["t"] == admision
    assert rs.primera_vela(p["sello"]) == (B + 300 if llegada < B + 300 else B + 600) > llegada


def test_el_reloj_se_lee_despues_del_buzon(tmp_path, monkeypatch, reloj):
    """Llega cuando ya se esta leyendo el buzon, antes de listarlo: la hora de admision no puede ser anterior a su llegada."""
    _refresca(monkeypatch, reloj, B + 298, _v5(B))
    real = fu.buzon

    def lento(carpeta):
        _deja(tmp_path, "p.json", _cruda(), llegada=B + 301)
        reloj[0] = float(B + 301)
        return real(carpeta)
    monkeypatch.setattr(fu, "buzon", lento)
    assert _corre(tmp_path)["buzon"] == {"selladas": 1, "rechazadas": 0, "ficheros": 1}
    p, = _filas(tmp_path, "propuesta")
    assert p["sello"] == p["t"] == B + 301 and rs.primera_vela(p["sello"]) == B + 600


def test_lo_viejo_se_resuelve_con_la_hora_de_arranque_y_lo_nuevo_con_la_de_admision(tmp_path, monkeypatch, reloj):
    L = lb.Libro(str(tmp_path / "entradas.jsonl"))
    vieja = fu.propuesta("fable", "fable:v", "SOL", 1, "mercado", 100.0, 97.0, 106.0, B, 600, B - 3000, "x")
    L.anade("propuesta", vieja, B - 3000)
    _deja(tmp_path, "p.json", _cruda())
    T = B + 330
    _refresca(monkeypatch, reloj, T, _v5(B))
    assert _corre(tmp_path)["resueltas"] == 1
    r, p = _filas(tmp_path)[1:]
    assert (r["tipo"], r["t"]) == ("resultado", B + 20) and (p["id"], p["sello"], p["t"]) == ("fable:1", T, T)


@pytest.mark.parametrize("caduca, sellada", [(B + 100, False), (B + 330, False), (B + 331, True)])
def test_la_que_caduca_durante_el_refresco_se_rechaza(tmp_path, monkeypatch, reloj, caduca, sellada):
    _deja(tmp_path, "p.json", _cruda(caduca=caduca))
    _refresca(monkeypatch, reloj, B + 330, _v5(B))
    _corre(tmp_path)
    f, = _filas(tmp_path)
    assert f["tipo"] == ("propuesta" if sellada else "rechazo") and f["sello"] == B + 330
    assert sellada or f["motivo"] == "caducidad ya pasada al sellar"


@pytest.mark.parametrize("admision, fresco", [(B + 900, True), (B + 901, False)])
def test_el_precio_se_juzga_con_la_hora_de_admision(tmp_path, monkeypatch, reloj, admision, fresco):
    """La ultima vela cerro en B: a los 15 min justos vale; un segundo mas, el buzon espera entero."""
    _deja(tmp_path, "p.json", _cruda())
    _refresca(monkeypatch, reloj, admision, _v5(B))
    e = _corre(tmp_path)
    assert e["buzon"]["ficheros"] == int(fresco) and (tmp_path / "buzon" / "p.json").exists() is not fresco
    assert len(_filas(tmp_path)) == int(fresco)


@pytest.mark.parametrize("paso", ["buzon", "reglas"])  # nada mas leer el buzon; ya leida la hora de admision
def test_lo_que_llega_tras_leer_el_buzon_espera_a_la_siguiente(tmp_path, monkeypatch, reloj, paso):
    _deja(tmp_path, "a.json", _cruda("a"))
    _refresca(monkeypatch, reloj, B + 330, _v5(B))
    real = getattr(fu, paso)

    def y_llega(*a):
        out = real(*a)
        _deja(tmp_path, "b.json", _cruda("b"))
        monkeypatch.setattr(fu, paso, real)
        return out
    monkeypatch.setattr(fu, paso, y_llega)
    assert _corre(tmp_path)["buzon"]["ficheros"] == 1 and (tmp_path / "buzon" / "b.json").exists()
    _refresca(monkeypatch, reloj, B + 920, _v5(B + 900))
    _corre(tmp_path)
    assert [(p["id"], p["sello"]) for p in _filas(tmp_path, "propuesta")] == [("fable:a", B + 330), ("fable:b", B + 920)]


@pytest.mark.parametrize("arranque, admision, sellan", [
    (20, 30, 1),                       # lo normal
    (3590, 3600, 1), (3590, 3601, 0),  # la hora de frescura, por los dos lados
    (H4 - 10, H4 - 1, 0), (H4 - 10, H4, 0), (H4 - 10, H4 + 30, 0),  # cruza el cierre de 4 h: la vela nueva no esta
])
def test_reglas_al_cruzar_un_cierre_de_4h_no_proponen_desde_la_vela_vieja(tmp_path, monkeypatch, reloj, arranque,
                                                                          admision, sellan):
    T = D0 + 8 * 3600
    reloj[0] = float(T + arranque)
    v5 = _v5(T + admision - admision % 300)
    v5["BTC"] = {t: (105.0,) * 4 for t in v5["BTC"]}
    _refresca(monkeypatch, reloj, T + admision, v5, _senal(T))
    _corre(tmp_path)
    ps = _filas(tmp_path, "propuesta")
    assert [(p["id"], p["sello"], p["t"]) for p in ps] == [(f"regla:H:imp6:v1:D:BTC:{T}", T + admision, T + admision)] * sellan
    assert _filas(tmp_path, "rechazo") == []


@pytest.mark.parametrize("admision, sale", [(900, "propuesta"), (901, "rechazo")])
def test_el_precio_de_una_regla_tambien_se_juzga_con_la_admision(tmp_path, monkeypatch, reloj, admision, sale):
    T = D0 + 8 * 3600
    reloj[0] = float(T + 20)
    v5 = _v5(T)
    v5["BTC"] = {t: (105.0,) * 4 for t in v5["BTC"]}
    _refresca(monkeypatch, reloj, T + admision, v5, _senal(T))
    _corre(tmp_path)
    f, = _filas(tmp_path)
    assert (f["tipo"], f["sello"]) == (sale, T + admision)
    assert sale == "propuesta" or f["motivo"].startswith("sin precio de 140 al sellar")


def test_reglas_tras_el_cruce_la_siguiente_corrida_sella_la_vela_nueva_una_vez(tmp_path, monkeypatch, reloj):
    T = D0 + 12 * 3600
    v5 = _v5(T + 900)
    v5["BTC"] = {t: (105.0,) * 4 for t in v5["BTC"]}
    entera = _senal(T)
    sin = {"BTC": {t: x for t, x in entera["BTC"].items() if t < T - H4}}  # refrescada antes del cierre
    reloj[0] = float(T - 10)
    _refresca(monkeypatch, reloj, T + 30, v5, sin)
    _corre(tmp_path)
    assert _filas(tmp_path) == []
    for s in (920, 1820):
        reloj[0] = float(T + s)
        _refresca(monkeypatch, reloj, T + s + 5, v5, entera)
        _corre(tmp_path)
    assert [(p["id"], p["sello"]) for p in _filas(tmp_path)] == [(f"regla:H:imp6:v1:D:BTC:{T}", T + 925)]


@pytest.mark.parametrize("admision, n", [(-1, 18), (0, 0), (1, 0), (30, 0)])
def test_rejilla_al_cruzar_la_medianoche_no_propone_el_dia_viejo(tmp_path, monkeypatch, reloj, admision, n):
    """Arranca a las 23:59:50 con la rejilla de anteayer aun sellable; si la admision cae ya en el dia siguiente, nada."""
    ayer = {a: {t: (100.0, 100.5, 99.5, 100.0) for t in range(D0 - 2 * 86400, D0 - 86400, H4)} for a in cli.vl.ACTIVOS}
    reloj[0] = float(D0 - 10)
    _refresca(monkeypatch, reloj, D0 + admision, _v5(D0 - 300), ayer)
    e = _corre(tmp_path, "diario")
    viejas = _filas(tmp_path, "propuesta")
    assert len(viejas) == n and len(e["rejilla_errores"]) == (0 if n else 3)
    assert all(p["id"].endswith("2027-01-13") and p["sello"] == D0 + admision for p in viejas)
    # la corrida de las 00:07Z, ya con las velas del dia que cerro: 18 mas, ninguna repetida
    for a in ayer:
        ayer[a].update({t: (100.0, 100.5, 99.5, 100.0) for t in range(D0 - 86400, D0, H4)})
    for s in (420, 800):
        reloj[0] = float(D0 + s)
        _refresca(monkeypatch, reloj, D0 + s + 10, _v5(D0 + 300), ayer)
        _corre(tmp_path, "diario")
    ids = [p["id"] for p in _filas(tmp_path, "propuesta")]
    assert len(ids) == len(set(ids)) == n + 18 and _filas(tmp_path, "rechazo") == []


def test_la_hora_de_arranque_se_lee_con_el_cerrojo(tmp_path, monkeypatch, reloj):
    """La corrida que tenia el cerrojo sello con su admision, posterior al arranque de esta: el libro no admite volver."""
    L = lb.Libro(str(tmp_path / "entradas.jsonl"))
    vieja = fu.propuesta("fable", "fable:v", "SOL", 1, "mercado", 100.0, 97.0, 106.0, B, 600, B - 3000, "x")
    L.anade("propuesta", vieja, B + 200)
    real = cli.fcntl.flock

    def espera(f, modo):
        if str(getattr(f, "name", "")).endswith(".corrida"):
            reloj[0] = float(B + 210)
        return real(f, modo)
    monkeypatch.setattr(cli.fcntl, "flock", espera)
    _refresca(monkeypatch, reloj, B + 220, _v5(B))
    assert _corre(tmp_path)["resueltas"] == 1 and _filas(tmp_path)[-1]["t"] == B + 210


def test_un_reloj_que_retrocede_no_sella_antes_del_arranque(tmp_path, monkeypatch, reloj):
    _deja(tmp_path, "p.json", _cruda())
    _refresca(monkeypatch, reloj, B - 50, _v5(B))
    _corre(tmp_path)
    assert _filas(tmp_path, "propuesta")[0]["sello"] == B + 20


def test_con_ahora_el_reloj_esta_parado(tmp_path, monkeypatch):
    def no():
        raise AssertionError("con --ahora no se lee el reloj")
    monkeypatch.setattr(cli.time, "time", no)
    monkeypatch.setenv("DIARIO_PRUEBA", "1")
    monkeypatch.setattr(cli, "refresca", lambda *a: (_v5(B), {}))
    _deja(tmp_path, "p.json", _cruda())
    assert cli.main(["cuarto", "--dir", str(tmp_path), "--ahora", str(B + 20), "--sin-red", "--sin-entrega"]) == 0
    p, = _filas(tmp_path)
    assert p["sello"] == p["t"] == B + 20

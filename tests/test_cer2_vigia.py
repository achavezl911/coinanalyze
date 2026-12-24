"""CER-2 · lo que nadie miraba en 143: un check que lleva noches sin medir (F5), las dos copias diarias de lo que 140 poda y la hora
(F9). Nucleo puro con reloj plantado y tablas escritas con el formato de tools/verify_noche.py."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from test_vigia143_unidades import AHORA, _srv, _tim, juzga, respuesta, v

ROOT = Path(__file__).resolve().parents[1]
VN = v._hermano("verify_noche")
K, KEY = "K109-lo-pintado-es-lo-servido", "sin_medir:K109-lo-pintado-es-lo-servido"
MUDO = (K, "NOMED", "NO MEDIDO: K109 · (vista) SIN VISTA")


def _noche(d: Path, dia: str, *filas, rc="1", hora="06:20", nombre="") -> Path:
    d.mkdir(exist_ok=True, parents=True)
    ini = f"{dia}T{hora}:00Z"
    fin = f"{datetime.fromisoformat(ini) + timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}"
    salida = "".join(f"{c:<22} {e:<5} {m}\n" for c, e, m in (("K04-huecos", "VERDE", "ok"), *filas))
    f = d / f"verify-{dia}{nombre}.tsv"
    f.write_text(VN.tabla({"fecha": dia, "inicio": ini, "fin": fin, "rc": rc}, "ok rc=1", salida.encode(), b""))
    return f


def _juzga(d: Path, explicados=None, notificados=None):
    return v.sin_medir(v.lee_noches(d), explicados or {}, notificados or {})


# ---- tres noches sin medir ----
def test_dos_noches_callan_y_tres_avisan_con_lo_que_dijo(tmp_path):
    for dia in ("2026-12-22", "2026-12-23"):
        _noche(tmp_path, dia, MUDO)
    assert _juzga(tmp_path) == ({}, {})
    _noche(tmp_path, "2026-12-24", MUDO)
    mal, sj = _juzga(tmp_path)
    assert list(mal) == [KEY] and sj == {}
    assert "3 noches seguidas sin medir (de la del 2026-12-22 a la del 2026-12-24)" in mal[KEY] and "SIN VISTA" in mal[KEY]
    _noche(tmp_path, "2026-12-21", MUDO)
    assert "lleva 4 noches" in _juzga(tmp_path)[0][KEY]


def test_una_noche_que_midio_en_medio_corta_la_racha_y_medir_la_resuelve(tmp_path):
    for dia, e in (("2026-12-21", "NOMED"), ("2026-12-22", "NOMED"), ("2026-12-23", "ROJO"), ("2026-12-24", "NOMED"), ("2026-12-25", "NOMED")):
        _noche(tmp_path, dia, (K, e, "x"))
    assert _juzga(tmp_path) == ({}, {})
    _noche(tmp_path, "2026-12-26", MUDO)
    avisado = _juzga(tmp_path)[0]
    assert KEY in avisado
    _noche(tmp_path, "2026-12-27", (K, "VERDE", "bien"))
    mal, sj = _juzga(tmp_path, notificados=avisado)
    assert v.transicion(avisado, mal, frozenset(sj)) == ({}, [KEY])


def test_sin_ocasion_no_cuenta_y_lo_dicen_asi_k92_y_k128(tmp_path):
    for dia in ("2026-12-22", "2026-12-23", "2026-12-24"):
        _noche(tmp_path, dia, ("K128-despliegue-sin-hueco", "NOMED", "SIN OCASION: se reiniciaron ambos colectores"), MUDO)
    assert list(_juzga(tmp_path)[0]) == [KEY]


def test_explicado_hasta_su_fecha_y_al_caducar_avisa(tmp_path):
    for dia in ("2026-12-22", "2026-12-23", "2026-12-24"):
        _noche(tmp_path, dia, MUDO)
    f = tmp_path / "lista.tsv"
    f.write_text(f"# nota\n\n{K}\tCER2\t2026-12-24\tla vista\nK04-huecos\t2026-12-24\n{K}\tCER2\t24-12-2026\tmala\n{K}\tCER2\t2026-12-20\tvieja\n")
    explicados, malas = v.lee_explicados(f)
    assert explicados == {K: [date(2026, 12, 24), date(2026, 12, 20)]} and malas == [4, 5]
    mal, sj = _juzga(tmp_path, explicados)
    assert mal == {} and "explicado hasta la del 2026-12-24" in sj[KEY]
    assert v.transicion({KEY: "avisado"}, mal, frozenset(sj)) == ({}, [])  # explicarlo no es resolverlo
    _noche(tmp_path, "2026-12-25", MUDO)
    assert "su explicacion caduco con la del 2026-12-24" in _juzga(tmp_path, explicados)[0][KEY]
    assert v.lee_explicados(tmp_path / "no-hay.tsv") == ({}, [])


def test_las_noches_que_faltan_las_repetidas_y_las_desordenadas(tmp_path):
    h, r = tmp_path / "h", tmp_path / "r"
    _noche(h, "2026-12-24", MUDO)
    _noche(h, "2026-12-20", MUDO)
    _noche(h, "2026-12-22", MUDO)
    _noche(r, "2026-12-23", rc="ARBOL")  # no corrio nada: ni mide ni cuenta
    assert [t["cab"]["fecha"] for t in v.lee_noches(h, r, tmp_path / "no-hay")] == ["2026-12-24", "2026-12-22", "2026-12-20"]
    assert KEY in v.sin_medir(v.lee_noches(h, r), {}, {})[0]
    _noche(h, "2026-12-24", (K, "VERDE", "a mano"), hora="15:00", nombre="-1500")  # la de despues manda
    assert v.sin_medir(v.lee_noches(h, r), {}, {})[0] == {}


def test_una_noche_cortada_no_tapa_ni_culpa_al_check_que_no_llego_a_correr(tmp_path):
    for dia in ("2026-12-21", "2026-12-22", "2026-12-24"):
        _noche(tmp_path, dia, MUDO)
    _noche(tmp_path, "2026-12-23", rc="124")
    mal, _ = _juzga(tmp_path)
    assert "lleva 3 noches" in mal[KEY]
    _noche(tmp_path, "2026-12-23", rc="1")  # entera y sin el check: aun no existia, o se quito
    assert _juzga(tmp_path)[0] == {}


def test_sin_tablas_no_se_da_por_resuelto(tmp_path):
    mal, sj = _juzga(tmp_path, notificados={KEY: "x", "verify_noche": "y"})
    assert mal == {} and set(sj) == {KEY}


def test_main_avisa_una_vez_de_los_mudos(tmp_path, monkeypatch, capsys):
    noche = tmp_path / "noche"
    for dia in ("2026-12-22", "2026-12-23", "2026-12-24"):
        _noche(noche, dia, MUDO)
    lista = tmp_path / "lista.tsv"
    lista.write_text("una linea rota\n")
    monkeypatch.setattr(v, "NOMED_EXPLICADOS", lista)
    monkeypatch.setattr(v, "lee_reloj", lambda: 2.5)
    enviado = []
    monkeypatch.setattr(v, "envia", lambda _t, _c, texto, _b: enviado.append(texto) or True)
    monkeypatch.setattr(v, "lee_arranque", lambda _a: ("nodo/1", _a - timedelta(days=3)))
    args = ["--serie", str(tmp_path / "s"), "--estado", str(tmp_path / "estado.json"), "--copia-fuera", str(tmp_path / "c"), "--noche", str(noche),
            "--noche-root", str(tmp_path / "r"), "--repo", str(tmp_path / "no"), "--unidades", str(tmp_path / "f")]
    ahora = datetime(2026, 12, 24, 12, tzinfo=UTC)
    assert v.main(args, ahora, {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"}) == 0
    assert v.main(args, ahora, {"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"}) == 0
    assert len(enviado) == 1 and enviado[0].count("- sin_medir:K109") == 1 and "- reloj: " in enviado[0], enviado
    assert {KEY, "reloj"} <= set(json.loads((tmp_path / "estado.json").read_text())["notificados"])
    assert "CAUSA=VIGIA143_NOMED_EXPLICADOS" in capsys.readouterr().out


def test_la_lista_del_repo_se_entiende_y_nombra_checks_que_existen():
    explicados, malas = v.lee_explicados(v.NOMED_EXPLICADOS)
    assert v.NOMED_EXPLICADOS == ROOT / "harness/checks/nomed-explicados.tsv" and malas == []
    assert not [c for c in explicados if not (ROOT / "harness/checks" / f"{c}.sh").exists()]


# ---- las dos copias diarias de lo que 140 poda ----
@pytest.mark.parametrize("u", ["coin-copia-dato", "coin-liq-evento"])
def test_las_dos_copias_diarias_se_vigilan(u):
    c, fk, vk = u.replace("-", "_"), f"unidad_fallo:{u}", f"unidad_vieja:{u}"
    no_esta = (_srv(carga="not-found"), _tim(None, estado="inactive", carga="not-found"))
    p, sj, _ = juzga(AHORA, respuesta(**{c: no_esta}))
    assert set(p) == {vk} and "instala.sh" in p[vk] and set(sj) == {fk}
    hace = AHORA - timedelta(minutes=11)  # falla
    assert fk in juzga(AHORA, respuesta(**{c: _srv("failed", "exit-code", hace, hace)}))[0]
    tope = timedelta(hours=49, minutes=1)
    for edad, salta in ((tope, False), (tope + timedelta(seconds=1), True)):
        fin = AHORA - edad
        assert (vk in juzga(AHORA, respuesta(**{c: _srv(fin=fin, inicio=fin)}))[0]) is salta, edad


# ---- la hora ----
@pytest.mark.parametrize(("leido", "arranco", "mal", "sj"), [
    (0.13, 60, False, False), (2.0, 60, False, False), (2.000001, 60, True, False), (16.0, 60, True, False),
    (16.0, 9, False, True), (16.0, 10, True, False), (16.0, None, True, False), ("no puedo", 60, False, True)])
def test_el_reloj_avisa_por_encima_de_dos_segundos(leido, arranco, mal, sj):
    a = None if arranco is None else AHORA - timedelta(minutes=arranco)
    p, s = v.reloj(AHORA, leido, a)
    assert (set(p) == {"reloj"}) is mal and (set(s) == {"reloj"}) is sj


def test_el_reloj_del_nucleo_se_lee_sin_permisos_y_sin_tocarlo(monkeypatch):
    x = v.lee_reloj()
    assert isinstance(x, float) and 0 <= x <= 16.1
    monkeypatch.setattr(v.ctypes, "CDLL", lambda *_a, **_k: object())
    assert "no puedo leer el reloj" in v.lee_reloj()


def test_el_reloj_es_el_maxerror_y_no_el_campo_de_al_lado(monkeypatch):
    """struct timex: modes, offset, freq, maxerror, esterror. El esterror tambien va en microsegundos y suele ser mucho menor."""
    class Nucleo:
        def __init__(self, *_a, **_k):
            pass

        def adjtimex(self, t):
            assert t[0] == 0  # sin modos: solo se lee
            t[1], t[2], t[3], t[4] = 11, 22, 3_500_000, 44
            return 0

    monkeypatch.setattr(v.ctypes, "CDLL", Nucleo)
    assert v.lee_reloj() == 3.5

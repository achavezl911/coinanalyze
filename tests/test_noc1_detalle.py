"""NOC-1 · La noche de verify deja lo que dijo cada check que no salio VERDE: harness/bin/verify lo recoge en crudo y
tools/verify_noche.py lo filtra, lo recorta y lo guarda junto a la tabla. Corre el verify DE VERDAD con checks de mentira."""

from __future__ import annotations

import errno
import fcntl
import os
import random
import re
import shutil
import signal
import string
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_verify_noche import ROOT, _main, _para_el_reloj, _tablas, _x, vn

VERIFY = ROOT / "harness/bin/verify"


@pytest.fixture
def srv(tmp_path, monkeypatch):
    _para_el_reloj(monkeypatch)
    s = tmp_path / "srv"
    for d in ("bin", "checks", "estado"):
        (s / "harness" / d).mkdir(parents=True)
    shutil.copy(VERIFY, s / "harness/bin/verify")
    monkeypatch.setenv("VERIFY_HARNESS", str(s / "harness"))
    return s


def _check(srv: Path, nombre: str, cuerpo: str) -> None:
    _x(srv / f"harness/checks/{nombre}.sh", f"#!/bin/sh\n{cuerpo}\n")


def _python(srv: Path, nombre: str, cuerpo: str) -> None:
    _x(srv / f"harness/checks/{nombre}.sh", f"#!{sys.executable}\nimport sys\n{cuerpo}\n")


def _detalles(srv: Path) -> dict[str, str]:
    d = srv / "harness/estado/noche/detalle"
    return {p.name.split(".", 1)[1]: p.read_text(encoding="utf-8") for p in sorted(d.iterdir())} if d.is_dir() else {}


def _sin_crudo(srv: Path) -> bool:
    return not list(srv.parent.glob("detalle-*"))


def test_un_fichero_por_cada_rojo_y_nomed_con_sus_cifras_y_ninguno_por_los_verdes(srv, capsys):
    _check(srv, "K01-verde", "echo bien; echo secundaria")
    _check(srv, "K02-rojo", "echo 'ROJO primera'; echo '   · (V) la segunda'; echo a-error >&2; sleep 1; exit 1")
    _check(srv, "K03-nomed", "echo 'NO MEDIDO: canal'; echo por que; exit 2")
    _check(srv, "K04-raro", "echo muerto; exit 77")
    _check(srv, "K05-callado", "exit 1")
    _check(srv, "K06-sin-bit", "echo nunca")
    (srv / "harness/checks/K06-sin-bit.sh").chmod(0o644)
    (srv / "harness/checks/K07-roto.sh").symlink_to("no-existe")
    (srv / "harness/checks/K08-viejo.sh.bak").write_text("x")
    (srv / "harness/checks/sub").mkdir()
    (srv / "harness/checks/sub/K09-hondo.sh").write_text("x")
    assert _main(srv) == 0
    [t] = _tablas(srv)
    hoy = f"{datetime.now(UTC):%Y-%m-%d}"
    d = _detalles(srv)
    filas = {f[0]: f for f in vn.lee_tabla(t.read_text(encoding="utf-8"))["filas"]}
    assert sorted(d) == sorted(f"{i}.txt" for i, f in filas.items() if f[1] != "VERDE") and len(d) == 8 and len(filas) == 9
    cab, cuerpo = d["K02-rojo.txt"].split("\n", 1)
    assert cuerpo == "ROJO primera\n   · (V) la segunda\na-error\n"
    campos = dict(x.split("=", 1) for x in cab.removeprefix(vn.FIRMA).split())
    assert (campos["check"], campos["estado"], campos["rc"]) == ("K02-rojo", "ROJO", "1")
    assert campos["segundos"] == filas["K02-rojo"][2] and int(campos["segundos"]) >= 1 and campos["fecha"].startswith(hoy)
    assert all(float(x) >= 0 for x in campos["carga1"].split("/")) and campos["carga1"].count("/") == 1
    assert " estado=NOMED rc=2 " in d["K03-nomed.txt"] and d["K03-nomed.txt"].endswith("\nNO MEDIDO: canal\npor que\n")
    assert " estado=ROJO rc=77 " in d["K04-raro.txt"] and " estado=ROJO rc=1 " in d["K05-callado.txt"]
    for n in ("K06-sin-bit", "K07-roto", "K08-viejo.sh.bak", "K09-hondo.sh"):  # no corrieron: el motivo entero de la fila
        assert " estado=NOMED rc=- segundos=- carga1=-/- " in d[f"{n}.txt"]
        assert d[f"{n}.txt"].split("\n")[1] == filas[n][3]
    carpeta = srv / "harness/estado/noche/detalle"
    assert {p.stat().st_mode & 0o777 for p in carpeta.iterdir()} == {0o640} and _sin_crudo(srv)
    assert {p.name for p in carpeta.iterdir()} == {f"verify-{hoy}.{n}" for n in d}
    assert "# detalle" not in t.read_text(encoding="utf-8")
    # la orden que lo escribe: por el numero o por el nombre entero; con la noche o sin ella
    capsys.readouterr()
    for pide in (["K02"], ["K02-rojo"], ["K02", "--noche", hoy]):
        assert vn.main(["--srv", str(srv), "--detalle", *pide]) == 0
        assert capsys.readouterr().out == d["K02-rojo.txt"]
    for pide in (["K01"], ["K0"], ["K02", "--noche", "2020-01-01"]):
        assert vn.main(["--srv", str(srv), "--detalle", *pide]) == 1
        assert capsys.readouterr().out == ""


def test_la_orden_da_la_ultima_noche_que_tiene_algo_de_ese_check_y_las_dos_corridas_de_un_dia(srv, capsys):
    _check(srv, "K01-a", "echo corrida; exit 1")
    _check(srv, "K01b-b", "echo de otro; exit 1")
    assert _main(srv) == 0 and _main(srv) == 0
    d = srv / "harness/estado/noche/detalle"
    ayer = f"{datetime.now(UTC) - timedelta(days=1):%Y-%m-%d}"
    (d / f"verify-{ayer}.K01-a.txt").write_text(f"{vn.FIRMA}check=K01-a\nla de ayer\n")
    capsys.readouterr()
    assert vn.main(["--srv", str(srv), "--detalle", "K01"]) == 0
    sale = capsys.readouterr().out
    assert sale.count("\ncorrida\n") == 2 and "de otro" not in sale and "la de ayer" not in sale
    assert vn.main(["--srv", str(srv), "--detalle", "K01", "--noche", ayer]) == 0
    assert capsys.readouterr().out.endswith("la de ayer\n")


@pytest.mark.parametrize("verdes", [True, False])
def test_la_tabla_y_las_lineas_de_verify_son_las_de_antes(srv, monkeypatch, verdes):
    """Con y sin VERIFY_DETALLE, verify escribe lo mismo, byte a byte; y con todo verde no se crea ningun fichero."""
    _check(srv, "K01-a", "printf 'uno\\tdos \\303\\261\\nresto\\n'")
    _python(srv, "K02-b", "sys.stdout.buffer.write(b'\\xff\\xfe raro \\x1b[31m' + b'z' * 90 + b'\\nmas\\n')")
    if not verdes:
        _check(srv, "K03-c", "echo; echo la primera linea va en blanco; exit 1")
        _python(srv, "K04-d", "sys.stdout.buffer.write(b'a\\0b\\xc3'); sys.exit(2)")
        _check(srv, "K05-e", "echo nada >&2; kill -9 $$")
    salen = []
    for detalle in (None, str(srv.parent / "crudo"), "/no/existe"):
        (srv.parent / "crudo").mkdir(exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k != "VERIFY_DETALLE"} | ({"VERIFY_DETALLE": detalle} if detalle else {})
        r = subprocess.run([srv / "harness/bin/verify"], env=env, capture_output=True, check=False)
        salen.append((r.returncode, r.stdout, r.stderr))
    assert salen[0] == salen[1] == salen[2] and salen[0][0] == (0 if verdes else 1)
    assert len(list((srv.parent / "crudo").iterdir())) == (0 if verdes else 3)
    assert _main(srv) == 0
    [t] = _tablas(srv)
    cuerpo = [x for x in t.read_text(encoding="utf-8").splitlines() if not x.startswith("# verify-noche ")]
    assert not any(x.startswith("# detalle") for x in cuerpo)
    if verdes:
        cuerpo = [re.sub(r"\tVERDE\t\d+\t", "\tVERDE\tN\t", x) for x in cuerpo]  # los segundos son de la maquina
        assert cuerpo == ["K01-a\tVERDE\tN\tuno dos ñ", "K02-b\tVERDE\tN\t�� raro \x1b[31m" + "z" * 57, cuerpo[2],
                          "# resumen 2 0 0"] and cuerpo[2].startswith("# 2 VERDE   0 ROJO   0 NOMED")
        assert _detalles(srv) == {}


def test_un_check_que_llama_a_otro_verify_no_mezcla_los_suyos(srv):
    _check(srv, "K01-control", 'echo "[${VERIFY_DETALLE-sin ella}]"; exit 1')
    assert _main(srv) == 0
    assert _detalles(srv)["K01-control.txt"].endswith("\n[sin ella]\n")


def test_cinco_megas_se_quedan_en_200_kb_con_el_principio_el_final_y_lo_que_falta(srv):
    _python(srv, "K01-grande", "sys.stdout.write('EMPIEZA\\n' + 'ñ' * 39 + '\\n' + ('x' * 79 + '\\n') * 65536 + 'ACABA\\n'); sys.exit(1)")
    assert _main(srv) == 0
    [f] = (srv / "harness/estado/noche/detalle").iterdir()
    datos = f.read_bytes()
    assert vn.DETALLE_MAX == 204800 and 204700 < len(datos) <= vn.DETALLE_MAX
    texto = datos.decode("utf-8")
    assert texto.split("\n")[1] == "EMPIEZA" and texto.endswith("\nACABA\n")
    [aviso] = [x for x in texto.split("\n") if "cortado" in x]
    falta, total = (int(x) for x in aviso.replace("[... cortado: faltan ", "").replace(" bytes ...]", "").split(" de "))
    entero = 8 + 79 + 80 * 65536 + 6
    guardado = len(datos) - len((texto.split("\n")[0] + "\n").encode()) - len(aviso.encode()) - 2
    assert total == entero and guardado == entero - falta


@pytest.mark.parametrize("de_mas", [0, 1])
def test_el_borde_del_corte_y_un_signo_de_dos_bytes_en_el_borde(de_mas):
    cabeza = "c" * 99 + "\n"
    cuerpo = "ñ" * 2450 + "a" * de_mas
    sale = vn.recorta(cabeza, cuerpo, 5000)
    assert (sale == (cabeza + cuerpo).encode()) == (de_mas == 0) and len(sale) <= 5000
    assert sale.decode("utf-8").startswith(cabeza) and ("cortado" in sale.decode()) == bool(de_mas)


def test_lo_que_no_es_utf8_y_los_signos_de_control_se_escriben(srv):
    _python(srv, "K01-bytes", "sys.stdout.buffer.write(b'\\xff\\xfe\\xc3 \\xc3\\xb1\\x1b[2J\\r\\nfin\\ty\\x07\\n'); sys.exit(1)")
    assert _main(srv) == 0
    assert _detalles(srv)["K01-bytes.txt"].split("\n", 1)[1] == "\\xff\\xfe\\xc3 ñ\\x1b[2J\nfin\ty\\x07\n"


def test_uno_que_se_pasa_de_su_tope_deja_lo_que_llego_a_decir(srv, monkeypatch):
    monkeypatch.setenv("VERIFY_TIMEOUT", "1")
    _check(srv, "K01-colgado", "echo 'iba por la vista 3'; exec sleep 30")
    assert _main(srv) == 0
    texto = _detalles(srv)["K01-colgado.txt"]
    assert " estado=NOMED rc=124 " in texto
    assert texto.split("\n")[1:] == ["(verify lo mato a los 1 s; lo que llego a decir)", "iba por la vista 3", ""]
    [t] = _tablas(srv)
    assert vn.lee_tabla(t.read_text(encoding="utf-8"))["filas"][0][3].startswith("agoto el tope de 1 s y se le mato")


def test_si_la_noche_llega_a_su_tope_quedan_los_que_ya_habian_acabado(srv):
    _check(srv, "K01-rojo", "echo rojo; exit 1")
    _check(srv, "K02-eterno", "exec sleep 60")
    assert _main(srv, "--tope", "2") == 0
    assert list(_detalles(srv)) == ["K01-rojo.txt"] and _sin_crudo(srv)
    texto = _tablas(srv)[0].read_text(encoding="utf-8")
    assert texto.splitlines()[1] == "# tope de 2 s: verify se mato a medias"


# ------------------------------------------------------------------------------------------------ los secretos
def _al_azar(n: int, de: str = string.ascii_letters + string.digits) -> str:
    return "aB3" + "".join(random.Random(n).choices(de, k=n - 3))


# Cada uno, su linea (hecha aqui: con su forma escrita, el respaldo de las libretas se para) y lo que no puede quedar.
V = _al_azar(24)
SECRETOS = {
    "clave privada": ("-----BEGIN RSA PRIVATE " + f"KEY-----\nMIIE{V}\n{V[::-1]}\n-----END RSA PRIVATE " + "KEY-----", (V, V[::-1])),
    "token de GitHub": ("gh" + f"p_{V}", (V,)),
    "token de GitHub ": ("github" + f"_pat_{V}", (V,)),
    "token de GitHub  ": ("gh" + f"o_{V}", (V,)),
    "clave de AWS": ("AK" + "IA" + "Z9" * 8, ("Z9" * 8,)),
    "clave de una API de modelos": ("sk" + f"-ant-{V}", (V,)),
    "clave de una API de modelos ": ("sk" + f"-{V}", (V,)),
    "URL con contrasena": (f"postgresql://ana:{V}@10.0.0.1/x", (V,)),
    "cabecera de autorizacion": ("> Authori" + f"zation: Bearer {V}", (V,)),
    "llave de un bot": ("12345678:" + _al_azar(35), (_al_azar(35),)),
    "linea de netrc": ("pass" + f"word {V}", (V,)),
    "valor de una credencial": ('"api' + f'_key": "{V}"', (V,)),
    "valor de una credencial ": ("PG" + f"PASSWORD={V}", (V,)),
}


@pytest.mark.parametrize("clase", SECRETOS)
def test_una_linea_sospechosa_se_cambia_por_su_clase_y_las_de_al_lado_quedan(srv, clase):
    linea, valores = SECRETOS[clase]
    (srv / "dice").write_text(f"ROJO algo\n{linea}\notra linea\n")
    _check(srv, "K01-habla", f"cat '{srv}/dice'; exit 1")
    assert _main(srv) == 0
    texto = _detalles(srv)["K01-habla.txt"]
    assert texto.split("\n")[1:] == ["ROJO algo", f"[linea oculta: {clase.strip()}]", "otra linea", ""]
    for p in srv.parent.rglob("*"):  # ni ahi ni en ningun otro sitio de la noche
        if p.is_file() and p != srv / "dice":
            assert not any(v.encode() in p.read_bytes() for v in valores), p


def test_un_secreto_partido_por_el_corte_o_con_bytes_raros_al_lado_tampoco_queda(srv):
    v = _al_azar(300)
    _python(srv, "K01-corte", f"sys.stdout.write('x' * 102300 + ' tok' + 'en={v} ' + 'y' * 200000); sys.exit(1)")
    _python(srv, "K02-nulos", f"sys.stdout.buffer.write(b'\\0\\xff tok' + b'en={v}\\0\\n'); sys.exit(1)")
    assert _main(srv) == 0
    for texto in _detalles(srv).values():
        assert texto.split("\n")[1:] == ["[linea oculta: valor de una credencial]", ""]


def test_una_clave_privada_sin_su_final_se_tapa_hasta_el_final():
    texto = "a\n-----BEGIN PRIVATE " + "KEY-----\nMIIE\nresto"
    assert vn.tapa(texto, {2}) == "a\n[linea oculta: clave privada]"


def test_si_no_se_puede_filtrar_no_se_guarda_y_la_tabla_lo_dice(srv, monkeypatch, tmp_path):
    _check(srv, "K01-rojo", "echo no-debe-quedar; exit 1")
    for n, cuerpo in enumerate(("exit 2", "sleep 5", "exit 1", None)):
        falso = tmp_path / f"filtro{n}"
        if cuerpo:
            _x(falso, f"#!/bin/bash\n{cuerpo}\n")
        monkeypatch.setattr(vn, "FILTRO", falso)
        monkeypatch.setattr(vn, "FILTRO_TOPE", 1)
        assert _main(srv) == 0
        [t], [dicho] = _tablas(srv), _detalles(srv).values()
        assert "# detalle: K01-rojo no se pudo pasar por busca-secretos y no se guardo lo que dijo\n" in t.read_text()
        assert dicho.split("\n")[1:] == ["[no se guarda: no se pudo mirar si llevaba un secreto]", ""] and _sin_crudo(srv)
        shutil.rmtree(srv / "harness/estado/noche")


# --------------------------------------------------------------------------- un secreto partido por saltos de linea (C3)
SALTOS = {"n": "\n", "rn": "\r\n", "r": "\r", "sangria": "\n        ", "barra": "\n   | ", "mayor": "\r\n> ", "traza": "\n+ "}
PARTIBLES = [c for c in SECRETOS if c != "clave privada"]


def _legible(texto: str, valor: str) -> int:
    """Los signos del valor que se leen, sumando todos sus trozos de 4 o mas."""
    visto = set()
    for i in range(len(valor) - 3):
        if valor[i:i + 4] in texto:
            visto |= {i, i + 1, i + 2, i + 3}
    return len(visto)


def _partido(clase: str, donde: str, salto: str) -> str:
    linea, (v, *_) = SECRETOS[clase]
    i = len(linea.split(v)[0]) if v in linea else linea.index(":") + 1
    n = len(linea) - i
    cortes = {"medio": [i + n // 2], "tras el nombre": [i], "en tres": [i + n // 3, i + 2 * n // 3], "nombre y valor": [i, i + n // 2]}[donde]
    trozos = [linea[a:b] for a, b in zip([0, *cortes], [*cortes, len(linea)], strict=True)]
    return salto.join([trozos[0].rstrip(), *trozos[1:]])


@pytest.mark.parametrize("salto", SALTOS)
def test_un_secreto_partido_en_dos_o_tres_lineas_deja_ver_doce_signos_como_mucho(srv, salto):
    casos = {}
    for i, (clase, donde) in enumerate((c, d) for c in PARTIBLES for d in ("medio", "tras el nombre", "en tres", "nombre y valor")):
        casos[f"K{i:02}-partido"] = clase, donde
        (srv / f"dice{i:02}").write_bytes(f"ROJO algo pasa\n{_partido(clase, donde, SALTOS[salto])}\notra linea\n".encode())
        _check(srv, f"K{i:02}-partido", f"cat '{srv}/dice{i:02}'; exit 1")
    assert _main(srv) == 0
    d = _detalles(srv)
    assert len(d) == len(casos) == 48
    for k, (clase, donde) in casos.items():
        linea = SECRETOS[clase][0]
        valor = SECRETOS[clase][1][0] if SECRETOS[clase][1][0] in linea else linea.split(":")[1]  # el del bot es otro azar
        texto = d[f"{k}.txt"].split("\n", 1)[1]
        assert texto.startswith("ROJO algo pasa\n[linea oculta: ") and texto.endswith("\notra linea\n"), (clase, donde)
        assert _legible(texto, valor) <= vn.LEGIBLE == 12, (clase, donde)


def test_un_volcado_doblado_a_cualquier_ancho_no_deja_ver_ninguno_de_los_que_lleva(tmp_path):
    largo, corto = _al_azar(90), _al_azar(36)
    v = {"a": corto[::-1], "b": largo, "c": corto, "d": largo[:40][::-1]}
    linea = ('{"x": 1, "gh": "' + "gh" + f'p_{v["a"]}", "s": "' + "sk" + f'-ant-api03-{v["b"]}", "api' + f'_key": "{v["c"]}", "h": "Authori'
             + f'zation: Bearer {v["d"]}", "fin": 1}}')
    for ancho in range(18, 101):
        doblada = "\n".join(linea[i:i + ancho] for i in range(0, len(linea), ancho))
        sale = vn._filtra(f"ROJO\n{doblada}\nfin de la salida", tmp_path, lambda: 60)
        assert sale.startswith("ROJO\n") and sale.endswith("\nfin de la salida"), ancho
        assert {k: n for k, x in v.items() if (n := _legible(sale, x)) > vn.LEGIBLE} == {}, ancho


def test_partido_y_ademas_junto_al_corte_del_fichero_tampoco_se_ve(tmp_path):
    v, medio = _al_azar(36), (6000 - 100) // 2
    for trozo in (v[:18] + "\n" + v[18:], v[:12] + "\n    " + v[12:24] + "\n  | " + v[24:]):
        for borde in range(-50, 10, 5):
            for antes in (medio + borde, 9000 - medio + borde):
                cuerpo = ("z z z\n" * 1500)[:antes - 1] + "\n" + "gh" + f"p_{trozo}\n" + "z z z\n" * ((9000 - antes) // 6)
                sale = vn.recorta("", vn._filtra(cuerpo, tmp_path, lambda: 60), 6000).decode()
                assert "[... cortado: " in sale and _legible(sale, v) <= vn.LEGIBLE, (borde, antes)


def test_lo_que_dice_un_check_cualquiera_se_queda_como_estaba(tmp_path):
    """Tablas, huellas, rutas y frases que nombran una clave sin llevarla: ni una linea cambia."""
    huella = "0123456789abcdef" * 4
    texto = "\n".join((
        "ROJO  K999 (b) orderflow_celda 2026-12-04T22:00:00Z: el manifiesto dice", f"  sha256 {huella}", f"  y el fichero {huella[::-1]}",
        "   · BTCUSDT_PERP.A   1min   412 de 1440", "   · ETHUSDT_PERP.A   1min   1440 de 1440", "", "NO MEDIDO: gh no tiene token", "  TODO=1",
        "Traceback (most recent call last):", '  File "/srv/coinanalyze/harness/checks/K999.py", line 12, in <module>', "    raise SystemExit(2)",
        "falta la contrasena:", "https://127.0.0.1:8000/api/v1/salud", "+ psql -h 127.0.0.1", "+ exit 2", "a1b2c3d4e5f6a7b8", "c9d0e1f2a3b4c5d6"))
    assert vn._filtra(texto, tmp_path, lambda: 60) == texto


def test_una_linea_muy_larga_ni_se_atasca_ni_su_corte_hace_un_secreto(tmp_path):
    larga = "z " * 30 + ("pass" + "word " + "palabra " * 60)[:vn.TRAMO - 1] + "a"
    assert vn._filtra(f"ROJO\n{larga}\nfin", tmp_path, lambda: 60) == f"ROJO\n{larga}\nfin"

    def tarde(*_):
        raise AssertionError("atascado")

    antes = signal.signal(signal.SIGALRM, tarde)
    signal.alarm(20)
    try:  # el valor, de 300 KB y con su comilla, en la segunda linea
        sale = vn._filtra('"api' + '_key":\n"' + "aB3" * 100_000 + '"\nfin', tmp_path, lambda: 60)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, antes)
    assert sale == "[linea oculta: valor de una credencial]\n[linea oculta: valor de una credencial]\nfin"


def test_en_bloques_sale_lo_mismo_que_de_una_vez(tmp_path, monkeypatch):
    v = [_al_azar(36) for _ in range(6)]
    texto = "\n".join("linea " * (i % 3 + 1) + "\ngh" + f"p_{x[:12]}\n    {x[12:]}" for i, x in enumerate(v))
    entero = vn._filtra(texto, tmp_path, lambda: 60)
    monkeypatch.setattr(vn, "BLOQUE", 7)
    assert vn._filtra(texto, tmp_path, lambda: 60) == entero and entero.count("[linea oculta: token de GitHub]") == 12


@pytest.mark.parametrize("cual", [1, 2, 3])
def test_si_falla_una_sola_de_las_veces_que_se_filtra_no_se_guarda(srv, monkeypatch, tmp_path, cual):
    """La primera mira el texto; la segunda y la tercera, lo pegado."""
    _check(srv, "K01-rojo", "echo no-debe-quedar; echo ni-esto; exit 1")
    falso, veces = tmp_path / "filtro", tmp_path / "veces"
    _x(falso, f"#!/bin/bash\necho x >> '{veces}'\n[ $(wc -l < '{veces}') -ne {cual} ] || exit 2\n")
    monkeypatch.setattr(vn, "FILTRO", falso)
    assert _main(srv) == 0
    [t], [dicho] = _tablas(srv), _detalles(srv).values()
    assert veces.read_text() == "x\n" * cual and "# detalle: K01-rojo no se pudo pasar por busca-secretos" in t.read_text()
    assert dicho.split("\n")[1:] == ["[no se guarda: no se pudo mirar si llevaba un secreto]", ""]


def test_noche_sin_detalle_es_un_error_y_no_empieza_una_pasada(srv, capsys):
    _check(srv, "K01-rojo", f"touch '{srv}/corrio'; exit 1")
    with pytest.raises(SystemExit) as e:
        _main(srv, "--noche", "2026-12-24")
    assert e.value.code == 2 and "--detalle CHECK" in capsys.readouterr().err
    assert not (srv / "corrio").exists() and not _tablas(srv)


# ------------------------------------------------------------------------------------------------ el sitio
def test_dos_noches_a_la_vez_una_corre_y_la_otra_no_toca_nada(srv, capsys):
    _check(srv, "K01-rojo", "echo rojo; exit 1")
    with open(srv.parent / "lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert _main(srv) == 0 and "ya corre otra" in capsys.readouterr().out
        assert _detalles(srv) == {} and _sin_crudo(srv)
    assert _main(srv) == 0
    primera = _detalles(srv)
    assert _main(srv) == 0  # la segunda del dia lleva su hora en el nombre: no pisa los de la primera
    d = srv / "harness/estado/noche/detalle"
    assert len(list(d.iterdir())) == 2 and sorted(d.iterdir())[1].read_text() == primera["K01-rojo.txt"]


def test_se_guardan_30_noches_y_solo_se_borra_lo_propio(srv):
    d = srv / "harness/estado/noche/detalle"
    d.mkdir(parents=True)
    hoy = datetime.now(UTC)
    dia = {n: f"{hoy - timedelta(days=n):%Y-%m-%d}" for n in (0, 29, 30, 400)}
    propio = f"{vn.FIRMA}check=K1 estado=ROJO\nx\n"
    ajenos = {f"verify-{dia[400]}.K1.txt": "sin la primera linea de este programa\n", f"verify-{dia[400]}.tsv": propio,
              "notas.txt": propio, f"verify-{dia[400]}.K1.txt.bak": propio, f"otro-verify-{dia[400]}.K1.txt": propio}
    propios = {f"verify-{dia[30]}.K1-x.txt": False, f"verify-{dia[400]}-0620.K2.txt": False, f"verify-{dia[400]}.K9.txt.parcial": False,
               f"verify-{dia[29]}.K1-x.txt": True}
    for n in ajenos:
        (d / n).write_text(ajenos[n])
    for n in propios:
        (d / n).write_text(propio)
    fuera = srv / "fuera.txt"
    fuera.write_text(propio)
    (d / f"verify-{dia[400]}.K3.txt").symlink_to(fuera)
    (d / f"verify-{dia[400]}.K4.txt").mkdir()
    vieja = d.parent / f"verify-{dia[400]}.tsv"
    vieja.write_text("# verify-noche\n")
    _check(srv, "K01-verde", "echo bien")
    assert _main(srv) == 0
    quedan = {p.name for p in d.iterdir()}
    assert {n: n in quedan for n in propios} == propios
    assert quedan == set(ajenos) | {n for n, x in propios.items() if x} | {f"verify-{dia[400]}.K{k}.txt" for k in (3, 4)}
    assert fuera.exists() and vieja.exists()


@pytest.mark.parametrize("como", ["fichero", "modo", "enlace"])
def test_si_no_se_puede_escribir_la_carpeta_la_noche_sigue_y_la_tabla_lo_dice(srv, tmp_path, como):
    d = srv / "harness/estado/noche/detalle"
    d.parent.mkdir()
    if como == "fichero":
        d.write_text("x")
    elif como == "enlace":
        (tmp_path / "ajena").mkdir()
        d.symlink_to(tmp_path / "ajena")
    else:
        d.mkdir()
        d.chmod(0o777)
    _check(srv, "K01-rojo", "echo rojo; exit 1")
    assert _main(srv) == 0
    [t] = _tablas(srv)
    r = vn.lee_tabla(t.read_text(encoding="utf-8"))
    assert r["resumen"] == (0, 1, 0) and r["cab"]["rc"] == "1"
    assert t.read_text().splitlines()[1].startswith(f"# detalle: no se guardo ninguno, no puedo escribir en {d} (")
    assert _sin_crudo(srv) and not list((tmp_path / "ajena").iterdir() if como == "enlace" else [])


def test_sin_donde_recoger_el_crudo_la_noche_sigue_y_la_tabla_lo_dice(srv, monkeypatch):
    def lleno(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(vn.tempfile, "mkdtemp", lleno)
    _check(srv, "K01-rojo", "echo rojo; exit 1")
    assert _main(srv) == 0
    [t] = _tablas(srv)
    assert "# detalle: no se guardo ninguno, no hay donde recogerlo (OSError: No space left on device)" in t.read_text()
    assert vn.lee_tabla(t.read_text())["resumen"] == (0, 1, 0) and _detalles(srv) == {}


LLENO = """
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("vn", sys.argv[1])
vn = importlib.util.module_from_spec(spec); spec.loader.exec_module(vn)
os.environ["VERIFY_HARNESS"] = "/s/harness"
sys.exit(vn.main(["--srv", "/s", "--lock", "/run/x/lock", "--cwd", "/run/vacio", "--constancia", "/run/c", "--vista", "/no",
                  "--espera-max", "0"], arbol=lambda a, b: None))
"""


@pytest.mark.skipif(shutil.which("bwrap") is None, reason="sin bwrap no hay disco lleno de verdad")
@pytest.mark.parametrize(("kib", "quedan"), [(300, 1), (12, 0)])
def test_con_el_disco_lleno_de_verdad_la_tabla_sale_entera(srv, tmp_path, kib, quedan):
    """El disco del arnes, de `kib` KiB: con 300 cabe un detalle de los dos; con 12 no cabe ninguno."""
    for k in (1, 2):
        _python(srv, f"K0{k}-grande", "sys.stdout.write(('y' * 70 + '\\n') * 5000); sys.exit(1)")
    (tmp_path / "lleno.py").write_text(LLENO)
    copia = tmp_path / "sale"
    copia.mkdir()
    guion = (f"cp -a /o/harness/. /s/harness/ && {sys.executable} -I {tmp_path}/lleno.py {ROOT}/tools/verify_noche.py; rc=$?; "
             f"cp -r /s/harness/estado/noche/. {copia}/; exit $rc")
    raiz = ["bwrap", "--unshare-user", "--uid", "0", "--gid", "0", "--perms", "0755", "--tmpfs", "/"]
    for x in ("/usr", "/etc", "/home", "/bin", "/lib", "/lib64", "/sbin", "/opt"):
        if os.path.islink(x):
            raiz += ["--symlink", os.readlink(x), x]
        elif os.path.isdir(x):
            raiz += ["--ro-bind", x, x]
    raiz += ["--ro-bind", str(srv), "/o", "--ro-bind", str(ROOT), str(ROOT), "--proc", "/proc", "--dev", "/dev",
             "--bind", str(tmp_path), str(tmp_path), "--perms", "0755", "--dir", "/run", "--perms", "0755", "--dir", "/run/x", "--perms", "0755", "--dir",
             "/run/vacio", "--perms", "0755", "--dir", "/s", "--perms", "0755", "--dir", "/s/harness", "--size", str((kib + 12) * 1024),
             "--perms", "0755", "--tmpfs", "/s/harness/estado", "--chdir", "/run/vacio", "bash", "-c", guion]
    r = subprocess.run(raiz, capture_output=True, text=True, check=False, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    [t] = copia.glob("verify-*.tsv")
    texto = t.read_text(encoding="utf-8")
    assert vn.lee_tabla(texto)["resumen"] == (0, 2, 0) and texto.endswith("# resumen 0 2 0\n")
    assert texto.count("# detalle: no se guardo el de K0") == 2 - quedan and "No space left on device" in texto
    assert len(list((copia / "detalle").iterdir())) == quedan


def test_si_la_tabla_ya_no_cabe_el_detalle_le_deja_el_sitio(srv, monkeypatch):
    de_verdad, veces = vn._escribe, []

    def lleno(parcial, texto, *modo):
        if parcial.name.endswith(".tsv.parcial") and not veces:
            veces.append(1)
            parcial.write_text("a medias")
            raise OSError(errno.ENOSPC, "No space left on device")
        de_verdad(parcial, texto, *modo)
    monkeypatch.setattr(vn, "_escribe", lleno)
    _check(srv, "K01-rojo", "echo rojo; exit 1")
    assert _main(srv) == 0 and veces == [1]
    [t] = _tablas(srv)
    assert "# detalle: borrado el de esta noche, el disco lleno no dejaba escribir la tabla" in t.read_text()
    assert vn.lee_tabla(t.read_text())["resumen"] == (0, 1, 0) and _detalles(srv) == {}


def test_filtrar_cinco_megas_no_alarga_la_noche(srv):
    """Con 200 lineas que parecen algo: el filtro las mira una a una. Con muchas mas llega a su tope, y entonces no se guarda."""
    t0 = time.monotonic()
    assert len(vn._senaladas(("token: " + "a" * 40 + ("\n" + "z" * 79) * 330 + "\n") * 200, srv, vn.FILTRO_TOPE)) == 200
    assert time.monotonic() - t0 < vn.FILTRO_TOPE

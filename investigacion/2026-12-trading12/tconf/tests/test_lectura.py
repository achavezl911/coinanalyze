"""El protocolo: cuando se niega sin gastar, que sella y cuando, dos a la vez, un corte a la mitad, y un congelado nuevo. Con medidas de juguete."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

T = Path(__file__).resolve().parent
sys.path.insert(0, str(T))

import pasos as P  # noqa: E402

L1, HOY = P.L1, "2027-09-25"


@pytest.fixture
def caja(tmp_path):
    subprocess.run(["bash", str(T / "caja.sh"), str(tmp_path / "caja")], check=True)
    P.pon_lista(tmp_path / "caja", L1, [])
    (tmp_path / "s1").mkdir()
    for x in ("futuros_BTC_2027-03", "futuros_BTC_2027-06", "spot_BTC_2027-03", "spot_BTC_2027-06"):
        (tmp_path / f"s1/s1_{x}.npz").touch()
    return tmp_path / "caja"


def orden(caja, *argv, guion="juguete.py", espera=True, datos=None, **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("TFLU_")} | {"TCONF_DATOS": str(datos or caja / "datos"), "PYTHONDONTWRITEBYTECODE": "1", "TFLU_REJILLAS": str(caja.parent / "s1")} | env
    x = [sys.executable, str(T / guion), str(caja), *argv]
    if not espera:
        return subprocess.Popen(x, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    r = subprocess.run(x, env=e, capture_output=True, text=True)
    assert "Traceback" not in r.stderr, r.stderr
    return r


def lee(caja, hoy=HOY, **k):
    return orden(caja, hoy, "lee", L1, **k)


def sellos(caja) -> set[str]:
    d = caja / f"tconf/lecturas/{L1}"
    return ({f.name for f in d.iterdir()} if d.exists() else set()) | ({"LEIDO"} if (caja / "tfluc/preregistro/LEIDO.tsv").exists() else set())


def test_lee_una_vez_sella_y_cierra_tambien_confirma(caja):
    r = lee(caja, hoy="2027-09-23")
    assert r.returncode == 2 and "no toca" in r.stdout and not sellos(caja)
    r = lee(caja, HUECO="1")
    assert r.returncode == 0 and {"APERTURA.json", "CIERRE.json", "VEREDICTO.tsv", "TODOS-LOS-DIAS.tsv", "HUECOS.tsv", "MIRADA.tsv", "INSUMOS.tsv", "LEIDO"} <= sellos(caja)
    v = P.envuelto(caja, L1)
    assert len(v) == 32 and (v["efecto"] == 1).all() and (P.envuelto(caja, L1, "TODOS-LOS-DIAS")["efecto"] == 2).all()  # decide el de los huecos
    antes = (caja / f"tconf/lecturas/{L1}/VEREDICTO.tsv").read_bytes()
    r = lee(caja, HUECO="1")
    assert r.returncode == 3 and "no hay segunda" in r.stdout and (caja / f"tconf/lecturas/{L1}/VEREDICTO.tsv").read_bytes() == antes
    r = orden(caja, HOY, "confirma", "lee", L1, guion="lanza.py")
    assert r.returncode == 2 and "ya se hizo" in r.stdout


def test_la_cobertura_se_mide_con_los_huecos_puestos():
    sys.path.insert(0, str(T.parent / "scripts"))
    import envoltorio as E

    x = E.Lectura.__new__(E.Lectura)
    x.con, x.entera, x.hasta = Path("con"), Path("entera"), L1
    x.K = SimpleNamespace(cobertura=lambda base, fin: (base, fin))
    assert x.cobertura() == (Path("con/base"), L1)


def test_desde_cuando_se_podria_leer(tmp_path):
    sys.path.insert(0, str(T.parent / "scripts"))
    import envoltorio as E

    (tmp_path / "base").mkdir()
    a = E.H.minuto("2026-12-23")
    c = np.full(a + 275 * 1440, np.nan)
    c[: a + 100 * 1440] = 1  # han pasado 100 dias
    np.save(tmp_path / "base/BTC_c.npy", c)
    x = SimpleNamespace(con=tmp_path, a=a, z=len(c), e={"desde": "2026-12-23"}, fecha=L1, hasta=L1)
    n = pd.DataFrame([(500, 30, 30, 30), (10, 10, 30, 30), (29, 29, 30, 30), (0, 0, 30, 30), (500, 12, 30, 30)], columns=["n", "n_ef", "minimo_n", "minimo_n_ef"])
    n["llega"] = [True, False, False, False, False]
    r = E.desde_cuando(x, n)
    # 10 casos en 100 dias: 30 a los 300, el 2027-10-19, y la ventana acaba antes; 29 en 100 dias llegan de sobra; n_ef manda igual que n
    assert r[0] == L1 and r[1].startswith("2027-10-19, fuera") and r[2] == L1 and r[3] == "todavia no hay casos" and r[4] == L1


def test_una_celda_corta_para_la_lectura_entera_y_no_gasta(caja):
    r = lee(caja, CORTAS="C6,C18")
    assert r.returncode == 2 and "C6 (n 29" in r.stdout and "C18" in r.stdout and "espera la lectura entera" in r.stdout and not sellos(caja)
    assert "midiendo" not in r.stdout
    assert lee(caja).returncode == 0


def test_la_cobertura_y_la_lista_paran_sin_gastar(caja):
    r = lee(caja, COB="0.949")
    assert r.returncode == 2 and "SOL_oi" in r.stdout and not sellos(caja)
    x = caja.parent / "s1/s1_spot_BTC_2027-06.npz"
    x.unlink()
    r = lee(caja)
    assert r.returncode == 2 and "faltan los segundos de BTC de 2027-06" in r.stdout and not sellos(caja)
    x.touch()
    f = caja / f"tconf/huecos/{L1}.tsv"
    bien = f.read_text()
    f.write_text(bien.replace(f"2026-11-13\t{L1}", "2026-11-13\t2027-09-23", 1))
    r = lee(caja)
    assert r.returncode == 2 and "guardar en git" in r.stdout
    P.git(caja, "commit", "-qam", "otra")
    r = lee(caja)
    assert r.returncode == 2 and "revisado cinta" in r.stdout
    f.write_text(bien + "hueco\tcinta\tBTC\tbin_perp\t2027-02-01\t2027-02-02\t\n")
    assert "falta la fuente" in lee(caja).stdout
    f.unlink()
    r = lee(caja)
    assert r.returncode == 2 and "falta la lista" in r.stdout and not sellos(caja)


@pytest.mark.parametrize("que", ["scripts/e.py", "scripts/py.sh", "scripts/confirma.py", "preregistro/CONGELADO.tsv"])
def test_si_cambia_un_fichero_congelado_no_arranca_ninguna_orden(caja, que):
    with (caja / "tfluc" / que).open("a") as f:
        f.write("# otra cosa\n")
    P.git(caja, "commit", "-qam", "cambio")
    for o in ("mira", "lee"):
        r = orden(caja, HOY, o, L1)
        assert r.returncode == 2 and que in r.stdout and not sellos(caja)


def test_dos_a_la_vez(caja):
    a = lee(caja, espera=False, DUERME="6")
    while "midiendo" not in a.stdout.readline():
        assert a.poll() is None
    for o in ("lee", "mira"):  # mira tampoco: rehace la copia que lee esta usando
        r = orden(caja, HOY, o, L1)
        assert r.returncode == 2 and "en marcha" in r.stdout
    assert a.wait(60) == 0 and len((caja / "tfluc/preregistro/LEIDO.tsv").read_text().split("\n")) == 3


def test_un_corte_a_la_mitad_se_termina_con_los_mismos_bytes_o_no_se_termina(caja):
    r = lee(caja, MUERE="1")
    assert r.returncode == -9 and {"APERTURA.json", "LEIDO"} <= sellos(caja) and not {"CIERRE.json", "VEREDICTO.tsv"} & sellos(caja)
    utc = json.loads((caja / f"tconf/lecturas/{L1}/APERTURA.json").read_text())["utc"]
    assert orden(caja, HOY, "confirma", "lee", L1, guion="lanza.py").returncode == 2
    r = lee(caja, DATO="otro")
    assert r.returncode == 3 and "otros bytes (base_con_huecos)" in r.stdout and "midiendo" not in r.stdout
    P.pon_lista(caja, L1, [("precio", "BTC", "bin_perp", "2027-02-01", "2027-02-02")])
    r = lee(caja)
    assert r.returncode == 3 and "(lista)" in r.stdout
    P.pon_lista(caja, L1, [])
    r = lee(caja, hoy="2027-10-30")
    assert r.returncode == 0 and "Se termina la lectura abierta" in r.stdout and "CIERRE.json" in sellos(caja)
    assert json.loads((caja / f"tconf/lecturas/{L1}/APERTURA.json").read_text())["utc"] == utc
    assert len(pd.read_csv(caja / "tfluc/preregistro/LEIDO.tsv", sep="\t")) == 1


def test_un_corte_entre_los_dos_sellos_no_deja_la_puerta_abierta(caja):
    lee(caja, MUERE="1")
    shutil.rmtree(caja / "tconf/lecturas")
    (caja / "tfluc/preregistro/LEIDO.tsv").unlink()  # quedo solo el de la carpeta de datos
    assert lee(caja, DATO="otro").returncode == 3
    assert lee(caja).returncode == 0 and "LEIDO" in sellos(caja)


def test_desde_otro_arbol_con_los_mismos_datos_tampoco(caja, tmp_path):
    lee(caja, MUERE="1")
    otra = tmp_path / "otra"
    subprocess.run(["bash", str(T / "caja.sh"), str(otra)], check=True)
    P.pon_lista(otra, L1, [])
    r = lee(otra, datos=caja / "datos")
    assert r.returncode == 3 and "otro arbol" in r.stdout


def test_un_tflu_suelto_en_la_consola_no_cambia_la_lectura(caja):
    assert lee(caja, TFLU_MESES="2024-03", TFLU_FUTURO="2024-01-01,2025-01-01", TFLU_RARO="1").returncode == 0
    x = (caja / "datos" / L1 / "entorno.txt").read_text()
    assert "TFLU_MESES=2027-03,2027-06" in x and "TFLU_FUTURO=2026-12-23,2027-09-24" in x and "RARO" not in x and f"TFLU_LECTURA={L1}" in x


def test_un_congelado_nuevo_solo_cambia_el_fichero_del_estudio(caja):
    q = caja / "tfluc/preregistro/CONGELADO.tsv"
    q.write_text("".join(x for x in q.read_text().splitlines(True) if x.split("\t")[0] not in ("C11", "C12")))
    with (caja / "tfluc/scripts/e.py").open("a") as f:
        f.write("# cinta reparada\n")
    subprocess.run([sys.executable, str(caja / "tfluc/scripts/registra.py"), "congelado otra vez", "preregistro/CONGELADO.tsv", "scripts/e.py"], check=True)
    assert orden(caja, HOY, "mira", L1).returncode == 2  # el fichero del estudio aun es el viejo
    subprocess.run([sys.executable, str(caja / "tconf/scripts/estudio.py"), "sella"], check=True, stdout=subprocess.DEVNULL, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"})
    r = subprocess.run(["git", "-C", str(caja), "status", "--porcelain", "--", "tconf"], capture_output=True, text=True).stdout
    assert r.split() == ["M", "tconf/estudio/tfluc.json"]
    P.git(caja, "commit", "-qam", "congelado nuevo")
    assert lee(caja).returncode == 0 and len(P.envuelto(caja, L1)) == 30


def test_el_fichero_del_estudio_no_se_puede_separar_del_estudio(caja):
    f = caja / "tconf/estudio/tfluc.json"
    f.write_text(f.read_text().replace('"celda": "BTC 1d precio=medio", "signo": 1', '"celda": "BTC 1d precio=medio", "signo": -1'))
    P.git(caja, "commit", "-qam", "signo")
    r = lee(caja)
    assert r.returncode == 2 and "CONGELADO.tsv" in r.stdout and not sellos(caja)

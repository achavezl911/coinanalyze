"""FASE 2 · PR 32 (T18b): tools/verify_noche.py corre harness/bin/verify cada noche como root desde la COPIA CONGELADA de
root, nunca desde el arbol de devops, y deja una tabla por noche.

(a)-(c), (e): main() en el proceso con un verify FALSO plantado con la forma real (12-07) y el arbol dado por bueno.
(d), (g): el banco de deploy/143/instala.sh (tests/test_instala_143.py) construye la copia; el espacio de montaje de la
unidad INSTALADA (TemporaryFileSystem, BindPaths, BindReadOnlyPaths, WorkingDirectory, ExecStart) se rehace con bwrap en
un espacio de usuario (el UCS no tiene sudo ni systemd para impl), y dentro corre el verify REAL.
"""

from __future__ import annotations

import fcntl
import importlib.util
import os
import shlex
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_instala_143 import _banco, _corre, _x

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("verify_noche", ROOT / "tools/verify_noche.py")
vn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vn)

TAB_K01B = "la prueba de restauracion MAS RECIENTE fallo: 2026-11-29T18:49:50Z\tFAL"
SIN_BIT = "sin bit de ejecucion: verify no lo corrio (git update-index --chmod=+x)"
HUERFANA = "lleva .sh pero no termina en .sh: el glob checks/*.sh no lo ve y no se corrio"
ID50 = "K131-" + "x" * 45


def _fila(ident: str, estado: str, msg: str) -> str:
    return f"{ident:<22} {estado:<5} {msg}"  # harness/bin/verify:77


def forma_real() -> tuple[str, str, dict]:
    """86 filas (70 VERDE, 10 ROJO, 6 NOMED) con la forma del 12-07: el TAB dentro del mensaje, el NOMED sin bit (sin
    tiempo), una huerfana (sin tiempo), un id de 50; la linea en blanco, el resumen y el aviso de NOMED."""
    filas, tiempos, esperado = [], [], {}
    for i in range(70):
        ident = ID50 if i == 7 else f"K{i:02d}-verde"
        filas.append(_fila(ident, "VERDE", f"ok {i} · ñ"))
        esperado[ident] = ("VERDE", str(i), f"ok {i} · ñ")
    for i in range(10):
        ident = "K01b-respaldo-cifrado" if i == 0 else f"K2{i}-rojo"
        msg = TAB_K01B if i == 0 else f"ROJO medido {i}"
        filas.append(_fila(ident, "ROJO", msg))
        esperado[ident] = ("ROJO", str(100 + i), msg.replace("\t", " "))
    for i in range(4):
        filas.append(_fila(f"K3{i}-nomed", "NOMED", "NO MEDIDO: canal"))
        esperado[f"K3{i}-nomed"] = ("NOMED", str(200 + i), "NO MEDIDO: canal")
    filas.insert(40, _fila("K124-el-rol-que-no-puede-escribir", "NOMED", SIN_BIT))
    esperado["K124-el-rol-que-no-puede-escribir"] = ("NOMED", "-", SIN_BIT)
    filas.append(_fila("K97-algo.sh.bak", "NOMED", HUERFANA))
    esperado["K97-algo.sh.bak"] = ("NOMED", "-", HUERFANA)
    for ident, (_, seg, _) in esperado.items():
        if seg != "-":
            tiempos.append(f"{seg}\t{ident}")
    salida = "\n".join([*filas, "", "70 VERDE   10 ROJO   6 NOMED   ·  medido como root en main@901e6119",
                        "NOMED no es ROJO. Arregla el canal antes de tocar el codigo.", ""])
    return salida, "\n".join(tiempos) + "\n", esperado


def _srv(tmp_path: Path, guion: str) -> Path:
    srv = tmp_path / "srv"
    (srv / "harness/bin").mkdir(parents=True)
    (srv / "harness/estado").mkdir()
    _x(srv / "harness/bin/verify", guion)
    return srv


def _verify_falso(tmp_path: Path, salida: str, tiempos: str, rc: int = 1) -> Path:
    srv = _srv(tmp_path, f'#!/bin/sh\ncat "$(dirname "$0")/salida.txt"\ncat "$(dirname "$0")/tiempos.txt" >&2\n'
                         f'touch "$(dirname "$0")/corrio"\nexit {rc}\n')
    (srv / "harness/bin/salida.txt").write_text(salida, encoding="utf-8")
    (srv / "harness/bin/tiempos.txt").write_text(tiempos, encoding="utf-8")
    return srv


def _main(srv: Path, *extra: str) -> int:
    return vn.main(["--srv", str(srv), "--lock", str(srv.parent / "lock"), "--vista", str(srv.parent / "sin-vista"),
                    "--espera-max", "0", *extra], arbol=lambda raiz, s: None)


def _tablas(srv: Path) -> list[Path]:
    return sorted((srv / "harness/estado/noche").glob("verify-*.tsv"))


def test_a_la_forma_real_da_86_filas_de_4_campos_rc_1_resumen_70_10_6_y_sale_0(tmp_path, capsys):
    salida, tiempos, esperado = forma_real()
    srv = _verify_falso(tmp_path, salida, tiempos)
    assert _main(srv) == 0
    [t] = _tablas(srv)
    hoy = f"{datetime.now(UTC):%Y-%m-%d}"
    assert t.name == f"verify-{hoy}.tsv" and (t.stat().st_mode & 0o777) == 0o644
    texto = t.read_bytes().decode("utf-8")  # UTF-8 valido
    r = vn.lee_tabla(texto)
    assert len(r["filas"]) == 86 and all(len(f) == 4 for f in r["filas"])
    assert {f[0]: f[1:] for f in r["filas"]} == esperado
    assert r["resumen"] == (70, 10, 6) and texto.endswith("# resumen 70 10 6\n")
    c = r["cab"]
    assert c["rc"] == "1" and c["fecha"] == hoy and c["arbol"] == "main@901e6119" and c["espera_s"] == "0"
    assert c["ocupado"] in ("no", "Runner.Worker", "harness/bin/verify", "Runner.Worker,harness/bin/verify")
    assert r["ayer"] == "FALTA" and r["fin"] is not None and "/" in c["carga1"]
    assert list(c) == ["fecha", "inicio", "fin", "duracion_s", "rc", "espera_s", "ocupado", "carga1", "arbol", "head"]
    assert "# 70 VERDE   10 ROJO   6 NOMED   ·  medido como root en main@901e6119" in texto.splitlines()
    assert "# NOMED no es ROJO. Arregla el canal antes de tocar el codigo." in texto.splitlines()
    assert not list((srv / "harness/estado/noche").glob("*.parcial"))
    assert "resumen 70 VERDE 10 ROJO 6 NOMED" in capsys.readouterr().out


def test_b_el_tope_da_rc_124_con_las_filas_ya_escritas(tmp_path):
    srv = _srv(tmp_path, "#!/bin/sh\n" + "".join(f"printf '%-22s %-5s %s\\n' K0{i}-x VERDE ok\necho '1\tK0{i}-x' >&2\n"
                                                 for i in range(3)) + "sleep 60\necho nunca\n")
    t0 = time.monotonic()
    assert _main(srv, "--tope", "2") == 0
    assert time.monotonic() - t0 < 30
    r = vn.lee_tabla(_tablas(srv)[0].read_text(encoding="utf-8"))
    assert r["cab"]["rc"] == "124" and [f[0] for f in r["filas"]] == ["K00-x", "K01-x", "K02-x"]
    assert r["resumen"] == (3, 0, 0) and r["cab"]["arbol"] == "?"
    assert subprocess.run(["pgrep", "-f", f"{srv}/harness/bin/verify"], capture_output=True).returncode == 1


def test_b_sin_poder_escribir_el_directorio_sale_1_sin_correr(tmp_path, capsys):
    salida, tiempos, _ = forma_real()
    srv = _verify_falso(tmp_path, salida, tiempos)
    (srv / "harness/estado").chmod(0o555)
    try:
        assert _main(srv) == 1
    finally:
        (srv / "harness/estado").chmod(0o755)
    assert "no escribi la tabla" in capsys.readouterr().out
    assert not (srv / "harness/estado/noche").exists() and not (srv / "harness/bin/corrio").exists()


def test_c_un_despliegue_vivo_hace_esperar_y_agotada_la_espera_corre_y_lo_apunta(tmp_path, capsys):
    salida, tiempos, _ = forma_real()
    srv = _verify_falso(tmp_path, salida, tiempos)
    assert "Runner.Worker" in vn.OCUPA and "harness/bin/verify" in vn.OCUPA and (vn.PASO, vn.ESPERA_MAX) == (60, 1800)
    falso = subprocess.Popen(["sh", "-c", "sleep 30", "Runner.Worker"])
    try:
        t0 = time.monotonic()
        assert _main(srv, "--espera-max", "3", "--paso", "1") == 0
        assert time.monotonic() - t0 >= 3
    finally:
        falso.kill()
        falso.wait()
    c = vn.lee_tabla(_tablas(srv)[0].read_text(encoding="utf-8"))["cab"]
    assert int(c["espera_s"]) >= 3 and "Runner.Worker" in c["ocupado"].split(",")
    out = capsys.readouterr().out
    assert "espero, ocupado por" in out and "corro igual y lo apunto" in out


def test_c_si_el_despliegue_acaba_corre_sin_agotar_la_espera(tmp_path):
    salida, tiempos, _ = forma_real()
    srv = _verify_falso(tmp_path, salida, tiempos)
    patron = f"despliegue-de-prueba-{os.getpid()}"
    falso = subprocess.Popen(["sh", "-c", "sleep 2", patron])
    try:
        assert _main(srv, "--espera-max", "20", "--paso", "0.5", "--ocupa", patron) == 0
    finally:
        falso.wait()
    c = vn.lee_tabla(_tablas(srv)[0].read_text(encoding="utf-8"))["cab"]
    assert 1 <= int(c["espera_s"]) < 20 and c["ocupado"] == "no"


def test_c_con_el_cerrojo_tomado_sale_0_sin_correr(tmp_path, capsys):
    salida, tiempos, _ = forma_real()
    srv = _verify_falso(tmp_path, salida, tiempos)
    with open(tmp_path / "lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert _main(srv) == 0
    assert "ya corre otra" in capsys.readouterr().out
    assert not (srv / "harness/estado/noche").exists() and not (srv / "harness/bin/corrio").exists()


def test_e_ayer_falta_ayer_ok_rc_1_y_la_segunda_del_dia_va_a_hhmm_sin_tocar_la_primera(tmp_path):
    salida, tiempos, _ = forma_real()
    srv = _verify_falso(tmp_path, salida, tiempos)
    noche = srv / "harness/estado/noche"
    noche.mkdir()
    ayer = datetime.now(UTC) - timedelta(days=1)
    vieja = noche / f"verify-{ayer:%Y-%m-%d}.tsv"
    vieja.write_text(vn.tabla({"fecha": f"{ayer:%Y-%m-%d}", "fin": f"{ayer:%Y-%m-%dT%H:%M:%SZ}", "rc": 1}, "FALTA",
                              b"", b""), encoding="utf-8")
    assert _main(srv) == 0
    hoy = f"{datetime.now(UTC):%Y-%m-%d}"
    primera = noche / f"verify-{hoy}.tsv"
    assert vn.lee_tabla(primera.read_text(encoding="utf-8"))["ayer"] == "ok rc=1"
    assert primera.read_text(encoding="utf-8").splitlines()[0].endswith(" ayer=ok rc=1")
    antes = primera.read_bytes()
    assert _main(srv) == 0
    [segunda] = [p for p in _tablas(srv) if p not in (vieja, primera)]
    assert vn.NOMBRE.match(segunda.name).group(2) is not None and segunda.name.startswith(f"verify-{hoy}-")
    assert primera.read_bytes() == antes
    vieja.unlink()
    assert _main(srv) == 0
    [tercera] = [p for p in _tablas(srv) if p not in (primera, segunda)]
    assert vn.lee_tabla(tercera.read_text(encoding="utf-8"))["ayer"] == "FALTA"


# ---- (d), (g): el espacio de montaje de la unidad instalada, rehecho con bwrap ----
CHECK_CONGELADO = """#!/bin/sh
# el check de main: dice que python corrio; el de la copia de root
touch /srv/coinanalyze/harness/estado/K01-empezo
[ -f /srv/coinanalyze/harness/estado/K01-espera ] && sleep 4
/srv/coinanalyze/repo/.venv/bin/python -c 'import sys; print("PY-CONGELADO", sys.prefix)'
"""
CHECK_DEVOPS = """#!/bin/sh
touch /srv/coinanalyze/harness/estado/MARCA-CHECK-DEVOPS
/srv/coinanalyze/repo/.venv/bin/python -c ''
"""
PY_DEVOPS = "#!/bin/sh\ntouch /srv/coinanalyze/harness/estado/MARCA-PY-DEVOPS\n"
SEGUNDO = '#!/bin/sh\necho "segundo-de-main $(cat /srv/coinanalyze/CAMBIOS.md)"\n'  # un dato de fuera (K49 lo lee)

pytestmark_bwrap = pytest.mark.skipif(shutil.which("bwrap") is None, reason="sin bwrap no hay banco de montaje")


def _montado(tmp_path: Path) -> dict:
    """La copia congelada por instala.sh (banco de test_instala_143) y el /srv/coinanalyze de devops: harness/ con sus
    enlaces y su env; repo/ = el arbol de devops, con el check cambiado para dejar una marca y un .venv que la deja."""
    b = _banco(tmp_path, {"harness/checks/K01-python.sh": CHECK_CONGELADO, "harness/checks/K02-segundo.sh": SEGUNDO})
    r = _corre(b)
    assert r.returncode == 0, r.stderr[-2000:]
    host = tmp_path / "srv-coinanalyze"
    (host / "harness/estado").mkdir(parents=True)
    os.symlink("/srv/coinanalyze/repo/harness/bin", host / "harness/bin")
    os.symlink("/srv/coinanalyze/repo/harness/checks", host / "harness/checks")
    (host / "harness/env").write_text("X=1\n", encoding="utf-8")
    (host / "CAMBIOS.md").write_text("datos de devops\n", encoding="utf-8")
    shutil.copytree(b["ORIGEN"], host / "repo", symlinks=True)
    _x(host / "repo/harness/checks/K01-python.sh", CHECK_DEVOPS)
    _x(host / "repo/harness/checks/K02-segundo.sh", CHECK_DEVOPS)
    (host / "repo/.venv/bin").mkdir(parents=True)
    _x(host / "repo/.venv/bin/python", PY_DEVOPS)
    (tmp_path / "run-lock").mkdir()
    return {**b, "host": host}


def _bwrap(m: dict, orden: list[str] | None = None, servicio: bool = True, sin: tuple = ()) -> subprocess.Popen:
    """Corre `orden` (por omision, el ExecStart de la unidad instalada) con el /srv/coinanalyze de devops y /opt de root;
    con servicio=True, ademas el espacio de montaje de la unidad, en su orden (como systemd: la fuente es la de fuera).
    sin: directivas de la unidad que NO se aplican (el control del renombrado)."""
    vivas = [x for x in (m["units"] / "coinalyze-verify-noche.service").read_text().splitlines()
             if x and not x.startswith("#")]
    clave = [tuple(x.split("=", 1)) for x in vivas if "=" in x]
    fuera = {"/srv/coinanalyze": m["host"], "/opt/coinalyze-143": m["BASE"]}

    def fuente(p: str) -> str:
        for k, v in fuera.items():
            if p == k or p.startswith(k + "/"):
                return str(v) + p[len(k):]
        return p

    args = ["bwrap", "--unshare-user", "--uid", "0", "--gid", "0", "--unshare-pid", "--die-with-parent", "--clearenv",
            "--tmpfs", "/", "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--proc", "/proc", "--dev", "/dev",
            "--tmpfs", "/tmp", "--dir", "/run", "--bind", str(m["sb"] / "run-lock"), "/run/lock",
            "--bind", str(m["BASE"]), "/opt/coinalyze-143", "--bind", str(m["host"]), "/srv/coinanalyze",
            "--setenv", "PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin"]
    for d in ("bin", "lib", "lib64", "sbin"):
        if os.path.islink(f"/{d}"):
            args += ["--symlink", os.readlink(f"/{d}"), f"/{d}"]
    montajes = []
    for k, v in clave:
        if not servicio or k in sin:
            continue
        if k == "TemporaryFileSystem":
            montajes.append((v.split(":")[0], ["--perms", "0755", "--tmpfs", v.split(":")[0]]))
        elif k in ("BindPaths", "BindReadOnlyPaths"):
            s, _, d = v.partition(":")
            montajes.append((d or s, ["--bind" if k == "BindPaths" else "--ro-bind", fuente(s), d or s]))
    for _, a in sorted(montajes, key=lambda x: x[0].count("/")):
        args += a
    entorno = dict(clave)
    if "Environment" in entorno:
        args += ["--setenv", *entorno["Environment"].split("=", 1)]
    args += ["--chdir", entorno["WorkingDirectory"] if servicio else "/"]
    with open(m["sb"] / f"bwrap-{len(list(m['sb'].glob('bwrap-*')))}.log", "w") as log:
        return subprocess.Popen(args + (orden or shlex.split(entorno["ExecStart"])), stdout=log,
                                stderr=subprocess.STDOUT)


def _espera(p: subprocess.Popen) -> int:
    return p.wait(timeout=120)


def _marcas(m: dict) -> list[str]:
    return sorted(p.name for p in (m["host"] / "harness/estado").glob("MARCA-*"))


@pytestmark_bwrap
def test_g_el_servicio_corre_la_copia_de_root_y_su_venv_y_sin_el_montaje_corre_lo_de_devops(tmp_path):
    m = _montado(tmp_path)
    assert _espera(_bwrap(m)) == 0, (m["sb"] / "bwrap-0.log").read_text()
    [t] = (m["host"] / "harness/estado/noche").glob("verify-*.tsv")
    r = vn.lee_tabla(t.read_text(encoding="utf-8"))
    assert _marcas(m) == [], _marcas(m)
    assert r["cab"]["rc"] == "0" and r["cab"]["head"] == m["main"] and r["cab"]["arbol"] == f"(detached)@{m['main'][:7]}"
    filas = {f[0]: f for f in r["filas"]}
    assert filas["K01-python"][1] == "VERDE" and filas["K01-python"][3] == "PY-CONGELADO /srv/coinanalyze/repo/.venv"
    assert filas["K02-segundo"][3] == "segundo-de-main datos de devops" and r["resumen"] == (2, 0, 0)
    assert "root" in (m["host"] / "harness/estado/verify.tsv").read_text(encoding="utf-8")  # harness/ con escritura
    # control: el mismo verify, sin el espacio del servicio (como root a mano en 143): corre el check y el python de devops
    assert _espera(_bwrap(m, ["/srv/coinanalyze/harness/bin/verify"], servicio=False)) == 0
    assert _marcas(m) == ["MARCA-CHECK-DEVOPS", "MARCA-PY-DEVOPS"]


@pytestmark_bwrap
def test_g_renombrar_repo_a_media_corrida_no_llega_al_servicio_y_sin_el_tmpfs_si(tmp_path):
    """Lo que tumba montar SOLO repo/: /srv/coinanalyze es de devops, que renombra repo/ y pone el suyo mientras corre el
    primer check; el segundo check sale del repo/ nuevo. Con el tmpfs de la unidad, no."""
    for sin, marcas in (((), []), (("TemporaryFileSystem",), ["MARCA-CHECK-DEVOPS", "MARCA-PY-DEVOPS"])):
        m = _montado(tmp_path / ("con" if not sin else "sin"))
        (m["host"] / "harness/estado/K01-espera").touch()
        p = _bwrap(m, sin=sin)
        deadline = time.monotonic() + 60
        while not (m["host"] / "harness/estado/K01-empezo").exists():
            assert p.poll() is None and time.monotonic() < deadline, (m["sb"] / "bwrap-0.log").read_text()
            time.sleep(0.05)
        (m["host"] / "repo").rename(m["host"] / "repo.de-main")
        shutil.copytree(m["host"] / "repo.de-main", m["host"] / "repo", symlinks=True)
        assert _espera(p) == 0, (m["sb"] / "bwrap-0.log").read_text()
        assert _marcas(m) == marcas, sin


@pytestmark_bwrap
def test_d_sin_el_montaje_no_corre_y_la_tabla_dice_rc_arbol(tmp_path):
    m = _montado(tmp_path)
    assert _espera(_bwrap(m, servicio=False)) == 0, (m["sb"] / "bwrap-0.log").read_text()
    [t] = (m["host"] / "harness/estado/noche").glob("verify-*.tsv")
    texto = t.read_text(encoding="utf-8")
    r = vn.lee_tabla(texto)
    assert r["cab"]["rc"] == "ARBOL" and r["filas"] == [] and r["resumen"] == (0, 0, 0)
    assert "# motivo: /srv/coinanalyze/repo no es la copia congelada /opt/coinalyze-143/" in texto
    assert _marcas(m) == [] and not (m["host"] / "harness/estado/verify.tsv").exists()


def test_g_la_copia_congelada_no_la_escribe_otro_usuario(tmp_path):
    """EACCES de devops: en el UCS solo hay un uid (sin newuidmap), asi que se asevera lo que lo produce en 143: todo en
    la copia y en su cadena hasta BASE sin escritura de grupo ni de otros (y root:root por el chown de instala.sh), y
    ajeno() lo ve; un modo con g+w lo caza."""
    b = _banco(tmp_path)
    assert _corre(b).returncode == 0
    copia = b["BASE"] / b["main"]
    for p in [b["BASE"], copia, *copia.rglob("*")]:
        assert p.is_symlink() or not p.lstat().st_mode & 0o022, p
    assert vn.ajeno(str(copia / "harness/bin/verify")) is None
    (copia / "harness/bin/verify").chmod(0o775)
    assert "(modo 775)" in vn.ajeno(str(copia / "harness/bin/verify"))

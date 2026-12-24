"""FASE 2 · PR 32 (T18b): tools/verify_noche.py corre harness/bin/verify cada noche como root desde la COPIA CONGELADA de
root, nunca desde el arbol de devops, y deja una tabla por noche.

(a)-(c), (e): main() en el proceso con un verify FALSO plantado con la forma real (12-07) y el arbol dado por bueno.
(d), (g): el banco de deploy/143/instala.sh (tests/test_instala_143.py) construye la copia; el espacio de montaje de la
unidad INSTALADA (TemporaryFileSystem, BindPaths, BindReadOnlyPaths, WorkingDirectory, ExecStart) se rehace con bwrap en
un espacio de usuario (el UCS no tiene sudo ni systemd para impl), y dentro corre el verify REAL.
"""

from __future__ import annotations

import fcntl
import fnmatch
import importlib.util
import os
import re
import shlex
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from reloj_fijo import RelojFijo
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


def _nuevos(srv: Path) -> list[str]:
    """--cwd y --constancia (R3); sin ellos en el verify_noche.py medido (el control de 35c21712), nada."""
    if not hasattr(vn, "CONSTANCIA"):
        return []
    (srv.parent / "vacio").mkdir(exist_ok=True)
    return ["--cwd", str(srv.parent / "vacio"), "--constancia", str(srv.parent / "constancia")]


def _main(srv: Path, *extra: str) -> int:
    return vn.main(["--srv", str(srv), "--lock", str(srv.parent / "lock"), "--vista", str(srv.parent / "sin-vista"),
                    "--espera-max", "0", *_nuevos(srv), *extra], arbol=lambda raiz, s: None)


def _para_el_reloj(monkeypatch) -> None:
    """Un solo dia para la prueba y para verify_noche, aunque pasen las 00:00Z entre los dos."""
    RelojFijo(monkeypatch)
    monkeypatch.setattr(vn, "datetime", datetime)  # el de este modulo, ya parado


def _tablas(srv: Path) -> list[Path]:
    return sorted((srv / "harness/estado/noche").glob("verify-*.tsv"))


def test_a_la_forma_real_da_86_filas_de_4_campos_rc_1_resumen_70_10_6_y_sale_0(tmp_path, capsys, monkeypatch):
    _para_el_reloj(monkeypatch)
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
    assert list(c) == ["fecha", "inicio", "fin", "duracion_s", "rc", "espera_s", "ocupado", "carga1", "arbol", "head",
                       "head_fecha"]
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


def test_e_ayer_falta_ayer_ok_rc_1_y_la_segunda_del_dia_va_a_hhmm_sin_tocar_la_primera(tmp_path, monkeypatch):
    _para_el_reloj(monkeypatch)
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


def _montado(tmp_path: Path, extra: dict | None = None) -> dict:
    """La copia congelada por instala.sh (banco de test_instala_143) y el /srv/coinanalyze de devops: harness/ con sus
    enlaces y su env; repo/ = el arbol de devops, con el check cambiado para dejar una marca y un .venv que la deja.
    extra: mas checks en la copia (rel -> texto)."""
    b = _banco(tmp_path, {"harness/checks/K01-python.sh": CHECK_CONGELADO, "harness/checks/K02-segundo.sh": SEGUNDO,
                          **(extra or {})})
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
    (tmp_path / "var-lib-verify-noche").mkdir()  # StateDirectory= (existe en 143 tras la primera corrida)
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
            "--bind", str(m["sb"] / "var-lib-verify-noche"), "/var/lib/coinalyze-verify-noche",
            "--setenv", "PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin"]
    for d in ("bin", "lib", "lib64", "sbin"):
        if os.path.islink(f"/{d}"):
            args += ["--symlink", os.readlink(f"/{d}"), f"/{d}"]
    montajes = []
    for k, v in clave:
        if not servicio or k in sin:
            continue
        if k == "RuntimeDirectory":  # /run/<n> de root, vacio, antes de los montajes que caen dentro
            for n in v.split():
                args += ["--perms", "0755", "--dir", f"/run/{n}"]
        elif k == "Environment":
            args += ["--setenv", *v.split("=", 1)]
        elif k == "TemporaryFileSystem":
            montajes.append((v.split(":")[0], ["--perms", "0755", "--tmpfs", v.split(":")[0]]))
        elif k in ("BindPaths", "BindReadOnlyPaths"):
            s, _, d = v.partition(":")
            montajes.append((d or s, ["--bind" if k == "BindPaths" else "--ro-bind", fuente(s), d or s]))
    for _, a in sorted(montajes, key=lambda x: x[0].count("/")):
        args += a
    entorno = dict(clave)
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
    assert not (m["host"] / "harness/estado/noche").exists()  # R3: rc=ARBOL va a la constancia de root
    [t] = (m["sb"] / "var-lib-verify-noche").glob("verify-*.tsv")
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


# ---- PR 32 R1 (T18b, remate): D1 cwd y lista cerrada, D2 escritura por descriptor y constancia de root, D3, E1 ----
JSON_DEVOPS = ("import os\n"
               "open(f'/srv/coinanalyze/harness/estado/MARCA-JSON-uid{os.getuid()}', 'w').close()\n")
CHECK_HONESTO = """#!/bin/sh
# como K02-cobertura-hueco.sh:150 o K13-vacio-o-rancio.sh:35: python3 -c sin cd
ls -A /srv/coinanalyze | tr '\\n' ' ' > /srv/coinanalyze/harness/estado/LISTA
python3 -c 'import json, os, sys; print("PY", os.getcwd(), os.environ.get("PYTHONSAFEPATH"), sys.flags.safe_path)'
"""


def _con_devops(tmp_path: Path) -> dict:
    """El /srv/coinanalyze de devops con un json.py y nombres de mas junto a los datos que si leen los checks."""
    m = _montado(tmp_path, {"harness/checks/K03-honesto.sh": CHECK_HONESTO})
    h = m["host"]
    (h / "json.py").write_text(JSON_DEVOPS, encoding="utf-8")
    (h / "sitecustomize.py").write_text(JSON_DEVOPS, encoding="utf-8")
    for n in ("BRIEF.md", "espejo-2026-12-15.sql.gz", "otro.sh"):
        (h / n).write_text("x\n", encoding="utf-8")
    for n in ("evidencia", "bin", "muestra-anatomia"):
        (h / n).mkdir()
    return m


def _tabla_host(m: dict) -> dict:
    [t] = (m["host"] / "harness/estado/noche").glob("verify-*.tsv")
    return vn.lee_tabla(t.read_text(encoding="utf-8"))


@pytestmark_bwrap
def test_r3_a_un_json_py_de_devops_no_se_importa_como_root_y_pythonsafepath_llega_al_check(tmp_path):
    m = _con_devops(tmp_path)
    assert _espera(_bwrap(m)) == 0, (m["sb"] / "bwrap-0.log").read_text()
    assert _marcas(m) == [], _marcas(m)  # en 35c21712: MARCA-JSON-uid0
    r = _tabla_host(m)
    fila = {f[0]: f for f in r["filas"]}["K03-honesto"]
    assert fila[1:2] == ("VERDE",) and fila[3] == "PY /run/coinalyze-verify-noche-vacio 1 True", fila
    vivas = (ROOT / "deploy/143/coinalyze-verify-noche.service").read_text(encoding="utf-8").splitlines()
    for linea in ("Environment=PYTHONSAFEPATH=1", "WorkingDirectory=/run/coinalyze-verify-noche-vacio",
                  "RuntimeDirectory=coinalyze-verify-noche coinalyze-verify-noche-vacio"):
        assert linea in vivas, linea


@pytestmark_bwrap
def test_r3_b_en_el_tmpfs_solo_los_nombres_de_la_lista_cerrada(tmp_path):
    m = _con_devops(tmp_path)
    assert _espera(_bwrap(m)) == 0, (m["sb"] / "bwrap-0.log").read_text()
    vistos = (m["host"] / "harness/estado/LISTA").read_text(encoding="utf-8").split()
    # CER-2: aqui se daba por bueno que la muestra de K119 no se viera; era el fallo. Lo que sigue tapado es bin/
    assert vistos == ["CAMBIOS.md", "espejo-2026-12-15.sql.gz", "evidencia", "harness", "muestra-anatomia", "repo"], vistos
    # la lista, con el check que lee cada nombre; ninguno lo busca python ni el shell
    assert vn.DATOS == ("CAMBIOS.md", "evidencia", "muestra-anatomia", "espejo-*.sql.gz")  # CER-2: la muestra de K119
    for patron, check in (("/srv/coinanalyze/CAMBIOS.md", "K49-libretas-fuera-de-143.sh"),
                          ("/srv/coinanalyze/evidencia/", "K118-libro-honda.sh"),
                          ("/srv/coinanalyze/muestra-anatomia/", "K119-esperado.json"),
                          ("/srv/coinanalyze/espejo-*.sql.gz", "K82-el-espejo-contra-su-volcado.sh")):
        assert patron in (ROOT / "harness/checks" / check).read_text(encoding="utf-8"), check


CORREDOR = r"""
import os, sys
d, v, n = sys.argv[1], sys.argv[2], 0
while True:
    try:
        nombres = os.listdir(d)
    except OSError:
        continue
    for x in nombres:
        if x.endswith(".tsv.parcial"):
            n += 1
            t = os.path.join(d, f".enlace{n}")
            try:
                os.symlink(v, t)
                os.rename(t, os.path.join(d, x))
            except OSError:
                pass
"""


def _carrera(tmp_path: Path, vueltas: int, modo: int) -> tuple[int, int, Path]:
    """vueltas corridas de main() con un corredor que cambia el .tsv.parcial por un enlace a un fichero 600 de root (el
    netrc) en cuanto aparece. -> (vueltas en que el fichero cambio de modo o de contenido, vueltas que gano el corredor)."""
    import stat
    import sys
    salida = "\n".join(_fila(f"K{i:05d}-x", "VERDE", "m" * 900) for i in range(4000)) + "\n"  # ~3,6 MB: escribir tarda
    srv = _verify_falso(tmp_path, salida, "")
    noche = srv / "harness/estado/noche"
    noche.mkdir()
    noche.chmod(modo)
    victima = tmp_path / "api.netrc"
    victima.write_text("machine api password secreto\n", encoding="utf-8")
    victima.chmod(0o600)
    antes = victima.read_bytes()
    corredor = subprocess.Popen([sys.executable, "-I", "-c", CORREDOR, str(noche), str(victima)])
    cambios = ganadas = 0
    try:
        for _ in range(vueltas):
            _main(srv)
            for p in noche.iterdir():  # cada vuelta desde cero: verify-AAAA-MM-DD no da para mas de 3 por segundo
                ganadas += p.is_symlink() and p.name.endswith(".tsv")
                p.unlink(missing_ok=True)  # el corredor puede haber renombrado su .enlaceN entretanto
            if stat.S_IMODE(victima.stat().st_mode) != 0o600 or victima.read_bytes() != antes:
                cambios += 1
                victima.chmod(0o600)
                victima.write_bytes(antes)
    finally:
        corredor.kill()
        corredor.wait()
    return cambios, ganadas, srv


def test_r3_c_el_parcial_cambiado_por_un_enlace_no_toca_el_fichero_ajeno_en_300_vueltas(tmp_path):
    cambios, ganadas, _ = _carrera(tmp_path, 300, 0o755)
    assert ganadas > 0  # el corredor llego a tiempo: la prueba no es vacia
    assert cambios == 0, (cambios, ganadas)  # en 35c21712, > 0 (os.chmod sigue el enlace)


def test_r3_c_un_harness_con_escritura_ajena_no_se_escribe_y_la_constancia_va_a_root(tmp_path, capsys):
    cambios, ganadas, srv = _carrera(tmp_path, 3, 0o777)
    assert (cambios, ganadas) == (0, 0) and not list((srv / "harness/estado/noche").iterdir())
    assert not (srv / "harness/bin/corrio").exists()  # verify no corrio
    tablas = sorted((srv.parent / "constancia").glob("verify-*.tsv"))  # en 35c21712 no hay constancia: al harness
    assert len(tablas) == 3
    for t in tablas:
        texto = t.read_text(encoding="utf-8")
        assert vn.lee_tabla(texto)["cab"]["rc"] == "ARBOL" and "(modo 777)" in texto
    assert "_escribe(parcial, texto)" in (ROOT / "tools/verify_noche.py").read_text(encoding="utf-8")
    assert "os.chmod(" not in (ROOT / "tools/verify_noche.py").read_text(encoding="utf-8")


@pytestmark_bwrap
def test_r3_c_el_servicio_con_un_harness_ajeno_deja_la_constancia_en_root_y_nada_en_el_harness(tmp_path):
    m = _montado(tmp_path)
    (m["host"] / "harness").chmod(0o775)  # devops lo renombro y puso el suyo
    antes = sorted(p.name for p in (m["host"] / "harness/estado").iterdir())
    assert _espera(_bwrap(m)) == 0, (m["sb"] / "bwrap-0.log").read_text()
    assert sorted(p.name for p in (m["host"] / "harness/estado").iterdir()) == antes and _marcas(m) == []
    [t] = (m["sb"] / "var-lib-verify-noche").glob("verify-*.tsv")
    texto = t.read_text(encoding="utf-8")
    assert vn.lee_tabla(texto)["cab"]["rc"] == "ARBOL" and "/srv/coinanalyze/harness" in texto and "(modo 775)" in texto
    assert str(vn.CONSTANCIA) == "/var/lib/coinalyze-verify-noche"
    assert "StateDirectory=coinalyze-verify-noche" in (ROOT / "deploy/143/coinalyze-verify-noche.service").read_text()


def test_r3_d_cr_vt_y_u2028_no_parten_la_fila():
    raro = "uno\rdos\x0btres\u2028cuatro\x0c\x1c\x85fin"
    salida = (_fila("K01-raro", "ROJO", raro) + "\n" + _fila("K02-otro", "VERDE", "ok") + "\n").encode()
    t = vn.tabla({"fin": "2026-12-16T06:20:00Z", "rc": 1}, "FALTA", salida, b"3\tK01-raro\n4\tK02-otro\n")
    r = vn.lee_tabla(t)
    assert r["filas"] == [("K01-raro", "ROJO", "3", "uno dos tres cuatro   fin"), ("K02-otro", "VERDE", "4", "ok")]
    assert r["resumen"] == (1, 1, 0) and all(len(f) == 4 for f in r["filas"])
    # y una tabla con esos caracteres dentro de una fila se lee como UNA fila
    r = vn.lee_tabla("# verify-noche fin=2026-12-16T06:20:00Z rc=1 ayer=FALTA\nK1\tROJO\t3\ta\rb\x0bc\u2028d\n"
                     "# resumen 0 1 0\n")
    assert r["filas"] == [("K1", "ROJO", "3", "a\rb\x0bc\u2028d")]


@pytestmark_bwrap
def test_r3_e_el_cerrojo_de_devops_en_run_lock_no_impide_la_corrida(tmp_path):
    m = _montado(tmp_path)
    with open(m["sb"] / "run-lock/coinalyze-verify-noche.lock", "a") as f:  # /run/lock es 1777: devops lo toma
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert _espera(_bwrap(m)) == 0, (m["sb"] / "bwrap-0.log").read_text()
    r = _tabla_host(m)  # en 35c21712: «ya corre otra», sin tabla
    assert r["cab"]["rc"] == "0" and r["resumen"] == (2, 0, 0)
    assert str(vn.LOCK) == "/run/coinalyze-verify-noche/cerrojo"


def test_l76b_la_noche_sabe_que_repositorio_es_y_k44_mira_24_h():
    """MED-6 item 16: el origin de la copia congelada es un clon local y gh no sabe de que repo se habla; y a las 00:20 de
    CDMX las 6 h de K44 no tienen visitas."""
    vivas = [x for x in (ROOT / "deploy/143/coinalyze-verify-noche.service").read_text(encoding="utf-8").splitlines()
             if x and not x.startswith("#")]
    servicio = vivas[vivas.index("[Service]"):]
    assert "Environment=GH_REPO=achavezl911/coinanalyze" in servicio and "Environment=K44_VENTANA_H=24" in servicio
    k44 = (ROOT / "harness/checks/K44-el-sobre-que-nadie-pide.sh").read_text(encoding="utf-8")
    assert "VENTANA_H=${K44_VENTANA_H:-6}" in k44


def _nombres_de_datos(raiz: Path) -> dict[str, set[str]]:
    """{nombre: ficheros} de lo que los checks leen de /srv/coinanalyze fuera del arbol del repo. Las lineas de comentario no
    leen nada, y el control de un check (K*-control*) no corre de noche."""
    salida: dict[str, set[str]] = {}
    for f in sorted(raiz.iterdir()):
        if f.suffix not in (".sh", ".py", ".json", ".js", ".sql") or "-control" in f.name:
            continue
        for linea in f.read_text(encoding="utf-8").splitlines():
            if not linea.lstrip().startswith(("#", "//", "--")):
                for nombre in re.findall(r"/srv/coinanalyze/([\w.*-]+)", linea):
                    salida.setdefault(nombre, set()).add(f.name)
    return {n: v for n, v in salida.items() if n not in ("repo", "harness")}


def test_cer2_todo_dato_que_un_check_lee_esta_en_la_lista(tmp_path):
    """K119 no midio ni una noche: su muestra estaba en el disco y no en la lista, y el tmpfs la tapaba."""
    lee = _nombres_de_datos(ROOT / "harness/checks")
    assert "K119-esperado.json" in lee["muestra-anatomia"]  # el lector encuentra el caso que lo motivo
    faltan = {n: v for n, v in lee.items() if not any(fnmatch.fnmatch(n, d) for d in vn.DATOS)}
    assert not faltan, f"de noche no lo ven: {faltan}"
    (tmp_path / "K999-nuevo.sh").write_text("# /srv/coinanalyze/nada\nX=/srv/coinanalyze/otra-muestra/x\n", encoding="utf-8")
    assert _nombres_de_datos(tmp_path) == {"otra-muestra": {"K999-nuevo.sh"}}

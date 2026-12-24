"""L17-R1 · vigia de 143: el estado de las unidades llega en una FOTO que saca un ExecStartPre de root (en 143 el bus del
sistema rechaza el uid dinamico). Nucleo foto() con reloj plantado; el paso de root, la linea REAL de
deploy/143/coinalyze-vigia143.service, corrido en bwrap con un systemctl falso; el pin de las 12 unidades (L17-R2: sin el informe
semanal, apagado) y 7 propiedades (D4) con su mutante; systemd-analyze verify de la unidad; y --seco con el python del sistema."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vigia143_l17r1", ROOT / "tools/vigia143.py")
v = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v)
_spec2 = importlib.util.spec_from_file_location("vigia143_l17_pruebas", ROOT / "tests/test_vigia143_unidades.py")
l17 = importlib.util.module_from_spec(_spec2)
_spec2.loader.exec_module(l17)

UNIDAD = ROOT / "deploy/143/coinalyze-vigia143.service"
AHORA = l17.AHORA
LIB = l17.LIB
TOKEN = l17.TOKEN
DOCE = {f"unidad_{t}:{u}" for u in v.UNIDADES for t in ("fallo", "vieja")}


# ---- la linea de la unidad, leida como systemd ----
def _exec_start_pre(texto: str) -> str:
    """El valor de ExecStartPre= con las continuaciones juntadas como systemd (la barra final pasa a ser un espacio)."""
    junto = re.sub(r"\\\n", " ", texto)
    pre = [x.split("=", 1)[1] for x in junto.splitlines() if x.startswith("ExecStartPre=")]
    assert len(pre) == 1, pre
    return pre[0]


def _argv(texto: str) -> tuple[str, list[str]]:
    """-> (prefijos, argv) como los arma systemd: comillas simples y dobles, «$$» = «$» (no hay ningun $VAR suelto)."""
    valor = _exec_start_pre(texto)
    prefijo = re.match(r"[-+@:!]*", valor)[0]
    assert re.search(r"(?<!\$)\$(?!\$)", valor.replace("$$", "")) is None and "%" not in valor
    return prefijo, shlex.split(valor[len(prefijo):].replace("$$", "$"))


def coteja(texto: str) -> list[str]:
    """D4: lo que la linea de root fija a mano frente a NOMBRES, PROPS y FOTO del vigia. -> lista de discrepancias."""
    mal = []
    prefijo, argv = _argv(texto)
    if set(prefijo) != {"-", "+"}:
        mal.append(f"prefijos {prefijo!r}: tiene que ser «-+» (root, y su fallo no para al vigia)")
    if argv[:2] != ["/usr/bin/env", "-i"] or "/bin/sh" not in argv:
        mal.append(f"no empieza por env -i ni llama a /bin/sh: {argv[:12]}")
        return mal
    guion = argv[argv.index("-c", argv.index("/bin/sh")) + 1]
    m = re.search(r"exec /usr/bin/systemctl show --no-pager --timestamp=unix\s+-p (\S+)\s+(.*?)\s*>(\S+)$", guion, re.S)
    if not m:
        return [*mal, f"no hay un `exec systemctl show ... >foto` al final: {guion[-200:]!r}"]
    if tuple(m[1].split(",")) != v.PROPS:
        mal.append(f"propiedades {m[1]} != PROPS {','.join(v.PROPS)}")
    if tuple(m[2].split()) != v.NOMBRES:
        mal.append(f"unidades {m[2].split()} != NOMBRES {list(v.NOMBRES)}")
    if m[3] != str(v.FOTO):
        mal.append(f"foto {m[3]} != FOTO {v.FOTO}")
    espera = re.findall(r"systemctl show -P ActiveState (\S+)\)", guion)
    if espera != [f"{LIB}.service"]:
        mal.append(f"espera a {espera}: tiene que ser {LIB}.service (la unica con el periodo del vigia)")
    return mal


def test_d4_la_unidad_y_el_vigia_nombran_las_mismas_16_unidades_y_7_propiedades():
    texto = UNIDAD.read_text(encoding="utf-8")
    assert coteja(texto) == []
    assert len(v.NOMBRES) == 16 and [n.rsplit(".", 1)[1] for n in v.NOMBRES] == ["service", "timer"] * 8  # CER-2: dos mas
    # L17-R3: libretas en *:0/5 y el vigia 2 min 30 s despues; la espera queda para una corrida larga de libretas
    timers = {n: (ROOT / d / f"{n}.timer").read_text() for n, d in (("coinalyze-vigia143", "deploy/143"),
                                                                   (LIB, "deploy/systemd"))}
    cal = {n: re.findall(r"^(OnCalendar|AccuracySec)=(.*)$", t, re.M) for n, t in timers.items()}
    assert cal[LIB] == [("OnCalendar", "*:0/5"), ("AccuracySec", "30s")]
    assert cal["coinalyze-vigia143"] == [("OnCalendar", "*:2/5:30"), ("AccuracySec", "1s")]
    # ninguna otra tiene el periodo del vigia (las demas dejan su ultimo Result a la vista varias pasadas)
    assert [u for u, (p, _m, _f) in v.UNIDADES.items() if p <= timedelta(minutes=5)] == [LIB]
    # el directorio de la foto: el RuntimeDirectory 0700 de la unidad (solo el usuario dinamico entra)
    vivas = texto.splitlines()
    assert "RuntimeDirectory=coinalyze-vigia143" in vivas and "RuntimeDirectoryMode=0700" in vivas
    assert v.FOTO.parent == Path("/run/coinalyze-vigia143") and "DynamicUser=yes" in vivas


@pytest.mark.parametrize("mutante", ["quita una unidad", "cambia el orden", "quita una propiedad", "otra foto",
                                     "sin el -", "otra espera", "vuelve el semanal"])
def test_d4_mutante_de_la_unidad_hace_caer_el_pin(mutante):
    texto = UNIDAD.read_text(encoding="utf-8")
    cambio = {"quita una unidad": ("coinalyze-k01b.service coinalyze-k01b.timer", "coinalyze-k01b.timer"),
              "cambia el orden": ("coinalyze-libretas.service coinalyze-libretas.timer",
                                  "coinalyze-libretas.timer coinalyze-libretas.service"),
              "quita una propiedad": (",ActiveEnterTimestamp \\", " \\"),
              "otra foto": (">/run/coinalyze-vigia143/unidades.show'", ">/run/coinalyze-vigia143/otra'"),
              "sin el -": ("ExecStartPre=-+", "ExecStartPre=+"),
              "otra espera": ("-P ActiveState coinalyze-libretas.service", "-P ActiveState coinalyze-k01b.service"),
              # L17-R2: el informe semanal esta apagado; volver a meterlo solo en la linea de root tambien cae
              "vuelve el semanal": ("coinalyze-k01b.service coinalyze-k01b.timer \\\n",
                                    "coinalyze-k01b.service coinalyze-k01b.timer \\\n"
                                    "  coinalyze-bot-semanal.service coinalyze-bot-semanal.timer \\\n")}
    viejo, nuevo = cambio[mutante]
    assert texto.count(viejo) == 1, mutante
    assert coteja(texto.replace(viejo, nuevo)) != [], mutante


# ---- (d) comprobacion fuera de linea de la unidad ----
@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="sin systemd-analyze")
def test_d_systemd_analyze_verify_de_la_unidad_sin_una_palabra(tmp_path):
    for f in ("coinalyze-vigia143.service", "coinalyze-vigia143.timer"):
        shutil.copy(ROOT / "deploy/143" / f, tmp_path / f)
    r = subprocess.run(["systemd-analyze", "verify", "--man=no", str(tmp_path / "coinalyze-vigia143.service"),
                        str(tmp_path / "coinalyze-vigia143.timer")], capture_output=True, text=True, timeout=60,
                       check=False)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    # control: verify SI habla de una comilla sin cerrar en esa linea (aunque da rc 0: por eso se mira su salida)
    texto = (tmp_path / "coinalyze-vigia143.service").read_text().replace("unidades.show'", "unidades.show")
    (tmp_path / "coinalyze-vigia143.service").write_text(texto)
    r = subprocess.run(["systemd-analyze", "verify", "--man=no", str(tmp_path / "coinalyze-vigia143.service")],
                       capture_output=True, text=True, timeout=60, check=False)
    assert "Unbalanced quoting" in r.stderr


# ---- (b) nucleo foto(): ausente, vacia, cortada, no UTF-8, vieja -> 12 claves sin juzgar, nada resuelto ----
def _avisadas() -> dict:
    return {k: f"{k}: plantada" for k in DOCE}


def _sin_juzgar_las_12(vista, memoria=None):
    p, sj, mem = v.unidades(AHORA, vista, memoria or {})
    assert isinstance(vista, str) and p == {} and set(sj) == DOCE and set(sj.values()) == {vista}, vista
    assert v.transicion(_avisadas(), p, frozenset(sj)) == ({}, [])
    return mem


def _cortes(datos: bytes) -> list[int]:
    """Cortes de la foto: a mitad de linea, justo tras un \\n (dentro de un bloque), en el hueco entre bloques y el
    ultimo byte (el \\n final)."""
    nl = [i + 1 for i, b in enumerate(datos) if b == 0x0A]
    huecos = [i for i in nl if datos[i:i + 1] == b"\n"]
    return sorted({len(datos) // 2 + 3, nl[3], nl[-3], huecos[0], huecos[-1], len(datos) - 1, 1})


FRESCA = AHORA - timedelta(seconds=5)


def test_b_foto_fresca_y_entera_se_juzga_como_en_l17():
    datos = l17.respuesta().encode()
    vista = v.foto(AHORA, (datos, FRESCA))
    assert vista == v.parsea_show(l17.respuesta()) and v.unidades(AHORA, vista, {})[:2] == ({}, {})
    # el borde de la edad: 2 min justos aun vale; 2 min + 1 s no; 1 min de adelanto vale, 1 min + 1 s no
    for mtime, vale in ((AHORA - timedelta(minutes=2), True), (AHORA - timedelta(minutes=2, seconds=1), False),
                        (AHORA + timedelta(minutes=1), True), (AHORA + timedelta(minutes=1, seconds=1), False)):
        assert isinstance(v.foto(AHORA, (datos, mtime)), dict) is vale, mtime


@pytest.mark.parametrize("caso", ["ausente", "vacia", "cortada", "no utf-8", "de hace 3 min", "de la pasada anterior",
                                  "del futuro", "sin un bloque", "sin una propiedad", "de mas de 1 MiB"])
def test_b_foto_mala_deja_las_12_sin_juzgar_y_no_resuelve(caso):
    datos = l17.respuesta().encode()
    mem = {LIB: {"fallo_desde": "2026-12-17T23:00:00Z"}}
    casos = {
        "ausente": [v.lee_foto(Path("/nonexistent/unidades.show"))],
        "vacia": [(b"", FRESCA)],
        "cortada": [(datos[:n], FRESCA) for n in _cortes(datos)],
        "no utf-8": [(datos.replace(b"Result=success", b"Result=\xff\xfe", 1), FRESCA)],
        "de hace 3 min": [(datos, AHORA - timedelta(minutes=3))],
        "de la pasada anterior": [(datos, AHORA - timedelta(minutes=5))],
        "del futuro": [(datos, AHORA + timedelta(minutes=5))],
        "sin un bloque": [("\n\n".join(b for b in l17.respuesta().split("\n\n")
                                       if "Id=coinalyze-verify-noche.timer" not in b).encode() + b"\n", FRESCA)],
        "sin una propiedad": [(l17._sin("Result").encode(), FRESCA)],
        "de mas de 1 MiB": [(datos + b"X=" + b"y" * (1 << 20) + b"\n", FRESCA)],
    }[caso]
    for leida in casos:
        vista = v.foto(AHORA, leida)
        nueva = _sin_juzgar_las_12(vista, mem)
        assert nueva[LIB] == {"fallo_desde": AHORA - timedelta(hours=1)}  # la memoria no se toca
    if caso == "cortada":  # 7 cortes; los que caen tras un \n los caza la cuenta de bloques y propiedades
        dichos = [v.foto(AHORA, x) for x in casos]
        assert len(casos) == 7 and all("cortada" in d or "incompleta" in d for d in dichos), dichos
        assert any("cortada" in d for d in dichos) and any("incompleta" in d for d in dichos)


def test_b_el_borde_lee_foto_fichero_raro(tmp_path):
    f = tmp_path / "unidades.show"
    f.write_bytes(l17.respuesta().encode())
    os.utime(f, (FRESCA.timestamp(), FRESCA.timestamp()))
    datos, mtime = v.lee_foto(f)
    assert datos == l17.respuesta().encode() and mtime == FRESCA
    (tmp_path / "enlace").symlink_to(f)
    assert v.lee_foto(tmp_path / "enlace") == f"no puedo abrir la foto de unidades {tmp_path / 'enlace'} (OSError)"
    os.mkfifo(tmp_path / "fifo")
    t0 = time.monotonic()
    assert v.lee_foto(tmp_path / "fifo") == f"la foto de unidades {tmp_path / 'fifo'} no es un fichero normal"
    assert time.monotonic() - t0 < 5
    f.chmod(0)
    if os.geteuid() != 0:
        assert v.lee_foto(f) == f"no puedo abrir la foto de unidades {f} (PermissionError)"


def _main(tmp_path: Path, foto: Path, ahora: datetime, notificados: dict, seco=True) -> None:
    estado = tmp_path / "estado.json"
    estado.write_text(json.dumps({"notificados": notificados}))
    (tmp_path / "serie.jsonl").write_bytes(b"")
    argv = ["--serie", str(tmp_path / "serie.jsonl"), "--estado", str(estado), "--copia-fuera", str(tmp_path / "no.tsv"),
            "--noche", str(tmp_path / "nn"), "--noche-root", str(tmp_path / "ni"), "--repo", str(tmp_path / "no-repo"),
            "--unidades", str(foto)]
    assert v.main(["--seco", *argv] if seco else argv, ahora, {}) == 0


def test_b_main_sin_foto_o_con_una_vieja_no_resuelve_nada(tmp_path, capsys):
    for nombre, mtime in (("no-existe", None), ("vieja", AHORA - timedelta(minutes=3)), ("vacia", FRESCA)):
        f = tmp_path / nombre
        if mtime is not None:
            f.write_bytes(b"" if nombre == "vacia" else l17.respuesta().encode())
            os.utime(f, (mtime.timestamp(), mtime.timestamp()))
        _main(tmp_path, f, AHORA, _avisadas())
        out = capsys.readouterr().out
        assert "0 resuelto(s)" in out and "resuelto\n" not in out, nombre
        assert sum(f"SIN_JUZGAR {k}: " in out for k in DOCE) == 16 and " MAL unidad_" not in out, nombre


# ---- el paso de root, la linea REAL de la unidad, en bwrap con un systemctl falso ----
_BWRAP = shutil.which("bwrap")


def _paso_root(tmp_path: Path, cuerpo: str, cambia: dict | None = None, entorno: dict | None = None,
               texto: str | None = None):
    """Corre el argv del ExecStartPre (cambia: textos del guion que se acortan, p. ej. el tope) con / de solo lectura,
    /run vacio, el directorio de la foto en tmp_path/run y /usr/bin/systemctl = un sh falso que anota su argv y su
    entorno. -> (rc, segundos, foto o None, llamadas)."""
    prefijo, argv = _argv(texto or UNIDAD.read_text(encoding="utf-8"))
    assert prefijo == "-+"
    for viejo, nuevo in (cambia or {}).items():
        i = next(k for k, a in enumerate(argv) if viejo in a)
        argv[i] = argv[i].replace(viejo, nuevo)
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    run.chmod(0o700)
    falso = tmp_path / "systemctl"
    falso.write_text(f"#!/bin/sh\necho \"$*\" >> {tmp_path / 'llamadas.txt'}\nenv >> {tmp_path / 'entorno.txt'}\n"
                     + cuerpo + "\n")
    falso.chmod(0o755)
    orden = [_BWRAP, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/run",
             "--bind", str(run), "/run/coinalyze-vigia143", "--ro-bind", str(falso), "/usr/bin/systemctl",
             "--bind", str(tmp_path), str(tmp_path), "--unshare-pid", "--die-with-parent", *argv]
    with open(tmp_path / "salida.txt", "wb") as so:
        t0 = time.monotonic()
        p = subprocess.Popen(orden, stdin=subprocess.DEVNULL, stdout=so, stderr=so,
                             env={"PATH": "/usr/bin:/bin", **(entorno or {})})
        rc = p.wait(timeout=120)
        dura = time.monotonic() - t0
    f = run / "unidades.show"
    llamadas = (tmp_path / "llamadas.txt").read_text().splitlines() if (tmp_path / "llamadas.txt").exists() else []
    return rc, dura, (f if f.exists() else None), llamadas


def _cuenta(tmp_path: Path, veces: int, luego: str) -> str:
    """Cuerpo del systemctl falso: a `show -P ActiveState` contesta activating las primeras `veces`, luego `luego`;
    a la show grande, la foto preparada en tmp_path/foto.txt."""
    return (f"case \"$*\" in *'-P ActiveState'*) n=$(wc -l < {tmp_path / 'llamadas.txt'}); "
            f"if [ \"$n\" -le {veces} ]; then echo activating; else echo {luego}; fi;; "
            f"*) cat {tmp_path / 'foto.txt'};; esac")


pytestmark_bwrap = pytest.mark.skipif(_BWRAP is None, reason="sin bwrap")


@pytestmark_bwrap
def test_paso_root_espera_a_libretas_y_escribe_la_foto_que_el_vigia_juzga(tmp_path):
    """libretas y el vigia salen a la vez: dos lecturas la ven en curso, la tercera ya no; la foto (la show grande) es
    la de despues y el vigia ve el failed. Ni el token del entorno de la unidad (aviso.env) llega a systemctl."""
    ahora = datetime.now(UTC).replace(microsecond=0)
    hace = ahora - timedelta(minutes=12)
    (tmp_path / "foto.txt").write_text(l17.respuesta(ahora, coinalyze_libretas=l17._srv("failed", "exit-code", hace,
                                                                                         hace)))
    rc, dura, f, llamadas = _paso_root(tmp_path, _cuenta(tmp_path, 2, "failed"),
                                       entorno={"TELEGRAM_BOT_TOKEN": TOKEN, "LD_PRELOAD": "/nonexistent.so"})
    assert rc == 0 and f is not None, (tmp_path / "salida.txt").read_text()
    assert llamadas[:3] == [f"show -P ActiveState {LIB}.service"] * 3 and len(llamadas) == 4
    assert llamadas[3] == ("show --no-pager --timestamp=unix -p " + ",".join(v.PROPS) + " " + " ".join(v.NOMBRES))
    assert 3.5 < dura < 15  # dos pausas de 2 s
    entorno = (tmp_path / "entorno.txt").read_text()
    assert TOKEN not in entorno and "LD_PRELOAD" not in entorno and "TELEGRAM" not in entorno
    vars_ = {x.split("=", 1)[0] for x in entorno.splitlines()}
    assert vars_ <= {"PATH", "LC_ALL", "TZ", "SYSTEMD_PAGER", "SYSTEMD_COLORS", "PWD", "OLDPWD", "SHLVL", "_"}, vars_
    assert stat.S_IMODE(f.stat().st_mode) == 0o644  # umask 022: el vigia (dueno del directorio 0700) la lee
    p, sj, _ = v.unidades(ahora, v.foto(ahora, v.lee_foto(f)), {})
    assert f"unidad_fallo:{LIB}" in p and list(sj) == [f"unidad_vieja:{LIB}"]  # sin buena conocida: no se fecha


@pytestmark_bwrap
def test_paso_root_sin_espera_si_libretas_no_corre_y_con_tope_si_no_acaba(tmp_path):
    (tmp_path / "foto.txt").write_text(l17.respuesta())
    rc, dura, f, llamadas = _paso_root(tmp_path, _cuenta(tmp_path, 0, "inactive"))
    assert rc == 0 and f is not None and len(llamadas) == 2 and dura < 5
    # libretas colgada en activating: 12 lecturas como mucho y sigue (pausa acortada a 0.1 s para la prueba)
    for x in ("llamadas.txt", "entorno.txt"):
        (tmp_path / x).unlink()
    (tmp_path / "run" / "unidades.show").unlink()
    rc, dura, f, llamadas = _paso_root(tmp_path, _cuenta(tmp_path, 99, "inactive"), {"sleep 2": "sleep 0.1"})
    assert rc == 0 and f is not None and llamadas.count(f"show -P ActiveState {LIB}.service") == 12 and len(llamadas) == 13


@pytestmark_bwrap
@pytest.mark.parametrize("caso", ["systemctl rc 1", "systemctl colgado", "foto ya puesta (enlace)"])
def test_paso_root_que_falla_deja_al_vigia_sin_juzgar(tmp_path, caso):
    """El «-» de la unidad hace que systemd siga con el ExecStart pese al rc != 0 (eso solo lo mide el operador en 143);
    aqui: el paso acaba (tope), no deja una foto que valga y no sigue un enlace plantado (set -C)."""
    (tmp_path / "foto.txt").write_text(l17.respuesta())
    texto = UNIDAD.read_text(encoding="utf-8")
    cuerpo = {"systemctl rc 1": "echo 'Failed to connect to bus' >&2; exit 1",
              "systemctl colgado": f"case \"$*\" in *'-P'*) echo inactive;; *) head -c 900 {tmp_path / 'foto.txt'}; "
                                   "exec sleep 60;; esac",
              "foto ya puesta (enlace)": _cuenta(tmp_path, 0, "inactive")}[caso]
    if caso == "systemctl colgado":  # el tope de la unidad (35 s, KILL 5 s despues) acortado a 2 s y 1 s
        assert texto.count("/usr/bin/timeout -k 5 35 ") == 1
        texto = texto.replace("/usr/bin/timeout -k 5 35 ", "/usr/bin/timeout -k 1 2 ")
    otro = tmp_path / "ajeno.txt"
    if caso == "foto ya puesta (enlace)":
        otro.write_text("de root, no se toca\n")
        (tmp_path / "run").mkdir()
        (tmp_path / "run" / "unidades.show").symlink_to(otro)
    rc, dura, _f, _ = _paso_root(tmp_path, cuerpo, texto=texto)
    assert rc != 0 and dura < 30, (caso, rc, dura)
    foto = tmp_path / "run" / "unidades.show"
    if caso == "foto ya puesta (enlace)":
        assert otro.read_text() == "de root, no se toca\n" and foto.is_symlink()
        assert v.lee_foto(foto).startswith("no puedo abrir la foto de unidades")
        return
    if caso == "systemctl colgado":
        assert rc == 124 and foto.stat().st_size == 900
    _sin_juzgar_las_12(v.foto(datetime.now(UTC), v.lee_foto(foto)))


# ---- (e) --seco con el python del sistema y una foto ----
def test_e_seco_con_el_python_del_sistema_y_una_foto(tmp_path):
    ahora = datetime.now(UTC).replace(microsecond=0)
    hace = ahora - timedelta(minutes=12)
    f = tmp_path / "unidades.show"
    f.write_text(l17.respuesta(ahora, coinalyze_libretas=l17._srv("failed", "exit-code", hace, hace)))
    (tmp_path / "serie.jsonl").write_bytes(b"")
    r = subprocess.run(["/usr/bin/python3", "-I", str(ROOT / "tools/vigia143.py"), "--seco",
                        "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                        "--copia-fuera", str(tmp_path / "no.tsv"), "--noche", str(tmp_path / "no-noche"),
                        "--noche-root", str(tmp_path / "ni"), "--repo", str(tmp_path / "no-repo"), "--unidades", str(f)],
                       capture_output=True, text=True, timeout=120, check=False, cwd=tmp_path,
                       env={"PATH": "/nonexistent", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "1"})
    assert r.returncode == 0, r.stderr[-2000:]
    assert f"MAL unidad_fallo:{LIB}: {LIB}.service falla desde" in r.stdout
    # de las 12, solo la vieja de libretas queda sin juzgar (ninguna buena conocida: «no se puede fechar», como en L17)
    assert re.findall(r"SIN_JUZGAR (unidad_\S+):", r.stdout) == [f"unidad_vieja:{LIB}"]
    assert TOKEN not in r.stdout + r.stderr and not (tmp_path / "estado.json").exists()
    # PATH sin nada: el vigia ya no busca systemctl (ni ninguna otra orden para las unidades)
    assert "systemctl" not in (ROOT / "tools/vigia143.py").read_text().split("# ---- borde ----")[1].split(
        "def lee_estado")[0].replace("systemctl show", "").replace("no llama a systemctl", "")

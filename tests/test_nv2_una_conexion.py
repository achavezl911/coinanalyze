"""NV-2 punto 3: prod y prodsql reusan una conexion de ssh (harness/bin/_conexion) y contestan lo mismo que sin ella.

Un sshd de verdad, propio, en 127.0.0.1 y un puerto alto, con llaves de usar y tirar; «140» es esta maquina. El ssh del
PATH es el de verdad con el puerto puesto, y apunta cada vez que se le llama. Las conexiones que se abren se cuentan en
el log del sshd, que es lo que acaba en el diario de 140.
"""
from __future__ import annotations

import contextlib
import fcntl
import getpass
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1] / "harness/bin"
SSH, SSHD = shutil.which("ssh") or "ssh", shutil.which("sshd", path=f"{os.environ['PATH']}:/usr/sbin") or "/usr/sbin/sshd"
FALSOS = {  # lo que prodsql llama en 140
    "runuser": '#!/bin/bash\nwhile [ "$1" != -- ]; do shift; done; shift; exec "$@"\n',
    "id": '#!/bin/bash\nexec /usr/bin/id -u\n',
    "psql": """#!/bin/bash
q=$(cat)
case $q in *no_existe*) echo 'psql:<stdin>:1: ERROR:  column "no_existe" does not exist' >&2; exit 3 ;; *SIN_FIN*) touch "${0%/*}/corre"; sleep 20 ;; *LENTO*) sleep 3 ;; esac
echo "fila|$q"
""",
    "coin-op": '#!/bin/bash\nsha256sum; echo "$@"\n',
}


class Cien40:
    def __init__(self, d: Path):
        self.d, self.sock = d, d / "s"
        for n in ("h", "k"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(d / n)], check=True)
        (d / "ak").write_text((d / "k.pub").read_text())
        (d / "ak").chmod(0o600)
        (d / "falso").mkdir()
        for n, t in FALSOS.items():
            self._pon(d / "falso" / n, t)
        self.sshd: subprocess.Popen | None = None
        self.puerto = 0
        self.arranca()
        (d / "aqui").mkdir()
        self._pon(d / "aqui/ssh", f'#!/bin/bash\necho "$*" >> {d}/llamadas\nexec {SSH} -F none -p "$(cat {d}/puerto)" "$@"\n')
        self.b = d / "bin"
        self.b.mkdir()
        entorno = (BIN / "_entorno").read_text()
        for p in BIN.iterdir():
            if p.name in ("prod", "prodsql", "_corta", "_conexion"):
                self._pon(self.b / p.name, p.read_text())
        self._pon(self.b / "_entorno", entorno.replace("/srv/coinanalyze/harness/env", str(d / "env")).replace("/etc/coinalyze-143/env", "/no"))
        (d / "env").write_text(f"PROD_SSH_USER={getpass.getuser()}\nPROD_HOST=127.0.0.1\nPROD_SSH_KEY={d}/k\nPROD_KNOWN_HOSTS={d}/kh\n"
                               "PROD_PG_DB=x\nMAX_BYTES=8000\n")
        (d / "tmp").mkdir()

    def _pon(self, p: Path, t: str) -> None:
        p.write_text(t)
        p.chmod(0o755)

    def cambia(self, a: str, b: str) -> None:
        t = (self.b / "_conexion").read_text()
        assert a in t, a
        (self.b / "_conexion").write_text(t.replace(a, b))

    def arranca(self) -> None:
        d = self.d
        while not self.puerto > 20000:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                self.puerto = s.getsockname()[1]
        (d / "puerto").write_text(str(self.puerto))
        (d / "kh").write_text(f"[127.0.0.1]:{self.puerto} {(d / 'h.pub').read_text()}")
        (d / "cf").write_text(f"Port {self.puerto}\nListenAddress 127.0.0.1\nHostKey {d}/h\nAuthorizedKeysFile {d}/ak\nStrictModes no\n"
                              f"UsePAM no\nPidFile none\nLogLevel INFO\nSetEnv PATH={d}/falso:/usr/bin:/bin\n")
        self.sshd = subprocess.Popen([SSHD, "-D", "-f", str(d / "cf"), "-E", str(d / "log")], stdin=subprocess.DEVNULL)
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.puerto)) == 0:
                    return
            time.sleep(0.05)
        raise AssertionError(f"sshd no arranca: {(d / 'log').read_text()}")

    def para(self) -> None:
        for s in self.sock.glob("*") if self.sock.exists() else []:
            if s.is_socket():
                self.ordena(s, "exit")
        for p in self.sesiones():
            with contextlib.suppress(ProcessLookupError):  # al seguir puede acabar sola, por el «exit» de arriba
                os.kill(p, signal.SIGCONT)
                os.kill(p, signal.SIGKILL)
        if self.sshd:
            self.sshd.kill()
            self.sshd.wait()

    def ordena(self, s: Path, que: str) -> str:
        return subprocess.run([SSH, "-F", "none", "-O", que, "-o", f"ControlPath={s}", "x"], capture_output=True, text=True, timeout=10).stderr

    def maestra(self) -> int:
        [s] = [s for s in self.sock.iterdir() if s.is_socket()]
        return int(re.search(r"pid=(\d+)", self.ordena(s, "check"))[1])

    def sesiones(self) -> list[int]:
        """Los procesos de sshd de cada conexion: todos los que bajan de nuestro sshd menos lo que corre la orden."""
        out, nivel = [], [self.sshd.pid]
        while nivel:
            r = subprocess.run(["ps", "-o", "pid=,comm=", "--ppid", ",".join(map(str, nivel))], capture_output=True, text=True).stdout
            nivel = [int(ln.split()[0]) for ln in r.splitlines() if "sshd" in ln]
            out += nivel
        return out

    def entradas(self) -> int:
        return (self.d / "log").read_text().count("Accepted publickey")

    def env(self, **extra: str) -> dict[str, str]:
        return {"PATH": f"{self.d}/aqui:/usr/bin:/bin", "TMPDIR": str(self.d / "tmp"), "HOME": "/no",
                "PROD_CONEXION_DIR": str(self.sock), **extra}

    def lanza(self, *orden: str, entrada=subprocess.DEVNULL, **kw) -> subprocess.Popen:
        extra = kw.pop("extra", {})
        return subprocess.Popen(["sh", str(self.b / orden[0]), *orden[1:]], env=self.env(**extra), stdin=entrada,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.d, **kw)

    def corre(self, *orden: str, entrada=subprocess.DEVNULL, **extra: str) -> tuple[int, bytes, bytes]:
        p = self.lanza(*orden, entrada=entrada, extra=extra)
        out, err = p.communicate(timeout=60)
        assert list((self.d / "tmp").iterdir()) == []
        return p.returncode, out, err


@pytest.fixture
def c140():
    # Corto y en /dev/shm si lo hay: la ruta de un socket no pasa de 107, y tmp_path con xdist si
    d = Path(subprocess.run(["mktemp", "-d", "-p", "/dev/shm" if os.path.isdir("/dev/shm") else "/tmp", "nv2c.XXXX"], capture_output=True, text=True, check=True).stdout.strip())
    c = Cien40(d)
    yield c
    c.para()
    shutil.rmtree(d, ignore_errors=True)


ORDENES = [("prod", "echo uno; echo dos >&2"), ("prod", "exit 1"), ("prod", "printf sin-salto"), ("prod", "ls /no/existe"),
           ("prod", "echo a; kill -9 $$"), ("prod", "rm x"), ("prod",), ("prod", "seq 1 30000"), ("prod", "cat"),
           ("prodsql", "SELECT 1"), ("prodsql", "SELECT no_existe"), ("prodsql", "DELETE"), ("prodsql", "SELECT 'mux_client_request_session: '"),
           ("prod", "echo x; echo mux_client_request_session: de un fichero")]


def test_lo_mismo_que_sin_ella_y_una_sola_entrada_en_el_diario(c140):
    def sin_pid(r):  # el aviso del shell que ve morir a otro lleva su numero de proceso
        return r[0], re.sub(rb"(?m)^(bash: line 1:)? *\d+ +", b"N ", r[1]) if b"Killed" in r[1] else r[1], r[2]

    propias = [sin_pid(c140.corre(*o, PROD_CONEXION_DIR="no")) for o in ORDENES]
    antes = c140.entradas()
    assert antes == len(ORDENES) - 3  # tres no llegan a ssh: la vacia y las dos denegadas
    assert not c140.sock.exists()
    assert [sin_pid(c140.corre(*o)) for o in ORDENES] == propias
    assert c140.entradas() == antes + 1
    assert [r[0] for r in propias] == [0, 0, 0, 0, 6, 3, 2, 0, 0, 0, 3, 3, 0, 0]
    assert c140.sock.stat().st_mode & 0o777 == 0o700


def test_la_entrada_estandar_de_una_recepcion_llega_entera_por_ella(c140):
    datos = random.Random(1).randbytes(3_000_000)
    (c140.d / "filas").write_bytes(datos)
    orden = f"coin-op repara-diario --recibe --sha256 {'a' * 64}"
    salidas = []
    for d in ("no", str(c140.sock), str(c140.sock)):
        with open(c140.d / "filas", "rb") as f:
            salidas.append(c140.corre("prod", orden, entrada=f, PROD_CONEXION_DIR=d))
    assert salidas[0] == salidas[1] == salidas[2] and salidas[0][0] == 0 and len(salidas[0][1]) > 64
    assert c140.entradas() == 2


@pytest.mark.parametrize("como", ["matada", "despedida", "socket_de_nadie"])
def test_con_la_maestra_muerta_la_siguiente_llamada_ni_se_entera(c140, como):
    bien = c140.corre("prod", "echo hola")
    pid = c140.maestra()
    if como == "despedida":
        os.kill(pid, signal.SIGTERM)
    else:
        os.kill(pid, signal.SIGKILL)
    time.sleep(0.3)
    if como == "socket_de_nadie":  # el de otra maestra matada, de otro cgroup, se recoge al lanzar la siguiente
        [s] = [s for s in c140.sock.iterdir() if s.is_socket()]
        s.rename(c140.sock / "f0f0f0f0f0f0f0f0")
    assert c140.corre("prod", "echo hola") == bien == (0, b"hola\n", b"")
    assert c140.corre("prodsql", "SELECT 1") == (0, b"fila|SELECT 1\n", b"")
    assert c140.entradas() == 2 and len([s for s in c140.sock.iterdir() if s.is_socket()]) == 1


def test_muere_entre_mirarla_y_usarla(c140):
    """ssh lo dice en una linea y va por su cuenta: esa linea no llega a la respuesta."""
    c140.corre("prod", "true")
    c140.cambia('  CONEXION="-o', f'  kill -9 {c140.maestra()}; sleep 0.2\n  CONEXION="-o')
    assert c140.corre("prod", "echo hola; echo adios") == (0, b"hola\nadios\n", b"")
    assert c140.entradas() == 2


@pytest.mark.parametrize("n", [2, 12])
def test_varias_a_la_vez_desde_frio(c140, n):
    """Doce son mas que las plazas y que las 10 sesiones que sshd admite por conexion."""
    ps = [c140.lanza("prod" if i % 2 else "prodsql", f"sleep 3; echo {i}" if i % 2 else f"SELECT 'LENTO {i}'") for i in range(n)]
    for i, p in enumerate(ps):
        out, err = p.communicate(timeout=60)
        assert (p.returncode, out, err) == (0, f"{i}\n".encode() if i % 2 else f"fila|SELECT 'LENTO {i}'\n".encode(), b"")
    assert c140.entradas() == 1 + max(0, n - 8)


@pytest.mark.parametrize("quien", ["maestra", "sshd"])
def test_cortada_a_media_orden_es_incompleta_y_la_siguiente_va(c140, quien):
    c140.corre("prod", "true")
    corre = c140.d / "falso/corre"
    for orden in (("prod", f"echo hola; touch {corre}; sleep 20; echo fin"), ("prodsql", "SELECT 'SIN_FIN'")):
        p = c140.lanza(*orden)
        fin = time.monotonic() + 30
        while not corre.exists():  # con la maquina cargada, llegar a 140 no tiene un plazo fijo
            assert time.monotonic() < fin and p.poll() is None
            time.sleep(0.02)
        corre.unlink()
        time.sleep(0.3)
        for pid in [c140.maestra()] if quien == "maestra" else c140.sesiones():
            os.kill(pid, signal.SIGKILL)
        out, err = p.communicate(timeout=10)
        assert p.returncode == 255 and b"fin\n" not in out
        if orden[0] == "prod":
            assert out.startswith(b"hola\n") and b"INCOMPLETA" in err
        time.sleep(0.3)
        assert c140.corre("prod", "echo hola") == (0, b"hola\n", b"")


def test_un_timeout_que_mata_a_quien_llama_no_toca_a_los_demas(c140):
    c140.corre("prod", "true")
    otra = c140.lanza("prod", "sleep 3; echo entera")
    t0 = time.monotonic()
    r = subprocess.run(["timeout", "1", "sh", str(c140.b / "prod"), "echo hola; sleep 20"], env=c140.env(), capture_output=True, cwd=c140.d, timeout=30)
    assert r.returncode == 124 and time.monotonic() - t0 < 5
    assert otra.communicate(timeout=30) == (b"entera\n", b"") and otra.returncode == 0
    assert c140.entradas() == 1


def test_la_maestra_no_sujeta_nada_de_quien_llamo(c140):
    """Ni la tuberia de salida, ni un cerrojo suyo, ni su carpeta. Y no es de su sesion: un kill al grupo no la alcanza."""
    with open(c140.d / "cerrojo-de-quien-llama", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        t0 = time.monotonic()
        r = subprocess.run(["bash", "-c", f"sh {c140.b}/prod 'seq 1 5' 2>&1 | head -1"], env=c140.env(), capture_output=True,
                           pass_fds=[f.fileno()], cwd=c140.d, timeout=30)
        assert r.stdout == b"1\n" and time.monotonic() - t0 < 15
    with open(c140.d / "cerrojo-de-quien-llama", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    pid = c140.maestra()
    assert [os.readlink(f"/proc/{pid}/fd/{i}") for i in range(3)] == ["/dev/null"] * 3
    assert os.readlink(f"/proc/{pid}/cwd") == "/" and os.getsid(pid) == pid


def test_se_va_sola_al_acabar_su_minuto(c140):
    c140.cambia("ControlPersist=60", "ControlPersist=4")
    c140.corre("prod", "true")
    pid = c140.maestra()
    c140.corre("prod", "sleep 6")  # con una orden en marcha no cuenta
    assert c140.maestra() == pid
    fin = time.monotonic() + 15
    while Path(f"/proc/{pid}").exists() and time.monotonic() < fin:
        time.sleep(0.2)
    assert not Path(f"/proc/{pid}").exists() and not [s for s in c140.sock.iterdir() if s.is_socket()]
    assert c140.corre("prod", "echo hola") == (0, b"hola\n", b"")


def test_la_red_se_cae_con_la_maestra_viva(c140):
    """Nadie contesta al otro lado: la maestra se va y la llamada abre la suya. La respuesta, limpia."""
    c140.cambia("ServerAliveInterval=5 -o ServerAliveCountMax=6", "ServerAliveInterval=1 -o ServerAliveCountMax=2")
    c140.corre("prod", "true")
    for pid in c140.sesiones():
        os.kill(pid, signal.SIGSTOP)
    assert c140.corre("prod", "echo hola") == (0, b"hola\n", b"")
    assert c140.entradas() == 2


def test_140_no_contesta(c140):
    """Los rc de hoy. El intento de maestra no se repite en un minuto: la segunda llamada solo hace el suyo."""
    c140.sshd.kill()
    c140.sshd.wait()
    propia = c140.corre("prod", "echo hola", PROD_CONEXION_DIR="no")
    assert propia[0] == 255 and b"Connection refused" in propia[1] and b"INCOMPLETA" in propia[2]
    assert c140.corre("prod", "echo hola") == propia
    (c140.d / "llamadas").write_text("")
    assert c140.corre("prod", "echo hola") == propia
    assert [ln for ln in (c140.d / "llamadas").read_text().splitlines() if " -M " in ln] == []
    rc, out, err = c140.corre("prodsql", "SELECT 1")
    assert rc == 255 and out == b"\n" and b"Connection refused" in err


@pytest.mark.parametrize("carpeta", ["abierta", "enlace", "de_otro", "padre_de_todos", "ruta_larga", "con_espacio", "sin_permiso"])
def test_sin_una_carpeta_segura_cada_llamada_va_por_su_cuenta(c140, carpeta):
    """Un socket que otro pudiera poner contestaria por 140."""
    d, extra = c140.d / "x", {}
    if carpeta == "enlace":
        (c140.d / "real").mkdir(mode=0o700)
        d.symlink_to(c140.d / "real")
    elif carpeta == "padre_de_todos":
        d.mkdir()
        d.chmod(0o777)
        d = d / "s"
        d.mkdir(mode=0o700)
    elif carpeta == "ruta_larga":
        d = c140.d / ("x" * 80)
    elif carpeta == "con_espacio":
        d = c140.d / "x x"
    elif carpeta == "sin_permiso":
        d = Path("/proc/nv2")
    else:
        d.mkdir(mode=0o700)
        if carpeta == "abierta":
            d.chmod(0o750)
        else:
            c140._pon(c140.d / "aqui/id", "#!/bin/sh\necho 0\n")
    for _ in range(2):
        assert c140.corre("prod", "echo hola", PROD_CONEXION_DIR=str(d), **extra) == (0, b"hola\n", b"")
    assert c140.entradas() == 2
    assert not d.is_dir() or not [s for s in d.iterdir() if s.is_socket()]


@pytest.mark.parametrize("cuantas", [1, 8])
def test_una_plaza_que_no_se_puede_abrir_no_tumba_la_llamada(c140, cuantas):
    """El disco de 143 sin inodos: `exec 8>>` acababa con el guion, rc 2 y sin respuesta. Con una libre basta; sin ninguna, la suya."""
    c140.sock.mkdir(mode=0o700)
    for i in range(cuantas):
        (c140.sock / f"plaza{i + 1}").mkdir()
    for _ in range(2):
        assert c140.corre("prod", "echo hola") == (0, b"hola\n", b"")
    assert c140.corre("prodsql", "SELECT 1") == (0, b"fila|SELECT 1\n", b"")
    assert c140.entradas() == (1 if cuantas == 1 else 3)


def test_cada_cgroup_la_suya(c140):
    """Al acabar una unidad, systemd mata la maestra que nacio en ella: no puede ser la de otro."""
    c140.cambia("cat /proc/self/cgroup", f"cat {c140.d}/cgroup")
    for g in ("0::/system.slice/a.service", "0::/user.slice/b", "0::/system.slice/a.service"):
        (c140.d / "cgroup").write_text(g + "\n")
        assert c140.corre("prod", "echo hola") == (0, b"hola\n", b"")
    assert c140.entradas() == 2 and len([s for s in c140.sock.iterdir() if s.is_socket()]) == 2

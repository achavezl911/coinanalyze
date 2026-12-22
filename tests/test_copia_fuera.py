"""PR 7 (fase 1 · T2): la copia cifrada fuera del nodo (tools/copia_fuera.py) y su check K126. Un FTPS DE MENTIRA en
memoria (Destino/_Falso: apunta cada orden, da un certificado plantado y puede cortarse, rechazar o corromper la
rebajada); nada conecta con el destino real. destino.conf y ftp.cred son fixtures de cada prueba, con una clave
plantada que no debe salir en argv, stdout ni copia-fuera.tsv (P21). K126 se corre POR SU RUTA, con un prod de mentira
y, para «destino caido», un puerto cerrado de 127.0.0.1.
"""

from __future__ import annotations

import ftplib
import hashlib
import importlib.util
import os
import socket
import subprocess
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K126-la-copia-fuera-del-nodo.sh"
_spec = importlib.util.spec_from_file_location("copia_fuera", ROOT / "tools/copia_fuera.py")
cf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cf)

AHORA = datetime(2026, 12, 8, 13, 45, tzinfo=UTC)
DER = b"certificado-DER-de-mentira"
USUARIO, CLAVE = "usuario-fixture", "CLAVE-plantada-copia-fuera-NO-DEBE-SALIR"


def nombre(t: datetime) -> str:
    return f"coinalyze-full-{t:%Y%m%dT%H%M%SZ}.tar.gz.enc"


HOY = nombre(AHORA - timedelta(hours=4, minutes=28))  # la diaria de 140 de las ~09:17Z


class Destino:
    """El estado del FTPS de mentira: ficheros nombre -> (bytes, modify), directorios y el diario de ordenes."""

    def __init__(self, ficheros: dict | None = None, der: bytes = DER):
        self.f = dict(ficheros or {})
        self.dirs: set[str] = set()
        self.der, self.ordenes = der, []
        self.caido = self.corrompe = self.rechaza_login = False
        self.wraps: list[dict] = []

    def fabrica(self, **kw):
        return _Falso(self, **kw)


class _Falso:
    def __init__(self, d: Destino, context=None, timeout=None):
        self.d, self.sock = d, None

    def connect(self, host, port, timeout=None):
        self.d.ordenes.append("CONNECT")
        if self.d.caido:
            raise ConnectionRefusedError(f"refused {CLAVE}")

    def auth(self):
        self.d.ordenes.append("AUTH TLS")
        self.sock = types.SimpleNamespace(getpeercert=lambda binary_form=False: self.d.der, session=object())

    def login(self, user, passwd):
        self.d.ordenes.append("USER")
        if self.d.rechaza_login:
            raise ftplib.error_perm(f"530 usuario {user} clave {passwd} rechazados")

    def prot_p(self):
        self.d.ordenes.append("PROT P")

    def mlsd(self, path="", facts=()):
        self.d.ordenes.append("MLSD")
        yield ".", {"type": "cdir"}
        for n in sorted(self.d.dirs):
            yield n, {"type": "dir", "modify": "20200101000000"}
        for n, (b, t) in sorted(self.d.f.items()):
            yield n, {"type": "file", "size": str(len(b)), "modify": f"{t:%Y%m%d%H%M%S}"}

    def storbinary(self, cmd, fp, blocksize=8192):
        self.d.ordenes.append(cmd)
        self.d.f[cmd[5:]] = (fp.read(), AHORA)

    def retrbinary(self, cmd, cb, blocksize=8192):
        self.d.ordenes.append(cmd)
        b = self.d.f[cmd[5:]][0]
        cb(bytes([b[0] ^ 1]) + b[1:] if self.d.corrompe else b)

    def delete(self, n):
        self.d.ordenes.append(f"DELE {n}")
        del self.d.f[n]

    def rename(self, a, b):
        self.d.ordenes.append(f"RNFR {a} RNTO {b}")
        self.d.f[b] = self.d.f.pop(a)

    def quit(self):
        self.d.ordenes.append("QUIT")

    def close(self):
        pass


class Banco:
    def __init__(self, raiz: Path):
        self.raiz, self.conf, self.origen = raiz, raiz / "conf", raiz / "copias"
        self.reg, self.lock = raiz / "estado/copia-fuera.tsv", raiz / "copia-fuera.lock"
        for d in (self.conf, self.origen, self.reg.parent):
            d.mkdir()
        self.huella()
        (self.conf / "ftp.cred").write_text(f"{USUARIO}\n{CLAVE}\n")
        self.contenido = os.urandom(3 * cf.BLOQUE + 123)  # varios bloques y uno a medias
        self.copia(HOY, self.contenido)

    def huella(self, host: str = "destino.invalid", puerto: int = 21, der: bytes = DER) -> None:
        (self.conf / "destino.conf").write_text(
            f"HOST={host}\nPUERTO={puerto}\nHUELLA_SHA256={hashlib.sha256(der).hexdigest()}\n")

    def copia(self, n: str, b: bytes, sha: str | None = None) -> None:
        (self.origen / n).write_bytes(b)
        (self.origen / f"{n}.sha256").write_text(f"{sha or hashlib.sha256(b).hexdigest()}  {n}\n")

    def argv(self, orden: str) -> list[str]:
        return [orden, "--conf", str(self.conf), "--origen", str(self.origen), "--reg", str(self.reg),
                "--lock", str(self.lock), "--prod", str(self.raiz / "prod")]

    def sube(self, d: Destino, ahora: datetime = AHORA) -> int:
        return cf.main(self.argv("sube"), ahora, d.fabrica)

    def registra(self, ficheros: dict) -> None:
        """Una fila OK por cada copia de <ficheros>, como la que dejo la pasada que la verifico."""
        with open(self.reg, "a", encoding="utf-8") as f:
            for n, (b, t) in ficheros.items():
                if cf.es_copia(n):
                    f.write("\t".join([f"{t:%Y-%m-%dT%H:%M:%SZ}", "OK", n, hashlib.sha256(b).hexdigest(), str(len(b)),
                                       "1.0", "1.0", "borrados=0", "m"]) + "\n")

    def filas(self) -> list[dict]:
        return cf.lee_registro(self.reg.read_text().splitlines())


@pytest.fixture
def banco(tmp_path):
    return Banco(tmp_path)


def verificadas(dias: int, hasta: datetime = AHORA - timedelta(days=1)) -> dict:
    """<dias> copias verificadas en el destino (el .enc y su .sha256), una por dia hacia atras desde <hasta>."""
    out = {}
    for i in range(dias):
        n = nombre(hasta - timedelta(days=i))
        out[n] = (b"x" * (100 + i), hasta - timedelta(days=i))
        out[f"{n}.sha256"] = (f"{hashlib.sha256(out[n][0]).hexdigest()}  {n}\n".encode(), hasta - timedelta(days=i))
    return out


AJENOS = {"notas.txt": (b"del operador", AHORA - timedelta(days=90)),
          "coinalyze-full-20250101T000000Z.tar.gz.enc.bak": (b"z", AHORA - timedelta(days=300)),
          "Coinalyze-full-20250101T000000Z.tar.gz.enc": (b"z", AHORA - timedelta(days=300))}


# ---- (a) el nucleo: subir, verificar y la retencion ----
def test_a_ocho_verificadas_borra_la_mas_vieja_y_nada_ajeno(banco):
    d = Destino({**verificadas(7), **AJENOS})
    d.dirs.add(nombre(AHORA - timedelta(days=400)))  # un DIRECTORIO con nombre de copia: no se toca
    banco.registra(verificadas(7))  # Z5-22: verificada es la que tiene su OK, no la que esta en el listado
    assert banco.sube(d) == 0
    vieja = nombre(AHORA - timedelta(days=7))
    assert [o for o in d.ordenes if o.startswith("DELE")] == [f"DELE {vieja}", f"DELE {vieja}.sha256"]
    assert d.f[HOY][0] == banco.contenido and f"{HOY}.sha256" in d.f and f"{HOY}.parcial" not in d.f
    assert all(n in d.f for n in AJENOS)
    assert sum(cf.es_copia(n) for n in d.f) == 7
    f = banco.filas()[-1]
    assert (f["estado"], f["nombre"], f["bytes"], f["borrados"]) == ("OK", HOY, str(len(banco.contenido)), "borrados=2")
    assert f["sha256"] == hashlib.sha256(banco.contenido).hexdigest()
    # el orden: STOR .parcial, RETR .parcial, RNFR/RNTO, STOR .sha256, y solo despues los DELE
    i = {o.split()[0] + (" sha" if o.endswith(".sha256") else ""): k for k, o in enumerate(d.ordenes)}
    assert i["USER"] < i["STOR"] < i["RETR"] < i["RNFR"] < i["STOR sha"] < i["DELE"]
    assert f"STOR {HOY}.parcial" in d.ordenes and f"RETR {HOY}.parcial" in d.ordenes


def test_a_siete_verificadas_no_borra_nada(banco):
    d = Destino({**verificadas(6), **AJENOS})
    assert banco.sube(d) == 0
    assert not [o for o in d.ordenes if o.startswith("DELE")] and banco.filas()[-1]["borrados"] == "borrados=0"


def test_a_si_la_de_hoy_falla_no_borra_nada(banco):
    d = Destino({**verificadas(9), **AJENOS})
    d.corrompe = True
    assert banco.sube(d) == 1
    assert [o for o in d.ordenes if o.startswith("DELE")] == [f"DELE {HOY}.parcial"]
    assert sum(cf.es_copia(n) for n in d.f) == 9


def test_a_parcial_viejo_se_borra_el_reciente_no(banco):
    viejo = nombre(AHORA - timedelta(days=3)) + ".parcial"
    reciente = nombre(AHORA - timedelta(hours=2)) + ".parcial"
    d = Destino({**verificadas(3), viejo: (b"p", AHORA - timedelta(days=1, seconds=1)),
                 reciente: (b"p", AHORA - timedelta(hours=23)), **AJENOS})
    assert banco.sube(d) == 0
    assert viejo not in d.f and reciente in d.f and all(n in d.f for n in AJENOS)


def test_a_ya_verificada_nada_y_no_sube(banco):
    d = Destino()
    assert banco.sube(d) == 0
    d.ordenes.clear()
    assert banco.sube(d, AHORA + timedelta(hours=12)) == 0
    # Z5-22: lee su .sha256 del destino (un centenar de bytes) para contarla; la copia, ni subirla ni bajarla
    assert banco.filas()[-1]["estado"] == "NADA"
    assert [o for o in d.ordenes if o.startswith(("STOR", "RETR"))] == [f"RETR {HOY}.sha256"]


def test_a_retencion_pura_nada_si_hoy_no_esta():
    lst = {n: {"type": "file", "size": str(len(b)), "modify": f"{t:%Y%m%d%H%M%S}"} for n, (b, t) in verificadas(9).items()}
    buenas = {n for n in lst if cf.es_copia(n)}  # Z5-22: solo cuentan, y solo se borran, las que se dan por verificadas
    assert cf.retencion(lst, HOY, AHORA, buenas) == []
    hoy = nombre(AHORA - timedelta(days=1))
    assert len(cf.retencion(lst, hoy, AHORA, buenas)) == 4  # 9 verificadas: sobran 2, con su .sha256
    assert cf.retencion(lst, hoy, AHORA) == []  # sin saber cuales lo estan, ninguna


# ---- (b) (c) (d) lo que falla, y que no hace ----
def test_b_huella_distinta_fallo_y_user_nunca_enviado(banco):
    d = Destino(verificadas(8), der=b"otro-certificado")
    assert banco.sube(d) == 1
    assert d.ordenes.count("USER") == 0 and d.ordenes[:2] == ["CONNECT", "AUTH TLS"]
    assert not [o for o in d.ordenes if o.startswith(("STOR", "DELE", "MLSD"))]
    f = banco.filas()[-1]
    assert f["estado"] == "FALLO" and "huella" in f["motivo"]


def test_c_sha_local_distinto_fallo_sin_conectar(banco):
    banco.copia(HOY, banco.contenido, sha="0" * 64)
    d = Destino()
    assert banco.sube(d) == 1
    assert d.ordenes == [] and banco.filas()[-1]["estado"] == "FALLO"


def test_c_sin_su_sha256_fallo_sin_conectar(banco):
    (banco.origen / f"{HOY}.sha256").unlink()
    d = Destino()
    assert banco.sube(d) == 1 and d.ordenes == []


def test_d_rebajada_difiere_un_byte_fallo_sin_renombrar_ni_borrar(banco):
    antes = {**verificadas(8), **AJENOS}
    d = Destino(antes)
    d.corrompe = True
    assert banco.sube(d) == 1
    assert not [o for o in d.ordenes if o.startswith("RNFR")]
    assert [o for o in d.ordenes if o.startswith("DELE")] == [f"DELE {HOY}.parcial"]
    assert d.f == antes  # el .parcial quitado y lo demas intacto
    f = banco.filas()[-1]
    assert f["estado"] == "FALLO" and "rebajada" in f["motivo"]


# ---- (e) la clave no sale ----
def test_e_la_clave_no_sale_en_argv_stdout_ni_registro(banco, capsys, monkeypatch):
    argvs = []
    real = subprocess.run

    def espia(args, *a, **kw):
        argvs.append(list(args))
        return real(args, *a, **kw)

    monkeypatch.setattr(cf.subprocess, "run", espia)
    prod = banco.raiz / "prod"
    prod.write_text(f"#!/bin/sh\necho {HOY}\n")
    prod.chmod(0o755)
    casos = []
    for prepara in (lambda d: None, lambda d: setattr(d, "rechaza_login", True),
                    lambda d: setattr(d, "caido", True), lambda d: setattr(d, "corrompe", True)):
        d = Destino(verificadas(8))
        prepara(d)
        casos.append(banco.sube(d))
        casos.append(cf.main(banco.argv("comprueba"), AHORA, d.fabrica))
    assert casos == [0, 0, 1, 2, 2, 2, 1, 1]  # OK; login rechazado; caido; rebajada mala (el destino no la tiene)
    sale = capsys.readouterr()
    escrito = [sale.out, sale.err, banco.reg.read_text(), *(" ".join(a) for a in argvs)]
    assert argvs and sum(x.count(CLAVE) for x in escrito) == 0
    assert "530" in banco.reg.read_text()  # el rechazo se dice por su codigo


# ---- (h) el canal de datos reanuda la sesion TLS del de control ----
def test_h_canal_de_datos_reanuda_la_sesion(monkeypatch):
    sesion, crudo, visto = object(), object(), {}

    class Ctx:
        def wrap_socket(self, sock, **kw):
            visto.update(kw, sock=sock)
            return "envuelto"

    monkeypatch.setattr(ftplib.FTP, "ntransfercmd", lambda self, cmd, rest=None: (crudo, 7))
    f = cf._FTPS(context=Ctx())
    f.host, f.sock, f._prot_p = "destino.invalid", types.SimpleNamespace(session=sesion), True
    assert f.ntransfercmd("RETR x") == ("envuelto", 7)
    assert visto["session"] is sesion and visto["sock"] is crudo


# ---- (f) K126, corrido por su ruta ----
def _puerto_cerrado() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _k126(banco, prod_lista: list[str], filas: list[str]) -> tuple[int, str]:
    prod = banco.raiz / "prod"
    prod.write_text("#!/bin/sh\n" + "".join(f"echo {n}\n" for n in prod_lista))
    prod.chmod(0o755)
    banco.reg.write_text("".join(f + "\n" for f in filas))
    env = {k: v for k, v in os.environ.items() if not k.startswith("COPIA_FUERA_")}
    env.update(COPIA_FUERA_CONF=str(banco.conf), COPIA_FUERA_ORIGEN=str(banco.origen),
               COPIA_FUERA_REG=str(banco.reg), COPIA_FUERA_PROD=str(prod))
    r = subprocess.run([str(CHECK)], env=env, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


def _fila(t: datetime, estado: str, n: str, b: int) -> str:
    return "\t".join([f"{t:%Y-%m-%dT%H:%M:%SZ}", estado, n, "a" * 64, str(b), "1.0", "1.0", "borrados=0", "m"])


@pytest.fixture
def k126(banco):
    """Reloj de verdad (el check corre aparte): la copia del archivo es de hace 6 h; el destino, caido."""
    ahora = datetime.now(UTC).replace(microsecond=0)
    n = nombre(ahora - timedelta(hours=6))
    for f in list(banco.origen.iterdir()):
        f.unlink()
    banco.copia(n, b"c" * 10)
    banco.huella(host="127.0.0.1", puerto=_puerto_cerrado())
    return banco, ahora, n


def test_f_registro_de_cinco_dias_rojo_y_destino_caido_c_sin_juzgar(k126):
    banco, ahora, n = k126
    rc, out = _k126(banco, [n], [_fila(ahora - timedelta(days=5), "OK", n, 10)])
    assert rc == 1 and out.startswith("(b) ROJO"), out
    assert "(c) SIN JUZGAR: destino: no responde" in out and "(a) BIEN" in out, out


def test_f_140_mas_de_30_h_por_delante_rojo(k126):
    banco, ahora, n = k126
    nuevo = nombre(ahora - timedelta(hours=6) + timedelta(hours=30, seconds=1))
    rc, out = _k126(banco, ["total 8", nuevo, n], [_fila(ahora - timedelta(hours=1), "OK", n, 10)])
    assert rc == 1 and out.startswith("(a) ROJO") and "(b) BIEN" in out, out
    rc, out = _k126(banco, [nombre(ahora - timedelta(hours=6) + timedelta(hours=30)), n],
                    [_fila(ahora - timedelta(hours=1), "OK", n, 10)])
    assert rc == 2 and "(a) BIEN" in out and "(c) SIN JUZGAR" in out, out  # 30 h justas no: tope incluido


def test_f_sin_destino_conf_sin_juzgar_con_el_paso(k126):
    banco, ahora, n = k126
    (banco.conf / "destino.conf").unlink()
    rc, out = _k126(banco, [n], [_fila(ahora - timedelta(days=5), "OK", n, 10)])
    assert rc == 2 and out.startswith("SIN JUZGAR") and "destino.conf" in out and "el operador" in out, out


def test_f_destino_que_contesta_c_juzga_bytes(banco, capsys):
    prod = banco.raiz / "prod"
    prod.write_text(f"#!/bin/sh\necho {HOY}\n")
    prod.chmod(0o755)
    d = Destino()
    assert banco.sube(d) == 0
    assert cf.main(banco.argv("comprueba"), AHORA, d.fabrica) == 0
    assert "(c) BIEN" in capsys.readouterr().out.splitlines()[-1]
    d.f[HOY] = (b"corta", AHORA)
    assert cf.main(banco.argv("comprueba"), AHORA, d.fabrica) == 1
    assert capsys.readouterr().out.startswith("(c) ROJO")
    d.der = b"impostor"
    assert cf.main(banco.argv("comprueba"), AHORA, d.fabrica) == 1
    out = capsys.readouterr().out
    assert out.startswith("(c) ROJO") and "huella" in out and d.ordenes.count("USER") == 3  # el impostor no lo vio

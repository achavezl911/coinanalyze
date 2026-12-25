"""Puerta de 140 en una raíz temporal. Ningún comando consulta la máquina real."""

import contextlib
import fcntl
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/archivo"))

DEPLOY = Path(__file__).resolve().parents[1] / "deploy/140"
SHA = "abc123de" * 5
CONF = "10-coinalyze-recarga.conf"
NUEVA = "20-coinalyze-nueva.conf"
RECARGA = "systemctl reload postgresql@17-main"
CONEXION = "192.0.2.1 1234 192.0.2.2 22"

DOBLE = r"""#!/bin/bash
set -eu
cmd=${0##*/}
printf '%s %s\n' "$cmd" "$*" >> "$TRAZA"
case $cmd in
  mv)
    /usr/bin/mv "$@"
    if [[ $FALLO == huella && $(cat "${!#}") == nuevo ]]; then
        echo dañado > "${!#}"
    fi ;;
  install)
    printf 'dueño %s\n' "$COINOP_DUENO" >> "$TRAZA"
    exec /usr/bin/install "$@" ;;
  runuser)
    [[ $1 == -u && $2 == postgres && $3 == -- && $4 == psql ]]
    shift 3
    exec "$@" ;;
  psql)
    case $* in
      *pg_file_settings*)
        if [[ $FALLO == consulta ]]; then exit 3; fi
        if [[ $FALLO == config ]]; then echo 'linea 5|error de sintaxis'; fi ;;
      *pending_restart*) echo 'max_connections|100' ;;
      *) exit 4 ;;
    esac ;;
  systemctl)
    case $1 in
      reload)
        cd "$COINOP_RAIZ/etc/postgresql/17/main/conf.d"
        sha256sum -- *.conf >> "$TRAZA"
        if [[ $FALLO == recarga ]]; then exit 1; fi ;;
      show) printf 'WantedBy=coinalyze-api.service\nPartOf=coinalyze-api.service\n' ;;
    esac ;;
  systemd-run) exit "$RC_LIQ" ;;
  journalctl) echo 'salida del diario' ;;
esac
"""


def foto(raiz):
    return {
        f.relative_to(raiz): (
            f.lstat().st_mode,
            f.readlink() if f.is_symlink() else f.read_bytes() if f.is_file() else None,
        )
        for f in raiz.rglob("*")
        if f != raiz / "var/log/coin-op.log"
    }


class Maquina:
    def __init__(self, tmp):
        self.raiz = tmp / "raiz"
        self.actual = self.raiz / "opt/coinalyze/current"
        self.release = self.actual.parent / "releases" / SHA / "deploy/140"
        self.conf = self.raiz / "etc/postgresql/17/main/conf.d"
        self.sbin = self.raiz / "usr/local/sbin"
        self.cerrojo = self.raiz / "run/lock/deploy-coinalyze.lock"
        self.log = self.raiz / "var/log/coin-op.log"
        self.bin = tmp / "bin"
        self.traza = tmp / "traza"
        for d in (self.release / "postgresql", self.conf, self.sbin,
                  self.cerrojo.parent, self.log.parent, self.bin):
            d.mkdir(parents=True)
        self.actual.symlink_to(f"releases/{SHA}")
        self.cerrojo.write_bytes(b"sin truncar")
        for nombre in ("coin-op", "deploy-coinalyze"):
            (self.release / nombre).write_bytes(b"nuevo")
            (self.sbin / nombre).write_bytes(b"anterior")
            (self.sbin / nombre).chmod(0o750)
        shutil.copyfile(DEPLOY / "unidades.txt", self.release / "unidades.txt")
        (self.release / "postgresql" / CONF).write_bytes(b"cambio")
        (self.release / "postgresql" / NUEVA).write_bytes(b"alta")
        (self.conf / CONF).write_bytes(b"antes\n")
        (self.conf / CONF).chmod(0o640)
        (self.conf / "local.conf").write_bytes(b"intacto")
        for nombre in ("mv", "install", "runuser", "psql", "systemctl", "journalctl", "systemd-run", "logger"):
            doble = self.bin / nombre
            doble.write_text(DOBLE)
            doble.chmod(0o755)

    def llama(self, *args, rc=0, fallo="", rc_liq=0, conexion=CONEXION, entrada=None):
        env = dict(PATH=f"{self.bin}:/usr/bin:/bin", TRAZA=str(self.traza),
                   COINOP_RAIZ=str(self.raiz), FALLO=fallo, RC_LIQ=str(rc_liq))
        if conexion:
            env["SSH_CONNECTION"] = conexion
        antes = self.log.read_text().splitlines() if self.log.exists() else []
        self.traza.write_text("")
        with (self.bin.parent / "entrada").open("w+b") as llega:
            llega.write(entrada or b"")
            llega.seek(0)
            r = subprocess.run([DEPLOY / "coin-op", *args], env=env, capture_output=True,
                               stdin=llega, text=True, timeout=60)
        assert r.returncode == rc, (r.stdout, r.stderr)
        lineas = self.log.read_text().splitlines()
        assert lineas[:-1] == antes and len(lineas) == len(antes) + 1
        linea = lineas[-1]
        assert re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ ", linea)
        assert f"release={SHA if self.actual.resolve() == self.release.parents[1] else '-'} " in linea
        assert conexion in linea.replace("\\ ", " ") and linea.endswith(f" rc={rc}")
        for a in args:
            if re.fullmatch(r"[a-zA-Z0-9./-]+", a):
                assert a in linea
        traza = self.traza.read_text().splitlines()
        assert [x for x in traza if x.startswith("logger ")] == [f"logger -t coin-op -- {linea}"]
        self.llamadas = traza[:-1]
        return r.stdout + r.stderr

    def rechaza(self, *args, rc=2, entrada=None):
        antes = foto(self.raiz)
        self.dicho = self.llama(*args, rc=rc, entrada=entrada)
        assert foto(self.raiz) == antes
        assert self.llamadas == []


@pytest.fixture
def m(tmp_path):
    return Maquina(tmp_path)


def test_estado_compara_ambos_lados_y_consulta_como_postgres(m):
    (m.conf / "igual.conf").write_bytes(b"igual")
    (m.release / "postgresql/igual.conf").write_bytes(b"igual")
    antes = foto(m.raiz)
    texto = m.llama("estado", fallo="config")
    assert foto(m.raiz) == antes
    for dato in (SHA, "coin-op difiere", "deploy-coinalyze difiere", f"{CONF} difiere",
                 f"{NUEVA} difiere sha256 instalado=ausente", "local.conf difiere", "igual.conf igual",
                 "release=ausente", "max_connections|100", "error de sintaxis"):
        assert dato in texto
    for contenido in (b"nuevo", b"anterior"):
        assert texto.count(hashlib.sha256(contenido).hexdigest()) == 2
    assert sum(x.startswith("runuser -u postgres -- psql ") for x in m.llamadas) == 2
    assert any("pg_settings" in x and "pending_restart" in x for x in m.llamadas)
    assert any("pg_file_settings" in x and "error IS NOT NULL" in x for x in m.llamadas)


def test_instala_configuracion_y_retira_solo_la_pedida(m):
    assert "max_connections|100" in m.llama("pg-conf-instala")
    assert m.llamadas.count(RECARGA) == 1
    assert m.llamadas.count("dueño postgres:postgres") == 2
    assert any("pg_file_settings" in x for x in m.llamadas)
    for f in (CONF, NUEVA):
        assert (m.conf / f).read_bytes() == (m.release / "postgresql" / f).read_bytes()
        assert (m.conf / f).stat().st_mode & 0o7777 == 0o644
    assert (m.conf / "local.conf").read_bytes() == b"intacto"
    antes = foto(m.conf)
    m.llama("pg-conf-retira", NUEVA)
    del antes[Path(NUEVA)]
    assert foto(m.conf) == antes and m.llamadas.count(RECARGA) == 1


@pytest.mark.parametrize("fallo", ["config", "consulta", "recarga"])
def test_revierte_antes_de_la_segunda_recarga(m, fallo):
    antes = foto(m.conf)
    texto = m.llama("pg-conf-instala", fallo=fallo, rc=1)
    assert foto(m.conf) == antes
    if fallo == "config":
        assert "error de sintaxis" in texto
    assert m.llamadas.count(RECARGA) == 2
    primera = m.llamadas.index(RECARGA)
    segunda = m.llamadas.index(RECARGA, primera + 1)
    for indice, contenido in ((primera, b"cambio"), (segunda, b"antes\n")):
        assert m.llamadas[indice + 1] == f"{hashlib.sha256(contenido).hexdigest()}  {CONF}"
    assert m.llamadas[primera + 2].endswith(NUEVA)
    assert m.llamadas[segunda + 2].endswith("local.conf")


@pytest.mark.parametrize(("verbo", "nombre"), [
    ("puerta-instala", "coin-op"), ("desplegador-instala", "deploy-coinalyze"),
])
def test_sustitucion_atomica_y_copia_utc(m, verbo, nombre):
    destino = m.sbin / nombre
    with destino.open("rb") as original:
        m.llama(verbo)
        assert original.read() == b"anterior"
    copia, = m.sbin.glob(f"{nombre}.antes-*")
    assert re.fullmatch(r".+\.antes-\d{8}T\d{6}Z", copia.name)
    assert copia.read_bytes() == b"anterior" and destino.read_bytes() == b"nuevo"
    assert destino.stat().st_mode & 0o7777 == 0o750
    assert "dueño root:root" in m.llamadas


def test_despliegue_en_curso(m):
    with m.cerrojo.open() as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        m.rechaza("desplegador-instala", rc=1)


def test_si_la_huella_instalada_no_coincide_recupera_el_anterior(m):
    assert "SHA256" in m.llama("desplegador-instala", fallo="huella", rc=1)
    assert (m.sbin / "deploy-coinalyze").read_bytes() == b"anterior"
    assert len(list(m.sbin.glob("deploy-coinalyze.antes-*"))) == 1


@pytest.mark.parametrize("unidad", ["coinalyze-libro.service", "coinalyze-backup.timer"])
def test_reenable(m, unidad):
    texto = m.llama("unidad-reenable", unidad)
    assert m.llamadas[:2] == ["systemctl daemon-reload", f"systemctl reenable {unidad}"]
    assert m.llamadas[2].startswith("systemctl show ")
    for dato in ("WantedBy", "PartOf"):
        assert dato in m.llamadas[2] and dato + "=" in texto


@pytest.mark.parametrize(("verbo", "opciones", "rc"), [
    ("restaura-liq", "", 0),
    ("restaura-liq", "--escribe", 0),
    ("restaura-liq", "--hasta 2024-02-29", 0),
    ("restaura-liq", "--hasta 2026-12-11 --escribe", 3),
    ("canal-mudo", "--desde 2026-12-01 --hasta 2026-12-10", 0),
    ("canal-mudo", "--desde 2026-12-01 --hasta 2026-12-10 --escribe", 1),
])
def test_liquidaciones_y_diario_incluso_si_falla(m, verbo, opciones, rc):
    texto = m.llama(verbo, *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(rf"--unit=(coinop-{verbo}-[0-9TZ]+) ", orden)[1]
    programa = (f"tools/archivo/restaura_liq.py {m.raiz}/var/tmp/liq-evento"
                if verbo == "restaura-liq" else "-m app.liq_canal_mudo")
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} {m.actual}/.venv/bin/python {programa} {opciones}"
    ).rstrip()
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario
    assert "salida del diario" in texto


HUELLA = "0123456789abcdef" * 4


def _filas(m):
    f = m.raiz / "var/tmp/repara-diario/filas.tsv"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("tabla\n")
    return f


@pytest.mark.parametrize(("opciones", "rc"), [
    (f"--sha256 {HUELLA}", 0), (f"--sha256 {HUELLA} --sin-precio", 3), (f"--sha256 {HUELLA} --escribe", 1),
    (f"--sha256 {HUELLA} --sin-precio --escribe", 0), ("--deshace 1", 0), ("--deshace 123456789 --escribe", 3),
])
def test_repara_diario_y_su_diario_incluso_si_falla(m, opciones, rc):
    filas = _filas(m)
    if opciones.startswith("--deshace"):
        filas.unlink()  # deshacer sale de la base: no necesita el fichero
    texto = m.llama("repara-diario", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repara-diario-[0-9TZ]+) ", orden)[1]
    fichero = "" if opciones.startswith("--deshace") else f"{filas} "
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} {m.actual}/.venv/bin/python "
        f"tools/archivo/repara_diario.py repara {fichero}{opciones}"
    )
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario
    assert "salida del diario" in texto


def test_repara_diario_pide_su_fichero_y_no_un_enlace(m):
    m.rechaza("repara-diario", "--sha256", HUELLA)  # no esta
    filas = _filas(m)
    copia = filas.with_name("de verdad.tsv")
    filas.rename(copia)
    filas.symlink_to(copia)
    m.rechaza("repara-diario", "--sha256", HUELLA)
    filas.unlink()
    filas.mkdir()
    m.rechaza("repara-diario", "--sha256", HUELLA)
    filas.rmdir()
    # ni la carpeta puede ser un enlace
    carpeta = filas.parent.rename(filas.parent.with_name("otra"))
    (carpeta / "de verdad.tsv").rename(carpeta / "filas.tsv")
    filas.parent.symlink_to(carpeta)
    m.rechaza("repara-diario", "--sha256", HUELLA)


# ----------------------------------------------------------------- --recibe

CABECERA = b"tabla\tclave\tcolumna\tviejo\tnuevo\tfuente\n"
MIB = 1024 * 1024


def _de(n: int) -> bytes:
    """Un fichero de n bytes con la cabecera de la herramienta."""
    return (CABECERA + b"x" * n)[:n]


def _suma(crudo: bytes) -> str:
    return hashlib.sha256(crudo).hexdigest()


def _recibe(m, crudo: bytes, **kw) -> str:
    return m.llama("repara-diario", "--recibe", "--sha256", _suma(crudo), entrada=crudo, **kw)


def test_recibe_deja_el_fichero_en_su_sitio_y_no_corre_nada(m):
    (m.raiz / "var/tmp/repara-diario").mkdir(parents=True, mode=0o750)
    (m.raiz / "var/tmp/repara-diario/.recibido.AAAAAAAA").write_text("de una recepcion muerta de golpe")
    filas = m.raiz / "var/tmp/repara-diario/filas.tsv"
    crudo = CABECERA + b"open_interest_daily\tx\ty\t1\t2\t\xc3\xa9\n"
    for vez in range(2):  # el mismo dos veces: lo mismo
        dicho = _recibe(m, crudo)
        assert f"recibido {filas} bytes={len(crudo)} sha256={_suma(crudo)}" in dicho, vez
        assert filas.read_bytes() == crudo and filas.stat().st_mode & 0o7777 == 0o640
        assert [f.name for f in filas.parent.iterdir()] == ["filas.tsv"] and filas.parent.stat().st_mode & 0o7777 == 0o750
        assert [x.split()[0] for x in m.llamadas] == ["install", "dueño", "mv"] and "dueño root:coinalyze" in m.llamadas
    otro = crudo + b"mas\n"
    with filas.open("rb") as leyendo:  # una muestra lo tiene abierto: acaba de leer el suyo, entero
        _recibe(m, otro)
        assert leyendo.read() == crudo and filas.read_bytes() == otro


def test_la_cabecera_de_la_puerta_es_la_de_la_herramienta(m):
    from repara_diario_siembra import rd

    assert ("\t".join(rd.CABECERA) + "\n").encode() == CABECERA


@pytest.mark.parametrize(("n", "vale"), [(0, False), (len(CABECERA) - 1, False), (len(CABECERA), True), (4 * MIB, True), (4 * MIB + 1, False)])
def test_recibe_los_tamanos_de_borde(m, n, vale):
    (m.raiz / "var/tmp").mkdir()
    crudo = _de(n)
    if vale:
        _recibe(m, crudo)
        assert (m.raiz / "var/tmp/repara-diario/filas.tsv").stat().st_size == n
    else:
        m.rechaza("repara-diario", "--recibe", "--sha256", _suma(crudo), entrada=crudo)
        assert not (m.raiz / "var/tmp/repara-diario").exists()


@pytest.mark.parametrize("averia", ["otra huella", "cortado", "sin cabecera", "BOM", "un byte nulo en la cabecera", "CRLF"])
@pytest.mark.parametrize("habia", [False, True])
def test_recibe_nada_queda_de_lo_que_no_vale(m, averia, habia):
    (m.raiz / "var/tmp").mkdir()
    if habia:
        _recibe(m, CABECERA + b"el de antes\n")
    bueno = CABECERA + b"linea\n"
    pedido, llega = {
        "otra huella": (HUELLA, bueno), "cortado": (_suma(bueno), bueno[:-1]), "sin cabecera": (_suma(b"#!/bin/sh\n"), b"#!/bin/sh\n"),
        "BOM": (_suma(b"\xef\xbb\xbf" + bueno), b"\xef\xbb\xbf" + bueno), "CRLF": (_suma(bueno.replace(b"\n", b"\r\n")), bueno.replace(b"\n", b"\r\n")),
        "un byte nulo en la cabecera": (_suma(b"ta\0" + bueno[2:]), b"ta\0" + bueno[2:])}[averia]
    m.rechaza("repara-diario", "--recibe", "--sha256", pedido, entrada=llega)  # foto igual: tambien el de antes
    assert ("no es el pedido" if averia in ("otra huella", "cortado") else "cabecera") in m.dicho


def test_recibe_no_se_fia_de_una_carpeta_ajena_ni_de_un_enlace(m, tmp_path):
    crudo, tmp = CABECERA + b"x\n", m.raiz / "var/tmp"
    args = ("repara-diario", "--recibe", "--sha256", _suma(crudo))
    carpeta, fuera = tmp / "repara-diario", tmp_path / "fuera"
    fuera.mkdir(mode=0o750)
    tmp.mkdir()
    carpeta.symlink_to(fuera)
    m.rechaza(*args, entrada=crudo)
    assert list(fuera.iterdir()) == []
    carpeta.unlink()
    carpeta.write_text("un fichero")
    m.rechaza(*args, entrada=crudo)
    carpeta.unlink()
    for modo in (0o777, 0o770, 0o752):
        carpeta.mkdir()
        carpeta.chmod(modo)
        m.rechaza(*args, entrada=crudo)
        carpeta.rmdir()
    # otro dueño: un stat que lo dice, porque aqui no se puede crear como otro usuario
    carpeta.mkdir(mode=0o750)
    doble = m.bin / "stat"
    doble.write_text('#!/bin/bash\nif [[ $2 == %u ]]; then echo 4242; else exec /usr/bin/stat "$@"; fi\n')
    doble.chmod(0o755)
    m.rechaza(*args, entrada=crudo)
    doble.unlink()
    destino = carpeta / "filas.tsv"
    ajeno = tmp_path / "ajeno"
    ajeno.write_text("intacto")
    destino.symlink_to(ajeno)
    m.rechaza(*args, entrada=crudo)
    destino.unlink()
    destino.mkdir()
    m.rechaza(*args, entrada=crudo)
    destino.rmdir()
    assert ajeno.read_text() == "intacto"
    m.llama(*args, entrada=crudo)
    assert destino.read_bytes() == crudo


def test_recibe_dos_a_la_vez_la_segunda_se_niega(m):
    (m.raiz / "var/tmp").mkdir()
    crudo = CABECERA + b"x\n"
    _recibe(m, crudo)
    with _abre(m.raiz / "var/tmp/repara-diario") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        m.rechaza("repara-diario", "--recibe", "--sha256", _suma(crudo), rc=1, entrada=crudo)


@contextlib.contextmanager
def _abre(carpeta: Path):
    fd = os.open(carpeta, os.O_RDONLY)
    try:
        yield fd
    finally:
        os.close(fd)


@pytest.mark.parametrize("args", [
    (), ("--sha256",), ("--sha256", HUELLA[:-1]), ("--sha256", HUELLA.upper()), ("--sha256", HUELLA + " "),
    ("--sha256", HUELLA[:32] + " " + HUELLA[33:]), ("--sha256", "../" + HUELLA[3:]), ("--sha256", HUELLA + "\n"),
    ("/tmp/otro.tsv", "--sha256", HUELLA), ("--sha256", HUELLA, "/tmp/otro.tsv"), ("--sha256", HUELLA, "--dsn", "otra"),
    ("--sha256", HUELLA, "--escribe", "--sin-precio"), ("--sha256", HUELLA, "--escribe", "--escribe"),
    ("--sha256", HUELLA, "--sin-precio", "--escribe", "--escribe"), ("--sha256", HUELLA, ""), ("--escribe",),
    ("--sha256", HUELLA, "--deshace", "1"), ("--deshace",), ("--deshace", "0"), ("--deshace", "-1"), ("--deshace", "1 2"),
    ("--deshace", "../1"), ("--deshace", "1234567890"), ("--deshace", "1", "--sin-precio"), ("--deshace", "1", "--escribe", "x"),
    ("--deshace", "$(id)"), ("extrae", "--dsn", "x"),
    ("--recibe",), ("--recibe", "--sha256"), ("--recibe", "--sha256", HUELLA[:-1]), ("--recibe", "--sha256", HUELLA.upper()),
    ("--recibe", HUELLA, "--sha256"), ("--recibe", "--sha256", HUELLA, "--escribe"), ("--recibe", "--sha256", HUELLA, "/tmp/x"),
    ("--recibe", "/tmp/x", "--sha256", HUELLA), ("--sha256", HUELLA, "--recibe"), ("--recibe", "--deshace", "1"),
])
def test_repara_diario_rechaza_sin_efectos(m, args):
    _filas(m)
    m.rechaza("repara-diario", *args)


# ----------------------------------------------------------------- repone-oi (L63-OI): los mismos limites, otra carpeta

CABECERA_OI = b"tabla\tclave\toi_open\toi_high\toi_low\toi_close\tfuente\tsha256_origen\n"


@pytest.mark.parametrize(("opciones", "rc"), [
    (f"--sha256 {HUELLA}", 0), (f"--sha256 {HUELLA} --escribe", 3), ("--deshace 7", 0), ("--deshace 7 --escribe", 1)])
def test_repone_oi_corre_como_coinalyze_con_su_fichero_fijo(m, opciones, rc):
    crudo = CABECERA_OI + b"linea\n"
    (m.raiz / "var/tmp").mkdir()
    m.llama("repone-oi", "--recibe", "--sha256", _suma(crudo), entrada=crudo)
    filas = m.raiz / "var/tmp/repone-oi/filas.tsv"
    assert filas.read_bytes() == crudo and not (m.raiz / "var/tmp/repara-diario").exists()
    antes = foto(m.raiz)
    m.llama("repone-oi", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repone-oi-[0-9TZ]+) ", orden)[1]
    fichero = "" if opciones.startswith("--deshace") else f"{filas} "
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} {m.actual}/.venv/bin/python tools/archivo/repone_oi.py repone {fichero}{opciones}")
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario and foto(m.raiz) == antes


def test_cada_verbo_recibe_solo_lo_suyo(m):
    import repone_oi

    assert ("\t".join(repone_oi.CABECERA) + "\n").encode() == CABECERA_OI
    (m.raiz / "var/tmp").mkdir()
    for verbo, ajena in (("repone-oi", CABECERA), ("repara-diario", CABECERA_OI)):
        m.rechaza(verbo, "--recibe", "--sha256", _suma(ajena), entrada=ajena)
        assert "cabecera" in m.dicho


@pytest.mark.parametrize("args", [
    (), ("--sha256",), ("--sha256", HUELLA[:-1]), ("--sha256", HUELLA, "--sin-precio"), ("--sha256", HUELLA, "/tmp/otro.tsv"),
    ("/tmp/otro.tsv", "--sha256", HUELLA), ("--sha256", HUELLA, "--escribe", "--escribe"), ("--escribe",), ("--deshace",),
    ("--deshace", "0"), ("--deshace", "../1"), ("--deshace", "1", "--sha256", HUELLA), ("--deshace", "1", "--sin-precio"),
    ("extrae", "--desde", "x"), ("--recibe",), ("--recibe", "--sha256", HUELLA, "--escribe"), ("--sha256", HUELLA, "--dsn", "x")])
def test_repone_oi_rechaza_sin_efectos(m, args):
    filas = m.raiz / "var/tmp/repone-oi/filas.tsv"
    filas.parent.mkdir(parents=True)
    filas.write_text("tabla\n")
    m.rechaza("repone-oi", *args)


# ----------------------------------------------------------------- repone-oi-historia (L77): los mismos, por lotes


@pytest.mark.parametrize(("opciones", "rc"), [
    (f"--sha256 {HUELLA}", 0), (f"--sha256 {HUELLA} --escribe", 3), (f"--sha256 {HUELLA} --lotes 1 --escribe", 1),
    (f"--sha256 {HUELLA} --lotes 9999", 0), ("--deshace 7", 0), ("--deshace 7 --escribe", 1)])
def test_repone_oi_historia_corre_como_coinalyze_con_su_fichero_fijo(m, opciones, rc):
    import repone_oi

    crudo = ("\t".join(repone_oi.CABECERA_DIA) + "\nlinea\n").encode()
    (m.raiz / "var/tmp").mkdir()
    m.llama("repone-oi-historia", "--recibe", "--sha256", _suma(crudo), entrada=crudo)
    filas = m.raiz / "var/tmp/repone-oi-historia/filas.tsv"
    assert filas.read_bytes() == crudo and not (m.raiz / "var/tmp/repone-oi").exists()
    m.rechaza("repone-oi", "--recibe", "--sha256", _suma(crudo), entrada=crudo)  # cada uno, solo lo suyo
    m.rechaza("repone-oi-historia", "--recibe", "--sha256", _suma(CABECERA_OI), entrada=CABECERA_OI)
    antes, m.llamadas[:] = foto(m.raiz), []
    m.llama("repone-oi-historia", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repone-oi-historia-[0-9TZ]+) ", orden)[1]
    fichero = "" if opciones.startswith("--deshace") else f"{filas} "
    assert orden.endswith(f"{m.actual}/.venv/bin/python tools/archivo/repone_oi.py repone-historia {fichero}{opciones}")
    assert "-p User=coinalyze " in orden and f"-u {unidad}" in diario and foto(m.raiz) == antes


@pytest.mark.parametrize("args", [
    (), ("--sha256",), ("--sha256", HUELLA[:-1]), ("--sha256", HUELLA, "/tmp/otro.tsv"), ("--sha256", HUELLA, "--sin-precio"),
    ("--sha256", HUELLA, "--lotes"), ("--sha256", HUELLA, "--lotes", "0"), ("--sha256", HUELLA, "--lotes", "-1"),
    ("--sha256", HUELLA, "--lotes", "10000"), ("--sha256", HUELLA, "--escribe", "--lotes", "1"), ("--lotes", "1", "--sha256", HUELLA),
    ("--sha256", HUELLA, "--lotes", "1", "--escribe", "--escribe"), ("--deshace", "0"), ("--deshace", "1", "--lotes", "1"),
    ("--escribe",), ("--sha256", HUELLA, "--dsn", "x"), ("extrae-historia", "--desde", "x"), ("--recibe", "--sha256", HUELLA, "--escribe")])
def test_repone_oi_historia_rechaza_sin_efectos(m, args):
    filas = m.raiz / "var/tmp/repone-oi-historia/filas.tsv"
    filas.parent.mkdir(parents=True)
    filas.write_text("tabla\n")
    m.rechaza("repone-oi-historia", *args)


def test_los_lotes_solo_son_de_la_historia(m):
    for verbo in ("repone-oi", "repara-diario"):
        filas = m.raiz / f"var/tmp/{verbo}/filas.tsv"
        filas.parent.mkdir(parents=True)
        filas.write_text("tabla\n")
        m.rechaza(verbo, "--sha256", HUELLA, "--lotes", "1")


def test_repone_oi_pide_su_fichero_y_no_un_enlace(m):
    m.rechaza("repone-oi", "--sha256", HUELLA)
    filas = m.raiz / "var/tmp/repone-oi/filas.tsv"
    filas.parent.mkdir(parents=True)
    filas.symlink_to(_filas(m))  # el de repara-diario, que si es regular
    m.rechaza("repone-oi", "--sha256", HUELLA)


@pytest.mark.parametrize("args", [
    (), ("desconocido",), ("estado", "extra"), ("puerta-instala", "/tmp/otro"),
    ("desplegador-instala", "otro"), ("pg-conf-instala", "extra"),
    ("pg-conf-retira", "../" + CONF), ("pg-conf-retira", "local.conf"),
    ("pg-conf-retira", NUEVA), ("pg-conf-retira", CONF, "extra"),
    ("unidad-reenable", "coinalyze-ai-bridge.service"),
    ("unidad-reenable", "coinalyze-backup.service.d/10-current.conf"),
    ("unidad-reenable", "../coinalyze-libro.service"), ("unidad-reenable", "--now.service"),
    ("restaura-liq", "--hasta"), ("restaura-liq", "--hasta", "2026-02-29"),
    ("restaura-liq", "--hasta", "20261212"), ("restaura-liq", "--dsn", "otra"),
    ("restaura-liq", "--escribe", "--escribe"), ("restaura-liq", ""),
    ("canal-mudo", "--desde", "2026-01-01"), ("canal-mudo", "--hasta", "2026-01-01"),
    ("canal-mudo", "--desde", "2026-1-01", "--hasta", "2026-12-13"),
    ("canal-mudo", "--desde", "2026-01-01", "--hasta", "2026-12-13T00:00"),
    ("canal-mudo", "--desde", "2026-01-01", "--hasta", "2026-12-13", "--otro"),
    ("repara-cierres", "--deshace"), ("repara-cierres", "--deshace", "--escribe"), ("repara-cierres", "--escribe", "--escribe"),
    ("repara-cierres", "--deshace", "l9m-20261223T060000000001Z", "--otro"), ("repara-cierres", "BTCUSDT"),
    ("repara-cierres", "--deshace", "l9m-20261223T060000000001Z\nx"), ("repara-cierres", "--deshace", "l9m-20261223"),
    ("repara-cierres", "--escribe", "--deshace", "l9m-20261223T060000000001Z"),
    ("repara-cierres", "--deshace", "l9m-20261223T060000000001Z", "--escribe", "--escribe"),
])
def test_rechazos_sin_efectos(m, args):
    m.rechaza(*args)


@pytest.mark.parametrize(("opciones", "rc"), [
    ("", 0), ("--escribe", 3), ("--deshace l9m-20261223T060000000001Z", 2), ("--deshace l9m-20261223T060000000001Z --escribe", 0),
])
def test_repara_cierres_corre_como_el_bot_y_con_lo_que_su_unidad_le_deja(m, opciones, rc):
    texto = m.llama("repara-cierres", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repara-cierres-[0-9TZ]+) ", orden)[1]
    assert orden.startswith(f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze-ai -p Group=coinalyze-ai ")
    # las claves las lee systemd del fichero de la unidad del bot: aqui solo va su nombre
    propias = {f"EnvironmentFile={m.raiz}/etc/coinalyze-bot/secretos.env", f"WorkingDirectory={m.actual}"}
    servicio = (DEPLOY / "coinalyze-bot.service").read_text().partition("[Service]\n")[2].partition("[Install]")[0]
    fuera = ("#", "Type=", "ExecStart=", "Restart", "TimeoutStopSec=", "StateDirectory=", "WorkingDirectory=", "EnvironmentFile=")
    suyas = {x for x in servicio.splitlines() if x and not x.startswith(fuera)}
    programa = f" {m.actual}/.venv/bin/python -m app.bot.repara_cierres {opciones}".rstrip()
    assert orden.endswith(programa)
    assert set(orden.removesuffix(programa).split(" -p ")[1:]) == suyas | propias
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario and "salida del diario" in texto


def test_el_registro_no_admite_una_segunda_linea(m):
    m.rechaza("estado", "texto\nrc=0")
    assert r"texto\nrc=0" in m.log.read_text()
    m.llama("estado", conexion="")
    assert CONEXION not in m.log.read_text().splitlines()[-1].replace("\\ ", " ")


@pytest.mark.parametrize("destino", ["legacy", "f" * 39, "g" * 40, SHA + "/mas", "../" + SHA])
def test_release_invalido(m, destino):
    m.actual.unlink()
    otro = m.actual.parent / "releases" / destino
    otro.mkdir(parents=True)
    m.actual.symlink_to(otro)
    m.rechaza("pg-conf-retira", CONF)


def test_solo_destino_del_manifiesto(m):
    (m.release / "unidades.txt").write_text("origen.service destino.service\n")
    m.rechaza("unidad-reenable", "origen.service")
    m.llama("unidad-reenable", "destino.service")


def test_no_sigue_enlaces(m):
    for f in (m.release / "coin-op", m.conf / CONF):
        f.unlink()
        f.symlink_to(m.conf / "local.conf")
    m.rechaza("puerta-instala")
    m.rechaza("pg-conf-retira", CONF)
    m.rechaza("pg-conf-instala")


@pytest.mark.parametrize("prefijo", ["", "/", "relativo", "/tmp/.."])
def test_no_admite_una_raiz_de_prueba_insegura(m, prefijo):
    env = dict(PATH=f"{m.bin}:/usr/bin:/bin", COINOP_RAIZ=prefijo, TRAZA=str(m.traza))
    r = subprocess.run([DEPLOY / "coin-op", "estado"], env=env, capture_output=True, timeout=10)
    assert r.returncode == 2 and not m.traza.exists()


# ---------------------------------------------------------------------------------- repone-velas (VEL-1)
LOTE_VELAS = "repone-velas-20261224T010203000004Z-5min-2026-08-05"


@pytest.mark.parametrize(("opciones", "rc"), [
    *((f"--desde 2026-08-04 --hasta 2026-08-08 --intervalo {i}", 0) for i in ("1min", "5min", "4hour", "daily", "ratio")),
    ("--desde 2024-02-29 --hasta 2024-03-01 --intervalo daily --escribe", 2), (f"--deshace {LOTE_VELAS}", 0), (f"--deshace {LOTE_VELAS} --escribe", 1),
    ("--desde 2026-10-27 --hasta 2026-10-28 --intervalo 1min --certifica", 0), ("--desde 2026-10-27 --hasta 2026-10-28 --intervalo 5min --certifica --escribe", 2),
])
def test_repone_velas_y_su_diario_incluso_si_falla(m, opciones, rc):
    lote = m.raiz / f"var/lib/coinalyze/repone-velas/{LOTE_VELAS}.json.gz"
    lote.parent.mkdir(parents=True)
    lote.write_bytes(b"lote")
    m.llama("repone-velas", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repone-velas-[0-9TZ]+) ", orden)[1]
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze -p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} -p StateDirectory=coinalyze/repone-velas -p StateDirectoryMode=0750 -p Nice=10 "
        f"{m.actual}/.venv/bin/python tools/archivo/repone_velas.py {opciones}")
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario


@pytest.mark.parametrize("args", [
    "", "--desde 2026-08-04 --hasta 2026-08-08", "--desde 2026-08-04 --hasta 2026-08-04 --intervalo 5min",
    "--desde 2026-08-05 --hasta 2026-08-04 --intervalo 5min", "--desde 2026-02-30 --hasta 2026-03-01 --intervalo 5min",
    "--desde 2026-08-04T10 --hasta 2026-08-05 --intervalo 5min", "--desde 2026-08-04 --hasta 2026-08-08 --intervalo 1hour",
    "--desde 2026-08-04 --hasta 2026-08-08 --intervalo 5min --dsn", "--desde 2026-08-04 --hasta 2026-08-08 --intervalo 5min --escribe x",
    "--hasta 2026-08-04 --desde 2026-08-08 --intervalo 5min", f"--deshace {LOTE_VELAS}", "--deshace ../x", f"--deshace {LOTE_VELAS}/../x",
    f"--deshace {LOTE_VELAS} --dsn", "--escribe",
    # lo recibido: aqui no hay ninguno, y nada de esto llega a mirarlo
    "--recibe", f"--recibe --sha256 {HUELLA[:-1]}", f"--recibe --sha256 {HUELLA} --escribe", f"--sha256 {HUELLA}", f"--deshace {LOTE_VELAS} --sha256 {HUELLA}",
    f"--desde 2026-08-04 --hasta 2026-08-08 --intervalo 5min --sha256 {HUELLA}", "--desde 2026-08-04 --hasta 2026-08-08 --intervalo 5min --ficheros /tmp/x",
    f"--prueba BTCUSDT-aggTrades-2026-11-02.zip --sha256 {HUELLA}", "--lee x.zip --en /tmp/x", "--junta /tmp/x",
    "--desde 2026-10-27 --hasta 2026-10-28 --intervalo daily --certifica", f"--deshace {LOTE_VELAS} --certifica", "--certifica",
    "--desde 2026-10-27 --hasta 2026-10-28 --intervalo 1min --certifica --certifica", "--desde 2026-10-27 --hasta 2026-10-28 --intervalo 1min --escribe --certifica",
])
def test_repone_velas_rechaza_lo_demas_sin_tocar_nada(m, args):
    m.rechaza("repone-velas", *args.split())


def test_repone_velas_con_lo_recibido(m):
    (m.raiz / "var/tmp").mkdir()
    crudo = b"ficheros de repone-velas\n" + b"x" * (5 * MIB)              # pasa del tope de los otros verbos
    tramo, prueba, sello = "--desde 2026-08-01 --hasta 2026-12-23 --intervalo {}", "--prueba BTCUSDT-aggTrades-{}.zip", f"--sha256 {_suma(crudo)}"
    m.llama("repone-velas", "--recibe", *sello.split(), entrada=crudo)
    recibido = m.raiz / "var/tmp/repone-velas/filas.tsv"
    assert recibido.read_bytes() == crudo and not [x for x in m.llamadas if x.startswith("systemd-run")]
    for args, mas in ((tramo.format("1min"), ""), (tramo.format("daily"), " --escribe"), (tramo.format("1min"), " --certifica --escribe"), (prueba.format("2026-11-02"), ""), (prueba.format("2026-10"), ""),
                      ("--prueba BTCUSDT-trades-2026-10-27.zip", "")):          # VEL-2: el otro fichero que se recibe
        m.llama("repone-velas", *f"{args} {sello}{mas}".split())
        assert m.llamadas[-2].endswith(f" tools/archivo/repone_velas.py {args} --ficheros {recibido} {sello}{mas}")
    for mal in (f"{tramo.format('ratio')} {sello}", f"{tramo.format('5min')} {sello} {sello}", f"{tramo.format('5min')} {sello[:-1]}",
                f"{tramo.format('5min')} --sha256", f"{tramo.format('5min')} --escribe {sello}", prueba.format("2026-11-02"),
                f"{prueba.format('2026-11-02')} {sello} --escribe", f"{prueba.format('../x')} {sello}", f"{prueba.format('2026-11-02')}/../x {sello}",
                f"--prueba /tmp/BTCUSDT-aggTrades-2026-11-02.zip {sello}", f"--prueba BTCUSDT-metrics-2026-11-02.zip {sello}",
                f"--prueba BTCUSDT-trades-2026-10.zip {sello}"):
        m.rechaza("repone-velas", *mal.split())
    m.rechaza("repone-velas", "--prueba", "BTCUSDT-aggTrades-2026-11-02.zip\n", *sello.split())
    m.rechaza("repone-velas", "--recibe", "--sha256", _suma(b"otra cosa\n"), entrada=b"otra cosa\n")
    assert recibido.read_bytes() == crudo
    recibido.unlink()
    recibido.symlink_to("/etc/hostname")
    m.rechaza("repone-velas", *f"{tramo.format('5min')} {sello}".split())           # un enlace no es un fichero regular


# ---------------------------------------------------------------------------------- hueco-libro (CAB-2)
LOTE_LIBRO = "hueco-libro-20261225T010203000004Z"
TRAMO_LIBRO = "--desde 2026-12-15T00 --hasta 2026-12-15T03 --venue coinbase_spot --activo BTC"


@pytest.mark.parametrize(("opciones", "rc"), [
    (TRAMO_LIBRO, 0), (f"{TRAMO_LIBRO} --escribe", 1), ("--desde 2026-12-15 --hasta 2026-12-16 --venue okx_swap --activo SOL", 0),
    (f"--deshace {LOTE_LIBRO}", 0), (f"--deshace {LOTE_LIBRO} --escribe", 0),
])
def test_hueco_libro_corre_como_el_servicio(m, opciones, rc):
    lote = m.raiz / f"var/lib/coinalyze/hueco-libro/{LOTE_LIBRO}.json.gz"
    lote.parent.mkdir(parents=True)
    lote.write_bytes(b"lote")
    m.llama("hueco-libro", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    assert re.search(r"--unit=coinop-hueco-libro-[0-9TZ]+ -p User=coinalyze ", orden) and "StateDirectory=coinalyze/hueco-libro " in orden
    assert orden.endswith(f"{m.actual}/.venv/bin/python scripts/libro_parado.py {opciones}") and diario.startswith("journalctl ")


@pytest.mark.parametrize("args", [
    "", "--deshace", f"--deshace {LOTE_LIBRO}", f"--deshace ../{LOTE_LIBRO}", TRAMO_LIBRO.replace("coinbase_spot", "kraken"),
    TRAMO_LIBRO.replace("BTC", "DOGE"), TRAMO_LIBRO.replace("T03", "T00"), TRAMO_LIBRO.replace("T03", "T24"), f"{TRAMO_LIBRO} --dsn",
    f"{TRAMO_LIBRO} --escribe x", TRAMO_LIBRO.replace(" --activo BTC", ""), TRAMO_LIBRO.replace("--activo", "--symbol"),
])
def test_hueco_libro_rechaza_lo_demas_sin_tocar_nada(m, args):
    m.rechaza("hueco-libro", *args.split())


def test_la_cabecera_de_lo_recibido_es_la_de_la_herramienta():
    from tools.archivo.repone_velas import CABECERA_LEIDOS
    assert f"[repone-velas]='{CABECERA_LEIDOS.decode().rstrip()}'" in (DEPLOY / "coin-op").read_text()


def test_las_ordenes_de_repone_velas_del_manual_las_admite_la_puerta(m):
    raiz = Path(__file__).resolve().parents[1]
    recibido = m.raiz / "var/tmp/repone-velas/filas.tsv"
    recibido.parent.mkdir(parents=True)
    recibido.write_bytes(b"x")
    ordenes = [x.replace("$H", HUELLA).split()[1:] for x in (raiz / "docs/OPERATIONS.md").read_text(encoding="utf-8").splitlines()
               if re.match("coin-op repone-velas --(desde 2|prueba)", x)]
    assert {x[6] for x in ordenes if x[1] == "--desde"} == {"1min", "5min", "4hour", "daily", "ratio"} and "--prueba" in {x[1] for x in ordenes}
    for x in ordenes:
        m.llama(*x)
    assert 'CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-velas")' in (raiz / "tools/archivo/repone_velas.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------- repone-cinta (LR2)
COPIA = "repone-20261222T061500123456Z-bybit_spot-2026-12-20.jsonl.gz"
VENUES = ("binance_spot", "binance_usdm", "bybit_spot", "bybit_linear", "okx_spot", "okx_swap", "coinbase_spot",
          "bitget_usdt", "deribit_perp")


def _copia(m, nombre=COPIA):
    f = m.raiz / "var/lib/coinalyze/repone-cinta" / nombre
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"copia")
    return f


@pytest.mark.parametrize(("opciones", "rc"), [
    *((f"--desde 2026-12-20 --hasta 2026-12-21 --venue {v}", 0) for v in VENUES),
    ("--desde 2024-02-29 --hasta 2024-03-01 --venue bybit_spot --escribe", 2),
    ("--desde 2026-12-31 --hasta 2027-01-01 --venue okx_swap --escribe", 1),
    ("--desde 2026-12-19T19 --hasta 2026-12-19T23 --venue bybit_spot --escribe", 0),
    ("--desde 2026-12-19T00 --hasta 2026-12-19T01 --venue bybit_spot", 0),
    ("--desde 2026-12-19 --hasta 2026-12-19T01 --venue bybit_spot", 0),
    ("--desde 2026-12-19T23 --hasta 2026-12-20 --venue bybit_spot", 0),
    ("--desde 2026-12-31T23 --hasta 2027-01-01T00 --venue bybit_spot", 0),
    (f"--deshace {COPIA}", 0), (f"--deshace {COPIA} --escribe", 1),
    ("--ordenes", 0), ("--ordenes --escribe", 0), ("--parte", 0), ("--parte --escribe", 0), ("--parte", 1),      # HUE1-S: sin venue ni fechas, y en seco si no se pide
])
def test_repone_cinta_y_su_diario_incluso_si_falla(m, opciones, rc):
    copia = _copia(m)
    texto = m.llama("repone-cinta", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repone-cinta-[0-9TZ]+) ", orden)[1]
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} "
        f"-p StateDirectory=coinalyze/repone-cinta -p StateDirectoryMode=0750 -p Nice=10 "
        f"{m.actual}/.venv/bin/python scripts/orderflow_repone.py {opciones.replace(COPIA, str(copia))}"
    )
    assert ("--escribe" in orden) == opciones.endswith("--escribe")  # sin pedirlo, no escribe
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario
    assert "salida del diario" in texto


def test_las_ordenes_de_repone_cinta_del_manual_las_admite_la_puerta(m):
    """LR8-B-R: docs/OPERATIONS.md daba las de OKX con dos --venue, y la puerta solo admite uno. Cada orden escrita, tal cual."""
    manual = (Path(__file__).resolve().parents[1] / "docs/OPERATIONS.md").read_text(encoding="utf-8")
    ordenes = [x.split()[1:] for x in manual.splitlines() if x.startswith("coin-op repone-cinta --desde 2")]
    assert {x[6] for x in ordenes} >= {"binance_usdm", "okx_spot", "okx_swap"}
    bordes = [x.split()[1:] for x in manual.splitlines() if x.startswith("coin-op bordes-cinta --d")]
    assert {x[6] for x in bordes} == {"okx_spot", "okx_swap"} and "python scripts/orderflow_bordes.py" not in manual
    for orden in ordenes + bordes:
        m.llama(*orden)
        m.llama(*orden, "--escribe")


def test_repone_cinta_los_venues_y_el_nombre_son_los_de_la_herramienta():
    raiz = DEPLOY.parents[1]
    venues = re.search(r"local venues='([^']+)'", (DEPLOY / "coin-op").read_text())[1]
    of = re.search(r"^VENUES_CELDA = \(([^)]+)\)", (raiz / "app/orderflow.py").read_text(), re.M)[1]
    assert tuple(venues.split("|")) == tuple(re.findall(r'"(\w+)"', of)) == VENUES
    herramienta = (raiz / "scripts/orderflow_repone.py").read_text()
    assert 'f"repone-{corrida}-{venue}-{dia.isoformat()}.jsonl.gz"' in herramienta and "%Y%m%dT%H%M%S%fZ" in herramienta
    assert 'CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-cinta")' in herramienta


def test_repone_cinta_solo_deshace_copias_de_su_carpeta(m):
    m.rechaza("repone-cinta", "--deshace", COPIA)  # no esta
    copia = _copia(m)
    fuera = copia.parent.parent / COPIA
    copia.rename(fuera)
    copia.symlink_to(fuera)
    m.rechaza("repone-cinta", "--deshace", COPIA)
    copia.unlink()
    copia.mkdir()
    m.rechaza("repone-cinta", "--deshace", COPIA)


@pytest.mark.parametrize("cola", [".sha256", "x", ".jsonl.gz", " ", "\n", "/../" + COPIA])
def test_repone_cinta_el_nombre_acaba_donde_acaba(m, cola):
    """Un fichero que empieza como una copia y sigue no lo es, aunque este en la carpeta (LR2-R, punto 2)."""
    _copia(m)
    if "/" not in cola:
        _copia(m, COPIA + cola)
    m.rechaza("repone-cinta", "--deshace", COPIA + cola)


def test_repone_cinta_sin_argumentos_lista_las_copias_y_no_borra(m):
    carpeta = m.raiz / "var/lib/coinalyze/repone-cinta"
    assert m.llama("repone-cinta").splitlines() == [f"0 copias; la carpeta {carpeta} ocupa 0 bytes"]      # aun no hay carpeta
    assert m.llamadas == [] and not carpeta.exists()

    def pon(venue, dia, hora="061500", sha=True, deshecho=None, escrito=b"12345"):
        f = _copia(m, f"repone-20261222T{hora}123456Z-{venue}-{dia}.jsonl.gz")                          # 5 bytes
        base = f.name.removesuffix(".jsonl.gz")
        for cola, x in ((".jsonl.gz.sha256", b"0123456789" if sha else None), (".escrito", escrito), (".deshecho", deshecho)):
            if x is not None:
                (carpeta / (base + cola)).write_bytes(x)
        return f.name

    una = pon("bybit_spot", "2026-12-20")
    dos = pon("okx_swap", "2026-12-19", hora="070000", deshecho=b"0\n")
    tres = pon("binance_spot", "2026-12-19", hora="080000", deshecho=b"12\n")
    rara = pon("bitget_usdt", "2026-12-19", hora="090000", deshecho=b"$(id)\n")
    corta = pon("coinbase_spot", "2026-12-19", hora="100000", sha=False)
    # lo que no es una copia no se lista, y lo que ocupa si se cuenta
    for nombre in ("otra.txt", ".x.tmp", una + "x", "repone-20261222T110000123456Z-otro-2026-12-19.jsonl.gz",
                   "repone-20261222T110000123456Z-bybit_spot-2026-02-30.jsonl.gz"):
        (carpeta / nombre).write_bytes(b"1234567")
    fuera = m.raiz / "fuera"
    fuera.write_bytes(b"x" * 1000)
    (carpeta / "repone-20261222T120000123456Z-bybit_spot-2026-12-19.jsonl.gz").symlink_to(fuera)
    antes = foto(m.raiz)
    assert m.llama("repone-cinta").splitlines() == [
        f"{una} día=2026-12-20 venue=bybit_spot bytes=20 sin deshacer",
        f"{dos} día=2026-12-19 venue=okx_swap bytes=22 deshecha",
        f"{tres} día=2026-12-19 venue=binance_spot bytes=23 deshecha en parte: 12 minutos no volvieron",
        f"{rara} día=2026-12-19 venue=bitget_usdt bytes=26 sin deshacer",
        f"{corta} día=2026-12-19 venue=coinbase_spot bytes=10 sin terminar: no vale y no se escribió nada con ella",
        f"5 copias; la carpeta {carpeta} ocupa {20 + 22 + 23 + 26 + 10 + 5 * 7} bytes"]
    assert m.llamadas == [] and foto(m.raiz) == antes


def test_repone_cinta_no_lista_una_carpeta_que_es_un_enlace(m):
    fuera = _copia(m).parent
    fuera.rename(m.raiz / "fuera")
    fuera.symlink_to(m.raiz / "fuera")
    assert m.llama("repone-cinta").splitlines() == [f"0 copias; la carpeta {fuera} ocupa 0 bytes"]


@pytest.mark.parametrize("args", [
    ("--escribe",), ("--desde", "2026-12-20"), ("--desde", "2026-12-20", "--hasta", "2026-12-21"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-20", "--venue", "bybit_spot"),
    ("--desde", "2026-12-21", "--hasta", "2026-12-20", "--venue", "bybit_spot"),
    ("--hasta", "2026-12-21", "--desde", "2026-12-20", "--venue", "bybit_spot"),
    ("--desde", "2026-02-29", "--hasta", "2026-03-01", "--venue", "bybit_spot"),
    ("--desde", "2026-12-20T00:00Z", "--hasta", "2026-12-21", "--venue", "bybit_spot"),
    # la misma hora, o al reves, escrita de cualquiera de las dos formas
    *(("--desde", a, "--hasta", b, "--venue", "bybit_spot") for a, b in (
        ("2026-12-20T05", "2026-12-20T05"), ("2026-12-20T05", "2026-12-20T04"), ("2026-12-20", "2026-12-20T00"),
        ("2026-12-20T00", "2026-12-20"), ("2026-12-20T05", "2026-12-20"), ("2026-12-21T00", "2026-12-20T23"))),
    # con minutos, espacios, otra ruta, hora local, o una hora que no existe
    *((*(("--desde", x, "--hasta", "2026-12-21") if al == "desde" else ("--desde", "2026-12-19", "--hasta", x)), "--venue", "bybit_spot")
      for al in ("desde", "hasta") for x in (
        "2026-12-20T04:00", "2026-12-20T04:30", "2026-12-20T0400", "2026-12-20 04", " 2026-12-20T04", "2026-12-20T04 ", "2026-12-20T04\n",
        "2026-12-20T0\n", "2026-12-20T", "2026-12-20T4", "2026-12-20t04", "2026-12-20T24", "2026-12-20T-1", "2026-12-20Tab", "2026-02-30T04",
        "2026-12-20T04Z", "2026-12-20T04+01", "2026-12-20T04-05:00", "2026-12-20T04 CET", "2026-12-20T04T05", "../2026-12-20T04",
        "2026-12-20T..", "2026-12-20T04/..", "T04", "04", "now", "yesterday", "", "$(id)T04")),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot|okx_spot"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot", "--dsn"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot", "--escribe", "--escribe"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot", "--contraste", "0"),
    ("--deshace",), ("--deshace", ""), ("--deshace", "../" + COPIA), ("--deshace", "/tmp/" + COPIA), ("--deshace", COPIA + "\n"),
    ("--deshace", COPIA[:-3]), ("--deshace", COPIA + ".sha256"), ("--deshace", COPIA.replace("bybit_spot", "otro")),
    ("--deshace", COPIA.replace("12-20.", "02-30.")), ("--deshace", COPIA, "--dsn"), ("--deshace", COPIA, "--escribe", "--escribe"),
    ("--deshace", COPIA, "--desde", "2026-12-20", "--hasta", "2026-12-21", "--escribe"), ("--escribe", "--deshace", COPIA),
    ("--ordenes", "--ordenes"), ("--ordenes", "--venue", "bybit_spot"), ("--ordenes", "--parte"), ("--escribe", "--ordenes"),
    ("--ordenes", "--deshace", COPIA), ("--ordenes", "--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot"),
    ("--parte", "--parte"), ("--parte", ""), ("--parte", "--escribe", "--escribe"), ("--escribe", "--parte"), ("--parte", "--deshace"),
    ("--parte", "--deshace", COPIA), ("--deshace", "--parte"), ("--parte", "--venue", "bybit_spot"), ("--parte", COPIA), ("--parte\n",),
    ("--parte", "--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot"), ("--partes",),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue", "bybit_spot", "--parte"),
])
def test_repone_cinta_rechaza_sin_efectos(m, args):
    _copia(m)
    m.rechaza("repone-cinta", *args)


def test_la_copia_de_ordenes_se_lista_y_se_deshace(m):
    """CAP-6: su nombre dice «ordenes» donde las otras dicen el venue."""
    nombre = COPIA.replace("bybit_spot", "ordenes")
    _copia(m, nombre).with_name(nombre + ".sha256").write_text("x")
    assert f"{nombre} día=2026-12-20 venue=ordenes bytes=6 sin deshacer" in m.llama("repone-cinta")
    m.llama("repone-cinta", "--deshace", nombre, "--escribe")
    assert m.llamadas[-2].endswith(f"scripts/orderflow_repone.py --deshace {m.raiz}/var/lib/coinalyze/repone-cinta/{nombre} --escribe")


def test_deshace_sin_copia_lo_dice_y_no_revienta(m):
    """HUE1-S: con --parte entran dos argumentos, y «--deshace» solo llegaba a un $2 que no existe («unbound variable»)."""
    m.rechaza("repone-cinta", "--deshace")
    assert "nombre de copia inválido" in m.dicho and "unbound" not in m.dicho


@pytest.mark.parametrize("args", [("--ordenes",), ("--ordenes", "--escribe"), ("--parte",), ("--parte", "--escribe"), ("--parte", "--escribe", "--escribe"), ("--parte", "--venue", "bybit_spot"),
                                  ("--parte", "--lista", "a" * 64), ("--lista", "a" * 64, "--parte"), ("--parte", "--lista", "a" * 64, "--escribe"),
                                  ("--parte", *"abcdef"), ("--parte", *"abcdefg")])
def test_bordes_cinta_no_parte(m, args):
    """Ni con los tres argumentos que CIN-1 le abre para --lista: partir es solo de repone-cinta."""
    m.rechaza("bordes-cinta", *args)


@pytest.mark.parametrize("args", [("--parte", "--lista", "a" * 64), ("--lista", "a" * 64, "--parte"), ("--lista", "a" * 64, "--deshace", COPIA),
                                  ("--deshace", COPIA, "--lista", "a" * 64), ("--parte", "--recibe"), ("--recibe", "--parte")])
def test_repone_cinta_una_cosa_cada_vez(m, args):
    _copia(m)
    m.rechaza("repone-cinta", *args)


# ---------------------------------------------------------------------------------- bordes-cinta (LR8-B-R)
TRAMO = ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--venue")
SIN_COPIA = "lo que se baje no guarda copia y ningún --deshace lo devuelve"


@pytest.mark.parametrize(("opciones", "rc"), [
    *((f"--desde 2026-12-20 --hasta 2026-12-21 --venue {v}", 0) for v in VENUES),
    *((f"--dia 2026-11-23 --venue {v} --escribe", 0) for v in VENUES),
    ("--desde 2026-12-04T22 --hasta 2026-12-06 --venue okx_spot --escribe", 1),
    ("--desde 2026-12-22 --hasta 2026-12-23T07 --venue okx_swap --escribe", 2),
    ("--desde 2026-11-23 --hasta 2026-11-24 --venue binance_usdm --escribe", 0),      # sin --dia: el programa solo lo lista
    ("--dia 2026-11-23 --venue deribit_perp", 2), ("--dia 2024-02-29 --venue bybit_spot --escribe", 1),
])
def test_bordes_cinta_y_su_diario_incluso_si_falla(m, opciones, rc):
    """La linea entera, y antes de lanzarla se dice si lo que baje no tendra vuelta: solo OKX guarda copia."""
    (m.bin / "systemd-run").write_text(DOBLE.replace('systemd-run) exit', 'systemd-run) echo CORRE; exit'))
    texto = m.llama("bordes-cinta", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-bordes-cinta-[0-9TZ]+) ", orden)[1]
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} "
        f"-p StateDirectory=coinalyze/repone-cinta -p StateDirectoryMode=0750 -p Nice=10 "
        f"{m.actual}/.venv/bin/python scripts/orderflow_bordes.py {opciones}"
    )
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario
    venue, (antes, despues) = re.search(r"--venue (\w+)", opciones)[1], texto.split("CORRE")
    aviso = f"{venue}: {SIN_COPIA}; el minuto solo vuelve reponiéndolo (repone-cinta)\n"
    assert antes == ("" if venue in ("okx_spot", "okx_swap") else aviso) and "salida del diario" in despues


def test_bordes_cinta_guarda_copia_solo_de_okx_y_la_deshace_repone_cinta():
    """Lo que la puerta da por hecho del programa: que venues guardan copia, donde y con que nombre."""
    raiz = DEPLOY.parents[1]
    ajenas = re.search(r"^VENUES_CUENTA_AJENA = \(([^)]+)\)", (raiz / "app/orderflow_cobertura.py").read_text(), re.M)[1]
    assert re.findall(r'"(\w+)"', ajenas) == [v for v in VENUES if v.startswith("okx_")]
    bordes = (raiz / "scripts/orderflow_bordes.py").read_text()
    assert bordes.count("R._copia(") == 1 and 'R._copia(db, copias, f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}", venue,' in bordes
    assert 'os.environ.get("STATE_DIRECTORY") or R.CARPETA_COPIAS' in bordes
    assert "[v for v in venues if v in R.SIN_CUENTA], [v for v in venues if v not in R.SIN_CUENTA]" in bordes


@pytest.mark.parametrize("args", [
    (), ("--escribe",), TRAMO[:4], (*TRAMO, "bybit_spot", "--escribe", "--escribe"), (*TRAMO, "bybit_spot", "--dsn"),
    (*TRAMO, "bybit"), (*TRAMO, "okx_spot|okx_swap"), (*TRAMO, "okx_spot\n"), (*TRAMO, ""), (*TRAMO, "okx_spot", "--venue", "okx_swap"),
    (*TRAMO, "$(id)"), (*TRAMO, "okx_spot;id"), (*TRAMO, "okx_spot", "--dia", "2026-11-23"),
    ("--desde", "2026-12-21", "--hasta", "2026-12-20", "--venue", "okx_spot"),
    ("--desde", "2026-12-20T05", "--hasta", "2026-12-20T05", "--venue", "okx_spot"),
    ("--hasta", "2026-12-21", "--desde", "2026-12-20", "--venue", "okx_spot"),
    ("--venue", "okx_spot", "--desde", "2026-12-20", "--hasta", "2026-12-21"),
    *((*(("--desde", x, "--hasta", "2026-12-21") if al == "desde" else ("--desde", "2026-12-19", "--hasta", x)), "--venue", "okx_spot")
      for al in ("desde", "hasta") for x in ("2026-12-20T04:00", "2026-12-20 04", "2026-12-20T24", "2026-02-30T04", "2026-12-20T04Z",
                                             "2026-12-20\n", "../2026-12-20", "now", "", "$(id)T04")),
    *(("--dia", x, "--venue", "binance_usdm", "--escribe") for x in (
        "2026-11-23T04", "2026-02-29", "2026-11-23\n", " 2026-11-23", "20261123", "0000-01-01", "yesterday", "", "$(id)", "--escribe")),
    ("--dia", "2026-11-23", "--escribe"), ("--dia", "2026-11-23", "--venue", "otro"), ("--dia", "2026-11-23", "--venue", "okx_spot|okx_swap"),
    ("--dia", "2026-11-23", "--venue", "okx_spot", "--dsn"), ("--dia", "2026-11-23", "--venue", "okx_spot", "--escribe", "--escribe"),
    ("--dia", "2026-11-23", "--hasta", "2026-11-24", "--venue", "okx_spot"), ("--venue", "okx_spot", "--dia", "2026-11-23"),
    ("--deshace", COPIA), ("--deshace", COPIA, "--escribe"), ("--deshace", COPIA, "--escribe", "--venue", "okx_spot"),
])
def test_bordes_cinta_rechaza_sin_efectos(m, args):
    _copia(m)
    m.rechaza("bordes-cinta", *args)
    assert SIN_COPIA not in m.dicho


def test_repone_cinta_no_acepta_dia(m):
    m.rechaza("repone-cinta", "--dia", "2026-11-23", "--venue", "binance_usdm")
    m.rechaza("repone-cinta", "--dia", "2026-11-23", "--venue", "binance_usdm", "--escribe")


# ---------------------------------------------------------------------------------- una lista, un tramo entero y las grandes (CIN-1)
LISTA = b"venue\tminuto\nbinance_usdm\t2026-12-04T18:01\n"
PROGRAMA = {"repone-cinta": "orderflow_repone.py", "bordes-cinta": "orderflow_bordes.py"}


def _orden(m, verbo, opciones):
    unidad = re.search(rf"--unit=(coinop-{verbo}-[0-9TZ]+) ", m.llamadas[0])[1]
    return (f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze -p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
            f"-p WorkingDirectory={m.actual} -p StateDirectory=coinalyze/repone-cinta -p StateDirectoryMode=0750 -p Nice=10 "
            f"{m.actual}/.venv/bin/python scripts/{PROGRAMA[verbo]} {opciones}")


@pytest.mark.parametrize("verbo", PROGRAMA)
@pytest.mark.parametrize("escribe", [False, True])
def test_la_lista_llega_a_un_sitio_fijo_y_vale_por_su_huella(m, verbo, escribe):
    """La recibe un verbo y vale para los dos; el programa vuelve a comprobar la huella."""
    (m.raiz / "var/tmp").mkdir()
    otro = next(v for v in PROGRAMA if v != verbo)
    m.llama(otro, "--recibe", "--sha256", _suma(LISTA), entrada=LISTA)
    filas = m.raiz / "var/tmp/lista-cinta/filas.tsv"
    assert filas.read_bytes() == LISTA and not any(x.startswith("systemd-run") for x in m.llamadas)
    antes = foto(m.raiz)
    texto = m.llama(verbo, "--lista", _suma(LISTA), *["--escribe"] * escribe, rc=2, rc_liq=2)
    assert m.llamadas[0] == _orden(m, verbo, f"--lista {filas} --sha256 {_suma(LISTA)}" + " --escribe" * escribe)
    assert foto(m.raiz) == antes and SIN_COPIA not in texto
    m.rechaza(verbo, "--lista", HUELLA)                                     # no es la que hay
    filas.write_bytes(LISTA + b"\n")
    m.rechaza(verbo, "--lista", _suma(LISTA))                               # la cambiaron
    filas.unlink()
    m.rechaza(verbo, "--lista", _suma(LISTA))


@pytest.mark.parametrize("verbo", PROGRAMA)
def test_la_lista_que_no_empieza_por_su_cabecera_no_entra(m, verbo):
    (m.raiz / "var/tmp").mkdir()
    for mala in (CABECERA, LISTA[1:], b"binance_usdm\t2026-12-04T18:01\n"):
        m.rechaza(verbo, "--recibe", "--sha256", _suma(mala), entrada=mala)
        assert "cabecera" in m.dicho


@pytest.mark.parametrize(("verbo", "opciones"), [
    *(("bordes-cinta", f"--todo --desde 2026-12-04T18 --hasta 2026-12-04T19 --venue {v}{e}") for v in VENUES[:6] for e in ("", " --escribe")),
    *(("repone-cinta", f"--grandes --desde 2026-11-25 --hasta 2026-11-26 --venue {v}{e}") for v in VENUES[:4] for e in ("", " --escribe"))])
def test_un_tramo_entero_y_las_grandes(m, verbo, opciones):
    texto = m.llama(verbo, *opciones.split())
    assert m.llamadas[0] == _orden(m, verbo, opciones) and SIN_COPIA not in texto


@pytest.mark.parametrize("verbo", PROGRAMA)
@pytest.mark.parametrize("args", [
    ("--lista",), ("--lista", "/tmp/x"), ("--lista", HUELLA[:-1]), ("--lista", HUELLA.upper()), ("--lista", HUELLA + "\n"),
    ("--lista", HUELLA, "--venue", "okx_spot"), ("--lista", HUELLA, "--escribe", "--escribe"), ("--recibe",), ("--recibe", "--sha256"),
    ("--recibe", "--sha256", HUELLA, "--escribe"), ("--recibe", "--sha256", "/tmp/x"), ("--todo",), ("--grandes",),
    ("--todo", "--grandes", *TRAMO, "okx_spot"), ("--todo", *TRAMO, "deribit_perp"), ("--grandes", *TRAMO, "okx_spot"),
    ("--grandes", *TRAMO, "deribit_perp"), ("--todo", *TRAMO, "bybit_spot", "--dsn"), ("--todo", "--dia", "2026-11-23", "--venue", "okx_spot")])
def test_la_lista_y_los_tramos_rechazan_sin_efectos(m, verbo, args):
    m.rechaza(verbo, *args)


@pytest.mark.parametrize(("verbo", "args"), [("repone-cinta", ("--todo", *TRAMO, "bybit_spot")), ("bordes-cinta", ("--grandes", *TRAMO, "bybit_spot"))])
def test_cada_modo_es_de_su_verbo(m, verbo, args):
    m.rechaza(verbo, *args)


# ---------------------------------------------------------------------------------- repone-spot (LR10)
LOTE = "repone-spot-20261223T061500123456Z-2026-12-20"


def _lote(m, nombre=LOTE):
    f = m.raiz / "var/lib/coinalyze/repone-spot" / f"{nombre}.json.gz"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"lote")
    return f


@pytest.mark.parametrize(("opciones", "rc"), [
    ("--desde 2026-12-20 --hasta 2026-12-21", 0), ("--desde 2024-02-29 --hasta 2024-03-01 --escribe", 2),
    (f"--deshace {LOTE}", 0), (f"--deshace {LOTE} --escribe", 1)])
def test_repone_spot_y_su_diario_incluso_si_falla(m, opciones, rc):
    _lote(m)
    texto = m.llama("repone-spot", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repone-spot-[0-9TZ]+) ", orden)[1]
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} "
        f"-p StateDirectory=coinalyze/repone-spot -p StateDirectoryMode=0750 "
        f"{m.actual}/.venv/bin/python scripts/spot_repone.py {opciones}")
    assert ("--escribe" in orden) == opciones.endswith("--escribe")
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario and "salida del diario" in texto


@pytest.mark.parametrize("escribe", ["", " --escribe"])
def test_repone_spot_enteros_va_delante_de_escribe(m, escribe):
    opciones = "--desde 2026-08-18 --hasta 2026-08-19 --enteros" + escribe
    m.llama("repone-spot", *opciones.split())
    assert m.llamadas[0].endswith(f"/.venv/bin/python scripts/spot_repone.py {opciones}")


@pytest.mark.parametrize("args", [
    ("--enteros",), ("--enteros", "--desde", "2026-12-20", "--hasta", "2026-12-21"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--escribe", "--enteros"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--enteros", "--enteros"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--enteros", "--escribe", "--escribe"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--enteros "), ("--desde", "2026-12-20", "--hasta", "2026-12-21", ""),
    ("--deshace", LOTE, "--enteros"), ("--deshace", LOTE, "--enteros", "--escribe")])
def test_repone_spot_enteros_fuera_de_su_sitio_se_rechaza(m, args):
    _lote(m)
    m.rechaza("repone-spot", *args)


def test_repone_spot_la_carpeta_y_el_nombre_son_los_de_la_herramienta():
    herramienta = (DEPLOY.parents[1] / "scripts/spot_repone.py").read_text()
    assert 'f"repone-spot-{corrida}-{dia}"' in herramienta and '%Y%m%dT%H%M%S%f}Z' in herramienta
    assert 'CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-spot")' in herramienta and '{args.deshace}.json.gz' in herramienta


def test_repone_spot_solo_deshace_lotes_de_su_carpeta(m):
    m.rechaza("repone-spot", "--deshace", LOTE)  # no esta
    lote = _lote(m)
    fuera = lote.parent.parent / lote.name
    lote.rename(fuera)
    lote.symlink_to(fuera)
    m.rechaza("repone-spot", "--deshace", LOTE)


@pytest.mark.parametrize("args", [
    (), ("--escribe",), ("--desde", "2026-12-20"), ("--desde", "2026-12-20", "--hasta", "2026-12-20"),
    ("--desde", "2026-12-21", "--hasta", "2026-12-20"), ("--hasta", "2026-12-21", "--desde", "2026-12-20"),
    ("--desde", "2026-02-29", "--hasta", "2026-03-01"), ("--desde", "2026-12-20T00", "--hasta", "2026-12-21"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21T00"), ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--dsn"),
    ("--desde", "2026-12-20", "--hasta", "2026-12-21", "--escribe", "--escribe"),
    ("--desde", "2026-12-20\n", "--hasta", "2026-12-21"), ("--deshace",), ("--deshace", ""), ("--deshace", "../" + LOTE),
    ("--deshace", LOTE + "\n"), ("--deshace", LOTE + ".json.gz"), ("--deshace", LOTE.replace("12-20", "02-30")),
    ("--deshace", LOTE, "--dsn"), ("--deshace", LOTE, "--escribe", "--escribe"), ("--escribe", "--deshace", LOTE)])
def test_repone_spot_rechaza_sin_efectos(m, args):
    _lote(m)
    m.rechaza("repone-spot", *args)


# --- DSYNC: un corte de luz mientras se instala un programa ---------------------------------------------------------------
SYNC = r"""#!/bin/bash
# Apunta, al sincronizar cada ruta, que hay en ella; y con SYNC_FALLA, el disco no lo acepta.
[ "$1" != -- ] || shift
for f; do
  printf 'sync %s\n' "$f" >> "$TRAZA"
  case "$f" in ${SYNC_FALLA:-nada}) echo "sync: $f: error de E/S" >&2; exit 1 ;; esac
done
exec /usr/bin/sync -- "$@"
"""
PROGRAMAS = [("puerta-instala", "coin-op"), ("desplegador-instala", "deploy-coinalyze")]


def _con_sync(m, falla=""):
    (m.bin / "sync").write_text(SYNC.replace("${SYNC_FALLA:-nada}", falla or "nada"))
    (m.bin / "sync").chmod(0o755)


def _nombres(m):
    """La traza sin rutas ni sufijos al azar: que se hace, con que y en que orden."""
    limpia = [re.sub(r"\.\d{8}T\d{6}Z|(?<=antes)-\d{8}T\d{6}Z", "", re.sub(r"\S*/(?=\S)", "", x)) for x in m.llamadas]
    return [re.sub(r"\.(coin-op|deploy-coinalyze)\.\w{8}", "TEMPORAL", x) for x in limpia]


@pytest.mark.parametrize("verbo,nombre", PROGRAMAS)
def test_dsync_un_programa_esta_en_el_disco_antes_de_tener_su_nombre(tmp_path, verbo, nombre):
    m = Maquina(tmp_path)
    _con_sync(m)
    m.llama(verbo)
    pasos = [x for x in _nombres(m) if x.split()[0] in ("sync", "mv")]
    copia = f"{nombre}.antes"
    assert pasos == [f"sync {copia}.nuevo", f"mv -fT -- {copia}.nuevo {copia}", "sync sbin",
                     "sync TEMPORAL", f"mv -fT -- TEMPORAL {nombre}", "sync sbin"]
    assert (m.sbin / nombre).read_bytes() == b"nuevo"
    assert [f.read_bytes() for f in m.sbin.glob(f"{nombre}.antes-*")] == [b"anterior"]


@pytest.mark.parametrize("casa", ["*.antes-*.nuevo", "*/.*"], ids=["la-copia", "el-nuevo"])
@pytest.mark.parametrize("verbo,nombre", PROGRAMAS)
def test_dsync_si_el_disco_no_lo_acepta_sigue_el_de_antes(tmp_path, verbo, nombre, casa):
    m = Maquina(tmp_path)
    _con_sync(m, casa)
    m.llama(verbo, rc=1)
    assert (m.sbin / nombre).read_bytes() == b"anterior"
    assert not [x for x in _nombres(m) if x.startswith("mv ") and x.endswith(f" {nombre}")]


def test_dsync_la_configuracion_de_postgres_y_lo_recibido_por_la_misma_funcion(tmp_path):
    m = Maquina(tmp_path)
    _con_sync(m)
    m.llama("pg-conf-instala")
    pasos = _nombres(m)
    for f in (CONF, NUEVA):
        i = pasos.index(f"mv -fT -- nuevo {f}")
        assert pasos[i - 1] == "sync nuevo" and pasos[i + 1] == "sync conf.d", pasos
    guion = (DEPLOY / "coin-op").read_text()
    assert guion.count('    pon "$listo" "$fichero"\n') == 1


# ------------------------------------------------------------------------------ repone-sesiones (SES-1)
LOTE_SES = "repone-sesiones-20261224T061500123456Z-2026-04-01"


def _lote_ses(m):
    f = m.raiz / "var/lib/coinalyze/repone-sesiones" / f"{LOTE_SES}.json.gz"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"lote")


@pytest.mark.parametrize(("opciones", "rc"), [
    ("--desde 2025-07-01 --hasta 2026-06-29", 0), ("--desde 2026-06-29 --hasta 2026-06-30 --escribe", 2),
    ("--desde 2026-11-11 --hasta 2026-12-24 --flujo", 2), ("--desde 2026-11-11 --hasta 2026-12-24 --flujo --escribe", 0),   # CAP-6
    (f"--deshace {LOTE_SES}", 0), (f"--deshace {LOTE_SES} --escribe", 1)])
def test_repone_sesiones_y_su_diario_incluso_si_falla(m, opciones, rc):
    _lote_ses(m)
    texto = m.llama("repone-sesiones", *opciones.split(), rc=rc, rc_liq=rc)
    orden, diario = m.llamadas
    unidad = re.search(r"--unit=(coinop-repone-sesiones-[0-9TZ]+) ", orden)[1]
    assert orden == (
        f"systemd-run --wait --collect -q --unit={unidad} -p User=coinalyze "
        f"-p EnvironmentFile={m.raiz}/etc/coinalyze/coinalyze.env "
        f"-p WorkingDirectory={m.actual} "
        f"-p StateDirectory=coinalyze/repone-sesiones -p StateDirectoryMode=0750 "
        f"{m.actual}/.venv/bin/python scripts/sesiones_repone.py {opciones}")
    assert diario.startswith("journalctl ") and f"-u {unidad}" in diario and "salida del diario" in texto


def test_repone_sesiones_con_los_ficheros_recibidos(m):
    (m.raiz / "var/tmp").mkdir()
    crudo = b"ficheros de repone-sesiones\n" + b"x" * (5 * MIB)           # pasa del tope de los otros verbos
    args = ("--desde", "2025-07-09", "--hasta", "2026-08-09", "--sha256", _suma(crudo))
    m.rechaza("repone-sesiones", *args)                                    # aun no hay ninguno
    m.llama("repone-sesiones", "--recibe", "--sha256", _suma(crudo), entrada=crudo)
    recibido = m.raiz / "var/tmp/repone-sesiones/filas.tsv"
    assert recibido.read_bytes() == crudo and not [x for x in m.llamadas if x.startswith("systemd-run")]
    for mas in ((), ("--escribe",)):
        m.llama("repone-sesiones", *args, *mas)
        assert m.llamadas[-2].endswith(" ".join(("scripts/sesiones_repone.py --desde 2025-07-09 --hasta 2026-08-09 --ficheros", str(recibido),
                                                 "--sha256", _suma(crudo), *mas)))
    m.rechaza("repone-sesiones", "--recibe", "--sha256", _suma(b"otra cosa\n"), entrada=b"otra cosa\n")
    m.rechaza("repara-diario", "--recibe", "--sha256", _suma(crudo), entrada=crudo)      # y los demas, con su tope y su cabecera


@pytest.mark.parametrize("args", [
    ("--recibe",), ("--recibe", "--sha256", HUELLA[:-1]), ("--recibe", "--sha256", HUELLA, "--escribe"),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--sha256"), ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--sha256", "--escribe"),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--ficheros", "/tmp/x"), ("--deshace", LOTE_SES, "--sha256", HUELLA),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--sha256", HUELLA, "--sha256", HUELLA), ("--baja", "/tmp/x"),
    (), ("--escribe",), ("--desde", "2026-04-01"), ("--desde", "2026-04-01", "--hasta", "2026-04-01"),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--enteros"), ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--dsn"),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--escribe", "--escribe"), ("--desde", "2026-02-30", "--hasta", "2026-05-01"),
    ("--deshace",), ("--deshace", "../" + LOTE_SES), ("--deshace", LOTE), ("--deshace", LOTE_SES + "\n"),
    ("--flujo",), ("--flujo", "--escribe"), ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--flujo", "--flujo"),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--escribe", "--flujo"), ("--deshace", LOTE_SES, "--flujo"),
    ("--desde", "2026-04-01", "--hasta", "2026-05-01", "--sha256", HUELLA, "--flujo"),
    ("--deshace", LOTE_SES, "--escribe", "--escribe"), ("--escribe", "--deshace", LOTE_SES)])
def test_repone_sesiones_rechaza_sin_efectos(m, args):
    _lote_ses(m)
    _lote(m)
    m.rechaza("repone-sesiones", *args)


def test_repone_sesiones_la_carpeta_y_el_nombre_son_los_de_la_herramienta():
    herramienta = (DEPLOY.parents[1] / "scripts/sesiones_repone.py").read_text()
    assert 'f"repone-sesiones-{corrida}-{ini}"' in herramienta and '%Y%m%dT%H%M%S%f}Z' in herramienta
    from scripts.sesiones_repone import CABECERA_FICHEROS
    assert f"[repone-sesiones]='{CABECERA_FICHEROS.decode().rstrip()}'" in (DEPLOY / "coin-op").read_text()
    assert 'CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-sesiones")' in herramienta and '{args.deshace}.json.gz' in herramienta

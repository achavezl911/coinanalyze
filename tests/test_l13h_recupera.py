"""L13-H · tools/archivo/recupera_honda.py: las horas de libro_honda que vuelven al archivo desde copias viejas de la base.

Las copias de verdad estan en el nodo. Estas llevan la forma que da pg_dump (la primera prueba lo usa, con la sesion en la
zona de 140) y pocas filas por hora. Lo que decide: que el fichero sea el de archiva.sh, que un corte en cualquier punto
se pueda terminar o deshacer, y que K115 exija las horas recuperadas sin quejarse de las que ninguna copia tiene.
"""
from __future__ import annotations

import ast
import fcntl
import gzip
import hashlib
import itertools
import os
import re
import shutil
import signal
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
import test_archivo_libro_honda as ta
from test_archivo_libro_honda import _instante_de_la_prueba, base  # noqa: F401
from test_l76b_k115 import Escena

GUION = ta.ROOT / "tools/archivo/recupera_honda.py"
COLUMNAS = ("ts, venue, symbol, ts_libro, fuente, paso, cubo, precio, vivo_compra, vivo_venta, compra_nivel, compras, "
            "venta_nivel, ventas, alcance_compra, alcance_venta, bytes_red")
H1, MIN5, US = timedelta(hours=1), timedelta(minutes=5), timedelta(microseconds=1)
PREVIO = f"{ta.CABECERA}\nlibro_foto\t2026-11-21T10:00:00Z\t7\t9\t{'a' * 64}\t2026-11-21T11:13:00Z\n"


def t(texto: str) -> datetime:
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


def _hora(x: datetime, zona: int) -> str:
    s = x.astimezone(timezone(timedelta(hours=zona))).strftime("%Y-%m-%d %H:%M:%S.%f").rstrip("0").rstrip(".")
    return f"{s}{zona:+03d}"


def fila(ts: datetime, zona: int = 0, nivel: str = "95.5") -> str:
    venta = "\\N\t\\N" if ts.minute % 15 == 5 else "101.5\t{0,2.25}"
    return "\t".join([_hora(ts, zona), "okx_swap", "BTC", _hora(ts + timedelta(milliseconds=91), zona), "v5/x?a=1&b=2", "10",
                      "0.1", "100", "99", "101", nivel, "{1,0.50}", venta, "98", "\\N", "40000"]) + "\n"


def cada5(desde: str, hasta: str) -> list[datetime]:
    a, b = t(desde), t(hasta)
    return [a + i * MIN5 for i in range(int((b - a) / MIN5) + 1)]


def texto_copia(momentos: list[datetime], zona: int = 0, vacias: tuple[str, ...] = (), cambia=lambda _ts, f: f) -> str:
    dias: dict[str, list[str]] = {d: [] for d in vacias}
    for ts in momentos:
        dias.setdefault(f"{ts:%Y%m%d}", []).append(cambia(ts, fila(ts, zona)))
    return "".join(f"COPY public.libro_honda_p{d} ({COLUMNAS}) FROM stdin;\n{''.join(fs)}\\.\n" for d, fs in sorted(dias.items()))


class Banco:
    def __init__(self, tmp: Path) -> None:
        self.disco, self.copias = tmp / "disco", tmp / "copias"
        self.r = self.disco / "coinalyze"
        (self.r / "libro-honda").mkdir(parents=True)
        self.copias.mkdir()
        (self.disco / ".DISCO-ARCHIVO").touch()
        (self.r / ".archiva.lock").touch()
        (self.r / "MANIFIESTO.tsv").write_text(PREVIO)

    def pon(self, sello: str, texto: str | bytes) -> Path:
        f = self.copias / f"predeploy-abc-{sello}.copy.gz"
        f.write_bytes(gzip.compress(texto.encode()) if isinstance(texto, str) else texto)
        self.suma()
        return f

    def suma(self) -> None:
        (self.copias / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in sorted(self.copias.glob("*.copy.gz"))))

    def corre(self, *args: str, antes: tuple[str, ...] = ()) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, *(antes or ("-I", str(GUION))), "--archivo", str(self.disco),
                               *(() if "--deshace" in args else ("--copias", str(self.copias))), *args],
                              capture_output=True, text=True, timeout=300)

    def arbol(self, todo: bool = False) -> dict[str, bytes | None]:
        """Lo que hay en el archivo, byte a byte; sin la carpeta de los lotes si no se pide o si esta vacia."""
        lotes = self.r / ".recupera-honda"
        todo = todo and lotes.exists() and any(lotes.iterdir())
        return {str(f.relative_to(self.r)): f.read_bytes() if f.is_file() else None for f in self.r.rglob("*")
                if todo or not str(f.relative_to(self.r)).startswith(".recupera-honda")}

    def lineas(self) -> list[list[str]]:
        texto = (self.r / "MANIFIESTO.tsv").read_text()
        assert texto.startswith(PREVIO) and texto.endswith("\n")
        return [li.split("\t") for li in texto[len(PREVIO):].splitlines()]

    def cuadra(self) -> None:
        """Ninguna linea sin su fichero, y con su suma, sus bytes y sus filas."""
        for tabla, h, filas, tam, suma, _ in self.lineas():
            datos = (self.r / ta.nombre(t(h[:-1]))).read_bytes()
            assert (tabla, len(datos), hashlib.sha256(datos).hexdigest()) == ("libro_honda", int(tam), suma), h
            assert gzip.decompress(datos).count(b"\n") == int(filas)

    def lote(self) -> str:
        (x,) = (self.r / ".recupera-honda").iterdir()
        return x.name


def resultado(b: Banco) -> tuple[list[list[str]], dict[str, bytes | None]]:
    """El archivo sin la hora de escritura, que es la del reloj."""
    return [li[:5] for li in b.lineas()], {k: v for k, v in b.arbol().items() if k != "MANIFIESTO.tsv"}


A = ("2026-11-20 21:58", "2026-11-21 06:18")
B = ("2026-11-21 02:28", "2026-11-21 09:23")


@pytest.fixture
def banco(tmp_path) -> Banco:
    """Dos copias que se pisan: A cubre enteras de las 22 a las 05 y B de las 03 a las 08."""
    b = Banco(tmp_path)
    b.pon("20261121T061900Z", texto_copia(cada5(*A), -6, ("20261122", "20261123")))
    b.pon("20261121T092400Z", texto_copia(cada5(*B), 0, ("20261122",)))
    return b


ESCRITAS = ["2026-11-20T22:00:00Z", "2026-11-20T23:00:00Z", *(f"2026-11-21T{h:02d}:00:00Z" for h in range(9))]


# ------------------------------------------------------------------------------------ el fichero es el de archiva.sh
async def test_1_byte_a_byte_lo_que_escribe_archiva_sh(base, tmp_path):  # noqa: F811
    """pg_dump con la sesion en la hora de Mexico contra el COPY de `vuelca`, sobre las mismas filas; una hora, vacia."""
    conn, schema = base
    await conn.execute("SELECT ensure_temporal_partitions('2026-11-24T00:00:00Z'::timestamptz)")
    horas = [t("2026-11-24 09:00") + i * H1 for i in range(6)]
    for h in horas:
        await ta.planta(conn, h)
    await conn.execute("DELETE FROM libro_honda WHERE ts >= $1 AND ts < $2", horas[2], horas[3])
    volcado = subprocess.run(["pg_dump", "--data-only", "-t", f"{schema}.libro_honda_p202611*", os.environ["TEST_DATABASE_URL"]],
                             env={**os.environ, "PGTZ": "America/Mexico_City"}, capture_output=True, text=True, check=True).stdout
    bloques = "".join(re.findall(r"^COPY .*?^\\\.\n", volcado, re.M | re.S)).replace(f"COPY {schema}.", "COPY public.")
    assert bloques.count("COPY public.libro_honda_p") >= 2 and "2026-11-24 03:00:00-06\t" in bloques
    (tmp_path / "mio").mkdir()
    b = Banco(tmp_path / "mio")
    b.pon("20261124T150000Z", bloques)
    p = b.corre("--escribe")
    assert p.returncode == 0, p.stdout + p.stderr
    corre, r = ta.archivador(tmp_path, schema)
    for h in horas[1:5]:
        assert corre("libro_honda", ta.iso(h)).returncode == 0
    suyo, mio = ta.manifiesto(r), b.lineas()
    assert [li[:3] for li in mio] == [li[:3] for li in suyo] == [
        ["libro_honda", ta.iso(h), n] for h, n in zip(horas[1:5], ("720", "0", "720", "720"), strict=True)]
    for h in horas[1:5]:
        a, c = (x / ta.nombre(h) for x in (r, b.r))
        assert gzip.decompress(a.read_bytes()) == gzip.decompress(c.read_bytes()), h
        assert a.stat().st_mode == c.stat().st_mode
    assert {f.name for f in r.rglob("*.gz")} == {f.name for f in b.r.rglob("*.gz") if "libro-honda" in str(f)}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", mio[0][5]) and "(1 sin ninguna fila)" in p.stdout
    b.cuadra()
    # y restaura.sh la acepta: vuelve igual
    antes = await ta.foto(conn, horas[1])
    await conn.execute("DELETE FROM libro_honda WHERE ts >= $1 AND ts < $2", horas[1], horas[2])
    p = ta.restaura(schema, b.r / ta.nombre(horas[1]), b.r / "MANIFIESTO.tsv")
    assert p.returncode == 0 and "720 filas, 720 nuevas" in p.stdout, p.stdout + p.stderr
    assert await ta.foto(conn, horas[1]) == antes


# ------------------------------------------------------------------------------------ que horas salen
def test_2_lo_que_sale_y_lo_que_dice(banco):
    antes = banco.arbol(True)
    p = banco.corre()
    assert p.returncode == 0 and banco.arbol(True) == antes and "solo he mirado" in p.stdout, p.stdout + p.stderr
    p = banco.corre("--escribe")
    assert p.returncode == 0, p.stdout + p.stderr
    assert [li[1] for li in banco.lineas()] == ESCRITAS
    banco.cuadra()


def test_2_en_cualquier_orden_los_mismos_bytes(tmp_path):
    textos = [texto_copia(cada5(*A), -6, ("20261122",)), texto_copia(cada5(*B)),
              texto_copia(cada5("2026-11-21 05:05", "2026-11-21 12:05")[::-1], 3)]
    vistos = []
    for i, orden in enumerate(itertools.permutations(textos)):
        (tmp_path / str(i)).mkdir()
        b = Banco(tmp_path / str(i))
        for j, x in enumerate(orden):
            b.pon(f"2026112{j}T000000Z", x)
        assert b.corre("--escribe").returncode == 0
        b.cuadra()
        vistos.append(resultado(b))
    assert len(vistos) == 6 and all(x == vistos[0] for x in vistos) and len(vistos[0][0]) >= 12
    # las filas de dos copias se juntan: a las 05 la tercera trae las suyas, en otros minutos
    datos = gzip.decompress(vistos[0][1]["libro-honda/2026-11-21/libro_honda-20261121T05Z.tsv.gz"]).decode().splitlines()
    assert datos == sorted(datos) and len(datos) == 12 + 11 and all("+00\t" in x for x in datos)


@pytest.mark.parametrize(("primera", "ultima", "sale"), [
    (-timedelta(seconds=60), timedelta(seconds=60), True), (-timedelta(seconds=60) + US, timedelta(seconds=60), False),
    (-timedelta(seconds=60), timedelta(seconds=60) - US, False), (timedelta(0), timedelta(seconds=60), False),
    (-timedelta(seconds=60), timedelta(0), False)])
def test_3_el_borde_de_la_hora_entera(tmp_path, primera, ultima, sale):
    b = Banco(tmp_path)
    h = t("2026-11-24 10:00")
    b.pon("x", texto_copia([h + primera, h + timedelta(minutes=20), h + timedelta(minutes=22), h + H1 + ultima]))
    p = b.corre("--escribe")
    assert p.returncode == 0, p.stderr
    assert [li[1:3] for li in b.lineas()] == ([[ta.iso(h), "2"]] if sale else [])
    if not sale:
        assert re.search(r"2026-11-24T10:00:00Z: cortada, [23] minutos con filas, del \d\d al 22", p.stdout), p.stdout
        assert not (b.r / ".recupera-honda").exists()


def test_3_media_hora_en_cada_copia_no_es_una_hora(tmp_path):
    b = Banco(tmp_path)
    b.pon("a", texto_copia(cada5("2026-11-24 09:30", "2026-11-24 10:30")))
    b.pon("b", texto_copia(cada5("2026-11-24 10:25", "2026-11-24 11:30")))
    p = b.corre("--escribe")
    assert p.returncode == 0 and b.lineas() == []
    assert "2026-11-24T10:00:00Z: cortada, 12 minutos con filas, del 00 al 55" in p.stdout, p.stdout


def test_3_una_copia_cubre_solo_los_dias_que_trae(tmp_path):
    """Sin el bloque del 25 no se sabe que habia ese dia; con el bloque vacio, que no habia nada."""
    momentos = cada5("2026-11-24 20:00", "2026-11-24 23:55") + cada5("2026-11-26 00:00", "2026-11-26 03:00")
    for nombre, vacias, n in (("sin", (), 0), ("vacio", ("20261125",), 24)):
        (tmp_path / nombre).mkdir()
        b = Banco(tmp_path / nombre)
        b.pon("a", texto_copia(momentos, 0, vacias))
        p = b.corre("--escribe")
        assert p.returncode == 0 and len([li for li in b.lineas() if li[1].startswith("2026-11-25")]) == n, p.stdout
        assert f"2026-11-25  escritas {n}{' (24 sin ninguna fila)' if n else ''} · cortadas 0" in p.stdout


def test_3_la_misma_clave_con_otro_contenido_deja_la_hora_fuera(tmp_path):
    b = Banco(tmp_path)
    b.pon("a", texto_copia(cada5(*A)))
    b.pon("b", texto_copia(cada5("2026-11-21 02:28", "2026-11-21 09:23"),
                           cambia=lambda ts, f: f.replace("95.5", "95.4") if ts == t("2026-11-21 04:03") else f))
    b.pon("c", texto_copia(cada5(*A) + cada5(*A)[5:9], 2))  # repetida igual: no es una contradiccion
    p = b.corre("--escribe")
    assert p.returncode == 0, p.stderr
    assert [li[1] for li in b.lineas()] == [h for h in ESCRITAS if h != "2026-11-21T04:00:00Z"]
    assert ("2026-11-21T04:00:00Z: dos copias no dicen lo mismo de okx_swap BTC a las 2026-11-21 04:03:00+00; se queda fuera"
            in p.stdout), p.stdout


def test_3_lo_que_ya_esta_no_se_toca(banco):
    """En el manifiesto, en la carpeta o en una version nueva; un .tmp de un archiva.sh cortado no es un fichero."""
    dia = banco.r / "libro-honda/2026-11-21"
    dia.mkdir()
    with (banco.r / "MANIFIESTO.tsv").open("a") as f:
        f.write(f"libro_honda\t2026-11-21T01:00:00Z\t1\t9\t{'b' * 64}\t2026-11-21T02:13:00Z\n")
    for n in ("libro_honda-20261121T02Z.tsv.gz", "libro_honda-20261121T03Z.v2.tsv.gz", "libro_honda-20261121T06Z.tsv.gz.tmp.77"):
        (dia / n).write_bytes(b"otro")
    antes = banco.arbol()
    p = banco.corre("--escribe")
    assert p.returncode == 0, p.stderr
    nuevas = [li[1] for li in banco.lineas()][1:]
    assert nuevas == [h for h in ESCRITAS if h[11:13] not in ("01", "02", "03") or h < "2026-11-21"]
    despues = banco.arbol()
    assert all(despues[k] == v for k, v in antes.items() if k != "MANIFIESTO.tsv")
    assert despues["MANIFIESTO.tsv"].startswith(antes["MANIFIESTO.tsv"]) and "ya estaban 3" in p.stdout
    assert p.stdout.count("hay un fichero sin su linea en el manifiesto; no se toca") == 2
    assert banco.corre("--deshace", banco.lote()).returncode == 0 and banco.arbol(True) == antes
    assert not (banco.r / ".recupera-honda").exists()


def test_3_el_tramo_y_la_lista_de_huecos(tmp_path):
    """El primer y el ultimo dia que se recuperan, y una unidad a cada lado."""
    b = Banco(tmp_path)
    b.pon("a", texto_copia(cada5("2026-11-03 22:00", "2026-11-04 02:30")))
    b.pon("b", texto_copia(cada5("2026-12-18 21:30", "2026-12-19 02:00")))
    p = b.corre("--escribe")
    assert [li[1] for li in b.lineas()] == ["2026-11-04T00:00:00Z", "2026-11-04T01:00:00Z", "2026-12-18T22:00:00Z",
                                            "2026-12-18T23:00:00Z"]
    assert "24 filas fuera del tramo" in p.stdout and "25 filas fuera del tramo" in p.stdout, p.stdout
    assert tramos(p.stdout) == (("2026-11-04T02:00:00Z", "2026-12-18T21:00:00Z"),)
    assert "huecos de 2026-11-04 a 2026-12-18: 1076 horas en 1 tramos" in p.stdout
    # otra vez: no queda nada que escribir y la lista es la misma
    antes = b.arbol(True)
    q = b.corre("--escribe")
    assert q.returncode == 0 and "nada que escribir" in q.stdout and tramos(q.stdout) == tramos(p.stdout)
    assert b.arbol(True) == antes


def tramos(salida: str) -> tuple[tuple[str, str], ...]:
    return ast.literal_eval("(" + "".join(re.findall(r'^    \("[^\n]*\n', salida, re.M)) + ")")


# ------------------------------------------------------------------------------------ lo que se rechaza entero
def _corta_gz(s: str) -> bytes:
    return gzip.compress(s.encode())[:-20]


def _corta_fila(s: str) -> str:
    li = s.splitlines(keepends=True)
    return "".join([*li[:5], li[5][:60] + "\n", *li[6:]])


MALAS = {
    "gz cortado": (_corta_gz, "el gzip no se lee entero"),
    "gz vacio": (lambda _s: gzip.compress(b""), "no trae ninguna particion"),
    "fila a medias": (_corta_fila, ":6: la fila no tiene la forma"),
    "lista a medias": (lambda s: s.replace("{1,0.50}", "{1,0.5", 1), "la fila no tiene la forma"),
    "ultima linea sin acabar": (lambda s: s[:-10], "la linea esta cortada"),
    "sin su cierre": (lambda s: s.removesuffix("\\.\n"), "acaba sin su \\."),
    "sin el cierre de en medio": (lambda _s: texto_copia(cada5(*A)).replace("\\.\n", "", 1), "la fila no tiene la forma"),
    "otra tabla": (lambda s: s.replace("libro_honda_p", "libro_foto_p", 1), "no es la cabecera de una particion"),
    "particion sin dia": (lambda s: s.replace("libro_honda_p20261121", "libro_honda_default"), "no es la cabecera de una particion"),
    "un dia que no existe": (lambda s: s.replace("p20261121", "p20261131"), "la particion 20261131 no es un dia"),
    "fila de otro dia": (lambda s: s.replace("p20261121", "p20261125"), "en la particion del 2026-11-25"),
    "particion repetida": (lambda s: s + s, "sale dos veces"),
    "columnas en otro orden": (lambda s: s.replace("venue, symbol", "symbol, venue"), "van en otro orden"),
    "una columna de mas": (lambda s: s.replace("bytes_red)", "bytes_red, otra)"), "van en otro orden"),
}


@pytest.mark.parametrize("cual", MALAS)
def test_4_una_copia_mala_y_no_se_escribe_nada(banco, cual):
    cambia, motivo = MALAS[cual]
    malo = cambia(texto_copia(cada5(*B)))
    banco.pon("20261121T092400Z", malo)
    antes = banco.arbol(True)
    for args in ((), ("--escribe",)):
        p = banco.corre(*args)
        assert p.returncode == 2 and p.stderr.startswith("ABORTO: predeploy-abc-20261121T092400Z") and motivo in p.stderr, p.stderr
        assert banco.arbol(True) == antes


def test_4_las_sumas_de_las_copias(banco):
    antes, sumas, f = banco.arbol(True), banco.copias / "SHA256SUMS", next(banco.copias.glob("*T092400Z*"))
    buenas = sumas.read_text()
    for texto, motivo in ((buenas.replace(hashlib.sha256(f.read_bytes()).hexdigest(), "0" * 64), "no es el de SHA256SUMS"),
                          (buenas.splitlines()[0] + "\n", "sobran ['predeploy-abc-20261121T092400Z.copy.gz']"),
                          (buenas + f"{'0' * 64}  predeploy-otra.copy.gz\n", "faltan ['predeploy-otra.copy.gz']")):
        sumas.write_text(texto)
        p = banco.corre("--escribe")
        assert p.returncode == 2 and motivo in p.stderr and banco.arbol(True) == antes, p.stderr
    sumas.unlink()
    assert banco.corre("--escribe").returncode == 2 and banco.arbol(True) == antes


def test_4_el_disco_el_candado_y_el_manifiesto(banco):
    antes = banco.arbol(True)
    with (banco.r / ".archiva.lock").open("a") as f:  # el de archiva.sh: exec 9>...; flock -n 9
        fcntl.flock(f, fcntl.LOCK_EX)
        assert [banco.corre(*a).returncode for a in (("--escribe",), ("--deshace", "honda-20261223T000000Z"), ())] == [4, 4, 0]
    p = banco.corre("--deshace", "honda-20261223T000000Z")
    assert p.returncode == 2 and "no hay ningun lote honda-20261223T000000Z; hay: ninguno" in p.stderr
    assert banco.arbol(True) == antes
    for texto in (PREVIO[:-1], "otra\n", ""):  # una linea que archiva.sh dejo a medias: anadir detras la romperia
        (banco.r / "MANIFIESTO.tsv").write_text(texto)
        assert banco.corre("--escribe").returncode == 2 and (banco.r / "MANIFIESTO.tsv").read_text() == texto
    (banco.disco / ".DISCO-ARCHIVO").unlink()
    assert banco.corre("--escribe").returncode == 3


# ------------------------------------------------------------------------------------ matarlo en cualquier punto
# El guion con un gancho que cuenta lo que cambia el disco (abrir para escribir, renombrar, crear, borrar, fsync) y se mata
# justo antes de la operacion MATA; sin MATA, dice cuantas hubo.
MATON = """
import os, runpy, signal, sys
n, tope = 0, int(sys.argv.pop(1))
def cuenta():
    global n
    n += 1
    if n == tope:
        os.kill(os.getpid(), signal.SIGKILL)
def gancho(que, args):
    if que in ("os.rename", "os.mkdir", "os.remove", "os.rmdir") or que == "open" and isinstance(args[1], str) and args[1][0] in "wax":
        cuenta()
sys.addaudithook(gancho)
de_verdad = os.fsync
os.fsync = lambda fd: (cuenta(), de_verdad(fd))[1]
sys.argv[0] = %r
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    print("operaciones", n)
""" % str(GUION)  # noqa: UP031


def matado(b: Banco, tope: int, *args: str) -> subprocess.CompletedProcess:
    return b.corre(*args, antes=("-c", MATON, str(tope)))


def operaciones(p: subprocess.CompletedProcess) -> int:
    assert p.returncode == 0, p.stdout + p.stderr
    return int(p.stdout.split()[-1])


def copia_de(b: Banco, a: Path) -> Banco:
    shutil.copytree(b.disco, a / "disco")
    nuevo = object.__new__(Banco)
    nuevo.disco, nuevo.copias, nuevo.r = a / "disco", b.copias, a / "disco/coinalyze"
    return nuevo


def puntos(n: int) -> list[int]:
    """Quince a lo largo de la corrida, con la primera y la ultima operacion."""
    assert n >= 15
    return sorted({1 + round(i * (n - 1) / 14) for i in range(15)})


def test_5_matado_en_quince_puntos_se_termina_o_se_deshace(banco, tmp_path):
    antes = banco.arbol(True)
    entero = copia_de(banco, tmp_path / "entero")
    n = operaciones(matado(entero, 0, "--escribe"))
    bueno, vistos = resultado(entero), set()
    for i in puntos(n):
        b = copia_de(banco, tmp_path / f"m{i}")
        assert matado(b, i, "--escribe").returncode == -signal.SIGKILL
        b.cuadra()
        lotes = list((b.r / ".recupera-honda").iterdir()) if (b.r / ".recupera-honda").exists() else []
        vistos.add((len(b.lineas()), len([f for f in b.r.glob("libro-honda/*/*")]) == len(bueno[0])))
        otro = copia_de(b, tmp_path / f"d{i}")
        if lotes:
            p = otro.corre("--deshace", lotes[0].name)
            assert p.returncode == 0, p.stderr
        assert otro.arbol(True) == antes, i
        if lotes and not b.lineas():  # mirar dice que hay algo a medias, y no toca nada
            foto = b.arbol(True)
            p = b.corre()
            assert p.returncode == 1 and "se quedo a medias" in p.stdout and b.arbol(True) == foto
        p = b.corre("--escribe")
        assert p.returncode == 0, p.stdout + p.stderr
        assert resultado(b) == bueno, i
        assert b.corre("--deshace", b.lote()).returncode == 0 and b.arbol(True) == antes
    assert {(0, False), (0, True), (len(bueno[0]), True)} <= vistos  # antes, a mitad y despues del manifiesto


def test_5_matado_en_quince_puntos_al_deshacer(banco, tmp_path):
    antes = banco.arbol(True)
    assert banco.corre("--escribe").returncode == 0
    lote = banco.lote()
    n = operaciones(matado(copia_de(banco, tmp_path / "entero"), 0, "--deshace", lote))
    for i in puntos(n):
        b = copia_de(banco, tmp_path / f"m{i}")
        assert matado(b, i, "--deshace", lote).returncode == -signal.SIGKILL
        b.cuadra()
        if (b.r / ".recupera-honda" / lote / "DESHACER.tsv").exists():  # no se escribe encima de algo a medio quitar
            p = b.corre("--escribe")
            assert p.returncode == 1 and f"--deshace {lote} lo quita" in p.stdout, p.stdout + p.stderr
        if (b.r / ".recupera-honda" / lote).exists():
            assert b.corre("--deshace", lote).returncode == 0
        assert b.arbol(True) == antes, i


def test_6_deshacer_solo_quita_lo_suyo(banco):
    assert banco.corre("--escribe").returncode == 0
    lote, suyas = banco.lote(), banco.lineas()
    cambiado = banco.r / ta.nombre(t("2026-11-21 02:00"))
    cambiado.write_bytes(b"otra cosa")
    nueva = f"libro_honda\t2026-12-23T01:00:00Z\t720\t9\t{'c' * 64}\t2026-12-23T02:13:00Z\n"  # archiva.sh siguio
    with (banco.r / "MANIFIESTO.tsv").open("a") as f:
        f.write(nueva)
    p = banco.corre("--deshace", lote)
    assert p.returncode == 1 and "2026-11-21/libro_honda-20261121T02Z.tsv.gz ya no es el que puso el lote" in p.stdout
    esta = "\t".join(next(li for li in suyas if li[1] == "2026-11-21T02:00:00Z")) + "\n"
    assert (banco.r / "MANIFIESTO.tsv").read_text() == PREVIO + esta + nueva
    assert [f.name for f in banco.r.glob("libro-honda/*/*")] == [cambiado.name] and cambiado.read_bytes() == b"otra cosa"


def test_6_si_lo_preparado_cambia_no_se_pone(banco, tmp_path):
    n = operaciones(matado(copia_de(banco, tmp_path / "entero"), 0, "--escribe"))
    antes = banco.arbol(True)
    for i in range(n // 2, n):  # el primer punto con el lote apuntado y nada en su sitio
        b = copia_de(banco, tmp_path / f"m{i}")
        matado(b, i, "--escribe")
        if list(b.r.glob(".recupera-honda/*/LOTE.tsv")):
            break
    f = sorted(b.r.glob(".recupera-honda/*/*/*.gz"))[-1]
    f.write_bytes(b"roto")
    p = b.corre("--escribe")
    assert p.returncode == 1 and "no es lo que el lote preparo" in p.stderr and b.lineas() == [], p.stdout + p.stderr
    assert b.corre("--deshace", b.lote()).returncode == 0 and b.arbol(True) == antes


# ------------------------------------------------------------------------------------ K115
def test_7_k115_exige_lo_recuperado_y_exime_la_lista(banco, tmp_path, monkeypatch, capsys):
    p = banco.corre("--escribe")
    e = Escena(tmp_path, monkeypatch, capsys)
    for d in (e.man, e.base):  # el estado del nodo: archivada desde las 13:00Z del 12-18
        for k in [k for k in d if k[0] == "libro_honda" and k[1] < "2026-12-18T13:00:00Z"]:
            del d[k]
    # lo que imprimio, menos lo que en el banco no esta archivado y en el nodo si (13:00Z a 23:00Z del 12-18)
    lista = tramos(p.stdout)
    assert lista == (("2026-11-04T00:00:00Z", "2026-11-20T21:00:00Z"), ("2026-11-21T09:00:00Z", "2026-12-18T23:00:00Z"))
    lista = (lista[0], (lista[1][0], "2026-12-18T12:00:00Z"))
    recuperadas = [li[1] for li in banco.lineas()]
    monkeypatch.setitem(e.k.PERDIDAS, "libro_honda", (lista, "ninguna copia la tiene"))
    e.man.update({("libro_honda", li[1]): int(li[2]) for li in banco.lineas()})
    rc, sale = e.juzga()
    assert rc == 0 and sale.startswith("VERDE  K115"), sale[:900]
    assert f"{1069 - len(recuperadas)} horas PERDIDAS y declaradas en 2 tramos, 2026-11-04T00:00:00Z a 2026-12-18T12:00:00Z: ninguna" in sale
    for h in (recuperadas[0], recuperadas[4], recuperadas[-1], "2026-12-18T13:00:00Z"):  # la primera, sin NACE, tambien
        n = e.man.pop(("libro_honda", h))
        rc, sale = e.juzga()
        assert rc == 1 and f"(d) libro_honda {h}: la base ya no la tiene" in sale and sale.count("\n   - ") == 0, sale[:600]
        e.man[("libro_honda", h)] = n
    e.man[("libro_honda", lista[0][1])] = 5  # una declarada que aparece
    rc, sale = e.juzga()
    assert rc == 1 and "la declaracion de PERDIDAS ha caducado" in sale


def test_7_sin_la_lista_los_huecos_son_rojo(banco, tmp_path, monkeypatch, capsys):
    """Con el lote puesto y HUECOS_HONDA sin rellenar, K115 los nombra: la lista no se puede olvidar."""
    e = Escena(tmp_path, monkeypatch, capsys)
    monkeypatch.setitem(e.k.PERDIDAS, "libro_honda", ((), ""))
    for d in (e.man, e.base):
        for k in [k for k in d if k[0] == "libro_honda" and k[1] < "2026-12-18T13:00:00Z"]:
            del d[k]
    assert e.juzga()[0] == 0  # antes de recuperar nada, como hoy
    e.man[("libro_honda", "2026-11-21T01:00:00Z")] = 12
    rc, sale = e.juzga()
    assert rc == 1 and "(d) libro_honda 2026-11-21T02:00:00Z" in sale, sale[:400]

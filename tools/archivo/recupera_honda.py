"""L13-H · devuelve al archivo las horas de libro_honda que solo quedan en copias viejas de la base (2026-11-04 a 12-18).

    recupera_honda.py [--copias CARPETA] [--archivo DISCO]             solo mira: que horas saldrian y que huecos quedan
    recupera_honda.py [--copias CARPETA] [--archivo DISCO] --escribe   las pone en el archivo
    recupera_honda.py [--archivo DISCO] --deshace LOTE                 quita lo que puso ese lote, y nada mas

Corre en el NODO, como archiva.sh: Python 3.11 o mas y nada fuera de la biblioteca estandar.

LAS COPIAS. CARPETA/*.copy.gz: los bloques COPY de las particiones libro_honda_pAAAAMMDD de cada volcado, y al lado
SHA256SUMS. pg_dump escribe las horas en la zona de su sesion (en 140, «-06»): aqui se pasan a UTC, que es como las escribe
archiva.sh. Un fichero cortado, una fila a medias, un bloque sin su cierre, una particion o unas columnas que no son las
suyas: no se escribe NADA de ninguna copia.

QUE HORA SALE. La que alguna copia cubre ENTERA: su primera fila es de MARGEN antes de que la hora empiece, o anterior, y
la ultima de MARGEN despues de que acabe, o posterior. Las filas de todas las copias se juntan por la clave primaria; si
dos dan la misma clave con distinto contenido, la hora se queda fuera. La que ya esta en el manifiesto o en la carpeta no
se toca. Una hora cubierta y sin filas se escribe vacia y se dice: es lo que hace archiva.sh, la base no las tenia.

EL FICHERO es el de `vuelca` y `una` de archiva.sh (tests/test_l13h_recupera.py los compara byte a byte).

SI SE CORTA. Todo se prepara en .recupera-honda/LOTE/, dentro del archivo. LOTE.tsv, con las lineas que iran al manifiesto,
se escribe cuando los ficheros ya estan en disco; luego se les da su nombre y al final se cambia el manifiesto de un golpe.
Una linea nunca esta sin su fichero. Un lote a medias lo termina --escribe y lo quita --deshace: los dos se pueden repetir.

rc: 0 bien · 1 hay un lote a medias, o algo del archivo no es lo que el lote puso · 2 copias, manifiesto o argumentos malos,
sin escribir nada · 3 el disco no esta montado · 4 hay un archiva.sh corriendo.
"""
from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import os
import re
import shutil
import sys
import time
import zlib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

TABLA, CARPETA = "libro_honda", "libro-honda"
COLUMNAS = ("ts, venue, symbol, ts_libro, fuente, paso, cubo, precio, vivo_compra, vivo_venta, compra_nivel, compras, "
            "venta_nivel, ventas, alcance_compra, alcance_venta, bytes_red")
CABECERA = b"tabla\thora\tfilas\tbytes\tsha256\tescrito"
# Lo que no se archivo: del 2026-11-04 a las 13:00Z del 12-18. Lo que ya esta en el manifiesto no se toca, asi que el
# tramo se mira hasta el final de ese dia sin suponer cual fue la primera hora archivada.
DESDE, HASTA = datetime(2026, 11, 4, tzinfo=UTC), datetime(2026, 12, 19, tzinfo=UTC)
H1 = timedelta(hours=1)
MARGEN = timedelta(seconds=60)  # dos vueltas de HONDA_S (app/libro_honda.py): cada fuente escribe una fila por vuelta
TOPE_LINEA = 1 << 20  # una fila ronda 1 KB

_TS = rb"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d{1,6})?[+-]\d\d(?::\d\d)?)"
_N = rb"\d+(?:\.\d+)?"
_NN, _LISTA = rb"(?:\\N|" + _N + rb")", rb"(?:\\N|\{" + _N + rb"(?:," + _N + rb")*\})"
FILA = re.compile(rb"\t".join([_TS, rb"([^\t\n]+)", rb"([^\t\n]+)", _TS, rb"([^\t\n]+", *[_N] * 5, _NN, _LISTA, _NN, _LISTA,
                               _NN, _NN, rb"\d+)\n"]))
BLOQUE = re.compile(r"COPY public\.libro_honda_p(\d{8}) \((.*)\) FROM stdin;\n")

Clave = tuple[datetime, bytes, bytes]


class Alto(Exception):
    def __init__(self, rc: int, texto: str) -> None:
        super().__init__(texto)
        self.rc = rc


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def nombre(h: datetime) -> str:
    return f"{h:%Y-%m-%d}/{TABLA}-{h:%Y%m%dT%H}Z.tsv.gz"


def sha(ruta: Path) -> str:
    with ruta.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


# ------------------------------------------------------------------------------------------------- las copias
def lineas(ruta: Path, solo: date | None = None) -> Iterator[tuple[date, bytes | None, int]]:
    """(dia de la particion, fila, numero de linea); la fila es None en la cabecera del bloque. Con `solo`, ese bloque."""
    abierto: date | None = None
    vistas: set[date] = set()
    n = 0
    try:
        with gzip.open(ruta, "rb") as f:
            while linea := f.readline(TOPE_LINEA):
                n += 1
                if not linea.endswith(b"\n"):
                    raise Alto(2, f"{ruta.name}:{n}: la linea esta cortada")
                if abierto is None:
                    if linea == b"\n":
                        continue
                    abierto = _dia_del_bloque(linea, f"{ruta.name}:{n}")
                    if abierto in vistas:
                        raise Alto(2, f"{ruta.name}:{n}: la particion del {abierto} sale dos veces")
                    vistas.add(abierto)
                    yield abierto, None, n
                elif linea == b"\\.\n":
                    if abierto == solo:
                        return
                    abierto = None
                elif solo is None or abierto == solo:
                    yield abierto, linea, n
    except (EOFError, OSError, zlib.error) as exc:
        raise Alto(2, f"{ruta.name}: el gzip no se lee entero ({exc})") from exc
    if abierto is not None:
        raise Alto(2, f"{ruta.name}: el bloque del {abierto} acaba sin su \\.")
    if not vistas:
        raise Alto(2, f"{ruta.name}: no trae ninguna particion")


def _dia_del_bloque(linea: bytes, donde: str) -> date:
    m = BLOQUE.fullmatch(linea.decode("utf-8", "replace"))
    if not m:
        raise Alto(2, f"{donde}: no es la cabecera de una particion de {TABLA}: {linea[:90]!r}")
    if m[2] != COLUMNAS:
        raise Alto(2, f"{donde}: las columnas no son las de {TABLA}, o van en otro orden")
    try:
        return datetime.strptime(m[1], "%Y%m%d").date()
    except ValueError:
        raise Alto(2, f"{donde}: la particion {m[1]} no es un dia") from None


def fila(linea: bytes, dia: date, donde: str) -> tuple[Clave, bytes]:
    """La clave de la fila (en el orden en que se escribe) y la fila como la da un COPY con la sesion en UTC."""
    m = FILA.fullmatch(linea)
    if not m:
        raise Alto(2, f"{donde}: la fila no tiene la forma de {TABLA} (cortada o cambiada)")
    try:
        ts, ts_libro = (datetime.fromisoformat(m[i].decode()).astimezone(UTC) for i in (1, 4))
    except ValueError as exc:
        raise Alto(2, f"{donde}: {exc}") from None
    if ts.date() != dia:
        raise Alto(2, f"{donde}: una fila de {iso(ts)} en la particion del {dia}")
    return (ts, m[3], m[2]), b"\t".join([_pg(ts), m[2], m[3], _pg(ts_libro), m[5]]) + b"\n"


def _pg(t: datetime) -> bytes:
    fraccion = f".{t.microsecond:06d}".rstrip("0") if t.microsecond else ""
    return f"{t:%Y-%m-%d %H:%M:%S}{fraccion}+00".encode()


@dataclass
class Copia:
    ruta: Path
    dias: set[date] = field(default_factory=set)
    primera: datetime | None = None
    ultima: datetime | None = None
    filas: int = 0
    fuera: int = 0

    def cubre(self, h: datetime) -> bool:
        return (h.date() in self.dias and self.primera is not None and self.ultima is not None
                and self.primera <= h - MARGEN and self.ultima >= h + H1 + MARGEN)


def lee_copias(carpeta: Path) -> list[Copia]:
    """Todas las copias, comprobadas enteras: su suma, su forma y que tramo cubre cada una."""
    try:
        texto = (carpeta / "SHA256SUMS").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise Alto(2, f"no puedo leer {carpeta}/SHA256SUMS: {exc}") from exc
    sumas = {Path(n).name: s for s, n in re.findall(r"^([0-9a-f]{64}) [ *](.+)$", texto, re.M) if n.endswith(".copy.gz")}
    rutas = {r.name: r for r in sorted(carpeta.glob("*.copy.gz"))}
    if not rutas or set(rutas) != set(sumas):
        raise Alto(2, f"las copias de {carpeta} no son las de SHA256SUMS: sobran {sorted(set(rutas) - set(sumas))}, "
                      f"faltan {sorted(set(sumas) - set(rutas))}")
    copias = []
    for n, ruta in rutas.items():
        if sha(ruta) != sumas[n]:
            raise Alto(2, f"{n}: su sha256 no es el de SHA256SUMS")
        c = Copia(ruta)
        for dia, linea, i in lineas(ruta):
            if linea is None:
                c.dias.add(dia)
                continue
            ts = fila(linea, dia, f"{n}:{i}")[0][0]
            c.primera, c.ultima = min(c.primera or ts, ts), max(c.ultima or ts, ts)
            c.filas += 1
            c.fuera += not DESDE <= ts < HASTA
        copias.append(c)
    return copias


def junta(copias: list[Copia], dia: date) -> tuple[dict[datetime, dict[Clave, bytes]], dict[datetime, Clave]]:
    """Las filas de un dia por hora y clave, y las horas en que dos copias se contradicen con su primera clave."""
    horas: dict[datetime, dict[Clave, bytes]] = {}
    contra: dict[datetime, Clave] = {}
    for c in copias:
        if dia not in c.dias:
            continue
        for _, linea, i in lineas(c.ruta, dia):
            if linea is None:
                continue
            k, texto = fila(linea, dia, f"{c.ruta.name}:{i}")
            h = k[0].replace(minute=0, second=0, microsecond=0)
            if horas.setdefault(h, {}).setdefault(k, texto) != texto:
                contra[h] = min(contra.get(h, k), k)
    return horas, contra


# ------------------------------------------------------------------------------------------------- el archivo
def asienta(ruta: Path) -> None:
    fd = os.open(ruta, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def escribe(ruta: Path, datos: bytes) -> None:
    with ruta.open("wb") as f:
        f.write(datos)
        f.flush()
        os.fsync(f.fileno())


class Archivo:
    def __init__(self, disco: Path) -> None:
        if not (disco / ".DISCO-ARCHIVO").is_file():
            raise Alto(3, f"no esta el testigo {disco}/.DISCO-ARCHIVO (el disco no esta montado): no escribo")
        self.raiz = disco / "coinalyze"
        self.manifiesto, self.horas = self.raiz / "MANIFIESTO.tsv", self.raiz / CARPETA
        self.lotes = self.raiz / ".recupera-honda"

    def cierra(self) -> None:
        """El mismo candado que archiva.sh; se suelta solo al acabar el proceso."""
        self._candado = (self.raiz / ".archiva.lock").open("a")
        try:
            fcntl.flock(self._candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Alto(4, "ya hay un archiva.sh corriendo") from None

    def lineas(self) -> list[bytes]:
        try:
            texto = self.manifiesto.read_bytes()
        except OSError as exc:
            raise Alto(2, f"no puedo leer el manifiesto: {exc}") from exc
        if not texto.startswith(CABECERA + b"\n") or not texto.endswith(b"\n"):
            raise Alto(2, f"{self.manifiesto}: sin su cabecera, o con la ultima linea cortada")
        return texto[:-1].split(b"\n")

    def cambia_manifiesto(self, nuevas: list[bytes], lote: Path) -> None:
        antes, tmp = self.manifiesto.stat(), lote / "MANIFIESTO.tmp"
        escribe(tmp, b"\n".join(nuevas) + b"\n")
        os.chmod(tmp, antes.st_mode & 0o7777)
        os.chown(tmp, antes.st_uid, antes.st_gid)
        os.replace(tmp, self.manifiesto)
        asienta(self.raiz)

    def listadas(self) -> set[str]:
        return {c[1].decode() for c in (li.split(b"\t") for li in self.lineas()) if c[0] == TABLA.encode()}

    def fichero(self, h: datetime) -> bool:
        """Hay un fichero de esa hora, de cualquier version; los .tmp que deja un archiva.sh cortado no cuentan."""
        f = self.horas / nombre(h)
        return any(".tmp." not in x.name for x in f.parent.glob(f.name.removesuffix(".tsv.gz") + "*"))

    def a_medias(self) -> list[tuple[Path, str]]:
        """Los lotes sin acabar y que les falta: «preparar», «poner» o «quitar»."""
        sale, m = [], set(self.lineas())
        for lote in sorted(self.lotes.iterdir()) if self.lotes.is_dir() else []:
            if (lote / "DESHACER.tsv").exists():
                sale.append((lote, "quitar"))
            elif not (lote / "LOTE.tsv").exists():
                sale.append((lote, "preparar"))
            elif not set(Lote(self, lote).suyas) <= m:
                sale.append((lote, "poner"))
        return sale


class Lote:
    """Lo apuntado de un lote: sus lineas del manifiesto y las carpetas que creo («#nueva»)."""

    def __init__(self, archivo: Archivo, carpeta: Path) -> None:
        self.a, self.carpeta = archivo, carpeta
        apunte = next((f for f in (carpeta / "DESHACER.tsv", carpeta / "LOTE.tsv") if f.exists()), None)
        todo = apunte.read_bytes().splitlines() if apunte else []
        self.suyas = [li for li in todo if not li.startswith(b"#")]
        self.nuevas = [archivo.raiz / li.split(b"\t")[1].decode() for li in todo if li.startswith(b"#nueva\t")]

    def ficheros(self) -> Iterator[tuple[bytes, str, str]]:
        for li in self.suyas:
            c = li.decode().split("\t")
            yield li, nombre(datetime.strptime(c[1], "%Y-%m-%dT%H:%M:%SZ")), c[4]

    def pon(self) -> None:
        """Da su nombre a lo preparado y, con todo en su sitio, cambia el manifiesto. Repetible desde cualquier punto."""
        for _, n, suma in self.ficheros():
            esta, f = self.a.horas / n, self.carpeta / n
            mira = esta if esta.exists() else f
            if not mira.exists() or sha(mira) != suma:
                raise Alto(1, f"{mira} no es lo que el lote preparo: no sigo; --deshace {self.carpeta.name} quita lo suyo")
            if mira is f:
                esta.parent.mkdir(parents=True, exist_ok=True)
                os.rename(f, esta)
        for d in sorted({(self.a.horas / n).parent for _, n, _ in self.ficheros()}):
            asienta(d)
            if (self.carpeta / d.name).is_dir():
                (self.carpeta / d.name).rmdir()
        for d in (self.a.horas, self.a.raiz):
            asienta(d)
        estan = self.a.lineas()
        ya = set(estan)
        self.a.cambia_manifiesto(estan + [li for li in self.suyas if li not in ya], self.carpeta)

    def quita(self) -> list[str]:
        """Primero las lineas y luego los ficheros. Devuelve los que ya no son los que puso: esos se quedan, con su linea."""
        if (self.carpeta / "LOTE.tsv").exists():
            os.rename(self.carpeta / "LOTE.tsv", self.carpeta / "DESHACER.tsv")
            asienta(self.carpeta)
        ajenos = {li: n for li, n, suma in self.ficheros() if (self.a.horas / n).exists() and sha(self.a.horas / n) != suma}
        fuera = set(self.suyas) - set(ajenos)
        estan = self.a.lineas()
        quedan = [li for li in estan if li not in fuera]
        if quedan != estan:
            self.a.cambia_manifiesto(quedan, self.carpeta)
        for li, n, _ in self.ficheros():
            if li in fuera:
                (self.a.horas / n).unlink(missing_ok=True)
        for d in reversed(self.nuevas):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        borra(self.carpeta)
        return sorted(ajenos.values())


def borra(lote: Path) -> None:
    """La carpeta de un lote, con su apunte lo ultimo: hasta entonces se sabe que quedaba por hacer."""
    for x in sorted(lote.iterdir(), key=lambda x: x.name == "DESHACER.tsv"):
        if x.is_dir():
            shutil.rmtree(x)
        else:
            x.unlink()
    lote.rmdir()
    if not any(lote.parent.iterdir()):
        lote.parent.rmdir()


# ------------------------------------------------------------------------------------------------- las ordenes
def recupera(a: Archivo, copias: list[Copia], lote: Path | None) -> tuple[list[bytes], list[datetime]]:
    """Dice dia a dia que sale y que falta. Con `lote`, deja cada fichero preparado ahi. Devuelve las lineas del manifiesto
    y los huecos que quedan."""
    listadas, escrito = a.listadas(), iso(datetime.now(UTC))
    salen: list[bytes] = []
    huecos: list[datetime] = []
    avisos: list[str] = []
    total: Counter[str] = Counter()
    for d in range((HASTA - DESDE).days):
        dia = (DESDE + timedelta(days=d)).date()
        filas, contra = junta(copias, dia)
        c: Counter[str] = Counter()
        for h in (DESDE + timedelta(days=d, hours=x) for x in range(24)):
            suyas = filas.pop(h, {})
            if iso(h) in listadas:
                c["ya estaban"] += 1
                continue
            if a.fichero(h):
                c["ya estaban"] += 1
                avisos.append(f"{iso(h)}: hay un fichero sin su linea en el manifiesto; no se toca")
            elif h in contra:
                c["contradichas"] += 1
                ts, activo, venue = contra[h]
                avisos.append(f"{iso(h)}: dos copias no dicen lo mismo de {venue.decode()} {activo.decode()} a las "
                              f"{_pg(ts).decode()}; se queda fuera")
            elif any(x.cubre(h) for x in copias):
                c["escritas"] += 1
                c["vacias"] += not suyas
                c["filas"] += len(suyas)
                datos = gzip.compress(b"".join(suyas[k] for k in sorted(suyas)), 6, mtime=0)
                salen.append(f"{TABLA}\t{iso(h)}\t{len(suyas)}\t{len(datos)}\t{hashlib.sha256(datos).hexdigest()}\t{escrito}"
                             .encode())
                if lote:
                    (lote / nombre(h)).parent.mkdir(exist_ok=True)
                    escribe(lote / nombre(h), datos)
                continue
            elif suyas:
                c["cortadas"] += 1
                minutos = sorted({k[0].minute for k in suyas})
                avisos.append(f"{iso(h)}: cortada, {len(minutos)} minutos con filas, del {minutos[0]:02d} al {minutos[-1]:02d}")
            else:
                c["faltan"] += 1
            huecos.append(h)
        total.update(c)
        print(f"{dia}  " + _cuentas(c, lote))
        if lote and (lote / str(dia)).is_dir():
            asienta(lote / str(dia))
    print(f"total       {_cuentas(total, lote)}")
    for x in avisos:
        print(f"  · {x}")
    return salen, huecos


def _cuentas(c: Counter[str], lote: Path | None) -> str:
    sin = f" ({c['vacias']} sin ninguna fila)" if c["vacias"] else ""
    return (f"{'escritas' if lote else 'saldrian'} {c['escritas']}{sin} · cortadas {c['cortadas']} · contradichas "
            f"{c['contradichas']} · faltan {c['faltan']} · ya estaban {c['ya estaban']} · filas {c['filas']}")


def di_huecos(huecos: list[datetime]) -> None:
    """Los huecos en tramos seguidos, con la forma de HUECOS_HONDA (harness/checks/K115-archivo.py)."""
    tramos: list[list[datetime]] = []
    for h in huecos:
        if tramos and h == tramos[-1][1] + H1:
            tramos[-1][1] = h
        else:
            tramos.append([h, h])
    print(f"huecos de {DESDE:%Y-%m-%d} a {HASTA - H1:%Y-%m-%d}: {len(huecos)} horas en {len(tramos)} tramos (primera y ultima "
          "hora, las dos dentro). Para HUECOS_HONDA de harness/checks/K115-archivo.py:")
    for d, h in tramos:
        print(f'    ("{iso(d)}", "{iso(h)}"),')


def prepara(a: Archivo, copias: list[Copia]) -> tuple[Path | None, list[datetime]]:
    while (lote := a.lotes / f"honda-{datetime.now(UTC):%Y%m%dT%H%M%SZ}").exists():
        time.sleep(0.1)  # dos corridas en el mismo segundo
    lote.mkdir(parents=True)
    salen, huecos = recupera(a, copias, lote)
    if not salen:
        borra(lote)
        return None, huecos
    dias = [a.horas / li.split(b"\t")[1][:10].decode() for li in salen]
    nuevas = [d for d in [a.horas, *dict.fromkeys(dias)] if not d.exists()]
    apunte = [f"#nueva\t{d.relative_to(a.raiz)}".encode() for d in nuevas] + salen
    escribe(lote / "LOTE.tmp", b"\n".join(apunte) + b"\n")
    os.rename(lote / "LOTE.tmp", lote / "LOTE.tsv")
    for d in (lote, a.lotes, a.raiz):
        asienta(d)
    return lote, huecos


def corre(args: argparse.Namespace) -> int:
    a = Archivo(args.archivo)
    if args.deshace or args.escribe:
        a.cierra()
    if args.deshace:
        lote = a.lotes / args.deshace
        if not re.fullmatch(r"honda-\d{8}T\d{6}Z", args.deshace) or not lote.is_dir():
            hay = sorted(x.name for x in a.lotes.iterdir()) if a.lotes.is_dir() else []
            raise Alto(2, f"no hay ningun lote {args.deshace}; hay: {', '.join(hay) or 'ninguno'}")
        n = len(Lote(a, lote).suyas)
        ajenos = Lote(a, lote).quita()
        print(f"deshecho {lote.name}: {n - len(ajenos)} horas quitadas del archivo y del manifiesto")
        for x in ajenos:
            print(f"  · {x} ya no es el que puso el lote: se queda, con su linea")
        return 1 if ajenos else 0
    medias = a.a_medias()
    if any(que == "quitar" for _, que in medias) or (medias and not args.escribe):
        for lote, que in medias:
            print(f"el lote {lote.name} se quedo a medias (le falta {que}): "
                  + ("" if que == "quitar" else "--escribe lo termina o ") + f"--deshace {lote.name} lo quita")
        return 1
    copias = lee_copias(args.copias or a.raiz / "libro-honda-recuperado")
    for lote, que in medias:
        if que == "poner":
            Lote(a, lote).pon()
            print(f"terminado el lote {lote.name}, que se quedo a medias: {len(Lote(a, lote).suyas)} horas")
        else:
            borra(lote)
            print(f"borrado {lote.name}, a medio preparar")
    for c in copias:
        tramo = f"de {iso(c.primera)} a {iso(c.ultima)}" if c.primera and c.ultima else "todas sus particiones vacias"
        print(f"{c.ruta.name}: {len(c.dias)} particiones, {c.filas} filas, {tramo}"
              + (f"; {c.fuera} filas fuera del tramo que se recupera" if c.fuera else ""))
    if not args.escribe:
        di_huecos(recupera(a, copias, None)[1])
        print("solo he mirado: con --escribe se ponen en el archivo")
        return 0
    lote, huecos = prepara(a, copias)
    if lote is None:
        di_huecos(huecos)
        print("nada que escribir")
        return 0
    Lote(a, lote).pon()
    di_huecos(huecos)
    print(f"puesto el lote {lote.name}: {len(Lote(a, lote).suyas)} horas. Para quitarlo: --deshace {lote.name}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Devuelve al archivo las horas de libro_honda que quedan en copias viejas.")
    p.add_argument("--copias", type=Path, help="por omision, libro-honda-recuperado dentro del archivo")
    p.add_argument("--archivo", type=Path, default=Path("/mnt/archivo"), help="el disco, con su testigo .DISCO-ARCHIVO")
    que = p.add_mutually_exclusive_group()
    que.add_argument("--escribe", action="store_true")
    que.add_argument("--deshace", metavar="LOTE")
    try:
        return corre(p.parse_args())
    except Alto as exc:
        print(f"ABORTO: {exc}", file=sys.stderr)
        return exc.rc


if __name__ == "__main__":
    sys.exit(main())

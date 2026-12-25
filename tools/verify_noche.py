"""VERIFY CADA NOCHE EN 143 (fase 2 · PR 32 · T18b). coinalyze-verify-noche.timer (06:20Z) corre harness/bin/verify
como ROOT desde la COPIA CONGELADA de root (deploy/143/instala.sh: /opt/coinalyze-143/<sha>, clon propio de root con su
.venv) y deja una tabla por noche. Nunca el arbol de devops: si lo que va a correr no es esa copia, NO corre.

CONTRATO (P1)
  Espacio de montaje (deploy/143/coinalyze-verify-noche.service): /srv/coinanalyze es un tmpfs de root SOLO para este
    servicio, con harness/ (el de siempre; verify escribe en estado/) y repo/ (la copia congelada, solo lectura). De lo
    demas de /srv/coinanalyze (de devops, de solo lectura en la VISTA) se enlazan SOLO los nombres de DATOS, los que leen
    los checks; nada que python o el shell busquen. Los B= y los enlaces harness/{bin,checks} llevan asi a la copia, y
    devops no cambia lo que corre ni renombrando repo/ o harness/: el /srv/coinanalyze que puede tocar no esta aqui.
  cwd: verify corre en --cwd, un directorio de root VACIO (RuntimeDirectory): con `python3 -c` el cwd es sys.path[0], y un
    json.py de devops en el cwd se importaria como root. La unidad pone ademas PYTHONSAFEPATH=1 y aqui se pasa a verify.
  Arbol (arbol_congelado): repo/ es el MISMO directorio que la copia de la que se cargo este fichero, de solo lectura;
    harness/bin y harness/checks llevan a repo/; y /srv/coinanalyze, harness/, harness/env (lo cargan los checks), la copia
    y el python de su .venv son de root y nadie mas escribe en su cadena (la regla de harness/bin/_entorno); el cwd, vacio
    y de root; harness/estado/noche (o estado/, si aun no existe), igual. Si no: NO corre, rc=ARBOL, y la tabla va a
    --constancia (/var/lib/coinalyze-verify-noche, StateDirectory de root), NUNCA a un harness que otro pueda cambiar.
  Espera: mientras viva un Runner.Worker (despliegue) u otro harness/bin/verify, cada 60 s y 30 min como mucho; luego corre
    y lo apunta (ocupado=). Cerrojo --lock (/run/coinalyze-verify-noche/cerrojo, RuntimeDirectory de root; /run/lock es
    1777 y devops lo tomaria) tomado: lo dice y sale 0 sin correr.
  Tabla: harness/estado/noche/verify-AAAA-MM-DD.tsv (fecha UTC del inicio; si ya existe, -HHMM; nunca pisa; 644), por
    os.replace desde un .parcial abierto O_EXCL|O_NOFOLLOW y escrito solo por su descriptor. verify escribe a
    <nombre>.out.parcial y .err.parcial (VERIFY_TIEMPOS=1, tope 2 h: 124).
      # verify-noche fecha= inicio= fin= duracion_s= rc= espera_s= ocupado= carga1=ini/fin arbol= head= head_fecha=
        ayer=ok rc=N|FALTA
      check<TAB>estado<TAB>segundos<TAB>mensaje    una por fila de verify; TAB, CR y los demas cortes de linea a espacio;
                                                   sin tiempo, «-»
      # <linea>                                    lo que no es una fila (en blanco no), tal cual
      # resumen V R N
    rc= el de verify, 124 (tope; las filas ya escritas se quedan) o ARBOL. arbol= el que declara verify (verify:187); head=
    el commit de repo/ y head_fecha= su fecha (el vigia compara head= con la punta de repo/). Sin rotacion (~9 KB/dia).
  Detalle (NOC-1): noche/detalle/<nombre de la tabla>.<check>.txt (640), uno por cada check que no salio VERDE, para saber de
    dia que dijo un rojo de madrugada. La primera linea, sus cifras; detras, su salida:
      # verify-noche-detalle check= estado= rc= segundos= carga1=ini/fin fecha=
    verify deja la salida en crudo en un directorio 700 junto al cerrojo (/run, memoria: nunca en disco) y aqui pasa por
    harness/bin/busca-secretos ANTES de escribirse: la linea sospechosa se cambia por «[linea oculta: <clase>]», y una clave
    privada, por entero. Pasa dos veces: linea a linea, y con cada linea pegada a las que la siguen, por si un salto de linea
    parte un token. Lo que no se pudo pasar por el filtro no se guarda y se dice. 200 KB por check como mucho: lo primero y
    lo ultimo, con lo que falta en medio. Se guardan 30 noches: lo mas viejo que escribio este programa (el nombre Y la primera
    linea) se borra; las tablas y lo de cualquier otro no se tocan. Si no se puede escribir, la noche sigue y la tabla lo dice
    con una linea «# detalle: ...»; con el disco lleno la tabla va antes que el detalle.
  Salida: 0 si escribio la tabla (sea cual sea el rc de verify), 1 si no.
Formato y lectura viven aqui una sola vez (P5): tabla(), lee_tabla(), ultima_tabla(); la clave verify_noche de
tools/vigia143.py los usa. Biblioteca estandar y nada mas: corre con el python del sistema (python3 -I).
Uso: python3 -I tools/verify_noche.py [--srv D] [--vista D] [--cwd D] [--constancia D] [--lock F] [--tope S]
     [--espera-max S] [--paso S] [--ocupa P]
     python3 -I tools/verify_noche.py --detalle K113 [--noche AAAA-MM-DD]   lo que dijo un check esa noche (por omision, la
     ultima que tenga algo de el); como root, que los ficheros son suyos. 0 si lo habia, 1 si no.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import fnmatch
import itertools
import os
import pathlib
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta

SRV = pathlib.Path("/srv/coinanalyze")
VISTA = pathlib.Path("/run/coinalyze-verify-noche/srv")
LOCK = pathlib.Path("/run/coinalyze-verify-noche/cerrojo")
CWD = pathlib.Path("/run/coinalyze-verify-noche-vacio")
CONSTANCIA = pathlib.Path("/var/lib/coinalyze-verify-noche")
# Los UNICOS nombres de la VISTA que se enlazan en el tmpfs: los datos que leen los checks que corre verify (checks/*.sh).
DATOS = ("CAMBIOS.md",       # K49-libretas-fuera-de-143.sh:29
         "evidencia",        # K118-libro-honda.sh:28 (c151-libro-honda-muestra.json.xz)
         "muestra-anatomia",  # K119-esperado.json:3 (CER-2: sin ella K119 no midio ni una noche)
         "espejo-*.sql.gz")  # K82-el-espejo-contra-su-volcado.sh:69
CORTES = "\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"  # lo que str.splitlines() toma por fin de linea, ademas de \n
RAIZ = pathlib.Path(__file__).resolve().parents[1]
TOPE = 2 * 3600
ESPERA_MAX = 30 * 60
PASO = 60
OCUPA = ("Runner.Worker", "harness/bin/verify")
NOMBRE = re.compile(r"^verify-(\d{4}-\d{2}-\d{2})(-\d{4}|-\d{6})?\.tsv$")
FILA = re.compile(r"^(.{22,}?) (VERDE|ROJO |NOMED)(?: (.*))?$")  # harness/bin/verify:77 «%-22s %-5s %s»
RESUMEN = re.compile(r"^\d+ VERDE +\d+ ROJO +\d+ NOMED\b")  # verify:187
MEDIDO = re.compile(r" medido como \S+ en (\S+)")
TIEMPO = re.compile(r"^(\d+)\t(.+)$")  # verify:67 «segundos<TAB>id»

DETALLE = re.compile(r"^(verify-(\d{4}-\d{2}-\d{2})(?:-\d{4}|-\d{6})?)\.([A-Za-z0-9_()~.-]+)\.txt(\.parcial)?$")
FIRMA = "# verify-noche-detalle "
DETALLE_MAX = 200 * 1024  # bytes de un fichero de detalle, con su primera linea y el aviso del corte
DETALLE_NOCHES = 30
FILTRO = RAIZ / "harness/bin/busca-secretos"
FILTRO_TOPE = 60  # segundos para un check
FILTRO_TOTAL = 300  # y para toda la noche: la unidad mata a las 2 h 45 min


def _limpio(s: str) -> str:
    return s.translate({ord(c): " " for c in "\t" + CORTES})


def tabla(cab: dict, ayer: str, salida: bytes, tiempos: bytes, notas: list[str] = ()) -> str:
    """Nucleo puro. cab: fecha inicio fin duracion_s rc espera_s ocupado carga1 head (arbol sale de la salida)."""
    seg = {}
    resto = []
    for linea in tiempos.decode("utf-8", "replace").split("\n"):
        m = TIEMPO.match(linea)
        if m:
            seg[m.group(2)] = m.group(1)
        elif linea.strip():
            resto.append("# " + _limpio(linea))
    cuerpo, cuenta, arbol = [], {"VERDE": 0, "ROJO": 0, "NOMED": 0}, "?"
    for linea in salida.decode("utf-8", "replace").split("\n"):
        if not linea.strip():
            continue
        m = None if RESUMEN.match(linea) else FILA.match(linea)
        if m is None:
            a = MEDIDO.search(linea) if RESUMEN.match(linea) else None
            arbol = a.group(1) if a else arbol
            cuerpo.append("# " + _limpio(linea))
            continue
        ident, estado = m.group(1).rstrip(), m.group(2).strip()
        cuenta[estado] += 1
        cuerpo.append("\t".join([_limpio(ident), estado, seg.get(ident, "-"), _limpio(m.group(3) or "")]))
    campos = {**cab, "arbol": arbol}
    orden = ("fecha", "inicio", "fin", "duracion_s", "rc", "espera_s", "ocupado", "carga1", "arbol", "head", "head_fecha")
    linea1 = "# verify-noche " + " ".join(f"{k}={campos.get(k, '?')}" for k in orden) + f" ayer={ayer}"
    pie = f"# resumen {cuenta['VERDE']} {cuenta['ROJO']} {cuenta['NOMED']}"
    return "\n".join([linea1, *("# " + _limpio(n) for n in notas), *cuerpo, *resto, pie]) + "\n"


def lee_tabla(texto: str) -> dict:
    """-> {"cab": {clave: valor}, "ayer": str, "filas": [(check, estado, segundos, mensaje)], "resumen": (V, R, N)|None,
    "fin": datetime|None}. Una cabecera ilegible deja cab vacio y fin None."""
    lineas = texto.split("\n")
    cab, ayer = {}, ""
    if lineas and lineas[0].startswith("# verify-noche "):
        cuerpo, _, ayer = lineas[0][len("# verify-noche "):].partition(" ayer=")
        cab = dict(x.split("=", 1) for x in cuerpo.split(" ") if "=" in x)
    filas, resumen = [], None
    for linea in lineas[1:]:
        if linea.startswith("# resumen "):
            try:
                resumen = tuple(int(x) for x in linea.split()[2:5])
            except ValueError:
                resumen = None
        elif linea and not linea.startswith("#"):
            filas.append(tuple(linea.split("\t")))
    try:
        fin = datetime.strptime(cab["fin"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except (KeyError, ValueError):
        fin = None
    return {"cab": cab, "ayer": ayer, "filas": filas, "resumen": resumen, "fin": fin}


def ultima_tabla(noche: pathlib.Path) -> tuple[pathlib.Path, dict] | None:
    """La tabla TERMINADA que acabo la ultima (por fin=); los .parcial no cuentan. Sin el directorio: FileNotFoundError."""
    mejor = None
    for n in sorted(os.listdir(noche)):
        if not NOMBRE.match(n):
            continue
        try:
            t = lee_tabla((noche / n).read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if t["fin"] is not None and (mejor is None or t["fin"] >= mejor[1]["fin"]):
            mejor = (noche / n, t)
    return mejor


# Que es una linea que busca-secretos ya senalo: el solo dice cual es. En su orden; la ultima es lo que queda.
CLASES = ((re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "clave privada"),
          (re.compile(r"ghp_|github_pat_|gh[a-z]_[A-Za-z0-9]{16}"), "token de GitHub"),
          (re.compile(r"AKIA[0-9A-Z]{12}"), "clave de AWS"),
          (re.compile(r"sk-[A-Za-z0-9-]{20}"), "clave de una API de modelos"),
          (re.compile(r"://[^/\s:@]*:[^/\s@]+@"), "URL con contrasena"),
          (re.compile(r"(?i)authorization"), "cabecera de autorizacion"),
          (re.compile(r"(^|\D)\d{8,10}:[A-Za-z0-9_-]{35}"), "llave de un bot"),
          (re.compile(r"(?i)^\s*(password|machine\s.*\spassword)\s"), "linea de netrc"),
          (re.compile(""), "valor de una credencial"))
TAMBIEN = re.compile(r"gh[a-z]_[A-Za-z0-9]{16,}")  # el de una sesion de gh (gho_): busca-secretos solo conoce ghp_

# UN TOKEN PARTIDO POR UN SALTO DE LINEA (NOC-1, C3). busca-secretos mira linea a linea: de un token en dos lineas podian
# quedar a la vista las dos. Se le da una segunda vuelta con cada linea pegada a las que la siguen.
SALTO = re.compile(rb"\r*\n|\r+")  # un \r suelto tambien parte la linea
DELANTE = re.compile(r"[\s|>+]*")  # lo que una salida doblada, sangrada o una traza pone antes de lo que sigue
TROZO = re.compile(r"[A-Za-z0-9_/+.=@%~:-]+")  # de que esta hecho el trozo de un token
ACABA = re.compile(r"[A-Za-z0-9_/+.=@%~:-]{6,}\s*$")  # la linea acaba en algo que puede seguir en la siguiente
LEGIBLE = 12  # los signos de un token que pueden quedar a la vista, entre todos sus trozos
PARTES = 5  # lineas en que puede venir partido
MIRA = 64  # signos pegados con los que ya se conoce cualquiera (el que mas pide, la llave de un bot: 35)
MAS_LARGO = 256  # y los que puede ocupar lo que le queda
TRAMO = 400  # de una linea muy larga, lo que se pega: su final, o su principio
BLOQUE = 50_000  # pegadas que van al filtro de una vez: con medio millon de lineas cortas, todas juntas son 1,8 GB


def _sigue(linea: str) -> str:
    return linea[DELANTE.match(linea).end():].rstrip()


def _finales(linea: str) -> list[str]:
    """Su ultima palabra, las dos ultimas y las tres ultimas: donde puede empezar otro token en una linea que ya se tapa."""
    palabras = [m.start() for m in re.finditer(r"\S+", linea[-TRAMO:])]
    return [linea[-TRAMO:][x:].rstrip() for x in palabras[:-4:-1]]


def _primero(linea: str) -> str:
    return m[0][:TRAMO] if (m := TROZO.match(_sigue(linea))) else ""


def _pegadas(lineas: list[str], malas: set[int], sabidos: set[str]):
    """(primera, ultima, texto) de cada linea pegada a las que la siguen. Dos maneras: sin nada entre ellas (el salto parte el
    valor) y con un espacio en una de las juntas (cayo donde lo habia: «Bearer» y su valor). De una linea que ya se tapa (malas)
    se pega solo su final, o su primer trozo si va detras; si ese trozo ya es el secreto (sabidos), pegarlo no dice nada nuevo y
    culparia a la vecina."""
    for n, linea in enumerate(lineas, 1):
        if n in malas:
            principios = [x for x in _finales(linea) if x not in sabidos]
        else:  # el signo de delante, para que el corte no haga pasar lo de en medio por un principio de linea
            a = linea.rstrip()
            principios = [a if len(a) <= TRAMO else "\u2026" + a[-TRAMO:]] if a else []
        for a in principios:
            sin, con, largo, k = a, [], 0, n
            while largo < MIRA and (k == n or k not in malas) and k < min(n + PARTES - 1, len(lineas)):
                k += 1
                s = _primero(lineas[k - 1]) if k in malas else _sigue(lineas[k - 1])[:TRAMO]
                if not s or (k in malas and s in sabidos):
                    break
                sin, con = sin + s, [*(x + s for x in con), f"{sin} {s}"]
                yield from ((n, k, x) for x in (sin, *con))
                largo += len(s)


def partidas(lineas: list[str], malas: set[int], vistas: list[tuple[int, int, str]], acaban: set[int]) -> dict[int, str]:
    """{linea: clase} de las que hay que tapar ademas de `malas`. vistas: lo pegado que resulto ser un secreto; de cada uno vale
    el tramo mas corto (el que no lleva otro dentro). acaban: las de `malas` cuyo secreto llega al final de la linea. Detras de
    una linea tapada que acaba en un trozo se tapa lo que le siga, hasta que a la vista queden LEGIBLE signos como mucho."""
    corta = {}
    for a, z, texto in vistas:
        if z < corta.get(a, (len(lineas) + 1, ""))[0]:
            corta[a] = (z, texto)
    tapadas, dentro = {}, len(lineas) + 1
    for a in sorted(corta, reverse=True):
        z, texto = corta[a]
        if z < dentro:
            dentro = z
            clase = next(c for r, c in CLASES if r.search(texto))
            tapadas |= {n: clase for n in range(a, z + 1) if n not in malas}
    for n in sorted(acaban | set(tapadas)):
        if not ACABA.search(lineas[n - 1][-TRAMO:]):  # entera tardaria el cuadrado de su largo
            continue
        suyas, k = [], n + 1
        while sum(x for _, x in suyas) < MAS_LARGO and k <= len(lineas) and k not in malas and k not in tapadas:
            s = _sigue(lineas[k - 1])
            m = TROZO.match(s)
            suyas.append((k, len(m[0]) if m else 0))
            if not m or m[0] != s:
                break
            k += 1
        ve = 0
        while suyas and ve + suyas[-1][1] <= LEGIBLE:
            ve += suyas.pop()[1]
        clase = tapadas.get(n) or next(c for r, c in CLASES if r.search(lineas[n - 1]))
        tapadas |= {x: clase for x, _ in suyas}
    return tapadas


def tapa(texto: str, senaladas: set[int], rotas: dict[int, str] | None = None) -> str:
    """El texto con las lineas senaladas (desde 1) cambiadas por su clase, y las rotas (partidas) por la que traen. Una clave
    privada se tapa hasta su END, o hasta el final si no lo tiene: busca-secretos solo senala su cabecera."""
    sale, clave, rotas = [], False, rotas or {}
    for n, linea in enumerate(texto.split("\n"), 1):
        if clave:
            clave = "-----END " not in linea
        elif n in senaladas or n in rotas or TAMBIEN.search(linea):
            clase = rotas.get(n) or next(c for r, c in CLASES if r.search(linea))
            clave = clase == "clave privada" and "-----END " not in linea
            sale.append(f"[linea oculta: {clase}]")
        else:
            sale.append(linea)
    return "\n".join(sale)


def recorta(cabeza: str, cuerpo: str, tope: int = DETALLE_MAX) -> bytes:
    """cabeza y cuerpo en UTF-8, en `tope` bytes como mucho: si no caben, el principio y el final del cuerpo y lo que falta."""
    a, b = cabeza.encode(), cuerpo.encode()
    if len(a) + len(b) <= tope:
        return a + b
    cabe = tope - len(a) - 100  # el aviso
    ini, fin = b[:cabe - cabe // 2].decode("utf-8", "ignore").encode(), b[-(cabe // 2):].decode("utf-8", "ignore").encode()
    return a + ini + f"\n[... cortado: faltan {len(b) - len(ini) - len(fin)} de {len(b)} bytes ...]\n".encode() + fin


# ---- borde ----
def _senaladas(texto: str, donde: pathlib.Path, tope: float) -> set[int] | None:
    """Las lineas que senala harness/bin/busca-secretos; None si no se pudo mirar."""
    f = donde / "filtro"
    try:
        f.write_text(texto, encoding="utf-8", newline="")
        r = subprocess.run(["bash", str(FILTRO), str(f)], capture_output=True, timeout=tope, check=False, cwd=donde)
        lineas = {int(x) for x in re.findall(rb"^   .*:(\d+)$", r.stdout, re.M)}
        return lineas if r.returncode == (1 if lineas else 0) else None
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        f.unlink(missing_ok=True)


def _filtra(texto: str, donde: pathlib.Path, queda) -> str | None:
    """El texto sin lo que parece un secreto, entero o partido en varias lineas; None si alguna de las dos vueltas no se pudo
    dar. queda: los segundos que hay para cada vuelta, la segunda con todos sus bloques."""
    malas = _senaladas(texto, donde, queda())
    if malas is None:
        return None
    lineas = texto.split("\n")
    malas |= {n for n, x in enumerate(lineas, 1) if TAMBIEN.search(x)}
    hasta = time.monotonic() + queda()

    def secretos(textos: list[str]) -> set[str] | None:
        rotas = _senaladas("\n".join(textos), donde, max(0.1, hasta - time.monotonic()))
        return None if rotas is None else {x for n, x in enumerate(textos, 1) if n in rotas or TAMBIEN.search(x)}

    finales = {n: _finales(lineas[n - 1]) for n in malas}
    sabidos = secretos(sorted({x for n in malas for x in (*finales[n], _primero(lineas[n - 1]))} - {""}))
    if sabidos is None:
        return None
    vistas, pegadas = [], _pegadas(lineas, malas, sabidos)
    while bloque := list(itertools.islice(pegadas, BLOQUE)):
        malos = secretos(list(dict.fromkeys(x for *_, x in bloque)))
        if malos is None:
            return None
        vistas += [p for p in bloque if p[2] in malos]
    return tapa(texto, malas, partidas(lineas, malas, vistas, {n for n in malas if not sabidos.isdisjoint(finales[n])}))


def _propios(d: pathlib.Path) -> list[tuple[str, re.Match]]:
    """Los ficheros de detalle que escribio este programa: por el nombre y por la primera linea."""
    sale = []
    for n in sorted(os.listdir(d)):
        m = DETALLE.match(n)
        if m:
            with contextlib.suppress(OSError), open(os.open(d / n, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
                if stat.S_ISREG(os.fstat(f.fileno()).st_mode) and f.read(len(FIRMA)) == FIRMA.encode():
                    sale.append((n, m))
    return sale


def _borra_viejos(d: pathlib.Path, hoy: datetime) -> None:
    limite = f"{hoy - timedelta(days=DETALLE_NOCHES - 1):%Y-%m-%d}"
    for n, m in _propios(d):
        if m.group(2) < limite:
            (d / n).unlink(missing_ok=True)


def _guarda_detalles(crudo: pathlib.Path, d: pathlib.Path, base: str, inicio: datetime) -> tuple[list[pathlib.Path], list[str]]:
    """-> (lo escrito, lo que hay que decir en la tabla). No lanza por el disco: la noche va antes que su detalle."""
    hechos, notas = [], []
    pendientes = sorted(x for x in crudo.iterdir() if x.is_file())
    if not pendientes and not os.path.lexists(d):
        return [], []
    try:
        _abre_dir(d, False)
        _borra_viejos(d, inicio)
    except OSError as e:
        return [], [f"detalle: no se guardo ninguno, no puedo escribir en {d} ({type(e).__name__}: {e.strerror or e})"]
    hasta = time.monotonic() + FILTRO_TOTAL
    for f in pendientes:
        try:
            datos, _, cuerpo = f.read_bytes().partition(b"\n")
            f.unlink()  # la memoria de /run, cuanto antes
            estado, rc, seg, c0, c1 = datos.decode().split("\t")
            # lo que no es UTF-8 y los signos de control (un ESC mueve la pantalla de quien lo lee), escritos: \xff
            texto = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", lambda m: f"\\x{ord(m[0]):02x}",
                           SALTO.sub(b"\n", cuerpo).decode("utf-8", "backslashreplace"))
            texto = _filtra(texto, crudo, lambda: max(0.1, min(FILTRO_TOPE, hasta - time.monotonic())))
            if texto is None:
                texto = "[no se guarda: no se pudo mirar si llevaba un secreto]\n"
                notas.append(f"detalle: {f.name} no se pudo pasar por busca-secretos y no se guardo lo que dijo")
            nombre = re.sub(r"[^A-Za-z0-9_()~.-]", "_", f.name)
            cabeza = (f"{FIRMA}check={nombre} estado={estado} rc={rc} segundos={seg} carga1={c0}/{c1} fecha={_z(inicio)}\n")
            destino = d / f"{base}.{nombre}.txt"
            while os.path.lexists(destino):  # dos nombres que solo se distinguen en un signo raro
                destino = destino.with_name(f"{destino.name[:-4]}~.txt")
            _escribe(pathlib.Path(f"{destino}.parcial"), recorta(cabeza, texto), 0o640)
            os.replace(f"{destino}.parcial", destino)
            hechos.append(destino)
        except (OSError, ValueError) as e:
            with contextlib.suppress(OSError, UnboundLocalError):
                os.unlink(f"{destino}.parcial")
            notas.append(f"detalle: no se guardo el de {f.name} ({type(e).__name__}: {getattr(e, 'strerror', None) or e})")
    return hechos, notas


def muestra(check: str, dia: str | None, dirs: tuple[pathlib.Path, ...]) -> int:
    """Escribe en la salida lo que dijo `check` (entero o su numero: K113) la noche `dia`, o la ultima en que dijo algo."""
    vistos = []
    for d in dirs:
        try:
            vistos += [(m.group(2), d / n) for n, m in _propios(d) if not m.group(4) and
                       (m.group(3) == check or m.group(3).startswith((f"{check}-", f"{check}~")))]
        except FileNotFoundError:
            continue
        except OSError as e:
            print(f"verify-noche: no puedo leer {d} ({e.strerror}): los detalles son de root", file=sys.stderr)
            return 1
    dia = dia or max((x[0] for x in vistos), default=None)
    suyos = [p for x, p in vistos if x == dia]
    if not suyos:
        print(f"verify-noche: no hay detalle de {check}" + (f" en la noche del {dia}" if dia else "") + ": o salio VERDE, o no "
              f"corrio, o es de hace mas de {DETALLE_NOCHES} noches (o no eres root: los ficheros son suyos)", file=sys.stderr)
        return 1
    for p in suyos:
        sys.stdout.write(p.read_text(encoding="utf-8", errors="replace"))
    return 0


def ajeno(ruta: str) -> str | None:
    """El primer componente de la ruta canonica que otro usuario puede cambiar; None si la cadena es segura (de root o de
    quien ejecuta, sin escritura de grupo ni de otros salvo un directorio con bit pegajoso): harness/bin/_entorno."""
    yo, p = os.getuid(), os.path.realpath(ruta)
    while True:
        try:
            s = os.lstat(p)
        except OSError:
            return f"{p} (no se puede leer)"
        if s.st_uid not in (0, yo):
            return f"{p} (dueno uid {s.st_uid})"
        if s.st_mode & 0o022 and not (stat.S_ISDIR(s.st_mode) and s.st_mode & stat.S_ISVTX):
            return f"{p} (modo {stat.S_IMODE(s.st_mode):o})"
        if p == "/":
            return None
        p = os.path.dirname(p)


def arbol_congelado(raiz: pathlib.Path, srv: pathlib.Path) -> str | None:
    """None si lo que verify va a correr es la copia congelada de root; si no, el motivo."""
    repo, h = srv / "repo", srv / "harness"
    try:
        a, b = os.stat(repo), os.stat(raiz)
    except OSError as e:
        return f"no puedo mirar {repo} ni {raiz} ({type(e).__name__})"
    if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
        return f"{repo} no es la copia congelada {raiz}: falta el montaje de coinalyze-verify-noche.service"
    if not os.statvfs(repo).f_flag & os.ST_RDONLY:
        return f"{repo} no esta montado de solo lectura"
    for sub in ("bin", "checks"):
        if os.path.realpath(h / sub) != str(repo / "harness" / sub):
            return f"{h / sub} lleva a {os.path.realpath(h / sub)}, no a {repo / 'harness' / sub}"
    py = repo / ".venv/bin/python"
    if not py.is_file():
        return f"la copia no trae {py} (lo construye deploy/143/instala.sh)"
    for p in (raiz, srv, h, h / "env", py):
        x = ajeno(str(p)) if os.path.lexists(p) else None
        if x:
            return f"{p}: lo puede cambiar otro usuario por {x}"
    return None


def ocupado(patrones: list[str]) -> list[str]:
    """Los patrones que aparecen en la linea de orden de algun otro proceso (/proc/<pid>/cmdline)."""
    vistos, yo = set(), os.getpid()
    for d in os.listdir("/proc"):
        if not d.isdigit() or int(d) == yo:
            continue
        try:
            linea = pathlib.Path(f"/proc/{d}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        vistos.update(p for p in patrones if p in linea)
    return sorted(vistos)


def _ayer(dirs: tuple[pathlib.Path, ...], fecha: datetime) -> str:
    dia = f"{fecha - timedelta(days=1):%Y-%m-%d}"
    rc = None
    for noche in dirs:
        try:
            suyas = sorted(n for n in os.listdir(noche) if (m := NOMBRE.match(n)) and m.group(1) == dia)
            rc = lee_tabla((noche / suyas[-1]).read_text(encoding="utf-8", errors="replace"))["cab"]["rc"] if suyas else rc
        except (OSError, KeyError):
            continue
    return f"ok rc={rc}" if rc is not None else "FALTA"


def _enlaza(vista: pathlib.Path, srv: pathlib.Path) -> None:
    """Un enlace en el tmpfs del servicio por cada nombre de la VISTA que case con DATOS (y ninguno mas), con la hora del
    original (K82 elige el espejo con ls -t)."""
    if not vista.is_dir():
        return
    for n in sorted(os.listdir(vista)):
        if not any(fnmatch.fnmatchcase(n, d) for d in DATOS) or os.path.lexists(srv / n):
            continue
        try:
            os.symlink(vista / n, srv / n)
            s = os.stat(vista / n)
            os.utime(srv / n, ns=(s.st_atime_ns, s.st_mtime_ns), follow_symlinks=False)
        except OSError as e:
            print(f"verify-noche: no enlace {srv / n} ({type(e).__name__})", flush=True)


def _cwd_vacio(cwd: pathlib.Path) -> str | None:
    """None si cwd es un directorio vacio de root (nadie mas escribe en su cadena); si no, el motivo."""
    try:
        if os.listdir(cwd):
            return f"el cwd {cwd} no esta vacio: con python3 -c, lo que haya ahi se importa"
    except OSError as e:
        return f"no hay cwd vacio {cwd} ({type(e).__name__}; lo crea RuntimeDirectory= de la unidad)"
    x = ajeno(str(cwd))
    return f"el cwd {cwd}: lo puede cambiar otro usuario por {x}" if x else None


def _noche_segura(noche: pathlib.Path) -> str | None:
    """harness/estado/noche, o estado/ si noche aun no existe: de root y sin escritura ajena en su cadena."""
    p = noche if os.path.lexists(noche) else noche.parent
    if os.path.islink(p):
        return f"{p} es un enlace"
    x = ajeno(str(p))
    return f"{p}: lo puede cambiar otro usuario por {x}" if x else None


def _abre_dir(d: pathlib.Path, padres: bool) -> None:
    d.mkdir(mode=0o755, parents=padres, exist_ok=True)
    if d.is_symlink() or not d.is_dir():
        raise NotADirectoryError(str(d))
    x = ajeno(str(d))
    if x:
        raise PermissionError(f"{d}: lo puede cambiar otro usuario por {x}")


def _escribe(parcial: pathlib.Path, texto: str | bytes, modo: int = 0o644) -> None:
    """Crea parcial (O_EXCL|O_NOFOLLOW: ni pisa ni sigue un enlace), y escribe y pone el modo SOLO por el descriptor: si
    alguien cambia el nombre por un enlace a medias, lo que se toca sigue siendo el fichero que se creo."""
    fd = os.open(parcial, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, modo)
    with open(fd, "wb") as f:
        os.fchmod(fd, modo)
        f.write(texto.encode() if isinstance(texto, str) else texto)


def _corre(verify: pathlib.Path, cwd: pathlib.Path, out: pathlib.Path, err: pathlib.Path, tope: float,
           crudo: pathlib.Path | None = None) -> int:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    with open(os.open(out, flags, 0o644), "wb") as fo, open(os.open(err, flags, 0o644), "wb") as fe:
        p = subprocess.Popen([str(verify)], stdin=subprocess.DEVNULL, stdout=fo, stderr=fe, cwd=cwd,
                             env={**os.environ, "VERIFY_TIEMPOS": "1", "PYTHONSAFEPATH": "1",
                                  "VERIFY_DETALLE": str(crudo or "")}, start_new_session=True)
        try:
            return p.wait(tope)
        except subprocess.TimeoutExpired:
            for sen, espera in ((signal.SIGTERM, 10), (signal.SIGKILL, None)):
                try:
                    os.killpg(p.pid, sen)
                    p.wait(espera)
                    break
                except subprocess.TimeoutExpired:
                    continue
                except ProcessLookupError:
                    break
            p.wait()
            return 124


def _z(t: datetime) -> str:
    return f"{t:%Y-%m-%dT%H:%M:%SZ}"


def main(argv: list[str] | None = None, arbol=arbol_congelado) -> int:
    a = argparse.ArgumentParser(description="verify cada noche, como root, desde la copia congelada de root")
    a.add_argument("--srv", type=pathlib.Path, default=SRV)
    a.add_argument("--vista", type=pathlib.Path, default=VISTA)
    a.add_argument("--cwd", type=pathlib.Path, default=CWD)
    a.add_argument("--constancia", type=pathlib.Path, default=CONSTANCIA)
    a.add_argument("--lock", type=pathlib.Path, default=LOCK)
    a.add_argument("--tope", type=float, default=TOPE)
    a.add_argument("--espera-max", type=float, default=ESPERA_MAX)
    a.add_argument("--paso", type=float, default=PASO)
    a.add_argument("--ocupa", action="append", help=f"patron de proceso que hace esperar (por omision: {OCUPA})")
    a.add_argument("--detalle", metavar="CHECK", help="no corre nada: escribe lo que dijo ese check (K113) y acaba")
    a.add_argument("--noche", metavar="AAAA-MM-DD", type=lambda s: f"{datetime.strptime(s, '%Y-%m-%d'):%Y-%m-%d}",
                   help="con --detalle, que noche; sin ella, la ultima que tenga algo de ese check")
    o = a.parse_args(argv)
    if o.noche and not o.detalle:  # sin esto empezaria una pasada entera, de una hora
        a.error("--noche dice de que noche es el detalle y pide --detalle CHECK; una pasada se corre sin ninguno de los dos")
    if o.detalle:
        return muestra(o.detalle, o.noche, (o.srv / "harness/estado/noche/detalle",))
    os.umask(0o022)
    try:
        _abre_dir(o.lock.parent, False)
        cerrojo = open(o.lock, "a")  # noqa: SIM115 (vive lo que viva la corrida)
        fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"verify-noche: ya corre otra (cerrojo {o.lock} tomado): no corro", flush=True)
        return 0
    except OSError as e:
        print(f"verify-noche: no puedo tomar el cerrojo {o.lock} ({type(e).__name__}: {e}): no corro", flush=True)
        return 1
    t0 = time.monotonic()
    ocup = ocupado(o.ocupa or list(OCUPA))
    while ocup and time.monotonic() - t0 < o.espera_max:
        print(f"verify-noche: espero, ocupado por {','.join(ocup)}", flush=True)
        time.sleep(max(0.0, min(o.paso, o.espera_max - (time.monotonic() - t0))))
        ocup = ocupado(o.ocupa or list(OCUPA))
    espera = int(time.monotonic() - t0)
    if ocup:
        print(f"verify-noche: tras {espera} s sigue ocupado por {','.join(ocup)}: corro igual y lo apunto", flush=True)
    noche = o.srv / "harness/estado/noche"
    motivo = arbol(RAIZ, o.srv) or _cwd_vacio(o.cwd) or _noche_segura(noche)
    if motivo:  # la constancia, a un sitio de root: NUNCA a un harness que pueda ser de otro
        noche = o.constancia
    inicio = datetime.now(UTC).replace(microsecond=0)
    crudo, detalles = None, []
    try:
        _abre_dir(noche, motivo is not None)
        base = noche / f"verify-{inicio:%Y-%m-%d}"
        for suf in ("", f"-{inicio:%H%M}", f"-{inicio:%H%M%S}"):
            if not any(os.path.lexists(f"{base}{suf}{x}") for x in (".tsv", ".out.parcial", ".err.parcial")):
                base = pathlib.Path(f"{base}{suf}")
                break
        else:
            raise FileExistsError(f"{base}.tsv")
        ayer = _ayer((o.constancia,) if motivo else (noche, o.constancia), inicio)  # ni leer un harness ajeno
        cab = {"fecha": f"{inicio:%Y-%m-%d}", "inicio": _z(inicio), "espera_s": espera,
               "ocupado": ",".join(ocup) or "no", "head": "?", "head_fecha": "?"}
        carga = os.getloadavg()[0]
        out, err = pathlib.Path(f"{base}.out.parcial"), pathlib.Path(f"{base}.err.parcial")
        if motivo:
            print(f"verify-noche: NO corro: {motivo}", flush=True)
            rc, salida, tiempos, notas = "ARBOL", b"", b"", [f"motivo: {motivo}"]
        else:
            _enlaza(o.vista, o.srv)
            h = subprocess.run(["git", "-C", str(o.srv / "repo"), "show", "-s", "--format=%H %ct", "HEAD"],
                               capture_output=True, text=True, check=False, timeout=60, cwd=o.cwd)
            if re.fullmatch(r"[0-9a-f]{40} \d+\n?", h.stdout):
                cab["head"], ct = h.stdout.split()
                cab["head_fecha"] = _z(datetime.fromtimestamp(int(ct), UTC))
            notas = []
            try:  # 700, y en la memoria de /run: lo que hay dentro aun no ha pasado por el filtro
                crudo = pathlib.Path(tempfile.mkdtemp(prefix="detalle-", dir=o.lock.parent))
            except OSError as e:
                notas.append(f"detalle: no se guardo ninguno, no hay donde recogerlo ({type(e).__name__}: {e.strerror or e})")
            rc = _corre(o.srv / "harness/bin/verify", o.cwd, out, err, o.tope, crudo)
            salida, tiempos = out.read_bytes(), err.read_bytes()
        fin = datetime.now(UTC).replace(microsecond=0)
        cab.update(fin=_z(fin), duracion_s=int((fin - inicio).total_seconds()), rc=rc,
                   carga1=f"{carga:.2f}/{os.getloadavg()[0]:.2f}")
        if crudo is not None:
            detalles, dichas = _guarda_detalles(crudo, noche / "detalle", base.name, inicio)
            notas += dichas
        if rc == 124:
            notas.insert(0, f"tope de {int(o.tope)} s: verify se mato a medias")
        texto = tabla(cab, ayer, salida, tiempos, notas)
        destino = pathlib.Path(f"{base}.tsv")
        parcial = pathlib.Path(f"{base}.tsv.parcial")
        try:
            _escribe(parcial, texto)
        except OSError as e:
            if not detalles or e.errno not in (errno.ENOSPC, errno.EDQUOT):
                raise
            for p in (parcial, *detalles):  # la tabla va antes: es lo que leen el vigia y la puerta
                p.unlink(missing_ok=True)
            notas.append("detalle: borrado el de esta noche, el disco lleno no dejaba escribir la tabla")
            texto = tabla(cab, ayer, salida, tiempos, notas)
            _escribe(parcial, texto)
        if os.path.lexists(destino):
            raise FileExistsError(str(destino))
        os.replace(parcial, destino)
        for p in (out, err):
            p.unlink(missing_ok=True)
    except OSError as e:
        print(f"verify-noche: no escribi la tabla en {noche} ({type(e).__name__}: {e})", flush=True)
        return 1
    finally:
        if crudo is not None:
            shutil.rmtree(crudo, ignore_errors=True)
    r = lee_tabla(texto)["resumen"]
    print(f"verify-noche: {destino} rc={rc} resumen {r[0]} VERDE {r[1]} ROJO {r[2]} NOMED", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""DSYNC: el corte de luz, en un modelo. Un despliegue corre ENTERO sobre el banco de test_deploy_transicion y se graba el disco antes
de cada orden de bash que da el envoltorio (trampa DEBUG) y en cada sync. Con eso se sabe, en cada instante, que estaba sincronizado; y
de cada instante sale el disco que podria encontrarse la maquina al volver:

  * lo que no se ha sincronizado de un fichero vuelve vacio, cortado, como estaba en su ultimo sync, o entero;
  * cada carpeta vuelve a un momento cualquiera desde su ultimo sync: los renombrados, altas y borrados de despues se pierden. Los de
    una misma carpeta, en su orden; entre carpetas no hay orden ninguno (el modelo es peor que ext4, que ademas los ordena entre si);
  * los ficheros del release sin sincronizar vuelven vacios, todos o parte.

La maquina arranca despues: systemd levanta lo habilitado cuya unidad no este vacia, desde donde apunte current. Y se da UNA orden.
"""

from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import threading
from pathlib import Path

from test_deploy_reinicio import PARTOF, SERVICIOS
from test_deploy_transicion import (
    HUMO,
    MANIF,
    NOMBRES,
    PUESTO,
    A,
    B,
    C,
    _con_b,
    _despliega,
    _instaladas,
    _orden,
    _sin_lista,
)
from test_deploy_wrapper import _x

DEL_ESTADO = re.compile(r"^(deployment\.json|ultimo-despliegue\.json|transicion-en-curso|unidades-)")
WANTS = "units/multi-user.target.wants"
MODOS = ("nada", "todo", "suelto", "orden")
CREDENCIAL = "github_pat_de_mentira"

GRABA = r"""
if [[ $0 == */deploy-coinalyze ]]; then
  exec 60<>"$SB/foto.pide" 61<>"$SB/foto.da"
  _foto(){ printf 'f\n' >&60; read -r -u 61 _foto_da; }
  set -T
  trap _foto DEBUG
fi
"""
SYNC = r"""#!/bin/bash
[ "$1" != -- ] || shift
for f; do [ -e "$f" ] && [ ! -c "$f" ] || { echo "sync: $f" >&2; exit 1; }; done
[ -p "$SB/foto.pide" ] || exit 0
printf '%s\n' "$@" > "$SB/sync.$$"
printf 's %s\n' "$SB/sync.$$" > "$SB/foto.pide"
read -r _ < "$SB/foto.da"
"""
# El smoke ve lo que veria el de verdad de un release con el codigo vacio: que no arranca.
HUMO_LUZ = HUMO.replace("for u in $REQ", '[ -s "$SB/opt/current/app/api.py" ] || { echo "api.py vacio"; exit 86; }\nfor u in $REQ', 1)
assert HUMO_LUZ != HUMO


def banco(raiz: Path) -> dict:
    """A -> B confirmado, con lo que hace falta para que la maquina pueda arrancar otra vez."""
    b = _con_b(raiz, HUMO_LUZ)
    sb = b["sb"]
    (b["app"] / "releases" / A / "scripts/smoke_test.sh").write_text(HUMO_LUZ, encoding="utf-8")
    _sin_lista(b, A, B)  # el molde lo hizo el envoltorio, y arriba se le ha cambiado el smoke
    (sb / WANTS).mkdir()
    for u in (*SERVICIOS, *PARTOF):
        (sb / WANTS / f"{u}.service").symlink_to(f"../{u}.service")
    doble = sb / "bin/doble-systemctl"
    texto = doble.read_text(encoding="utf-8")
    for viejo, nuevo in (
        ('case "$cmd" in enable) ', """_w="$SB/units/multi-user.target.wants/${1:-x}"; case "$_w" in *.service|*.timer) ;; *) _w=$_w.service ;; esac
case "$cmd" in enable) /bin/ln -sfn "../${_w##*/}" "$_w" ;; disable) /bin/rm -f "$_w" ;; esac
case "$cmd" in enable) """),
    ):
        assert texto.count(viejo) == 1, (texto.count(viejo), viejo)
        texto = texto.replace(viejo, nuevo)
    _x(doble, texto)
    _x(sb / "bin/sync", SYNC)
    (sb / "github-lectura").write_text(CREDENCIAL + "\n", encoding="utf-8")
    (sb / "github-lectura").chmod(0o600)
    return b


class Grabadora:
    """Atiende a la trampa y a los sync. fotos[i] = (carpetas, ultimo sync de cada carpeta, lo sincronizado de cada fichero, del release)."""

    def __init__(self, b: dict):
        self.b, self.sb = b, b["sb"]
        self.vivos: dict[int, int] = {}
        self.gen = 0
        self.ultimo: dict[int, bytes] = {}
        self.operaciones = 0
        self.fotos: list[tuple] = []
        carpetas = self._mira()
        ficheros = {n[1]: n[2] for c in carpetas.values() for n in c.values() if n[0] == "f"}
        self.release: frozenset[str] = frozenset()
        self.fotos.append((carpetas, dict.fromkeys(carpetas, 0), ficheros, self.release, 0))

    def _nodo(self, p: Path, vistos: set[int]):
        try:
            st = p.lstat()
            if p.is_symlink():
                return ("l", 0, os.readlink(p))
            if p.is_dir():
                return ("d", 0, None)
            dato = p.read_bytes()
        except (FileNotFoundError, PermissionError):
            return None
        vistos.add(st.st_ino)
        if st.st_ino not in self.vivos:
            self.gen += 1
            self.vivos[st.st_ino] = self.gen
        g = self.vivos[st.st_ino]
        self.ultimo[g] = dato
        return ("f", g, dato)

    def _mira(self) -> dict[str, dict]:
        vistos: set[int] = set()
        sitios = {".": [p for p in self.sb.iterdir() if DEL_ESTADO.match(p.name)],
                  "opt": [p for p in self.b["app"].iterdir() if p.name != "releases"],
                  "opt/releases": [p for p in (self.b["app"] / "releases").iterdir() if not (p.name.startswith(".stage") and p.is_dir())]}
        for d in (self.sb / "units", *(p for p in (self.sb / "units").iterdir() if p.is_dir())):
            sitios[str(d.relative_to(self.sb))] = list(d.iterdir())
        foto = {d: {p.name: n for p in ps if (n := self._nodo(p, vistos))} for d, ps in sitios.items()}
        self.vivos = {i: g for i, g in self.vivos.items() if i in vistos}
        return foto

    def foto(self) -> None:
        carpetas = self._mira()
        antes, dirs, ficheros, rel, _ = self.fotos[-1]
        if carpetas != antes:
            i = len(self.fotos)
            self.fotos.append((carpetas, {d: dirs.get(d, i) for d in carpetas}, ficheros, rel, i))

    def sincroniza(self, rutas: list[str]) -> None:
        self.foto()
        carpetas, dirs, ficheros, rel, _ = self.fotos[-1]
        i = len(self.fotos)
        dirs, ficheros, nuevos = dict(dirs), dict(ficheros), set()
        for r in rutas:
            p = Path(os.path.normpath(r))
            d = str(p.relative_to(self.sb)) if p.is_relative_to(self.sb) else ""
            if d in carpetas:
                dirs[d] = i
            padre, _, nombre = d.rpartition("/")
            nodo = carpetas.get(padre or ".", {}).get(nombre)
            if nodo and nodo[0] == "f":
                ficheros[nodo[1]] = nodo[2]
            elif d.startswith("opt/releases/"):
                nuevos.add(d)
        self.fotos.append((carpetas, dirs, ficheros, rel | nuevos, i))

    def __enter__(self):
        for n in ("foto.pide", "foto.da"):
            os.mkfifo(self.sb / n)
        self.pide = os.open(self.sb / "foto.pide", os.O_RDWR)
        self.da = os.open(self.sb / "foto.da", os.O_RDWR)
        (self.sb / "graba.sh").write_text(GRABA, encoding="utf-8")
        self.b["env"]["BASH_ENV"] = str(self.sb / "graba.sh")
        self.hilo = threading.Thread(target=self._atiende, daemon=True)
        self.hilo.start()
        return self

    def _atiende(self) -> None:
        resto = b""
        while True:
            resto += os.read(self.pide, 65536)
            *lineas, resto = resto.split(b"\n")
            for li in lineas:
                if li == b"fin":
                    return
                if li == b"f":
                    self.operaciones += 1
                    self.foto()
                else:
                    f = Path(li[2:].decode())
                    self.sincroniza(f.read_text(encoding="utf-8").splitlines())
                    f.unlink()
                os.write(self.da, b"\n")

    def __exit__(self, *a):
        os.write(self.pide, b"fin\n")
        self.hilo.join(30)
        del self.b["env"]["BASH_ENV"]
        for fd in (self.pide, self.da):
            os.close(fd)
        for n in ("foto.pide", "foto.da"):
            (self.sb / n).unlink()
        self.foto()


def _contenido(g: Grabadora, foto: tuple, nodo: tuple, modo: str, azar: random.Random) -> bytes:
    sincronizado = foto[2].get(nodo[1])
    vivo = next((n[2] for c in foto[0].values() for n in c.values() if n[:2] == ("f", nodo[1])), nodo[2])
    if sincronizado == vivo:
        return vivo
    if modo == "nada":
        return b"" if sincronizado is None else sincronizado
    posibles = [b"", vivo[: azar.randrange(1, len(vivo))] if len(vivo) > 1 else b"", vivo]
    return azar.choice(posibles if sincronizado is None else [*posibles, sincronizado])


def corta(g: Grabadora, i: int, final: Path, modo: str, azar: random.Random, *, codigo: bool = True) -> None:
    """Deja en el banco el disco de despues de un corte en el instante i, y arranca la maquina."""
    b, sb, foto = g.b, g.sb, g.fotos[i]
    shutil.rmtree(sb)
    shutil.copytree(final, sb, symlinks=True)
    for d in [p for p in (sb / "units").iterdir() if p.is_dir()]:
        shutil.rmtree(d)
    for p in [*(p for p in sb.iterdir() if DEL_ESTADO.match(p.name)), *(sb / "units").iterdir(),
              *(p for p in (sb / "opt").iterdir() if p.name != "releases"), *(sb / "opt/releases").glob(".*")]:
        p.unlink() if not p.is_dir() or p.is_symlink() else shutil.rmtree(p)
    comun = azar.randint(max(foto[1].values()), i)
    momento = {d: {"nada": s, "todo": i, "suelto": azar.randint(s, i), "orden": max(s, comun)}[modo] for d, s in foto[1].items()}
    for d in sorted(momento):
        nodos = g.fotos[momento[d]][0].get(d, {})
        padre = str(Path(d).parent)
        if d.startswith("units/") and Path(d).name not in g.fotos[momento[padre]][0][padre]:
            continue
        (sb / d).mkdir(exist_ok=True)
        for nombre, nodo in nodos.items():
            if nodo[0] == "l":
                (sb / d / nombre).symlink_to(nodo[2])
            elif nodo[0] == "f":
                (sb / d / nombre).write_bytes(_contenido(g, foto, nodo, modo, azar))
    # Los release del final son los de siempre; el que entraba, con lo que le falte por sincronizar.
    nuevo = sb / "opt/releases" / C
    if codigo and nuevo.is_dir() and i:
        for p in sorted(nuevo.rglob("*")):
            if p.is_file() and not p.is_symlink() and str(p.relative_to(sb)) not in foto[3] and (modo == "nada" or azar.random() < 0.5):
                p.write_bytes(b"")
    shutil.rmtree(sb / "run", ignore_errors=True)
    (sb / "lock").unlink(missing_ok=True)
    arranca(b)


def arranca(b: dict) -> None:
    sb = b["sb"]
    shutil.rmtree(sb / "proc")
    donde = Path(os.path.realpath(sb / "opt/current"))
    n = 5000
    for f in (sb / "units").iterdir():
        if f.is_dir() or not re.search(r"\.(service|timer)$", f.name):
            continue
        u = f.name.removesuffix(".service")
        habilitada = (sb / WANTS / f.name).is_symlink()
        (sb / f"deshabilitada-{u}").unlink(missing_ok=True)
        if not habilitada:
            (sb / f"deshabilitada-{u}").touch()
        (sb / f"parado-{u}").unlink(missing_ok=True)
        if habilitada and f.stat().st_size and (donde / "app/api.py").is_file() and (donde / "app/api.py").stat().st_size:
            n += 1
            (sb / "proc" / str(n)).mkdir(parents=True)
            (sb / "proc" / str(n) / "cwd").symlink_to(donde)
            (sb / f"pid-{u}").write_text(f"{n}\n", encoding="utf-8")
        else:
            (sb / f"parado-{u}").touch()
            (sb / f"pid-{u}").write_text("0\n", encoding="utf-8")
    (sb / "proc").mkdir(exist_ok=True)


def arbol(d: Path) -> dict[str, bytes]:
    return {str(p.relative_to(d)): p.read_bytes() for p in d.rglob("*") if p.is_file() and not p.is_symlink()}


def males(b: dict, arboles: dict[str, dict]) -> list[str]:
    """Que le falta a «un release entero y activo»; vacio si nada."""
    sb, dice = b["sb"], []
    r = Path(os.path.realpath(sb / "opt/current")).name
    if r not in arboles:
        return [f"current en {r}"]
    ahora, bueno = arbol(sb / "opt/releases" / r), dict(arboles[r])
    if r == C and ahora.get("sql/schema.sql"):  # el camino completo lleva otro esquema que el parcial: vale cualquiera de los dos
        bueno["sql/schema.sql"] = ahora["sql/schema.sql"]
    if ahora != bueno:
        dice.append("release con ficheros vacios")
    if _instaladas(b) != PUESTO[r]:
        dice.append("unidades de otro o vacias: " + ", ".join(sorted(
            d for d in NOMBRES if _instaladas(b).get(d) != PUESTO[r].get(d))))
    try:
        doc = json.loads((sb / "deployment.json").read_text(encoding="utf-8"))
        if doc["commit"] != r:
            dice.append("deployment.json dice otro")
        elif doc["previous_commit"] in PUESTO:
            prev = PUESTO[doc["previous_commit"]]
            if _instaladas(b, ".prev") != {d: t for d, t in prev.items() if PUESTO[r].get(d) != t}:
                dice.append("los .prev no son los del anterior")
    except (OSError, ValueError, KeyError):
        dice.append("deployment.json no se lee")
    de = {r}
    try:
        fin = json.loads((sb / "ultimo-despliegue.json").read_text(encoding="utf-8"))
        if fin["resultado"] == "en-curso":
            dice.append("desenlace en-curso")
        if (fin["resultado"], fin["camino"], fin["candidato"]) == ("ok", "parcial", r):
            de.add(fin["anterior"])  # un despliegue parcial bueno deja en el de antes a las que no cambian
    except (OSError, ValueError, KeyError):
        dice.append("ultimo-despliegue.json no se lee")
    dice += [f"queda {n}" for n in ("transicion-en-curso.txt", "unidades-en-curso.txt") if (sb / n).exists()]
    for u in (*SERVICIOS, *PARTOF):
        pid = (sb / f"pid-{u}").read_text(encoding="utf-8").strip()
        if pid == "0":
            dice.append(f"{u} parada")
        elif Path(os.readlink(sb / "proc" / pid / "cwd")).name not in de:
            dice.append(f"{u} corre de otro release")
    return dice


ESCENAS = {
    "parcial": lambda b: _despliega(b, C),
    "completo": lambda b: _despliega(b, C, completo=True),
    "falla-parcial": lambda b: _despliega(b, C, VENENO=C),
    "falla-completo": lambda b: _despliega(b, C, completo=True, VENENO=C),
    # DSYNC-T: con el release entregado desde 143 y el repositorio privado. DSYNC-U: lo comprueba 140, con su credencial.
    "entrega-parcial": lambda b: _despliega(b, C, entrega=True, GH_PRIVADO=CREDENCIAL),
    "entrega-completo": lambda b: _despliega(b, C, completo=True, entrega=True, GH_PRIVADO=CREDENCIAL),
    "rollback": lambda b: _orden(b, "rollback"),
    "rollback-falla": lambda b: _orden(b, "rollback", VENENO=A),
    # Otro corte mientras se arregla el primero: el que se graba es el rollback que cierra una orden muerta a mitad.
    "arreglo": lambda b: _orden(b, "rollback"),
}
SALE = {"falla-parcial": 10, "falla-completo": 10, "rollback-falla": 13}


def siguiente(b: dict, escena: str, azar: random.Random) -> tuple[str, list[subprocess.CompletedProcess]]:
    """Una orden cualquiera; y si se niega diciendo que lo repara, eso. Nada mas."""
    env = {"VENENO": C} if escena.startswith("falla") else {}
    entrega = {"entrega": True, "GH_PRIVADO": CREDENCIAL} if escena.startswith("entrega") else {}
    orden = azar.choice(("rollback", "deploy"))
    r = [_orden(b, "rollback", **env) if orden == "rollback" else _despliega(b, C, completo="completo" in escena, **entrega, **env)]
    m = re.search(r"lo repara esta orden: (\S+ rollback)", r[0].stderr)
    if r[0].returncode == 11 and m:
        assert m.group(1).split()[0] == str(b["wrapper"])
        r.append(_orden(b, "rollback", **env))
    # El de antes de DSYNC daba la linea que rehace el fichero, y habia que repetir despues lo que se pidio: tambien se le concede.
    linea = [x.split(" ", 1)[1] for x in r[0].stderr.splitlines() if " printf 'candidato " in x]
    if r[0].returncode == 11 and linea:
        subprocess.run(["bash", "-c", linea[0]], check=True)
        r.append(_orden(b, "rollback", **env) if orden == "rollback" else _despliega(b, C, completo="completo" in escena, **env))
    return orden, r


def ensaya(raiz: Path, escena: str, *, parte: int = 0, partes: int = 1, por_punto: int = 1, semilla: int = 20261223, codigo: bool = True):
    """Graba la escena y la corta en cada instante distinto. Da (instantes, operaciones, [(instante, modo, orden, males, salida)])."""
    b = banco(raiz / "sb")
    sb = b["sb"]
    if escena == "arreglo":
        assert _despliega(b, C, completo=True, inyecta="despues casa systemctl daemon-reload").returncode == -9
        (sb / "inyecta").unlink()
    with Grabadora(b) as g:
        r = ESCENAS[escena](b)
    assert r.returncode == SALE.get(escena, 0), r.stderr[-3000:]
    final = raiz / "final"
    shutil.copytree(sb, final, symlinks=True)
    # Los arboles buenos: A y B, los del principio; C, el que se construyo.
    arboles = {s: arbol(final / "opt/releases" / s) for s in (A, B, C) if (final / "opt/releases" / s).is_dir()}
    if C not in arboles:  # no se construyo en la grabacion, pero la siguiente orden puede ponerlo
        otro = banco(raiz / "otro")
        assert _despliega(otro, C).returncode == 0
        arboles[C] = arbol(otro["app"] / "releases" / C)
        shutil.rmtree(raiz / "otro")
    cortes = []
    for i in range(len(g.fotos))[parte::partes]:
        for k in range(por_punto):
            azar = random.Random(f"{semilla} {escena} {i} {k}")
            modo = MODOS[(i // partes + k) % len(MODOS)]
            corta(g, i, final, modo, azar, codigo=codigo)
            orden, rs = siguiente(b, escena, azar)
            cortes.append((i, modo, orden, males(b, arboles), rs))
    return len(g.fotos), g.operaciones, cortes


__all__ = ["ESCENAS", "MANIF", "MODOS", "banco", "corta", "ensaya", "males"]

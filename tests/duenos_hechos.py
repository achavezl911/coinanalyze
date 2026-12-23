"""QUIEN ESCRIBE Y QUIEN LEE CADA TABLA, en hechos de primera mano: un cambio a proposito es UNA linea declarada.

La foto (tests/fixtures/duenos_hechos.json) guarda tres hechos y nada mas:
  funciones   cada funcion de app/ -> las tablas que escribe ella misma ([] si ninguna). «Ella misma» es el k=0 de
              harness/bin/arquitectura: su SQL y el que app/datos/<tabla>.py lanza con el conn que ella le pasa;
  rutas       cada ruta -> las tablas que lee;
  llamadas    [F, G]: F llama a G, y G escribe una tabla o lleva a quien la escribe. Sin ella la tabla deja de escribirse
              aunque el SQL siga en su sitio. Solo se pide la que se PIERDE, y si F y G siguen: la nueva no se declara.
La cota por tabla y las rutas de cada funcion NO se guardan: `cota` las deriva de esos hechos y de quien llama a quien.
A la escritora que se pasa sin llamarla (un callback) la mira `sin_quien_la_nombre`.

Lo que cambia respecto de la foto se declara en tests/duenos_declarados.txt, un hecho por linea:
  ruta R lee T            ruta R ya no lee T            ruta R retirada
  funcion F escribe T     funcion F ya no escribe T     funcion F retirada     funcion F pasa a G
  funcion F ya no llama a G
- Una linea que no casa con nada (lo que dice no ha cambiado) es ROJA, igual que un hecho sin declarar.
- El orden da igual y una linea repetida cuenta una vez: dos ramas se juntan quedandose con las lineas de las dos.
- Las funciones de dentro de F van con F: si F pasa a G, F.x pasa a G.x. Tras una mudanza valen el nombre viejo y el nuevo.

    python tests/duenos_hechos.py              # lo que falta por declarar y lo que sobra; rc 1 si hay algo
    python tests/duenos_hechos.py --asienta    # EL OPERADOR, tras cada merge: la foto pasa a ser la del arbol, las lineas
                                               # declaradas se vacian y las dos cosas van en un commit. No lo hace si el
                                               # arbol tiene cambios sin guardar o si las pruebas de los duenos no pasan.
                                               # Si muere a medias, la misma orden otra vez lo termina.
"""

from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

RAIZ = Path(__file__).resolve().parents[1]
FOTO = Path("tests/fixtures/duenos_hechos.json")
DECLARADOS = Path("tests/duenos_declarados.txt")
PRUEBAS = ("tests/test_duenos_tabla_2_r1.py", "tests/test_duenos_tabla_2_r2.py")
MARCA = "# ---- lineas declaradas, debajo de esta ----\n"
K = 2  # la cota por tabla sube dos llamadores, como la publica ARQUITECTURA/

# {"funciones": {F: tablas que escribe}, "rutas": {R: tablas que lee}, "llamadas": {F: funciones a las que llama}}
Hechos = dict[str, dict[str, set[str]]]
FORMA = re.compile(r"(?P<de>funcion|ruta) (?P<quien>\S+) (?:(?P<hace>escribe|ya no escribe|ya no llama a|pasa a|lee|ya no lee) (?P<que>\S+)"
                   r"|(?P<retirada>retirada))")
VALE = {"funcion": {"escribe", "ya no escribe", "ya no llama a", "pasa a", "retirada"}, "ruta": {"lee", "ya no lee", "retirada"}}


# ------------------------------------------------------------------------------------------- lo que dice el arbol
@dataclass
class Medida:
    hechos: Hechos  # con todas las llamadas del arbol; la foto guarda solo las `de_escritura`
    sitio: dict[str, str]
    derivada: dict


def generador(ruta: Path | None = None) -> ModuleType:
    carga = importlib.machinery.SourceFileLoader("arquitectura_duenos", str(ruta or RAIZ / "harness/bin/arquitectura"))
    a = importlib.util.module_from_spec(importlib.util.spec_from_loader(carga.name, carga))
    carga.exec_module(a)
    # ni quien consume cada ruta ni sus campos entran en estos hechos, y son la mitad del tiempo
    a.consumidores_de = lambda repo, camino: {}
    a.campos_de_funcion = lambda *_a, **_k: a.Campos()
    return a


def mide(a: ModuleType, arbol: Path) -> Medida:
    vistas = {}
    de_verdad = a.calcula_impacto

    def espia(funcs, *resto):
        vistas.update(funcs)
        return de_verdad(funcs, *resto)

    a.calcula_impacto = espia
    try:
        d = a.construye(arbol, ["app"])
    finally:
        a.calcula_impacto = de_verdad
    escribe = d["impacto"]["escribe"]
    rutas: dict[str, set[str]] = {}
    for r in d["rutas"]:  # el mismo camino con dos metodos es una ruta, como en leida_por
        rutas.setdefault(r["camino"], set()).update(r["tablas_lee"])
    return Medida({"funciones": {f: set(escribe.get(f, ())) for f in vistas}, "rutas": rutas,
                   "llamadas": {f: set(fn.llama) for f, fn in vistas.items()}},
                  {f: f"{fn.fichero}:{fn.linea}" for f, fn in vistas.items()}, d)


def de_escritura(h: Hechos) -> Hechos:
    """Los mismos hechos, y de las llamadas solo las de a quien escribe una tabla o lleva, por las que sea, a quien la escribe."""
    llevan = {f for f, tablas in h["funciones"].items() if tablas}
    while mas := {f for f, suyas in h["llamadas"].items() if f not in llevan and suyas & llevan}:
        llevan |= mas
    return {**h, "llamadas": {f: gs for f, suyas in h["llamadas"].items() if (gs := (suyas & llevan) - {f})}}


def lee_foto(raiz: Path = RAIZ) -> Hechos:
    d = json.loads((raiz / FOTO).read_text(encoding="utf-8"))
    llamadas: dict[str, set[str]] = {}
    for f, g in d["llamadas"]:
        llamadas.setdefault(f, set()).add(g)
    return {**{de: {k: set(v) for k, v in d[de].items()} for de in ("funciones", "rutas")}, "llamadas": llamadas}


def texto_de_foto(h: Hechos) -> str:
    """Una linea por funcion, por ruta y por llamada: el diff de la foto se lee como los hechos que cambian."""
    def bloque(de):
        return ",\n".join(f"  {json.dumps(k)}: {json.dumps(sorted(v))}" for k, v in sorted(h[de].items()))
    llamadas = ",\n".join(f"  {json.dumps([f, g])}" for f, gs in sorted(de_escritura(h)["llamadas"].items()) for g in sorted(gs))
    return (f'{{"funciones": {{\n{bloque("funciones")}\n }},\n "rutas": {{\n{bloque("rutas")}\n }},\n'
            f' "llamadas": [\n{llamadas}\n ]}}\n')


def declaradas(raiz: Path = RAIZ) -> list[str]:
    return lineas_de((raiz / DECLARADOS).read_text(encoding="utf-8"))


def lineas_de(texto: str) -> list[str]:
    sin_nota = (re.sub(r"(^|\s)#.*", "", linea) for linea in texto.splitlines())
    return [" ".join(linea.split()).replace("función ", "funcion ") for linea in sin_nota if linea.strip()]


# ------------------------------------------------------------------------------------------- la foto mas lo declarado
def _nombre(clave: str, mudanzas: dict[str, str]) -> str | None:
    """Como se llama hoy lo que en la foto (o en una mudanza anterior) era `clave`; None si las mudanzas dan vueltas."""
    vistas = set()
    while True:
        partes = clave.split(".")
        movida = next((p for n in range(len(partes), 0, -1) if (p := ".".join(partes[:n])) in mudanzas), None)
        if movida is None:
            return clave
        if movida in vistas:
            return None
        vistas.add(movida)
        clave = mudanzas[movida] + clave[len(movida):]


def _aplica(foto: Hechos, lineas: Iterable[str], arbol: Hechos) -> tuple[Hechos, dict[str, str], dict[str, str]]:
    """(lo que se espera del arbol, nombre de hoy -> nombre en la foto, linea que no casa -> por que)."""
    f_foto, f_arbol = foto["funciones"], arbol["funciones"]
    malas, leidas = {}, []
    for linea in dict.fromkeys(lineas):
        m = FORMA.fullmatch(linea)
        hace = m and (m["hace"] or m["retirada"])
        if not m or hace not in VALE[m["de"]]:
            malas[linea] = "no se entiende: las formas que valen estan en la cabecera del fichero"
        else:
            leidas.append((linea, m["de"], m["quien"], hace, m["que"]))

    # las mudanzas primero: las demas lineas pueden hablar del nombre viejo o del nuevo
    pares = {(x, y): linea for linea, _, x, hace, y in leidas if hace == "pasa a"}
    destinos = {y for _, y in pares}
    retiradas = {x for _, de, x, hace, _ in leidas if de == "funcion" and hace == "retirada"}
    # a donde puede llegar una mudanza: a una que esta, a una que se muda otra vez o a una que se retira con ESE nombre
    llegan = f_arbol.keys() | {x for x, _ in pares} | retiradas
    vivos = [(x, y) for x, y in pares if y in llegan]
    mudanzas = {}
    for (x, y), linea in pares.items():
        if x not in f_foto and x not in destinos:
            malas[linea] = f"{x} no esta en la foto"
        elif x in f_arbol:
            malas[linea] = f"{x} sigue en su sitio"
        elif y in f_foto:
            malas[linea] = f"{y} ya estaba en la foto: si hace ahora ese trabajo, {x} esta retirada"
        elif y not in llegan:
            malas[linea] = f"{y} no esta en el arbol"
        elif sum(x == a for a, _ in vivos) > 1 or sum(y == b for _, b in vivos) > 1:
            malas[linea] = "hay otra linea que dice otra cosa de la misma mudanza"
        else:
            mudanzas[x] = y
    for (x, _), linea in pares.items():
        hoy = _nombre(x, mudanzas)
        if x in mudanzas and (hoy is None or hoy not in f_arbol and hoy not in retiradas):
            malas[linea] = f"{hoy or x} no esta en el arbol"
    mudanzas = {x: y for x, y in mudanzas.items() if pares[x, y] not in malas}

    en_foto = {_nombre(f, mudanzas): f for f in f_foto}
    espera = {"funciones": {hoy: set(f_foto[f]) for hoy, f in en_foto.items()}, "rutas": {r: set(t) for r, t in foto["rutas"].items()},
              "llamadas": {_nombre(f, mudanzas): {_nombre(g, mudanzas) for g in gs} for f, gs in foto["llamadas"].items()}}
    antes = {de: {k: frozenset(v) for k, v in espera[de].items()} for de in espera}
    for linea, de, quien, hace, tabla in leidas:
        if hace == "pasa a":
            continue
        grupo = "rutas" if de == "ruta" else "llamadas" if hace == "ya no llama a" else "funciones"
        x = _nombre(quien, mudanzas) if de == "funcion" else quien
        if grupo == "llamadas":
            tabla = _nombre(tabla, mudanzas)
        eran, son = antes[grupo].get(x), arbol[grupo].get(x)
        if hace == "retirada":
            if eran is None:
                malas[linea] = "no esta en la foto"
            elif son is not None:
                malas[linea] = "sigue en el arbol"
            else:
                for clave in [c for c in espera[grupo] if c == x or de == "funcion" and c.startswith(x + ".")]:
                    if clave not in arbol[grupo]:
                        del espera[grupo][clave]
        elif hace.startswith("ya no"):
            if tabla not in (eran or ()):
                malas[linea] = "la foto no dice que lo hiciera"
            elif tabla in (son or ()):
                malas[linea] = "lo sigue haciendo"
            elif x in espera[grupo]:
                espera[grupo][x].discard(tabla)
                if grupo == "funciones":  # lo que escribe app/datos es de quien la llama: esta linea dice tambien esa llamada
                    espera["llamadas"][x] = {g for g in espera["llamadas"].get(x, ())
                                             if not (g.startswith("app.datos.") and tabla in antes[grupo].get(g, ()))}
        elif tabla in (eran or ()):
            malas[linea] = "la foto ya lo dice"
        elif tabla not in (son or ()):
            malas[linea] = "el arbol no lo hace" if son is not None else f"{x} no esta en el arbol"
        else:
            espera[grupo].setdefault(x, set()).add(tabla)
    return espera, en_foto, malas


def _mudada(x: str, vieja: str, e: dict[str, set[str]], son: dict[str, set[str]], nuevas: set[str]) -> str | None:
    """La nueva que tiene pinta de ser `x` mudada: se llama igual, escribe lo que ella o casi, y no se parece mas a otra de
    las que faltan. None si no hay una sola mejor: entonces se pide como retirada, y el mensaje dice como se declara una mudanza."""
    def lejos(y: str, g: str) -> int:
        return len(e[y] ^ son[g])

    def nombre(clave: str) -> str:
        return clave.rsplit(".", 1)[-1]

    iguales = [y for y in e if y not in son and nombre(y) == nombre(x)]
    mejores: dict[tuple[int, int], list[str]] = {}
    for g in nuevas:
        if (nombre(g) == nombre(x) and (son[g] & e[x] or not son[g] and not e[x]) and lejos(x, g) <= len(son[g])
                and lejos(x, g) == min(lejos(y, g) for y in iguales)):
            comunes = [a == b for a, b in zip(reversed(g.split(".")), reversed(vieja.split(".")), strict=False)]
            mejores.setdefault((lejos(x, g), -([*comunes, False].index(False))), []).append(g)
    mejor = mejores[min(mejores)] if mejores else []
    return mejor[0] if len(mejor) == 1 else None


def _primera_que_falta(foto: Hechos, lineas: list[str], arbol: Hechos, sitio: dict[str, str]) -> tuple[str, str] | None:
    """(que pasa, la linea que lo declara) del primer hecho del arbol que ni la foto ni las lineas explican."""
    espera, en_foto, malas = _aplica(foto, lineas, arbol)
    e, son = espera["funciones"], arbol["funciones"]
    for x in sorted(set(e) - set(son)):
        vieja = en_foto.get(x, x)
        libres = {g for g in set(son) - set(foto["funciones"]) - set(en_foto) if f"funcion {vieja} pasa a {g}" not in malas}
        nueva = _mudada(x, vieja, e, son, libres)
        hacia = [f"escribia {', '.join(sorted(e[x]))}"] * bool(e[x])
        hacia += [f"llamaba a {g}" for g in sorted(espera["llamadas"].get(x, ()))]  # quien escribe por ella, si lo hacia alguien
        que = f"{vieja} ya no esta" + (f" ({'; '.join(hacia)})" if hacia else "")
        if nueva is not None:
            return f"{que}; hay una nueva que se llama igual, en {sitio.get(nueva, '?')}", f"funcion {vieja} pasa a {nueva}"
        return f"{que}; si solo cambia de sitio o de nombre, la linea es «funcion {vieja} pasa a <la nueva>»", f"funcion {vieja} retirada"
    for x in sorted(son):
        donde = f"{x} ({sitio.get(x, '?')})"
        for t in sorted(son[x] - e.get(x, set())):
            return f"{donde} escribe {t} y la foto no lo dice", f"funcion {x} escribe {t}"
        for t in sorted(e.get(x, set()) - son[x]):
            return f"{donde} ya no escribe {t}", f"funcion {x} ya no escribe {t}"
    e, son = espera["rutas"], arbol["rutas"]
    for r in sorted(set(e) | set(son)):
        if r not in son:
            return f"{r} ya no esta", f"ruta {r} retirada"
        for t in sorted(son[r] - e.get(r, set())):
            return f"{r} lee {t} y la foto no lo dice", f"ruta {r} lee {t}"
        for t in sorted(e.get(r, set()) - son[r]):
            return f"{r} ya no lee {t}", f"ruta {r} ya no lee {t}"
    e, son = espera["llamadas"], arbol["llamadas"]
    for x in sorted(e.keys() & son.keys()):
        for g in sorted((e[x] - son[x]) & arbol["funciones"].keys()):
            return (f"{x} ({sitio.get(x, '?')}) ya no llama a {g}, que escribe una tabla o lleva a quien la escribe",
                    f"funcion {x} ya no llama a {g}")
    return None


def juzga(foto: Hechos, lineas: list[str], arbol: Hechos, sitio: dict[str, str] | None = None
          ) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """([(que pasa, la linea que lo declara)], {linea declarada que sobra: por que}). Verde: las dos vacias."""
    faltan: list[tuple[str, str]] = []
    while (f := _primera_que_falta(foto, lineas + [linea for _, linea in faltan], arbol, sitio or {})) is not None:
        assert f not in faltan, f"la linea propuesta no declara nada: {f[1]}"
        faltan.append(f)
    # las que sobran, contando con que se pongan las que faltan: quien hace caso a todo el mensaje acaba en verde
    malas = _aplica(foto, lineas + [linea for _, linea in faltan], arbol)[2]
    return faltan, {linea: por for linea, por in malas.items() if linea in lineas}


def esperado(foto: Hechos, lineas: list[str], arbol: Hechos) -> Hechos:
    return _aplica(foto, lineas, arbol)[0]


def mensaje(faltan: list[tuple[str, str]], sobran: dict[str, str]) -> str:
    m = []
    if faltan:
        m += [f"Hechos sin declarar: {len(faltan)}. Si el cambio es a proposito, anade a {DECLARADOS} la linea de cada uno;"
              " si no lo es, lo que hay que arreglar es el codigo:"]
        m += [x for que, linea in faltan for x in (f"- {que}", f"      {linea}")]
    if sobran:
        m += [f"Lineas de {DECLARADOS} que no declaran nada, y hay que quitar: {len(sobran)}"]
        m += [x for linea, por in sobran.items() for x in (f"- {por}", f"      {linea}")]
    return "\n".join(m)


# ------------------------------------------------------------------------------------------- lo derivado
def cota(hechos: Hechos, llama: dict[str, set[str]]) -> dict[str, dict]:
    """Por funcion, las rutas a las que llega por tabla: a k=0, lo que escribe ella misma; y la cota, lo que escriben ella,
    quien la llama hasta dos saltos y todo lo que esos llaman (el valor de una pura lo guarda otra)."""
    escribe = hechos["funciones"]
    lectoras: dict[str, set[str]] = {}
    for ruta, tablas in hechos["rutas"].items():
        for t in tablas:
            lectoras.setdefault(t, set()).add(ruta)
    llamada_por: dict[str, set[str]] = {f: set() for f in llama}
    for f, suyas in llama.items():
        for g in suyas:
            llamada_por[g].add(f)
    out = {}
    for f in llama:
        arriba = {f}
        for _ in range(K):
            arriba |= {p for a in arriba for p in llamada_por[a]}
        quien: dict[str, set[str]] = {}
        for g in arriba | {h for a in arriba for h in llama[a]}:
            for t in escribe.get(g, ()):
                quien.setdefault(t, set()).add(g)
        suyas = escribe.get(f, set())
        out[f] = {"tablas_k0": sorted(suyas), "por_tabla_k0": sorted({r for t in suyas for r in lectoras.get(t, ())}),
                  "tablas_escritas": {t: sorted(gs) for t, gs in sorted(quien.items())},
                  "por_tabla": sorted({r for t in quien for r in lectoras.get(t, ())})}
    return out


def sin_quien_la_nombre(raiz: Path, m: Medida) -> set[str]:
    """Las funciones que escriben una tabla y que nadie nombra ya en app/, tools/ ni scripts/: su SQL sigue ahi, y el hecho
    «F escribe T» tambien, pero la tabla ha dejado de escribirse. Cuenta nombrarla en su modulo, o en uno que lo importe; un
    metodo, en cualquiera (no se sabe de quien es `x.metodo`). Nombrarse a si misma no cuenta."""
    en: dict[str, set[str]] = {}  # nombre -> ficheros que lo nombran
    importa: dict[str, set[str]] = {}  # fichero -> ultima parte de cada modulo que importa

    def recorre(nodo: ast.AST, fichero: str, dentro: tuple[str, ...]) -> None:
        for n in ast.iter_child_nodes(nodo):
            nombre = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else None
            if nombre is not None and nombre not in dentro:
                en.setdefault(nombre, set()).add(fichero)
            if isinstance(n, ast.Import | ast.ImportFrom):
                nombres = [a.name for a in n.names] + [getattr(n, "module", None) or ""]
                importa.setdefault(fichero, set()).update(x.rsplit(".", 1)[-1] for x in nombres)
            recorre(n, fichero, (*dentro, n.name) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) else dentro)

    for sub in ("app", "tools", "scripts"):
        for p in sorted((raiz / sub).rglob("*.py")):
            recorre(ast.parse(p.read_text(encoding="utf-8")), p.relative_to(raiz).as_posix(), ())
    solas = set()
    for f, tablas in m.hechos["funciones"].items():
        suyo = m.sitio[f].split(":")[0]
        modulo = suyo.removesuffix("/__init__.py").removesuffix(".py").replace("/", ".")
        nombre = f.rsplit(".", 1)[1]
        suelta = f == f"{modulo}.{nombre}"
        if tablas and not any(g == suyo or not suelta or modulo.rsplit(".", 1)[-1] in importa.get(g, ()) for g in en.get(nombre, ())):
            solas.add(f)
    return solas


# ------------------------------------------------------------------------------------------- las dos ordenes
TITULO = "Duenos de tabla: la foto de hechos, al dia, y las lineas declaradas, vacias"
LOS_DOS = (str(FOTO), str(DECLARADOS))


def _git(*args: str, entra: str | None = None, **entorno: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(RAIZ), *args], capture_output=True, text=True, input=entra, env={**os.environ, **entorno})


def _identidad() -> dict[str, str]:
    """La del operador, para lo que git no tenga puesto. Va en el entorno del commit: no toca la configuracion de nadie."""
    faltan = [q for q in ("AUTHOR", "COMMITTER") if _git("-c", "user.useConfigOnly=true", "var", f"GIT_{q}_IDENT").returncode != 0]
    return {f"GIT_{q}_{k}": v for q in faltan for k, v in (("NAME", "operador"), ("EMAIL", "operador@coinalyze.local"))}


def _cabecera(texto: str) -> str:
    """El fichero de lineas declaradas sin ninguna: todo hasta MARCA. Lo de debajo, notas incluidas, es de las lineas."""
    return texto[:texto.index(MARCA)] + MARCA


def _de_una_asienta(estado: str) -> bool:
    return _git("log", "-1", "--format=%s").stdout.strip() == TITULO and {x[3:] for x in estado.splitlines()} <= set(LOS_DOS)


def _a_medias(estado: str) -> bool:
    """Lo que deja una corrida que murio con el commit ya hecho: los dos ficheros siguen siendo, byte a byte, los de antes de el."""
    if not _de_una_asienta(estado):
        return False
    son = {f: {_git("hash-object", f).stdout, _git("rev-parse", f":{f}").stdout} for f in LOS_DOS}
    return all(son[f] <= {_git("rev-parse", f"{c}:{f}").stdout for c in ("HEAD", "HEAD~1")} for f in LOS_DOS)


def _trae(dice: str) -> int:
    """Los dos ficheros del ultimo commit, al disco."""
    c = _git("checkout", "-q", "HEAD", "--", *LOS_DOS)
    if c.returncode != 0:
        print(f"EL COMMIT ESTA HECHO y falta traer los dos ficheros al disco. Quita lo que estorba y repite la orden, que lo termina\n{c.stderr}")
        return 1
    print(f"{dice} en {_git('rev-parse', '--short', 'HEAD').stdout.strip()}")
    return 0


def asienta() -> int:
    """El commit se hace en un indice aparte y los ficheros del arbol se cambian despues: si muere antes, no ha tocado nada; si
    muere entre medias, la corrida siguiente lo ve (`_a_medias`) y lo termina."""
    estado = _git("status", "--porcelain")
    if estado.returncode == 0 and estado.stdout.strip() and _a_medias(estado.stdout):
        return _trae("Terminado lo que quedo a medias: asentado")
    if estado.returncode != 0 or estado.stdout.strip():
        print(f"NO SE ASIENTA: el arbol tiene cambios sin guardar\n{estado.stdout or estado.stderr}")
        if estado.returncode == 0 and _de_una_asienta(estado.stdout):
            print(f"Si son de una --asienta cortada y no tuyos: git checkout HEAD -- {' '.join(LOS_DOS)}")
        return 1
    if a_medias := [x for x in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD") if _git("rev-parse", "-q", "--verify", x).returncode == 0]:
        print(f"NO SE ASIENTA: git tiene algo a medias ({a_medias[0]})")
        return 1
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *PRUEBAS], cwd=RAIZ)
    if p.returncode != 0:
        print(f"NO SE ASIENTA: las pruebas de los duenos no pasan (rc {p.returncode})")
        return 1
    antes = {str(f): (RAIZ / f).read_text(encoding="utf-8") for f in (FOTO, DECLARADOS)}
    lineas = list(dict.fromkeys(declaradas()))
    nuevo = {str(FOTO): texto_de_foto(mide(generador(), RAIZ).hechos), str(DECLARADOS): _cabecera(antes[str(DECLARADOS)])}
    if nuevo == antes:
        print("Nada que asentar: la foto ya es la del arbol y no hay lineas declaradas")
        return 0
    cuerpo = "\n".join(lineas) or "Ninguna linea declarada: solo entra lo nuevo que no se declara."
    with tempfile.TemporaryDirectory() as d:
        aparte = {"GIT_INDEX_FILE": f"{d}/index"}
        c = _git("read-tree", "HEAD", **aparte)
        for f, texto in nuevo.items():
            sha = _git("hash-object", "-w", "--stdin", "--path", f, entra=texto).stdout.strip()
            c = c if c.returncode != 0 else _git("update-index", "--cacheinfo", f"100644,{sha},{f}", **aparte)
        c = c if c.returncode != 0 else _git("commit", "-q", "-m", TITULO, "-m", cuerpo, **aparte, **_identidad())
    if c.returncode != 0:
        print(f"NO SE ASIENTA: git no ha hecho el commit, y el arbol queda como estaba\n{c.stdout}{c.stderr}")
        return 1
    return _trae(f"{len(lineas)} lineas declaradas pasan a la foto: asentado")


def main(args: list[str]) -> int:
    if args == ["--asienta"]:
        return asienta()
    if args:
        print(__doc__)
        return 2
    m = mide(generador(), RAIZ)
    faltan, sobran = juzga(lee_foto(), declaradas(), m.hechos, m.sitio)
    print(mensaje(faltan, sobran) or f"Todo declarado: {len(m.hechos['funciones'])} funciones y {len(m.hechos['rutas'])} rutas")
    return int(bool(faltan or sobran))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

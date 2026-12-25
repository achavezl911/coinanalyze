#!/usr/bin/env python3
"""K122-esquema · las tablas de order-flow de los bancos SALEN de sql/schema.sql, y el juez que mira que no falte ninguna.

Lo usan K109-banco.py y K112-banco.py al cargar (ddl), y K122-los-bancos-siguen-al-esquema.sh (juzga):

    ddl(tablas)              el CREATE TABLE de cada tabla tal cual esta en sql/schema.sql (columnas, tipos, CHECK, clave),
                             sus CREATE INDEX y sus ALTER TABLE .. ADD COLUMN; a las particionadas, una particion DEFAULT
                             (el banco no corre ensure_temporal_partitions). Delante, lo que esas tablas exigen: las que
                             nombra una REFERENCES y las funciones de sus CHECK. Si schema.sql cambia una columna, el
                             banco la sigue; si no define la tabla una vez y solo una, se cae diciendolo.
    lee(funciones)           las tablas de sql/schema.sql que leen esas funciones de app/orderflow_lectura.py: los nombres
                             de tabla en las cadenas (SQL, f-strings, y los `{tabla}` que salen de tuplas) que alcanzan
                             por el grafo de nombres del modulo (funciones y constantes; sin docstrings).
    K122-esquema.py juzga <banco.py>...   por banco: las tablas que leen las funciones de su RUTAS contra las que crea
                             su DDL (`ddl_banco()`, o `DDL` en un banco anterior); y si estan todas, crea ese DDL en una
                             base de usar y tirar (createdb por K122_SOCKET, /var/run/postgresql) y LLAMA a cada ruta sobre
                             las tablas vacias, como la sirve el banco (FIN1-N7): una tabla con su nombre y sin una columna
                             que se lee tumba la ruta. Sale 1 nombrando cada tabla que falta y cada ruta que no contesta,
                             0 si contestan todas, 2 si no pudo medir.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import os
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CREA = re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-z_][a-z0-9_]*)\b(?!\s+PARTITION\s+OF|(?<=\bIF)\s+NOT\s+EXISTS)", re.I)
DOLAR = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")
# ESQUEMA R1 (V-04) envuelve las ordenes en `SELECT esquema_ddl($ddl$<orden>$ddl$[, 'superada_por']);`: la orden
# que casa el regex empieza DENTRO del literal, y lo que le sigue (`$ddl$);`) no es suyo
ENVUELTA = re.compile(r"esquema_ddl\(\s*(\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$)\s*\Z", re.I)


def _orden(sql: str, i: int) -> str:
    """La orden que empieza en i: la sentencia, o si va dentro de esquema_ddl($tag$...$tag$), el literal y su `;`."""
    m = ENVUELTA.search(sql, max(0, i - 200), i)
    if not m:
        return _sentencia(sql, i)
    k = sql.find(m.group(1), i)
    if k < 0:
        raise SystemExit(f"K122-esquema: esquema_ddl({m.group(1)} sin cerrar desde el caracter {i} de sql/schema.sql")
    return _sentencia(sql[i:k].rstrip() + ";", 0)


def _sentencia(sql: str, i: int) -> str:
    """La sentencia que empieza en i, hasta su `;` fuera de parentesis, comillas y comentarios (sin los comentarios)."""
    out, nivel, j = [], 0, i
    while j < len(sql):
        if sql.startswith("--", j):
            k = sql.find("\n", j)
            j = len(sql) if k < 0 else k
            continue
        d = DOLAR.match(sql, j)
        if d:  # $tag$ ... $tag$: literal entero, con sus `;` y parentesis
            k = sql.find(d.group(0), d.end())
            k = len(sql) if k < 0 else k + len(d.group(0))
            out.append(sql[j:k])
            j = k
            continue
        c = sql[j]
        if c == "'":
            k = j + 1
            while True:
                k = sql.find("'", k)
                if k < 0 or not sql.startswith("''", k):
                    break
                k += 2
            k = len(sql) - 1 if k < 0 else k
            out.append(sql[j:k + 1])
            j = k + 1
            continue
        nivel += (c == "(") - (c == ")")
        out.append(c)
        if c == ";" and nivel == 0:
            return "".join(out)
        j += 1
    raise SystemExit(f"K122-esquema: sentencia sin `;` desde el caracter {i} de sql/schema.sql")


def _con_las_que_exigen(tablas: tuple[str, ...], sql: str) -> list[str]:
    """Las tablas pedidas, cada una detras de las que nombra en una REFERENCES (y estas, detras de las suyas)."""
    orden: list[str] = []

    def mete(t: str) -> None:
        if t in orden:
            return
        crea = next((_sentencia(sql, m.start()) for m in CREA.finditer(sql) if m.group(1) == t), "")
        for otra in re.findall(r"\bREFERENCES\s+([a-z_][a-z0-9_]*)", crea, re.I):
            if otra != t:
                mete(otra)
        orden.append(t)

    for t in tablas:
        mete(t)
    return orden


def _funciones(texto: str, sql: str) -> str:
    """Las funciones de schema.sql que llaman esas ordenes (finite_float8 en los CHECK)."""
    return "".join(_sentencia(sql, m.start()) + "\n" for m in re.finditer(r"CREATE\s+OR\s+REPLACE\s+FUNCTION\s+([a-z_][a-z0-9_]*)\s*\(", sql, re.I)
                   if re.search(rf"\b{m.group(1)}\s*\(", texto))


def ddl(tablas: tuple[str, ...], schema: Path | None = None) -> str:
    sql = (schema or REPO / "sql" / "schema.sql").read_text(encoding="utf-8")
    partes = []
    for t in _con_las_que_exigen(tablas, sql):
        sitios = [m.start() for m in CREA.finditer(sql) if m.group(1) == t]
        if len(sitios) != 1:
            raise SystemExit(f"K122-esquema: sql/schema.sql define {t} {len(sitios)} veces (el banco necesita una)")
        crea = _sentencia(sql, sitios[0])
        partes.append(crea)
        if re.search(r"\)\s*PARTITION\s+BY", crea, re.I):
            partes.append(f"CREATE TABLE {t}_banco PARTITION OF {t} DEFAULT;")
        for m in re.finditer(rf"CREATE\s+(?:UNIQUE\s+)?INDEX\b[^;]*?\bON\s+(?:ONLY\s+)?{t}\b", sql, re.I):
            partes.append(_orden(sql, m.start()))
        for m in re.finditer(rf"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{t}\b", sql, re.I):
            s = _orden(sql, m.start())
            if re.search(r"\bADD\s+COLUMN\b", s, re.I):
                partes.append(s)
    cuerpo = "\n".join(partes) + "\n"
    return _funciones(cuerpo, sql) + cuerpo


def tablas_del_esquema(schema: Path | None = None) -> set[str]:
    return {m.group(1) for m in CREA.finditer((schema or REPO / "sql" / "schema.sql").read_text(encoding="utf-8"))}


def lee(funciones: set[str], fuente: Path | None = None, schema: Path | None = None) -> dict[str, set[str]]:
    """{tabla: {funcion servida que la alcanza}} para las tablas de schema.sql que nombran las cadenas alcanzadas."""
    arbol = ast.parse((fuente or REPO / "app" / "orderflow_lectura.py").read_text(encoding="utf-8"))
    defs: dict[str, ast.AST] = {}
    for n in arbol.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs[n.name] = n
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                for x in ast.walk(t):
                    if isinstance(x, ast.Name):
                        defs[x.id] = n
    faltan = sorted(f for f in funciones if f not in defs)
    if faltan:
        raise SystemExit(f"K122-esquema: app/orderflow_lectura.py no define {', '.join(faltan)}")
    esquema = tablas_del_esquema(schema)
    out: dict[str, set[str]] = {}
    for raiz in sorted(funciones):
        vistos, pila, cadenas = set(), [raiz], []
        while pila:
            nombre = pila.pop()
            if nombre in vistos or nombre not in defs:
                continue
            vistos.add(nombre)
            docs = {id(b[0].value) for b in [getattr(x, "body", None) for x in ast.walk(defs[nombre])]
                    if isinstance(b, list) and b and isinstance(b[0], ast.Expr)}
            for x in ast.walk(defs[nombre]):
                if isinstance(x, ast.Name):
                    pila.append(x.id)
                elif isinstance(x, ast.Constant) and isinstance(x.value, str) and id(x) not in docs:
                    cadenas.append(x.value)
        for palabra in set(re.findall(r"[a-z_][a-z0-9_]*", "\n".join(cadenas))) & esquema:
            out.setdefault(palabra, set()).add(raiz)
    return out


def carga_banco(ruta: Path):
    spec = importlib.util.spec_from_file_location(f"banco_{ruta.stem.replace('-', '_')}", ruta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@contextlib.contextmanager
def base_de_usar_y_tirar():
    """Una base vacia, por el socket local; al salir no queda."""
    socket = os.environ.get("K122_SOCKET", "/var/run/postgresql")
    nombre = f"{os.environ.get('K122_PREFIJO', 'k122_')}{os.getpid()}"  # el control pone el suyo
    r = subprocess.run(["createdb", "-h", socket, nombre], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise SystemExit(f"sin base donde llamar a las rutas: {r.stderr.strip()[:200]}")
    try:
        yield f"postgresql:///{nombre}?host={socket}"
    finally:
        r = subprocess.run(["dropdb", "--if-exists", "-h", socket, nombre], capture_output=True, text=True, timeout=60)
        if r.returncode:
            print(f"K122-esquema: queda la base {nombre}: {r.stderr.strip()[:200]}", file=sys.stderr)


def no_contestan(b) -> tuple[int, dict[str, str]]:
    """(llamadas, {ruta: por que}) del banco sobre SUS tablas, vacias salvo el paso de BTC: con el marco de 5 min y con el de 1 h."""
    fin = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    q = {"symbol": "BTC", "desde": f"{fin - timedelta(hours=1):%Y-%m-%dT%H:%M:%SZ}", "hasta": f"{fin:%Y-%m-%dT%H:%M:%SZ}",
         "sesion": "dia", "unidad": "usd"}
    llama = getattr(b, "_sirve_ruta", None) or (lambda dsn, ruta, q: b._footprint(dsn, q, ruta))
    guion = (b.ddl_banco() if hasattr(b, "ddl_banco") else b.DDL) + getattr(b, "DDL_DESPUES", "")
    caidas, n = {}, 0
    with base_de_usar_y_tirar() as dsn:
        r = subprocess.run(["psql", dsn, "-X", "-q", "-v", "ON_ERROR_STOP=1"], capture_output=True, text=True, timeout=120,
                           input=guion + "INSERT INTO orderflow_paso (symbol, paso) VALUES ('BTC', 1);")
        if r.returncode:
            return 0, {"su DDL": f"no se deja crear: {r.stderr.strip()[:200]}"}
        for ruta, (_, params) in b.RUTAS.items():
            for marco in ("5m", "1h") if "marco" in params else ("5m",):
                n += 1
                try:
                    estado, cuerpo = llama(dsn, ruta, {**q, "marco": marco})
                    if estado != 200:
                        caidas.setdefault(ruta, f"{estado} {str(cuerpo)[:160]}")
                except (ImportError, OSError):  # falta el arbol, su config o la base: no es del banco, es NO MEDIDO
                    raise
                except Exception as exc:  # noqa: BLE001 - el banco tampoco la recoge: corta la conexion sin contestar
                    caidas.setdefault(ruta, f"{type(exc).__name__}: {str(exc)[:160]}")
    return n, caidas


def juzga(bancos: list[Path]) -> int:
    malos, lineas = [], []
    for ruta in bancos:
        try:
            b = carga_banco(ruta)
            servidas = {nombre for nombre, _ in b.RUTAS.values()}
            # un banco de antes de K122 (main@fdab736) no tiene ddl_banco(): su DDL a mano es lo que crea
            crea = {m.group(1) for m in CREA.finditer(b.ddl_banco() if hasattr(b, "ddl_banco") else b.DDL)}
            leidas = lee(servidas)
            llamadas, caidas = no_contestan(b) if set(leidas) <= crea else (0, {})
        except (SystemExit, Exception) as exc:  # noqa: BLE001 - lo que sea, no es una medida: NO MEDIDO
            print(f"NO MEDIDO: {ruta.name}: {type(exc).__name__}: {exc}")
            return 2
        for t in sorted(set(leidas) - crea):
            malos.append(f"{ruta.name} no crea {t}, que leen {', '.join(sorted(leidas[t]))} (app/orderflow_lectura.py)")
        malos += [f"{ruta.name}: {r} no contesta sobre las tablas de su banco: {por}" for r, por in caidas.items()]
        lineas.append(f"  {ruta.name}: sirve {len(servidas)} rutas ({llamadas} llamadas, {len(caidas)} caidas), que leen {len(leidas)} tablas: "
                      + " ".join(f"{t}{'' if t in crea else '[FALTA]'}" for t in sorted(leidas)))
    print(("ROJO: " + malos[0] + (f" (y {len(malos) - 1} mas)" if len(malos) > 1 else "")) if malos
          else f"VERDE: los {len(bancos)} bancos crean todas las tablas que leen sus rutas, y todas contestan")
    print("\n".join(["  " + m for m in malos[1:]] + lineas))
    return 1 if malos else 0


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "juzga":
        sys.exit(juzga([Path(p) for p in sys.argv[2:]]))
    print(__doc__)
    sys.exit(2)

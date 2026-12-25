"""K134 · Lo ausente no es 0, y una prueba saltada no es una prueba que pasa: dos listas congeladas.

Brazo 1 (L71). Busca en app/ (AST) y en el SQL (cadenas de app/ y sql/**/*.sql, con un tokenizador) las formas que
convierten un valor que falta en 0:
    x or 0        cualquier `or` con un cero que no va el primero; float(x or 0) cuenta por su `x or 0`
    d.get(k, 0)   tambien get(k, default=0)
    COALESCE(x, 0)   con 0, 0.0, '0', 0::tipo, CAST(0 AS tipo), entre parentesis o con signo
    0 if x is None else x   (CTL1 F12) el cero en la rama en que algo falta: tambien `y if x is not None else 0`, `x if x else 0`,
                  `0 if not x else x` y con and/or; y en sentencia, `if x is None: x = 0` o `return 0`
    CASE WHEN x IS NULL THEN 0   y CASE WHEN x IS NOT NULL THEN y ELSE 0 (o sin THEN de cero en ninguna otra rama)
Cero de Python: 0, 0.0, -0, Decimal(0), Decimal("0"), float(0), int(0) o un nombre de modulo que vale eso. No cuentan
`or 0.5`, `or None`, `or False`, COALESCE a otra columna, max(0, x), los comentarios ni los docstrings.
Lo que encuentra tiene que ser EXACTAMENTE lo de K134-ausentes.tsv: lo nuevo es ROJO y lo que ya no esta, tambien.
La clave es fichero, funcion, expresion normalizada y veces: sin numeros de linea, mover codigo dentro del fichero no
la cambia; un fichero renombrado entero es un AVISO. No adivina si el 0 es verdad: eso lo dice la lista.

Brazo 2 (L18). tests/saltadas-permitidas.tsv se lee bien y no tiene lineas caducadas. Que sobre o falte una linea lo
juzga la CI, que es donde se corre pytest (tests/saltadas.py).

El juicio de cada linea (AUS-1). «0 es verdad»: ahi lo que falta es de verdad un 0, y la razon dice por que. «no puede faltar»:
algo lo impide antes, y la razon dice que es y cita la prueba que cae si se quita (test_x.py::test_y). «falso»: el 0 se ve o vota,
hay una prueba marcada que lo ensena y su hallazgo esta abierto (AUS1-Nn). «por revisar» ya no es un juicio: es ROJO.
El tope de los «falso»: por encima es ROJO; por debajo, un AVISO de bajarlo, que su prueba no deja pasar (tests/test_k134_ausentes.py).

rc 0 VERDE, 1 ROJO, 2 NO MEDIDO. --halla: imprime fichero:linea, funcion y expresion de todo lo que encuentra."""

import ast
import importlib.util
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
LISTA = AQUI / "K134-ausentes.tsv"
JUICIOS = ("0 es verdad", "no puede faltar", "falso")
SIN_JUICIO, TOPE_POR_REVISAR = "por revisar", 0  # habia 74 el 2026-12-25: AUS-1 los juzgo uno a uno
# SOLO BAJA, contando las veces de cada linea. Son los de AUS-1 que llegan a una fila guardada con su version (AUS1-N8 a N11):
# curarlos cambia esa regla y lo decide el operador. Al curar uno se quita su linea y se baja aqui en el mismo cambio.
TOPE_FALSOS = 7
PRUEBA, HALLAZGO = re.compile(r"\btest_\w+\.py::test_\w+"), re.compile(r"\b[A-Z][A-Z0-9]*-N\d+\b")
QUE_HACER = (
    "Que hacer: si el valor puede faltar, deja None (o NULL) y que quien lo usa lo trate como «sin dato»; si 0 es la "
    f"verdad (una cuenta, una suma de lo que hay), anade su linea a harness/checks/{LISTA.name} con «0 es verdad» y la "
    "razon; si algo impide que falte, con «no puede faltar», que es y la prueba que cae si se quita (test_x.py::test_y). "
    "Una linea que sobra se quita. Los sitios: python3 harness/checks/K134-ausentes.py --halla")


def no_medido(texto):
    print(f"NO MEDIDO: {texto}")
    sys.exit(2)


# ------------------------------------------------------------------ SQL
TOKEN = re.compile(
    r"""(?P<nada>\s+|--[^\n]*)|(?P<bloque>/\*)|(?P<hueco>\x00\d+\x00)|(?P<cadena>[eE]'(?:[^'\\]|''|\\.)*'|'(?:[^']|'')*')
    |(?P<citado>"(?:[^"]|"")*")|(?P<dolar>\$(?:[A-Za-z_]\w*)?\$)|(?P<param>\$\d+)|(?P<numero>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
    |(?P<palabra>[^\W\d]\w*)|(?P<signo>::|->>|->|[<>=!|]+|.)""", re.X | re.S)
PEGADO_ANTES = {")", ",", ".", "::", ";", "]", "[", "("}
PEGADO_DESPUES = {"(", ".", "::", "["}


def tokens(sql):
    """[(tipo, texto, posicion, dentro_de_$$)]. El cuerpo entre $$ se lee como SQL; los comentarios no salen."""
    salida, i, abierto = [], 0, None
    while i < len(sql):
        m = TOKEN.match(sql, i)
        if m is None:  # no pasa: `signo` acaba en «cualquier caracter»
            i += 1
            continue
        tipo, i = m.lastgroup, m.end()
        if tipo == "bloque":  # los comentarios /* */ de Postgres se anidan
            hondo = 1
            while hondo and i < len(sql):
                par = sql[i:i + 2]
                hondo += (par == "/*") - (par == "*/")
                i += 2 if par in ("/*", "*/") else 1
        elif tipo == "dolar":
            if abierto is None:
                abierto = m.group()
            elif abierto == m.group():
                abierto = None
        elif tipo != "nada":
            texto = m.group().lower() if tipo in ("palabra", "numero") else m.group()
            salida.append((tipo, texto, m.start(), abierto is not None))
    return salida


def _sin_parentesis(arg):
    while len(arg) >= 2 and arg[0][1] == "(" and arg[-1][1] == ")":
        hondo = 0
        for t in arg[:-1]:
            hondo += (t[1] == "(") - (t[1] == ")")
            if hondo == 0:  # el primero se cierra antes del final: (a) + (b)
                return arg
        arg = arg[1:-1]
    return arg


def _numero_cero(texto):
    try:
        return float(texto) == 0
    except ValueError:
        return False


def cero_sql(arg):
    arg = _sin_parentesis(arg)
    if arg and arg[0][1] in ("+", "-"):
        return cero_sql(arg[1:])
    if len(arg) > 2 and arg[0][1] == "cast" and arg[1][1] == "(":
        corte = next((n for n, t in enumerate(arg) if t[:2] == ("palabra", "as")), 0)
        return bool(corte) and cero_sql(arg[2:corte])
    for n, t in enumerate(arg):  # 0::numeric(20, 2)
        if t[1] == "::" and n:
            return all(x[0] in ("palabra", "numero", "citado") or x[1] in "::(),.[]" for x in arg[n:]) and cero_sql(arg[:n])
    if len(arg) == 2 and arg[0][0] == "palabra" and arg[1][0] == "cadena":  # numeric '0'
        arg = arg[1:]
    if len(arg) != 1:
        return False
    tipo, texto = arg[0][:2]
    return (tipo == "numero" and _numero_cero(texto)) or (tipo == "cadena" and _numero_cero(texto.lstrip("eE").strip("'")))


def escribe_sql(trozo, huecos):
    salida, previo = "", None
    for tipo, texto, _, _ in trozo:
        if tipo == "hueco":
            texto = "{" + huecos[int(texto.strip("\x00"))] + "}"
        junta = previo is None or texto in PEGADO_ANTES or previo in PEGADO_DESPUES
        if texto == "(" and previo is not None and not re.fullmatch(r"\w+", previo):
            junta = previo in PEGADO_DESPUES
        salida += ("" if junta else " ") + " ".join(texto.split())
        previo = texto
    return salida


def objeto(toks, n):
    """Que se crea en la sentencia que empieza en toks[n]."""
    texto = [t[1] for t in toks[n:n + 14]]
    if not texto:
        return "<sql>"
    if texto[0] == "create":
        for k, t in enumerate(texto):
            if t in ("function", "procedure", "view", "table", "trigger", "index"):
                k += 1
                while k < len(texto) and texto[k] in ("if", "not", "exists", "concurrently"):
                    k += 1
                nombre = texto[k:k + 3]
                return "".join(nombre) if nombre[1:2] == ["."] else "".join(nombre[:1])
    return f"<{texto[0]}>"


def case_a_cero(toks, i):
    """El final del CASE que empieza en toks[i] si da 0 en la rama en que algo es NULL; None si no."""
    ramas, hondo, casos, clave = [["", []]], 0, 0, ""
    for j in range(i, len(toks)):
        t = toks[j][1]
        if hondo == 0 and casos == 1 and t in ("when", "then", "else", "end"):
            clave = t
            if t == "end":
                break
            ramas.append([t, []])
            continue
        hondo += (t in ("(", "[")) - (t in (")", "]"))
        casos += (t == "case") - (t == "end")
        if hondo < 0 or casos < 1:
            return None
        ramas[-1][1].append(toks[j])
    if clave != "end":
        return None
    condiciones, falta = [], False
    for _n, (que, trozo) in enumerate(ramas):
        if que == "when":
            condiciones.append(" ".join(t[1] for t in trozo))
        elif que == "then" and re.search(r"\bis null\b", condiciones[-1]) and cero_sql(trozo) or que == "else" and any(re.search(r"\bis not null\b", c) for c in condiciones) and cero_sql(trozo):
            falta = True
    return j if falta else None


def halla_sql(sql, huecos=()):
    """(objeto, expresion, posicion) de cada COALESCE con un cero que no va el primero, y de cada CASE que da 0 a lo que es NULL."""
    if "coalesce" not in sql.lower() and not re.search(r"\bcase\b.*\bnull\b", sql, re.I | re.S):
        return []
    toks, salida, nombre, empieza = tokens(sql), [], "<sql>", True
    for i, (tipo, texto, pos, en_cuerpo) in enumerate(toks):
        if empieza and not en_cuerpo:
            nombre, empieza = objeto(toks, i), False
        if texto == ";" and not en_cuerpo:
            empieza = True
        if tipo == "palabra" and texto == "case":
            fin = case_a_cero(toks, i)
            if fin is not None:
                salida.append((nombre, escribe_sql(toks[i:fin + 1], huecos), pos))
        if tipo == "cadena" and "coalesce" in texto.lower():  # SQL dinamico: EXECUTE 'SELECT COALESCE(x, 0)'
            dentro = texto[texto.index("'") + 1:-1].replace("''", "'")
            salida += [(nombre, expresion, pos) for _, expresion, _ in halla_sql(dentro, huecos)]
        if texto.strip('"').lower() != "coalesce" or i + 1 >= len(toks) or toks[i + 1][1] != "(":
            continue
        args, hondo, fin = [[]], 0, None
        for j in range(i + 1, len(toks)):
            t = toks[j][1]
            if t in ("(", "["):
                hondo += 1
                if hondo == 1:
                    continue
            elif t in (")", "]"):
                hondo -= 1
                if hondo == 0:
                    fin = j
                    break
            if t == "," and hondo == 1:
                args.append([])
            else:
                args[-1].append(toks[j])
        if fin is not None and any(cero_sql(a) for a in args[1:]):
            salida.append((nombre, escribe_sql(toks[i:fin + 1], huecos), pos))
    return salida


# ------------------------------------------------------------------ Python
def cero_py(nodo, nombres=frozenset()):
    if isinstance(nodo, ast.UnaryOp) and isinstance(nodo.op, (ast.USub, ast.UAdd)):
        return cero_py(nodo.operand, nombres)
    if isinstance(nodo, ast.Constant):
        return type(nodo.value) in (int, float, complex) and nodo.value == 0
    if isinstance(nodo, ast.Name):
        return nodo.id in nombres
    if isinstance(nodo, ast.Call) and len(nodo.args) == 1 and not nodo.keywords:
        f = nodo.func
        nombre = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
        arg = nodo.args[0]
        if nombre in ("Decimal", "float", "int", "Fraction", "float64"):
            return cero_py(arg, nombres) or (
                isinstance(arg, ast.Constant) and isinstance(arg.value, str) and _numero_cero(arg.value))
    return False


def _pelada(nodo):
    """x de float(x), Decimal(str(x)), round(x, 2)...: el mismo valor con otra ropa."""
    while isinstance(nodo, ast.Call) and nodo.args and isinstance(nodo.func, ast.Name) and nodo.func.id in ROPA:
        nodo = nodo.args[0]
    return ast.dump(nodo)


ROPA = ("float", "Decimal", "int", "str", "round", "abs", "as_float", "_f")


def falta(prueba, valor, cierta=True):
    """Que `prueba` sea `cierta` quiere decir que algo falta. valor: la otra rama; `x if x else 0` solo cuenta si es ella misma."""
    if isinstance(prueba, ast.UnaryOp) and isinstance(prueba.op, ast.Not):
        return falta(prueba.operand, valor, not cierta)
    if isinstance(prueba, ast.BoolOp):
        return any(falta(v, valor, cierta) for v in prueba.values)
    if isinstance(prueba, ast.Compare):
        nulo = isinstance(prueba.comparators[-1], ast.Constant) and prueba.comparators[-1].value is None
        return len(prueba.ops) == 1 and nulo and isinstance(prueba.ops[0], (ast.Is, ast.Eq) if cierta else (ast.IsNot, ast.NotEq))
    return not cierta and valor is not None and _pelada(prueba) == _pelada(valor)


def _texto_f(nodo, huecos):
    """El texto de una cadena (con sus trozos f y sumas); cada expresion queda como un hueco \\x00n\\x00."""
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value.replace("\x00", " ")
    if isinstance(nodo, ast.JoinedStr):
        return "".join(_texto_f(v, huecos) for v in nodo.values)
    if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Add):
        return _texto_f(nodo.left, huecos) + _texto_f(nodo.right, huecos)
    huecos.append(escribe_py(nodo.value if isinstance(nodo, ast.FormattedValue) else nodo))
    return f"\x00{len(huecos) - 1}\x00"


class _SinF(ast.NodeTransformer):
    """ast.unparse escribe las f-cadenas distinto segun la version de Python: aqui, siempre igual."""

    def visit_JoinedStr(self, nodo):
        huecos = []
        texto = _texto_f(nodo, huecos)
        return ast.Constant("f:" + re.sub("\x00(\\d+)\x00", lambda m: "{" + huecos[int(m[1])] + "}", texto))


def escribe_py(nodo):
    copia = ast.parse(ast.unparse(nodo), mode="eval").body
    return " ".join(ast.unparse(_SinF().visit(copia)).split())


class Python(ast.NodeVisitor):
    def __init__(self, arbol):
        self.donde, self.salida = [], []
        self.ceros = frozenset(
            d.id for n in arbol.body if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value and cero_py(n.value)
            for d in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(d, ast.Name))
        self.visit(arbol)

    def _apunta(self, nodo, expresion):
        self.salida.append((".".join(self.donde) or "<modulo>", expresion, nodo.lineno))

    def _dentro(self, nodo):
        # los decoradores y los valores por omision se evaluan fuera, pero se apuntan a su funcion: es donde se leen
        self.donde.append(nodo.name)
        self.generic_visit(nodo)
        self.donde.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _dentro

    def visit_Expr(self, nodo):
        if not isinstance(nodo.value, ast.Constant):  # una cadena suelta (docstring) no es SQL
            self.generic_visit(nodo)

    def visit_BoolOp(self, nodo):
        if isinstance(nodo.op, ast.Or) and any(cero_py(v, self.ceros) for v in nodo.values[1:]):
            self._apunta(nodo, escribe_py(nodo))
        self.generic_visit(nodo)

    def visit_Call(self, nodo):
        if isinstance(nodo.func, ast.Attribute) and nodo.func.attr == "get":
            valor = nodo.args[1] if len(nodo.args) == 2 else next(
                (k.value for k in nodo.keywords if k.arg == "default"), None)
            if valor is not None and cero_py(valor, self.ceros):
                self._apunta(nodo, escribe_py(nodo))
        self.generic_visit(nodo)

    def visit_IfExp(self, nodo):
        if (cero_py(nodo.body, self.ceros) and falta(nodo.test, nodo.orelse)
                or cero_py(nodo.orelse, self.ceros) and falta(nodo.test, nodo.body, cierta=False)):
            self._apunta(nodo, escribe_py(nodo))
        self.generic_visit(nodo)

    def visit_If(self, nodo):
        """`if x is None: x = 0` y `if x is None: return 0`: la misma regla en sentencia."""
        for s in nodo.body if falta(nodo.test, None) else ():
            valor = s.value if isinstance(s, (ast.Assign, ast.Return)) else None
            if valor is not None and cero_py(valor, self.ceros):
                self._apunta(s, " ".join(f"if {escribe_py(nodo.test)}: {ast.unparse(s)}".split()))
        self.generic_visit(nodo)

    # ---- cadenas
    def _sql(self, nodo):
        huecos = []
        texto = _texto_f(nodo, huecos)
        for _, expresion, pos in halla_sql(texto, huecos):
            self.salida.append((".".join(self.donde) or "<modulo>", expresion, nodo.lineno + texto[:pos].count("\n")))

    def visit_Constant(self, nodo):
        if isinstance(nodo.value, str):
            self._sql(nodo)

    def visit_JoinedStr(self, nodo):
        self._sql(nodo)
        self._huecos(nodo)

    def visit_BinOp(self, nodo):
        if isinstance(nodo.op, ast.Add) and self._cadenas(nodo):
            self._sql(nodo)
            self._huecos(nodo)
        else:
            self.generic_visit(nodo)

    def _cadenas(self, nodo):
        if isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Add):
            return self._cadenas(nodo.left) or self._cadenas(nodo.right)
        return isinstance(nodo, ast.JoinedStr) or (isinstance(nodo, ast.Constant) and isinstance(nodo.value, str))

    def _huecos(self, nodo):
        """Lo que no es texto de la cadena se visita como Python; el texto ya se leyo entero."""
        if isinstance(nodo, ast.JoinedStr):
            for v in nodo.values:
                self._huecos(v)
        elif isinstance(nodo, ast.BinOp) and isinstance(nodo.op, ast.Add):
            self._huecos(nodo.left)
            self._huecos(nodo.right)
        elif isinstance(nodo, ast.FormattedValue):
            self.visit(nodo.value)
            if nodo.format_spec is not None:
                self._huecos(nodo.format_spec)
        elif not isinstance(nodo, ast.Constant):
            self.visit(nodo)


def halla(raiz):
    """[(fichero, funcion, expresion, linea)] de app/ y sql/."""
    py = sorted(p for p in (raiz / "app").rglob("*.py") if p.is_file())
    sql = sorted(p for p in (raiz / "sql").rglob("*.sql") if p.is_file())
    if not py or not sql:
        no_medido(f"ningun {'.py en app/' if not py else '.sql en sql/'} de {raiz}")
    salida = []
    for p in py:
        nombre = p.relative_to(raiz).as_posix()
        try:
            arbol = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError) as exc:
            no_medido(f"{nombre} no se puede leer: {exc}")
        salida += [(nombre, *h) for h in Python(arbol).salida]
    for p in sql:
        texto = p.read_text(encoding="utf-8")
        salida += [(p.relative_to(raiz).as_posix(), objeto_, expresion, texto[:pos].count("\n") + 1)
                   for objeto_, expresion, pos in halla_sql(texto)]
    return salida


# ------------------------------------------------------------------ las listas
def lee_lista():
    if not LISTA.is_file():
        no_medido(f"no encuentro {LISTA.name}")
    filas, juicios = {}, Counter()
    for n, linea in enumerate(LISTA.read_text(encoding="utf-8").splitlines(), 1):
        if not linea.strip() or linea.startswith("#"):
            continue
        c = linea.split("\t")
        if (len(c) != 6 or not all(x.strip() for x in c) or not re.fullmatch(r"[1-9]\d*", c[3]) or c[4] not in (*JUICIOS, SIN_JUICIO)
                or tuple(c[:3]) in filas):
            no_medido(f"{LISTA.name}:{n}: se espera fichero<TAB>funcion<TAB>expresion<TAB>veces<TAB>"
                      f"{'|'.join(JUICIOS)}<TAB>razon, sin repetir")
        if c[4] in ("no puede faltar", "falso") and not PRUEBA.search(c[5]) or c[4] == "falso" and not HALLAZGO.search(c[5]):
            no_medido(f"{LISTA.name}:{n}: «{c[4]}» pide en su razon la prueba (test_x.py::test_y)"
                      + " y el hallazgo abierto (AUS1-N8)" * (c[4] == "falso"))
        filas[tuple(c[:3])] = int(c[3])
        juicios[c[4]] += int(c[3])
    return filas, juicios


def renombrados(lista, hallado, raiz):
    """{viejo: nuevo} de los ficheros que ya no existen y cuyo contenido entero esta en uno que la lista no conoce."""
    def grupo(filas):
        g = defaultdict(dict)
        for (fichero, *resto), veces in filas.items():
            g[fichero][tuple(resto)] = veces
        return g
    de_lista, de_arbol, pares = grupo(lista), grupo(hallado), {}
    libres = [f for f in de_arbol if f not in de_lista]
    for viejo, filas in de_lista.items():
        nuevo = next((f for f in libres if de_arbol[f] == filas), None) if not (raiz / viejo).exists() else None
        if nuevo:
            libres.remove(nuevo)
            pares[viejo] = nuevo
    return pares


def brazo_ausentes(raiz):
    lista, juicios = lee_lista()
    todo = halla(raiz)
    hallado = Counter(h[:3] for h in todo)
    pares = renombrados(lista, hallado, raiz)
    avisos = [f"AVISO: {v} ahora es {n}: cambia la ruta en {LISTA.name}" for v, n in pares.items()]
    lista = {(pares.get(f, f), *resto): veces for (f, *resto), veces in lista.items()}
    lineas, rojos = defaultdict(list), []
    for *clave, linea in todo:
        lineas[tuple(clave)].append(str(linea))
    for clave, veces in sorted(hallado.items()):
        antes = lista.get(clave, 0)
        if veces > antes:
            f, funcion, expresion = clave
            rojos.append(f"nuevo, lo que falta pasa a 0: {f}:{','.join(lineas[clave])} en {funcion}: {expresion} "
                         f"(hay {veces}, la lista tiene {antes})")
    for clave, antes in sorted(lista.items()):
        if hallado[clave] < antes:
            f, funcion, expresion = clave
            rojos.append(f"ya no esta ({hallado[clave]} de {antes}), quitalo de la lista: {f} en {funcion}: {expresion}")
    revisar, falsos = juicios[SIN_JUICIO], juicios["falso"]
    if revisar > TOPE_POR_REVISAR:
        rojos.append(f"{revisar} «{SIN_JUICIO}» en {LISTA.name}: no es un juicio. Sigue el valor hasta quien lo usa y di «0 es verdad» "
                     "o «no puede faltar», con su razon, o deja None en vez de 0")
    if falsos > TOPE_FALSOS:
        rojos.append(f"{falsos} «falso» en {LISTA.name} y el tope es {TOPE_FALSOS}: solo puede bajar. Uno nuevo se arregla (None en vez "
                     "de 0), no se apunta")
    elif falsos < TOPE_FALSOS:
        avisos.append(f"AVISO: quedan {falsos} «falso»: baja TOPE_FALSOS a {falsos} en {Path(__file__).name}")
    resumen = f"{sum(hallado.values())} sitios donde lo ausente pasa a 0, " + ", ".join(f"{juicios[j]} «{j}»" for j in JUICIOS)
    return rojos, avisos, resumen


def brazo_saltadas(raiz, hoy):
    regla, lista = raiz / "tests" / "saltadas_lista.py", raiz / "tests" / "saltadas-permitidas.tsv"
    if not regla.is_file() or not lista.is_file():
        # ROJO y no NO MEDIDO: el arbol no tiene la regla, y eso es un hecho del arbol
        return [f"falta tests/{(regla if not regla.is_file() else lista).name}: la CI no vigila las pruebas saltadas"], "sin lista", ""
    spec = importlib.util.spec_from_file_location("saltadas_lista", regla)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["saltadas_lista"] = modulo  # dataclass mira sys.modules
    sys.dont_write_bytecode = True
    spec.loader.exec_module(modulo)
    lineas, errores = modulo.lee(lista.read_text(encoding="utf-8"))
    # el gate de K15 mide tambien el arbol de main, cuya regla puede no traer el texto
    return (errores + modulo.caducadas(lineas, hoy), f"{len(lineas)} linea(s) de pruebas saltadas en la CI",
            getattr(modulo, "QUE_HACER", f"Que hacer: mira la cabecera de tests/{lista.name}"))


def comprueba(raiz, hoy):
    rojos, avisos, resumen = brazo_ausentes(raiz)
    rojos_s, resumen_s, que_hacer_s = brazo_saltadas(raiz, hoy)
    if rojos or rojos_s:
        todos = rojos + rojos_s
        print(f"ROJO: {len(todos)} fallo(s): {todos[0]}")
        print("\n".join(todos[1:] + avisos + [QUE_HACER] * bool(rojos) + [que_hacer_s] * bool(rojos_s and que_hacer_s)))
        print(f"{resumen}; {resumen_s}")
        return 1
    print(f"VERDE: {resumen}; {resumen_s}")
    if avisos:
        print("\n".join(avisos))
    return 0


if __name__ == "__main__":
    arbol = Path(os.environ.get("K134_REPO") or os.environ.get("REPO") or AQUI.parents[1])
    if sys.argv[1:] == ["--halla"]:
        for fichero, funcion, expresion, linea in halla(arbol):
            print(f"{fichero}:{linea}\t{funcion}\t{expresion}")
        sys.exit(0)
    sys.exit(comprueba(arbol, datetime.now(timezone.utc).date()))  # noqa: UP017 (el python3 del nodo puede ser viejo)

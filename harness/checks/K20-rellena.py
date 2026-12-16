"""K20 · rellenar un parametro obligatorio DESDE LA DECLARACION DE LA RUTA.

El barrido de K20 conoce unos pocos valores por NOMBRE (symbol, level, low, high). Para un
parametro obligatorio que no conoce, no se excluye la ruta ni se escribe su valor a mano (una
lista por ruta envejece y es como un check pasa a verde sin probar nada): se le pregunta a la
propia ruta. Se lee el AST de su manejador, se busca la llamada SINCRONA a una funcion del modulo
que recibe ese parametro (su validador: en /api/rango/estructura, `ventana_pedida(desde, hasta,
obligatoria=True)`), y se le ofrecen unas pocas FORMAS genericas -instante ISO-8601 con zona,
fecha, epoch, entero, decimal-. La primera que el validador acepta sin lanzar es el valor.

Si no hay validador que llamar (asincrono, recibe algo que no sea constante o parametro, o no
existe), o ninguna forma le vale, devuelve None y K20 sigue diciendo PARAM: ROJO. Esa es la
mitad que vigila K20-control.bash.

`symbol` (PR 25 R2) sale de `simbolo`: el conjunto que valida la propia ruta (abajo).
"""
from __future__ import annotations

import ast
import builtins
import inspect
import textwrap
from datetime import UTC, datetime, timedelta

_NADA = object()


def formas() -> list[str]:
    ahora = datetime.now(UTC).replace(microsecond=0)
    return [
        (ahora - timedelta(hours=1)).isoformat(),
        (ahora - timedelta(days=1)).date().isoformat(),
        str(int(ahora.timestamp()) - 3600),
        "1",
        "1.0",
    ]


def _manejador(app, ruta: str):
    # las de un include_router tambien: esta FastAPI no las copia a app.routes (las da iter_route_contexts)
    import fastapi.routing as fr

    iterar = getattr(fr, "iter_route_contexts", None)
    for r in (iterar(app.routes) if iterar else getattr(app, "routes", [])):
        if getattr(r, "path", None) == ruta and "GET" in (getattr(r, "methods", None) or ()):
            return r.endpoint
    return None


def _valor(nodo, nombre, candidato, firma, valores):
    if isinstance(nodo, ast.Constant):
        return nodo.value
    if isinstance(nodo, ast.Name):
        if nodo.id == nombre:
            return candidato
        if nodo.id in valores:
            return valores[nodo.id]
        p = firma.parameters.get(nodo.id)
        if p is not None and p.default is not inspect.Parameter.empty:
            return p.default
    return _NADA


def rellenar(app, ruta: str, nombre: str, valores: dict[str, str]) -> str | None:
    """El primer valor que el validador de la ruta acepta para `nombre`, o None."""
    fn = _manejador(app, ruta)
    if fn is None:
        return None
    try:
        arbol = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return None
    firma = inspect.signature(fn)
    globales = getattr(fn, "__globals__", {})
    for nodo in ast.walk(arbol):
        if not (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name)):
            continue
        usa = [a for a in nodo.args if isinstance(a, ast.Name) and a.id == nombre]
        usa += [k for k in nodo.keywords if isinstance(k.value, ast.Name) and k.value.id == nombre]
        if not usa:
            continue
        validador = globales.get(nodo.func.id)
        if not callable(validador) or inspect.iscoroutinefunction(validador):
            continue
        for cand in formas():
            args = [_valor(a, nombre, cand, firma, valores) for a in nodo.args]
            kw = {k.arg: _valor(k.value, nombre, cand, firma, valores) for k in nodo.keywords}
            if _NADA in args or _NADA in kw.values() or None in kw:
                break
            try:
                validador(*args, **kw)
            except Exception:
                continue
            return cand
    return None


# ----------------------------------------------------------------- symbol: el conjunto que valida la propia ruta
# K20 llamaba a todas con symbol=BTCUSDT_PERP.A, y /api/derivados/vivo (y las de orderflow, libro y flujo) solo
# aceptan uno de ACTIVOS (BTC, ETH, SOL): 422. Ahora el symbol se sigue desde el manejador por donde va: las funciones
# de app/ a las que se pasa (por posicion, por nombre, en **kwargs o dentro de un dict {"symbol": ...} que se lee con
# .get o [...]) y su .upper(), .lower(), .strip(), `x or "texto"` o ALIAS.get(x, x) (dict de textos). Se sabe leer `x in/not in CONJUNTO` (tupla, lista,
# set o dict de textos, del modulo o de un atributo como SETTINGS.SYMBOLS), `x is None` y el `enum` de la declaracion;
# un uso de dato (SQL, respuesta, texto, condicion) no restringe. Lo demas -otra comparacion, otro metodo del symbol,
# una funcion de fuera de app/ o una clase de app/ que lo recibe, un nombre que no se resuelve, un esquema con pattern
# o longitudes- es ILEGIBLE: None, y K20 dice PARAM. Prueba: tests/test_k20_barrido.py.

_TRANSFORMA = {"upper": str.upper, "lower": str.lower, "strip": str.strip}
_ESQUEMA_LEIDO = {"type", "title", "description", "enum"}
_PROFUNDIDAD = 8
_P = inspect.Parameter


class _Ilegible(Exception):
    pass


def _aplica(cadena: tuple[str, ...], valor: str) -> str:
    for t in cadena:
        valor = dict(t[1]).get(valor, valor) if isinstance(t, tuple) else _TRANSFORMA[t](valor)  # ("alias", pares)
    return valor


def _resuelve(nodo, globales, ligaduras):
    if isinstance(nodo, (ast.Tuple, ast.List, ast.Set)):  # `x in ("A", "B")`
        try:
            return ast.literal_eval(nodo)
        except ValueError:
            return _NADA
    if isinstance(nodo, ast.Name):
        if nodo.id in ligaduras:
            return _resuelve(*ligaduras[nodo.id])
        if nodo.id in globales:
            return globales[nodo.id]
        return getattr(builtins, nodo.id, _NADA)
    if isinstance(nodo, ast.Attribute):
        base = _resuelve(nodo.value, globales, ligaduras)
        if base is _NADA:
            return _NADA
        try:
            return getattr(base, nodo.attr, _NADA)
        except Exception:
            return _NADA
    return _NADA


def _textos(valor) -> tuple[str, ...] | None:
    if isinstance(valor, (tuple, list, set, frozenset, dict)) and valor and all(isinstance(v, str) for v in valor):
        return tuple(sorted(valor)) if isinstance(valor, (set, frozenset)) else tuple(valor)
    return None


def _un_nombre(nodo) -> str | None:
    if isinstance(nodo, ast.Assign) and len(nodo.targets) == 1 and isinstance(nodo.targets[0], ast.Name):
        return nodo.targets[0].id
    if isinstance(nodo, (ast.AnnAssign, ast.NamedExpr)) and isinstance(nodo.target, ast.Name):
        return nodo.target.id
    return None


def _pos(nodo) -> tuple[int, int]:
    return getattr(nodo, "lineno", 0), getattr(nodo, "col_offset", 0)


class _Sigue:
    """Recorre las funciones por las que pasa el symbol y junta (conjunto, transformaciones) de cada `in`.

    R3 (C4): cada funcion devuelve (valida, paso sin validar): si el symbol pasa por una llamada que no se sigue
    (metodo de un objeto local, builtin, tipo) o por un subindice ANTES de validarse (en el orden del fuente, contando
    lo que validan las funciones de app/ a las que se pasa), su valor ya no es el pedido: ILEGIBLE, nunca a ciegas."""

    def __init__(self) -> None:
        self.conjuntos: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
        self.vistos: dict = {}
        self.eventos: list[list] = []

    def al_entrar(self, defn, escalares: dict) -> None:
        pass

    def funcion(self, fn, escalares: dict, dicts: dict, ligaduras: dict, prof: int) -> tuple[bool, str | None]:
        """escalares: nombre -> transformaciones; dicts: nombre -> {clave que lleva el symbol: transformaciones}."""
        fn = inspect.unwrap(fn)
        if prof > _PROFUNDIDAD:
            raise _Ilegible(f"{fn.__qualname__}: demasiado hondo")
        clave = (fn, tuple(sorted(escalares.items())), tuple(sorted((n, tuple(sorted(c.items()))) for n, c in dicts.items())))
        if clave in self.vistos:
            return self.vistos[clave]
        self.vistos[clave] = (False, None)  # una recursion no valida ni pasa nada
        try:
            defn = ast.parse(textwrap.dedent(inspect.getsource(fn))).body[0]
        except (OSError, TypeError, SyntaxError, IndexError) as exc:
            raise _Ilegible(f"{fn}: sin fuente") from exc
        self.al_entrar(defn, escalares)
        padres = {h: n for n in ast.walk(defn) for h in ast.iter_child_nodes(n)}
        ctx = (fn.__globals__, ligaduras, padres, prof)
        hechos: set[str] = set()
        self.eventos.append([])
        try:
            while nuevos := [n for n in [*escalares, *dicts] if n not in hechos]:
                hechos.update(nuevos)
                for nodo in ast.walk(defn):
                    if isinstance(nodo, ast.Name) and isinstance(nodo.ctx, ast.Load) and nodo.id in nuevos:
                        if nodo.id in escalares:
                            self.escalar(nodo, escalares[nodo.id], escalares, dicts, ctx)
                        else:
                            self.diccionario(nodo, dicts[nodo.id], escalares, dicts, ctx)
        finally:
            eventos = self.eventos.pop()
        valida, paso = False, None
        for _, tipo, que in sorted(eventos, key=lambda e: (e[0], e[1] == "valida")):  # a igual sitio, el paso antes
            if tipo == "valida":
                valida = True
            elif not valida and paso is None:
                paso = f"{fn.__module__}:{fn.__qualname__}: {que}"
        self.vistos[clave] = (valida, paso)
        return valida, paso

    @staticmethod
    def _alias(nodo, pa, globales, ligaduras):
        """`ALIAS.get(symbol, symbol)` con ALIAS un dict de textos legible (lote 5: /api/estructura/cerrada acepta el
        activo, BTC, y lo pasa a su symbol): ("alias", pares) para el primer argumento, () para el segundo, None si no
        es eso. Cualquier otra forma (otro defecto, un dict que no es de textos, argumentos con nombre) sigue igual."""
        if not (isinstance(nodo, ast.Name) and isinstance(pa, ast.Call) and isinstance(pa.func, ast.Attribute)
                and pa.func.attr == "get" and len(pa.args) == 2 and not pa.keywords
                and all(isinstance(a, ast.Name) and a.id == nodo.id for a in pa.args)):
            return None
        tabla = _resuelve(pa.func.value, globales, ligaduras)
        if not (isinstance(tabla, dict) and tabla and all(isinstance(x, str) for kv in tabla.items() for x in kv)):
            return None
        return ("alias", tuple(sorted(tabla.items()))) if pa.args[0] is nodo else ()

    def marca(self, nodo, tipo: str, que: str = "") -> None:
        if self.eventos:
            self.eventos[-1].append((_pos(nodo), tipo, que))

    def escalar(self, nodo, cadena, escalares, dicts, ctx) -> None:
        globales, ligaduras, padres, _ = ctx
        while True:  # sube por .upper()/.lower()/.strip() y por `x or "texto"`
            pa = padres.get(nodo)
            if (isinstance(pa, ast.Attribute) and pa.value is nodo and pa.attr in _TRANSFORMA
                    and isinstance(padres.get(pa), ast.Call) and padres[pa].func is pa and not padres[pa].args):
                nodo, cadena = padres[pa], cadena + (pa.attr,)
            elif isinstance(pa, ast.BoolOp) and isinstance(pa.op, ast.Or) and all(
                    v is nodo or (isinstance(v, ast.Constant) and isinstance(v.value, str)) for v in pa.values):
                nodo = pa
            elif (alias := self._alias(nodo, pa, globales, ligaduras)) is not None:
                if alias == ():
                    return  # el segundo `symbol` de ALIAS.get(symbol, symbol): lo lleva el primero
                nodo, cadena = pa, cadena + (alias,)
            else:
                break
        donde = f"{globales.get('__name__')}:{getattr(nodo, 'lineno', '?')}"
        if isinstance(pa, ast.Compare):
            unico = pa.left is nodo and len(pa.ops) == 1
            if (unico and isinstance(pa.ops[0], (ast.Is, ast.IsNot)) and isinstance(pa.comparators[0], ast.Constant)
                    and pa.comparators[0].value is None):
                return
            if unico and isinstance(pa.ops[0], (ast.In, ast.NotIn)):
                conjunto = _textos(_resuelve(pa.comparators[0], globales, ligaduras))
                if conjunto is None:
                    raise _Ilegible(f"{donde}: `in` contra algo que no es un conjunto de textos legible")
                self.conjuntos.append((conjunto, cadena))
                self.marca(pa, "valida")
                return
            raise _Ilegible(f"{donde}: comparacion que no se sabe leer")
        if isinstance(pa, ast.Attribute) and pa.value is nodo:
            raise _Ilegible(f"{donde}: .{pa.attr} sobre el symbol")
        if isinstance(pa, ast.Call) and pa.func is nodo:
            raise _Ilegible(f"{donde}: se llama al symbol")
        if isinstance(pa, (ast.Assign, ast.AnnAssign, ast.NamedExpr)) and pa.value is nodo:
            destino = _un_nombre(pa)
            if destino is None:
                raise _Ilegible(f"{donde}: se asigna a algo que no es un nombre")
            escalares.setdefault(destino, cadena)
            return
        if (isinstance(pa, ast.Tuple) and len(pa.elts) == 2 and pa.elts[1] is nodo
                and isinstance(pa.elts[0], ast.Constant) and isinstance(pa.elts[0].value, str)):
            comprension = padres.get(pa)  # {k: v for k, v in (("symbol", symbol), ...)} asignado a un nombre
            while comprension is not None and not isinstance(comprension, (ast.DictComp, ast.stmt)):
                comprension = padres.get(comprension)
            if isinstance(comprension, ast.DictComp):
                destino = _un_nombre(padres.get(comprension))
                if destino is None:
                    raise _Ilegible(f"{donde}: dict por comprension con el symbol que no se asigna a un nombre")
                dicts.setdefault(destino, {})[pa.elts[0].value] = cadena
                return
        if isinstance(pa, ast.Dict) and nodo in pa.values:
            k = pa.keys[pa.values.index(nodo)]
            sobre, destino = padres.get(pa), _un_nombre(padres.get(pa))
            literal = isinstance(k, ast.Constant) and isinstance(k.value, str)
            if not (destino or isinstance(sobre, (ast.Call, ast.keyword))):
                return  # un dict de respuesta: dato
            if not literal:
                raise _Ilegible(f"{donde}: dict con el symbol que se pasa o se guarda sin clave literal")
            if destino:
                dicts.setdefault(destino, {})[k.value] = cadena
            elif isinstance(sobre, ast.keyword):
                self.llamada(padres[sobre], ("kw", sobre.arg), ("dict", {k.value: cadena}), ctx, donde)
            elif pa in sobre.args:
                self.llamada(sobre, ("pos", sobre.args.index(pa)), ("dict", {k.value: cadena}), ctx, donde)
            return
        if isinstance(pa, ast.keyword) and isinstance(padres.get(pa), ast.Call):
            return self.llamada(padres[pa], ("kw", pa.arg), ("escalar", cadena), ctx, donde)
        if isinstance(pa, ast.Call) and nodo in pa.args:
            return self.llamada(pa, ("pos", pa.args.index(nodo)), ("escalar", cadena), ctx, donde)
        if isinstance(pa, ast.Subscript):
            self.marca(pa, "paso", ast.unparse(pa))
        # lo demas es dato: return, f-string, condicion de un if, una tupla de SQL, un subindice ya validado...

    def diccionario(self, nodo, claves, escalares, dicts, ctx) -> None:
        globales, _, padres, _ = ctx
        pa = padres.get(nodo)
        donde = f"{globales.get('__name__')}:{getattr(nodo, 'lineno', '?')}"
        if isinstance(pa, ast.Attribute) and pa.value is nodo and pa.attr == "get":
            leida = padres.get(pa)
            if not (isinstance(leida, ast.Call) and leida.args and isinstance(leida.args[0], ast.Constant)):
                raise _Ilegible(f"{donde}: .get de una clave que no es literal")
            if leida.args[0].value in claves:
                self.escalar(leida, claves[leida.args[0].value], escalares, dicts, ctx)
            return
        if isinstance(pa, ast.Subscript) and pa.value is nodo:
            if not isinstance(pa.slice, ast.Constant):
                raise _Ilegible(f"{donde}: subindice que no es literal")
            if pa.slice.value in claves:
                self.escalar(pa, claves[pa.slice.value], escalares, dicts, ctx)
            return
        if isinstance(pa, ast.keyword) and isinstance(padres.get(pa), ast.Call):
            carga = ("kwargs", claves) if pa.arg is None else ("dict", claves)
            return self.llamada(padres[pa], ("kw", pa.arg), carga, ctx, donde)
        if isinstance(pa, ast.Call) and nodo in pa.args:
            return self.llamada(pa, ("pos", pa.args.index(nodo)), ("dict", claves), ctx, donde)
        if isinstance(pa, (ast.Assign, ast.AnnAssign, ast.Attribute, ast.Starred, ast.Dict)):
            raise _Ilegible(f"{donde}: el dict con el symbol va por donde no se sabe seguir")
        # lo demas es dato: se devuelve, se itera para ver sus claves (set(query))...

    def llamada(self, llamada, posicion, carga, ctx, donde) -> None:
        globales, ligaduras, _, prof = ctx
        obj = _resuelve(llamada.func, globales, ligaduras)
        paso = carga[0] == "escalar"  # C4: el symbol entra en una llamada que no se sigue
        if obj is _NADA:
            if isinstance(llamada.func, ast.Attribute):
                if paso:
                    self.marca(llamada, "paso", ast.unparse(llamada))
                return  # metodo de un objeto local (conn.fetch, request...): dato, si ya esta validado
            raise _Ilegible(f"{donde}: {ast.unparse(llamada.func)} no se sabe resolver")
        desplaza = 0
        if inspect.ismethod(obj):
            obj, desplaza = obj.__func__, 1
        if isinstance(obj, type) or inspect.isbuiltin(obj):
            if isinstance(obj, type) and (obj.__module__ or "").split(".")[0] == "app":
                raise _Ilegible(f"{donde}: la clase {obj.__qualname__} de app/ recibe el symbol")
            if paso:
                self.marca(llamada, "paso", ast.unparse(llamada))
            return  # str(), len(), set(), HTTPException(...), ALIAS.get(symbol): dato, si ya esta validado
        obj = inspect.unwrap(obj)
        if not inspect.isfunction(obj) or (obj.__module__ or "").split(".")[0] != "app":
            raise _Ilegible(f"{donde}: {ast.unparse(llamada.func)} (no es una funcion de app/) recibe el symbol")
        if any(isinstance(a, ast.Starred) for a in llamada.args):
            raise _Ilegible(f"{donde}: *args en la llamada a {obj.__qualname__}")
        params = inspect.signature(obj).parameters
        posicionales = [p for p in params.values() if p.kind in (_P.POSITIONAL_ONLY, _P.POSITIONAL_OR_KEYWORD)]
        varkw = next((p.name for p in params.values() if p.kind is _P.VAR_KEYWORD), None)
        liga = {p.name: (a, globales, ligaduras) for p, a in zip(posicionales[desplaza:], llamada.args, strict=False)}
        liga.update({k.arg: (k.value, globales, ligaduras) for k in llamada.keywords if k.arg in params})

        def entra(nombre: str, cadena: tuple[str, ...]) -> tuple[dict, dict]:
            """Un symbol que entra por su nombre: a su parametro o, si no lo hay, al **kwargs con esa clave."""
            p = params.get(nombre)
            if p is not None and p.kind in (_P.POSITIONAL_OR_KEYWORD, _P.KEYWORD_ONLY):
                return {nombre: cadena}, {}
            if varkw:
                return {}, {varkw: {nombre: cadena}}
            raise _Ilegible(f"{donde}: {obj.__qualname__} no tiene el parametro {nombre}")

        tipo, valor = carga
        escalares: dict = {}
        dicts: dict = {}
        if posicion[0] == "pos":
            i = posicion[1] + desplaza
            if i >= len(posicionales):
                raise _Ilegible(f"{donde}: argumento {i} de {obj.__qualname__} sin parametro con nombre")
            (escalares if tipo == "escalar" else dicts)[posicionales[i].name] = valor
        elif tipo == "escalar":
            escalares, dicts = entra(posicion[1], valor)
        elif tipo == "dict":
            p = params.get(posicion[1])
            if p is None or p.kind not in (_P.POSITIONAL_OR_KEYWORD, _P.KEYWORD_ONLY):
                raise _Ilegible(f"{donde}: dict con el symbol a {obj.__qualname__} por un nombre que no tiene")
            dicts = {posicion[1]: valor}
        else:  # **d: cada clave entra por su nombre
            for nombre, cadena in valor.items():
                e, d = entra(nombre, cadena)
                escalares.update(e)
                for n, c in d.items():
                    dicts.setdefault(n, {}).update(c)
        valida, sin_validar = self.funcion(obj, escalares, dicts, liga, prof + 1)
        if sin_validar:
            self.marca(llamada, "paso", sin_validar)
        if valida:
            self.marca(llamada, "valida")


def simbolo(app, ruta: str, nombre: str, esquema: dict, defecto: str) -> str | None:
    """Un valor de `nombre` (symbol) que la ruta acepta segun su declaracion y su validador; None si no se sabe leer.
    `defecto` (el de siempre) si la ruta no lo restringe o si esta en su conjunto: esas rutas no cambian de valor."""
    fn = _manejador(app, ruta)
    if fn is None or set(esquema) - _ESQUEMA_LEIDO:
        return None
    s = _Sigue()
    if "enum" in esquema:
        s.conjuntos.append((tuple(esquema["enum"]), ()))
    try:
        _, sin_validar = s.funcion(fn, {nombre: ()}, {}, {}, 0)
    except _Ilegible:
        return None
    if sin_validar and "enum" not in esquema:  # con enum, FastAPI lo valida antes del manejador
        return None
    for candidato in [defecto] + [c for conjunto, _ in s.conjuntos for c in conjunto]:
        if isinstance(candidato, str) and all(_aplica(t, candidato) in conjunto for conjunto, t in s.conjuntos):
            return candidato
    return None


# ----------------------------------------------------------------- opcional que el manejador EXIGE (PR 25 R3)
# Diez de orderflow y tres de libro declaran `desde: str | None = None` y lo exigen: orderflow_lectura.instante lanza
# Peticion (422) si falta. K20 solo rellenaba los obligatorios y daba 422 «falta desde». Se sigue el parametro desde el
# manejador como el symbol; es EXIGIDO si llega, por un camino sin ramas (ni dentro de un `if`, ni de
# `... if x else ...`), a una funcion cuya primera sentencia que lo nombra es `if not x: raise` o `if x is None: raise`.
# Lo que no se sabe seguir no exige: si exigia, la ruta da 4xx y K20 dice LLAMADA (falla cerrado).


def _menciona(nodo, nombres) -> bool:
    return any(isinstance(n, ast.Name) and n.id in nombres for n in ast.walk(nodo))


def _guarda(sentencia, nombres) -> bool:
    if not (isinstance(sentencia, ast.If) and sentencia.body and isinstance(sentencia.body[0], ast.Raise)):
        return False
    t = sentencia.test
    if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
        return isinstance(t.operand, ast.Name) and t.operand.id in nombres
    return (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id in nombres and len(t.ops) == 1
            and isinstance(t.ops[0], ast.Is) and isinstance(t.comparators[0], ast.Constant)
            and t.comparators[0].value is None)


def _secuencia(cuerpo):
    """Las sentencias que se ejecutan siempre, en orden (entra en with y en el cuerpo de un try)."""
    for s in cuerpo:
        yield s
        if isinstance(s, (ast.With, ast.AsyncWith, ast.Try)):
            yield from _secuencia(s.body)


def _condicionado(nodo, padres) -> bool:
    """¿Esta en una rama que puede no ejecutarse? (/api/libro/honda: `instante(hasta)` en el else de `if desde is None`)"""
    hijo, pa = nodo, padres.get(nodo)
    while pa is not None:
        if isinstance(pa, (ast.If, ast.IfExp, ast.While)) and hijo is not pa.test:
            return True
        if isinstance(pa, (ast.For, ast.AsyncFor, ast.Match, ast.comprehension)) or (
                isinstance(pa, ast.BoolOp) and hijo is not pa.values[0]):
            return True
        hijo, pa = pa, padres.get(pa)
    return False


class _Exige(_Sigue):
    def __init__(self) -> None:
        super().__init__()
        self.exige = False

    def al_entrar(self, defn, escalares) -> None:
        for s in _secuencia(defn.body):
            if _guarda(s, escalares):
                self.exige = True
                return
            cabeza = s.items if isinstance(s, (ast.With, ast.AsyncWith)) else [] if isinstance(s, ast.Try) else [s]
            if any(_menciona(c, escalares) for c in cabeza):
                return

    def escalar(self, nodo, cadena, escalares, dicts, ctx) -> None:
        if _condicionado(nodo, ctx[2]):
            return  # puede no llegar: no exige
        try:
            super().escalar(nodo, cadena, escalares, dicts, ctx)
        except _Ilegible:
            pass  # aqui no restringe nada: si exigia, la ruta da 4xx y K20 lo dice


def exigido(app, ruta: str, nombre: str) -> bool:
    """¿El manejador de `ruta` lanza si falta el parametro opcional `nombre`?"""
    fn = _manejador(app, ruta)
    if fn is None:
        return False
    s = _Exige()
    try:
        s.funcion(fn, {nombre: ()}, {}, {}, 0)
    except _Ilegible:
        return False
    return s.exige

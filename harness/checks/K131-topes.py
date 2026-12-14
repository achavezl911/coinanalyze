"""K131 · Los topes de memoria de las unidades de 140 frente a su tabla y su regla. Estático: lee el árbol, sin red."""

import os
import re
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path

MIB = 1024 * 1024
FACTOR = Decimal("1.3")
MANIFIESTO = "deploy/140/unidades.txt"
TABLA = "deploy/140/topes-memoria.tsv"
POSTGRES = "deploy/140/postgresql"
DIRECTIVAS = ("MemoryMax", "MemorySwapMax")
AJENAS = ("MemoryLimit", "MemoryHigh", "MemoryLow", "MemoryMin", "MemoryZSwapMax")
CONSTANTES = ("RAM_140_MIB", "RESERVA_MIB")
SYSTEMD = {"": 1, "K": 1024, "M": MIB, "G": 1024 * MIB, "T": 1024 * 1024 * MIB}
PG = {"": 8192, "B": 1, "kB": 1024, "MB": MIB, "GB": 1024 * MIB, "TB": 1024 * 1024 * MIB}


class Rojo(ValueError):
    pass


def tamano(valor, donde):
    """Bytes de un tamaño de systemd (base 1024); None = sin tope."""
    if valor in ("", "infinity"):
        return None
    m = re.fullmatch(r"(\d+)([KMGT]?)", valor)
    if not m:
        raise Rojo(f"{donde}: tamaño «{valor}» no admitido (bytes o K/M/G/T enteros, o infinity)")
    return int(m[1]) * SYSTEMD[m[2]]


def mib(n):
    """MiB exactos para el mensaje: entero si lo es, decimal si no."""
    return str(n // MIB) if n % MIB == 0 else str(Decimal(n) / MIB)


def m(n):
    return "sin tope" if n is None else f"{mib(n)}M"


def techo(x):
    return int((FACTOR * x).to_integral_value(rounding=ROUND_CEILING))


def directivas(arbol, ficheros):
    """La última MemoryMax/MemorySwapMax de [Service] en la unidad y sus drop-ins, en el orden de systemd,
    y cada otra directiva de memoria con valor (fichero:línea)."""
    vistas, ajenas = {}, []
    for origen in ficheros:
        ruta = arbol / origen
        if not ruta.is_file():
            raise Rojo(f"{origen}: no existe")
        seccion = None
        for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
            linea = linea.strip()
            if not linea or linea[0] in "#;":
                continue
            if linea.startswith("["):
                seccion = linea
                continue
            clave, igual, valor = (c.strip() for c in linea.partition("="))
            if not igual or seccion != "[Service]":
                continue
            if clave in DIRECTIVAS:
                vistas[clave] = tamano(valor, f"{origen}:{n}")
            elif clave in AJENAS and valor not in ("", "infinity"):
                ajenas.append(f"{clave}={valor} en {origen}:{n}")
    return {d: vistas.get(d) for d in DIRECTIVAS}, ajenas


def unidades(arbol):
    """unidad -> sus ficheros de origen: la unidad y después sus drop-ins por nombre."""
    propias, dropins = {}, {}
    for linea in (arbol / MANIFIESTO).read_text(encoding="utf-8").splitlines():
        if not linea.strip() or linea.lstrip().startswith("#"):
            continue
        origen, destino = linea.split()
        padre, sep, nombre = destino.partition(".d/")
        if sep:
            dropins.setdefault(padre, []).append((nombre, origen))
        else:
            propias[destino] = origen
    todas = sorted(set(propias) | set(dropins))
    return {u: ([propias[u]] if u in propias else []) + [o for _, o in sorted(dropins.get(u, []))] for u in todas}


def decimal(campo, donde):
    try:
        x = Decimal(campo)
    except InvalidOperation:
        raise Rojo(f"{donde}: «{campo}» no es un número") from None
    if not x.is_finite() or x < 0:
        raise Rojo(f"{donde}: «{campo}» no es un número válido")
    return x


def tabla(arbol):
    constantes, filas = {}, {}
    for n, linea in enumerate((arbol / TABLA).read_text(encoding="utf-8").splitlines(), 1):
        if not linea.strip() or linea.startswith("#"):
            continue
        campos = linea.split("\t")
        donde = f"{TABLA}:{n}"
        if campos[0] in CONSTANTES:
            if len(campos) != 3 or not campos[2].strip() or not campos[1].isdigit():
                raise Rojo(f"{donde}: constante sin valor entero o sin cita")
            constantes[campos[0]] = int(campos[1])
            continue
        if len(campos) != 8:
            raise Rojo(f"{donde}: {len(campos)} campos, se esperan 8")
        unidad, regla, tope, swap, banco, ram, swap140, cita = (c.strip() for c in campos)
        if unidad in filas:
            raise Rojo(f"{donde}: {unidad} repetida")
        if not cita or cita == "-":
            raise Rojo(f"{donde}: {unidad} sin cita")
        if regla == "banco":
            filas[unidad] = (regla, decimal(banco, donde), decimal(ram, donde), decimal(swap140, donde))
        elif regla == "sin_banco":
            filas[unidad] = (regla, *(None if v == "-" else tamano(v, donde) for v in (tope, swap)))
        else:
            raise Rojo(f"{donde}: regla «{regla}» desconocida (banco o sin_banco)")
    falta = [c for c in CONSTANTES if c not in constantes]
    if falta:
        raise Rojo(f"{TABLA}: falta {', '.join(falta)}")
    return constantes, filas


def shared_buffers(arbol):
    valor, donde = None, None
    for conf in sorted((arbol / POSTGRES).glob("*.conf")):
        for n, linea in enumerate(conf.read_text(encoding="utf-8").splitlines(), 1):
            linea = linea.split("#", 1)[0].strip()
            m = re.fullmatch(r"shared_buffers\s*(?:=\s*|\s)\s*(.*)", linea)
            if m:
                valor, donde = m[1].strip(), f"{POSTGRES}/{conf.name}:{n}"
    if valor is None:
        raise Rojo(f"{POSTGRES}: ningún .conf pone shared_buffers")
    m = re.fullmatch(r"'?\s*(\d+)\s*(B|kB|MB|GB|TB)?\s*'?", valor)
    if not m or valor.startswith("'") != valor.endswith("'"):
        raise Rojo(f"{donde}: shared_buffers «{valor}» no admitido")
    return int(m[1]) * PG[m[2] or ""], donde


def comprueba(arbol):
    rojos, lineas = [], []
    try:
        mapa = unidades(arbol)
        constantes, filas = tabla(arbol)
    except (OSError, ValueError) as error:
        print(f"ROJO: {error}")
        return 1
    suma = 0
    for unidad, ficheros in mapa.items():
        try:
            topes, ajenas = directivas(arbol, ficheros)
        except (OSError, ValueError) as error:
            rojos.append(str(error))
            continue
        rojos.extend(f"{unidad}: directiva de memoria no admitida: usa MemoryMax/MemorySwapMax ({a})" for a in ajenas)
        tope, swap = topes["MemoryMax"], topes["MemorySwapMax"]
        suma += tope or 0
        fila = filas.get(unidad)
        texto = f"{unidad}: MemoryMax {m(tope)}, MemorySwapMax {m(swap)}"
        if fila is None:
            if tope is not None or swap is not None:
                rojos.append(f"{texto}: sin fila en {TABLA}")
            else:
                lineas.append(f"{unidad}: sin tope")
            continue
        if fila[0] == "banco":
            _, banco, ram, swap140 = fila
            debe_tope, debe_swap = techo(max(banco, ram)) * MIB, techo(swap140) * MIB
            regla = (f"regla=banco: techo(1,3 x max({banco}, {ram})) = {m(debe_tope)}, "
                     f"techo(1,3 x {swap140}) = {m(debe_swap)}")
        else:
            _, debe_tope, debe_swap = fila
            regla = f"regla=sin_banco: tabla {m(debe_tope)}, {m(debe_swap)}"
        if (tope, swap) != (debe_tope, debe_swap):
            rojos.append(f"{texto} frente a {regla}")
        else:
            lineas.append(f"{texto} · {regla}")
    sobran = sorted(set(filas) - set(mapa))
    rojos.extend(f"{u}: fila en {TABLA} sin unidad en {MANIFIESTO}" for u in sobran)
    try:
        sb, donde = shared_buffers(arbol)
    except (OSError, ValueError) as error:
        rojos.append(str(error))
    else:
        ram, reserva = constantes["RAM_140_MIB"], constantes["RESERVA_MIB"]
        limite = (ram - reserva) * MIB - sb
        signo = "<=" if suma <= limite else ">"
        suma_texto = (f"suma de MemoryMax {mib(suma)} {signo} {mib(limite)} MiB "
                      f"(RAM {ram} - shared_buffers {mib(sb)} de {donde} - reserva {reserva})")
        (lineas if suma <= limite else rojos).append(suma_texto)
    if rojos:
        print(f"ROJO: {len(rojos)} fallo(s)")
        print("\n".join(rojos + lineas))
        return 1
    print(f"VERDE: {len(mapa)} unidades del manifiesto")
    print("\n".join(lineas))
    return 0


if __name__ == "__main__":
    raise SystemExit(comprueba(Path(os.environ.get("K131_ARBOL") or Path(__file__).resolve().parents[2])))

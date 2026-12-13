"""K127 · Los nueve ajustes recargables de 140 y cualquier reinicio pendiente."""

import os
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CONF = RAIZ / "deploy/140/postgresql/10-coinalyze-recarga.conf"
KB = {"kB": 1, "8kB": 8, "MB": 1024, "GB": 1024**2, "TB": 1024**3}
MS = {"ms": 1, "s": 1000, "min": 60000, "h": 3600000, "d": 86400000}
BOOL = {"on": True, "true": True, "off": False, "false": False}


def coincide(esperado, servido, unidad):
    if esperado.startswith("'") and esperado.endswith("'"):
        return esperado[1:-1] == servido
    if not unidad:
        return BOOL[esperado.lower()] == BOOL[servido.lower()]
    escala = KB if unidad in KB else MS
    # Sin sufijo rige la unidad de pg_settings, p. ej. ms para log_min_duration_statement.
    valor = re.fullmatch(r"(-?\d+)\s*([a-zA-Z]*)", esperado)
    if not valor:
        raise ValueError(f"valor ilegible en {CONF.name}: {esperado}")
    return int(valor[1]) * escala[valor[2] or unidad] == int(servido) * escala[unidad]


def comprueba():
    ajustes = {}
    for linea in CONF.read_text().splitlines():
        if linea.strip() and not linea.lstrip().startswith("#"):
            nombre, valor = linea.split("=", 1)
            ajustes[nombre.strip()] = valor.strip()
    if len(ajustes) != 9 or not all(re.fullmatch("[a-z_]+", n) for n in ajustes):
        raise ValueError(f"se esperaban nueve ajustes en {CONF.name}")

    canal = os.environ.get("K127_PRODSQL", RAIZ / "harness/bin/prodsql")
    nombres = ", ".join(f"'{n}'" for n in ajustes)
    sql = f"SELECT name, setting, unit, pending_restart FROM pg_settings WHERE name IN ({nombres}) OR pending_restart"
    r = subprocess.run([canal, sql], capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        raise ValueError(f"prodsql rc={r.returncode} sin medida de pg_settings")

    fallos = []
    for fila in r.stdout.splitlines():
        nombre, resto = fila.split("|", 1)
        servido, unidad, pendiente = resto.rsplit("|", 2)
        if pendiente in ("t", "true"):
            fallos.append(f"{nombre} pending_restart")
        elif pendiente not in ("f", "false"):
            raise ValueError("pending_restart ilegible")
        esperado = ajustes.pop(nombre, None)
        if esperado is not None and not coincide(esperado, servido, unidad):
            literal = f"{servido} {unidad}" if unidad else repr(servido)
            fallos.append(f"{nombre} esperado {esperado}, servido {literal}")
    if ajustes and not fallos:
        raise ValueError("faltan filas de pg_settings para " + ", ".join(ajustes))
    print("ROJO: " + "; ".join(fallos) if fallos else "VERDE: 9 ajustes iguales y ningun pending_restart")
    return int(bool(fallos))


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except (OSError, ValueError, KeyError) as error:
        print(f"SIN JUZGAR: {error}")
        raise SystemExit(2) from error

"""K127 · Configuración recargable, ajustes de reinicio y log del rol del bot en 140."""

import os
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CONF = RAIZ / "deploy/140/postgresql/10-coinalyze-recarga.conf"
REINICIO = CONF.with_name("20-coinalyze-reinicio.conf")
ROLES = RAIZ / "deploy/140/roles.sql"
BOT = "coinalyze-ai"
FILA_BOT = f"rol {BOT}"
ORDEN_BOT = "coin-op log-bot-calla --escribe (si no conoce el verbo, antes coin-op puerta-instala)"
# LOG-1: los ajustes de un rol o de una base mandan sobre conf.d y pg_settings solo enseña los de la sesión que
# pregunta. Se leen los que tocan al rol del bot y a todos (setrole 0): tiene que estar el suyo y ninguno más.
BOT_SQL = f"""SELECT '{FILA_BOT}', coalesce(string_agg(c, ' ' ORDER BY c), ''), NULL, false
FROM pg_db_role_setting s, unnest(s.setconfig) c
WHERE s.setrole IN (0, (SELECT oid FROM pg_roles WHERE rolname = '{BOT}'))
AND split_part(c, '=', 1) IN ('log_error_verbosity', 'log_parameter_max_length', 'log_parameter_max_length_on_error')"""
KB = {"B": 1 / 1024, "kB": 1, "8kB": 8, "MB": 1024, "GB": 1024**2, "TB": 1024**3}
MS = {"ms": 1, "s": 1000, "min": 60000, "h": 3600000, "d": 86400000}
BOOL = {"on": True, "true": True, "off": False, "false": False}


def coincide(esperado, servido, unidad):
    if esperado.startswith("'") and esperado.endswith("'"):
        return esperado[1:-1] == servido
    if not unidad:
        if esperado.lower() not in BOOL:
            return esperado == servido
        return BOOL[esperado.lower()] == BOOL[servido.lower()]
    escala = KB if unidad in KB else MS
    # Sin sufijo rige la unidad de pg_settings, p. ej. ms para log_min_duration_statement.
    valor = re.fullmatch(r"(-?\d+)\s*([a-zA-Z]*)", esperado)
    if not valor:
        raise ValueError(f"valor ilegible: {esperado}")
    return int(valor[1]) * escala[valor[2] or unidad] == int(servido) * escala[unidad]


def lee(fichero, cantidad):
    ajustes = {}
    for linea in fichero.read_text().splitlines():
        if linea.strip() and not linea.lstrip().startswith("#"):
            nombre, valor = linea.split("=", 1)
            ajustes[nombre.strip()] = valor.strip()
    if len(ajustes) != cantidad or not all(re.fullmatch("[a-z_.]+", n) for n in ajustes):
        raise ValueError(f"se esperaban {cantidad} ajustes en {fichero.name}")
    return ajustes


def del_bot():
    """El ajuste que roles.sql le pone al rol del bot, con la forma de setconfig."""
    puestos = re.findall(rf'^\s*ALTER ROLE "{BOT}" SET (\w+) = (\w+);$', ROLES.read_text(), re.MULTILINE)
    if len(puestos) != 1:
        raise ValueError(f"se esperaba 1 ajuste de {BOT} en {ROLES.name}")
    return f"'{puestos[0][0]}={puestos[0][1]}'"


def instalado():
    # pg_settings no distingue un fichero sin recargar de uno ausente.
    if "K127_PRODSQL" in os.environ and "K127_PROD" not in os.environ:
        raise ValueError("falta K127_PROD en el banco de pruebas")
    canal = os.environ.get("K127_PROD", RAIZ / "harness/bin/prod")
    ruta = f"/etc/postgresql/17/main/conf.d/{REINICIO.name}"
    orden = f"if test -f {ruta}; then echo instalado; elif test ! -e {ruta}; then echo ausente; fi"
    r = subprocess.run([canal, orden], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() not in ("instalado", "ausente"):
        raise ValueError(f"sin medida de {REINICIO.name}")
    return r.stdout.strip() == "instalado"


def precargada(canal):
    r = subprocess.run([canal, "SELECT 1 FROM pg_stat_statements LIMIT 1"], capture_output=True, text=True)
    if not r.returncode and r.stdout.strip() == "1":
        return True
    error = r'ERROR: +pg_stat_statements must be loaded via ("?)shared_preload_libraries\1$'
    if r.returncode and re.search(error, r.stderr, re.MULTILINE):
        return False
    raise ValueError(f"prodsql rc={r.returncode} sin medida de pg_stat_statements")


def comprueba():
    recarga = lee(CONF, 12)
    reinicio = lee(REINICIO, 4)
    presente = instalado()
    canal = os.environ.get("K127_PRODSQL", RAIZ / "harness/bin/prodsql")
    nombres = ", ".join(f"'{n}'" for n in recarga | reinicio)
    sql = (f"SELECT name, setting, unit, pending_restart FROM pg_settings WHERE name IN ({nombres}) OR pending_restart"
           f" UNION ALL {BOT_SQL}")
    recarga[FILA_BOT] = del_bot()
    r = subprocess.run([canal, sql], capture_output=True, text=True)
    if r.returncode or not r.stdout.strip():
        raise ValueError(f"prodsql rc={r.returncode} sin medida de pg_settings")

    fallos = []
    falta_bot = False
    pendientes = set()
    for fila in r.stdout.splitlines():
        nombre, resto = fila.split("|", 1)
        servido, unidad, pendiente = resto.rsplit("|", 2)
        if pendiente in ("t", "true"):
            if nombre in reinicio:
                pendientes.add(nombre)
                continue
            fallos.append(f"{nombre} pending_restart")
        elif pendiente not in ("f", "false"):
            raise ValueError("pending_restart ilegible")
        esperado = recarga.pop(nombre, None)
        if presente and nombre in reinicio:
            esperado = reinicio.pop(nombre)
        if esperado is not None and not coincide(esperado, servido, unidad):
            literal = f"{servido} {unidad}" if unidad else repr(servido)
            fallos.append(f"{nombre} esperado {esperado}, servido {literal}")
            falta_bot = falta_bot or (nombre == FILA_BOT and esperado.strip("'") not in servido.split())
    if recarga and not fallos:
        raise ValueError("faltan filas de pg_settings para " + ", ".join(recarga))
    if presente:
        # pg_settings puede ocultar tanto el valor como su pending_restart al rol de lectura.
        precarga = "shared_preload_libraries"
        if precarga in reinicio and precarga not in pendientes:
            del reinicio[precarga]
            if not precargada(canal):
                if pendientes:
                    pendientes.add(precarga)
                else:
                    fallos.append("shared_preload_libraries no servido (pg_stat_statements sin precargar)")
        # Los GUC de la extensión aparecen al precargar la biblioteca por primera vez.
        for nombre in sorted(reinicio.keys() - pendientes):
            if nombre.startswith("pg_stat_statements.") and precarga in pendientes:
                continue
            fallos.append(f"{nombre} no servido")
    if fallos:
        # LOG-1-R: el rol solo se cambia por la puerta de 140; si alli aun no conoce el verbo, antes hay que instalarla.
        orden = f"; en 140, como root: {ORDEN_BOT}" if falta_bot else ""
        print("ROJO: " + "; ".join(fallos) + orden)
        return 1
    if not presente:
        print(f"AMBAR: {REINICIO.name} sin instalar")
    elif pendientes:
        print(f"AMBAR: {REINICIO.name} pendiente de reinicio ({', '.join(sorted(pendientes))})")
    else:
        print("VERDE: 12 ajustes recargables, 4 de reinicio y el log del rol del bot iguales y ningun pending_restart")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except (OSError, ValueError, KeyError) as error:
        print(f"SIN JUZGAR: {error}")
        raise SystemExit(2) from error

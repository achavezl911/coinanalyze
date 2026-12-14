"""K129 · Compara el código de cada servicio vivo con el de current, incluso tras varios parciales."""

import os
import re
import subprocess
from functools import cache
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
CURRENT = "/opt/coinalyze/current"
RELEASES = "/opt/coinalyze/releases"
ENTRY = {
    "coinalyze-api": "app.api",
    "coinalyze-ingest": "app.ingest",
    "coinalyze-ws": "app.ws_collector",
    "coinalyze-scalp": "app.scalp_collector",
    "coinalyze-daily": "app.daily_agg",
    "coinalyze-orderflow": "app.orderflow",
    "coinalyze-libro": "app.libro",
    "coinalyze-bot": "app.bot",
    "coinalyze-derivados": "app.derivados",
}
# Antes del primer despliegue la clave aún no existe y ->> devuelve NULL.
SQL = """SELECT service, to_jsonb(h)->>'release', updated_at < now() - interval '90 minutes'
         FROM pipeline_heartbeat h ORDER BY service"""


def lee(canal, consulta):
    mando = os.environ.get(f"K129_{canal.upper()}", BIN / canal)
    r = subprocess.run([mando, consulta], capture_output=True, text=True)
    if r.returncode:
        raise ValueError(f"{canal} rc={r.returncode}")
    return r.stdout.strip()


@cache
def decide(unidad, release):
    # Solo nombres de ENTRY y un componente de ruta seguro llegan al intérprete remoto.
    if unidad not in ENTRY:
        return "AMBAR", "sin unidad"
    if release == "desconocido" or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", release):
        return "AMBAR", "sin release válido"
    ruta = f"{RELEASES}/{release}"
    try:
        salida = lee("prod", f"if test -d {ruta}; then "
                     f"python3 -I {CURRENT}/scripts/cierre_imports.py decide {CURRENT} "
                     f"{unidad}={ENTRY[unidad]}={ruta}; else echo AUSENTE; fi")
    except (OSError, ValueError):
        return "AMBAR", "error de decide"
    if salida == "AUSENTE":
        return "ROJO", "release ausente"
    campos = salida.split()
    if "\n" not in salida and len(campos) >= 2 and campos[0] == unidad:
        if campos[1] == "keep":
            return "VERDE", "keep"
        if campos[1] == "restart":
            return "ROJO", "restart"
    return "AMBAR", "error de decide"


def comprueba():
    ruta = Path(lee("prod", f"readlink -f {CURRENT}"))
    if ruta.parent != Path(RELEASES):
        raise ValueError("current fuera de releases")
    actual = ruta.name
    # Tras volver atrás, un UPDATE antiguo conserva el SHA que dejó el release nuevo.
    marca = r"^[[:space:]]*release[[:space:]]*=[[:space:]]*EXCLUDED[.]release([[:space:],]|$)"
    if not int(lee("prod", f"grep -Eic '{marca}' {CURRENT}/app/db.py || test $? = 1")):
        print(f"NO MEDIDO C={actual[:8]} el release actual no escribe release")
        return 2
    vivos = {}
    rancios = 0
    for fila in lee("prodsql", SQL).splitlines():
        servicio, release, rancio = fila.split("|")
        if rancio == "t":
            rancios += 1
        elif rancio == "f":
            vivos[servicio] = release
        else:
            raise ValueError("edad de latido ilegible")

    al_dia = atras = 0
    avisos = []
    if not any(vivos.values()):
        print(f"NO MEDIDO C={actual[:8]} al_dia=0 atras_a_proposito=0 rancios={rancios}")
        return 2

    estado, rc = "VERDE", 0
    for servicio, release in vivos.items():
        if release == actual:
            al_dia += 1
            continue
        unidad = "coinalyze-" + servicio.partition(":")[0].partition("-")[0]
        color, motivo = decide(unidad, release)
        if color == "VERDE":
            atras += 1
            continue
        avisos.append(f"{color} {servicio}={release or 'NULL'} ({motivo})")
        if color == "ROJO":
            estado, rc = "ROJO", 1
        elif estado == "VERDE":
            estado = "AMBAR:"
    print(f"{estado} C={actual[:8]} al_dia={al_dia} atras_a_proposito={atras} rancios={rancios}", *avisos)
    return rc


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except (OSError, ValueError) as error:
        print(f"NO MEDIDO {error}")
        raise SystemExit(2) from error

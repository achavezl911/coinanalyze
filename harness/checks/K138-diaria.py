"""El juicio de K138 (lo que mira, en K138-la-cinta-de-cada-dia.sh). La ultima linea empieza por «K138 »."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta

REPO = os.environ.get("K138_REPO") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [REPO, os.path.join(REPO, "scripts")]
import orderflow_diaria as D  # noqa: E402
import orderflow_repone as R  # noqa: E402

VIGIA_S = 900                          # la vigia pasa cada 5 min: mas vieja, lo que dice no es de ahora
MAX_H = 30
VIGIA_SQL = "SELECT json_build_object('ts', ts, 'mira', estado ? 'cinta', 'cinta', estado->'cinta') FROM bot_estado WHERE clave = 'vigia'"


class SinMedir(Exception):
    pass


def de_la_base(sql: str) -> list[str]:
    if os.environ.get("K138_SUJETO", "produccion") == "local":
        orden, entorno = ["psql", "-X", "-At", "-F|", "-v", "ON_ERROR_STOP=1", os.environ["K138_BASE"], "-c", sql], dict(os.environ)
    else:
        orden, entorno = [os.path.join(os.environ["K138_HARNESS"], "bin/prodsql"), sql], {**os.environ, "TODO": "1"}
    r = subprocess.run(orden, capture_output=True, text=True, timeout=120, env=entorno)
    if r.returncode:
        raise SinMedir(f"la base no contesta: {(r.stderr or r.stdout).strip()[:120]}")
    return [x for x in r.stdout.splitlines() if x]


def hora(x: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(x)).astimezone(UTC)
    except ValueError:
        return None


def juzga(ahora: datetime) -> tuple[list[str], str]:
    """(lo rojo, el resumen)."""
    filas = de_la_base(VIGIA_SQL)
    if not filas:
        raise SinMedir("la vigia de 140 no ha publicado nunca")
    f = json.loads(filas[0])
    visto = hora(f["ts"])
    if visto is None or (ahora - visto).total_seconds() > VIGIA_S:
        raise SinMedir(f"la vigia de 140 no publica desde {f['ts']}")
    if not f["mira"]:
        raise SinMedir("la vigia de 140 es de un release que no mira la corrida diaria")
    c = f["cinta"]
    if c is None:
        raise SinMedir("la vigia no puede leer el interruptor de la corrida diaria")
    if not c.get("encendida"):
        return [], "la corrida diaria esta apagada: no hay nada que juzgar"
    encendida, desde, ts = hora(c["encendida"]), hora(c.get("desde")), hora(c.get("ts"))
    if encendida is None or desde is None:
        raise SinMedir("el interruptor de la corrida diaria no se entiende")
    rojos = []
    if ahora - max(ts or encendida, encendida) > timedelta(hours=MAX_H):
        rojos.append(f"encendida desde {encendida:%Y-%m-%dT%H:%MZ} y " + (f"sin acabar una corrida desde {ts:%Y-%m-%dT%H:%MZ}" if ts else
                                                                         "no ha acabado ninguna corrida"))
    # los atascados se cuentan aqui, en la base: el latido solo dice que fichero no habia salido
    sin_fichero, hasta, n = set(c.get("sin_fichero") or []), ahora - D.ATASCO, 0
    if (a := max(desde, ahora - D.MEMORIA)) < hasta:
        for venue, activo, dia, k in (x.split("|") for x in de_la_base(D.atascados_sql(a, hasta))):
            if date.fromisoformat(dia) < R._dia_de(hasta, venue):
                n += int(k)
                rojos.append(f"{venue} {activo} {dia}: {k} minutos cortos " + ("sin que su fichero saliera en los tres dias que se pide"
                             if f"{venue}/{activo}/{dia}" in sin_fichero else "con su fichero publicado"))
    return rojos, f"ultima corrida {c.get('ts') or 'ninguna'}; {n} minutos cortos de hace mas de {D.ATASCO // timedelta(hours=1)} h"


def main() -> int:
    ahora = datetime.fromisoformat(a) if (a := os.environ.get("K138_AHORA")) else datetime.now(UTC)
    try:
        rojos, resumen = juzga(ahora)
    except (SinMedir, subprocess.TimeoutExpired) as e:
        print(f"K138 NO MEDIDO: {e}")
        return 2
    for x in rojos:
        print(f"ROJO  {x}")
    print(f"K138 {'ROJO' if rojos else 'VERDE'}: {resumen}")
    return 1 if rojos else 0


if __name__ == "__main__":
    sys.exit(main())

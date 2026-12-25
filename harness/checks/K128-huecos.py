"""K128 · Huecos en los colectores que siguieron vivos durante el último despliegue parcial."""

import json
import os
import subprocess
from collections import Counter
from datetime import UTC, datetime, timedelta
from math import exp
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
FEEDS = ("orderflow", "libro")
# El despliegue puede cargar CPU e IO mientras corre, con cinco minutos de holgura tras la marca.
ANTES = timedelta(minutes=10)
DESPUES = timedelta(minutes=5)
BASE = timedelta(hours=24)
P_FONDO = 0.05
MIN_VENUES = 3
MARGEN = timedelta(minutes=2)


class SinOcasion(Exception):
    """No hay despliegue que juzgar: se midio todo lo que habia y no hay sujeto. Empieza la linea, y el aviso de los checks que
    llevan noches sin medir (tools/vigia143.py, sin_medir) no lo cuenta."""


def lee(canal, consulta):
    mando = os.environ.get(f"K128_{canal.upper()}", BIN / canal)
    # La consulta con la base de 24 horas puede superar el corte de 8000 bytes de prodsql.
    env = dict(os.environ, TODO="1") if canal == "prodsql" else None
    r = subprocess.run([mando, consulta], capture_output=True, text=True, env=env)
    if r.returncode:
        raise ValueError(f"{canal} rc={r.returncode}")
    return r.stdout.strip()


def agrupamientos(filas):
    """Toma el primer margen que alcanza el umbral y consume todas sus filas una sola vez."""
    i = 0
    while i < len(filas):
        fin = filas[i][0] + MARGEN
        j = i
        venues = {}
        while j < len(filas) and filas[j][0] <= fin:
            _, venue, tipo = filas[j]
            venues[venue] = tipo
            j += 1
        if len(venues) >= MIN_VENUES:
            yield venues, j - i
            i = j
        else:
            i += 1


def comprueba():
    doc = json.loads(lee("prod", "cat /var/lib/coinalyze/ultimo-despliegue.json"))
    if not isinstance(doc, dict) or "camino" not in doc:
        raise ValueError("último despliegue sin camino")
    if doc["camino"] != "parcial" and doc.get("resultado") == "ok":
        raise SinOcasion(f"el ultimo despliegue (camino={doc['camino']}) lo reinicio todo; hace falta uno que deje vivo a orderflow o a libro")
    if doc["camino"] != "parcial" or doc.get("resultado") != "ok":
        raise ValueError(f"camino={doc['camino']} resultado={doc.get('resultado')}")
    unidades = doc.get("reiniciadas")
    if not isinstance(unidades, list) or not all(isinstance(u, str) for u in unidades):
        raise ValueError("lista de reiniciadas inválida")
    vivos = [feed for feed in FEEDS if f"coinalyze-{feed}" not in unidades]
    if not vivos:
        raise SinOcasion("el ultimo despliegue reinicio ambos colectores; hace falta uno que deje vivo a orderflow o a libro")

    ts = datetime.fromisoformat(doc["ts"])
    ahora = datetime.now(UTC)
    if ts < ahora - timedelta(days=7):
        raise SinOcasion("el ultimo despliegue es de hace más de 7 días y sus huecos ya no se juzgan")
    desde, hasta = ts - ANTES, ts + timedelta(minutes=30)
    if hasta > ahora:
        raise ValueError(f"ventana abierta hasta {hasta.isoformat()}")

    feeds = ", ".join(f"'{feed}'" for feed in vivos)
    filas = lee("prodsql", f"""SELECT feed, exchange, start_ts, evidence_type FROM data_gap
        WHERE feed IN ({feeds})
          AND start_ts BETWEEN '{(desde - BASE).isoformat()}' AND '{hasta.isoformat()}'
        ORDER BY feed, start_ts, exchange""")
    base = {feed: [] for feed in vivos}
    ventana = {feed: [] for feed in vivos}
    for fila in filas.splitlines():
        feed, venue, inicio, tipo = fila.split("|")
        if feed not in vivos or not venue or not tipo:
            raise ValueError("fila de data_gap inválida")
        instante = datetime.fromisoformat(inicio)
        destino = base if instante < desde else ventana
        destino[feed].append((instante, venue, tipo))

    n24 = {feed: sum(1 for _ in agrupamientos(base[feed])) for feed in vivos}
    fraccion = (ANTES + DESPUES) / BASE
    ambar = None
    for feed in vivos:
        cercanas = [fila for fila in ventana[feed] if fila[0] <= ts + DESPUES]
        primero = next(agrupamientos(cercanas), None)
        if primero is None:
            continue
        grupo, total = primero
        p = 1 - exp(-n24[feed] * fraccion)
        cuentas = Counter(grupo.values())
        resumen = ", ".join(f"{feed}|{evidencia}|{n}" for evidencia, n in cuentas.items())
        detalle = ", ".join(f"{v}/{feed}" for v in grupo)
        alcance = f"base 24 h {n24[feed]} (p={p:.2f}) · {len(grupo)} venues, {total} filas · {resumen} · {detalle}"
        if p < P_FONDO:
            print(f"ROJO: {alcance}")
            return 1
        ambar = alcance
    if ambar:
        print(f"AMBAR: agrupamiento no atribuible: {ambar}")
        return 0

    huecos = sum(map(len, ventana.values()))
    detalle = ", ".join(dict.fromkeys(f"{v}/{feed}" for feed in vivos for _, v, _ in ventana[feed]))
    anterior = ", ".join(f"{feed}={len(base[feed])}" for feed in vivos)
    grupos = ", ".join(f"{feed}={n}" for feed, n in n24.items())
    print(f"VERDE: {huecos} de fondo: {detalle or 'ninguno'} · base 24 h: {anterior} · "
          f"agrupamientos 24 h: {grupos} · {doc['ts']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except SinOcasion as error:
        print(f"SIN OCASION: {error}")
        raise SystemExit(2) from error
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"SIN JUZGAR: {error}")
        raise SystemExit(2) from error

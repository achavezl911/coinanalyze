"""K128 · Huecos en los colectores que siguieron vivos durante el último despliegue parcial."""

import json
import os
import subprocess
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
FEEDS = ("orderflow", "libro")
# Una parada del colector afecta a varios venues casi a la vez, a diferencia de los cortes de fondo.
MIN_VENUES = 3
MARGEN = timedelta(minutes=2)


def lee(canal, consulta):
    mando = os.environ.get(f"K128_{canal.upper()}", BIN / canal)
    # La ventana de 40 minutos puede superar el corte de 8000 bytes de prodsql.
    env = dict(os.environ, TODO="1") if canal == "prodsql" else None
    r = subprocess.run([mando, consulta], capture_output=True, text=True, env=env)
    if r.returncode:
        raise ValueError(f"{canal} rc={r.returncode}")
    return r.stdout.strip()


def comprueba():
    doc = json.loads(lee("prod", "cat /var/lib/coinalyze/ultimo-despliegue.json"))
    if not isinstance(doc, dict) or "camino" not in doc:
        raise ValueError("último despliegue sin camino")
    if doc["camino"] != "parcial" or doc.get("resultado") != "ok":
        raise ValueError(f"camino={doc['camino']} resultado={doc.get('resultado')}")
    unidades = doc.get("reiniciadas")
    if not isinstance(unidades, list) or not all(isinstance(u, str) for u in unidades):
        raise ValueError("lista de reiniciadas inválida")
    vivos = [feed for feed in FEEDS if f"coinalyze-{feed}" not in unidades]
    if not vivos:
        raise ValueError("se reiniciaron ambos colectores")

    ts = datetime.fromisoformat(doc["ts"])
    ahora = datetime.now(UTC)
    if ts < ahora - timedelta(days=7):
        raise ValueError("despliegue de hace más de 7 días")
    desde, hasta = ts - timedelta(minutes=10), ts + timedelta(minutes=30)
    if hasta > ahora:
        raise ValueError(f"ventana abierta hasta {hasta.isoformat()}")

    feeds = ", ".join(f"'{feed}'" for feed in vivos)
    filas = lee("prodsql", f"""SELECT feed, exchange, start_ts, evidence_type FROM data_gap
        WHERE feed IN ({feeds})
          AND start_ts BETWEEN '{desde.isoformat()}' AND '{hasta.isoformat()}'
        ORDER BY feed, start_ts, exchange""")
    ultimos = {feed: {} for feed in vivos}
    huecos = 0
    for fila in filas.splitlines():
        feed, venue, inicio, tipo = fila.split("|")
        if feed not in vivos or not venue or not tipo:
            raise ValueError("fila de data_gap inválida")
        instante = datetime.fromisoformat(inicio)
        huecos += 1
        ultimos[feed][venue] = (instante, tipo)
        grupo = {v: evidencia for v, (t, evidencia) in ultimos[feed].items() if instante - t <= MARGEN}
        if len(grupo) >= MIN_VENUES:
            cuentas = Counter(grupo.values())
            resumen = ", ".join(f"{feed}|{evidencia}|{n}" for evidencia, n in cuentas.items())
            detalle = ", ".join(f"{v}/{feed}" for v in grupo)
            print(f"ROJO: {resumen} · {detalle}")
            return 1

    detalle = ", ".join(f"{venue}/{feed}" for feed in vivos for venue in ultimos[feed])
    base = dict.fromkeys(vivos, 0)
    filas = lee("prodsql", f"""SELECT feed, count(*) FROM data_gap
        WHERE feed IN ({feeds})
          AND start_ts >= '{(desde - timedelta(hours=24)).isoformat()}'
          AND start_ts < '{desde.isoformat()}' GROUP BY feed""")
    for fila in filas.splitlines():
        feed, cuenta = fila.split("|")
        if feed not in vivos or int(cuenta) <= 0:
            raise ValueError("base de data_gap inválida")
        base[feed] = int(cuenta)
    anterior = ", ".join(f"{feed}={n}" for feed, n in base.items())
    print(f"VERDE: {huecos} de fondo: {detalle or 'ninguno'} · base 24 h: {anterior} · {doc['ts']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"SIN JUZGAR: {error}")
        raise SystemExit(2) from error

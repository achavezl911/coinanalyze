"""K128 · Huecos en los colectores que siguieron vivos durante el último despliegue parcial."""

import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / "bin"
FEEDS = ("orderflow", "libro")


def lee(canal, consulta):
    mando = os.environ.get(f"K128_{canal.upper()}", BIN / canal)
    r = subprocess.run([mando, consulta], capture_output=True, text=True)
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

    filas = lee("prodsql", f"""SELECT feed, evidence_type, count(*) FROM data_gap
        WHERE feed IN ('orderflow', 'libro')
          AND start_ts BETWEEN '{desde.isoformat()}' AND '{hasta.isoformat()}'
        GROUP BY feed, evidence_type ORDER BY feed, evidence_type""")
    huecos = []
    for fila in filas.splitlines():
        feed, tipo, cuenta = fila.split("|")
        if feed not in FEEDS or not tipo or int(cuenta) <= 0:
            raise ValueError("fila de data_gap inválida")
        if feed in vivos:
            huecos.append(fila)
    if huecos:
        print("ROJO: " + ", ".join(huecos))
        return 1
    print(f"VERDE: 0 huecos en {', '.join(vivos)} para el despliegue de {doc['ts']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(comprueba())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"SIN JUZGAR: {error}")
        raise SystemExit(2) from error

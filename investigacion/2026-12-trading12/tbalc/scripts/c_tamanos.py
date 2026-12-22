"""Lo que cuesta cada mapa: filas y tamano al dia de la tabla que lo alimenta (muestra de produccion del 2026-12-14) y lo que pesa
la respuesta de un dia de BTC (la de los prototipos). Solo recuentos; no mide tiempos de produccion."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import duckdb
from lib import DATOS, escribe_tsv

MUESTRA = Path("/home/impl/muestra-mercado/actual")
# tabla: (dias de la muestra, mapa que alimenta, dias que se guardan, campo de mapas.json)
TABLAS = {"libro_foto": (0.25, "ordenes en espera (reciente)", 3, "libro"),
          "orderflow_celda": (0.25, "volumen ejecutado (minutos)", 30, "ejecutado"),
          "orderflow_celda_hora": (3, "volumen ejecutado (horas)", 400, "ejecutado"),
          "liquidations_realtime": (7, "liquidaciones reales", 400, "liquidaciones"),
          "orderflow_orden": (7, "ordenes grandes", 400, "ordenes"),
          "orderflow_minuto": (7, "inventario estimado (de aqui sale)", 400, "inventario")}


def main() -> None:
    con = duckdb.connect()
    js = json.loads((DATOS / "mapas.json").read_text())
    out = []
    for t, (dias, mapa, guarda, campo) in TABLAS.items():
        f = MUESTRA / f"{t}.csv.gz"
        n, btc = con.execute(f"SELECT count(*), count(*) FILTER (WHERE symbol LIKE 'BTC%') FROM read_csv('{f}', header=true, all_varchar=true)").fetchone()
        out.append({"tabla": t, "mapa": mapa, "dias_que_se_guardan": guarda, "filas_dia": round(n / dias), "filas_dia_btc": round(btc / dias),
                    "mb_dia_comprimido": f.stat().st_size / dias / 1e6, "respuesta_kb_comprimida": len(gzip.compress(json.dumps(js[campo]).encode())) / 1e3})
    # libro_minuto no esta en la muestra: una fila por minuto, bolsa y moneda por definicion (sql/schema.sql:3815)
    out.insert(1, {"tabla": "libro_minuto", "mapa": "ordenes en espera (400 dias)", "dias_que_se_guardan": 400, "filas_dia": 1440 * 9 * 3, "filas_dia_btc": 1440 * 9,
                   "mb_dia_comprimido": out[0]["mb_dia_comprimido"] / out[0]["filas_dia"] * 1440 * 27, "respuesta_kb_comprimida": out[0]["respuesta_kb_comprimida"]})
    escribe_tsv("C_TAMANOS.tsv", out)
    # mapas/4-ordenes-grandes.png dice que ese dia no hubo huecos: segundos oidos por bolsa el 13 de diciembre en Ciudad de Mexico
    f = MUESTRA / "orderflow_cobertura.csv.gz"
    for x in con.execute(f"SELECT venue, round(100.0 * sum(segundos) / 86400, 2) FROM read_csv('{f}', header=true) WHERE symbol = 'BTC' AND ts >= '2026-12-13 06:00:00+00' "
                         "AND ts < '2026-12-14 06:00:00+00' GROUP BY 1 ORDER BY 1").fetchall():
        print("cobertura del mapa 4:", *x, "% de los segundos oidos")
    for x in out:
        print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in x.items()})


if __name__ == "__main__":
    main()

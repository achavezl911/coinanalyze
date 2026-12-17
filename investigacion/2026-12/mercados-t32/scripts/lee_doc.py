"""Imprime ESQUEMA.md entero y las filas de velas de series.tsv (lectura de documentacion; no mide nada)."""
import sys

modo = sys.argv[1] if len(sys.argv) > 1 else "esquema"
if modo == "esquema":
    print(open("/datos/derivados/v2/ESQUEMA.md", encoding="utf-8").read())
elif modo == "series":
    filas = open("/datos/derivados/v2/_informe/series.tsv", encoding="utf-8").read().splitlines()
    print(filas[0])
    for f in filas[1:]:
        if "velas" in f:
            print(f[:400])
elif modo == "parquet":
    import duckdb
    con = duckdb.connect()
    for tabla in ("velas_1m", "velas_1h"):
        ruta = f"/datos/derivados/v2/{tabla}/bolsa=bybit/mercado=perpetuo/simbolo=BTC/mes=2022-06/datos.parquet"
        print(con.execute(f"DESCRIBE SELECT * FROM read_parquet('{ruta}')").fetchall())
        print(con.execute(f"SELECT * FROM read_parquet('{ruta}') LIMIT 3").fetchall())

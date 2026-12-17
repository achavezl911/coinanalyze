# T26 · preparacion: basis de 1 min SINCRONO (D1) por bolsa y simbolo, a la carpeta privada.
# Salida: basis_1m_<bolsa>_<simbolo>.parquet (t = inicio del minuto en s, b = basis en pb) y cobertura.csv.
import os
import duckdb

RAIZ = '/datos/derivados/v2/velas_1m'
SAL = '/datos/investigacion/fable-1216/t26'
os.makedirs(SAL, exist_ok=True)
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'")
PARES = [('binance', 'BTC', None), ('binance', 'ETH', None), ('binance', 'SOL', None),
         ('bybit', 'BTC', '2023-01'), ('okx', 'BTC', '2023-01')]
filas = []
for bolsa, sim, desde in PARES:
    def rel(mercado):
        f = f"read_parquet('{RAIZ}/bolsa={bolsa}/mercado={mercado}/simbolo={sim}/mes=*/datos.parquet', hive_partitioning=1)"
        w = f" WHERE mes >= '{desde}'" if desde else ''
        return f"(SELECT epoch(ts)::BIGINT AS t, cierre FROM {f}{w})"
    con.execute(f"CREATE OR REPLACE TEMP TABLE p AS SELECT * FROM {rel('perpetuo')}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE s AS SELECT * FROM {rel('spot')}")
    dest = f"{SAL}/basis_1m_{bolsa}_{sim}.parquet"
    con.execute(f"""COPY (SELECT p.t AS t, (p.cierre / s.cierre - 1) * 1e4 AS b FROM p JOIN s USING (t)
                    WHERE p.cierre IS NOT NULL AND s.cierre IS NOT NULL AND s.cierre > 0 AND p.cierre > 0 ORDER BY t)
                    TO '{dest}' (FORMAT PARQUET)""")
    r = con.execute(f"""
        WITH a AS (SELECT year(to_timestamp(t)) AS y, count(*) FILTER (WHERE cierre IS NOT NULL) AS n, count(*) AS f,
                          count(DISTINCT t) AS u FROM p GROUP BY 1),
             c AS (SELECT year(to_timestamp(t)) AS y, count(*) FILTER (WHERE cierre IS NOT NULL) AS n FROM s GROUP BY 1),
             d AS (SELECT year(to_timestamp(t)) AS y, count(*) AS n, count(DISTINCT t) AS u FROM read_parquet('{dest}') GROUP BY 1)
        SELECT a.y, a.f, a.u, a.n, c.n, d.n, d.u FROM a LEFT JOIN c USING (y) LEFT JOIN d USING (y) ORDER BY 1""").fetchall()
    for y, f, u, npe, nsp, nsy, usy in r:
        filas.append((bolsa, sim, y, f, u, npe, nsp, nsy, usy))
    tot = [sum(x[i] or 0 for x in r) for i in (1, 2, 3, 4, 5, 6)]
    print(bolsa, sim, 'filas_perp', tot[0], 'ts_unicos', tot[1], 'perp_operado', tot[2], 'spot_operado', tot[3],
          'sincronos', tot[4], 'sincronos_unicos', tot[5])
with open(f'{SAL}/cobertura.csv', 'w') as fh:
    fh.write('bolsa,simbolo,ano,filas_perp,ts_unicos_perp,min_perp_operado,min_spot_operado,min_sincronos,sincronos_unicos\n')
    for x in filas:
        fh.write(','.join(str(v) for v in x) + '\n')
print('ok')

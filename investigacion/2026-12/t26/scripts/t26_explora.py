# T26 · exploracion de FORMATO (no mide nada): esquema, columnas y cobertura.
import glob, io, os, re, zipfile
import duckdb

txt = open('/datos/derivados/v2/ESQUEMA.md', encoding='utf-8').read().split('\n')
for i, l in enumerate(txt):
    if re.search(r'velas_1m|cierre|funding_tasa|funding_ts|conocido_ts|ts_min|\bts\b', l):
        print(i, l[:260])
        if i > 400:
            break
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='10GB'")
p = '/datos/derivados/v2/velas_1m/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-03/datos.parquet'
print(con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall())
print(con.execute(f"SELECT * FROM read_parquet('{p}') LIMIT 2").fetchall())
for b in ('binance', 'bybit', 'okx'):
    for m in ('perpetuo', 'spot'):
        for s in ('BTC', 'ETH', 'SOL'):
            d = sorted(glob.glob(f'/datos/derivados/v2/velas_1m/bolsa={b}/mercado={m}/simbolo={s}/mes=*'))
            print(b, m, s, len(d), os.path.basename(d[0]) if d else None, os.path.basename(d[-1]) if d else None)
for pat in ('/datos/externo/binance-vision/premium/BTCUSDT-5m-*.zip', '/datos/externo/binance-vision/funding/*-fundingRate-*.zip'):
    fs = sorted(glob.glob(pat))
    print(pat, len(fs), [os.path.basename(f) for f in fs[:2]], os.path.basename(fs[-1]) if fs else None)
    for f in (fs[0], fs[-1]):
        z = zipfile.ZipFile(f)
        print(f, io.TextIOWrapper(z.open(z.namelist()[0])).read(300).split('\n')[:3])
print(sorted(set(os.path.basename(f).split('-')[0] for f in glob.glob('/datos/externo/binance-vision/funding/*.zip'))))
print(os.path.isdir('/datos/investigacion/fable-1216/t26'))

"""Contraste del principal para T41 (cifra clave 2 de t41/RESULTADOS.md): Binance perpetuo BTC, 2024, grupos de 1 ms >= 1 M USD.
Codigo propio sobre /datos/derivados/v2; no lee salidas del modulo. (La cifra clave 1 esta en contrastes.py t41.)"""
import duckdb

V2 = "/datos/derivados/v2"
con = duckdb.connect()
con.execute("SET threads=4; SET memory_limit='8GB'; SET TimeZone='UTC'")
SERIE = "bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-*/datos.parquet"
n, usd, dias = con.execute(f"""SELECT count(*), sum(usd), count(DISTINCT (ts_ms // 86400000)) FROM read_parquet('{V2}/grandes/{SERIE}')
    WHERE tipo = 'grupo_1ms' AND usd >= 1000000""").fetchall()[0]
vol, horas = con.execute(f"SELECT sum(volumen_usd), count(*) FROM read_parquet('{V2}/velas_1h/{SERIE}')").fetchall()[0]
print(f"t41 · Binance perpetuo BTC 2024, grupos de 1 ms >= 1 M USD: {n} ({n / 366:.1f} por dia, {dias} dias) = {100 * usd / vol:.2f} % del volumen de velas_1h "
      f"({vol / 1e9:.1f} mil M USD en {horas} horas)")

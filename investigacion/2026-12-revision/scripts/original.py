"""Referencia numérica de los guiones históricos permitidos, aislada en privado."""
import os,sys
from pathlib import Path
P=Path('/home/revisor/privado')
I=next(Path('/home/revisor/insumos').glob('*-1216'))
G=next(I.glob('guiones-*'))
os.chdir(P)
sys.argv=['original','BTCUSDT','ETHUSDT','SOLUSDT']
for name in ('har','s5','m1','m2','m2b','m2c'):
    src=(G/(name+'.py')).read_text()
    if name in ('har','s5'):
        src=src.replace(next(x for x in src.splitlines() if x.startswith('D=')),"D='/datos/externo/binance-vision/klines/'")
    if name in ('m2b','m2c'):
        src=src.replace("open('m2.py')",f"open('{G}/m2.py')")
    print(name,flush=True)
    exec(compile(src,name,'exec'),{})

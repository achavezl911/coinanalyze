"""Imprime un trozo de una tabla de resultados: ver.py <tsv> <consulta pandas o -> <columnas separadas por coma o ->"""
import sys

import pandas as pd

pd.set_option("display.width", 320)
pd.set_option("display.max_columns", 40)
pd.set_option("display.max_rows", 400)
t = pd.read_csv(sys.argv[1], sep="\t")
if sys.argv[2] != "-":
    t = t.query(sys.argv[2])
if sys.argv[3] != "-":
    t = t[sys.argv[3].split(",")]
print(t.to_string(index=False, float_format=lambda x: f"{x:.4g}"))

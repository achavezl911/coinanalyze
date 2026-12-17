"""Compone t41/HIPOTESIS.tsv: las filas de resultados/HIPOTESIS.tsv (corrida final) + exploratorias y descartadas."""
import pandas as pd

T = "/home/impl/wt-fable-investigacion/investigacion/2026-12/t41"
h = pd.read_csv(f"{T}/resultados/HIPOTESIS.tsv", sep="\t", dtype=str, keep_default_na=False)
sin = h["valor"].isin(["", "nan", "NaN"])
h.loc[sin, ["p_bruta", "p_holm"]] = ""
h.loc[sin, "decision"] = "NO MEDIBLE"
h.loc[sin, "nota"] = ("ninguna serie llega a 180 dias con las 24 horas medibles (umbral >= 50.000 USD, suelo de `grandes`); "
                      "cuenta en el total de la familia (Holm sobre 12) con p = 1")
cols = list(h.columns)


def fila(i, fam, hip, var, mu, n, est, val, dec, nota):
    return dict(zip(cols, [i, "t41", fam, hip, var, mu, n, est, val, "", "", "", "", dec, "no", nota]))


extra = [
    fila("T41-X-01", "exploratoria", "reproduce el estudio previo (A1/A2, E24): >= 1 M por dia, S y M", "Binance perpetuo BTC 2022-10..2023-03 por mes",
         "ajuste (ventana del estudio previo)", "6 meses", "rango mensual de eventos/dia S; M; % vol S; M",
         "S 81-407; M 156-915; 2,3-4,0 %; 4,3-7,7 %", "EXPLORATORIO: coincide (previo: S 85-415, M 165-953, 2,3-4,0 %, 4,4-7,8 %)",
         "scripts/exploratorio_previo.py; no decide nada"),
    fila("T41-X-02", "exploratoria", "el umbral semanal en la ventana del estudio previo", "d (M) Binance perpetuo BTC, lunes de 2022-10..2023-03",
         "ajuste (ventana del estudio previo)", "26 semanas", "cambios; valores", "4 cambios; 370.728 / 524.288 / 741.455",
         "EXPLORATORIO: el previo vio 2 valores (524k y 741k); aqui 3", "fuera de esa ventana cambia el 28 % de las semanas (tabla 3)"),
    fila("T41-X-03", "descartada", "nivel muy_grande (2 % superior, NIVELES l.292)", "no medido", "-", "0", "-", "", "NO MEDIDO",
         "fuera del preregistro; el encargo pide el umbral 'grande'"),
    fila("T41-X-04", "descartada", "ventanas de 1 s y 10 s (W y X del estudio previo)", "no medido", "-", "0", "-", "", "NO MEDIDO",
         "`grandes` solo trae ejecucion y grupo_1ms"),
    fila("T41-X-05", "descartada", "c con la hora en curso (delta de la misma hora)", "no medido", "-", "0", "-", "", "DESCARTADA ANTES DE MEDIR",
         "mira el futuro dentro de la hora; el preregistro fija h-1 (c1) y mediana de 24 h (c24)"),
    fila("T41-X-06", "descartada", "prediccion direccional con el flujo de las grandes", "no medido", "-", "0", "-", "", "EXCLUIDA (R6)", ""),
]
pd.concat([h, pd.DataFrame(extra)], ignore_index=True).to_csv(f"{T}/HIPOTESIS.tsv", sep="\t", index=False)
print(len(h), "+", len(extra), "filas")

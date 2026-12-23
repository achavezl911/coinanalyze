"""Monta los arboles de cada brazo: los programas de los estudios tal como estan en su commit, con las lineas de CAMBIOS y ninguna mas.

    prepara.py arboles         un arbol por brazo en REP2_ARBOL (solo texto), y CAMBIOS.tsv con cada linea cambiada
    prepara.py cinta-vieja     REP2_DATOS/v2-viejo: enlaces a la cinta de antes del cambio (v2-antes donde la hay, v2 en lo demas)

Brazos:
    viejo       la cinta de antes, programas sin tocar: tiene que devolver las tablas publicadas
    nuevo       la cinta reparada, sin los meses de meses_sin_dato.tsv (lo decidido); en TCTX, el OI de los ficheros crudos («sin»)
    con         solo TCTX: ademas, el OI de la cinta por la fila que cierra («con»)
    completo    exploratorio, solo TBAL: la cinta reparada sin quitar ningun mes (que parte del cambio es de quitar meses)
    estricto    exploratorio, solo D1: el mes sale para las tres monedas aunque solo falte en una
"""
from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
REPO = AQUI.parents[2]
ARBOL = Path(os.environ.get("REP2_ARBOL", "/home/impl/scripts-rep2/arbol"))
DATOS = Path(os.environ.get("REP2_DATOS", "/datos/investigacion/trading12/rep2"))
V2, ANTES = Path("/datos/derivados/v2"), Path("/datos/derivados/v2-antes")
T12 = "investigacion/2026-12-trading12"
COMMITS = {"tbalc": ("b1b8e69d", [f"{T12}/tbalc"]), "tdisc": ("16157670", [f"{T12}/tdisc"]), "tctxc": ("b3d86f46", [f"{T12}/tctxc"]),
           "t52a": ("962cef95", [f"{T12}/t52a", "app"])}
BRAZOS = {"viejo": ("tbalc", "tdisc", "tctxc", "t52a"), "nuevo": ("tbalc", "tdisc", "tctxc", "t52a"), "con": ("tctxc",), "completo": ("tbalc",), "estricto": ("tbalc",)}
NUEVOS = ("nuevo", "con", "completo", "estricto")

# (estudio, fichero, brazos, texto de antes, texto de ahora, por que). El texto de antes tiene que salir UNA vez.
CAMBIOS = [
    ("tbalc", "scripts/lib.py", tuple(BRAZOS), 'V2 = "/datos/derivados/v2"', 'V2 = os.environ.get("REP2_V2", "/datos/derivados/v2")', "de que cinta lee"),
    ("tbalc", "scripts/d1_umbral.py", NUEVOS, "import duckdb\n", "import duckdb\nimport rep2_meses\n", "la lista de meses sin dato"),
    ("tbalc", "scripts/d1_umbral.py", NUEVOS, '    z = np.load(ruta)\n    return {(a, m): tuple(z[f"{a}_{m}_{j}"] for j in range(3)) for a in ACTIVOS for m in ("perpetuo", "spot")}\n',
     '    z = np.load(ruta)\n    hs = {(a, m): tuple(z[f"{a}_{m}_{j}"] for j in range(3)) for a in ACTIVOS for m in ("perpetuo", "spot")}\n'
     '    for (a, m), x in hs.items():  # un dia sin USD es, en este programa, un dia sin dato: ni se juzga ni entra en el umbral de los 7 (28) siguientes\n'
     '        for y in x:\n            y[rep2_meses.fuera(a, m, N_DIA, 1440)] = 0\n    return hs\n', "D1 suma las tres bolsas: el mes sale entero"),
    ("tbalc", "scripts/puntos.py", NUEVOS, "import numpy as np\n", "import numpy as np\nimport rep2_meses\n", "la lista de meses sin dato"),
    ("tbalc", "scripts/puntos.py", NUEVOS, "    d[n == 0] = np.nan\n    b[n == 0] = np.nan\n",
     "    if len(bolsas) == len(BOLSAS):\n        n[rep2_meses.fuera(activo, mercado, len(n), W)] = 0\n    d[n == 0] = np.nan\n    b[n == 0] = np.nan\n",
     "el flujo de los puntos suma las tres bolsas: el mes sale entero"),
    ("tbalc", "scripts/t49.py", NUEVOS, "import numpy as np\n", "import numpy as np\nimport rep2_meses\n", "la lista de meses sin dato"),
    ("tbalc", "scripts/t49.py", NUEVOS, "        ok = (h >= 0) & (h < nh)\n",
     '        ok = (h >= 0) & (h < nh)\n        ok[ok] = ~rep2_meses.fuera(a, "spot", nh, 60)[h[ok]]\n', "Q5 suma las tres bolsas: el mes sale entero"),
    ("tdisc", "scripts/base.py", tuple(BRAZOS), 'V2 = Path("/datos/derivados/v2")', 'V2 = Path(os.environ.get("REP2_V2", "/datos/derivados/v2"))', "de que cinta lee"),
    ("tdisc", "scripts/cambios.py", NUEVOS, "import pandas as pd\nimport t57\n", "import pandas as pd\nimport rep2_meses\nimport t57\n", "la lista de meses sin dato"),
    ("tdisc", "scripts/cambios.py", NUEVOS, "    z[168:] = (neto[168:] * grande).sum(1)\n",
     "    z[168:] = (neto[168:] * grande).sum(1)\n"
     '    muda = rep2_meses.fuera(s, "perpetuo", h0 + H, 60, "binance")[h0:]  # sin dato no es flujo 0, ni sirve un corte de 7 dias con horas sin dato\n'
     "    z[muda] = np.nan\n    m = np.r_[0, np.cumsum(muda)]\n    z[168:][m[168:-1] - m[:-169] > 0] = np.nan\n", "SOL 2026-06 no tiene flujo de ballenas: sin dato"),
    ("tdisc", "scripts/py.sh", tuple(BRAZOS), "NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4", "NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4 TZ=UTC", "misma zona siempre"),
    ("t52a", "scripts/cinta.py", tuple(BRAZOS), 'HISTOGRAMA = "/datos/derivados/v2/histograma', 'HISTOGRAMA = os.environ.get("REP2_V2", "/datos/derivados/v2") + "/histograma', "de que cinta lee"),
    ("tctxc", "scripts/base.py", tuple(BRAZOS), 'V2 = "/datos/derivados/v2/velas_1m"', 'V2 = os.environ.get("REP2_V2", "/datos/derivados/v2") + "/velas_1m"', "de que cinta lee"),
    ("tctxc", "scripts/base.py", NUEVOS, "def liquidaciones(con, s):\n",
     'def oi_cinta(con, s):\n    """El OI de la cinta. sabido[k] = la fila que cierra en k (minuto k - 1): lo que se sabia en k. etiqueta[k] = la lectura con marca k (fila k + 4)."""\n'
     "    r = con.sql(f\"\"\"SELECT (epoch_ms(ts) - {T0_MS}) // 60000 AS i, oi_base AS v FROM\n"
     "        read_parquet('{V2}/bolsa=binance/mercado=perpetuo/simbolo={s}/*/*.parquet') WHERE oi_base > 0\"\"\").to_arrow_table()\n"
     '    i = r["i"].to_numpy()\n    bien = (i >= 0) & (i < N) & (i % 5 == 4)\n    fila = np.full(N + 1, np.nan, np.float64)\n'
     '    fila[i[bien]] = r["v"].to_numpy(zero_copy_only=False)[bien]\n    sabido, etiqueta = np.full(N, np.nan), np.full(N, np.nan)\n'
     "    k = np.arange(0, N, 5)\n    sabido[k[1:]], etiqueta[k] = fila[k[1:] - 1], fila[k + 4]\n    return sabido, etiqueta\n\n\ndef liquidaciones(con, s):\n",
     "el OI de la cinta, dos lecturas (dos columnas mas en la rejilla)"),
    ("tctxc", "scripts/base.py", NUEVOS, '        a["oi"], a["oi_by"] = oi(s)\n', '        a["oi"], a["oi_by"] = oi(s)\n        a["oi_sabido"], a["oi_etiqueta"] = oi_cinta(con, s)\n', "idem"),
    ("tctxc", "scripts/q54.py", ("con",), 'super().__init__(s, "pv", "pc", "sv", "sc", "sp", "oi")\n        z = self.z\n',
     'super().__init__(s, "pv", "pc", "sv", "sc", "sp", "oi_sabido")\n        z = self.z\n        z["oi"] = z.pop("oi_sabido")\n', "Q3 y Q4 toman la marca por el instante: fila que cierra"),
    ("tctxc", "scripts/b_estacional.py", ("con",), 'z = carga(s, "c", "pv", "pc", "oi")\n', 'z = carga(s, "c", "pv", "pc", "oi_sabido")\n    z["oi"] = z.pop("oi_sabido")\n',
     "el cambio de OI de la hora toma la marca por el instante: fila que cierra"),
    ("tctxc", "scripts/q56.py", ("con",), '        z = carga(s, "c", "h", "l", "oi", "pv", "pc", "sv", "sc")\n',
     '        z = carga(s, "c", "h", "l", "oi_etiqueta", "oi_sabido", "pv", "pc", "sv", "sc")\n        z["oi"] = z.pop("oi_etiqueta")  # la cascada ya suma sus 5 minutos\n', "la cascada lee por la marca y espera 5 min"),
    ("tctxc", "scripts/q56.py", ("con",), '        oi = y.z["oi"]\n', '        oi = y.z["oi_sabido"]\n', "Q5 toma la marca por el instante: fila que cierra"),
]


def saca(commit: str, rutas: list[str], destino: Path) -> None:
    r = subprocess.run(["git", "-C", str(REPO), "archive", commit, *rutas], check=True, capture_output=True)
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as t:
        t.extractall(destino, filter="data")


def arboles() -> None:
    filas = []
    for brazo, estudios in BRAZOS.items():
        raiz = ARBOL / brazo
        if raiz.exists():
            shutil.rmtree(raiz)
        raiz.mkdir(parents=True)
        for e in estudios:
            saca(*COMMITS[e], raiz)
            if brazo in NUEVOS:
                shutil.copy(AQUI / "scripts" / "rep2_meses.py", raiz / T12 / e / "scripts")
        for e, f, brazos, antes, ahora, por in CAMBIOS:
            if brazo not in brazos or e not in estudios:
                continue
            p = raiz / T12 / e / f
            x = p.read_text(encoding="utf-8")
            if x.count(antes) != 1:
                raise SystemExit(f"{brazo} {e}/{f}: el texto sale {x.count(antes)} veces: {antes!r}")
            p.write_text(x.replace(antes, ahora), encoding="utf-8")
            filas.append([brazo, e, COMMITS[e][0], f, antes.strip().replace("\n", " ⏎ "), ahora.strip().replace("\n", " ⏎ "), por])
    with open(AQUI / "CAMBIOS.tsv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["brazo", "estudio", "commit", "fichero", "antes", "ahora", "por_que"])
        w.writerows(filas)
    print(len(filas), "cambios en", len(BRAZOS), "brazos")


def cinta_vieja() -> None:
    """Un fichero de v2 que no estaba en v2-antes y es posterior al cambio es NUEVO: en la cinta vieja no existe."""
    destino = DATOS / "v2-viejo"
    if destino.exists():
        shutil.rmtree(destino)
    cambio = (V2 / "_control" / "meses_sin_dato.tsv").stat().st_mtime
    antes = {p.relative_to(ANTES) for p in ANTES.rglob("*.parquet")}
    hoy = {p.relative_to(V2) for p in V2.rglob("*.parquet")}
    meses_antes = {p.parent for p in antes}
    n = {"de v2-antes": 0, "igual en las dos": 0, "nuevo, fuera": 0}
    for p in sorted(antes | hoy):
        if p.parts[0] not in ("velas_1m", "histograma", "grandes"):
            continue
        if p in antes:
            origen, k = ANTES / p, "de v2-antes"
        elif (V2 / p).stat().st_mtime > cambio - 86400 and p.parent not in meses_antes:
            n["nuevo, fuera"] += 1
            print("nuevo:", p)
            continue
        else:
            origen, k = V2 / p, "igual en las dos"
        n[k] += 1
        (destino / p).parent.mkdir(parents=True, exist_ok=True)
        (destino / p).symlink_to(origen)
    print(n)


if __name__ == "__main__":
    {"arboles": arboles, "cinta-vieja": cinta_vieja}[sys.argv[1]]()

"""T32-A-R · la n y las fechas del recorrido desde el extremo al saberse un cambio (tdivc/tablas/F7_descriptivo.tsv no las tiene).

    bash <estudio>/scripts/py.sh recorrido_n.py <estudio>        escribe recorrido_n.tsv al lado de este guion

<estudio> es la carpeta tdivc de la rama limpieza/trading/divergencias-c con sus scripts/. La cuenta es la SUYA: velas y
estados de lib.py y familias.py y el recorrido de mide_f7.py (_retraso), sin tocar, sobre su base de la cinta publica. Aqui
solo se cuenta y se parte. Si una mediana de los dos periodos juntos no sale igual que en su tabla, no escribe nada (rc 1).

Un cambio es de un tramo si su vela cierra dentro. Son TODOS los cambios desde que empieza la cinta de cada moneda, tambien
los de antes de 2021-02, que en F7.tsv no cuentan por no tener 365 dias previos de volatilidad."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ESTUDIO = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ESTUDIO / "scripts"))
import familias as F  # noqa: E402
import lib as L  # noqa: E402
import numpy as np  # noqa: E402
from mide_f7 import _retraso  # noqa: E402

CAMPOS = ["variante", "marco", "moneda", "tramo", "cambios", "n", "retraso_pct_mediana", "primero", "ultimo"]


def cifra(x: float) -> str:
    return "NA" if np.isnan(x) else f"{x:.5g}"


def main() -> int:
    with (ESTUDIO / "tablas/F7_descriptivo.tsv").open(encoding="utf-8", newline="") as f:
        suya = {(x["variante"], x["marco"], x["moneda"]): x["retraso_pct_mediana"] for x in csv.DictReader(f, delimiter="\t")}
    corte = {t: tuple(L.a_minuto(q) for q in L.TRAMOS[t]) for t in ("ajuste", "seleccion")}
    corte["juntos"] = (corte["ajuste"][0], corte["seleccion"][1])
    filas, distintas = [], []
    for s in L.ACTIVOS:
        base = L.carga(s, series=["o", "h", "l", "c", "v"])
        for marco, m in L.MARCOS.items():
            # como mide_f7.trabajo: desde la primera vela con dato
            v = L.velas(base, m)
            ini = int(np.argmax(v["ok"]))
            v = {k: y[ini:] for k, y in v.items()}
            cierre = (np.arange(len(v["c"])) + ini + 1) * m
            for d, estados in F.TENDENCIAS.items():
                gi = F.giros(estados(v))
                a, x = cierre[gi["j"]], _retraso(v, gi)["ln"]
                for t in ("juntos", "ajuste", "seleccion"):
                    q = (a > corte[t][0]) & (a <= corte[t][1])
                    hay = q & np.isfinite(x.to_numpy())
                    dias = [L.a_fecha(i).strftime("%Y-%m-%dT%H:%MZ") for i in (a[hay].min(), a[hay].max())] if hay.any() else ["NA", "NA"]
                    mediana = cifra(100 * x[hay].median())
                    filas.append([d, marco, s, t, int(q.sum()), int(hay.sum()), mediana, *dias])
                    if t == "juntos" and mediana != suya[d, marco, s]:
                        distintas.append((d, marco, s, mediana, suya[d, marco, s]))
    print(f"medianas de los dos periodos juntos: {len(suya)} en la tabla del estudio, {len(distintas)} distintas", *distintas, sep="\n")
    if distintas or len(suya) != 54:
        return 1
    orden = {k: i for i, k in enumerate(L.MARCOS)}
    filas.sort(key=lambda x: (x[0], orden[x[1]], x[2], ("juntos", "ajuste", "seleccion").index(x[3])))
    with Path(__file__).with_name("recorrido_n.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(CAMPOS)
        w.writerows(filas)
    return 0


if __name__ == "__main__":
    sys.exit(main())

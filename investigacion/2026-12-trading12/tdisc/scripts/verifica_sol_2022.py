"""T57 · contraste con los ficheros publicos de SOL en 2022. La auditoria lo corrio el 2026-12-22: CUADRA las dos bolsas.

    cd <arbol de la rama> && python -I investigacion/2026-12-trading12/tdisc/scripts/verifica_sol_2022.py .

Lee, sin escribir nada:
  Binance  /datos/externo/binance-vision/funding/SOLUSDT-fundingRate-2022-*.zip   (calc_time, funding_interval_hours, last_funding_rate)
  Bybit    /datos/externo/oficiales/bybit_funding_SOLUSDT.csv                     (ts_ms, funding_rate)
y pasa los pagos por la MISMA funcion que la captura (app.funding_pago.intervalos). Lo que dio el estudio T57 (INFORME.md):
  Binance  1170 pagos, 8,632 % con intervalo distinto de 8 h, media a 8 h -0,0969 %
  Bybit    1455 pagos, 32,99 %, media a 8 h -0,08497 %
Diferencia esperada: el estudio aceptaba cualquier salto de hasta 8 h; aqui una subida que el pago siguiente no confirma queda
sin intervalo (`sin_intervalo`), asi que pueden faltar unos pocos pagos del recuento con intervalo, nunca sobrar."""

import csv
import glob
import io
import sys
import zipfile
from datetime import UTC, datetime
from decimal import Decimal

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else ".")
from app.funding_pago import HORA, _pago, intervalos  # noqa: E402

FICHEROS = "/datos/externo/binance-vision/funding/SOLUSDT-fundingRate-2022-*.zip"
BYBIT = "/datos/externo/oficiales/bybit_funding_SOLUSDT.csv"


def binance():
    for z in sorted(glob.glob(FICHEROS)):
        with zipfile.ZipFile(z) as f:
            for nombre in f.namelist():
                for fila in csv.reader(io.TextIOWrapper(f.open(nombre), "utf-8")):
                    if fila and fila[0].isdigit():
                        yield _pago(fila[0], str(Decimal(fila[2]))), int(fila[1])


def bybit():
    with open(BYBIT, encoding="utf-8") as f:
        for fila in csv.DictReader(f):
            yield _pago(fila["ts_ms"].split(".")[0], str(Decimal(fila["funding_rate"]))), None


def main() -> int:
    mal = 0
    for casa, filas, n_estudio, pct_estudio, media_estudio in (("Binance", binance(), 1170, 8.632, -0.0969), ("Bybit", bybit(), 1455, 32.99, -0.08497)):
        todo = sorted({(p, h) for p, h in filas if p[0].year == 2022 or p[0] >= datetime(2021, 12, 31, tzinfo=UTC) and p[0].year == 2021})
        horas = [p[0] for p, _ in todo]
        i = intervalos(horas)
        k = [j for j, t in enumerate(horas) if t.year == 2022]
        con = [j for j in k if i[j] is not None]
        if not con:
            print(casa, "SIN FILAS")
            mal += 1
            continue
        no8 = 100 * sum(i[j] != 8 for j in con) / len(con)
        media = sum(float(todo[j][0][1]) * 800 / i[j] for j in con) / len(con)
        difieren = [(horas[j], i[j], todo[j][1]) for j in con if todo[j][1] is not None and todo[j][1] != i[j]]
        cerca = abs(no8 - pct_estudio) < 0.5 and abs(media - media_estudio) < 0.002 and abs(len(k) - n_estudio) <= 3
        mal += not cerca
        print(f"{casa}: pagos={len(k)} (estudio {n_estudio}) sin_intervalo={len(k) - len(con)} no_8h={no8:.3f} % ({pct_estudio}) "
              f"media_8h={media:.5f} % ({media_estudio}) {'CUADRA' if cerca else 'NO CUADRA'}")
        print(f"   saltos de mas de 8 h: {sum(1 for a, b in zip(horas, horas[1:], strict=False) if b - a > 8 * HORA and b.year == 2022)};"
              f" distintos del que publica la bolsa en el fichero: {len(difieren)} {[(f'{t:%m-%dT%H}', a, b) for t, a, b in difieren[:5]]}")
    return 1 if mal else 0


if __name__ == "__main__":
    raise SystemExit(main())

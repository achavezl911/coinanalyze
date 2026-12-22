"""T53 · la cuenta de la calculadora de tamano. Pura: ni base ni red. ENSENA tamano, distancia en sigmas y perdida al stop con costes; no decide.

Amplia `app/bot/calc.py` (perdida_al_stop, linea 39, y calcula, linea 45), que solo resta la comision: aqui entran ademas el diferencial, el
deslizamiento y el funding que se espera pagar. Con esos tres a cero da lo mismo que `calc.perdida_al_stop` (tests/test_aritmetica.py).
No cambia el tamano por la volatilidad: ese cambio automatico esta rechazado (T46). La sigma solo sirve para LEER el stop.
"""
from __future__ import annotations

from math import sqrt

TAKER = 0.00055  # por lado, el de app/bot/calc.py:20
FUERA = 1.5e-4  # diferencial (1 pb) y deslizamiento (0,5 pb por 200 USD) de ida y vuelta
HORAS = (1, 4, 24)


def calcula(entrada: float, stop: float, riesgo_usd: float, *, sigma_d: float | None = None, funding_8h: float | None = None,
            horas_dentro: float = 0.0, paso: float = 0.0, taker: float = TAKER, fuera: float = FUERA) -> dict:
    """Largo si el stop esta por debajo. sigma_d: prevision diaria de M1 (fraccion). funding_8h: tasa equivalente a 8 h (fraccion)."""
    if min(entrada, stop, riesgo_usd) <= 0 or entrada == stop:
        raise ValueError("entrada, stop y riesgo positivos, y el stop distinto de la entrada")
    lado = 1 if stop < entrada else -1
    precio = abs(entrada - stop)
    comision = (entrada + stop) * taker
    roce = entrada * fuera
    fund = None if funding_8h is None else lado * entrada * funding_8h * horas_dentro / 8
    por_unidad = precio + comision + roce + max(fund or 0.0, 0.0)  # un funding que se cobra no agranda el tamano
    cantidad = riesgo_usd / por_unidad
    if paso:
        cantidad = int(cantidad / paso + 1e-9) * paso
    d = precio / entrada
    return {
        "lado": "LARGO" if lado == 1 else "CORTO", "cantidad": cantidad, "nominal_usd": cantidad * entrada, "distancia_pct": 100 * d,
        "distancia_sigmas": {h: None if sigma_d is None else d / (sigma_d * sqrt(h / 24)) for h in HORAS},
        "perdida": {"precio": cantidad * precio, "comision": cantidad * comision, "diferencial_y_deslizamiento": cantidad * roce,
                    "funding": None if fund is None else cantidad * fund},
        "perdida_total_usd": cantidad * (precio + comision + roce + (fund or 0.0)),
        "costes_pct_de_la_perdida": 100 * (comision + roce) / por_unidad,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(calcula(68_000, 67_000, 5, sigma_d=0.02, funding_8h=0.0001, horas_dentro=8), indent=1))

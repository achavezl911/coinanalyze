"""El banco de L42: secuencias de lotes al azar para la cuenta de papel, su libro mayor INDEPENDIENTE, y la carga de un
modulo de la base (aa328505) para los diferenciales: L42_BASE=<arbol de la base>; sin ella, esas pruebas se saltan."""

from __future__ import annotations

import importlib.util
import os
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.entradas import resolutor as RES

T0 = datetime(2026, 12, 1, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)
PRECIOS = {"BTCUSDT_PERP.A": 90_000.0, "ETHUSDT_PERP.A": 3_000.0, "SOLUSDT_PERP.A": 150.0}
# (salida, salida de su caso a favor, se ejecuta en la apertura)
SALIDAS = (
    (RES.OBJETIVO, None, False), (RES.STOP, None, False), (RES.MISMA_VELA, RES.OBJETIVO, False),
    (RES.OBJETIVO, RES.OBJETIVO, True), (RES.STOP, RES.STOP, True),
    (RES.INVALIDADO, None, True), (RES.CADUCADO, None, True),
)


def modulo_base(fichero: str) -> Any:
    raiz = os.environ.get("L42_BASE")
    if not raiz:
        pytest.skip("L42_BASE no apunta al arbol de la base")
    spec = importlib.util.spec_from_file_location(f"l42_base_{Path(fichero).stem}", Path(raiz) / fichero)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def sin_lo_libre(cuenta: dict[str, Any]) -> str:
    """La respuesta entera, sin la cifra «N USD (lo libre)» de los motivos: es lo que Z1-12 mueve a proposito (ahora
    descuenta las comisiones de entrada reservadas) aunque el lote se salte igual."""
    return re.sub(r"no cabe: [\d.]+ USD \(lo libre\)", "no cabe: # USD (lo libre)", repr(cuenta))


def lote(rid: int, minuto: int, precio: float, symbol: str = "SOLUSDT_PERP.A", *, lado: str = "largo",
         comision: float | None = 5.5, sale: int | None = None, precio_s: float | None = None,
         salida: tuple = SALIDAS[0], comision_s: float = 5.5, funding: float | None = None) -> tuple[dict, dict]:
    """Un DISPARADO y su resultado: entra en la apertura del minuto `minuto` y sale en la vela `sale` (None: abierto)."""
    f = {"registro_id": rid, "symbol": symbol, "perfil": "intradia", "familia": "F1", "lado": lado, "version": "v2",
         "vela_cierre": T0}
    r: dict[str, Any] = {
        "registro_id": rid, "estado": RES.ABIERTO, "salida": None, "firmeza": RES.PROVISIONAL, "instante": None,
        "precio": None, "pnl": None, "a_favor": None, "asentado_en": None, "funding": [],
        "entrada": {"instante": RES.iso(T0 + minuto * MIN), "precio": precio, "comision_bps": comision}}
    if sale is not None:
        nombre, a_favor, _ = salida
        r.update(estado=RES.ACABADO, salida=nombre, firmeza=RES.FINAL, instante=RES.iso(T0 + sale * MIN),
                 precio=precio if precio_s is None else precio_s, asentado_en=RES.iso(T0 + (sale + 43) * MIN),
                 a_favor=a_favor and {"salida": a_favor, "precio": precio},
                 pnl={"comision_bps": {"entrada": comision, "salida": comision_s}, "r_neto": 0.0})
        if funding is not None:
            r["funding"] = [{"cobro": RES.iso(T0 + sale * MIN), "medido": True, "fr_extremo": funding,
                             "fr_adverso": funding}]
    return f, r


def secuencia(azar: random.Random) -> list[tuple[dict, dict, bool]]:
    """De 2 a 12 DISPARADOS por orden de registro, con sus entradas a mercado en orden (las horas coinciden a menudo) y
    vidas que se solapan: (fila, resultado, su salida se ejecuta en la apertura)."""
    salida, minuto = [], 0
    for rid in range(1, azar.randint(2, 12) + 1):
        minuto += azar.choice((0, 0, 1, 1, 2, 5, 30))
        symbol = azar.choice(list(PRECIOS))
        precio = round(PRECIOS[symbol] * azar.uniform(0.7, 1.3), 2)
        tipo = azar.choice(SALIDAS)
        sale = None if azar.random() < 0.15 else minuto + azar.choice((0, 1, 1, 2, 5, 40))
        if sale == minuto and tipo[2]:   # en el minuto de su entrada nada sale a la apertura: seria SIN ENTRADA
            sale += 1
        f, r = lote(rid, minuto, precio, symbol, lado=azar.choice(("largo", "corto")), sale=sale, salida=tipo,
                    precio_s=round(precio * azar.uniform(0.97, 1.03), 2), comision=azar.choice((2.0, 5.5)),
                    comision_s=azar.choice((2.0, 5.5)), funding=azar.choice((None, 0.0, 0.03)))
        salida.append((f, r, tipo[2]))
    return salida


def libro_mayor(casos: list[tuple[dict, dict, bool]], cuenta: dict[str, Any]) -> tuple[float, float]:
    """(el efectivo minimo tras cada compra, el final con todo lo cerrado cobrado y lo abierto devuelto a su coste).

    Contabilidad de caja, sin mirar como la lleva papel.py: comprar paga el nocional y la comision de entrada; salir
    devuelve el nocional y el resultado menos la comision de salida y el funding, y solo desde que se sabe la salida."""
    tomados = {op["registro_id"]: op["lote"] for op in cuenta["operaciones"]}
    caja, minimo = cuenta["capital_usd"], cuenta["capital_usd"]
    cobros: list[tuple[datetime | None, float]] = []
    for f, r, en_apertura in casos:
        if f["registro_id"] not in tomados:
            continue
        q, entra, precio = tomados[f["registro_id"]], RES._t(r["entrada"]["instante"]), r["entrada"]["precio"]
        caja += sum(x for t, x in cobros if t is not None and t <= entra)
        cobros = [(t, x) for t, x in cobros if t is None or t > entra]
        caja -= q * precio * (1 + r["entrada"]["comision_bps"] / 1e4)
        minimo = min(minimo, caja)
        if r["precio"] is None:   # abierto: la cuenta no apunta nada hasta que salga
            cobros.append((None, q * precio * (1 + r["entrada"]["comision_bps"] / 1e4)))
            continue
        s = 1 if f["lado"] == "largo" else -1
        fund = sum(c["fr_adverso"] for c in r["funding"]) / 100 * q * precio
        vuelve = (q * precio + s * q * (r["precio"] - precio)
                  - q * r["precio"] * r["pnl"]["comision_bps"]["salida"] / 1e4 - fund)
        cobros.append((RES._t(r["instante"]) + (timedelta(0) if en_apertura else MIN), vuelve))
    return minimo, caja + sum(x for _, x in cobros)

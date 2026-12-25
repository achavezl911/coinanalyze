from datetime import timedelta

from sla_base import S, mercado
from slc_base import vela

from app.scalp_logic import setup_confirmation_bundle
from app.setups import build_setup_context, evaluate_setup

SOPORTE = {"low": 99.0, "high": 100.0, "center": 99.5, "score": 60.0}
RESISTENCIA = {"low": 109.0, "high": 110.0, "center": 109.5, "score": 60.0}
VISTA = {"layers": {"contexto": {"bias": "alcista"}, "confirmacion": {"bias": "alcista"}}}


async def _setup(cierres, setup, direccion, scalp, **zonas):
    """Una vela de 15 m por cierre (tres de 5 min iguales, de +-1), la ultima recien cerrada."""
    async with mercado() as c:
        ahora = await c.fetchval("SELECT now()")
        borde = ahora.replace(minute=ahora.minute // 15 * 15, second=0, microsecond=0)
        for k, precio in enumerate(reversed(cierres)):
            for tercio in range(3):
                await vela(c, borde - timedelta(minutes=15 * (k + 1) - 5 * tercio), precio, intervalo="5min")
        paquete = await setup_confirmation_bundle(c, S, "intradia")
    assert [b["close"] for b in paquete["bars"]] == cierres
    barreras = {"available": True, "current_price": cierres[-1], "active_zone": None, "nearest_support": None,
                "nearest_resistance": None, "live_pressure": {}, **zonas}
    ctx = build_setup_context(scalp, VISTA, {}, barreras, {"horizons": {}}, direction=direccion, setup=setup, observ_bundle=paquete)
    return evaluate_setup(setup, direccion, ctx), ctx, paquete["bars"]


def _req(ev, nombre):
    return next(r for r in ev["requisitos"] if r["requisito"] == nombre)

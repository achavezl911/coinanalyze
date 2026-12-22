"""LA HOJA APARTE de la calculadora de tamano (T53-A-R): el mismo plan por otro camino, para contrastarlo. No importa nada de app/ ni
copia su formula ni su tabla: el precio de liquidacion sale de la DEFINICION (el precio de marca en que el margen que queda es
el de mantenimiento), y el tamano, de contar pasos. La tabla se tecleo de la auditoria del 2026-12-22 y de T53_Q2.tsv."""

from fractions import Fraction as F

# paso, minimo, apalancamiento maximo, [(hasta USD, MMR, deduccion)], lo que el precio pasa del stop por lado
TABLA = {
    "BTC": ("0.001", "0.001", 150, [(300_000, "0.0033", 0), (2_000_000, "0.005", 510)], {"largo": "0.007993", "corto": "0.007274"}),
    "ETH": ("0.01", "0.01", 150, [(300_000, "0.0033", 0), (900_000, "0.005", 510)], {"largo": "0.00941", "corto": "0.00762"}),
    "SOL": ("0.1", "0.1", 100, [(50_000, "0.005", 0), (100_000, "0.0056", 30)], {"largo": "0.01107", "corto": "0.01131"}),
}
TOMADOR, ROCE = F("0.00055"), F("0.00015")  # por lado; diferencial y deslizamiento, de ida y vuelta


def recta(f, a, b):
    """Donde vale cero una recta, de dos puntos suyos."""
    fa, fb = f(F(a)), f(F(b))
    return F(a) - fa * (F(b) - F(a)) / (fb - fa)


def liquida(lado, entrada, cantidad, apalancamiento, mmr, deduccion, anadido=0):
    """El precio de marca en que margen + anadido + resultado = mantenimiento a ese precio."""
    e, q = F(entrada), F(cantidad)
    margen = e * q / F(apalancamiento) + F(anadido)

    def sobra(p):
        resultado = (p - e) * q if lado == "largo" else (e - p) * q
        return margen + resultado - (p * q * F(mmr) - F(deduccion))

    return max(recta(sobra, e, 2 * e), F(0))


def plan(moneda, lado, entrada, stop, riesgo, apalancamiento, roce=ROCE):
    """Sin funding. None en `cantidad` si no llega al minimo; None en `liquida` por encima de la tabla."""
    paso, minimo, _, tramos, _ = TABLA[moneda]
    e, s, paso, x = F(entrada), F(stop), F(paso), F(apalancamiento)
    una = abs(e - s) + e * TOMADOR + s * TOMADOR + e * roce
    q = F(riesgo) / una
    q -= q % paso
    if q < F(minimo) or q * e < 5:
        return {"cantidad": None}
    valor = q * e
    margen, quiebra = valor / x, e - e / x if lado == "largo" else e + e / x
    entra, sale = valor * TOMADOR, q * quiebra * TOMADOR
    tramo = next(((m, d) for hasta, m, d in tramos if valor <= hasta), None)
    return {
        "cantidad": q, "valor": valor, "margen": margen, "pierde_en_el_stop": q * una, "comision_entrada": entra, "comision_salida": sale,
        "pierde_al_liquidar": margen + entra + sale, "liquida": tramo and liquida(lado, e, q, x, *tramo),
    }


def antes_el_stop(moneda, lado, entrada, stop, precio):
    """antes_del_stop, junto_al_stop o despues_del_stop, mirando los precios."""
    e, s, p = F(entrada), F(stop), F(precio)
    hueco = s - p if lado == "largo" else p - s
    return "antes_del_stop" if hueco <= 0 else "junto_al_stop" if hueco <= e * F(TABLA[moneda][4][lado]) else "despues_del_stop"

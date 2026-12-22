"""Dibuja los cinco mapas de muestra (mapas.json de mapas_datos.py) en mapas/*.png. Lo ejecuta /usr/bin/python3 con cairo.

Tres estados que no se pueden confundir: color = hubo; blanco = se midio y no hubo; rayado = sin dato.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import cairo

AQUI = Path(__file__).resolve().parent.parent
DATOS = Path(os.environ.get("TBAL_DATOS", "/datos/investigacion/trading12/tbalc"))
ANCHO, ALTO = 1200, 1060
X0, X1 = 100, 1170
TINTA, GRIS, REJA, FONDO = "#191919", "#666666", "#e4e4e4", "#ffffff"
AZUL = ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]
NARANJA = ["#fde3d3", "#fbd0b8", "#f9bd9c", "#f8a980", "#f69561", "#f47230", "#dc6124", "#c2521b", "#a64413", "#8a370d", "#6f2b08"]
NETO = ["#a62021", "#c93637", "#ec4647", "#f28485", "#f7c1c1", "#efefef", "#bdd9f8", "#84b9f3", "#338ced", "#2370cd", "#0f4a96"]


def rgb(h: str) -> tuple[float, float, float]:
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


def usd(v: float) -> str:
    return f"{v / 1e6:.1f} M".replace(".", ",") if v >= 1e6 else f"{v / 1e3:.0f} mil"


def miles(v: float) -> str:
    return f"{v:,.0f}".replace(",", " ")


class Lienzo:
    def __init__(self, titulo: str, sub: str):
        self.sup = cairo.ImageSurface(cairo.FORMAT_RGB24, ANCHO, ALTO)
        self.c = cairo.Context(self.sup)
        self.c.set_source_rgb(*rgb(FONDO))
        self.c.paint()
        self.texto(30, 48, titulo, 30, TINTA, negrita=True)
        for i, s in enumerate(sub.split("\n")):
            self.texto(30, 80 + 24 * i, s, 18, GRIS)

    def texto(self, x: float, y: float, s: str, tam: float = 17, color: str = GRIS, negrita: bool = False, ancla: str = "i") -> None:
        c = self.c
        c.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if negrita else cairo.FONT_WEIGHT_NORMAL)
        c.set_font_size(tam)
        w = c.text_extents(s).width
        c.move_to(x - (0 if ancla == "i" else w / 2 if ancla == "c" else w), y)
        c.set_source_rgb(*rgb(color))
        c.show_text(s)
        c.new_path()  # si no, el siguiente circulo sale unido al texto por una raya

    def caja(self, x: float, y: float, w: float, h: float, color: str) -> None:
        self.c.set_source_rgb(*rgb(color))
        self.c.rectangle(x, y, w, h)
        self.c.fill()

    def raya(self, x: float, y: float, w: float, h: float, clase: int = 1) -> None:
        """1 = sin captura (rayado denso); 2 = el libro guardado no llega (puntos)."""
        c = self.c
        c.save()
        c.rectangle(x, y, w, h)
        c.clip()
        c.set_source_rgb(*rgb("#f4f4f4" if clase == 1 else "#fafafa"))
        c.paint()
        c.set_source_rgb(*rgb("#9c9c9c" if clase == 1 else "#c4c4c4"))
        if clase == 1:
            c.set_line_width(1.5)
            k = -ALTO
            while k < ANCHO:
                c.move_to(k, 0)
                c.line_to(k + ALTO, ALTO)
                k += 11
            c.stroke()
        else:
            for i in range(int(x // 12), int((x + w) // 12) + 2):
                for j in range(int(y // 12), int((y + h) // 12) + 2):
                    c.arc(i * 12 + 6 * (j % 2), j * 12, 1.2, 0, 7)
                    c.fill()
        c.restore()

    def guarda(self, nombre: str) -> None:
        (AQUI / "mapas").mkdir(exist_ok=True)
        self.sup.write_to_png(str(AQUI / "mapas" / nombre))


class Ejes:
    def __init__(self, li: Lienzo, y0: float, y1: float, b: list[float], paso: float = 200, x1: float = X1, horas: bool = True):
        self.li, self.y0, self.y1, self.b, self.x1 = li, y0, y1, b, x1
        self.paso, self.horas = paso, horas

    def x(self, k: float) -> float:
        return X0 + (self.x1 - X0) * k / 144

    def y(self, p: float) -> float:
        return self.y1 - (self.y1 - self.y0) * (p - self.b[0]) / (self.b[-1] - self.b[0])

    def marco(self) -> None:
        c = self.li.c
        p = (int(self.b[0] // self.paso) + 1) * self.paso
        while p < self.b[-1]:
            y = self.y(p)
            c.set_source_rgba(0, 0, 0, 0.10)
            c.set_line_width(1)
            c.move_to(X0, y)
            c.line_to(self.x1, y)
            c.stroke()
            self.li.texto(X0 - 8, y + 6, miles(p), 16, GRIS, ancla="d")
            p += self.paso
        if self.horas:
            for h in range(0, 25, 3):
                self.li.texto(self.x(h * 6), self.y1 + 24, f"{h:02d}:00", 16, GRIS, ancla="c")

    def celda(self, k: int, j: int, color: str) -> None:
        a, b = self.y(self.b[j + 1]), self.y(self.b[j])
        self.li.caja(self.x(k), a, self.x(k + 1) - self.x(k) + 0.4, b - a + 0.4, color)

    def hueco(self, falta: list[bool], alto: float = 0.5) -> None:
        k = 0
        while k < 144:
            if falta[k]:
                q = k
                while q < 144 and falta[q]:
                    q += 1
                self.li.raya(self.x(k), self.y0, self.x(q) - self.x(k), self.y1 - self.y0)
                if q - k >= 9:
                    m, y = (self.x(k) + self.x(q)) / 2, self.y0 + alto * (self.y1 - self.y0)
                    self.li.caja(m - 48, y - 20, 96, 28, FONDO)
                    self.li.texto(m, y, "sin dato", 19, TINTA, True, "c")
                k = q
            else:
                k += 1

    def precio(self, p: list) -> None:
        c = self.li.c
        for ancho, color in ((5, FONDO), (2, TINTA)):
            c.set_line_width(ancho)
            c.set_source_rgb(*rgb(color))
            abierto = False
            for k, v in enumerate(p):
                if v is None:
                    abierto = False
                    continue
                (c.line_to if abierto else c.move_to)(self.x(k + 0.5), self.y(v))
                abierto = True
            c.stroke()


def cuantil(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def escala(li: Lienzo, x: float, y: float, colores: list[str], tope: float, rotulo: str, desde: str = "0", ancho: float = 300) -> None:
    w = ancho / len(colores)
    for i, c in enumerate(colores):
        li.caja(x + i * w, y, w + 0.5, 16, c)
    li.texto(x, y - 8, rotulo, 16, TINTA)
    li.texto(x, y + 36, desde, 16)
    li.texto(x + ancho, y + 36, f"{usd(tope)} o más", 16, ancla="d")


def clave(li: Lienzo, x: float, y: float, fuera: bool = False, blanco: str = "blanco: se midió y no hubo", sin: str = "sin dato") -> None:
    li.raya(x, y - 14, 26, 18)
    li.texto(x + 34, y, sin, 16)
    li.c.set_source_rgb(*rgb("#9c9c9c"))
    li.c.set_line_width(1)
    li.c.rectangle(x + 0.5, y + 12.5, 25, 17)
    li.c.stroke()
    li.texto(x + 34, y + 27, blanco, 16)
    if fuera:
        li.raya(x, y + 40, 26, 18, 2)
        li.texto(x + 34, y + 54, "el libro guardado no llega a ese precio", 16)


def tono(v: float, tope: float, colores: list[str]) -> str:
    return colores[min(len(colores) - 1, int(v / tope * len(colores)))]


def mapa_libro(d: dict) -> None:
    m = d["libro"]
    li = Lienzo("BTC · órdenes en espera por precio y hora", f"{d['dia']}, hora de Ciudad de México · spot de tres bolsas sumadas\n"
                "Cada celda: 10 minutos por 20 USD, media de las fotos de cada minuto. Línea: precio.")
    e = Ejes(li, 130, 900, m["bordes"])
    tope = cuantil([v for f in m["celda"] for v in f if v is not None], 0.99)
    for k in range(144):
        for j, v in enumerate(m["celda"][k]):
            if v is not None and v > 0:
                e.celda(k, j, tono(v, tope, AZUL))
    # fuera de alcance: por columna, tramos seguidos
    for k in range(144):
        s = m["estado"][k]
        j = 0
        while j < len(s):
            if s[j] == 2:
                q = j
                while q < len(s) and s[q] == 2:
                    q += 1
                a, b = e.y(e.b[q]), e.y(e.b[j])
                li.raya(e.x(k), a, e.x(k + 1) - e.x(k) + 0.5, b - a, 2)
                j = q
            else:
                j += 1
    e.marco()
    e.hueco([all(x == 1 for x in s) for s in m["estado"]], 0.75)
    e.precio(d["precio"])
    # lo que se comprobo de las franjas de abajo: E_ESCALERA_CASO.tsv (05:17Z a 05:52Z = 23:17 a 23:52 en Ciudad de Mexico)
    x, y = e.x(125), e.y(45_985)
    li.caja(x - 208, y - 17, 212, 78, FONDO)
    for i, s in enumerate(("Compras en espera iguales,", "unos 7 M cada una. Cinco", "se quitaron desde las 23:17", "sin que el precio llegara.")):
        li.texto(x, y + 19 * i, s, 14, TINTA, ancla="d")
    escala(li, X0, 975, AZUL, tope, "USD en espera en la celda")
    clave(li, 560, 970, True, sin="sin dato: faltó al menos una de las tres bolsas")
    li.guarda("1-libro.png")


def mapa_ejecutado(d: dict) -> None:
    m = d["ejecutado"]
    li = Lienzo("BTC · volumen ejecutado por precio y hora", f"{d['dia']}, hora de Ciudad de México · futuros de tres bolsas sumadas\n"
                "Cada celda: 10 minutos por 50 USD; cada minuto cuenta en su precio medio. Línea: precio.")
    b = m["bordes"]
    net = [[(c or 0) - (v or 0) for c, v in zip(x, y, strict=True)] for x, y in zip(m["compra"], m["venta"], strict=True)]
    todos = [v for q in ("compra", "venta") for f in m[q] for v in f if v]
    tope = cuantil(todos, 0.97)
    tn = cuantil([abs(v) for f in net for v in f if v], 0.97)
    for i, (nom, x, col) in enumerate((("Compras a mercado", m["compra"], AZUL), ("Ventas a mercado", m["venta"], NARANJA), ("Neto: compras menos ventas", net, NETO))):
        y0 = 152 + i * 262
        e = Ejes(li, y0, y0 + 215, b, 400, horas=i == 2)
        li.texto(X0, y0 - 9, nom, 18, TINTA, True)
        for k in range(144):
            if m["falta"][k]:
                continue
            for j, v in enumerate(x[k]):
                if v:
                    e.celda(k, j, tono(v, tope, col) if i < 2 else NETO[max(0, min(10, int((v / tn + 1) / 2 * 11)))])
        e.marco()
        e.hueco(m["falta"])
        e.precio(d["precio"])
    escala(li, X0, 965, AZUL, tope, "Compras, USD", ancho=230)
    escala(li, 370, 965, NARANJA, tope, "Ventas, USD", ancho=230)
    escala(li, 640, 965, NETO, tn, "Neto, USD", f"-{usd(tn)}", ancho=250)
    li.raya(915, 962, 26, 18)
    li.texto(949, 977, "sin dato", 16)
    li.texto(915, 1006, "blanco: no hubo", 16)
    li.guarda("2-ejecutado.png")


def burbujas(li: Lienzo, e: Ejes, xs: list, tope: float, colores: dict) -> None:
    """[(columna, fila, serie, usd)]: el AREA es proporcional a los USD."""
    c = li.c
    for k, j, s, v in sorted(xs, key=lambda z: -z[3]):
        r = max(2.5, 26 * (v / tope) ** 0.5)
        x, y = e.x(k + 0.5), e.y((e.b[j] + e.b[j + 1]) / 2)
        c.arc(x, y, r + 1.5, 0, 7)
        c.set_source_rgb(*rgb(FONDO))
        c.fill()
        c.arc(x, y, r, 0, 7)
        c.set_source_rgba(*rgb(colores[s]), 0.85)
        c.fill()


def leyenda_area(li: Lienzo, x: float, y: float, tope: float, valores: list[float]) -> None:
    li.texto(x, y - 40, "El área del círculo es el tamaño", 16, TINTA)
    for v in valores:
        r = 26 * (v / tope) ** 0.5
        li.c.arc(x + 26, y, r, 0, 7)
        li.c.set_source_rgb(*rgb("#9c9c9c"))
        li.c.set_line_width(1.5)
        li.c.stroke()
        li.texto(x + 60, y + 6, usd(v), 16)
        x += 165


def punto(li: Lienzo, x: float, y: float, color: str, s: str) -> None:
    li.c.arc(x, y - 6, 8, 0, 7)
    li.c.set_source_rgb(*rgb(color))
    li.c.fill()
    li.texto(x + 16, y, s, 17, TINTA)


def mapa_liquidaciones(d: dict) -> None:
    m = d["liquidaciones"]
    n = m["n"]
    li = Lienzo("BTC · liquidaciones reales por precio y hora", f"{d['dia']}, hora de Ciudad de México · las que publican las bolsas, no una estimación\n"
                f"{miles(n['long'])} de largos y {miles(n['short'])} de cortos. Celda: 10 minutos por 50 USD. Línea: precio.")
    e = Ejes(li, 130, 890, m["bordes"])
    xs = [(k, j, q, v) for q in ("long", "short") for k, f in enumerate(m[q]) for j, v in enumerate(f) if v]
    tope = max(x[3] for x in xs)
    e.marco()
    e.hueco(m["falta"])
    e.precio(d["precio"])
    burbujas(li, e, xs, tope, {"long": "#f47230", "short": "#257de0"})
    punto(li, X0 + 10, 965, "#f47230", "largos liquidados (venta forzada)")
    punto(li, X0 + 10, 995, "#257de0", "cortos liquidados (compra forzada)")
    leyenda_area(li, 480, 985, tope, [tope, tope / 4, tope / 25])
    li.raya(X0, 1020, 26, 18)
    li.texto(X0 + 34, 1035, "sin dato: pudo haberlas y no las vimos", 16)
    li.guarda("3-liquidaciones.png")


def mapa_ordenes(d: dict) -> None:
    m = d["ordenes"]
    li = Lienzo("BTC · órdenes grandes por precio y hora", f"{d['dia_ordenes']}, hora de Ciudad de México · órdenes a mercado de una sola vez\n"
                "Grande: está entre las que mueven el 10 % del volumen de la semana. Línea: precio.")
    for i, (q, nom) in enumerate((("perpetuo", "Futuros"), ("spot", "Spot"))):
        y0 = 160 + i * 385
        e = Ejes(li, y0, y0 + 330, m["bordes"], horas=i == 1)
        xs = [(k, j, "c" if co else "v", u) for k, j, co, _, u in m[q]]
        tope = max(x[3] for x in xs)
        li.texto(X0, y0 - 9, f"{nom}: de {usd(m['U'][q])} USD en adelante · {sum(x[3] for x in m[q])} órdenes", 18, TINTA, True)
        e.marco()
        e.precio(m["precio"])
        burbujas(li, e, xs, tope, {"c": "#257de0", "v": "#f47230"})
        li.texto(X1, y0 - 9, f"círculo mayor: {usd(tope)}", 16, ancla="d")
    punto(li, X0 + 10, 975, "#257de0", "compra a mercado")
    punto(li, X0 + 10, 1005, "#f47230", "venta a mercado")
    li.texto(420, 975, "El área del círculo es el tamaño, con su escala en cada panel.", 16)
    li.texto(420, 1003, "Captura de ese día: 99,8 % de los segundos, en las nueve bolsas.", 16)
    li.guarda("4-ordenes-grandes.png")


def mapa_inventario(d: dict) -> None:
    m = d["inventario"]
    ep = sorted(m["episodios"], key=lambda x: -(x["alto"] + x["bajo"]))
    ps = [p for p in d["precio"] if p]
    lo, hi = min([min(ps)] + [x["bajo"] for x in ep]), max([max(ps)] + [x["alto"] for x in ep])
    b = [lo - 150, hi + 150]
    li = Lienzo("BTC · compra y venta pasiva grande, estimada", f"{d['dia']}, hora de Ciudad de México · futuros de tres bolsas · abiertas en los 7 días previos\n"
                f"Zona donde se vendió (o compró) a mercado al menos {usd(m['Q'])} USD netos en 5 minutos y el precio no cedió.")
    e = Ejes(li, 160, 890, b, 500, x1=780)
    e.marco()
    e.hueco(d["ejecutado"]["falta"], 0.72)
    c = li.c
    mayor, previo = max(x["usd"] for x in ep), 0.0
    for x in ep:
        color = "#008a17" if x["lado"] > 0 else "#6a4ce2"
        a, z = e.y(x["alto"]), e.y(x["bajo"])
        f = x["queda"] / x["usd"]
        x_ = max(e.x(x["t"] / 10), X0)
        c.set_source_rgba(*rgb(color), 0.55 if f >= 0.5 else 0.15)
        c.rectangle(x_, a, 780 - x_, max(z - a, 3))
        c.fill()
        if x["t"] >= 0:
            c.arc(x_, (a + z) / 2, 8, 0, 7)
            c.set_source_rgb(*rgb(color))
            c.fill()
        y = max((a + z) / 2, previo + 27)  # las etiquetas no se pisan; una raya fina las une a su zona
        previo = y
        c.set_source_rgb(*rgb("#9c9c9c"))
        c.set_line_width(1)
        c.move_to(782, (a + z) / 2)
        c.line_to(812, y)
        c.stroke()
        w = 160 * x["usd"] / mayor
        li.caja(815, y - 9, w, 18, REJA)
        li.caja(815, y - 9, w * f, 18, color)
        li.texto(985, y + 6, f"{usd(x['queda']) if x['queda'] else '0'} de {usd(x['usd'])}", 16, TINTA)
    e.precio(d["precio"])
    li.texto(815, 148, "Quedaría, estimado (USD)", 17, TINTA, True)
    punto(li, X0 + 10, 950, "#008a17", "compra pasiva (el punto verde)")
    punto(li, X0 + 10, 980, "#6a4ce2", "venta pasiva")
    n = sum(x["t"] >= 0 for x in ep)
    li.texto(480, 950, "Ese día no salió ningún punto nuevo; las franjas vienen de días antes." if not n else f"Puntos nuevos ese día: {n}.", 16)
    li.raya(480, 966, 26, 18)
    li.texto(514, 981, "sin dato: pudo haber puntos y no los vimos", 16)
    li.texto(X0, 1016, "Los datos son anónimos: es una resta de cifras, no el saldo de nadie. No sabemos si es una sola mano ni si sigue ahí.", 16, TINTA)
    li.texto(X0, 1040, "Medido: estas zonas aguantan igual que una puesta al azar (62 % contra 61 %).", 16, TINTA)
    li.guarda("5-inventario.png")


def main() -> None:
    d = json.loads((DATOS / "mapas.json").read_text())
    mapa_libro(d)
    mapa_ejecutado(d)
    mapa_liquidaciones(d)
    mapa_ordenes(d)
    mapa_inventario(d)


if __name__ == "__main__":
    main()

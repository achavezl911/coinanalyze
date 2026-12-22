"""Detectores causales: cada uno recibe series hasta un corte y devuelve instantes i en los que un sistema en vivo ya
podia avisar (todo lo que usan se conoce en i). tests/test_corte.py los recalcula con los datos cortados en T.
"""
import numpy as np
from lib import acumula, movil, ret1, suma, tercil_previo


def separa(cand, minimo):
    """Primer aviso y despues solo los que distan al menos `minimo` del ultimo dado."""
    out, ult = [], -10**9
    for i in cand:
        if i - ult >= minimo:
            out.append(i)
            ult = i
    return np.array(out, dtype=np.int64)


def cierre5(c):
    """Ultimo cierre conocido de cada cubo de 5 min completo (NaN si no hubo ninguno)."""
    m = c[:c.size // 5 * 5].reshape(-1, 5)
    out = m[:, 4].copy()
    for k in (3, 2, 1, 0):
        out = np.where(np.isfinite(out), out, m[:, k])
    return out


class Vista:
    """Lo que se sabe de un activo en cada minuto. z puede venir cortado en cualquier punto."""

    def __init__(self, z):
        self.z, self.c, self.n = z, z["c"], z["c"].size
        self.r = ret1(self.c)
        self.v2 = acumula(self.r**2)
        self.var24 = movil(self.v2, self.n, 1440)  # var24[i] usa los minutos [i - 1440, i)
        self.lc = np.log(self.c)
        self.r5 = ret1(cierre5(self.c))

    def rw(self, w):
        """rw[i] = rendimiento de los w minutos que acaban en i (cierres i - 1 e i - 1 - w)."""
        out = np.full(self.n + 1, np.nan)
        out[w + 1:] = self.lc[w:] - self.lc[:-w]
        return out

    def tercil(self):
        rv = np.sqrt(self.var24 * 1440)
        return tercil_previo(rv)  # tercil[i] conocido en i


def beta7(x, y):
    """beta[i] de y contra x con los 2016 rendimientos de 5 min cerrados antes de i."""
    q = np.isfinite(x.r5) & np.isfinite(y.r5)
    a, b = np.where(q, x.r5, np.nan), np.where(q, y.r5, np.nan)
    sxy, sxx, sx, sy = (acumula(v) for v in (a * b, a * a, a, b))
    n = a.size
    mxy, mxx, mx, my = (movil(v, n, 2016) for v in (sxy, sxx, sx, sy))
    with np.errstate(invalid="ignore", divide="ignore"):
        be = (mxy - mx * my) / (mxx - mx**2)
    return be[np.minimum(np.arange(min(x.n, y.n) + 1) // 5, n)]


def salto_btc(b, y, k=4.0, sep=30):
    """C3: BTC mueve >= k sigma en 1 min y el otro lleva menos de la mitad de beta x eso. -> (i, sentido, beta x r)."""
    n = min(b.n, y.n)
    i = np.arange(1442, n + 1)
    r, ry, be = b.r[i - 1], y.r[i - 1], beta7(b, y)[i]
    with np.errstate(invalid="ignore"):
        q = (np.abs(r) >= k * np.sqrt(b.var24[i - 1])) & (np.sign(r) * ry < 0.5 * be * np.abs(r)) & (be > 0)
    i = separa(i[q], sep)
    return i, np.sign(b.r[i - 1]), be[i - 1442] * b.r[i - 1]


def salto_propio(b, y, k=4.0, sep=30):
    """Control de C3: el otro activo salta solo (BTC mueve menos de 1 sigma en ese minuto)."""
    n = min(b.n, y.n)
    i = np.arange(1442, n + 1)
    with np.errstate(invalid="ignore"):
        q = (np.abs(y.r[i - 1]) >= k * np.sqrt(y.var24[i - 1])) & (np.abs(b.r[i - 1]) < np.sqrt(b.var24[i - 1]))
    i = separa(i[q], sep)
    return i, np.sign(y.r[i - 1])


def mueve15(b, k=3.0, sep=60, solo=0):
    """Q1 y Q2: |r de 15 min| >= k sigma(15). -> (i, z). solo = -1 deja solo las caidas."""
    r = b.rw(15)
    with np.errstate(invalid="ignore", divide="ignore"):
        z = r / np.sqrt(15 * b.var24)
        q = np.abs(z) >= k if solo == 0 else solo * z >= k
    i = separa(np.flatnonzero(q), sep)
    return i, z[i]


def cambio_oi15(oi):
    """Cambio de OI (contratos) en 15 min por marca de 5 min m: oi[m] / oi[m - 15] - 1."""
    x = oi[::5]
    out = np.full(x.size, np.nan)
    out[3:] = x[3:] / x[:-3] - 1
    return out


def cascada(b, i):
    """Q2: para avisos i, (se conoce en, cambio de OI, percentil 10 de los 30 dias anteriores). OI con 5 min de retraso."""
    d = cambio_oi15(b.z["oi"])
    m = i // 5
    bien = m < d.size
    x, p10 = np.full(i.size, np.nan), np.full(i.size, np.nan)
    x[bien] = d[m[bien]]
    for j in np.flatnonzero(bien):
        h = d[max(0, m[j] - 8640):m[j]]
        h = h[np.isfinite(h)]
        if h.size >= 4320:
            p10[j] = np.quantile(h, 0.1)
    return m * 5 + 5, x, p10


def horas(z, col):
    """Suma por hora UTC completa (NaN si falta algun minuto de mas del 5 %)."""
    x = z[col].astype(np.float64)
    h = np.arange(x.size // 60) * 60
    return suma(acumula(x), h, h + 60)


def rafaga(b):
    """Q4: hora con volumen >= percentil 90 de la misma hora UTC en los 30 dias anteriores. -> (hora, es, vale)."""
    v = horas(b.z, "pv")
    es, vale = np.zeros(v.size, bool), np.zeros(v.size, bool)
    for h in range(720, v.size):
        p = v[h - 720:h:24]
        p = p[np.isfinite(p)]
        if p.size >= 24 and np.isfinite(v[h]):
            vale[h] = True
            es[h] = v[h] >= np.quantile(p, 0.9)
    return es, vale


def subida(b, y, k=1.0, quieto=0.5):
    """Q5: horas en que y sube >= k sigma; junta = BTC tambien; sola = |BTC| < 0,5 sigma. -> (hora, z de y, junta)."""
    n = min(b.n, y.n) // 60
    i = np.arange(1, n + 1) * 60  # se conoce al cerrar la hora
    zb, zy = (x.rw(60)[i] / np.sqrt(60 * x.var24[i]) for x in (b, y))
    with np.errstate(invalid="ignore"):
        junta, sola = (zy >= k) & (zb >= k), (zy >= k) & (np.abs(zb) < quieto)
    q = junta | sola
    return i[q], zy[q], junta[q]


def cae_por_futuros(p, s, d, k=6.0, sep=900):
    """Q3 en segundos: p, s = precio de BTC perpetuo y spot por segundo (ya con el ultimo conocido), d = flujo neto del perpetuo.

    -> (i, por_futuros) con i = segundo en que ya se sabe (cierres hasta i - 1)."""
    lp, ls = np.log(p), np.log(s)
    r = np.full(p.size, np.nan)
    r[1:] = lp[1:] - lp[:-1]
    ac, ad = acumula(r**2), acumula(d.astype(np.float64))
    var = movil(ac, p.size, 3600)
    i = np.arange(3632, p.size + 1)
    r30 = lp[i - 1] - lp[i - 31]
    s30 = ls[i - 1] - ls[i - 31]
    with np.errstate(invalid="ignore"):
        q = r30 <= -k * np.sqrt(30 * var[i - 30])  # sigma de la hora anterior a la caida
        fut = (suma(ad, i - 30, i, 0) < 0) & (r30 < s30)
    j = np.flatnonzero(q)
    e = separa(i[j], sep)
    return e, fut[e - 3632]

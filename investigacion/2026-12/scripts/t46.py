"""T46 · simulacion de barreras FIJAS frente a ESCALADAS por sigma con entradas identicas (preregistro W4).
Nucleo comun de W4 y de evalua.py. Solo numpy y lib_medidas."""
from __future__ import annotations

import numpy as np

import lib_medidas as lm

COMISION_PB = 11.0
ESTRES_PB = 2.0
MIN_DIAS_ANO = 180
TOPE_TAMANO = 3.0
ESQUEMAS = ("fijo", "esc", "control", "esc_tam")


def sigma_diaria(k: dict) -> dict:
    """Prevision HAR (definicion de #33) por dia: devuelve dias, var (exp(f + s2/2)), y ln RV realizado."""
    b = lm.barras(k["t"], k["o"], k["h"], k["l"], k["c"], 300)
    dias, rv, _n = lm.rv_diaria(b["t"], b["c"])
    L = np.log(rv)
    p = lm.har_expansivo(L, dias)
    return {"dias": dias, "var": np.exp(p["har"] + p["s2"] / 2.0), "ln_rv": L, "f_har": p["har"], "s2": p["s2"]}


def tick_mensual(t, c) -> tuple[np.ndarray, np.ndarray]:
    """Tick inferido por mes: menor diferencia positiva entre precios de cierre distintos del mes."""
    mes = lm.mes_de_dia(t // lm.DIA)
    meses = np.unique(mes)
    ticks = np.empty(len(meses))
    for j, m in enumerate(meses):
        u = np.unique(c[mes == m])
        d = np.diff(u)
        ticks[j] = d[d > 0].min() if len(u) > 1 else np.nan
    return meses, ticks


def _toque(O, H, L, C, entrada, tp, sl, lado):
    """Primer toque vectorizado. Devuelve retorno bruto (cota SL en empates), retorno con empates = TP, codigo
    (0 vencimiento, 1 TP, 2 SL), ambiguo, indice de la barra de salida."""
    n = H.shape[1]
    if lado > 0:
        htp, hsl = H >= tp[:, None], L <= sl[:, None]
    else:
        htp, hsl = L <= tp[:, None], H >= sl[:, None]
    itp = np.where(htp.any(1), htp.argmax(1), n)
    isl = np.where(hsl.any(1), hsl.argmax(1), n)
    ven = (itp == n) & (isl == n)
    es_sl = (isl <= itp) & ~ven
    amb = (itp == isl) & ~ven
    i_sal = np.where(ven, n - 1, np.minimum(itp, isl))
    o_sal = O[np.arange(len(tp)), i_sal]
    p_sl = np.minimum(sl, o_sal) if lado > 0 else np.maximum(sl, o_sal)
    precio = np.where(ven, C[:, -1], np.where(es_sl, p_sl, tp))
    ret = lado * (precio / entrada - 1.0)
    ret_b = np.where(amb, lado * (tp / entrada - 1.0), ret)
    cod = np.where(ven, 0, np.where(es_sl, 2, 1))
    return ret, ret_b, cod, amb, i_sal


def simula(k: dict, fund: dict, sig: dict, horas: int, k_tp: float, k_sl: float, control: tuple[float, float] | None = (0.01, 0.005),
           desde_dia: int = 0, hasta_dia: int = 10**9) -> dict:
    """Simula, para un activo, todas las entradas (largo y corto) de las ventanas sin solape de `horas` y cada esquema.
    Devuelve un dict de vectores por operacion (primero todos los largos, luego todos los cortos)."""
    t, o, h, l, c = k["t"], k["o"], k["h"], k["l"], k["c"]
    hs, n = horas * 3600, horas * 60
    pos0 = np.flatnonzero(t % hs == 0)
    pos0 = pos0[pos0 + n <= len(t)]
    bruto = len(pos0)
    pos0 = pos0[t[pos0 + n - 1] - t[pos0] == (n - 1) * 60]
    completas = len(pos0)
    t0 = t[pos0]
    dia = t0 // lm.DIA
    # sigma del dia de la entrada (solo informacion previa) y mediana del ano anterior
    j = np.searchsorted(sig["dias"], dia)
    j_ok = (j < len(sig["dias"])) & (sig["dias"][np.minimum(j, len(sig["dias"]) - 1)] == dia)
    var = np.where(j_ok, sig["var"][np.minimum(j, len(sig["dias"]) - 1)], np.nan)
    s_h = np.sqrt(var * horas / 24.0)
    ano_dias = sig["dias"].astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    s_dias = np.sqrt(sig["var"] * horas / 24.0)
    med, ter = {}, {}
    for y in np.unique(ano_dias):
        v = s_dias[(ano_dias == y) & np.isfinite(s_dias)]
        if len(v) >= MIN_DIAS_ANO:
            med[y + 1] = float(np.median(v))
            ter[y + 1] = (float(np.percentile(v, 100 / 3)), float(np.percentile(v, 200 / 3)))
    ano = dia.astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    m_prev = np.array([med.get(y, np.nan) for y in ano])
    vale = np.isfinite(s_h) & np.isfinite(m_prev) & (dia >= desde_dia) & (dia <= hasta_dia)
    pos0, t0, dia, s_h, m_prev, ano = pos0[vale], t0[vale], dia[vale], s_h[vale], m_prev[vale], ano[vale]
    tercil = np.array([0 if s < ter[y][0] else (2 if s >= ter[y][1] else 1) for s, y in zip(s_h, ano)], dtype=np.int64)
    idx = pos0[:, None] + np.arange(n)[None, :]
    O, H, L, C = o[idx], h[idx], l[idx], c[idx]
    ent = O[:, 0]
    # costes: tick del mes de la entrada
    meses_t, ticks = tick_mensual(t, c)
    mes = lm.mes_de_dia(dia)
    dif_pb = ticks[np.searchsorted(meses_t, mes)] / ent * 1e4
    # funding acumulado
    ft, fr = fund["t"], fund["tasa"]
    cs = np.concatenate([[0.0], np.cumsum(fr)])
    if len(ft):
        f_ini, f_fin = ft[0], ft[-1] + int(fund["horas"][-1] * 3600)
    else:
        f_ini, f_fin = 1, 0
    dist = {"fijo": (k_tp * m_prev, k_sl * m_prev), "esc": (k_tp * s_h, k_sl * s_h)}
    if control is not None:
        dist["control"] = (np.full(len(ent), control[0]), np.full(len(ent), control[1]))
    out = {"t0": np.tile(t0, 2), "dia": np.tile(dia, 2), "mes": np.tile(mes, 2), "lado": np.repeat([1, -1], len(ent)),
           "sigma": np.tile(s_h, 2), "m_prev": np.tile(m_prev, 2), "tercil": np.tile(tercil, 2), "dif_pb": np.tile(dif_pb, 2),
           "ventanas_brutas": bruto, "ventanas_completas": completas, "ventanas_validas": len(ent)}
    for lado in (1, -1):
        mae = (L.min(1) / ent - 1.0) if lado > 0 else -(H.max(1) / ent - 1.0)
        mfe = (H.max(1) / ent - 1.0) if lado > 0 else -(L.min(1) / ent - 1.0)
        out.setdefault("mae", []).append(mae)
        out.setdefault("mfe", []).append(mfe)
        for nombre, (a, b) in dist.items():
            tp = ent * (1.0 + lado * a)
            sl = ent * (1.0 - lado * b)
            ret, ret_b, cod, amb, i_sal = _toque(O, H, L, C, ent, tp, sl, lado)
            fin = t0 + (i_sal + 1) * 60
            fsum = cs[np.searchsorted(ft, fin, "left")] - cs[np.searchsorted(ft, t0, "right")]
            fsum = np.where((t0 >= f_ini) & (fin <= f_fin), fsum, np.nan)
            for campo, v in (("bruto", ret * 1e4), ("bruto_b", ret_b * 1e4), ("cod", cod), ("amb", amb), ("fund", -lado * fsum * 1e4),
                             ("dur", (i_sal + 1).astype(float))):
                out.setdefault(f"{campo}_{nombre}", []).append(v)
    for clave in list(out):
        if isinstance(out[clave], list):
            out[clave] = np.concatenate(out[clave])
    # neto por tamano: comision + diferencial (+ 1 tick de deslizamiento a 1.000 USD) + funding
    for nombre in dist:
        for tam, mult in (("200", 1.0), ("1000", 2.0)):
            coste = COMISION_PB + mult * out["dif_pb"]
            out[f"neto{tam}_{nombre}"] = out[f"bruto_{nombre}"] - coste + out[f"fund_{nombre}"]
            out[f"neto{tam}b_{nombre}"] = out[f"bruto_b_{nombre}"] - coste + out[f"fund_{nombre}"]
    # ESCALADO+TAMANO: mismas barreras que esc, nominal N0 * min(TOPE, m_prev/sigma); resultado en pb de N0
    peso = np.minimum(TOPE_TAMANO, out["m_prev"] / out["sigma"])
    out["peso_tam"] = peso
    for tam in ("200", "1000"):
        out[f"neto{tam}_esc_tam"] = peso * out[f"neto{tam}_esc"]
    out["bruto_esc_tam"] = peso * out["bruto_esc"]
    out["cod_esc_tam"] = out["cod_esc"]
    return out


def tabla_esquema(r: dict, m: np.ndarray, esquema: str, tam: str = "1000") -> dict:
    """Resumen agregado de un esquema sobre la mascara m (operaciones con neto conocido)."""
    neto = r[f"neto{tam}_{esquema}"][m]
    ok = np.isfinite(neto)
    cod = r[f"cod_{esquema}"][m]
    d = {"n_bruto": int(m.sum()), "n_efectivo": int(ok.sum()),
         "p_tp": float(np.mean(cod == 1)), "p_sl": float(np.mean(cod == 2)), "p_ven": float(np.mean(cod == 0)),
         "e_bruto": float(np.mean(r[f"bruto_{esquema}"][m])), "e_neto": float(np.mean(neto[ok])), "es5": -lm.es_cola(neto[ok])}
    if f"amb_{esquema}" in r:
        d["p_amb"] = float(np.mean(r[f"amb_{esquema}"][m]))
    return d

# T26 · medida (definiciones D1..D10 y familia t26-estabilidad del preregistro). Una sola corrida.
import glob, io, json, sys, zipfile
import numpy as np
import pandas as pd

sys.path.insert(0, '/home/impl/wt-fable-investigacion/investigacion/2026-12/scripts')
import lib_medidas as L

PRIV = '/datos/investigacion/fable-1216/t26'
PUB = '/home/impl/wt-fable-investigacion/investigacion/2026-12/t26'
BV = '/datos/externo/binance-vision'
SEM, NB = 32052, 10000
E = lambda s: int(pd.Timestamp(s, tz='UTC').timestamp())
T_SEL, T_SEA = E('2024-01-01'), E('2025-07-01')
TR = ['ajuste', 'seleccion', 'sellado']
SIMS = ['BTC', 'ETH', 'SOL']
out, hip, clave = [], [], {}


def P(*a):
    out.append(' '.join(str(x) for x in a))


def H(id_, fam, hipo, var, mue, n, est, val, lo='', hi='', p='', ph='', dec='descriptivo', pre='si', nota=''):
    f = lambda v: v if isinstance(v, str) else f'{v:.6g}'
    hip.append('\t'.join([id_, 't26', fam, hipo, var, mue, str(n), est, f(val), f(lo), f(hi), f(p), f(ph), dec, pre, nota]))


def tramo(t):
    return (t >= T_SEL).astype(int) + (t >= T_SEA).astype(int)


def mes(t):
    return t.astype('datetime64[s]').astype('datetime64[M]').astype(np.int64)


def nom_mes(m):
    return str(np.datetime64(int(m), 'M'))


def lee_zips(patron, cols):
    partes = []
    for f in sorted(glob.glob(patron)):
        z = zipfile.ZipFile(f)
        d = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), header=None, usecols=cols, dtype=str)
        d = d[pd.to_numeric(d[cols[0]], errors='coerce').notna()].astype(float)
        partes.append(d.to_numpy())
    return np.vstack(partes)


def q(x, ps):
    return np.percentile(x, ps)


def boot_phi(S):
    """S: momentos por mes (M x 5: n, sx, sy, sxx, sxy). Devuelve phi y sus 10.000 replicas por bloques de mes."""
    f = lambda s: (s[..., 0] * s[..., 4] - s[..., 1] * s[..., 2]) / (s[..., 0] * s[..., 3] - s[..., 1] ** 2)
    rng = np.random.default_rng(SEM)
    idx = rng.integers(0, len(S), (NB, len(S)))
    return f(S.sum(0)), f(S[idx].sum(1))


def momentos(d, tbar, lag):
    x, y, t = d[:-lag], d[lag:], tbar[lag:]
    ok = np.isfinite(x) & np.isfinite(y)
    x, y, t = x[ok], y[ok], t[ok]
    tr, m = tramo(t), mes(t)
    res = {}
    for k in range(3):
        s = tr == k
        mm, inv = np.unique(m[s], return_inverse=True)
        bc = lambda w: np.bincount(inv, weights=w, minlength=len(mm))
        res[k] = np.column_stack([bc(np.ones(s.sum())), bc(x[s]), bc(y[s]), bc(x[s] ** 2), bc(x[s] * y[s])])
    return res


def episodios(b, m, d, z, modo):
    n = len(b)
    cand = np.nonzero(np.isfinite(z) & (np.abs(z) > 2))[0]
    eps, cur = [], 0
    while True:
        ci = np.searchsorted(cand, cur)
        if ci >= len(cand):
            break
        k = cand[ci]
        obj, u, a, c = abs(d[k]) / 2, -1, k + 1, 64
        while a < n:
            seg = np.abs(b[a:a + c] - m[k]) if modo == 'congelada' else np.abs(d[a:a + c])
            h = np.nonzero(seg <= obj)[0]
            if len(h):
                u = a + h[0]
                break
            a, c = a + c, c * 2
        if u < 0:
            eps.append((k, n - 1 - k, 1))
            break
        eps.append((k, u - k, 0))
        cur = u + 1
    return np.array(eps, dtype=np.int64).reshape(-1, 3)


def boot_mediana(dur, mm):
    grupos = [dur[mm == v] for v in np.unique(mm)]
    rng = np.random.default_rng(SEM)
    idx = rng.integers(0, len(grupos), (NB, len(grupos)))
    return np.median(dur), np.array([np.median(np.concatenate([grupos[i] for i in fila])) for fila in idx])


cob = pd.read_csv(f'{PRIV}/cobertura.csv')
phi_rep, med_rep, series5 = {}, {}, {}
T1, T7, T8, T9, T10, TM = [], [], [], [], [], []
detalle = []
for sim in SIMS:
    df = pd.read_parquet(f'{PRIV}/basis_1m_binance_{sim}.parquet')
    t, b = df['t'].to_numpy(), df['b'].to_numpy()
    # D3
    ano = t.astype('datetime64[s]').astype('datetime64[Y]').astype(int) + 1970
    for y in np.unique(ano):
        x = b[ano == y]
        c = cob[(cob.bolsa == 'binance') & (cob.simbolo == sim) & (cob.ano == y)].iloc[0]
        p = q(x, [1, 5, 50, 95, 99])
        T1.append(f'| {sim} | {y} | {len(x)} | {len(x) / c.min_perp_operado:.4f} | {c.min_perp_operado / c.filas_perp:.4f} | {x.mean():.2f} | {x.std():.2f} | '
                  + ' | '.join(f'{v:.1f}' for v in p) + f' | {(x > 0).mean():.3f} | {x.min():.0f} | {x.max():.0f} |')
    # D2
    s5 = (t // 60) % 5 == 4
    g = (t[s5] + 60) // 300
    g0, n = g.min(), int(g.max() - g.min() + 1)
    b5 = np.full(n, np.nan)
    b5[g - g0] = b[s5]
    tbar = (np.arange(n) + g0) * 300 - 60
    series5[sim] = (g0, b5)
    # D7
    ser = pd.Series(b5)
    r = ser.rolling(2016, min_periods=1008)
    m, sd = r.mean().shift(1).to_numpy(), r.std().shift(1).to_numpy()
    d = b5 - m
    with np.errstate(divide='ignore', invalid='ignore'):
        z = d / sd
    trb = tramo(tbar)
    for k in range(3):
        s = (trb == k)
        T7.append(f'| {sim} | {TR[k]} | {int(s.sum())} | {int(np.isfinite(b5[s]).sum())} | {int(np.isfinite(d[s]).sum())} | {np.nanstd(d[s]):.2f} | {np.nanmean(sd[s]):.2f} | {np.nanmean(np.abs(z[s]) > 2) if False else (np.abs(z[s][np.isfinite(z[s])]) > 2).mean():.4f} |')
    # D8
    for lag, nom in ((1, 'phi_5min'), (12, 'rho_12')):
        mo = momentos(d, tbar, lag)
        for k in range(3):
            v, reps = boot_phi(mo[k])
            lo, hi = np.percentile(reps, [2.5, 97.5])
            sv = lambda ph: (5 * lag) * np.log(0.5) / np.log(ph) if 0 < ph < 1 else np.nan
            npar, nmes = int(mo[k][:, 0].sum()), len(mo[k])
            T8.append(f'| {sim} | {TR[k]} | {nom} | {npar} | {nmes} | {v:.5f} | {lo:.5f} | {hi:.5f} | {sv(v):.1f} | {sv(lo):.1f} | {sv(hi):.1f} |')
            H(f'D8-{nom}-{sim}-{TR[k]}', 't26-descripcion', f'{nom} del desvio del basis (D8)', 'principal' if lag == 1 else 'variante 1 h',
              TR[k], f'{npar} pares / {nmes} meses', nom, v, lo, hi, nota=f'semivida {sv(v):.1f} min [{sv(lo):.1f}; {sv(hi):.1f}]')
            if lag == 1:
                phi_rep[(sim, k)] = (v, reps, npar, nmes)
            if sim == 'BTC' and k == 1 and lag == 1:
                clave['phi_BTC_seleccion'] = dict(phi=float(v), ic95=[float(lo), float(hi)], pares=npar, meses=nmes,
                                                  momentos_n_sx_sy_sxx_sxy=[float(a) for a in mo[k].sum(0)])
    # D9 / D10
    for modo in ('congelada', 'movil'):
        ep = episodios(b5, m, d, z, modo)
        k0, dur, cen = ep[:, 0], ep[:, 1] * 5.0, ep[:, 2]
        te, me = tramo(tbar[k0]), mes(tbar[k0])
        for i in range(len(ep)):
            detalle.append((sim, modo, int(tbar[k0[i]]), dur[i], int(cen[i]), d[k0[i]], z[k0[i]]))
        for k in range(3):
            s = te == k
            x = dur[s]
            p = q(x, [25, 50, 75, 90])
            n24, n72 = int((x > 1440).sum()), int((x > 4320).sum())
            imax = np.argmax(x)
            T9.append(f'| {sim} | {TR[k]} | {modo} | {len(x)} | {len(np.unique(me[s]))} | {int(cen[s].sum())} | ' + ' | '.join(f'{v:.0f}' for v in p)
                      + f' | {n24} | {n24 / len(x):.4f} | {n72} | {n72 / len(x):.4f} | {x.max() / 1440:.1f} | {nom_mes(me[s][imax])} |')
            lo = hi = ''
            if modo == 'congelada':
                v, reps = boot_mediana(x, me[s])
                med_rep[(sim, k)] = (v, reps, len(x), len(np.unique(me[s])))
                lo, hi = np.percentile(reps, [2.5, 97.5])
            H(f'D9-mediana-{sim}-{TR[k]}-{modo}', 't26-descripcion', 'mediana de la duracion de episodio (D9), min', 'principal' if modo == 'congelada' else 'variante media movil',
              TR[k], f'{len(x)} episodios / {len(np.unique(me[s]))} meses', 'mediana_min', float(p[1]), lo, hi, nota=f'P25 {p[0]:.0f} P75 {p[2]:.0f} P90 {p[3]:.0f}; censurados {int(cen[s].sum())}')
            H(f'D10-sinrev24-{sim}-{TR[k]}-{modo}', 't26-descripcion', 'fraccion de episodios sin reversion en 24 h (D10)', 'principal' if modo == 'congelada' else 'variante media movil',
              TR[k], f'{len(x)} episodios', 'fraccion', n24 / len(x), nota=f'n24={n24}; n72={n72}; mas largo {x.max() / 1440:.1f} d')
        s24 = dur > 1440
        um, cu = np.unique(me[s24], return_counts=True)
        o = np.argsort(-cu)[:6]
        tm, ct = np.unique(me, return_counts=True)
        T10.append(f'| {sim} | {modo} | {int(s24.sum())} | {len(um)} de {len(tm)} | {cu[o[:3]].sum() / max(1, s24.sum()):.2f} | ' + ', '.join(f'{nom_mes(um[i])}: {cu[i]}' for i in o) + ' |')
        if modo == 'congelada':
            for v, c_ in zip(tm, ct):
                TM.append((sim, nom_mes(v), int(c_), int((s24 & (me == v)).sum()), int(((dur > 4320) & (me == v)).sum())))
pd.DataFrame(detalle, columns=['simbolo', 'modo', 't_inicio', 'dur_min', 'censurado', 'd0_pb', 'z0']).to_csv(f'{PRIV}/episodios.csv', index=False)
pd.DataFrame(TM, columns=['simbolo', 'mes', 'episodios', 'sin_reversion_24h', 'sin_reversion_72h']).to_csv(f'{PUB}/episodios_por_mes.tsv', sep='\t', index=False)

P('## D3 · basis de 1 min sincrono, Binance, pb\n')
P('| sim | ano | N min sincronos | sincronos/perp operado | perp operado/filas | media | desv | P1 | P5 | P50 | P95 | P99 | frac>0 | min | max |\n|' + '---|' * 15)
out.extend(T1)

# D4
pr = lee_zips(f'{BV}/premium/BTCUSDT-5m-*.zip', [0, 4])
tp = L.a_segundos(pr[:, 0].astype(np.int64))
_, iu = np.unique(tp, return_index=True)
tp, pc = tp[iu], pr[iu, 1] * 1e4
g0, b5 = series5['BTC']
gi = (tp + 300) // 300 - g0
okg = (gi >= 0) & (gi < len(b5))
pg = np.full(len(b5), np.nan)
pg[gi[okg]] = pc[okg]
tb = (np.arange(len(b5)) + g0) * 300 - 60
ya = tb.astype('datetime64[s]').astype('datetime64[Y]').astype(int) + 1970
P('\n## D4 · basis BTC (ultimas operaciones) frente al premiumIndex oficial, barras de 5 min\n')
P('| ano | N pares | N velas de prima | corr niveles | corr diferencias | media basis-prima pb | desv de la diferencia pb | media prima pb | media basis pb |\n|' + '---|' * 9)
for y in list(np.unique(ya)) + ['global']:
    s = np.ones(len(b5), bool) if y == 'global' else ya == y
    ok = s & np.isfinite(b5) & np.isfinite(pg)
    ok2 = ok[1:] & ok[:-1]
    cn = np.corrcoef(b5[ok], pg[ok])[0, 1]
    cd = np.corrcoef(np.diff(b5)[ok2], np.diff(pg)[ok2])[0, 1]
    df_ = b5[ok] - pg[ok]
    P(f'| {y} | {int(ok.sum())} | {int((s & np.isfinite(pg)).sum())} | {cn:.4f} | {cd:.4f} | {df_.mean():.3f} | {df_.std():.3f} | {pg[ok].mean():.2f} | {b5[ok].mean():.2f} |')
    if y == 'global':
        H('D4-corr-niveles', 't26-descripcion', 'basis BTC vs premiumIndex (D4)', 'niveles', '2020-01..2026-11', int(ok.sum()), 'pearson', cn, nota='criterio >= 0,90')
        H('D4-corr-difs', 't26-descripcion', 'basis BTC vs premiumIndex (D4)', 'primeras diferencias', '2020-01..2026-11', int(ok2.sum()), 'pearson', cd)
        H('D4-dif-media', 't26-descripcion', 'basis BTC vs premiumIndex (D4)', 'basis - prima', '2020-01..2026-11', int(ok.sum()), 'media_pb', df_.mean(), nota=f'desv {df_.std():.3f} pb; criterio |dif| <= 2 pb')

# D5 / D6
P('\n## D5 · funding pagado de Binance por lado (el LARGO paga la suma; el CORTO cobra la misma cifra)\n')
P('| sim | ano | pagos | suma % nominal (largo paga) | media por pago pb | frac pagos > 0 | pagos 8h/4h/2h/otros | media pb por hora |\n|' + '---|' * 8)
T6 = []
for sim in SIMS:
    fr = lee_zips(f'{BV}/funding/{sim}USDT-fundingRate-*.zip', [0, 1, 2])
    tf = (np.round(L.a_segundos(fr[:, 0].astype(np.int64)) / 3600) * 3600).astype(np.int64)
    _, iu = np.unique(tf, return_index=True)
    tf, hh, ta = tf[iu], fr[iu, 1], fr[iu, 2]
    yf = tf.astype('datetime64[s]').astype('datetime64[Y]').astype(int) + 1970
    for y in np.unique(yf):
        s = yf == y
        c = [int((hh[s] == v).sum()) for v in (8, 4, 2)]
        P(f'| {sim} | {y} | {int(s.sum())} | {ta[s].sum() * 100:.3f} | {ta[s].mean() * 1e4:.3f} | {(ta[s] > 0).mean():.3f} | {c[0]}/{c[1]}/{c[2]}/{int(s.sum()) - sum(c)} | {ta[s].sum() / hh[s].sum() * 1e4:.4f} |')
        if sim == 'BTC' and y == 2024:
            clave['funding_BTC_2024'] = dict(pagos=int(s.sum()), suma_pct=float(ta[s].sum() * 100), media_pb=float(ta[s].mean() * 1e4))
    dt = np.diff(tf)
    hueco = dt > 1.5 * hh[1:] * 3600
    ha, hb = tf[:-1][hueco], tf[1:][hueco]
    cs = np.concatenate([[0.0], np.cumsum(ta)])
    for Hh, nomH in ((4, '4 h'), (24, '24 h'), (72, '3 d'), (216, '9 d')):
        ini = np.arange(tf[0], tf[-1] - Hh * 3600 + 1, 3600)
        coste = (cs[np.searchsorted(tf, ini + Hh * 3600, side='right')] - cs[np.searchsorted(tf, ini, side='right')]) * 1e4
        val = np.ones(len(ini), bool)
        for a, b_ in zip(ha, hb):
            val &= ~((ini < b_) & (ini + Hh * 3600 > a))
        tri = tramo(ini)
        for k in range(3):
            s = val & (tri == k)
            x = coste[s]
            p = q(x, [5, 50, 95])
            T6.append(f'| {sim} | {TR[k]} | {nomH} | {len(x)} | {len(x) * 1.0 / Hh:.0f} | {x.mean():.2f} | {p[0]:.2f} | {p[1]:.2f} | {p[2]:.2f} | {(np.abs(x) > 11).mean():.3f} | {(x > 11).mean():.3f} |')
            H(f'D6-{sim}-{TR[k]}-{Hh}h', 't26-descripcion', 'coste de funding de mantener H para un largo (D6), pb', nomH, TR[k], f'{len(x)} ventanas horarias (~{len(x) / Hh:.0f} no solapadas)', 'media_pb', x.mean(), nota=f'P5 {p[0]:.2f} P50 {p[1]:.2f} P95 {p[2]:.2f}; frac |coste|>11pb {(np.abs(x) > 11).mean():.3f}')
    P(f'<!-- {sim}: pagos {len(tf)}, huecos en la serie de pagos: {int(hueco.sum())} -->')
P('\n## D6 · coste de funding de mantener H para un LARGO (pb; el corto, signo opuesto). Ventanas con inicio cada hora\n')
P('| sim | tramo | H | N ventanas | N efectivo (no solapadas) | media | P5 | P50 | P95 | frac abs>11 pb | frac >11 pb |\n|' + '---|' * 11)
out.extend(T6)

P('\n## D7 · desvio respecto a la media de 7 d anteriores (barras de 5 min)\n')
P('| sim | tramo | barras | con basis | con desvio | desv del desvio pb | s media pb | frac abs(z)>2 |\n|' + '---|' * 8)
out.extend(T7)
P('\n## D8 · AR(1) del desvio; IC 95 % por bloques de mes\n')
P('| sim | tramo | estadistico | pares | meses | valor | IC inf | IC sup | semivida min | sv (IC inf) | sv (IC sup) |\n|' + '---|' * 11)
out.extend(T8)
P('\n## D9-D10 · episodios abs(z)>2 hasta reducir el desvio a la mitad (duraciones en min)\n')
P('| sim | tramo | media | episodios | meses | censurados | P25 | mediana | P75 | P90 | >24 h | frac | >72 h | frac | mas largo d | mes del mas largo |\n|' + '---|' * 16)
out.extend(T9)
P('\n## D10 · concentracion por mes de los episodios sin reversion en 24 h (todos los tramos)\n')
P('| sim | media | casos >24 h | meses con algun caso | cuota de los 3 meses peores | meses con mas casos |\n|' + '---|' * 6)
out.extend(T10)

# Familia t26-estabilidad
pru = []
for nomb, rep, est in (('phi', phi_rep, 'dif_phi'), ('mediana', med_rep, 'dif_mediana_min')):
    for sim in SIMS:
        for a, b_ in ((0, 1), (1, 2)):
            va, ra, na, ma = rep[(sim, a)]
            vb, rb, nb, mb = rep[(sim, b_)]
            dr = rb - ra
            lo, hi = np.percentile(dr, [2.5, 97.5])
            pru.append([nomb, sim, f'{TR[b_]} - {TR[a]}', vb - va, lo, hi, float(np.ravel(L.p_bilateral(dr, 0.0))[0]), f'{nb}/{mb} vs {na}/{ma}', est])
ph = L.holm([x[6] for x in pru])
P('\n## Familia t26-estabilidad (12 pruebas, Holm 5 %)\n')
P('| id | cifra | sim | contraste | diferencia | IC inf | IC sup | p bruta | p Holm | decision | N (unidades/meses) |\n|' + '---|' * 11)
for i, x in enumerate(pru):
    dec = 'cambia' if ph[i] < 0.05 else 'no se rechaza estabilidad'
    P(f'| E{i + 1} | {x[0]} | {x[1]} | {x[2]} | {x[3]:.5f} | {x[4]:.5f} | {x[5]:.5f} | {x[6]:.4f} | {ph[i]:.4f} | {dec} | {x[7]} |')
    H(f'E{i + 1}', 't26-estabilidad', f'{x[0]} no cambia entre tramos ({x[1]})', x[2], x[2], x[7], x[8], x[3], x[4], x[5], x[6], float(ph[i]), dec)

# Secundario: otras bolsas (BTC, 2023-01..)
P('\n## Secundario · basis BTC por bolsa, 2023-01..2026-11 (1 min sincrono; correlacion con Binance en barras de 5 min)\n')
P('| bolsa | N min | media pb | desv pb | P5 | P50 | P95 | frac>0 | corr 5 min con Binance | N pares |\n|' + '---|' * 10)
g0b, bb = series5['BTC']
for bolsa in ('binance', 'bybit', 'okx'):
    df = pd.read_parquet(f'{PRIV}/basis_1m_{bolsa}_BTC.parquet')
    df = df[df.t >= E('2023-01-01')]
    t, b = df['t'].to_numpy(), df['b'].to_numpy()
    s5 = (t // 60) % 5 == 4
    gi = (t[s5] + 60) // 300 - g0b
    o = np.full(len(bb), np.nan)
    kk = (gi >= 0) & (gi < len(bb))
    o[gi[kk]] = b[s5][kk]
    ok = np.isfinite(o) & np.isfinite(bb)
    cc = np.corrcoef(o[ok], bb[ok])[0, 1]
    p = q(b, [5, 50, 95])
    P(f'| {bolsa} | {len(b)} | {b.mean():.2f} | {b.std():.2f} | {p[0]:.1f} | {p[1]:.1f} | {p[2]:.1f} | {(b > 0).mean():.3f} | {cc:.4f} | {int(ok.sum())} |')
    if bolsa != 'binance':
        H(f'SEC-{bolsa}', 't26-descripcion', 'basis BTC depende de la bolsa (secundario)', bolsa, '2023-01..2026-11', int(ok.sum()), 'pearson_5min_vs_binance', cc, nota=f'media {b.mean():.2f} pb, desv {b.std():.2f} pb')

P('\n## Cifras clave\n')
P('```\n' + json.dumps(clave, indent=1) + '\n```')
open(f'{PUB}/tablas_agregadas.md', 'w').write('# T26 · tablas agregadas (salida de scripts/t26_mide.py)\n\n' + '\n'.join(out) + '\n')
open(f'{PUB}/HIPOTESIS.tsv', 'w').write('id\tmodulo\tfamilia\thipotesis\tvariante\tmuestra\tn_efectivo\testadistico\tvalor\tic95_inf\tic95_sup\tp_bruta\tp_holm\tdecision\tpreregistrada\tnota\n' + '\n'.join(hip) + '\n')
json.dump(clave, open(f'{PRIV}/cifras_clave.json', 'w'), indent=1)
print('\n'.join(out))

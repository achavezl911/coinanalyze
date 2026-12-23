"""Las lineas que cambian, con casos hechos a mano: la mascara de meses, D1 sin el mes, la ballena de T52 y el OI por la fila que cierra."""
import json
import subprocess
import sys

import numpy as np
import pytest
from conftest import T12

LISTA = "bolsa\tmercado\tsimbolo\tmes\thoras_completas\thoras\nbybit\tspot\tBTC\t2020-02\t10\t696\nbinance\tperpetuo\tSOL\t2020-03\t10\t744\n"


@pytest.fixture
def cinta(tmp_path):
    (tmp_path / "_control").mkdir()
    (tmp_path / "_control" / "meses_sin_dato.tsv").write_text(LISTA, encoding="utf-8")
    return tmp_path


def corre(arbol, brazo, estudio, cinta, codigo, **mas):
    """El codigo corre en otro proceso con los guiones de un arbol: los tres estudios tienen modulos con el mismo nombre."""
    entorno = {"REP2_V2": str(cinta), "REP2_MESES": "1", "TBAL_DATOS": str(cinta), "TDISC_SALIDA": str(cinta), "TCTX_DATOS": str(cinta), "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"} | mas
    cab = f"import sys, json\nsys.path.insert(0, {str(arbol / brazo / T12 / estudio / 'scripts')!r})\nimport numpy as np\nimport pandas as pd\n"
    r = subprocess.run([sys.executable, "-c", cab + codigo], capture_output=True, text=True, check=False, env=entorno)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.splitlines()[-1])


def test_mascara(cinta, monkeypatch):
    import rep2_meses

    monkeypatch.setattr(rep2_meses, "V2", str(cinta))
    d = rep2_meses.fuera("BTC", "spot", 100, 1440, modo=1)
    assert np.flatnonzero(d).tolist() == list(range(31, 60))  # febrero de 2020: 29 dias tras los 31 de enero
    assert rep2_meses.fuera("BTC", "spot", 60 * 24, 60, modo=1).sum() == 29 * 24
    assert not rep2_meses.fuera("ETH", "spot", 100, 1440, modo=1).any()
    assert rep2_meses.fuera("ETH", "spot", 100, 1440, modo=2).sum() == 29  # estricto: sale para las tres monedas
    assert not rep2_meses.fuera("BTC", "spot", 100, 1440, modo=0).any()
    assert not rep2_meses.fuera("SOL", "perpetuo", 100, 1440, "bybit", 1).any()  # la fila es de Binance


def test_cada_cambio_esta_en_su_arbol(arbol):
    import prepara

    for e, f, brazos, _, ahora, _ in prepara.CAMBIOS:
        for b in brazos:
            if e in prepara.BRAZOS[b]:
                assert (arbol / b / T12 / e / f).read_text(encoding="utf-8").count(ahora) == 1
    assert not (arbol / "viejo" / T12 / "tbalc" / "scripts" / "rep2_meses.py").exists()


def test_d1_no_usa_ni_juzga_el_mes_que_falta(arbol, cinta):
    """Un histograma igual todos los dias salvo el mes que falta, que trae la mitad del dinero en ordenes enormes: nada de eso se ve."""
    x = corre(arbol, "nuevo", "tbalc", cinta, """
import d1_umbral as D
from lib import N_DIA, DATOS
z = {}
for a in D.ACTIVOS:
    for m in ("perpetuo", "spot"):
        h = np.zeros((N_DIA, D.KMAX)); h[:, 80] = 90.0; h[:, 100] = 10.0
        h[31:60, 140] = 1000.0
        for j in range(3): z[f"{a}_{m}_{j}"] = h
np.savez(DATOS / "d1_hist.npz", **z)
hs = D.histogramas()
r = {}
for k in (("BTC", "spot"), ("ETH", "spot")):
    u = D.reglas(hs[k][0])["V3"]
    r[k[0]] = [int(np.isfinite(u[:31]).sum()), int(np.isfinite(u[31:60]).sum()), int(np.flatnonzero(np.isfinite(u[60:]))[0]) + 60, float(np.nanmax(u)), float(hs[k][1][40].sum())]
print(json.dumps(r))""")
    ln = np.log(10) / 20
    assert x["BTC"][:3] == [24, 1, 67]  # el dia 31 aun mira 7 dias buenos; despues, nada hasta 7 dias tras el mes
    assert x["BTC"][3] == pytest.approx(np.exp(100 * ln))  # justo el 10 % de arriba: el cubo 100 entero
    assert x["BTC"][4] == 0  # el dia de febrero no se juzga
    assert x["ETH"][1] == 29 and x["ETH"][3] > np.exp(140 * ln)  # a ETH no le falta el mes


def test_ballena_sin_dato_no_es_cero(arbol, cinta):
    """SOL con flujo normal, un mes sin filas y flujo normal otra vez: ni un aviso sale del mes, ni de las 168 horas siguientes, ni hasta juntar 360 horas buenas."""
    codigo = """
import cambios as K
rng = np.random.default_rng(1)
H = 140 * 24
filas = []
for h in range(H):
    if 60 * 24 <= h < 91 * 24: continue        # marzo de 2020 no tiene filas
    for lado in ("compra", "venta"):
        filas.append((s_, h, lado, 60, 5000, 1e6))
        filas.append((s_, h, lado, 100, 2, float(rng.uniform(1, 2)) * 1e6))
g = pd.DataFrame(filas, columns=["simbolo", "hora", "lado", "cubo", "n", "usd"])
z = {}
K.dispara = lambda x, e, *a: z.update(x=x) or K.tabla([])
K.ballena(g, s_, H * 60)
x = z["x"]
print(json.dumps([int(np.isfinite(x[60*24:91*24]).sum()), int(np.isfinite(x[91*24:91*24+168]).sum()), int(np.flatnonzero(np.isfinite(x[91*24:]))[0]), int(np.isfinite(x[:60*24]).sum())]))"""
    assert corre(arbol, "nuevo", "tdisc", cinta, "s_ = 'SOL'\n" + codigo) == [0, 0, 168 + 360, 60 * 24 - 168 - 360]  # y la desviacion de 30 dias pide 360 horas buenas
    muda, tras, _, _ = corre(arbol, "viejo", "tdisc", cinta, "s_ = 'SOL'\n" + codigo)
    assert muda == 31 * 24 and tras == 168  # el programa de antes las leia como flujo 0


def test_oi_por_la_fila_que_cierra(arbol, cinta):
    """Dos lecturas a mano: marca 00:00 (fila 00:04) y marca 00:05 (fila 00:09)."""
    d = cinta / "velas_1m" / "bolsa=binance" / "mercado=perpetuo" / "simbolo=BTC" / "mes=2020-01"
    d.mkdir(parents=True)
    x = corre(arbol, "con", "tctxc", cinta, f"""
import base, duckdb
con = duckdb.connect(); con.execute("SET TimeZone='UTC'")
con.execute("COPY (SELECT TIMESTAMPTZ '2020-01-01 00:00:00+00' + INTERVAL (i) MINUTE AS ts, CASE i WHEN 4 THEN 100.0 WHEN 9 THEN 110.0 WHEN 14 THEN 0.0 END AS oi_base FROM range(20) t(i)) TO '{d}/datos.parquet' (FORMAT parquet)")
s, e = base.oi_cinta(con, "BTC")
print(json.dumps([{{int(i): float(v[i]) for i in np.flatnonzero(np.isfinite(v))}} for v in (s, e)]))""")
    assert x == [{"5": 100.0, "10": 110.0}, {"0": 100.0, "5": 110.0}]  # sabido a las 00:05 y 00:10; con marca 00:00 y 00:05; el 0 no es un dato

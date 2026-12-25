"""FIN1-N9 · la mitad de la historia de tools/archivo/repone_oi.py: la muestra dice lo mismo que hace --escribe, y una carpeta de salida
que no vale se dice antes de bajar nada."""
import re
from datetime import UTC, date, datetime, timedelta

import pytest
from test_repone_oi_historia_pg import (  # noqa: F401 - fixtures
    BTC,
    UN_DIA,
    _pone,
    ahora,
    c,
    d0,
    historia,
    nombre,
    r,
    sin_prisa,
)


def cuentas(dicho: str) -> list[tuple]:
    return re.findall(r"^lote (del \S+ al \S+): \w+=(\d+) .*?resumenes=(\d+) identicos=(\d+) completados=(\d+) sesiones=(\d+) huecos=(\d+)", dicho, re.M)


@pytest.mark.parametrize("rechazado", [None, 7, 8, 9, 10])
async def test_la_muestra_cuenta_las_sesiones_que_llena_escribir(c, d0, tmp_path, capsys, rechazado):  # noqa: F811
    """El dia que no se escribe (su resumen es otro) no llena la sesion que comparte con el dia de antes, aunque vaya en otro lote."""
    if rechazado:
        await c.execute("INSERT INTO open_interest_daily VALUES($1,$2,$3,1,1,1,1,288,288,now())", d0 - rechazado * UN_DIA, BTC, r.TABLAS["open_interest"][1])
    dias, _ = historia(tmp_path / "h.tsv", d0 - 12 * UN_DIA, d0 + 2 * UN_DIA)  # los lotes parten entre d0-9 y d0-10
    rc = await _pone(c, dias, escribe=False)
    muestra = cuentas(capsys.readouterr().out)
    assert await _pone(c, dias) == rc == (3 if rechazado else 0)
    escrito = cuentas(capsys.readouterr().out)
    assert len(muestra) == 5 and any(int(x[5]) for x in muestra) and muestra == escrito


@pytest.mark.parametrize("como", ["ya_existe", "sin_madre"])
def test_una_carpeta_de_salida_que_no_vale_se_dice_antes_de_bajar(tmp_path, como):
    salida = tmp_path if como == "ya_existe" else tmp_path / "no/hay"
    ayer = datetime.now(UTC).date() - timedelta(days=9)
    args = r.argumentos(["extrae-historia", "--desde", str(ayer), "--hasta", str(ayer), "--publico", str(tmp_path / "p"), "--baja",
                         "--propias", str(tmp_path / "x"), "--salida", str(salida)])
    pedidas = []
    with pytest.raises(r.Para) as e:
        r.extrae_historia(args, pide=pedidas.append)
    assert e.value.rc == 2 and str(salida) in str(e.value) and not pedidas


def test_una_carpeta_que_no_existe_vale(tmp_path):
    """El control: con la salida buena se llega a lo siguiente, que es leer las propias (aqui no hay)."""
    dia = date(2026, 7, 1)
    args = r.argumentos(["extrae-historia", "--desde", str(dia), "--hasta", str(dia), "--publico", str(tmp_path / "p"),
                         "--propias", str(tmp_path / "x"), "--salida", str(tmp_path / "s")])
    with pytest.raises((r.Para, OSError)) as e:
        r.extrae_historia(args)
    assert "--salida" not in str(e.value) and not (tmp_path / "s").exists()

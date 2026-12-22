"""L24-R3b: UNA senal mientras corre el smoke del candidato. La espera de humo_una_vez es un «IFS= read», y la guarda corre dentro de el:
con IFS vacio ninguna lista se parte, no se deshace ni una unidad y un recolector queda parado y callado."""
import pytest
from test_deploy_transicion import HUMO, A, B, C, _coherente, _con_b
from test_deploy_wrapper import _current, _log, _resultado
from test_l24r_silencio import ORDENES, RAIZ, _destino, _nombradas, _paradas, _pide

MANDA = f"""
if [ "$1" != --captura ] && [ -e "$SB/senal" ] && [ "$SB/opt/current" -ef "$SB/opt/releases/$(< "$SB/senal-en")" ]; then
  {RAIZ}
  s=$(< "$SB/senal"); rm "$SB/senal"; sleep 0.5; kill -"$s" "$raiz"; sleep 1
fi
"""


@pytest.mark.parametrize("senal", ["TERM", "HUP", "INT"])
@pytest.mark.parametrize("orden", ORDENES)
def test_una_senal_mientras_corre_el_smoke_del_candidato(tmp_path, orden, senal):
    b = _con_b(tmp_path / "sb", HUMO.replace("# smoke-captura: 1\n", "# smoke-captura: 1\n" + MANDA))
    (b["sb"] / "senal-en").write_text(_destino(orden)); (b["sb"] / "senal").write_text(senal)
    antes = _paradas(b)
    r = _pide(b, orden)
    res = _resultado(b)
    assert r.returncode != 0 and not (b["sb"] / "senal").exists() and _current(b) == B, (r.returncode, r.stderr[-800:])
    assert _paradas(b) - antes <= _nombradas(res["motivo"]), ("parada y callada", _paradas(b), res)
    _coherente(b, B, A, fuera=(C,))  # enlace, unidades y procesos, los de B
    assert res["resultado"] == "revertido", res

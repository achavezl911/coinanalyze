"""SEN-1 (sospechoso del informe OJO-6) · la ruptura decia «cierre mas alla de la barrera» con el ultimo precio, sin ningun cierre de vela fuera."""

from test_sen1_toque import RESISTENCIA, lee, velas


def test_con_el_ultimo_precio_fuera_y_ningun_cierre_no_se_dice_cierre():
    dentro = velas([106.0, 107.0, 108.0, 109.5])
    assert all(b["close"] < RESISTENCIA["high"] for b in dentro)
    _, ev = lee("ruptura", "long", dentro, 111.0)
    precio, = [r for r in ev["requisitos"] if "mas alla de la barrera" in r["requisito"]]
    assert (precio["requisito"], precio["estado"]) == ("precio mas alla de la barrera", "cumple")
    assert precio["detalle"] == "ultimo precio 111.0, no un cierre de vela, respecto de frontera 110.0"
    acepta = next(r for r in ev["requisitos"] if r["requisito"] == "aceptacion fuera del nivel")
    assert (acepta["estado"], acepta["detalle"]) == ("pendiente", "0 cierres al otro lado")  # los cierres los cuenta este
    assert ev["state"] == "CANDIDATO"


def test_ningun_requisito_de_la_ruptura_habla_de_cierre_con_un_precio_que_no_lo_es():
    _, ev = lee("ruptura", "short", velas([101.0, 100.5]), 98.0)
    assert [r["requisito"] for r in ev["requisitos"] if "cierre" in r["requisito"]] == []

"""HIPOTESIS.tsv: una fila por contraste hecho, mas lo EXPLORATORIO y cada variante de calculo que se probo y se descarto."""
import csv
import os
from collections import Counter

from lib import AQUI, RESULTADOS

FAMILIAS = (("T54", "a1_volatilidad"), ("T54", "a2_volatilidad"), ("T54", "a3_direccion"), ("T54 banco", "q54_familia"),
            ("T56", "c1_familia"), ("T56", "c2_familia"), ("T56", "c3_cobrar"), ("T34b", "c4_externo"), ("T56 banco", "q56_familia"),
            ("T54 estacional", "b_familia"))
EXPLORATORIO = (
    ("T54", "a1_duracion", "Cuanto dura la volatilidad de mas, por 8 tramos (anunciado en el preregistro como descriptivo)"),
    ("T54", "a_movimiento", "Movimiento absoluto y fraccion de subidas en evento y control (descriptivo anunciado)"),
    ("T54 banco", "q54_1_quien", "Contra fin de semana, parte del volumen que es perpetuo, prima (secundarios anunciados)"),
    ("T54 banco", "q54_2_por_lado", "Media por lado y cuanto se pasa del stop el minuto que lo toca: anadido despues de ver que largos + cortos suma 0"),
    ("T54 banco", "q54_3_liquidaciones", "Liquidaciones de verdad en 11 eventos desde 2026-08-18"),
    ("T54 banco", "q54_5_rasgos", "Rasgos de las rupturas trampa"),
    ("T56", "c2_regimen", "Adelanto por ano, estado del mercado y fin de semana"),
    ("T56", "c3_retraso", "Cobro del adelanto con retraso de 0, 1, 5 y 30 s"),
    ("T34b", "c4_otras", "S&P, VIX, tipos a 2 y 10 anos, monedas estables; ETH y SOL"),
    ("T34b", "c4_tabla2x2", "Tabla Nasdaq x dolar, mismo dia y 24 h despues"),
    ("T56", "c4_ethbtc", "ETH/BTC contra BTC por ano"),
    ("T56 banco", "q56_1_control", "Q1 con control sin avisos solo en las 2 h anteriores (el preregistrado excluye tambien las 2 h posteriores)"),
    ("T56 banco", "q56_2_real", "Q2 con liquidaciones de verdad en vez de caida de OI"),
    ("T56 banco", "q56_2_cotejo", "Cuanto se parece la caida de OI a las liquidaciones"),
    ("T54 estacional", "b_sesiones", "Medias por sesion con los cortes de la ruta actual y el de Nueva York"),
    ("T54 estacional", "b_regimen", "Perfil horario por estado del mercado"),
    ("T56", "c1_error", "Tamano del error de C1 en unidades de correlacion, y C1 con purga de 7 dias"),
    ("T56 banco", "q56_purga", "Las mismas celdas con un dia de purga entre tramos"),
    ("todas", "v_replica", "R0: cifras principales rehechas con otro codigo y con las velas de la cinta"),
    ("todas", "r_robustez", "R2-R5: nivel a la misma distancia, misma franja horaria, dolar un dia mas tarde, control sin repetir"),
    ("T34b", "r_rodante", "R4c: correlacion rodante de 60 dias con lo externo"),
)
DESCARTADAS = (
    ("todas", "Intervalos secundarios con 2.000 o 4.000 replicas", "El encargo fija 10.000", "10.000 en todas partes; ninguna clase cambia"),
    ("T54", "Columna clase de a_movimiento", "Decia DESCRIPTOR en toda fila con n >= 30, aunque su IC incluyera 0", "No hay contraste ahi: dice «descriptivo, sin contraste»"),
    ("T56", "C1 beta", "La beta por dia contaba como 0 los dias sin datos de SOL en 2020", "Ausente no es 0: ahora queda fuera; el contraste C1 no usa la beta"),
    ("T56", "Segundos sin operaciones", "El ultimo precio se arrastraba sin limite en los huecos de la fuente", "Limite de 60 s; C2 a 1 s, C3 con retraso y Q3 rehechos"),
    ("T56 banco", "T56-Q3 control al azar", "Excluia horas con un aviso POSTERIOR", "Miraba al futuro: ahora solo excluye avisos de los 30 min anteriores"),
    ("T56 banco", "Emparejado de Q2 y Q5 en orden de fecha", "Los primeros anos agotaban las parejas y seleccion quedaba vacia",
     "Orden al azar con semilla y dentro del mismo tramo; mismas conclusiones"),
    ("T54 banco", "T54-Q2 media de largos y cortos juntos", "Da 0 por construccion con barreras simetricas", "No informa: se publica por lado"),
    ("T54 estacional", "B1 con ganancia negativa", "La regla bilateral daba DESCRIPTOR a un perfil que empeora", "La hipotesis es ganancia > 0: negativa = RUIDO"),
    ("T54 estacional", "B1 en el tramo usado con el perfil de 2023", "Quedaba sin datos por el corte de anos", "Se evalua con el perfil de 2024"),
)


def main():
    filas = []
    for tarea, fich in FAMILIAS:
        with open(f"{RESULTADOS}/{fich}.tsv", encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                fam = r.get("familia", "C4")
                filas.append([tarea, fam, r.get("celda", r.get("prueba")), "replica sin Holm comun" if "replica" in fam else "preregistrada",
                              r.get("n_aj", r.get("n")), r["p_holm"], r.get("n_se", "NA"), r["clase"], f"resultados/{fich}.tsv", ""])
    contrastes = len(filas)
    for tarea, fich, nota in EXPLORATORIO:
        with open(f"{RESULTADOS}/{fich}.tsv", encoding="utf-8") as f:
            n = sum(1 for _ in f) - 1
        filas.append([tarea, "-", fich, "EXPLORATORIO", n, "NA", "NA", "no decide", f"resultados/{fich}.tsv", nota + f" ({n} filas)"])
    for tarea, que, era, ahora in DESCARTADAS:
        filas.append([tarea, "-", que, "variante descartada", "NA", "NA", "NA", "descartada", "-", f"{era}. {ahora}."])
    with open(os.path.join(AQUI, "HIPOTESIS.tsv"), "w", encoding="utf-8") as f:
        f.write("id\ttarea\tfamilia\tcelda\torigen\tn_ajuste\tp_holm\tn_seleccion\tclase\tfichero\tnota\n")
        for k, r in enumerate(filas, 1):
            f.write("\t".join(map(str, [f"H{k:03d}", *r])) + "\n")
    print(contrastes, "contrastes,", len(EXPLORATORIO), "tablas exploratorias,", len(DESCARTADAS), "variantes descartadas")
    for (fam, cl), n in sorted(Counter((r[1], r[7]) for r in filas[:contrastes]).items()):
        print(fam, cl, n)


if __name__ == "__main__":
    main()

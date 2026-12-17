"""Ensambla los entregables agregados: HIPOTESIS.tsv (todas las familias), PREREGISTROS.tsv (principal + modulos),
copia de cada preregistro a preregistro/ y HASHES.tsv de los ficheros privados. Idempotente."""
import csv, hashlib, os, shutil, sys

W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIV = "/datos/investigacion/fable-1216"
MODULOS = ("m1", "m2", "mercados-t32", "t26", "t41")
CAB = "id modulo familia hipotesis variante muestra n_efectivo estadistico valor ic95_inf ic95_sup p_bruta p_holm decision preregistrada nota".split()

# ---- familia T46 (del principal), a partir de las tablas de w4/
HIP = {"D=": ("{c}: el escalado por sigma reduce el ES5 frente al fijo (D < 0)", "D = media de ln(ES5 esc / ES5 fijo)"),
       "dE=": ("{c}: el escalado no empeora la esperanza neta (dE > -2 pb)", "dE = E neta esc - fijo (pb)"),
       "D_tam": ("{c}/S3: escalado + tamano inverso a sigma frente al fijo, ES5 (D_tam < 0)", "D_tam"),
       "dE_tam": ("{c}/S3: escalado + tamano, esperanza neta", "dE_tam (pb)"),
       "S4": ("{c}/S4: el escalado estabiliza la frecuencia de stop entre terciles de sigma (S4 > 0)", "S4 = |dif SL fijo| - |dif SL esc|"),
       "S5": ("{c}/S5: la cola en unidades de sigma es menor con el escalado (S5 < 0)", "S5 = ln(ES5/sigma esc / fijo)")}
DECIDE = {("P", "D="): "P", ("S1", "D="): "S1", ("S2", "D="): "S2", ("P", "D_tam"): "S3", ("P", "S4"): "S4", ("P", "S5"): "S5"}
VARIANTE = {"P": "4 h, TP 0,8566 sigma / SL 0,4283 sigma", "S1": "24 h, mismas barreras en sigmas", "S2": "4 h, forma 2 sigma / 1 sigma"}


def filas_t46():
    out, n = [], 0
    for fich in ("t46_diseno.tsv", "t46_sellado.tsv"):
        filas = [l.rstrip("\n").split("\t") for l in open(f"{W}/w4/{fich}") if not l.startswith("#")][1:]
        holm = {(f[2], f[4]): f[8] for f in filas if f[0] == "holm"}
        for f in filas:
            if f[0] == "holm" or f[3] != "todos":
                continue
            clave = next(k for k in HIP if f[4].startswith(k) and (k != "D=" or f[4].startswith("D=")) and not (k == "S4" and not f[4].startswith("S4")))
            if f[4].startswith("D_tam"):
                clave = "D_tam"
            if f[4].startswith("dE_tam"):
                clave = "dE_tam"
            v, lo, hi = float(f[7]), float(f[8]), float(f[9])
            fam = DECIDE.get((f[0], clave))
            ph = holm.get((f[2], fam), "NA") if fam else "NA"
            signo = "IC > 0" if lo > 0 else "IC < 0" if hi < 0 else "IC incluye 0"
            if clave == "D=":
                lectura = "REFUTA la reduccion de cola" if lo > 0 else "CONFIRMA" if hi < 0 else "no decide"
            elif clave == "dE=":
                lectura = "no inferior (IC inf > -2)" if lo > -2 else "inferior" if hi < -2 else "no decide la no inferioridad"
            elif clave == "D_tam":
                lectura = "el tamano no baja el ES5 en pb" if lo > 0 else "baja el ES5" if hi < 0 else "no decide"
            elif clave == "dE_tam":
                lectura = "coste del tamano variable" if hi < 0 else "sin coste distinguible" if lo <= 0 else "a favor"
            elif clave == "S4":
                lectura = "se mantiene (calibra)" if lo > 0 else "no se mantiene"
            else:
                lectura = "se mantiene (cola estable en sigmas)" if hi < 0 else "no se mantiene"
            n += 1
            nota = ("contraste de la familia T46 (Holm sobre 6: P, S1-S5)" if fam and f[2] in ("A+S", "SELLADO") else "desglose descriptivo, no entra en Holm")
            if f[2] == "SELLADO":
                nota += "; sellado mirado UNA vez; diciembre de 2026 fuera del neto por falta de funding"
            out.append([f"T46-{n:03d}", "t46", "T46", HIP[clave][0].format(c=f[0]), VARIANTE[f[0]], f[2], f"{f[6]} operaciones (3 activos, 2 lados)",
                        HIP[clave][1], f[7], f[8], f[9], f[10], ph, f"{signo}: {lectura}", "SI", nota])
    out.append([f"T46-{n + 1:03d}", "t46", "T46-prueba-de-evalua", "prueba de funcionamiento de evalua.sh con BTC/ETH/SOL (no es contraste)", "4 h, 2022-01-01..2026-12-15",
                "ajuste+seleccion+sellado (vuelve a pasar por el sellado ya gastado)", "3 activos", "D", "0.1992", "0.1275", "0.2653", "NA", "NA",
                "EXPLORATORIO: no decide nada", "NO", "solo demuestra que el guion corre y se niega a repetir"])
    return out


def sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


todas, cuenta = filas_t46(), {}
cuenta["t46"] = len(todas)
for m in MODULOS:
    ruta = f"{W}/{m}/HIPOTESIS.tsv"
    if not os.path.exists(ruta):
        print("FALTA", ruta)
        continue
    with open(ruta, newline="") as f:
        filas = list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    if filas[0] != CAB:
        sys.exit(f"cabecera distinta en {ruta}: {filas[0]}")
    malas = [i for i, x in enumerate(filas) if len(x) != len(CAB)]
    if malas:
        sys.exit(f"{ruta}: filas con otro numero de columnas: {malas[:5]}")
    todas += filas[1:]
    cuenta[m] = len(filas) - 1
with open(f"{W}/HIPOTESIS.tsv", "w", newline="") as f:
    w = csv.writer(f, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\", lineterminator="\n")
    w.writerow(CAB)
    w.writerows(todas)
print("HIPOTESIS.tsv:", len(todas), "filas ·", cuenta)

# ---- PREREGISTROS.tsv y copias
base = [l.rstrip("\n").split("\t") for l in open(f"{W}/PREREGISTROS.tsv")]
filas = [base[0]] + [x for x in base[1:] if x[-1] == "principal"]
for m in MODULOS:
    ruta = f"{W}/{m}/PREREGISTROS.tsv"
    if os.path.exists(ruta):
        filas += [l.rstrip("\n").split("\t") for l in open(ruta)][1:]
    if os.path.exists(f"{W}/{m}/preregistro.md"):
        shutil.copyfile(f"{W}/{m}/preregistro.md", f"{W}/preregistro/{m}.md")
with open(f"{W}/PREREGISTROS.tsv", "w") as f:
    f.write("\n".join("\t".join(x) for x in filas) + "\n")
print("PREREGISTROS.tsv:", len(filas) - 1, "filas")
for x in filas[1:]:
    r = f"{W}/{x[0]}"
    estado = "no existe" if not os.path.exists(r) else "sha vigente" if sha(r) == x[1] else "sha de una version anterior (enmendado despues: ver filas siguientes)"
    print("  ", x[0], x[2], x[3][:40], "·", estado)

# ---- HASHES.tsv de lo privado
if "--hashes" in sys.argv:
    n = 0
    with open(f"{W}/HASHES.tsv", "w") as f:
        f.write("fichero\tbytes\tsha256\n")
        for d, _, fs in sorted(os.walk(PRIV)):
            for x in sorted(fs):
                r = os.path.join(d, x)
                f.write(f"{os.path.relpath(r, PRIV)}\t{os.path.getsize(r)}\t{sha(r)}\n")
                n += 1
    print("HASHES.tsv:", n, "ficheros privados")

#!/usr/bin/env bash
# Rehace todas las cifras publicadas, en el orden en que se hicieron. Uso: bash COMANDOS.sh [desde]   (desde = nombre del primer paso; sin nada, todos)
# Entradas: velas, funding, OI y proporcion de cuentas publicas en /datos/externo (rutas en base.py y construye.py). Salida pesada: /datos/investigacion/trading12/t59w (unos GB).
# Usa 5 procesos como mucho. No toca la red ni la base de datos. La muestra reservada no se lee.
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
DESDE="${1:-base}"
VA=0

paso() {  # paso NOMBRE FICHERO [opciones]
    if [ "$1" = "$DESDE" ]; then VA=1; fi
    if [ "$VA" = 0 ]; then return 0; fi
    echo "== $1"
    shift
    bash "$AQUI/py.sh" "$AQUI/$1" "${@:2}"
}

# --- antes de ver ningun desenlace
paso base base.py                       # base de 1 min desde los ficheros publicos
paso recuento recuento.py               # cuantos rangos y alertas salen; lo unico visto antes del preregistro
paso calibra calibra.py                 # la vara, en 40 tandas inventadas sin efecto
#   registra.py anoto aqui el preregistro y el codigo (PREREGISTROS.tsv, 2026-12-23T01:06:55Z). No se repite.
# --- ajuste y seleccion
paso construye construye.py             # alertas, controles y desenlaces
paso contrastes contrastes.py           # F1, F2, F3, F4
paso banco banco.py                     # FB y huecos
paso fases fases.py                     # secuencia A-E y 200 series al azar
paso ficha ficha.py                     # la ficha de app/wyckoff.py, dia a dia
paso exploratorio exploratorio.py       # netos, control (b), partes, potencia, vida del rango
paso climax climax.py
paso climax_pb climax_pb.py
paso robustez robustez.py               # otros cinco sorteos del control
paso replica replica.py                 # desde los ficheros crudos, sin codigo comun
paso replica_otro replica.py --otro-orden
paso llano llano.py                     # las cifras de RESPUESTAS.md
paso coste_vivo coste_vivo.py           # las cifras de coste de DISENO.md; los milisegundos cambian en cada maquina, lo demas no
paso ensayo confirma.py --ensayo        # el protocolo cerrado, sobre seleccion: da lo publicado
#   registra.py anoto aqui CONGELADO.md y el codigo congelado, y confirma.py --huella escribio tablas/confirma_huella.tsv. No se repite.
# --- el tramo ya usado, que se abrio una vez el 2026-12-23T01:21Z; rehacerlo aqui comprueba la cifra, no da otra oportunidad
paso construye_usado construye.py --usado
paso usado usado.py
# --- documentos
paso hipotesis hipotesis.py             # HIPOTESIS.tsv
paso informe informe.py                 # tablas de INFORME.md
paso huellas huellas.py                 # HASHES.tsv

# Las pruebas: desde tests/, con el mismo python:  bash ../scripts/py.sh -m pytest -q -p no:cacheprovider -c /dev/null .
# La confirmacion, una vez y desde el 2029-07-01:  bash py.sh confirma.py CARPETA_CON_LOS_FICHEROS_PUBLICOS
if [ "$VA" = 0 ]; then echo "no hay ningun paso «$DESDE»" >&2; exit 2; fi

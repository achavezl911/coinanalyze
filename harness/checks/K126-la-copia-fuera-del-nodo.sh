#!/bin/bash
# K126  la copia cifrada sobrevive al NODO (fase 1 · T2 · PR 7 · P11, P14). Hasta T2 todo vivia en un nodo: el archivo
# es otro disco del mismo. Ahora 143 empuja la ultima copia de /mnt/k01b/copias a un FTPS fuera del nodo
# (tools/copia_fuera.py sube, coinalyze-copia-fuera.timer 01:45Z y 13:45Z) y la BAJA de nuevo para verificarla.
# Este check NO baja ni descifra nada; compara nombres, bytes y fechas:
#   (a) la .enc mas nueva de 140 (prod ls /var/backups/coinalyze) no va mas de 30 h por delante de la de copias/
#   (b) la ultima OK de harness/estado/copia-fuera.tsv tiene 4 dias o menos (el mismo OK_MAX que el vigia de 143)
#   (c) el listado del destino (MLSD, tras comprobar la huella del certificado) tiene ese nombre con los bytes del registro
# Sin /etc/coinalyze-copia/destino.conf o ftp.cred: SIN JUZGAR con el paso que falta (rc 2). Destino caido: (c) SIN
# JUZGAR y (a) y (b) juzgan igual. Huella distinta: (c) ROJO. La primera linea lleva el motivo (verify cita solo esa).
# Contrato y rutas: la cabecera de tools/copia_fuera.py. Mandos solo de pruebas: COPIA_FUERA_CONF, COPIA_FUERA_ORIGEN,
# COPIA_FUERA_REG, COPIA_FUERA_PROD (ninguno escribe: este check solo lee).
set -uo pipefail
exec python3 -I "$(dirname "$(readlink -f "$0")")/../../tools/copia_fuera.py" comprueba

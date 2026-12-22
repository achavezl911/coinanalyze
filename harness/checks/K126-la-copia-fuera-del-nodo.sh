#!/bin/bash
# K126  la copia cifrada sobrevive al NODO (fase 1 · T2 · PR 7 · P11, P14). Hasta T2 todo vivia en un nodo: el archivo
# es otro disco del mismo. Ahora 143 empuja la ultima copia de /mnt/k01b/copias a un FTPS fuera del nodo
# (tools/copia_fuera.py sube, coinalyze-copia-fuera.timer 01:45Z y 13:45Z) y la BAJA de nuevo para verificarla.
# Este check NO baja ni descifra ninguna copia; compara nombres, bytes, fechas y el .sha256 del destino:
#   (a) la .enc mas nueva de 140 (prod ls /var/backups/coinalyze) no va mas de 30 h por delante de la de copias/
#   (b) la ultima OK de harness/estado/copia-fuera.tsv tiene 4 dias o menos (el mismo OK_MAX que el vigia de 143)
#   (c) la copia de la ultima pasada que juzgo una (OK, NADA o FALLO) esta VERIFICADA, con la misma definicion que la subida
#       (duda() de tools/copia_fuera.py): tiene su OK en el registro y el destino la lista (MLSD, tras comprobar la huella
#       del certificado) con esos bytes y un .sha256 que, leido, dice el sha256 de esa OK (RETR de ese .sha256, un centenar de
#       bytes, por la misma conexion). ROJO tambien si las ultimas pasadas son todas SIN JUZGAR desde hace mas de 48 h
#       (SIN_JUZGAR_MAX), o si en ese tiempo ninguna miro la ultima copia del archivo.
# El vigia de 143 (clave fuera_nodo de tools/vigia143.py) lee el mismo registro con el mismo lector y solo avisa de (b); lo de
# (c) sale aqui, en la tabla de verify, y no manda un segundo aviso.
# Sin /etc/coinalyze-copia/destino.conf o ftp.cred: SIN JUZGAR con el paso que falta (rc 2; ROJO si las pasadas
# llevan asi mas de 48 h). Destino caido: (c) SIN JUZGAR hasta ese mismo tope, y (a) y (b) juzgan igual. Huella distinta: (c) ROJO. La primera linea lleva el motivo (verify cita solo esa).
# Contrato y rutas: la cabecera de tools/copia_fuera.py. Mandos solo de pruebas: COPIA_FUERA_CONF, COPIA_FUERA_ORIGEN,
# COPIA_FUERA_REG, COPIA_FUERA_PROD (ninguno escribe: este check solo lee).
set -uo pipefail
exec python3 -I "$(dirname "$(readlink -f "$0")")/../../tools/copia_fuera.py" comprueba

"""OF-1 REPONE: repone los minutos del order-flow que el servicio declaro incompletos, desde el historico PUBLICO de cada
venue (sin claves), con un contraste previo contra minutos que el servicio si oyo enteros.

USO (en 140, como el servicio: User=coinalyze, /opt/coinalyze/current, /etc/coinalyze/coinalyze.env; sin --dsn toma el
suyo):
  .venv/bin/python scripts/orderflow_repone.py [--dsn DSN] --desde 2026-12-04T23:00Z --hasta 2026-12-05T16:00Z
        [--venue okx_swap --venue bitget_usdt ...] [--contraste 5] [--escribe]
  .venv/bin/python scripts/orderflow_repone.py [--dsn DSN] --lista FICHERO [--contraste 5] [--escribe]
  .venv/bin/python scripts/orderflow_repone.py [--dsn DSN] --grandes --desde D --hasta D [--venue ...] [--escribe]
  .venv/bin/python scripts/orderflow_repone.py [--dsn DSN] --deshace COPIA.jsonl.gz [--escribe]

  --lista F       solo esos minutos, y ninguno mas: una linea por minuto, «venue<tab>AAAA-MM-DDTHH:MM» en UTC, con o sin la cabecera
                  «venue<tab>minuto». De cada uno, los tres activos. Uno que no esta por reponer (dice 60 s, o no lo cubre ningun
                  hueco) no se toca, y se dice. Contraste, copia, --deshace y salidas, los de siempre. Con una sola linea que no se
                  entienda no se hace nada.
  --grandes       de los minutos enteros de [desde, hasta), los que tienen todas sus celdas y no todas sus grandes, contra el fichero
                  de su dia: pone las que faltan y nada mas, con su copia. Solo Binance y Bybit: el fichero de OKX trae las
                  ejecuciones sueltas, y los demas no publican ninguno.
  sin --escribe   lista lo que haria (por venue y activo: minutos, el primero y el ultimo) y, con --contraste N >= 1, hace lo
                  mismo que con --escribe, bajadas incluidas, menos escribir: de cada hueco dice como sale su contraste y que
                  minutos se escribirian. Con la misma base y la misma fuente, --escribe escribe esos y ninguno mas.
  --contraste N   (por defecto 5) por venue y activo, los N minutos anteriores al primero del hueco que el servicio dejo
                  ENTEROS (60 s, definitivos; hasta 6 h antes) se reconstruyen desde la fuente y se comparan CELDA A
                  CELDA con orderflow_celda. Un venue en el que un solo minuto no cuadra NO se escribe y se dice.
                  Ese es el primer hueco de cada activo. Ademas CADA hueco se contrasta con sus propios N minutos enteros de
                  antes (los que haya; de un fichero diario, solo los del mismo dia, que son los suyos): la fuente tiene que
                  contener lo que se oyo en todos y al menos uno tiene que salir exacto. Uno sin operaciones, ni oidas ni
                  en la fuente, no prueba nada y no cuenta. Si no, ese hueco y los que le siguen de ese activo no se escriben
                  y la salida es 1. En un fichero diario (Bybit, y binance_usdm cuando sale del suyo), lo que empieza a las 00:00
                  no tiene nada antes: vale el primer contraste, si en el hubo alguna operacion.
  --desde, --hasta  [desde, hasta), en UTC. Si uno de los dos es una hora entera, AAAA-MM-DDTHH, el contraste solo mira
                  minutos de dentro de lo pedido: uno de fuera no cuenta ni a favor ni en contra, y si dentro no hay N antes
                  del hueco no se escribe. Lo de fuera de esas horas no se toca, y un hueco que sigue fuera de ellas no se
                  cierra hasta que se reponga el resto.
  --escribe       contrasta primero (N >= 1), guarda la copia de lo que va a borrar y escribe solo los venues que cuadran.
  --deshace F     devuelve lo que habia antes de la corrida que dejo la copia F; sin --escribe solo dice lo que haria.

DE DONDE SALE binance_usdm (LR2-T). Su API solo contesta a lo de las ultimas 48 h (API_USDM). Un hueco sale de ella si la hora de
todo lo que necesita, el y los N minutos de su contraste, cae dentro; si no, del fichero publico de cada uno de sus dias
(data.binance.vision, aggTrades), que sale al dia siguiente. Lo decide la hora de lo pedido y no el resultado: una API que hoy
falla deja el hueco PENDIENTE, no cambia de fuente. Un minuto sale entero de una sola. La salida dice, por activo, cuantos
minutos salen de cada una y, en la linea de cada hueco, de cual; en data_gap, recovery_metadata.repone.fuente es la direccion de
la que se uso (las dos, si una fila tiene minutos de las dos) y del_fichero, los tramos [desde, hasta) que salieron del fichero.
Lo que habria que pedir por los dos cortes de diciembre de 2026, uno detras de otro y primero sin --escribe:
  coin-op repone-cinta --desde 2026-12-04 --hasta 2026-12-06 --venue binance_usdm
  coin-op repone-cinta --desde 2026-12-19 --hasta 2026-12-20 --venue binance_usdm

DE DONDE SALE deribit_perp (LR8). Siempre de history.deribit.com, sin clave: su servidor normal solo guarda 24 h, y de el no se sabia si
una respuesta corta era calma. Del historico no se escribe nada sin probar que lo dio todo: trade_seq, el numero de cada operacion dentro de
su instrumento, sube de uno en uno desde una de ANTES del hueco hasta una de DESPUES (hasta 6 h a cada lado). Si falta una, si no hay
con que cerrar la cuenta o si en el borde del hueco los numeros no siguen a la hora, esos minutos quedan PENDIENTES. Lo que acabo hace
menos de 5 minutos (HIST_ESPERA) no se le pide: podria ir con retraso; queda PENDIENTE con ese motivo. En data_gap,
repone.fuente dice el servidor y repone.del_historico, los tramos [desde, hasta) que salieron del historico: lo que no esta en ellos se
repuso, antes de LR8-C, del normal. Los mismos dos cortes, primero sin --escribe:
  coin-op repone-cinta --desde 2026-12-04 --hasta 2026-12-06 --venue deribit_perp
  coin-op repone-cinta --desde 2026-12-19 --hasta 2026-12-20 --venue deribit_perp

UN MINUTO SE ESCRIBE SOLO SI SU LECTOR PRUEBA QUE LO TIENE ENTERO (LR8-D). Una pagina corta de la bolsa, con codigo 200, parece calma.
Binance (API) y Coinbase numeran cada operacion de una en una: los numeros tienen que seguir desde la ultima de antes del hueco hasta la
primera de despues. Si uno falta, se vuelve a pedir una vez; si sigue sin venir, el minuto solo vale si lo leido suma el volumen de la vela
de 1 minuto que publica la bolsa, y la salida lo dice («probado por la vela»). Lo que no se prueba no se escribe: ese minuto queda
PENDIENTE con su motivo, y los demas de la corrida se escriben. Los numeros de Bitget no son seguidos: ahi CADA minuto tiene que sumar el
volumen de su vela (medido del 19 al 21 de diciembre de 2026, tres monedas: 12.960 minutos y todos iguales, sin redondeo). Lo mismo los
ficheros de Bybit: el de bybit_linear no trae numero (otros 12.960, tambien iguales), y el de bybit_spot numera sus filas desde la 1, pero
una operacion perdida antes de numerar no deja salto. Donde salte, y en el final del dia, la salida lo dice. Los de OKX numeran de uno en
uno y siguen de un dia al otro: un salto, o un fichero que no empieza donde acaba el de la vispera o no acaba donde empieza el del dia
siguiente, cuesta esos minutos y no el dia. Su vela solo la da la API, a la que no se le pide nada: quedan PENDIENTES.
Un minuto del contraste sin probar no cuenta ni a favor ni en contra.

OKX: EL VOLUMEN SI, LA CUENTA NO (LR8-B). Su historico trae cada ejecucion suelta y el canal en vivo junta varias en un mensaje, sin que
nada diga cuales: el volumen de cada celda es el mismo; el numero de operaciones y cuales son grandes, no. Se escriben las celdas, con
la cuenta de la fuente, y NINGUNA grande; las que se oyeron en vivo se quedan. En data_gap, repone.cuenta_ajena dice que minutos son:
tramos [desde, hasta) y, de uno oido a medias, [desde, hasta, segundos, operaciones, USD] de lo que se oyo. Quien usa la cuenta o el
tamano de las operaciones los aparta con ella (app/orderflow.py, AJENOS). repone.metodo dice como, y repone.ficheros, la suma de cada uno.
Sale del fichero diario de OKX (static.okx.com), que va de las 16:00Z del dia anterior a las 16:00Z del suyo: su md5 tiene que ser el que
da el servidor en content-md5, y sus trade_id, todos, uno a uno. De nada mas: a la API de OKX no se le pide nada (LR8-B-R), porque esta
maquina y la captura en vivo salen por la misma direccion, y un veto las para a las dos. Un dia cuyo fichero no ha salido queda
PENDIENTE entero, y la salida dice a que hora suele salir. Entre peticion y peticion a OKX, 2 s como poco. El contraste compara el volumen celda a celda, exacto, en TODOS los minutos de antes de CADA hueco, y en el que le sigue si se
oyo entero: una operacion que el vivo hubiera juntado a los dos lados del borde se contaria dos veces o ninguna, y se veria ahi. Los
tres cortes de diciembre de 2026, por dias enteros (por horas se quedan minutos fuera: 20 de los 152 del dia 22), primero sin
--escribe, y lo mismo con okx_swap:
  coin-op repone-cinta --desde 2026-12-04 --hasta 2026-12-06 --venue okx_spot
  coin-op repone-cinta --desde 2026-12-19 --hasta 2026-12-20 --venue okx_spot
  coin-op repone-cinta --desde 2026-12-22 --hasta 2026-12-23 --venue okx_spot

Que minutos: los de las filas de data_gap feed=orderflow, detection_source=app.orderflow, status=unrecoverable, y los
de orderflow_cobertura con segundos < 60 y definitivos; nunca uno con 60, nunca uno que el servicio aun pueda
reescribir (cerrado hace menos de REESCRIBE_S).

Escritura, por minuto y en UNA transaccion, con el cerrojo de la suma horaria (app.orderflow.HORA_CERROJO). Bajo el
cerrojo se vuelve a leer todo lo que decide (la cobertura del minuto, lo oido en vivo, las filas de data_gap y sus
conteos): dos corridas a la vez, o una repetida tras una caida, acaban igual que una sola. Un minuto que otra corrida
cubrio entre tanto no se toca. Las filas de data_gap se leen con FOR UPDATE: el servicio las alarga sin ese cerrojo, y una
que creciera entre la cuenta y el cierre se cerraria con un minuto sin cubrir.
  - quita la marca de su hora en orderflow_hora_hecha: la suma la rehace el servicio;
  - DELETE + INSERT de las celdas de ese (minuto, venue, activo), con la definicion del servicio: interpreta() con el
    mensaje EN VIVO equivalente a cada fila historica, nivel_de() y los filtros de Almacen.anade;
  - su cobertura a 60 s con las operaciones de la fuente (definitivo);
  - las grandes (>= config/orderflow.json) con app.orderflow.GRANDES_SQL: ON CONFLICT DO NOTHING; el id es el del vivo
    (bybit_spot no: su fichero numera por dia). Las que ya estaban se casan UNA A UNA con las de la fuente, por id y, las
    que queden, por contenido: N guardadas iguales tapan como mucho N. Si el vivo guardo una grande que la fuente no
    trae, las celdas y las grandes no cuadrarian: ese minuto no se escribe y se dice;
  - las ordenes de ese minuto (orderflow_orden: lo de un mismo milisegundo y lado, desde su suelo), con la cuenta de suma_ordenes, si
    su hora ya esta sumada. Si no lo esta, o se perdio, no se ponen y la corrida dice de cuantos minutos;
  - la cinta NO (retencion de 48 h). Por eso una hora repuesta antes de que las ordenes vinieran con el minuto dice que esta sumada y
    casi no tiene ninguna: --ordenes (CAP-6) busca todas las que son asi y pone en su marca que se perdio, y quien la lee dice «sin
    dato» en vez de «no hubo ordenes grandes». No baja nada: de la cinta guardada no se pueden rehacer, nunca los tuvo;
  - la MARCA DE ORIGEN: la fila de data_gap que cubre el minuto acumula en recovery_metadata.repone la fuente y los
    conteos, y pasa a status=recovered (recovered_by=scripts.orderflow_repone) cuando TODOS sus minutos tienen 60 s, los
    cubriera quien los cubriera: al acabar se cierran tambien las filas de la ventana que ya estaban completas.
    Solo las filas cuya perdida es la cobertura (evidence_type en COBERTURA): en ellas un minuto en vivo nunca tiene
    60 s, y el que los tiene salio de aqui. Una fila queue_full perdio cinta, que aqui no se repone, y puede tener
    todos sus minutos a 60 s: ni se anota ni se cierra, y la corrida lo dice («cinta sin reponer»).
    Un minuto sin fila de cobertura (parcial suelto, o solo en una queue_full) deja una fila propia de 1 min, ya
    recovered. Sin cambio de esquema.
    La poda se lleva a los 30 dias las filas de 60 s. Un minuto que data_gap ya da por repuesto y se quedo sin la suya sigue repuesto
    (CIN1-N7): reponer otro minuto del mismo hueco no lo vuelve a abrir.

UNA HORA PODADA (CIN1-R). Las celdas duran 30 dias; sus totales (orderflow_minuto y orderflow_celda_hora), 400. De un minuto de una hora cuya
poda ya paso no se escribe ninguna celda: ni las tendria nadie que leer, ni su hora se puede volver a sumar sin borrar los minutos de los otros
ocho venues. Se escriben su total, lo que le faltaba a la hora de su venue y su cobertura, y las marcas de la hora se quedan. En que niveles
estaba lo que se oyo sale del trozo seguido que falta o, si no lo hay, de restar a la hora los otros 59 minutos de la fuente; si no sale de
ninguno, el minuto no se repone y se dice. El contraste es el de siempre, con los mismos minutos: el que ya no tiene celdas, por su total.

LA COPIA (LR2). Con --escribe, antes de tocar el primer minuto de un venue se guarda, por cada dia que se le va a reponer,
CARPETA_COPIAS/repone-<hora de la corrida>-<venue>-<dia>.jsonl.gz: las celdas y la cobertura de cada minuto elegido y las
filas de data_gap que lo cubren, tal como estan. A su lado, .sha256 (lo ultimo que se escribe: sin el la copia no vale) y
.escrito, donde cada minuto apunta, antes de confirmarse, la huella de lo que deja y los id de sus grandes. Cada linea de
.escrito lleva su numero y un sha256 encadenado con el de la linea anterior (la primera, con el de la copia), y la corrida
que acaba el venue pone una ultima linea, la de cierre. La cinta no esta en la copia porque la herramienta no la toca, y
las grandes solo se anaden. Sin sitio para la copia, o si el disco quedara con menos de RESERVA libre, no se empieza. Un
minuto que ya no esta como en la copia no se escribe: espera a otra corrida.
--deshace comprueba la copia entera y, en UNA transaccion (un fichero es un dia de un venue), devuelve los minutos que
siguen exactamente como esa corrida los dejo: celdas, cobertura, grandes y huecos. Si UNO solo ya no lo esta, no toca
ninguno. Los que no llegaron a escribirse, o ya se deshicieron, se quedan como estan. La marca de la hora se quita, y las
sumas por hora y por minuto las rehace el servicio. Una linea de .escrito que no encadena para todo antes de escribir, y se
dice cual es. Un .escrito sin cierre es de una corrida que se corto: se deshace lo que dicen sus lineas enteras, y se dice.
Si en la base hay menos grandes de las apuntadas, no se deshace nada. Al acabar deja al lado .deshecho, con cuantos minutos
de la copia siguen sin volver (0: todos volvieron). Nada borra las copias: «coin-op repone-cinta», sin mas, las lista.

UNA ORDEN CADA VEZ (CIN-3). Una corrida con carpeta de copias toma antes su cerrojo (CERROJO), el mismo para esta herramienta,
orderflow_bordes.py y la corrida diaria (orderflow_diaria.py). Si lo tiene otra, dice cual y se va con 1 sin tocar nada.

Bybit y Binance publican el fichero de un dia al dia siguiente; OKX, esa misma noche. Un dia (o, en las fuentes que paginan, un activo) que ahora no se
puede hacer -sin publicar, un codigo HTTP de error, la fuente que no contesta, una bajada cortada- se dice (PENDIENTE,
con su motivo), no certifica nada y la corrida sigue con los demas; otra corrida lo completa sin duplicar (lo repuesto
ya tiene 60 s y no se vuelve a elegir). Vale igual para el fichero del contraste: los minutos de ese dia esperan y los
del siguiente se contrastan con los anteriores a el; sin contraste no se escribe ninguno.

El fichero de un dia se lee ENTERO antes de usar una sola fila: si esta vacio, no es el CSV esperado, trae una fila que
no se entiende o de otro dia, vuelve a un minuto anterior de los que se piden o esta partido, NO VALE y no certifica nada
de ese dia (ni operaciones ni ceros): el hueco sigue abierto con el motivo en recovery_metadata.repone.rechazos, y los
demas dias se reponen. Un fichero valido sin operaciones en un minuto si certifica ese cero, salvo cuando su ultima
operacion queda a mas de 120 s de medianoche (FIN_FICHERO_MS): puede ser calma o que le falte el final, asi que el
minuto de esa operacion (puede estar a medias) y los que le siguen quedan como hueco, pendientes, y la corrida dice a que
hora acaba el fichero.
Los de binance_usdm, igual, y ademas: el sha256 del zip es el de su .CHECKSUM; agg_trade_id sube siempre, y si salta un numero, los
minutos de la de antes y la de despues, y los de en medio, los decide la vela (lo mismo si agg_trade_id sigue y entre las dos
faltan mas de SALTO operaciones sueltas; el fichero es, por su sha256, el publicado: volver a
bajarlo daria lo mismo); en el primer minuto del dia y en el ultimo, el numero tiene que seguir al del fichero del dia de al lado, y si
no esta o no sigue, tambien decide la vela; y la primera operacion esta a menos de FIN_FICHERO_MS de las 00:00. Se bajan a
CARPETA_BAJADAS, si queda RESERVA libre, a un temporal sin nombre que desaparece con el proceso, y se leen de ahi sin cargarlos en
memoria: cada uno se baja una vez por corrida, y en disco hay como mucho uno por activo.

Salida: 0 hecho; 1 algun contraste no cuadra, la fuente trae menos que el vivo o un fichero no vale; 2 nada de eso, pero
queda algo pendiente. La ultima linea cuenta los minutos hechos, pendientes y fallidos. Sin copia no se escribe: 1. Sin
--escribe, la salida es la que daria con el.
Con --deshace: 0 todo como en la copia; 1 no se puede y no se ha tocado nada, o quedan minutos de la copia cambiados que
esta corrida no apunto (los suyos si vuelven); 3 deshecho, pero la corrida se corto y .escrito no tiene cierre.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import fcntl
import gzip
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import IO, Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import orderflow as OF  # noqa: E402
from app import orderflow_poda as OP  # noqa: E402
from app.datos import data_gap as DG  # noqa: E402
from scripts import techo_red as TR  # noqa: E402

FUENTE = "scripts.orderflow_repone"
URL_BINANCE = {"binance_spot": "https://api.binance.com/api/v3/aggTrades",
               "binance_usdm": "https://fapi.binance.com/fapi/v1/aggTrades"}
# El fichero de un dia de OKX, de las 16:00Z del anterior a las 16:00Z del suyo (UTC+8), y las columnas que se usan de el
URL_OKX_DIA = "https://static.okx.com/cdn/okex/traderecords/trades/daily/{c}/{i}-trades-{d}.zip"
DIA_OKX = timedelta(hours=8)
SALE_OKX = "su fichero suele salir entre las 23:15 y las 23:55 UTC del mismo dia"      # medido: los del 5, 6, 20 y 22 de diciembre de 2026
PAUSA_OKX_S = 2.0        # de una peticion a la siguiente, como poco
CAB_OKX = ("instrument_name", "trade_id", "side", "price", "size", "created_time")
# Un precio, y un tamano ya limpio: decimales sin signo ni exponente y mayores que cero. En los 24 ficheros mirados (108 millones de filas:
# BTC, ETH y SOL, contado y swap, del 5, 6, 20 y 22 de diciembre de 2026) el precio va siempre asi, con 2 decimales como mucho. El tamano de
# contado, no: viene tambien `1e-05`, y con el ruido de un flotante (`0.012069999999999999`). Su paso mas fino es 1e-8.
POSITIVO = re.compile(r"(?=[0.]*[1-9])\d+(?:\.\d+)?", re.ASCII)
LIMPIO = re.compile(r"(?=[0.]*[1-9])\d+(?:\.\d{1,8})?", re.ASCII)
CON_EXPONENTE = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d{1,3})?", re.ASCII)
PASO_OKX, RUIDO_OKX = Decimal("1e-8"), Decimal("1e-12")
URL_COINBASE = "https://api.exchange.coinbase.com/products/{}/trades"
URL_BITGET = "https://api.bitget.com/api/v2/mix/market/fills-history"
URL_DERIBIT = "https://www.deribit.com/api/v2/public/get_last_trades_by_instrument_and_time"
URL_DERIBIT_HIST = URL_DERIBIT.replace("www.", "history.")   # el que se lee; el normal ya solo es el origen de filas viejas (DOC)
URL_BYBIT = {"bybit_linear": "https://public.bybit.com/trading/{i}/{i}{d}.csv.gz",
             "bybit_spot": "https://public.bybit.com/spot/{i}/{i}_{d}.csv.gz"}
# binance_usdm tiene dos fuentes. Su API contesta HTTP 400 a lo de hace mas de 48 h; el fichero de un dia sale al siguiente (los
# del 2026-12-19, a las 06:18 y 06:35 UTC), asi que lo que la API ya no da tiene el suyo.
API_USDM = timedelta(hours=48)
URL_USDM = "https://data.binance.vision/data/futures/um/daily/aggTrades/{i}/{i}-aggTrades-{d}.zip"      # y su .CHECKSUM
CAB_USDM = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker"
FILA_USDM = re.compile(r"(\d+),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+),(\d+),(\d+),(true|false)")
# El de contado (CIN-1): sin cabecera, con una columna mas, True/False y la hora en microsegundos. Solo para comparar lo guardado
# (orderflow_bordes.py --todo) y para las grandes que faltan: lo que se repone de binance_spot sigue saliendo de su API.
URL_BINANCE_SPOT = "https://data.binance.vision/data/spot/daily/aggTrades/{i}/{i}-aggTrades-{d}.zip"
FILA_BINANCE_SPOT = re.compile(r"(\d+),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+),(\d+),(\d+)\d{3},(True|False),(?:True|False)")
# Pausa entre peticiones, por venue, por debajo del limite publico de cada una (citado en la entrega).
PAUSA_S = {"binance_spot": 0.1, "binance_usdm": 0.6, "coinbase_spot": 0.15, "bitget_usdt": 0.12, "bybit_spot": 1, "bybit_linear": 1}
# Al primer 418 o 429 de estos no se insiste ni se le pide nada mas a esa bolsa en toda la corrida: lo que falte queda PENDIENTE. Un 403 hace
# lo mismo en TODAS (LR8-B-R): esta maquina y la captura en vivo salen por la misma direccion, y un veto las para a las dos.
SIN_INSISTIR = ("static.okx.com", "history.deribit.com")
BOLSAS = ("binance", "okx", "coinbase", "bitget", "bybit", "deribit")      # cada una, con todos sus servidores
PAUSA_HIST_S = 0.25      # history.deribit.com no publica su limite
HIST_ESPERA = timedelta(minutes=5)       # un minuto que acabo hace menos no se le pide (visto: va al dia, a 1 s)
MINUTO = timedelta(minutes=1)
TROZO_MS = 10 * 60_000   # las fuentes que paginan hacia atras se juntan y ordenan por trozos de 10 min
# Los venues cuyo historico no trae la orden agresora: de ellos se repone el volumen, y la cuenta queda marcada como ajena. El metodo,
# para recovery_metadata.
SIN_CUENTA = dict.fromkeys(OF.VENUES_CUENTA_AJENA, "volumen por celda, de cada ejecucion suelta; ni el numero de operaciones ni las "
                           "grandes son comparables con los del vivo, que junta varias")
CAB_LINEAL = ["timestamp", "symbol", "side", "size", "price", "tickDirection", "trdMatchID"]
# Lo que se pide de mas por el final, y se tira: Bitget deja fuera a veces las ultimas operaciones de la ventana (AUD-LR2R, B1:
# 9 de 20 peticiones iguales; con 60 s de mas, ninguna) y el ultimo minuto se certificaba con lo que hubiera llegado.
MARGEN_MS = 60_000
URL_VELA = {"binance_spot": "https://api.binance.com/api/v3/klines", "binance_usdm": "https://fapi.binance.com/fapi/v1/klines",
            "coinbase_spot": "https://api.exchange.coinbase.com/products/{}/candles",
            "bitget_usdt": "https://api.bitget.com/api/v2/mix/market/history-candles",
            **dict.fromkeys(URL_BYBIT, "https://api.bybit.com/v5/market/kline")}
VELAS = 200              # minutos por peticion de velas
PAGINAS_ATRAS = 3        # cuantas paginas se retrocede, desde donde la fuente dice que empieza el hueco, buscando la operacion de antes
EN_MEMORIA = 32 * 2**20  # las filas ya validadas de un fichero, a disco (temporal) desde este tamano
VENTANA_PREVIOS = timedelta(hours=6)
CIERRE_MS = 6 * 3_600_000  # hasta donde se busca, a cada lado de un hueco, la operacion que cierra la cuenta (deribit_historico)
# Cuanto puede ir la hora de una operacion de Deribit por detras de la de otra con un trade_seq menor. Medido: 3 ms como mucho
# (69 veces en 1,5 millones, 36 h de las tres monedas). Con margen de sobra: no cuesta mas que esperar a la pagina siguiente.
DESORDEN_MS = 1000
# Lo mas pronto que puede acabar un fichero diario de Bybit sin que su final se de por cortado. Medido en 129 ficheros
# reales de contado: la ultima operacion cae a 24,6 s de medianoche como mucho. Vale tambien para el principio, cuando el hueco
# empieza con el dia (LR2T-N1): en 64 dias reales la primera cae a 5,8 s como mucho.
FIN_FICHERO_MS = 120_000
# Operaciones sueltas (trade id) que pueden faltar entre dos ordenes seguidas de binance_usdm sin que sea un agujero: siempre faltan
# algunas que la bolsa no junta (de una en una; 56 de golpe como mucho en 54 millones de ordenes). El 2026-10-27, de 00:02:46 a 00:30:05,
# agg_trade_id sube de uno en uno y faltan 38.458 en BTC, 48.478 en ETH y 22.638 en SOL.
SALTO = 500

# Las copias de lo que se borra. Dentro de /var/lib/coinalyze, que es de root: la carpeta la crea systemd para el usuario del
# servicio (StateDirectory en el verbo repone-cinta de deploy/140/coin-op), como las de las demas unidades del proyecto.
CARPETA_COPIAS = Path("/var/lib/coinalyze/repone-cinta")
CERROJO = ".en-marcha"    # en esa carpeta. Lo suelta el nucleo cuando muere el proceso, muera como muera
RESERVA = 2**30          # lo que tiene que quedar libre tras la copia: es el disco de la base
# Los ficheros de binance_usdm (158 MB el de BTC del 2026-12-05). No en /tmp, que puede estar en memoria.
CARPETA_BAJADAS = Path("/var/tmp")
COPIA_V = 2              # 2: las lineas de .escrito van encadenadas
SIN_CIERRE = 3           # la salida de --deshace cuando la corrida que se deshace se corto

PASOS_SQL = "SELECT symbol, paso FROM orderflow_paso"
GAPS_SQL = """
SELECT id, exchange AS venue, symbol, start_ts, end_ts, status, evidence_type, recovery_metadata FROM data_gap
 WHERE feed = 'orderflow' AND detection_source = 'app.orderflow' AND status = 'unrecoverable'
   AND exchange = ANY($1::text[]) AND start_ts < $3 AND end_ts > $2
 ORDER BY exchange, symbol, start_ts"""
# Las de un (venue, activo) que la herramienta puede anotar y cerrar, bloqueadas hasta el final de la transaccion. El cierre
# en vivo de un minuto alarga su fila sin tomar HORA_CERROJO (solo lo toma si reescribe celdas): leida sin bloquear, la
# fila podia crecer entre la cuenta y el cierre, y se cerraba con un minuto sin cubrir. Con FOR UPDATE, o se lee ya
# alargada, o el vivo espera a este COMMIT (milisegundos: es lo ultimo de cada minuto) y, si la fila se cerro, abre otra.
# En el orden en que las toca el vivo (primero las de la parada, luego las desconexiones): sin abrazo mortal.
# De una fila ya partida (HAL1-N1), todos sus trozos si la fila entera toca la ventana: el reparto se rehace entero.
GAPS_BLOQUEA_SQL = """
SELECT id, exchange AS venue, symbol, start_ts, end_ts, status, evidence_type, recovery_metadata, resolution_reason FROM data_gap
 WHERE feed = 'orderflow' AND exchange = $1 AND symbol = $2 AND evidence_type = ANY($5::text[])
   AND (detection_source = 'app.orderflow' AND status = 'unrecoverable' AND start_ts < $4 AND end_ts > $3
        OR recovery_metadata->'partido'->>'id' IN (
             SELECT p.recovery_metadata->'partido'->>'id' FROM data_gap p
              WHERE p.feed = 'orderflow' AND p.exchange = $1 AND p.symbol = $2 AND p.recovery_metadata ? 'partido'
                AND least(p.start_ts, (p.recovery_metadata->'partido'->>'desde')::timestamptz) < $4
                AND greatest(p.end_ts, (p.recovery_metadata->'partido'->>'hasta')::timestamptz) > $3))
 ORDER BY evidence_type, start_ts FOR UPDATE"""
# Otra fila abierta que ya dice exactamente los mismos minutos: la clave unica no deja decirlos dos veces.
GEMELAS_SQL = """
SELECT o.start_ts, o.end_ts FROM data_gap g JOIN data_gap o USING (feed, exchange, market, symbol, granularity, evidence_type)
 WHERE g.id = $1 AND o.id <> $1 AND o.detection_source = 'app.orderflow' AND o.recovery_metadata->'partido'->>'id' IS DISTINCT FROM $1::text
   AND o.start_ts >= $2 AND o.end_ts <= $3"""
# HAL1-N1: las filas abiertas con algun minuto que ya tiene sus 60 s.
PARTIBLES_SQL = """
SELECT g.id, g.exchange AS venue, g.symbol, g.start_ts, g.end_ts, g.recovery_metadata, c.n FROM data_gap g
 CROSS JOIN LATERAL (SELECT count(*) AS n FROM orderflow_cobertura c
                      WHERE c.symbol = g.symbol AND c.venue = g.exchange AND c.segundos >= 60
                        AND c.ts >= date_trunc('minute', g.start_ts) AND c.ts < g.end_ts) c
 WHERE g.feed = 'orderflow' AND g.detection_source = 'app.orderflow' AND g.status = 'unrecoverable'
   AND g.exchange = ANY($1::text[]) AND g.evidence_type = ANY($2::text[]) AND c.n > 0
 ORDER BY 2, 3, 4, 1"""
COB_SQL = """
SELECT ts, venue, symbol, segundos, operaciones, definitivo FROM orderflow_cobertura
 WHERE venue = ANY($1::text[]) AND ts >= $2 AND ts < $3"""
# Las operaciones de los minutos $3, ya sin su fila de cobertura: las de orderflow_minuto (400 dias). Una hora sumada sin fila de ese minuto
# es que no tuvo ninguna; sin sumar, no se sabe.
OPS_PODADAS_SQL = """
SELECT p.ts, CASE WHEN t.ts IS NOT NULL THEN t.compras + t.ventas WHEN h.ts IS NOT NULL THEN 0 END AS operaciones
  FROM unnest($3::timestamptz[]) AS p(ts)
  LEFT JOIN orderflow_minuto t ON t.symbol = $2 AND t.venue = $1 AND t.ts = p.ts
  LEFT JOIN orderflow_minuto_hecha h ON h.symbol = $2 AND h.ts = date_trunc('hour', p.ts, 'UTC')"""
# Un minuto que se da por entero: 60 s definitivos o, hasta el 2026-11-21, cuando el servicio solo escribia la fila de los cortos, con celdas
# y sin fila ni hueco (CIN-1). {venue}, {activo} y {ts}: de que minuto.
SIN_FILA = """NOT EXISTS (SELECT 1 FROM orderflow_cobertura c WHERE c.symbol = {activo} AND c.ts = {ts} AND c.venue = {venue})
       AND NOT EXISTS (SELECT 1 FROM data_gap g WHERE g.feed = 'orderflow' AND g.exchange = {venue} AND g.symbol = {activo}
                                                  AND g.start_ts <= {ts} AND g.end_ts > {ts} AND g.evidence_type <> 'queue_full')"""
ENTERO = f"""(EXISTS (SELECT 1 FROM orderflow_cobertura c WHERE c.symbol = {{activo}} AND c.ts = {{ts}} AND c.venue = {{venue}}
                                                 AND c.segundos = 60 AND c.definitivo)
    OR EXISTS (SELECT 1 FROM orderflow_celda d WHERE d.symbol = {{activo}} AND d.ts = {{ts}} AND d.venue = {{venue}})
       AND {SIN_FILA})"""
# CIN1-R: la poda se lleva a la vez las celdas y las filas de 60 s; el total de orderflow_minuto se queda, y vale de contraste contra el del fichero.
ENTERO_O_PODADO = f"""({ENTERO}
    OR EXISTS (SELECT 1 FROM orderflow_minuto t WHERE t.symbol = {{activo}} AND t.ts = {{ts}} AND t.venue = {{venue}})
       AND {SIN_FILA})"""
PREVIOS_SQL = f"""
SELECT m.ts FROM generate_series($3::timestamptz - interval '6 hours', $3::timestamptz - interval '1 minute', interval '1 minute') AS m(ts)
 WHERE {ENTERO_O_PODADO.format(venue="$1::text", activo="$2::text", ts="m.ts")}
 ORDER BY m.ts DESC LIMIT $4"""
ENTEROS_SQL = f"""
SELECT m.ts FROM generate_series($3::timestamptz, $4::timestamptz - interval '1 minute', interval '1 minute') AS m(ts)
 WHERE {ENTERO.format(venue="$1::text", activo="$2::text", ts="m.ts")} ORDER BY 1"""
# El que sigue a un hueco de OKX se mira si se oyo entero. Sin fila, si ya esta podado: tiene total, y ni celdas ni hueco.
PODADO_ENTERO_SQL = f"""
SELECT EXISTS (SELECT 1 FROM orderflow_minuto t WHERE t.symbol = $2::text AND t.ts = $3::timestamptz AND t.venue = $1::text)
   AND NOT EXISTS (SELECT 1 FROM orderflow_celda d WHERE d.symbol = $2::text AND d.ts = $3::timestamptz AND d.venue = $1::text)
   AND {SIN_FILA.format(venue="$1::text", activo="$2::text", ts="$3::timestamptz")}"""
CELDAS_LEE_SQL = """
SELECT nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda
 WHERE symbol = $1 AND ts = $2 AND venue = $3"""
# Lo guardado de un minuto, en UNA sentencia: una poda que pase en medio no puede quitarle las celdas a media lectura. `sumada`: su hora esta en
# orderflow_minuto. `antes`: ninguna celda de su venue es de ese minuto ni de antes.
GUARDADO_SQL = """
SELECT d.nivel, d.compra_base, d.venta_base, d.compra_usd, d.venta_usd, d.compras, d.ventas,
       m.compra_base AS t0, m.venta_base AS t1, m.compra_usd AS t2, m.venta_usd AS t3, m.compras AS t4, m.ventas AS t5,
       EXISTS (SELECT 1 FROM orderflow_minuto_hecha h WHERE h.symbol = $1 AND h.ts = date_trunc('hour', $2::timestamptz, 'UTC')) AS sumada,
       d.nivel IS NULL AND NOT EXISTS (SELECT 1 FROM orderflow_celda a WHERE a.symbol = $1 AND a.venue = $3 AND a.ts <= $2) AS antes
  FROM (SELECT 1) x
  LEFT JOIN orderflow_celda d ON d.symbol = $1 AND d.ts = $2 AND d.venue = $3
  LEFT JOIN orderflow_minuto m ON m.symbol = $1 AND m.ts = $2 AND m.venue = $3"""
CELDAS_HORA_SQL = """
SELECT nivel, compra_base, venta_base, compra_usd, venta_usd, compras, ventas FROM orderflow_celda_hora
 WHERE symbol = $1 AND ts = date_trunc('hour', $2::timestamptz, 'UTC') AND venue = $3"""
MARCA_HORA_SQL = "SELECT 1 FROM orderflow_hora_hecha WHERE symbol = $1 AND ts = date_trunc('hour', $2::timestamptz, 'UTC') AND venue = $3"
# De un minuto en una hora podada, ademas: su total, la hora de su venue y las dos marcas (app.orderflow.repone_podado).
COPIA_PODADO_SQL = """
SELECT m.symbol, m.ts, (SELECT row_to_json(t)::text FROM orderflow_minuto t WHERE t.symbol = m.symbol AND t.ts = m.ts AND t.venue = $1) AS total,
       (SELECT coalesce(json_agg(h ORDER BY h.nivel), '[]')::text FROM orderflow_celda_hora h
         WHERE h.symbol = m.symbol AND h.ts = date_trunc('hour', m.ts, 'UTC') AND h.venue = $1) AS celdas_hora,
       (SELECT row_to_json(h)::text FROM orderflow_hora_hecha h
         WHERE h.symbol = m.symbol AND h.ts = date_trunc('hour', m.ts, 'UTC') AND h.venue = $1) AS marca_hora,
       (SELECT row_to_json(h)::text FROM orderflow_minuto_hecha h
         WHERE h.symbol = m.symbol AND h.ts = date_trunc('hour', m.ts, 'UTC')) AS marca_minuto
  FROM unnest($2::text[], $3::timestamptz[]) AS m(symbol, ts)"""
HUELLA_TOTAL_SQL = """
SELECT m.symbol, m.ts, coalesce((SELECT encode(sha256(convert_to(t::text, 'UTF8')), 'hex') FROM orderflow_minuto t
                                  WHERE t.symbol = m.symbol AND t.ts = m.ts AND t.venue = $1), 'sin') AS huella
  FROM unnest($2::text[], $3::timestamptz[]) AS m(symbol, ts)"""
HUELLA_HORA_SQL = """
SELECT encode(sha256(convert_to(coalesce(string_agg(h::text, '|' ORDER BY h.nivel), ''), 'UTF8')), 'hex') FROM orderflow_celda_hora h
 WHERE h.symbol = $1 AND h.ts = date_trunc('hour', $2::timestamptz, 'UTC') AND h.venue = $3"""
GRANDES_LEE_SQL = """
SELECT ts, precio, base, usd, compra, id FROM orderflow_grande
 WHERE venue = $1 AND symbol = $2 AND ts >= $3 AND ts < $3 + interval '1 minute'"""
# El estado de un minuto, para saber si sigue como se dejo: los segundos, las operaciones, si es definitivo y sus celdas. Lo
# demas de la cobertura (tardias, fuera, reconexiones) lo sigue contando el vivo y ni la reposicion ni --deshace lo tocan.
ORDEN_HECHA_SQL = "SELECT 1 FROM orderflow_orden_hecha WHERE symbol = $1 AND ts = date_trunc('hour', $2::timestamptz, 'UTC') AND NOT perdida"
HUELLA_SQL = """
SELECT m.symbol, m.ts, concat_ws(' ', coalesce(c.segundos::text, 'sin'), c.operaciones, c.definitivo, (
         SELECT encode(sha256(convert_to(coalesce(string_agg(concat_ws(' ', d.nivel, d.compra_base, d.venta_base,
                       d.compra_usd, d.venta_usd, d.compras, d.ventas), '|' ORDER BY d.nivel), ''), 'UTF8')), 'hex')
           FROM orderflow_celda d WHERE d.symbol = m.symbol AND d.ts = m.ts AND d.venue = $1)) AS huella
  FROM unnest($2::text[], $3::timestamptz[]) AS m(symbol, ts)
  LEFT JOIN orderflow_cobertura c ON c.symbol = m.symbol AND c.ts = m.ts AND c.venue = $1"""
COPIA_SQL = """
SELECT m.symbol, m.ts, row_to_json(c)::text AS cobertura, coalesce((
         SELECT json_agg(d ORDER BY d.nivel)
           FROM orderflow_celda d WHERE d.symbol = m.symbol AND d.ts = m.ts AND d.venue = $1), '[]')::text AS celdas, coalesce((
         SELECT json_agg(o ORDER BY o.ts, o.compra) FROM orderflow_orden o
          WHERE o.symbol = m.symbol AND o.ts >= m.ts AND o.ts < m.ts + interval '1 minute' AND o.venue = $1), '[]')::text AS ordenes
  FROM unnest($2::text[], $3::timestamptz[]) AS m(symbol, ts)
  LEFT JOIN orderflow_cobertura c ON c.symbol = m.symbol AND c.ts = m.ts AND c.venue = $1 ORDER BY 1, 2"""
# De una fila partida que toca la ventana, todos sus trozos.
COPIA_GAPS_SQL = """
SELECT id, row_to_json(g)::text AS fila FROM data_gap g
 WHERE feed = 'orderflow' AND exchange = $1 AND symbol = $2
   AND (start_ts < $4 AND end_ts > $3
        AND (detection_source = $6 OR detection_source = 'app.orderflow' AND status = 'unrecoverable'
                                      AND evidence_type = ANY($5::text[]))
        OR recovery_metadata->'partido'->>'id' IN (
             SELECT p.recovery_metadata->'partido'->>'id' FROM data_gap p
              WHERE p.feed = 'orderflow' AND p.exchange = $1 AND p.symbol = $2 AND p.recovery_metadata ? 'partido'
                AND least(p.start_ts, (p.recovery_metadata->'partido'->>'desde')::timestamptz) < $4
                AND greatest(p.end_ts, (p.recovery_metadata->'partido'->>'hasta')::timestamptz) > $3))
 ORDER BY id"""
GAPS_REBAJA_SQL = """
SELECT DISTINCT ON (g.id) g.id, g.symbol, g.start_ts, g.end_ts, g.recovery_metadata ? 'partido' AS partido FROM data_gap g
  JOIN unnest($2::text[], $3::timestamptz[]) AS m(symbol, ts) ON g.symbol = m.symbol AND g.start_ts <= m.ts AND g.end_ts > m.ts
 WHERE g.feed = 'orderflow' AND g.exchange = $1 AND g.detection_source = 'app.orderflow' AND g.evidence_type = 'disconnect'
 ORDER BY g.id"""
GAP_POR_ID_SQL = """
SELECT id, exchange AS venue, symbol, start_ts, end_ts, status, evidence_type, recovery_metadata, resolution_reason FROM data_gap
 WHERE id = $1 OR feed = 'orderflow' AND exchange = $2 AND recovery_metadata->'partido'->>'id' = $1::bigint::text
 ORDER BY start_ts FOR UPDATE"""
GRANDES_CUENTA_SQL = """
SELECT count(*) FROM orderflow_grande g JOIN unnest($1::text[], $2::text[]) AS m(symbol, id) USING (symbol, id)
 WHERE g.venue = $3"""
# Que perdio cada tipo de fila (evidence_type) que escribe app/orderflow.py. Decide el tipo y no el motivo, que es texto y
# no cambia cuando la fila se alarga con otros minutos:
#   disconnect        el minuto se cerro con menos de 60 s                                     -> 60 s la reparan
#   collector_outage  nadie escucho esos minutos, o el proceso anterior no llego a cerrarlos   -> 60 s la reparan
#   queue_full        la memoria se lleno: falta cinta o alguna grande (con sus 60 s y las celdas enteras), o el minuto
#                     entero -> haria falta reponer tambien orderflow_cinta, y esta herramienta no lo hace
# Cualquier otro valor no se sabe que perdio: no se cierra nunca.
COBERTURA = ("disconnect", "collector_outage")
ABIERTO = {"queue_full": "cinta sin reponer"}
RAZON = "repuesto desde el historico publico del venue (scripts/orderflow_repone.py), con contraste previo"


class Pendiente(Exception):
    """Ahora no se puede, y no es un fallo: la fuente aun no publica ese dia (Bybit: el fichero de un dia sale al
    siguiente), contesta con un codigo HTTP de error, no contesta o corta la bajada. El texto es el motivo."""

    def segun(self, minutos: list[datetime]) -> str:
        """El motivo, para quien sabe que `minutos` son los del hueco."""
        return str(self)


class Desorden(Pendiente):
    """En un borde de lo leido (`borde`, en ms) los numeros no siguen a la hora. El lector solo sabe que es el `cual` de lo que le piden,
    que puede ser el hueco, el contraste de antes o los dos seguidos: el final del contraste es donde empieza el hueco."""

    def __init__(self, quien: str, cual: str, borde: int, que: str) -> None:
        super().__init__(f"{quien}: en el {cual} del hueco {que}")
        self.quien, self.cual, self.borde, self.que = quien, cual, borde, que

    def segun(self, minutos: list[datetime]) -> str:
        bordes = {_ms(t): cual for a, b in _tramos(minutos) for t, cual in ((a, "principio del hueco"), (b, "final del hueco"))}
        return f"{self.quien}: en el {bordes.get(self.borde, f'{self.cual} del contraste')} {self.que}"


@dataclass(frozen=True)
class Nota:
    """Lo que un lector dice de un minuto (`ts_ms`, su principio), delante de sus operaciones: que no pudo probar que este entero
    (`sin_probar`, el motivo), o que lo prueba la vela publicada y no los numeros (`por_vela`, por que). Uno de los dos."""
    ts_ms: int
    sin_probar: str = ""
    por_vela: str = ""


class Corto(Pendiente):
    """El fichero de un dia esta bien pero acaba mucho antes de medianoche. Del minuto de su ultima operacion no se sabe si
    esta entero, ni de los que le siguen si son calma o es que faltan: no se certifican. Los demas, si. Un minuto a medias
    dado por bueno no cuadraria con el fichero entero cuando se publique, y el contraste pararia el resto del dia."""

    def __init__(self, dia: str, ultima_ms: int, fin_dia_ms: int) -> None:
        hora = datetime.fromtimestamp(ultima_ms / 1000, UTC)
        super().__init__(f"{dia}: el fichero acaba a las {hora:%H:%M:%S} UTC, {(fin_dia_ms - ultima_ms) // 1000} s antes de "
                         f"{'medianoche' if not fin_dia_ms % 86_400_000 else 'las 16:00, donde acaba su dia'}; de las {hora:%H:%M} en adelante no se certifica")


class Invalido(RuntimeError):
    """El fichero de un dia no se puede leer entero o no es lo que se pidio: no certifica nada de ese dia."""

    def __init__(self, dia: str, motivo: str) -> None:
        super().__init__(f"el fichero del {dia} no vale: {motivo}")
        self.dia, self.motivo = dia, motivo


class Ocupada(RuntimeError):
    """Otra orden de la cinta esta en marcha."""


@contextlib.contextmanager
def una_orden(carpeta: Path | None, quien: str) -> Iterator[None]:
    """Mientras dura, ninguna otra orden de la cinta. Sin carpeta (una lectura fuera de la puerta) no hay cerrojo que tomar."""
    if carpeta is None or not carpeta.is_dir():
        yield
        return
    with os.fdopen(os.open(carpeta / CERROJO, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o640), "r+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Ocupada(f"hay otra orden de la cinta en marcha ({f.read(200).strip() or 'no dice cual'}); no se hace nada") from None
        f.truncate(0)
        f.write(f"{quien}, desde las {datetime.now(UTC):%Y-%m-%d %H:%MZ}\n")
        f.flush()
        yield


def de_la_orden(args: argparse.Namespace) -> Path | None:
    """La carpeta de las copias de una orden: la de la puerta y, a mano, la de siempre si escribe."""
    return Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS) if args.escribe or os.environ.get("STATE_DIRECTORY") else None


class SinCopia(RuntimeError):
    """No hay donde guardar la copia de lo que se va a borrar: no se borra."""


class Cambio(Exception):
    """El minuto ya no esta como en la copia: escribirlo borraria algo que no esta guardado."""


class NoDeshace(RuntimeError):
    """La copia no vale, o lo que hay ya no es lo que esa corrida escribio. No se ha tocado nada."""


def lee_json(texto: str | bytes) -> Any:
    """Como el servicio: las cantidades con decimales quedan en Decimal, nunca en float."""
    return json.loads(texto, parse_float=Decimal)


def _json(valor: Any) -> dict:
    """jsonb: asyncpg lo da en texto; el doble de las pruebas, ya en dict."""
    return (json.loads(valor) if isinstance(valor, str) else valor) or {}


def _vivo(venue: str, msg: dict) -> list[OF.Op]:
    """La fila historica, vestida como el mensaje EN VIVO de esa operacion, por el MISMO interpreta() del servicio."""
    return OF.interpreta(venue, json.dumps(msg, default=str))


# ------------------------------------------------------------------------------------------------------- la red
@contextlib.contextmanager
def _o_pendiente() -> Iterator[None]:
    """Un fallo de la red o de la fuente deja pendiente lo que se pedia; no para la corrida."""
    try:
        yield
    except urllib.error.HTTPError as e:
        raise Pendiente(f"HTTP {e.code}") from e
    except urllib.error.URLError as e:
        raise Pendiente(f"no se pudo conectar ({e.reason})") from e
    except (OSError, http.client.HTTPException) as e:
        raise Pendiente(f"bajada cortada ({type(e).__name__})") from e


class _Bajada:
    """El cuerpo de una respuesta. Si la conexion se corta antes de los bytes anunciados, read() daria un final normal y
    el gzip a medias pareceria un fichero malo: aqui es Pendiente. Un gzip cortado que llega con todos sus bytes es el
    fichero publicado, y ese no vale (Invalido)."""

    def __init__(self, r: Any) -> None:
        self.r = r

    def read(self, n: int = -1) -> bytes:
        with _o_pendiente():
            x = self.r.read(n)
        if not x and n and self.r.length:
            raise Pendiente(f"bajada cortada (faltan {self.r.length} bytes)")
        return x


def _bolsa(host: str) -> str:
    """De que bolsa es un servidor; uno que no es de ninguna, el mismo."""
    return next((b for b in BOLSAS if b in host.split(".")), host)


class Red:
    solo_ficheros = False           # CIN-3: True en la corrida diaria, que no le pide nada a ninguna API (orderflow_diaria.py)

    def __init__(self, intentos: int = 8) -> None:
        self.intentos = intentos
        self.peticiones = 0
        self.frenados: set[str] = set()

    def _abre(self, url: str) -> Any:
        req = urllib.request.Request(url, headers={"User-Agent": "coinalyze-orderflow-repone/1"})
        bolsa = _bolsa(req.host)
        if bolsa in self.frenados:
            raise Pendiente(f"{bolsa} ya contesto que no se le pida, o que se le pide demasiado; en esta corrida no se le pide mas")
        for i in range(self.intentos):
            try:
                self.peticiones += 1
                return urllib.request.urlopen(req, timeout=60)
            except urllib.error.HTTPError as e:
                if e.code == 403 or e.code in (418, 429) and req.host in SIN_INSISTIR:
                    self.frenados.add(bolsa)
                    raise
                if e.code not in (418, 429) and e.code < 500 or i == self.intentos - 1:
                    raise
                espera = float(e.headers.get("Retry-After") or 2 ** i)
            except (urllib.error.URLError, TimeoutError):
                if i == self.intentos - 1:
                    raise
                espera = 2 ** i
            time.sleep(min(espera, 120))
        raise RuntimeError("inalcanzable")

    def json(self, url: str, params: dict, pausa: float = 0.0) -> Any:
        with _o_pendiente(), self._abre(f"{url}?{urllib.parse.urlencode(params)}") as r:
            datos = lee_json(r.read())
        time.sleep(pausa)
        return datos

    def _publicado(self, url: str) -> Any:
        """La respuesta, o None si ese fichero no esta (404)."""
        try:
            with _o_pendiente():
                return self._abre(url)
        except Pendiente as p:
            if isinstance(p.__cause__, urllib.error.HTTPError) and p.__cause__.code == 404:
                return None
            raise

    def lineas(self, url: str) -> Iterator[str] | None:
        r = self._publicado(url)
        return None if r is None else io.TextIOWrapper(gzip.GzipFile(fileobj=_Bajada(r)), encoding="ascii")

    def primera(self, url: str) -> str | None:
        """La primera fila de datos del CSV de un zip publicado, del que solo se lee el principio. None si no esta o no se entiende."""
        r = self._publicado(url)
        if r is None:
            return None
        with r:
            x = _Bajada(r).read(2**16)
        cabe = 30 + int.from_bytes(x[26:28], "little") + int.from_bytes(x[28:30], "little")
        try:
            texto = zlib.decompressobj(-zlib.MAX_WBITS).decompress(x[cabe:], 4096).decode("ascii")
        except (zlib.error, UnicodeError):
            return None
        return texto.split("\n")[1].rstrip("\r") if texto.count("\n") > 1 else None

    def baja(self, url: str, sitio: IO[bytes]) -> str | None:
        """El fichero, a `sitio` y a trozos. Devuelve su sha256, o None si no esta publicado. Si no cabe en el disco: Pendiente."""
        suma = hashlib.sha256()
        return None if self._baja(url, sitio, suma) is None else suma.hexdigest()

    def baja_md5(self, url: str, sitio: IO[bytes]) -> tuple[str, str] | None:
        """Como baja(): (su md5, el que el servidor dice en content-md5 o "" si no dice ninguno), los dos en hexadecimal."""
        suma = hashlib.md5(usedforsecurity=False)
        r = self._baja(url, sitio, suma)
        if r is None:
            return None
        try:
            return suma.hexdigest(), base64.b64decode(r.headers.get("Content-MD5") or "", validate=True).hex()
        except ValueError:
            return suma.hexdigest(), ""

    def _baja(self, url: str, sitio: IO[bytes], suma: Any) -> Any:
        r = self._publicado(url)
        if r is None:
            return None
        cuerpo = _Bajada(r)
        with r:
            try:
                _cabe(CARPETA_BAJADAS, r.length or 0, "la bajada")
                while x := cuerpo.read(2**20):
                    _cabe(CARPETA_BAJADAS, len(x), "la bajada")
                    sitio.write(x)
                    suma.update(x)
            except SinCopia as e:
                raise Pendiente(str(e)) from e
        return r


# ---------------------------------------------------------------------------------------------------- las fuentes
# Cada una: (red, venue, activo, ini_ms, fin_ms) -> Op de [ini_ms, fin_ms) EN ORDEN de minuto. Las que prueban lo que dan con
# con_prueba meten ademas una Nota delante de un minuto que no pudieron probar, o que probo la vela.
Falta = tuple[int, int, str]                 # (desde, hasta, motivo), en ms y los dos dentro: ahi puede faltar alguna operacion


def _velas(red: Any, venue: str, activo: str, a: int, b: int) -> dict[int, Decimal]:
    """{minuto en ms: volumen en base} de las velas de 1 minuto que publica la bolsa, de [a, b). La que no publica, no esta."""
    inst, dentro = OF.MERCADOS[venue].instrumentos[activo], {"symbol": OF.MERCADOS[venue].instrumentos[activo]}
    url, escala = URL_VELA[venue].format(inst), 1
    if venue == "coinbase_spot":
        dentro, escala = {"granularity": 60, "start": f"{_hora_ms(a)}Z", "end": f"{_hora_ms(b - 60_000)}Z"}, 1000
    elif venue == "bitget_usdt":
        dentro |= {"productType": "USDT-FUTURES", "granularity": "1m", "startTime": a, "endTime": b, "limit": VELAS}
    elif venue in URL_BYBIT:
        dentro |= {"category": venue.removeprefix("bybit_"), "interval": 1, "start": a, "end": b - 1, "limit": VELAS}
    else:
        dentro |= {"interval": "1m", "startTime": a, "endTime": b - 1, "limit": VELAS}
    r = red.json(url, dentro, PAUSA_S[venue])
    try:
        lista = r["data"] if venue == "bitget_usdt" else r["result"]["list"] if venue in URL_BYBIT else r
        return {int(x[0]) * escala: Decimal(x[5]) for x in lista}
    except (LookupError, TypeError, ValueError, ArithmeticError):
        if venue in URL_BYBIT and isinstance(r, dict) and r.get("retCode") == 10006:        # su 429, que llega con un 200
            red.frenados.add("bybit")
        raise Pendiente(f"velas de {venue} {inst}: contesta {str(r)[:200]}") from None


def con_prueba(lee: Callable[..., Iterator[OF.Op]], red: Any, venue: str, activo: str, ini: int, fin: int, *,
               siempre: bool = False) -> Iterator[OF.Op | Nota]:
    """Lo que da `lee`, minuto a minuto, tal cual. En cada minuto que toque una Falta (`lee` las apunta antes de dar la operacion que
    sigue) o, con `siempre`, en todos, lo leido tiene que sumar el volumen de la vela publicada, exacto: si no, o si no hay vela, el
    minuto va con su Nota, y no se escribe. Si `lee` se para, lo del minuto abierto sale igual: cierra el de antes, y el suyo no."""
    faltas: list[Falta] = []
    velas: dict[int, Decimal] = {}
    pedidas = 0

    def cierra(m: int, suyas: list[OF.Op]) -> Iterator[OF.Op | Nota]:
        nonlocal velas, pedidas
        motivo = "; ".join(dict.fromkeys(x for a, b, x in faltas if a < m + 60_000 and b >= m))
        if siempre or motivo:
            mal = ""
            if venue not in URL_VELA:
                mal = "y su vela solo la da la API de su bolsa, a la que no se le pide nada"
            elif m >= pedidas:
                pedidas = min(fin, m + VELAS * 60_000)
                try:
                    velas = _velas(red, venue, activo, m, pedidas)
                except Pendiente as p:
                    if siempre:
                        raise Pendiente(f"sin las velas publicadas no se puede probar: {p}") from p
                    mal, pedidas = f"su vela no se pudo leer ({p})", m
            leido, vela = sum({op.id: op.base for op in suyas}.values(), OF.ZERO), velas.get(m)
            mal = mal or ("la bolsa no publica su vela" if vela is None else
                          f"lo leido suma {leido.normalize():f} y su vela publica {vela.normalize():f}" if vela != leido else "")
            if mal:
                yield Nota(m, sin_probar=f"{motivo}; {mal}" if motivo else mal)
            elif motivo:
                yield Nota(m, por_vela=f"{motivo}; lo leido suma lo que publica su vela, {vela.normalize():f}")
        yield from suyas

    m, suyas = ini // 60_000 * 60_000, list[OF.Op]()
    try:
        for op in lee(red, venue, activo, ini, fin, faltas):
            while op.ts_ms >= m + 60_000:
                yield from cierra(m, suyas)
                m, suyas = m + 60_000, []
            suyas.append(op)
    except (Pendiente, Invalido):
        yield from suyas
        raise
    while m < fin:
        yield from cierra(m, suyas)
        m, suyas = m + 60_000, []


def por_numero(quien: str, pide: Callable[[int], list[dict]], n: int, ini: int, fin: int, numero: Callable[[dict], int],
               hora: Callable[[dict], int], faltas: list[Falta]) -> Iterator[dict]:
    """Las filas de [ini, fin) de una fuente que las numera de una en una, contadas desde la ultima de antes de `ini` hasta la primera de
    `fin` o posterior. `pide(k)`: una pagina con las que siguen desde la k, en cualquier orden; las que ya pasaron no cuentan. `n`: el
    numero por el que la fuente dice que empieza el hueco; si se equivoca de poco, por atras aparecen las que se callo. A una que falta se
    la pide una vez mas; si no viene, queda en `faltas` y se sigue con la siguiente. Una pagina vacia no cierra nada: Pendiente."""
    k = n
    for _ in range(PAGINAS_ATRAS):
        k = max(0, k - 1000)
        if antes := [x for x in pide(k) if hora(x) < ini]:
            break
    else:
        raise Pendiente(f"{quien}: no da la operacion de antes del hueco, que empieza en la {n}; no se puede saber si lo da entero")
    base = max(antes, key=numero)
    seq, t, repetida = numero(base), hora(base), False
    while True:
        for x in (pagina := sorted((x for x in pide(seq + 1) if numero(x) > seq), key=numero)):
            if numero(x) <= seq:                             # dos veces en la misma pagina
                continue
            if numero(x) > seq + 1:
                if not repetida:
                    break
                cuantas = f"la operacion {seq + 1}" if numero(x) == seq + 2 else f"de la operacion {seq + 1} a la {numero(x) - 1}"
                faltas.append((min(t, hora(x)), max(t, hora(x)), f"{quien}: falta {cuantas}, pedida dos veces"))
            seq, t, repetida = numero(x), hora(x), False
            if t >= fin:
                return
            if t >= ini:
                yield x
        else:
            if pagina:
                continue
            if repetida:
                raise Pendiente(f"{quien}: se acaba en la operacion {seq}, de las {_hora_ms(t)}, y para cerrar el hueco hace falta una de "
                                f"las {_hora_ms(fin)} o posterior")
        repetida = True


def _binance(red: Any, venue: str, activo: str, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
    """aggTrades: por hora (ventanas < 1 h) solo para saber por que numero empieza; despues, fromId. Mismo agregado que el stream
    @aggTrade."""
    inst, url, pausa = OF.MERCADOS[venue].instrumentos[activo], URL_BINANCE[venue], PAUSA_S[venue]

    def una_hora(t: int) -> list[dict]:
        return red.json(url, {"symbol": inst, "startTime": t, "endTime": t + 3_600_000 - 1, "limit": 1000}, pausa)

    t = ini
    while not (lote := una_hora(t) or una_hora(t)):              # vacia, se pide otra vez: puede ser calma o una respuesta en falso
        t += 3_600_000
        if t >= fin + CIERRE_MS:
            raise Pendiente(f"{venue} {inst}: ninguna operacion hasta 6 h despues del hueco; no se puede saber si lo da entero")
    for x in por_numero(f"{venue} {inst}", lambda n: red.json(url, {"symbol": inst, "fromId": n, "limit": 1000}, pausa),
                        min(int(x["a"]) for x in lote), ini, fin, lambda x: int(x["a"]), lambda x: int(x["T"]), faltas):
        yield from _vivo(venue, {"data": {**x, "e": "aggTrade", "s": inst}})


def binance(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op | Nota]:
    return con_prueba(_binance, red, venue, activo, ini, fin)


def _trozos(ini: int, fin: int) -> Iterator[tuple[int, int]]:
    for a in range(ini, fin, TROZO_MS):
        yield a, min(a + TROZO_MS, fin)


def _coinbase(red: Any, venue: str, activo: str, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
    """/products/<p>/trades: trade_id correlativo por producto; after=X da las de id < X (1000 como mucho). Se busca por
    biseccion el primer id con hora >= ini y se avanza de 1000 en 1000. side es el del MAKER, como en matches."""
    prod, pausa = OF.MERCADOS[venue].instrumentos[activo], PAUSA_S[venue]
    url = URL_COINBASE.format(prod)

    def hora(fila: dict) -> int:
        return OF._ms_iso(fila["time"])

    if not (ultima := red.json(url, {"limit": 1}, pausa)):
        raise Pendiente(f"{venue} {prod}: no contesta ninguna operacion")
    lo, hi = 1, int(ultima[0]["trade_id"]) + 1
    while lo < hi:
        mid = (lo + hi) // 2
        r = red.json(url, {"limit": 1, "after": mid + 1}, pausa)
        if r and hora(r[0]) >= ini:
            hi = mid
        else:
            lo = mid + 1
    for x in por_numero(f"{venue} {prod}", lambda n: red.json(url, {"limit": 1000, "after": n + 1000}, pausa), lo, ini, fin,
                        lambda x: int(x["trade_id"]), hora, faltas):
        yield from _vivo(venue, {"type": "match", "product_id": prod, **x})


def coinbase(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op | Nota]:
    return con_prueba(_coinbase, red, venue, activo, ini, fin)


def _bitget(red: Any, venue: str, activo: str, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
    """fills-history (USDT-FUTURES): de la mas nueva hacia atras dentro de [startTime, endTime], 1000 por peticion,
    idLessThan para la siguiente. side llega 'Buy'/'Sell'; en vivo, en minusculas. La ventana pasa MARGEN_MS del final de
    lo que se quiere, y de ahi en adelante no sale nada. Sus numeros no son seguidos: si falta alguna, lo dice la vela."""
    inst, pausa = OF.MERCADOS[venue].instrumentos[activo], PAUSA_S[venue]
    for a, b in _trozos(ini, fin):
        filas, vistas, otra_vez = list[dict](), set[str](), False
        params = {"symbol": inst, "productType": "USDT-FUTURES", "startTime": a, "endTime": b - 1 + MARGEN_MS, "limit": 1000}
        while True:
            r = red.json(URL_BITGET, params, pausa)
            if r.get("code") != "00000":
                raise RuntimeError(f"bitget {inst}: {str(r)[:200]}")
            datos = r.get("data") or []                          # lo que ya no sirve: una lista vacia, o null
            nuevas = {x["tradeId"] for x in datos} - vistas
            if not datos or not nuevas and otra_vez:             # dos paginas seguidas sin nada nuevo: no da mas
                break
            otra_vez = not nuevas
            vistas |= nuevas
            filas += [x for x in datos if a <= int(x["ts"]) < b]
            params = {**params, "idLessThan": datos[-1]["tradeId"]}
        for x in sorted(filas, key=lambda x: (int(x["ts"]), int(x["tradeId"]))):
            yield from _vivo(venue, {"action": "update", "arg": {"instType": "USDT-FUTURES", "channel": "trade",
                                                                 "instId": inst},
                                     "data": [{**x, "side": str(x["side"]).lower()}]})


def bitget(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op | Nota]:
    return con_prueba(_bitget, red, venue, activo, ini, fin, siempre=True)


def deribit_historico(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op]:
    """get_last_trades_by_instrument_and_time de history.deribit.com, tenga la edad que tenga lo pedido. Lo que falte de una respuesta
    pareceria calma y se certificaria con ceros, asi que se cuentan: los trade_seq, correlativos por instrumento, tienen que llegar uno a
    uno desde una operacion anterior a `ini` hasta pasado `fin`, y ninguna sale de aqui antes de tiempo. Lo que no se puede cerrar asi
    es Pendiente. Una operacion repetida (mismo trade_seq) cuenta una vez.
    Las paginas (medido 2026-12-23, 40 seguidas de BTC): 1000 en orden de hora, pero dentro de un ms en uno cualquiera, y el corte cae en
    medio de un ms. Por eso, si hay mas, el ultimo ms de la pagina se tira y la siguiente empieza en el. Y el numero no sigue siempre a
    la hora (retrocede 1-3 ms, 69 veces en 36 h): la que falta puede venir en la pagina siguiente, y solo se da por perdida cuando la
    pagina ya pasa en DESORDEN_MS de una con numero mayor. Con ese mismo margen se sueltan las operaciones y se cierra el final.
    Dentro del hueco eso no quita ni cambia de minuto a ninguna. En su borde se para: una de dentro con un numero que no es mayor que el
    de la ultima de antes, o una de antes del final con uno mayor que el de la primera de despues, deja el hueco Pendiente."""
    inst = OF.MERCADOS[venue].instrumentos[activo]

    def pide(desde: int, hasta: int, orden: str) -> tuple[list[dict], bool]:
        r = red.json(URL_DERIBIT_HIST, {"instrument_name": inst, "start_timestamp": desde, "end_timestamp": hasta, "count": 1000,
                                        "sorting": orden}, PAUSA_HIST_S)
        x = r.get("result") if isinstance(r, dict) else None
        if not isinstance(x, dict) or "trades" not in x:
            raise Pendiente(f"historico de deribit, {inst}: contesta {str(r)[:200]}")
        if ajenas := {t["instrument_name"] for t in x["trades"]} - {inst}:
            raise Pendiente(f"historico de deribit, {inst}: trae operaciones de {sorted(ajenas)}")
        return x["trades"], bool(x.get("has_more"))

    def hora(x: dict) -> int:
        return int(x["timestamp"])

    # La cuenta empieza en una de DESORDEN_MS antes del hueco, si la hay: ninguna de dentro tiene un numero menor. Y se lee desde
    # DESORDEN_MS antes de ella: las de numero mayor estan todas de ahi en adelante
    antes = pide(ini - CIERRE_MS, ini - DESORDEN_MS - 1, "desc")[0] or pide(ini - CIERRE_MS, ini - 1, "desc")[0]
    if not antes:
        raise Pendiente(f"historico de deribit, {inst}: ninguna operacion en las 6 h de antes del hueco; no se puede saber si lo da entero")
    base = max([x for x in antes if hora(x) < ini - DESORDEN_MS] or antes, key=lambda x: int(x["trade_seq"]))
    seq, alto = int(base["trade_seq"]), hora(base)
    primera = seq

    def desorden(n: int, x: dict, cual: str) -> Pendiente:
        return Desorden(f"historico de deribit, {inst}", cual, ini if cual == "principio" else fin, "las operaciones no siguen el orden de "
                        f"su numero (la {n} es de las {_hora_ms(hora(x))}); no se da por entero")

    t, sueltas, contadas = alto - DESORDEN_MS, dict[int, dict](), list[dict]()     # llegadas sin su turno; con el, y aun sin dar
    while True:
        trades, hay_mas = pide(t, fin - 1 + CIERRE_MS, "asc")
        corte = max(map(hora, trades), default=0) if hay_mas else fin + CIERRE_MS          # hasta aqui, sin incluirlo, esta todo dado
        if corte <= t:
            raise Pendiente(f"historico de deribit, {inst}: una pagina de {len(trades)} operaciones, y dice que hay mas, no pasa de las "
                            f"{_hora_ms(t)}; no se puede seguir")
        for x in trades:
            n = int(x["trade_seq"])
            if n <= primera and hora(x) >= ini:
                raise desorden(n, x, "principio")
            if n > seq and hora(x) < corte:
                sueltas[n] = x
        while x := sueltas.pop(seq + 1, None):
            for borde, cual in ((ini, "principio"), (fin, "final")):       # de un lado, con un numero mayor que una del otro
                if hora(x) < borde <= alto:
                    raise desorden(seq + 1, x, cual)
            seq, alto = seq + 1, max(alto, hora(x))
            contadas.append(x)
        if sueltas and min(map(hora, sueltas.values())) + DESORDEN_MS < corte:
            raise Pendiente(f"historico de deribit, {inst}: faltan operaciones, la {seq + 1} no viene y la {min(sueltas)} si")
        # Lo que aun no ha llegado es de `alto` - DESORDEN_MS o posterior: lo de antes puede salir, y en orden de hora
        contadas.sort(key=lambda x: (hora(x), int(x["trade_seq"])))
        salen = sum(hora(x) < alto - DESORDEN_MS for x in contadas)
        for x in contadas[:salen]:
            if ini <= hora(x) < fin:
                yield from _vivo(venue, {"jsonrpc": "2.0", "method": "subscription",
                                         "params": {"channel": f"trades.{inst}.100ms", "data": [x]}})
        del contadas[:salen]
        if alto - DESORDEN_MS >= fin:
            return
        if not hay_mas:
            raise Pendiente(f"historico de deribit, {inst}: se acaba en la operacion {seq}, de las {_hora_ms(alto)}, y para cerrar el "
                            f"hueco hace falta una de las {_hora_ms(fin + DESORDEN_MS)} o posterior")
        t = corte


def _hora_ms(ms: int) -> str:
    return f"{datetime.fromtimestamp(ms // 1000, UTC):%Y-%m-%dT%H:%M:%S}.{ms % 1000:03d}"


def _fila_bybit(venue: str, inst: str, d: str, cab: list[str], linea: str) -> tuple[int, dict]:
    """Una fila del fichero -> (ts en ms, la operacion como en el mensaje en vivo). ValueError si no se entiende."""
    c = linea.strip().split(",")
    try:
        if len(c) != len(cab):
            raise ValueError
        if venue == "bybit_linear":
            ts, x = int(Decimal(c[0]) * 1000), {"s": c[1], "S": c[2], "v": c[3], "p": c[4], "i": c[6]}
        else:
            ts, x = int(c[1]), {"s": inst, "S": c[4].capitalize(), "v": c[3], "p": c[2], "i": f"fichero:{d}:{c[0]}"}
        if x["s"] != inst or x["S"] not in ("Buy", "Sell") or not (c[0] and x["i"]) \
                or not (Decimal(x["v"]).is_finite() and Decimal(x["p"]).is_finite()):
            raise ValueError
    except (ValueError, ArithmeticError):
        raise ValueError(f"no se entiende {linea.strip()[:100]!r}") from None
    return ts, x


def _valida_bybit(red: Any, venue: str, inst: str, dia: date, ini: int, fin: int, sitio: Any,
                  faltas: list[Falta]) -> tuple[list[str], int]:
    """Lee el fichero de `dia` ENTERO, deja en `sitio` sus filas de [ini, fin) y devuelve la cabecera y la hora (ms) de su
    ultima operacion. Pendiente si no esta publicado; Invalido si algo no cuadra, sin que haya salido una sola
    operacion. En el de contado, cada fila que no lleva el numero que sigue al de la anterior (la primera, el 1) deja en `faltas` lo que
    hay entre las dos; y lo de despues de la ultima, siempre: que lo sea no lo dice ningun numero."""
    d, ini_dia = dia.isoformat(), _ms(datetime(dia.year, dia.month, dia.day, tzinfo=UTC))
    it = red.lineas(URL_BYBIT[venue].format(i=inst, d=d))
    if it is None:
        raise Pendiente("sin publicar")
    n = ultimo = ultima_ms = 0
    numero, antes = 1, ini_dia               # bybit_spot: el que le toca a la fila siguiente, y la hora de la de antes
    try:
        cab = next(it, "").strip().split(",")
        if cab == [""]:
            raise ValueError("esta vacio")
        if not (cab[:7] == CAB_LINEAL if venue == "bybit_linear" else
                cab[0] == "id" and cab[1:2] and cab[1].startswith("timestamp") and cab[2:5] == ["price", "volume", "side"]):
            raise ValueError(f"cabecera inesperada {','.join(cab)[:100]!r}")
        for linea in it:
            n += 1
            ts, _ = _fila_bybit(venue, inst, d, cab, linea)
            if not ini_dia <= ts < ini_dia + 86_400_000:
                raise ValueError(f"operacion de otro dia ({ts})")
            if n == 1 and ini <= ini_dia and ts - ini_dia > FIN_FICHERO_MS:  # los minutos de antes saldrian con un cero falso
                raise ValueError(f"le falta el principio: la primera operacion es {(ts - ini_dia) // 1000} s despues de las 00:00")
            ultima_ms = max(ultima_ms, ts)
            if venue == "bybit_spot":
                suyo = linea.split(",", 1)[0]
                if suyo != str(numero) and min(antes, ts) < fin and max(antes, ts) >= ini:
                    faltas.append((min(antes, ts), max(antes, ts),
                                   f"fichero del {d}: la fila {n} lleva el numero {suyo[:40]} y no el {numero}"))
                numero, antes = max(numero, int(suyo) + 1 if suyo.isdecimal() else 0), ts
            if ini <= ts < fin:
                if ts // 60_000 < ultimo:
                    raise ValueError(f"vuelve a un minuto anterior ({ts})")
                ultimo = ts // 60_000
                sitio.write(linea.strip() + "\n")
        if not n:
            raise ValueError("no trae ninguna operacion")
        if venue == "bybit_spot" and not getattr(red, "solo_ficheros", False):
            faltas.append((ultima_ms, ini_dia + 86_400_000 - 1,
                           f"fichero del {d}: acaba en la {numero - 1}, y no dice que sea la ultima del dia"))
    except (UnicodeError, OSError, EOFError, zlib.error, http.client.HTTPException) as e:
        raise Invalido(d, f"no se puede leer entero ({type(e).__name__} tras la fila {n})") from e
    except ValueError as e:
        raise Invalido(d, f"{e}" + (f", fila {n}" if n else "")) from e
    return cab, ultima_ms


def _bybit(red: Any, venue: str, activo: str, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
    """Ficheros diarios de public.bybit.com (un dia se publica al siguiente; si no esta: Pendiente), cada uno validado
    entero antes de dar su primera operacion (si no vale: Invalido). Si acaba a mas de FIN_FICHERO_MS de medianoche y se
    pidio el minuto de su ultima operacion o alguno posterior, da lo que trae y al final: Corto.
    trading (lineal): timestamp en s con decimales, side Buy/Sell, size en base, trdMatchID = el i del vivo.
    spot: id (correlativo DEL DIA, no el del vivo), timestamp en ms, side en minusculas: id propio 'fichero:<dia>:<id>'."""
    inst = OF.MERCADOS[venue].instrumentos[activo]
    dia = datetime.fromtimestamp(ini / 1000, UTC).date()
    while dia <= datetime.fromtimestamp((fin - 1) / 1000, UTC).date():
        if getattr(red, "solo_ficheros", False):
            yield from _bybit_en_disco(red, venue, inst, dia, ini, fin, faltas)
            dia += timedelta(days=1)
            continue
        with tempfile.SpooledTemporaryFile(max_size=EN_MEMORIA, mode="w+", encoding="utf-8") as sitio:
            try:
                cab, ultima = _valida_bybit(red, venue, inst, dia, ini, fin, sitio, faltas)
            except Pendiente as p:
                raise Pendiente(f"{dia.isoformat()}: {p}") from p
            sitio.seek(0)
            for linea in sitio:
                ts, x = _fila_bybit(venue, inst, dia.isoformat(), cab, linea)
                yield from _vivo(venue, {"topic": f"publicTrade.{inst}", "data": [{"T": ts, **x}]})
        _mira_el_final(dia, ultima, fin)
        dia += timedelta(days=1)


class _Nada:
    """Donde _valida_bybit deja las filas cuando el fichero ya esta en el disco y se va a leer otra vez."""

    def write(self, _: str) -> None:
        pass


def _bybit_en_disco(red: Any, venue: str, inst: str, dia: date, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
    """Un dia de `_bybit` con el fichero ya bajado (red.lineas lo da las veces que haga falta): se lee dos veces, una para validarlo entero
    y otra para darlo, y no se escribe descomprimido (el mayor son mas de 1 GB)."""
    try:
        cab, ultima = _valida_bybit(red, venue, inst, dia, ini, fin, _Nada(), faltas)
        it = red.lineas(URL_BYBIT[venue].format(i=inst, d=dia.isoformat()))
    except Pendiente as p:
        raise Pendiente(f"{dia.isoformat()}: {p}") from p
    next(it)
    for linea in it:
        ts, x = _fila_bybit(venue, inst, dia.isoformat(), cab, linea)
        if ini <= ts < fin:
            yield from _vivo(venue, {"topic": f"publicTrade.{inst}", "data": [{"T": ts, **x}]})
    _mira_el_final(dia, ultima, fin)


def bybit(red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op | Nota]:
    """Los dos ficheros, cada minuto contra su vela. El numero de fila de bybit_spot no basta: lo pone quien escribe el fichero, y una
    operacion perdida antes de numerar no deja salto (18 de 25 corridas de la auditoria escribian un minuto corto).
    La corrida diaria (red.solo_ficheros) no puede pedir la vela, que solo la da la API: lo prueba comparando con lo oido el dia entero."""
    return con_prueba(_bybit, red, venue, activo, ini, fin, siempre=not getattr(red, "solo_ficheros", False))


def _mira_el_final(dia: date, ultima: int, fin: int, desfase: timedelta = timedelta(0)) -> None:
    """Corto, si el fichero de `dia` acaba lejos de medianoche y se pidio el minuto de su ultima operacion o alguno posterior."""
    fin_dia = _ms(datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - desfase) + 86_400_000
    if fin_dia - ultima > FIN_FICHERO_MS and fin > ultima // 60_000 * 60_000:
        raise Corto(dia.isoformat(), ultima, fin_dia)


@dataclass
class _DiaUsdm:
    """Un fichero ya bajado y validado entero: {minuto: donde empieza su primera fila en el CSV}, la hora de su ultima, los numeros de la
    primera y la ultima (como los compara `salto`), la hora de la primera y los saltos de numero."""
    zip: zipfile.ZipFile
    indice: dict[int, int]
    ultima: int
    numeros: tuple[tuple[int, int], tuple[int, int]]
    primera: int
    faltas: list[Falta]


def salto(antes: tuple[int, int], luego: tuple[int, int]) -> str:
    """Lo que falta entre dos ordenes seguidas de binance_usdm, o "". Cada una es (agg_trade_id, operacion suelta): de la de antes, su
    ultima (last_trade_id); de la otra, su primera (first_trade_id)."""
    if luego[0] != antes[0] + 1:
        return f"tras la operacion {antes[0]} viene la {luego[0]}"
    faltan = luego[1] - antes[1] - 1
    return f"entre la operacion {antes[0]} y la {luego[0]} faltan {faltan} sueltas" if faltan > SALTO else ""


def _valida_usdm(z: zipfile.ZipFile, nombre: str, dia: date, cabecera: str = CAB_USDM, fila: re.Pattern[str] = FILA_USDM) -> _DiaUsdm:
    """El fichero de `dia`, leido ENTERO y sin guardarlo en memoria. ValueError si algo no es lo esperado. agg_trade_id sube de
    uno en uno: un salto es una fila que falta entre la hora de la de antes y la de la de despues. Si sigue y lo que salta son las
    sueltas (`salto`), lo mismo: a la bolsa le falta un trozo. `cabecera` vacia: no la trae."""
    if z.namelist() != [nombre]:
        raise ValueError(f"no trae {nombre} y nada mas")
    ini_dia, casa = _ms(datetime(dia.year, dia.month, dia.day, tzinfo=UTC)), fila.fullmatch
    indice: dict[int, int] = {}
    n = minuto = ultima = primera = 0
    primero = anterior = (0, 0)
    faltas: list[Falta] = []
    with io.TextIOWrapper(z.open(nombre), encoding="ascii", newline="") as texto:
        cab = next(texto, "") if cabecera else ""
        if cab.rstrip("\r\n") != cabecera:
            raise ValueError(f"cabecera inesperada {cab.strip()[:100]!r}" if cab else "esta vacio")
        sitio = len(cab)
        for n, linea in enumerate(texto, 1):
            x = casa(linea.rstrip("\r\n"))
            if not x:
                raise ValueError(f"no se entiende {linea.strip()[:100]!r}, fila {n}")
            a, ts = (int(x[1]), int(x[4])), int(x[6])
            if not ini_dia <= ts < ini_dia + 86_400_000:
                raise ValueError(f"operacion de otro dia ({ts}), fila {n}")
            if n == 1:
                primero, primera = a, ts
            if n == 1 and ts - ini_dia > FIN_FICHERO_MS:
                raise ValueError(f"empieza {(ts - ini_dia) // 1000} s despues de medianoche: puede faltarle el principio")
            if n > 1 and (que := salto(anterior, a)):
                if a[0] <= anterior[0]:
                    raise ValueError(f"la operacion {a[0]} no sigue a la {anterior[0]}, fila {n}")
                faltas.append((min(ultima, ts), max(ultima, ts), f"fichero del {dia}: {que}, fila {n}"))
            if ts // 60_000 != minuto:
                if ts // 60_000 < minuto:
                    raise ValueError(f"vuelve a un minuto anterior ({ts}), fila {n}")
                minuto = ts // 60_000
                indice[minuto] = sitio
            anterior, ultima = (a[0], int(x[5])), max(ultima, ts)
            sitio += len(linea)
    if not n:
        raise ValueError("no trae ninguna operacion")
    return _DiaUsdm(z, indice, ultima, (primero, anterior), primera, faltas)


class DiasUsdm:
    """Los ficheros diarios de binance_usdm que usa una corrida (data.binance.vision, con su sha256 al lado). Cada uno se baja y
    se valida una vez, tambien entre el contraste y la escritura. Van a un temporal SIN NOMBRE: se borra solo, pase lo que pase.
    Los dias de un activo se piden en orden, asi que al llegar uno se suelta el anterior: en disco, uno por activo."""

    cabecera, fila = CAB_USDM, FILA_USDM

    @staticmethod
    def url_de(inst: str, dia: date) -> str:
        return URL_USDM.format(i=inst, d=dia.isoformat())

    def __init__(self) -> None:
        self.dias: dict[tuple[str, date], _DiaUsdm | Pendiente | Invalido] = {}
        self.ficheros: dict[tuple[str, date], IO[bytes]] = {}
        self.bordes: dict[tuple[str, date, str], tuple[int, int] | None] = {}  # los numeros de la "ultima" o la "primera" de un dia, si se saben

    def close(self) -> None:
        for clave in {*self.dias, *self.ficheros}:
            self._suelta(clave)

    def _suelta(self, clave: tuple[str, date]) -> None:
        self.dias.pop(clave, None)
        if f := self.ficheros.pop(clave, None):
            with contextlib.suppress(OSError):           # lo que quedara por escribir de una bajada que no cupo
                f.close()

    def _baja(self, red: Any, activo: str, inst: str, dia: date) -> _DiaUsdm:
        url = self.url_de(inst, dia)
        nombre, sello = url.rsplit("/", 1)[-1], io.BytesIO()
        if red.baja(url + ".CHECKSUM", sello) is None:
            raise Pendiente("sin publicar")
        f = self.ficheros[activo, dia] = tempfile.TemporaryFile(dir=CARPETA_BAJADAS)  # noqa: SIM115 -- lo cierra _suelta
        suma = red.baja(url, f)
        if suma is None:
            raise Pendiente("sin publicar")
        if sello.getvalue().decode("ascii", "replace").split() != [suma, nombre]:
            raise ValueError("su sha256 no es el de su .CHECKSUM")
        return _valida_usdm(zipfile.ZipFile(f), nombre.removesuffix(".zip") + ".csv", dia, self.cabecera, self.fila)

    def _dia(self, red: Any, activo: str, inst: str, dia: date) -> _DiaUsdm:
        if (activo, dia) not in self.dias:
            for otro in [k for k in self.dias if k[0] == activo]:
                self._suelta(otro)
            d, mal = dia.isoformat(), None
            try:
                self.dias[activo, dia] = self._baja(red, activo, inst, dia)
            except Pendiente as e:
                mal = Pendiente(f"fichero diario del {d}: {e}")
            except OSError as e:                          # aqui ya solo el disco: lo de la red es Pendiente
                mal = Pendiente(f"fichero diario del {d}: no se pudo guardar en {CARPETA_BAJADAS} ({e.strerror})")
            except (UnicodeError, EOFError, zlib.error, zipfile.BadZipFile, RuntimeError) as e:
                mal = Invalido(d, f"no se puede leer entero ({type(e).__name__})")
            except ValueError as e:
                mal = Invalido(d, str(e))
            if mal:
                self._suelta((activo, dia))
                self.dias[activo, dia] = mal
        x = self.dias[activo, dia]
        self.bordes[activo, dia, "ultima"] = None if isinstance(x, Exception) else x.numeros[1]
        if isinstance(x, Exception):
            raise x
        return x

    def _primera(self, red: Any, inst: str, dia: date) -> tuple[int, int] | None:
        """red.primera da la segunda linea: sin cabecera es la segunda operacion, y de la primera se sabe su numero y donde acaban sus sueltas."""
        x, otra = self.fila.fullmatch(red.primera(self.url_de(inst, dia)) or ""), int(not self.cabecera)
        return (int(x[1]) - otra, int(x[4]) - otra) if x else None

    def _el_de_al_lado(self, red: Any, activo: str, inst: str, dia: date, cual: str) -> tuple[int, int] | None:
        """Los numeros de la operacion `cual` ("ultima" o "primera") del fichero de `dia`, o None. Para la primera basta su principio; para
        la ultima hay que bajarlo entero, si esta corrida no lo ha leido ya."""
        if (activo, dia, cual) not in self.bordes:
            self.bordes[activo, dia, cual] = None
            with contextlib.suppress(Pendiente, Invalido):
                if cual == "ultima":
                    self._dia(red, activo, inst, dia)
                else:
                    self.bordes[activo, dia, cual] = self._primera(red, inst, dia)
        return self.bordes[activo, dia, cual]

    def ops(self, red: Any, venue: str, activo: str, ini: int, fin: int) -> Iterator[OF.Op | Nota]:
        """Como las demas fuentes, con [ini, fin) de un solo dia. Nada sale antes de validar el fichero entero."""
        return con_prueba(self._ops, red, venue, activo, ini, fin)

    def _con_bordes(self, red: Any, activo: str, inst: str, dia: date, ini: int, fin: int, ini_dia: int, faltas: list[Falta]) -> Any:
        """El dia, con lo que puede faltar de [ini, fin) apuntado en `faltas`: sus saltos de numero y, si se piden, sus dos extremos."""
        fin_dia, ayer, manana = ini_dia + 86_400_000, dia - timedelta(days=1), dia + timedelta(days=1)
        # Antes que el suyo, porque en disco solo hay uno. La primera de un fichero que vale cae en sus primeros FIN_FICHERO_MS
        ultima = self._el_de_al_lado(red, activo, inst, ayer, "ultima") if ini - ini_dia <= FIN_FICHERO_MS else None
        x = self._dia(red, activo, inst, dia)
        faltas += x.faltas
        if ini <= x.primera and (not ultima or salto(ultima, x.numeros[0])):
            faltas.append((ini_dia, x.primera, f"fichero del {dia}: empieza en la operacion {x.numeros[0][0]}, y "
                           + (f"el del {ayer} acaba en la {ultima[0]}: {salto(ultima, x.numeros[0])}" if ultima
                              else f"el del {ayer} no se pudo leer" if ini - ini_dia <= FIN_FICHERO_MS else "lejos del principio de su dia")))
        if fin > x.ultima and (not (sigue := self._el_de_al_lado(red, activo, inst, manana, "primera")) or salto(x.numeros[1], sigue)):
            faltas.append((x.ultima, fin_dia - 1, f"fichero del {dia}: acaba en la operacion {x.numeros[1][0]}, y "
                           + (f"el del {manana} empieza en la {sigue[0]}: {salto(x.numeros[1], sigue)}" if sigue
                              else f"el del {manana} no se pudo leer")))
        return x

    def _ops(self, red: Any, venue: str, activo: str, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
        inst, dia = OF.MERCADOS[venue].instrumentos[activo], datetime.fromtimestamp(ini / 1000, UTC).date()
        x = self._con_bordes(red, activo, inst, dia, ini, fin, _ms(datetime(dia.year, dia.month, dia.day, tzinfo=UTC)), faltas)
        sitio = next((s for m, s in x.indice.items() if m >= ini // 60_000), None)
        if sitio is not None:
            with x.zip.open(x.zip.namelist()[0]) as crudo:
                while sitio and (salta := crudo.read(min(sitio, 2**20))):        # seek() salta de 16 en 16 MB: 170 MB de pico
                    sitio -= len(salta)
                for linea in io.TextIOWrapper(crudo, encoding="ascii"):
                    a, p, q, _, _, ts, maker = self.fila.fullmatch(linea.rstrip("\r\n")).groups()        # type: ignore[union-attr] -- ya validada
                    if int(ts) >= fin:
                        break
                    yield from _vivo(venue, {"data": {"e": "aggTrade", "s": inst, "a": int(a), "p": p, "q": q, "T": int(ts),
                                                      "m": maker.lower() == "true"}})
        _mira_el_final(dia, x.ultima, fin)


class DiasSpot(DiasUsdm):
    """Los de binance_spot, con la misma prueba: su .CHECKSUM y sus numeros de uno en uno."""

    cabecera, fila = "", FILA_BINANCE_SPOT

    @staticmethod
    def url_de(inst: str, dia: date) -> str:
        return URL_BINANCE_SPOT.format(i=inst, d=dia.isoformat())


def _dia_de(t: datetime, venue: str) -> date:
    """El dia del fichero diario en que cae un instante: el UTC o, en OKX, el suyo."""
    return (t + (DIA_OKX if venue in SIN_CUENTA else timedelta(0))).date()


@dataclass
class _DiaOkx:
    """Un fichero ya bajado y validado entero: {minuto: [donde empieza su primera fila en el CSV, donde acaba la ultima]}."""
    zip: zipfile.ZipFile
    extremos: dict[int, list[int]]
    ultima: int
    numeros: tuple[tuple[int, int], tuple[int, int]]      # el menor y el mayor; dos veces, para `salto`: cada fila es una operacion suelta
    primera: int
    faltas: list[Falta]
    columnas: list[int]                                   # donde esta cada una de CAB_OKX


def _tamano_okx(texto: str) -> Decimal:
    """El tamano de una fila de OKX, redondeado a 1e-8 con decimales exactos, nunca por un flotante. ValueError si no es un numero mayor que
    cero o si esta a mas de 1e-12 de su redondeo: eso no es ruido."""
    if LIMPIO.fullmatch(texto):
        return Decimal(texto)
    try:
        if CON_EXPONENTE.fullmatch(texto) and (x := Decimal(texto).quantize(PASO_OKX)) and abs(Decimal(texto) - x) <= RUIDO_OKX:
            return x
    except ArithmeticError:                               # no cabe en 28 cifras
        pass
    raise ValueError(f"tamano {texto[:40]!r}")


def _valida_okx(z: zipfile.ZipFile, inst: str, dia: date) -> _DiaOkx:
    """El fichero de `dia`, leido ENTERO. ValueError si algo no es lo esperado. trade_id es correlativo por instrumento, y puede venir
    en el orden que sea (`visto`, un byte por operacion): uno dos veces no vale, y los que faltan entre el menor y el mayor van a `faltas`."""
    if len(z.namelist()) != 1:
        raise ValueError("no trae un CSV y nada mas")
    ini = _ms(datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - DIA_OKX)
    extremos: dict[int, list[int]] = {}
    n = base = menor = mayor = primera = ultima = 0
    visto = bytearray()
    with io.TextIOWrapper(z.open(z.namelist()[0]), encoding="ascii", newline="") as texto:
        cab = next(texto, "")
        nombres = cab.rstrip("\r\n").split(",")
        if not set(CAB_OKX) <= set(nombres):
            raise ValueError(f"cabecera inesperada {cab.strip()[:100]!r}" if cab else "esta vacio")
        ci, ct, cl, cp, cz, ch = columnas = [nombres.index(c) for c in CAB_OKX]
        sitio = len(cab)
        for n, linea in enumerate(texto, 1):
            c = linea.rstrip("\r\n").split(",")
            try:
                if len(c) != len(nombres) or not (c[ct].isdecimal() and c[ch].isdecimal() and c[cl].lower() in ("buy", "sell")
                                                  and POSITIVO.fullmatch(c[cp]) and _tamano_okx(c[cz])):
                    raise ValueError
            except ValueError:
                raise ValueError(f"no se entiende {linea.strip()[:100]!r}, fila {n}") from None
            if c[ci] != inst:
                raise ValueError(f"trae operaciones de {c[ci][:40]!r}, fila {n}")
            i, ts = int(c[ct]), int(c[ch])
            if not ini <= ts < ini + 86_400_000:
                raise ValueError(f"operacion de otro dia ({ts}), fila {n}")
            if n == 1:
                base, menor, mayor, primera = i, i, i, ts
            menor, mayor, primera, ultima = min(menor, i), max(mayor, i), min(primera, ts), max(ultima, ts)
            if mayor - menor > 2**28:                                           # 100 veces un dia: no se reserva memoria para eso
                raise ValueError(f"la operacion {i} no sigue a las demas, fila {n}")
            if i < base:
                visto, base = bytearray(base - i + 2**16) + visto, i - 2**16
            if (k := i - base) >= len(visto):
                visto.extend(bytes(k - len(visto) + 2**20))
            if visto[k]:
                raise ValueError(f"la operacion {i} viene dos veces, fila {n}")
            visto[k] = 1
            fin = sitio + len(linea)
            if e := extremos.get(ts // 60_000):
                e[1] = fin
            else:
                extremos[ts // 60_000] = [sitio, fin]
            sitio = fin
    if not n:
        raise ValueError("no trae ninguna operacion")
    faltas = _saltos_okx(z, columnas, visto, base, mayor, dia) if mayor - menor + 1 != n else []
    return _DiaOkx(z, extremos, ultima, ((menor, menor), (mayor, mayor)), primera, faltas, columnas)


def _saltos_okx(z: zipfile.ZipFile, columnas: list[int], visto: bytearray, base: int, mayor: int, dia: date) -> list[Falta]:
    """Entre que horas falta cada operacion que falta: las de la que la precede y la que la sigue por numero, que se leen otra vez."""
    _, ct, _, _, _, ch = columnas
    saltos, k = list[tuple[int, int]](), visto.find(1)
    while (k := visto.find(0, k, mayor - base)) >= 0:
        if len(saltos) == 10_000:
            raise ValueError("le faltan operaciones en mas de 10.000 sitios")
        j = visto.find(1, k)
        saltos.append((base + k - 1, base + j))
        k = j
    horas = dict.fromkeys((i for x in saltos for i in x), 0)
    with io.TextIOWrapper(z.open(z.namelist()[0]), encoding="ascii", newline="") as texto:
        next(texto)
        for linea in texto:
            c = linea.rstrip("\r\n").split(",")
            if (i := int(c[ct])) in horas:
                horas[i] = int(c[ch])
    return [(min(horas[a], horas[b]), max(horas[a], horas[b]), f"fichero del {dia}: tras la operacion {a} viene la {b}") for a, b in saltos]


class DiasOkx(DiasUsdm):
    """Los ficheros diarios de OKX (URL_OKX_DIA), como los de binance_usdm. La suma que los da por buenos es el content-md5 de la
    respuesta; sin ella no valen. `sumas`: {nombre del fichero: su md5}."""

    def __init__(self, ahora: datetime | None = None) -> None:
        super().__init__()
        self.hoy = (ahora or datetime.now(UTC)) + DIA_OKX
        self.sumas: dict[str, str] = {}
        self.pedido = -PAUSA_OKX_S                        # cuando se le pidio lo ultimo

    def _espera(self, dia: date) -> None:
        """Antes de cada peticion: lo que falte para PAUSA_OKX_S desde la anterior. Un dia que no ha acabado no se pide: no puede estar."""
        if dia >= self.hoy.date():
            raise Pendiente(f"ese dia de OKX acaba a las 16:00 UTC y no ha acabado; {SALE_OKX}")
        time.sleep(max(0.0, self.pedido + PAUSA_OKX_S - time.monotonic()))
        self.pedido = time.monotonic()

    @staticmethod
    def url(inst: str, dia: date) -> str:
        return URL_OKX_DIA.format(c=f"{dia:%Y%m%d}", i=inst, d=dia.isoformat())

    def _baja(self, red: Any, activo: str, inst: str, dia: date) -> Any:
        url = self.url(inst, dia)
        f = self.ficheros[activo, dia] = tempfile.TemporaryFile(dir=CARPETA_BAJADAS)  # noqa: SIM115 -- lo cierra _suelta
        self._espera(dia)
        sumas = red.baja_md5(url, f)
        if sumas is None:
            raise Pendiente(f"sin publicar; {SALE_OKX}")
        if not sumas[1]:
            raise ValueError("el servidor no dice su content-md5: no se puede comprobar")
        if sumas[0] != sumas[1]:
            raise ValueError("su md5 no es el content-md5 que dice el servidor")
        x = _valida_okx(zipfile.ZipFile(f), inst, dia)
        self.sumas[url.rsplit("/", 1)[-1]] = sumas[0]
        return x

    def _primera(self, red: Any, inst: str, dia: date) -> tuple[int, int] | None:
        """La de la primera fila: si el fichero no viniera en orden no seria la menor, no casaria y ese borde quedaria sin probar."""
        self._espera(dia)
        c = (red.primera(self.url(inst, dia)) or "").split(",")
        return (int(c[1]), int(c[1])) if c[0] == inst and c[1].isdecimal() else None

    def _ops(self, red: Any, venue: str, activo: str, ini: int, fin: int, faltas: list[Falta]) -> Iterator[OF.Op]:
        """[ini, fin) de un solo dia de OKX, minuto a minuto. Las filas no tienen por que ir en orden: un minuto sale cuando ya se ha
        pasado la ultima de las suyas."""
        inst, dia = OF.MERCADOS[venue].instrumentos[activo], _dia_de(datetime.fromtimestamp(ini / 1000, UTC), venue)
        x: Any = self._con_bordes(red, inst, inst, dia, ini, fin, _ms(datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - DIA_OKX), faltas)
        minutos = [m for m in range(ini // 60_000, fin // 60_000) if m in x.extremos]
        if minutos:
            sitio = queda = min(x.extremos[m][0] for m in minutos)
            espera: dict[int, list[OF.Op]] = {}
            _, ct, cl, cp, cz, ch = x.columnas
            with x.zip.open(x.zip.namelist()[0]) as crudo:
                while queda and (salta := crudo.read(min(queda, 2**20))):
                    queda -= len(salta)
                filas = io.TextIOWrapper(crudo, encoding="ascii", newline="")
                for m in minutos:
                    while sitio < x.extremos[m][1]:
                        linea = next(filas)
                        sitio += len(linea)
                        c = linea.rstrip("\r\n").split(",")
                        if ini <= int(c[ch]) < fin:
                            espera.setdefault(int(c[ch]) // 60_000, []).extend(_vivo(venue, {
                                "arg": {"channel": "trades", "instId": inst}, "data": [
                                    {"instId": inst, "tradeId": c[ct], "px": c[cp], "sz": _tamano_okx(c[cz]), "side": c[cl].lower(), "ts": c[ch]}]}))
                    yield from sorted(espera.pop(m), key=lambda op: op.ts_ms)
        _mira_el_final(dia, x.ultima, fin, DIA_OKX)

    def origen(self, venue: str, activo: str, m: datetime) -> dict[str, str]:
        nombre = self.url(OF.MERCADOS[venue].instrumentos[activo], _dia_de(m, venue)).rsplit("/", 1)[-1]
        return {nombre: f"md5:{self.sumas[nombre]}"}


# Las de un venue que no esta aqui (OKX), solo de su fichero diario: fuente_de
FUENTES: dict[str, Callable[..., Iterator[OF.Op]]] = {
    "binance_spot": binance, "binance_usdm": binance, "coinbase_spot": coinbase, "bitget_usdt": bitget, "deribit_perp": deribit_historico, "bybit_linear": bybit, "bybit_spot": bybit}
DOC = {
    "binance_spot": URL_BINANCE["binance_spot"], "binance_usdm": URL_BINANCE["binance_usdm"],
    **dict.fromkeys(SIN_CUENTA, URL_OKX_DIA.split("{")[0]), "coinbase_spot": URL_COINBASE.format("<producto>"), "bitget_usdt": URL_BITGET,
    "deribit_perp": URL_DERIBIT, "bybit_linear": "https://public.bybit.com/trading/",
    "bybit_spot": "https://public.bybit.com/spot/"}
DOC_USDM = URL_USDM.split("{")[0]                         # la otra fuente de binance_usdm
DOC_SPOT = URL_BINANCE_SPOT.split("{")[0]                 # la de binance_spot, que solo usa la corrida diaria
# Los venues con dos fuentes: en que clave de recovery_metadata.repone van los tramos de la segunda, y su direccion. deribit_perp ya solo
# se lee de la segunda; de la primera (DOC) quedan minutos repuestos antes de LR8-C, y su fila lo sigue diciendo.
OTRA = {"binance_usdm": ("del_fichero", DOC_USDM), "binance_spot": ("del_fichero", DOC_SPOT), "deribit_perp": ("del_historico", URL_DERIBIT_HIST)}


# ------------------------------------------------------------------------------------------- lo puro: que y como
def minutos_de(g: dict) -> list[datetime]:
    """Los minutos que toca una fila de data_gap: desde el del start_ts (truncado) hasta antes de end_ts."""
    m, out = g["start_ts"].replace(second=0, microsecond=0), []
    while m < g["end_ts"]:
        out.append(m)
        m += timedelta(minutes=1)
    return out


LINEA_LISTA = re.compile(r"(\w+)[\t ](\d{4}-\d\d-\d\dT\d\d:\d\d)Z?", re.ASCII)
CAB_LISTA = "venue\tminuto"
TOPE_LISTA = 20_000


def lee_lista(texto: str) -> tuple[dict[str, list[datetime]], int]:
    """({venue: sus minutos, en orden}, cuantas lineas estaban repetidas). ValueError, con las lineas que no se entienden, si hay alguna o
    si no trae ningun minuto: una lista a medias no se hace."""
    lista: dict[str, set[datetime]] = {}
    mal, n = [], 0
    lineas = texto.splitlines()
    if len(lineas) > TOPE_LISTA:
        raise ValueError(f"{len(lineas)} lineas; como mucho, {TOPE_LISTA}")
    for i, linea in enumerate(lineas, 1):
        if not linea.strip() or i == 1 and linea == CAB_LISTA:
            continue
        try:
            if not (x := LINEA_LISTA.fullmatch(linea)) or x[1] not in OF.VENUES_CELDA:
                raise ValueError
            lista.setdefault(x[1], set()).add(datetime.fromisoformat(x[2]).replace(tzinfo=UTC))
            n += 1
        except ValueError:
            mal.append(f"linea {i}: {linea[:60]!r}")
    if mal:
        raise ValueError(f"{len(mal)} lineas no son «venue<tab>AAAA-MM-DDTHH:MM»: " + "; ".join(mal[:10]))
    if not n:
        raise ValueError("no trae ningun minuto")
    return {v: sorted(ms) for v, ms in sorted(lista.items())}, n - sum(map(len, lista.values()))


class MalaLista(Exception):
    """No se puede leer, no es la de su sha256, no trae ningun minuto o alguna de sus lineas no se entiende."""


def abre_lista(args: argparse.Namespace) -> dict[str, list[datetime]]:
    """La de --lista, y dice lo que trae. MalaLista si no vale. La usa tambien orderflow_bordes.py."""
    try:
        datos = args.lista.read_bytes()
        if (suma := getattr(args, "sha256", None)) and hashlib.sha256(datos).hexdigest() != suma:
            raise ValueError("su sha256 no es el pedido")
        lista, repetidas = lee_lista(datos.decode())
    except (OSError, ValueError) as e:
        raise MalaLista(str(e)) from e
    print(f"lista: {sum(map(len, lista.values()))} minutos de {len(lista)} venues"
          + (f"; {repetidas} lineas repetidas, que cuentan una vez" if repetidas else ""))
    return lista


def elige(gaps: Iterable[dict], cob: dict, desde: datetime, hasta: datetime,
          ahora: datetime) -> dict[tuple[str, str], list[datetime]]:
    """Minutos a reponer por (venue, activo): los de las filas de data_gap del servicio y los parciales definitivos de
    orderflow_cobertura, sin los que ya tienen 60 s y sin los que el servicio aun puede reescribir.
    `cob`: (venue, activo, ts) -> (segundos, definitivo)."""
    limite = ahora - timedelta(seconds=60 + OF.REESCRIBE_S)
    out: dict[tuple[str, str], set[datetime]] = {}
    for g in gaps:
        out.setdefault((g["venue"], g["symbol"]), set()).update(m for m in minutos_de(g) if desde <= m < hasta)
    for (v, a, ts), (seg, definitivo) in cob.items():
        if seg < 60 and definitivo and desde <= ts < hasta:
            out.setdefault((v, a), set()).add(ts)
    res = {}
    for clave, ms in out.items():
        lista = sorted(m for m in ms if m <= limite and cob.get((*clave, m), (0, True))[0] < 60)
        if lista:
            res[clave] = lista
    return res


@dataclass
class Acum:
    celdas: dict[Decimal, list[Any]] = field(default_factory=dict)
    ids: set[str] = field(default_factory=set)
    ops: int = 0
    descartadas: int = 0
    grandes: list[tuple[Any, ...]] = field(default_factory=list)
    ordenes: dict[tuple[int, bool], list[Any]] = field(default_factory=dict)      # (ms, compra) -> [USD, base, trozos]
    de_otra: bool = False                     # de la segunda fuente de su venue (OTRA)
    sin_probar: str = ""                      # por que no se sabe si esta entero: no se escribe, y no sirve de contraste
    por_vela: str = ""                        # por que lo prueba la vela publicada y no los numeros de la fuente
    origen: dict[str, str] = field(default_factory=dict)      # de OKX, el fichero del que sale y su suma
    seguidas: list[OF.Op] = field(default_factory=list)       # sus operaciones, en el orden de la fuente


def _mete(celdas: dict[Decimal, list[Any]], op: OF.Op, paso: Decimal) -> None:
    c = celdas.setdefault(OF.nivel_de(op.precio, paso), [OF.ZERO, OF.ZERO, OF.ZERO, OF.ZERO, 0, 0])
    k = 0 if op.compra else 1
    c[k], c[k + 2], c[k + 4] = c[k] + op.base, c[k + 2] + op.usd, c[k + 4] + 1


def por_minuto(ops: Iterable[OF.Op | Nota], ini: int, fin: int, paso: Decimal, umbral: Decimal,
               venue: str) -> Iterator[tuple[int, Acum]]:
    """[ini, fin) en s de epoch -> (minuto, Acum) de CADA minuto, con los filtros de Almacen.anade (precio, base y usd
    > 0, sin repetir id en el minuto). Una fuente que vuelve a un minuto ya cerrado es un error, no se reordena. Si la
    fuente acaba antes de tiempo (Corto), el minuto abierto no sale: solo lo cierra una operacion de otro posterior."""
    actual, acc = ini, Acum()
    for op in ops:
        m = op.ts_ms // 60_000 * 60
        if m < ini:
            continue
        if m < actual:
            raise RuntimeError(f"{venue}: la fuente vuelve atras ({op.ts_ms} tras el minuto {actual})")
        while m > actual and actual < fin:
            yield actual, acc
            actual, acc = actual + 60, Acum()
        if m >= fin:
            break
        if isinstance(op, Nota):
            acc.sin_probar, acc.por_vela = op.sin_probar, op.por_vela
            continue
        if op.precio <= 0 or op.base <= 0 or op.usd <= 0 or not op.precio.is_finite():
            acc.descartadas += 1
            continue
        if op.id in acc.ids:
            continue
        acc.ids.add(op.id)
        _mete(acc.celdas, op, paso)
        acc.seguidas.append(op)
        acc.ops += 1
        orden = acc.ordenes.setdefault((op.ts_ms, op.compra), [OF.ZERO, OF.ZERO, 0])
        orden[0] += op.usd
        orden[1] += op.base
        orden[2] += 1
        if op.usd >= umbral:
            acc.grandes.append((OF.EPOCH + timedelta(milliseconds=op.ts_ms), venue, op.activo, op.precio, op.base,
                                op.usd, op.compra, op.id, umbral))
    while actual < fin:
        yield actual, acc
        actual, acc = actual + 60, Acum()


def _tramos(minutos: list[datetime]) -> list[tuple[datetime, datetime]]:
    """Minutos ordenados -> tramos seguidos [desde, hasta)."""
    out: list[list[datetime]] = []
    for m in minutos:
        if out and out[-1][1] == m:
            out[-1][1] = m + timedelta(minutes=1)
        else:
            out.append([m, m + timedelta(minutes=1)])
    return [(a, b) for a, b in out]


def _ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def _por_dias(minutos: list[datetime], venue: str = "") -> list[list[datetime]]:
    dias: dict[date, list[datetime]] = {}
    for m in minutos:
        dias.setdefault(_dia_de(m, venue), []).append(m)
    return list(dias.values())


def fuente_de(venue: str, desde: datetime, ahora: datetime, dias: DiasUsdm) -> Callable[..., Iterator[OF.Op]]:
    """La fuente que hoy (`ahora`) tiene lo de un venue desde el instante `desde`: la de siempre (FUENTES) o su fichero diario, que da
    `dias`, si binance_usdm ya no lo guarda en su API y siempre en OKX (con un DiasOkx). La unica cuenta de esto: la usan _grupos y quien compare lo guardado con el
    historico sin reponer nada."""
    if venue in SIN_CUENTA or venue == "binance_usdm" and desde < ahora - API_USDM:
        return dias.ops
    return FUENTES[venue]


CON_FICHERO = ("binance_spot", "binance_usdm", *URL_BYBIT, *SIN_CUENTA)          # los venues que publican un fichero de cada dia


def dias_de(venue: str, ahora: datetime) -> DiasUsdm:
    """Los ficheros diarios de un venue, para una corrida. Los de Bybit los baja su lector."""
    return DiasOkx(ahora) if venue in SIN_CUENTA else DiasSpot() if venue == "binance_spot" else DiasUsdm()


def del_fichero(venue: str, dias: DiasUsdm) -> Callable[..., Iterator[OF.Op]]:
    """El lector del fichero diario de un venue de CON_FICHERO, tenga la edad que tenga lo pedido."""
    return FUENTES[venue] if venue in URL_BYBIT else dias.ops


def aun_no(venue: str, m: datetime, ahora: datetime) -> str | None:
    """Por que el minuto `m` no se le pide todavia a la fuente de su venue, o None. Un minuto que acabo hace HIST_ESPERA justos, si."""
    if venue == "deribit_perp" and m + MINUTO > ahora - HIST_ESPERA:
        return (f"acabo hace menos de {HIST_ESPERA // MINUTO} minutos, y el servidor historico de deribit puede ir con retraso: "
                "no se le pide todavia")
    return None


@dataclass
class Grupo:
    """Lo que vale o no vale junto: los minutos de un dia, si salen de un fichero diario; si la fuente pagina, todos."""
    minutos: list[datetime]
    fichero: bool = False
    lee: Callable[..., Iterator[OF.Op]] | None = None     # si es la segunda fuente de su venue (OTRA)


async def _grupos(db: Any, venue: str, activo: str, minutos: list[datetime], n: int, ahora: datetime,
                  dias: DiasUsdm, ficheros: bool = False) -> list[Grupo]:
    """En binance_usdm, cada hueco sale de la API si lo da entero, con los N minutos de su contraste, y si no del fichero de cada uno de
    sus dias. Lo decide la hora de lo que se pide: que la API falle no lo cambia. Lo que necesita un hueco nunca es anterior a lo que
    necesita el de antes, asi que los del fichero van siempre delante. deribit_perp, entero de su servidor historico. En OKX, cada dia suyo,
    de su fichero. Con `ficheros`, los de CON_FICHERO, siempre de el."""
    if venue in SIN_CUENTA:
        return [Grupo(ms, True, fuente_de(venue, ms[0], ahora, dias)) for ms in _por_dias(minutos, venue)]
    if venue in URL_BYBIT:
        return [Grupo(ms, True) for ms in _por_dias(minutos, venue)]
    if ficheros:
        return [Grupo(ms, True, dias.ops) for ms in _por_dias(minutos, venue)]
    if venue == "deribit_perp":
        return [Grupo(minutos, lee=fuente_de(venue, minutos[0], ahora, dias))]
    if venue != "binance_usdm":
        return [Grupo(minutos)]
    api: list[datetime] = []
    otra: list[datetime] = []
    for a, b in _tramos(minutos):
        necesita = min([a, *(f["ts"] for f in await db.fetch(PREVIOS_SQL, venue, activo, a, n))])
        (api if fuente_de(venue, necesita, ahora, dias) is FUENTES[venue] else otra).extend(m for m in minutos if a <= m < b)
    return [Grupo(ms, True, dias.ops) for ms in _por_dias(otra, venue)] + ([Grupo(api)] if api else [])


def reconstruye(red: Any, venue: str, activo: str, minutos: list[datetime], paso: Decimal, umbral: Decimal,
                lee: Callable[..., Iterator[OF.Op]] | None = None) -> Iterator[tuple[datetime, Acum]]:
    """Los minutos pedidos y, si salen de ficheros diarios, tambien los de en medio: cada fichero se lee UNA vez por dia, no una
    por tramo (quien llama se queda con los suyos)."""
    por_dia = venue in URL_BYBIT or venue != "deribit_perp" and lee is not None
    ficheros: Any = getattr(lee, "__self__", None)
    for a, b in [(g[0], g[-1] + MINUTO) for g in _por_dias(minutos, venue)] if por_dia else _tramos(minutos):
        ops = (lee or FUENTES[venue])(red, venue, activo, _ms(a), _ms(b))
        for m, acc in por_minuto(ops, int(a.timestamp()), int(b.timestamp()), paso, umbral, venue):
            acc.de_otra = lee is not None and venue in OTRA
            if isinstance(ficheros, DiasOkx):
                acc.origen = ficheros.origen(venue, activo, a)
            yield datetime.fromtimestamp(m, UTC), acc


def _cuadra(acc: Acum, filas: list) -> str | None:
    base = {Decimal(f["nivel"]): [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"], f["compras"],
                                  f["ventas"]] for f in filas}
    if base == acc.celdas:
        return None
    if base.keys() == acc.celdas.keys() and all(base[n][:4] == acc.celdas[n][:4] for n in base):
        vivo, fuente = (sum(c[4] + c[5] for c in x.values()) for x in (base, acc.celdas))
        return f"volumen exacto en los {len(base)} niveles, operaciones NO: vivo {vivo} fuente {fuente}"
    for n in sorted(set(base) | set(acc.celdas)):
        if base.get(n) != acc.celdas.get(n):
            return f"nivel {n}: vivo {base.get(n)} fuente {acc.celdas.get(n)} ({len(base)} vs {len(acc.celdas)} niveles)"
    return "?"


def _cuadra_volumen(acc: Acum, filas: list) -> bool:
    """Los mismos niveles, cada uno con la misma compra y la misma venta (base y USD), exactas. La cuenta de operaciones no se mira."""
    return {Decimal(f["nivel"]): [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"]] for f in filas} == \
        {n: x[:4] for n, x in acc.celdas.items()}


# CIN1-R · EL MINUTO SIN CELDAS. Las celdas duran 30 dias; orderflow_minuto, 400: de un minuto podado queda su total por lado, y se compara ese.
SEIS = ("compra_base", "venta_base", "compra_usd", "venta_usd", "compras", "ventas")
# Lo que se admite de diferencia en el total de un venue de SIN_CUENTA, en base y en USD (en base, lo de K136). En los demas, nada.
REDONDEO = (Decimal("1e-8"), Decimal("1e-8"), Decimal("0.01"), Decimal("0.01"))


@dataclass(frozen=True)
class Guardado:
    """Lo guardado de un minuto: sus celdas o, si ya no las tiene, su total: los seis valores de una celda, de orderflow_minuto."""
    filas: list
    total: list[Any] | None = None

    def suma(self) -> list[Any]:
        return _suma([f[k] for k in SEIS] for f in self.filas) if self.total is None else self.total

    def operaciones(self) -> int:
        return self.suma()[4] + self.suma()[5]


# CAP-6: las horas que dicen sumadas (orderflow_orden_hecha) y a las que les faltan las ordenes de los minutos que puso esta herramienta. Un
# minuto repuesto las tiene sin poner si una de sus grandes no esta en ninguna orden (toda grande de un venue es parte de la de su
# milisegundo y lado, y pasa del suelo de las ordenes) o si no tiene ni una. Eso ultimo tambien pasa en un minuto flojo: sin una grande que
# lo pruebe, la hora solo sale si lo que esos minutos negociaron es SUELOS_MIN veces el suelo o mas (lo normal es que 28 de cada 100
# esten en ordenes). $1 quien repuso, $2-$4 venue, activo y suelo, $5 SUELOS_MIN.
SUELOS_MIN = 100
MITAD = Decimal("0.5")                   # del volumen de su hora: desde aqui la hora se da por perdida; con menos, se dice y se queda
HORAS_SIN_ORDENES_SQL = f"""
WITH r AS (
    SELECT DISTINCT g.exchange AS venue, g.symbol, m.ts
      FROM data_gap g, generate_series(date_bin(interval '1 minute', g.start_ts, {OF.HORA_ORIGEN}), g.end_ts - interval '1 microsecond',
                                       interval '1 minute') AS m(ts)
     WHERE g.feed = 'orderflow' AND g.status = 'recovered' AND g.recovered_by = $1),
f AS (
    SELECT r.venue, r.symbol, r.ts, date_bin(interval '1 hour', r.ts, {OF.HORA_ORIGEN}) AS hora, h.hecha, h.filas, h.falta, u.suelo, x.sin,
           t.compra_usd + t.venta_usd AS usd
      FROM r JOIN unnest($2::text[], $3::text[], $4::numeric[]) AS u(venue, symbol, suelo) ON u.venue = r.venue AND u.symbol = r.symbol
      JOIN orderflow_minuto t ON t.symbol = r.symbol AND t.ts = r.ts AND t.venue = r.venue
      JOIN orderflow_orden_hecha h ON h.symbol = r.symbol AND h.ts = date_bin(interval '1 hour', r.ts, {OF.HORA_ORIGEN}) AND NOT h.perdida,
           LATERAL (SELECT count(*) AS sin FROM orderflow_grande g
                     WHERE g.symbol = r.symbol AND g.venue = r.venue AND g.ts >= r.ts AND g.ts < r.ts + interval '1 minute' AND g.usd >= u.suelo
                       AND NOT EXISTS (SELECT 1 FROM orderflow_orden o
                                        WHERE o.symbol = g.symbol AND o.ts = date_bin(interval '1 millisecond', g.ts, {OF.HORA_ORIGEN})
                                          AND o.venue = g.venue AND o.compra = g.compra AND o.usd >= g.usd * 0.999)) x
     WHERE x.sin > 0 OR NOT EXISTS (SELECT 1 FROM orderflow_orden o
                                     WHERE o.symbol = r.symbol AND o.venue = r.venue AND o.ts >= r.ts AND o.ts < r.ts + interval '1 minute'))
SELECT f.symbol, f.hora AS ts, f.hecha, f.filas, f.falta, count(*) AS minutos, sum(f.sin)::int AS grandes, sum(f.usd) AS usd,
       array_agg(DISTINCT f.venue ORDER BY f.venue) AS venues,
       (SELECT sum(t.compra_usd + t.venta_usd) FROM orderflow_minuto t
         WHERE t.symbol = f.symbol AND t.ts >= f.hora AND t.ts < f.hora + interval '1 hour') AS total,
       (SELECT count(*) FROM orderflow_orden o WHERE o.symbol = f.symbol AND o.ts >= f.hora AND o.ts < f.hora + interval '1 hour') AS ordenes
  FROM f GROUP BY f.symbol, f.hora, f.hecha, f.filas, f.falta
HAVING sum(f.sin) > 0 OR sum(f.usd / f.suelo) >= $5
 ORDER BY f.hora, f.symbol"""


# CAB-2 (CAP6-N11): las que ya dicen que parte les falta y ya no salen arriba, porque despues se les pusieron las ordenes: dejan de decirla.
MEDIDAS_SQL = "SELECT symbol, ts, hecha, filas, falta FROM orderflow_orden_hecha WHERE falta IS NOT NULL AND NOT perdida ORDER BY ts, symbol"


def parte_que_falta(usd: Decimal, total: Decimal) -> Decimal:
    """De 0 a 1, con cuatro decimales; nunca 0, que seria decir que no falta nada."""
    return max(Decimal("0.0001"), min(Decimal(1), (usd / total).quantize(Decimal("0.0001"))))


def _suma(celdas: Iterable[Any]) -> list[Any]:
    out = [OF.ZERO] * 4 + [0, 0]
    for c in celdas:
        out = [a + b for a, b in zip(out, c, strict=True)]
    return out


async def guardado_de(db: Any, venue: str, activo: str, m: datetime) -> Guardado:
    """Decide UNA vez, con una sola lectura, si el minuto se juzga por sus celdas o por su total. Por su total: su hora esta sumada y no le queda
    ninguna celda, o las que quedan no suman su total (una poda a medias). Sin fila tampoco en orderflow_minuto y antes de la primera celda de
    su venue, no se guardo nada de el: su total es 0. De una hora sin sumar no se sabe el total."""
    r = await db.fetch(GUARDADO_SQL, activo, m, venue)
    filas, x = [f for f in r if f["nivel"] is not None], r[0]
    if not x["sumada"]:
        return Guardado(filas)
    if x["t0"] is None:
        return Guardado(filas, _suma([]) if x["antes"] else None)
    total = [x[f"t{i}"] for i in range(6)]
    return g if filas and (g := Guardado(filas)).suma() == total else Guardado([], total)


def compara_total(acc: Acum, total: list[Any], venue: str) -> tuple[bool, bool, str]:
    """(a la fuente le sobra algo en algun lado, a lo guardado le sobra algo en algun lado, las dos cifras). En SIN_CUENTA solo el volumen."""
    fuente, k = _suma(acc.celdas.values()), 4 if venue in SIN_CUENTA else 6
    margen = REDONDEO if venue in SIN_CUENTA else [0] * 6
    dif = [f - h for f, h in zip(fuente[:k], total[:k], strict=True)]

    def n(x: Decimal) -> str:
        return f"{x.normalize():f}"

    texto = (f"compra {n(total[0])} de {n(fuente[0])}, venta {n(total[1])} de {n(fuente[1])}"
             + (f"; compras {total[4]} de {fuente[4]}, ventas {total[5]} de {fuente[5]}" if k == 6 else ""))
    return any(d > x for d, x in zip(dif, margen, strict=True)), any(-d > x for d, x in zip(dif, margen, strict=True)), texto


def _difiere(acc: Acum, g: Guardado, venue: str) -> str | None:
    """En que no es lo mismo lo guardado y la fuente, celda a celda o, sin celdas, por su total. None: es lo mismo."""
    if g.total is not None:
        mas, menos, texto = compara_total(acc, g.total, venue)
        return f"por su total, ya sin celdas: {texto}" if mas or menos else None
    return None if venue in SIN_CUENTA and _cuadra_volumen(acc, g.filas) else _cuadra(acc, g.filas)


def _sobra(acc: Acum, g: Guardado, venue: str) -> str | None:
    """Lo guardado que la fuente no trae (_contiene) o, sin celdas, el lado en que lo guardado es mas."""
    if g.total is None:
        return _contiene(acc, g.filas, venue)
    _, menos, texto = compara_total(acc, g.total, venue)
    return f"por su total, ya sin celdas: {texto}" if menos else None


def trozos_que_faltan(acc: Acum, total: list[Any], venue: str) -> list[tuple[int, int]]:
    """Los trozos seguidos [i, j) de las operaciones de la fuente que suman EXACTAMENTE lo que le falta al total: lo que se deja un corte.
    Ninguno: lo que falta no va seguido, o no se sabe."""
    k = 4 if venue in SIN_CUENTA else 6
    falta = [f - h for f, h in zip(_suma(acc.celdas.values()), total, strict=True)][:k]
    suma, out = [OF.ZERO] * 4 + [0, 0], list[tuple[int, int]]()
    visto = {tuple(falta): 0}
    for j, op in enumerate(acc.seguidas, 1):
        x = 0 if op.compra else 1
        suma[x], suma[x + 2], suma[x + 4] = suma[x] + op.base, suma[x + 2] + op.usd, suma[x + 4] + 1
        if (i := visto.get(tuple(suma[:k]))) is not None:
            out.append((i, j))
        visto[tuple(a + b for a, b in zip(suma[:k], falta, strict=True))] = j
    return out


def _resta(a: dict[Decimal, list], b: dict[Decimal, list]) -> dict[Decimal, list]:
    nada = _suma([])
    dif = {n: [x - y for x, y in zip(a.get(n, nada), b.get(n, nada), strict=True)] for n in a.keys() | b.keys()}
    return {n: c for n, c in dif.items() if any(c)}


def celdas_que_faltan(acc: Acum, g: Guardado, venue: str, paso: Decimal) -> dict[Decimal, list] | None:
    """nivel -> lo que la fuente tiene de mas. Sin celdas se sabe si es un trozo seguido, o si no habia nada; si no, None."""
    if g.total is None:
        return _resta(acc.celdas, {Decimal(f["nivel"]): [f[k] for k in SEIS] for f in g.filas})
    if not any(g.total):
        return acc.celdas
    salen: list[dict[Decimal, list]] = []
    for i, j in trozos_que_faltan(acc, g.total, venue):
        celdas: dict[Decimal, list] = {}
        for op in acc.seguidas[i:j]:
            _mete(celdas, op, paso)
        if celdas not in salen:
            salen.append(celdas)
    return salen[0] if len(salen) == 1 else None


async def _faltaban(db: Any, red: Any, venue: str, activo: str, m: datetime, acc: Acum, paso: Decimal,
                    lee: Callable[..., Iterator[OF.Op]] | None) -> dict[Decimal, list] | None:
    """Lo que hay que sumar a la hora de su venue (orderflow_celda_hora) para que tenga el minuto entero; {} si esa hora no esta sumada. Si no
    sale del minuto solo, sale de su hora: lo que tiene, menos los otros 59 minutos de la fuente, es lo que habia de este, y vale si los
    otros 59 son los guardados. None: no se sabe en que niveles estaba lo que se oyo."""
    if not await db.fetch(MARCA_HORA_SQL, activo, m, venue):
        return {}
    g = await guardado_de(db, venue, activo, m)
    faltan = celdas_que_faltan(acc, g, venue, paso)
    if faltan is not None or g.total is None or venue in SIN_CUENTA:              # la hora de OKX lleva la cuenta del vivo: no se puede restar
        return faltan
    suyos = [m.replace(minute=0) + i * MINUTO for i in range(60)]
    queda = {Decimal(f["nivel"]): [f[k] for k in SEIS] for f in await db.fetch(CELDAS_HORA_SQL, activo, m, venue)}
    vistos = 0
    try:
        for x, otro in reconstruye(red, venue, activo, suyos, paso, Decimal("Infinity"), lee):
            vistos += 1
            if x != m:
                if otro.sin_probar or _difiere(otro, await guardado_de(db, venue, activo, x), venue):
                    return None
                queda = _resta(queda, otro.celdas)
    except (Pendiente, Invalido, RuntimeError):
        return None
    dentro = all(0 <= x <= y for n, c in queda.items() for x, y in zip(c, acc.celdas.get(n, _suma([])), strict=True))
    return _resta(acc.celdas, queda) if vistos == 60 and dentro and _suma(queda.values()) == g.total else None


def _cuenta_aparte(acc: Acum, g: Guardado, guardadas: list) -> tuple[list[int], str]:
    """Lo que depende de como se agrupen las ejecuciones: ([operaciones en vivo, en la fuente, grandes en vivo, en la fuente], y como
    se dice, con la mayor de cada lado). Las grandes en vivo son las guardadas: de la mayor, solo si paso de su umbral."""
    vivas, fuente = [f["usd"] for f in guardadas], [g[5] for g in acc.grandes]
    cuenta = [g.operaciones(), acc.ops, len(vivas), len(fuente)]

    def mayor(usd: list[Decimal]) -> str:
        return f" (la mayor, {max(usd):.0f} USD)" if usd else ""

    return cuenta, (f"operaciones: vivo {cuenta[0]}, fuente {cuenta[1]}; grandes: vivo {cuenta[2]}{mayor(vivas)}, "
                    f"fuente {cuenta[3]}{mayor(fuente)}")


# ----------------------------------------------------------------------------------- la copia de lo que se borra
Clave = tuple[str, datetime]                 # (activo, minuto)


async def _huellas(db: Any, venue: str, claves: Iterable[Clave], podadas: Iterable[Clave] = ()) -> dict[Clave, str]:
    """`podadas`: las que se reponen en una hora podada; en su huella entra ademas su total de orderflow_minuto."""
    activos, ts = [c[0] for c in claves], [c[1] for c in claves]
    out = {(f["symbol"], f["ts"]): f["huella"] for f in await db.fetch(HUELLA_SQL, venue, activos, ts)}
    if suyas := [c for c in out if c in podadas]:
        for f in await db.fetch(HUELLA_TOTAL_SQL, venue, [c[0] for c in suyas], [c[1] for c in suyas]):
            out[f["symbol"], f["ts"]] += f" {f['huella']}"
    return out


def _sin_su_fila(huella: str) -> str:
    """La huella de un minuto de una hora podada cuando la poda, que pasa cada hora, se lleva su fila de 60 s: lo demas sigue igual."""
    return " ".join(["sin", *huella.split(" ")[-2:]])


def _su_hora(c: Clave) -> Clave:
    return c[0], c[1].replace(minute=0)


@dataclass
class Copia:
    """La copia de un dia de un venue, ya en disco: lo que hace falta para saber si un minuto sigue como en ella."""
    ruta: Path
    huellas: dict[Clave, str]
    huecos: set[int]
    cadena: str                              # el eslabon de la ultima linea de .escrito; al empezar, el sha256 de la copia
    lineas: int = 0
    podadas: frozenset[Clave] = frozenset()  # los minutos cuya hora estaba podada al hacerla

    def apunta(self, activo: str, m: datetime, huella: str, grandes: list[str], ordenes: bool = False, hora: str = "") -> None:
        """Lo que deja un minuto, en disco ANTES de confirmarlo: si la corrida muere en medio, --deshace encuentra el
        minuto como dice aqui o como estaba en la copia. `ordenes`: tambien se pusieron las suyas. `hora`: en una hora podada, como la deja."""
        self._linea(activo=activo, ts=m.isoformat(), huella=huella, grandes=grandes, **({"ordenes": True} if ordenes else {}),
                    **({"hora": hora} if hora else {}))

    def cierra(self) -> None:
        """La ultima linea: la corrida acabo este venue y no falta ninguna."""
        self._linea(cierre=True)

    def _linea(self, **x: Any) -> None:
        cuerpo = json.dumps({"n": self.lineas + 1, **x}).encode()
        eslabon = _eslabon(self.cadena, cuerpo)
        with _escrito(self.ruta).open("ab") as f:
            f.write(cuerpo + f" {eslabon}\n".encode())
            f.flush()
            os.fsync(f.fileno())
        self.lineas, self.cadena = self.lineas + 1, eslabon


def _eslabon(anterior: str, cuerpo: bytes) -> str:
    return hashlib.sha256(anterior.encode() + cuerpo).hexdigest()


def _escrito(ruta: Path) -> Path:
    return ruta.with_name(ruta.name.removesuffix(".jsonl.gz") + ".escrito")


def _deshecho(ruta: Path) -> Path:
    return ruta.with_name(ruta.name.removesuffix(".jsonl.gz") + ".deshecho")


def _sha256(ruta: Path) -> Path:
    return ruta.with_name(ruta.name + ".sha256")


def _a_disco(ruta: Path, datos: bytes) -> None:
    """Entero o nada: al lado, a disco, y se renombra."""
    tmp = ruta.with_name(f".{ruta.name}.tmp")
    try:
        with tmp.open("wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
    finally:
        tmp.unlink(missing_ok=True)
    carpeta = os.open(ruta.parent, os.O_RDONLY)
    try:
        os.fsync(carpeta)
    finally:
        os.close(carpeta)


def _cabe(carpeta: Path, bytes_: int = 0, que: str = "la copia") -> None:
    if not (carpeta.is_dir() and os.access(carpeta, os.W_OK | os.X_OK)):
        raise SinCopia(f"no hay donde guardar {que}: {carpeta} no existe o no se puede escribir en ella")
    libre = shutil.disk_usage(carpeta).free
    if libre - bytes_ < RESERVA:
        raise SinCopia(f"sin sitio para {que} en {carpeta}: {libre} bytes libres, hacen falta {bytes_ + RESERVA}")


async def _copia_dia(db: Any, ruta: Path, venue: str, dia: date, minutos: dict[str, list[datetime]], baja: bool = False,
                     solo_grandes: bool = False) -> Copia:
    """Todo lo que la reposicion puede cambiar o borrar de esos minutos, en un fichero. Se lee de una sola foto de la base
    y por horas; el fichero se monta en memoria (comprimido) y no se empieza a escribir si no cabe. `baja`: de una corrida que baja
    minutos (orderflow_bordes.py); lleva ademas el hueco que acaba donde empieza el primero, que es el que se alarga."""
    claves = [(a, m) for a, ms in sorted(minutos.items()) for m in ms]
    huellas: dict[Clave, str] = {}
    huecos: set[int] = set()
    podadas: frozenset[Clave] = frozenset()
    cuerpo = io.BytesIO()
    with gzip.GzipFile(fileobj=cuerpo, mode="wb", mtime=0) as gz:
        def pon(**x: Any) -> None:
            gz.write((json.dumps(x) + "\n").encode())

        pon(que="copia", v=COPIA_V, venue=venue, dia=dia.isoformat(), minutos=len(claves), **({"baja": True} if baja else {}),
            **({"solo_grandes": True} if solo_grandes else {}))
        async with db.transaction(isolation="repeatable_read"):
            if not (baja or solo_grandes):                       # esas dos no tocan ni el total ni la hora
                horas = {h for h in sorted({_su_hora(c) for c in claves}) if await OP.hora_podada(db, *h)}
                podadas = frozenset(c for c in claves if _su_hora(c) in horas)
            for i in range(0, len(claves), 60):
                trozo = claves[i:i + 60]
                huellas |= await _huellas(db, venue, trozo, podadas)
                suyas, mas = [c for c in trozo if c in podadas], dict[Clave, dict]()
                for f in await db.fetch(COPIA_PODADO_SQL, venue, [c[0] for c in suyas], [c[1] for c in suyas]) if suyas else ():
                    mas[f["symbol"], f["ts"]] = {"podado": {k: f[k] for k in ("total", "celdas_hora", "marca_hora", "marca_minuto")}}
                for f in await db.fetch(COPIA_SQL, venue, [c[0] for c in trozo], [c[1] for c in trozo]):
                    c = (f["symbol"], f["ts"])
                    pon(que="minuto", activo=f["symbol"], ts=f["ts"].isoformat(), huella=huellas[c],
                        cobertura=f["cobertura"], celdas=f["celdas"], ordenes=f["ordenes"], **mas.get(c, {}))
            for activo, ms in sorted(minutos.items()):
                for f in await db.fetch(COPIA_GAPS_SQL, venue, activo, ms[0] - MINUTO * baja, ms[-1] + MINUTO, list(COBERTURA), FUENTE):
                    huecos.add(f["id"])
                    pon(que="hueco", id=f["id"], fila=f["fila"])
    datos = cuerpo.getvalue()
    _cabe(ruta.parent, len(datos))
    _a_disco(ruta, datos)
    _a_disco(_escrito(ruta), b"")
    suma = hashlib.sha256(datos).hexdigest()
    _a_disco(_sha256(ruta), f"{suma}  {ruta.name}\n".encode())      # lo ultimo: la da por buena
    return Copia(ruta, huellas, huecos, suma, podadas=podadas)


async def _copia(db: Any, carpeta: Path, corrida: str, venue: str, elegidos: dict[str, list[datetime]],
                 log: Callable[[str], None], baja: bool = False, solo_grandes: bool = False) -> dict[date, Copia]:
    """Las copias de TODOS los dias que se van a tocar de un venue, antes de tocar el primero. Si una no se puede guardar no
    queda ninguna y no se escribe nada de ese venue."""
    dias: dict[date, dict[str, list[datetime]]] = {}
    for activo, ms in elegidos.items():
        for m in ms:
            dias.setdefault(m.date(), {}).setdefault(activo, []).append(m)
    copias: dict[date, Copia] = {}
    for dia, minutos in sorted(dias.items()):
        ruta = carpeta / f"repone-{corrida}-{venue}-{dia.isoformat()}.jsonl.gz"
        try:
            copias[dia] = await _copia_dia(db, ruta, venue, dia, minutos, baja, solo_grandes)
        except (OSError, SinCopia) as e:
            for r in (ruta, *(c.ruta for c in copias.values())):
                for x in (_sha256(r), _escrito(r), r):
                    x.unlink(missing_ok=True)
            raise SinCopia(f"{venue}: no se puede guardar la copia de {dia.isoformat()} ({e}); no se toca nada de ese "
                           "venue") from e
    for c in copias.values():
        log(f"{venue}: copia de {len(c.huellas)} minutos en {c.ruta}")
    return copias


def _lee_copia(ruta: Path) -> tuple[dict, dict[Clave, dict], dict[int, dict], str]:
    """(cabecera, minutos, huecos, sha256) de una copia entera, o NoDeshace."""
    try:
        esperada = _sha256(ruta).read_text(encoding="ascii").split()[0]
        datos = ruta.read_bytes()
    except (OSError, UnicodeError, IndexError) as e:
        raise NoDeshace(f"no se puede leer la copia {ruta.name} o su .sha256 ({type(e).__name__}). Sin .sha256 la copia no "
                        "llego a terminarse, y sin copia no se escribe") from e
    if hashlib.sha256(datos).hexdigest() != esperada:
        raise NoDeshace(f"la copia {ruta.name} no esta entera: su sha256 no es el de {_sha256(ruta).name}")
    cabecera, *lineas = [json.loads(x) for x in gzip.decompress(datos).splitlines()]
    if cabecera.get("v") != COPIA_V:
        raise NoDeshace(f"la copia {ruta.name} es de otra version ({cabecera.get('v')})")
    return (cabecera, {(x["activo"], datetime.fromisoformat(x["ts"])): x for x in lineas if x["que"] == "minuto"},
            {x["id"]: json.loads(x["fila"]) for x in lineas if x["que"] == "hueco"}, esperada)


def _lee_escrito(ruta: Path, cadena: str) -> tuple[dict[Clave, dict], int, bool]:
    """(lo que la corrida apunto de cada minuto, cuantas lineas enteras, si esta la de cierre). `cadena`: el sha256 de su
    copia. El numero de cada linea va dentro de lo que cubre su eslabon. Lo que queda tras el ultimo salto de linea es una
    linea a medias, de una corrida que murio al escribirla: ese minuto no llego a confirmarse. Pero si lleva un eslabon
    entero y algo detras no es eso, es un salto de linea cambiado. Cualquier linea que no encadena: NoDeshace."""
    nombre = _escrito(ruta).name
    try:
        *lineas, cola = _escrito(ruta).read_bytes().split(b"\n")
    except OSError as e:
        raise NoDeshace(f"no se puede leer {nombre}, lo que la corrida escribio ({type(e).__name__})") from e
    x: dict[str, Any] = {}
    escritos: dict[Clave, dict] = {}
    for n, linea in enumerate([*lineas, *([cola] if cola else [])], 1):
        cuerpo, _, eslabon = linea.rpartition(b" ")
        if eslabon != (siguiente := _eslabon(cadena, cuerpo)).encode() or "cierre" in x:
            if n > len(lineas) and "cierre" not in x and not re.search(rb"\} [0-9a-f]{64}.", linea, re.S):
                return escritos, x.get("n", 0), False
            raise NoDeshace(f"la linea {n} de {nombre} no es la que la corrida apunto: no encadena con la anterior")
        cadena, x = siguiente, json.loads(cuerpo)
        if "cierre" not in x:
            escritos[x["activo"], datetime.fromisoformat(x["ts"])] = x
    return escritos, x.get("n", 0), "cierre" in x


async def _devuelve_huecos(db: Any, venue: str, hechos: list[Clave], huecos: dict[int, dict]) -> int:
    """Las filas de data_gap que cubren algun minuto deshecho, como en la copia: abiertas. Si lo cubierto vuelve a ser lo de la
    copia, byte a byte. Si otro dia u otra corrida cubrio parte de la fila, lo repuesto se cuenta otra vez (_cuenta) y la fila se
    parte por ello. Da igual que la copia sea de antes de partir."""
    await DG.quita_sueltos(db, venue, hechos, FUENTE, list(huecos))
    n = 0
    de: dict[int, list[dict]] = {}
    for f in huecos.values():
        if f["detection_source"] != FUENTE:              # esas las dejo otra corrida, ya cerradas: esta no las toco
            de.setdefault(_de_quien(f), []).append(f)
    deshechos = set(hechos)
    for gid, suyas in sorted(de.items(), key=lambda x: (x[1][0]["evidence_type"], min(f["start_ts"] for f in x[1]))):
        filas = await db.fetch(GAP_POR_ID_SQL, gid, venue)
        if gid not in {f["id"] for f in filas}:
            raise NoDeshace(f"el hueco {gid} de la copia ya no esta")
        fila = _enteras(filas)[0]
        if not {(fila["symbol"], m) for m in minutos_de(fila)} & deshechos:
            continue
        antes, copiada = huecos[gid], _enteras([_de_copia(f) for f in suyas])[0]
        habia, puesto = (x["recovery_metadata"].get("repone") or {} for x in (copiada, {**fila, "recovery_metadata":
                                                                                         _json(fila["recovery_metadata"])}))
        rechazos = {**habia.get("rechazos", {}), **puesto.get("rechazos", {})}
        de_otra = {OTRA[venue][0]: puesto.get(OTRA[venue][0], [])} if venue in OTRA else {}
        de_otra |= {x: puesto[x] for x in ("cuenta_ajena", "ficheros") if x in puesto}
        entera = {**fila, "recovery_metadata": {"repone": {**habia, "rechazos": rechazos, **de_otra}},
                  "dichos": {m for m in _dichos(fila) if (fila["symbol"], m) not in deshechos}}      # estos ya no estan repuestos
        k, _ = await _cuenta(db, entera)
        n += 1
        if copiada["trozos"] and copiada["end_ts"] == fila["end_ts"] and rechazos == habia.get("rechazos", {}) and \
                set(await _cubiertos(db, entera)) == {m for f in copiada["trozos"] if f["status"] == "recovered" for m in minutos_de(f)}:
            await _como_en_la_copia(db, gid, fila, suyas)
            continue
        if not k["repuestos"]:
            k.pop("ultimo", None)
        hay = {c: x for c, x in _json(next(f for f in filas if f["id"] == gid)["recovery_metadata"]).items()
               if c not in ("repone", "partido")}
        if k["repuestos"] or "rechazos" in k:
            hay["repone"] = k
        if fila["trozos"]:
            await DG.quita_trozos(db, gid, [f["id"] for f in fila["trozos"]])
            await DG.junta(db, gid, fila["start_ts"], fila["end_ts"], fila["resolution_reason"])
        if copiada["trozos"]:                             # la original pudo quedarse en la copia con un trozo repuesto
            antes = {**antes, "status": "unrecoverable", "recovered_at": None, "recovered_by": None,
                     "resolution_reason": copiada["resolution_reason"]}
        await DG.reabre_repuesto(db, json.dumps(antes), json.dumps(hay))
        if 0 < k["repuestos"] < k["minutos"] and (copiada["trozos"] or k["repuestos"] != habia.get("repuestos", 0)):
            await _anota(db, {**entera, "trozos": [], "resolution_reason": antes["resolution_reason"]}, k, False, 0)
    return n


def _de_copia(f: dict) -> dict:
    return {**f, "venue": f["exchange"], **{c: datetime.fromisoformat(f[c]) for c in ("start_ts", "end_ts")}}


async def _como_en_la_copia(db: Any, gid: int, fila: dict, suyas: list[dict]) -> None:
    """La fila `gid` y sus trozos, si los tenia, byte a byte como en la copia y con sus ids. `fila`: como esta ahora (_enteras)."""
    await DG.quita_trozos(db, gid, [f["id"] for f in fila["trozos"]])
    for f in sorted(suyas, key=lambda f: f["id"] != gid):
        await (DG.devuelve if f["id"] == gid else DG.devuelve_trozo)(db, json.dumps(f))


async def _devuelve_rebaja(db: Any, venue: str, hechos: list[Clave], huecos: dict[int, dict]) -> int:
    """Los huecos que declaro una corrida que baja minutos: fuera los que abrio, y los que alargo acaban donde acababan. Si uno ya cubre
    algo que esa corrida no bajo, no se deshace nada."""
    suyos, fuera, finales = set(hechos), list[int](), list[tuple[int, datetime]]()
    for f in await db.fetch(GAPS_REBAJA_SQL, venue, [c[0] for c in hechos], [c[1] for c in hechos]):
        antes = datetime.fromisoformat(huecos[f["id"]]["end_ts"]) if f["id"] in huecos else f["start_ts"]
        if f["partido"] and (f["id"] not in huecos or datetime.fromisoformat(huecos[f["id"]]["start_ts"]) != f["start_ts"]):
            raise NoDeshace(f"{venue}: una reposicion posterior partio el hueco {f['id']}; hay que deshacer antes esa reposicion")
        nuevos = {(f["symbol"], antes + i * MINUTO) for i in range(int((f["end_ts"] - antes) / MINUTO))}
        if nuevos - suyos:
            raise NoDeshace(f"{venue}: el hueco {f['id']} cubre ya minutos que esta corrida no bajo; no se deshace ninguno")
        if f["id"] not in huecos:
            fuera.append(f["id"])
        elif nuevos:
            finales.append((f["id"], antes))
    await DG.deshace_rebaja(db, fuera, finales)
    return len(fuera) + len(finales)


async def deshace(db: Any, ruta: Path, *, escribe: bool, log: Callable[[str], None] = print) -> tuple[int, int]:
    """Devuelve lo que habia antes de una corrida, desde su copia. Todo o nada, bajo el cerrojo de la suma horaria: el vivo
    y otra corrida esperan. Devuelve (cuantos minutos deshace o desharia, la salida del mandato)."""
    cabecera, minutos, huecos, suma = _lee_copia(ruta)
    escritos, enteras, cerrado = _lee_escrito(ruta, suma)
    venue = cabecera["venue"]
    dia = datetime.fromisoformat(cabecera["dia"]).replace(tzinfo=UTC)
    if escritos.keys() - minutos.keys():
        raise NoDeshace(f"{_escrito(ruta).name} nombra minutos que la copia no tiene: no es el suyo")
    if cabecera.get("parte"):
        return await _deshace_parte(db, ruta, cabecera, huecos, cerrado, escribe, log)
    if "marcas" in cabecera:
        return await _deshace_ordenes(db, ruta, cabecera, cerrado, escribe, log)
    async with db.transaction():
        if escribe:
            await db.execute(OF.HORA_CERROJO)
        podadas = {c for c, x in minutos.items() if "podado" in x}
        ahora = await _huellas(db, venue, minutos, podadas)
        como_antes = {c for c, x in minutos.items() if ahora[c] == x["huella"]}
        if cabecera.get("solo_grandes"):                # ni celdas ni cobertura cambiaron: lo que hay que mirar son sus grandes
            for c, x in escritos.items():
                if await db.fetchval(GRANDES_CUENTA_SQL, [c[0]] * len(x["grandes"]), x["grandes"], venue):
                    como_antes.discard(c)
        hechos = [c for c in sorted(escritos) if c not in como_antes]
        ajenos = [c for c in hechos if ahora[c] != escritos[c]["huella"]
                  and not (c in podadas and ahora[c] == _sin_su_fila(escritos[c]["huella"]))]
        horas = {_su_hora(c): x["hora"] for c, x in escritos.items() if "hora" in x}                     # de cada hora, como la dejo el ultimo
        ajenos += [c for c in hechos if c in podadas and c not in ajenos
                   and await db.fetchval(HUELLA_HORA_SQL, *c, venue) != horas[_su_hora(c)]]
        if ajenos:
            raise NoDeshace(f"{venue} {cabecera['dia']}: {len(ajenos)} minutos ya no son los que esta corrida escribio "
                            f"({', '.join(f'{a} {m:%H:%M}' for a, m in ajenos[:10])}); no se deshace ninguno")
        otros = len(minutos.keys() - como_antes - escritos.keys())
        n = 0
        grandes = [(c[0], i) for c in hechos for i in escritos[c]["grandes"]]
        if escribe and hechos:
            suyos = [minutos[c] for c in hechos]
            hay = await (OF.deshace_rebaja(db, venue, dia, suyos) if cabecera.get("baja") else OF.deshace_minutos(db, venue, dia, suyos, grandes))
            if suyas := [minutos[c] for c in hechos if c in podadas]:
                await OF.deshace_podados(db, venue, suyas)
            for c in hechos:
                if escritos[c].get("ordenes"):
                    await OF.pon_ordenes(db, *c, venue, minutos[c]["ordenes"])
        else:
            hay = await db.fetchval(GRANDES_CUENTA_SQL, [a for a, _ in grandes], [i for _, i in grandes], venue)
        if hay < len(grandes):
            raise NoDeshace(f"{venue} {cabecera['dia']}: en la base hay {hay} de las {len(grandes)} grandes que esta corrida "
                            "apunto; no se deshace nada")
        if escribe and hechos and not cabecera.get("solo_grandes"):
            n = await (_devuelve_rebaja if cabecera.get("baja") else _devuelve_huecos)(db, venue, hechos, huecos)
            if (await _huellas(db, venue, hechos, podadas)) != {c: minutos[c]["huella"] for c in hechos}:
                raise NoDeshace(f"{venue} {cabecera['dia']}: lo devuelto no es lo de la copia; no se deshace nada")
    log(f"{venue} {cabecera['dia']}: {len(hechos)} minutos " + (f"deshechos, {n} huecos abiertos otra vez" if escribe else
        "por deshacer; sin --escribe no se toca nada") + f"; {len(escritos) - len(hechos)} ya estaban como en la copia")
    if otros:
        log(f"{venue} {cabecera['dia']}: otros {otros} minutos de la copia han cambiado y esta corrida no los tiene "
            "apuntados; no se tocan")
    if not cerrado:
        log(f"{venue} {cabecera['dia']}: la corrida se corto: {_escrito(ruta).name} no tiene la linea de cierre y vale hasta "
            f"la linea {enteras}")
    if escribe:
        try:
            _a_disco(_deshecho(ruta), f"{otros}\n".encode())              # ya confirmado: solo para la lista de copias
        except OSError as e:
            log(f"{venue} {cabecera['dia']}: deshecho, pero no se pudo apuntar en {_deshecho(ruta).name} ({type(e).__name__}): "
                "la lista de copias no lo sabra")
    return len(hechos), 1 if otros else 0 if cerrado else SIN_CIERRE


# ------------------------------------------------------------------------ partir lo que se repuso antes de HAL1-N1
async def parte(db: Any, venues: Iterable[str], *, escribe: bool, copias: Path | None = None,
                log: Callable[[str], None] = print) -> dict[str, int]:
    """Las filas abiertas de COBERTURA con algun minuto que ya tiene 60 s: se parten como las parte la reposicion (_anota), o se cierran
    si no les falta ninguno. Las busca todas, comparando cada fila con orderflow_cobertura. Por venue: la copia y, en UNA transaccion bajo
    el cerrojo, todas sus filas. No toca ni una celda. Devuelve cuantas filas y minutos hay, y cuantas se han partido o cerrado."""
    cuenta = {"filas": 0, "minutos": 0, "cubiertos": 0, "partidas": 0, "cerradas": 0}
    for venue in venues:
        filas = await db.fetch(PARTIBLES_SQL, [venue], list(COBERTURA))
        for f in filas:
            n = len(minutos_de(f))
            cuenta["filas"] += 1
            cuenta["minutos"] += n
            cuenta["cubiertos"] += f["n"]
            log(f"{venue} {f['symbol']}: el hueco {f['id']} ({f['start_ts'].isoformat()} .. {f['end_ts'].isoformat()}) tiene {f['n']} de sus "
                f"{n} minutos con 60 s; " + (("se parte" if escribe else "se partiria") if f["n"] < n else "se cierra" if escribe else "se cerraria"))
        if not (escribe and filas):
            continue
        if copias is None:
            raise SinCopia(f"{venue}: no se ha dicho donde guardar la copia")
        ruta = copias / f"repone-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}-{venue}-{filas[0]['start_ts']:%Y-%m-%d}.jsonl.gz"
        async with db.transaction():
            await db.execute(OF.HORA_CERROJO)
            enteras: dict[int, dict] = {}
            for f in filas:
                enteras |= {g["id"]: g for g in await _filas(db, venue, f["symbol"], f["start_ts"], f["end_ts"])}
            suyas = [enteras[i] for i in sorted({_de_quien(f) for f in filas} & enteras.keys())]
            try:
                copia = await _copia_parte(db, ruta, venue, suyas)
            except OSError as e:
                raise SinCopia(f"{venue}: no se puede guardar la copia ({e}); no se toca nada de ese venue") from e
            for g in suyas:
                k, completo = await _cuenta(db, g)
                if k["repuestos"]:
                    await _anota(db, g, k, completo)
                    cuenta["cerradas" if completo else "partidas"] += 1
        copia.cierra()
        log(f"{venue}: copia de {len(suyas)} huecos en {ruta}")
    return cuenta


async def _copia_parte(db: Any, ruta: Path, venue: str, enteras: list[dict]) -> Copia:
    """La copia de unas filas de data_gap que se van a partir, con los minutos que tienen 60 s: sin ellos no se sabe si --deshace
    dejaria un hueco que ya no dice la verdad. Con el nombre y los ficheros de las demas: la misma lista y el mismo --deshace."""
    ids = [f["id"] for g in enteras for f in (g["trozos"] or [g])]
    lineas: list[dict] = [{"que": "copia", "v": COPIA_V, "venue": venue, "dia": ruta.name[-19:-9], "minutos": 0, "parte": {
        str(g["id"]): [g["end_ts"].isoformat(), sorted(m.isoformat() for m in await _cubiertos(db, {**g, "dichos": set()}))] for g in enteras}}]
    for f in await db.fetch("SELECT id, row_to_json(g)::text AS fila FROM data_gap g WHERE id = ANY($1::bigint[]) ORDER BY id", ids):
        lineas.append({"que": "hueco", "id": f["id"], "fila": f["fila"]})
    return _guarda_copia(ruta, lineas, set(ids))


def _guarda_copia(ruta: Path, lineas: list[dict], ids: set[int]) -> Copia:
    datos = gzip.compress("".join(json.dumps(x) + "\n" for x in lineas).encode(), mtime=0)
    _cabe(ruta.parent, len(datos))
    _a_disco(ruta, datos)
    _a_disco(_escrito(ruta), b"")
    suma = hashlib.sha256(datos).hexdigest()
    _a_disco(_sha256(ruta), f"{suma}  {ruta.name}\n".encode())
    return Copia(ruta, {}, ids, suma)


async def _deshace_parte(db: Any, ruta: Path, cabecera: dict, huecos: dict[int, dict], cerrado: bool, escribe: bool,
                         log: Callable[[str], None]) -> tuple[int, int]:
    """Las filas que partio --parte, byte a byte como estaban. Todas o ninguna: si a una le ha cambiado un minuto desde entonces, la fila
    de la copia ya no dice la verdad."""
    venue, n = cabecera["venue"], 0
    async with db.transaction():
        if escribe:
            await db.execute(OF.HORA_CERROJO)
        for gid, (hasta, cubiertos) in cabecera["parte"].items():
            filas = await db.fetch(GAP_POR_ID_SQL, int(gid), venue)
            if int(gid) not in {f["id"] for f in filas}:
                raise NoDeshace(f"el hueco {gid} de la copia ya no esta")
            fila = _enteras(filas)[0]
            ahora = await _cubiertos(db, {**fila, "dichos": set()})       # sin la fila de 60 s, partir es lo unico que dice que esta repuesto
            if fila["end_ts"].isoformat() != hasta or sorted(m.isoformat() for m in ahora) != cubiertos:
                raise NoDeshace(f"{venue}: los minutos del hueco {gid} han cambiado desde que se partio; no se deshace ninguno")
            n += 1
            if escribe:
                await _como_en_la_copia(db, int(gid), fila, [f for f in huecos.values() if _de_quien(f) == int(gid)])
    log(f"{venue}: {n} huecos " + ("como antes de partirlos" if escribe else "por devolver; sin --escribe no se toca nada"))
    if escribe:
        _a_disco(_deshecho(ruta), b"0\n")
    return n, 0 if cerrado else SIN_CIERRE


# ---------------------------------------------------------------------------------------------------- la corrida
async def ordenes(db: Any, *, escribe: bool, copias: Path | None = None, log: Callable[[str], None] = print) -> dict[str, int]:
    """CAP-6: las horas de HORAS_SIN_ORDENES_SQL. La que le falta la MITAD o mas de su volumen queda perdida, con la copia de su marca en
    disco antes de confirmar; sus pocas ordenes se quedan, y nadie las lee. La que le falta menos sigue sumada y su marca dice que parte
    le falta (CAB-2): las tres rutas la ensenan con ella."""
    claves = [(v, a, OF.SUELOS_ORDEN[a, OF.tipo_venue(v)]) for v in OF.VENUES_CELDA for a in OF.ACTIVOS]
    filas = await db.fetch(HORAS_SIN_ORDENES_SQL, FUENTE, *map(list, zip(*claves, strict=True)), SUELOS_MIN)
    # (la marca que hay, las filas y la parte que falta que pasa a decir)
    suyas: list[tuple[Any, int | None, Decimal | None]] = []
    cuenta = {"horas": len(filas), "a_medias": 0, "perdidas": 0, "marcadas": 0}
    for f in filas:
        perdida = f["usd"] >= f["total"] * MITAD
        cuenta["perdidas" if perdida else "a_medias"] += 1
        falta = parte_que_falta(f["usd"], f["total"])
        if perdida or f["falta"] != falta:
            suyas.append((f, None if perdida else f["filas"], falta))
        log(f"{f['symbol']} {f['ts']:%Y-%m-%dT%HZ}: {f['ordenes']} ordenes; {f['minutos']} minutos repuestos sin las suyas "
            f"({' '.join(f['venues'])}), el {f['usd'] * 100 / f['total']:.1f} % del volumen de la hora; {f['grandes']} grandes fuera de toda "
            "orden: " + (("se da" if escribe else "se daria") + " por perdida" if perdida else "a medias, su marca " +
                                       ("ya lo dice" if f["falta"] == falta else "lo dice" if escribe else "lo diria")))
    con = {(f["symbol"], f["ts"]) for f in filas}
    for f in await db.fetch(MEDIDAS_SQL):
        if (f["symbol"], f["ts"]) not in con:
            suyas.append((f, f["filas"], None))
            log(f"{f['symbol']} {f['ts']:%Y-%m-%dT%HZ}: su marca dice que le falta el {f['falta'] * 100:.1f} % y ya tiene esas ordenes: "
                + ("deja" if escribe else "dejaria") + " de decirlo")
    if not (escribe and suyas):
        return cuenta
    if copias is None:
        raise SinCopia("ordenes: no se ha dicho donde guardar la copia")
    ruta = copias / f"repone-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}-ordenes-{suyas[0][0]['ts']:%Y-%m-%d}.jsonl.gz"
    async with db.transaction():
        await db.execute(OF.ORDEN_CERROJO)
        en = await db.fetchval("SELECT clock_timestamp()")
        try:
            copia = _guarda_copia(ruta, [{"que": "copia", "v": COPIA_V, "venue": "ordenes", "dia": ruta.name[-19:-9], "minutos": 0,
                                          "en": en.isoformat(), "marcas": [
                                              [f["symbol"], f["ts"].isoformat(), f["hecha"].isoformat(), f["filas"], _texto(f["falta"]), filas_, _texto(falta)]
                                              for f, filas_, falta in suyas]}], set())
        except OSError as e:
            raise SinCopia(f"no se puede guardar la copia ({e}); no se toca ninguna marca") from e
        for f, filas_, falta in suyas:
            if not await OF.cambia_marca_orden(db, f["symbol"], f["ts"], en, filas_, falta, f["hecha"], f["filas"], f["falta"]):
                raise SinCopia(f"{f['symbol']} {f['ts']:%Y-%m-%dT%HZ}: su marca cambio entre mirar y escribir; no se toca ninguna")
    copia.cierra()
    cuenta["marcadas"] = len(suyas)
    log(f"copia de {len(suyas)} marcas en {ruta}")
    return cuenta


def _texto(x: Decimal | None) -> str | None:
    return None if x is None else str(x)


async def _deshace_ordenes(db: Any, ruta: Path, cabecera: dict, cerrado: bool, escribe: bool, log: Callable[[str], None]) -> tuple[int, int]:
    """Las marcas que cambio --ordenes, como estaban. Todas o ninguna."""
    en, n = datetime.fromisoformat(cabecera["en"]), 0
    async with db.transaction():
        await db.execute(OF.ORDEN_CERROJO)
        for activo, ts, hecha, filas, *resto in cabecera["marcas"]:
            falta_antes, filas_, falta = resto or (None, None, None)     # las copias de antes de CAB-2 solo daban horas por perdidas
            antes = datetime.fromisoformat(hecha), filas, falta_antes and Decimal(falta_antes)
            dejo = en, filas_, falta and Decimal(falta)
            hay = await db.fetchrow("SELECT hecha, filas, falta FROM orderflow_orden_hecha WHERE symbol = $1 AND ts = $2", activo, datetime.fromisoformat(ts))
            if hay is not None and tuple(hay) == antes:
                continue
            if hay is None or tuple(hay) != dejo:
                raise NoDeshace(f"la marca de {activo} {ts} ya no es la que esa corrida dejo; no se deshace ninguna")
            n += 1
            if escribe:
                await OF.cambia_marca_orden(db, activo, datetime.fromisoformat(ts), *antes, *dejo)
    log(f"{n} marcas de ordenes " + ("como antes" if escribe else "por devolver; sin --escribe no se toca nada"))
    if escribe:
        _a_disco(_deshecho(ruta), b"0\n")
    return n, 0 if cerrado else SIN_CIERRE


async def contrasta(db: Any, red: Any, venue: str, elegidos: dict[str, list[Grupo]], n: int, pasos: dict,
                    umbral: dict, suelo: datetime | None = None) -> dict:
    """Los N minutos enteros anteriores al hueco, por activo, celda a celda contra orderflow_celda. Si la fuente no puede
    dar ahora los de un grupo (un dia, si sale de un fichero), ese grupo queda en `aplazados` y se prueba con los anteriores al
    siguiente: en `listos` solo quedan minutos con un contraste hecho. Con `suelo`, ninguno anterior a el. En `probados`, los
    activos con algun minuto exacto que ademas tiene operaciones: dos vacios son iguales y no prueban nada. En un venue de SIN_CUENTA
    cuadra el volumen: `volumen` dice cuantos minutos lo tienen exacto, y `aparte`, minuto a minuto, el volumen y la cuenta."""
    inf: dict[str, Any] = {"cuadra": True, "minutos": 0, "difieren": [], "invalidos": {}, "aplazados": [], "listos": {},
                           "probados": set(), "volumen": 0, "cuenta": [0, 0, 0, 0], "aparte": [], "sin_probar": []}
    for activo, suyos in sorted(elegidos.items()):
        grupos, espera = list(suyos), None
        while grupos:
            previos = sorted(f["ts"] for f in await db.fetch(PREVIOS_SQL, venue, activo, grupos[0].minutos[0], n)
                             if suelo is None or f["ts"] >= suelo)
            if len(previos) < n:
                if espera is not None:           # el de antes no se pudo hacer: sin minutos propios, este tampoco
                    inf["aplazados"].append((activo, grupos.pop(0).minutos, f"sin contraste, {espera}"))
                    continue
                inf["cuadra"] = False
                inf["difieren"].append(f"{activo}: solo {len(previos)} de {n} minutos enteros " + (
                    "en las 6 h anteriores" if suelo is None else
                    f"entre las {suelo:%Y-%m-%dT%H} pedidas y el hueco, que empieza a las {grupos[0].minutos[0]:%Y-%m-%dT%H:%M}"))
                break
            faltan, prueba, sin_probar = set(previos), False, list[str]()
            try:
                for m, acc in reconstruye(red, venue, activo, previos, pasos[activo], umbral[activo], grupos[0].lee):
                    if m not in faltan:
                        continue
                    faltan.discard(m)
                    if acc.sin_probar:                   # a la fuente le puede faltar algo: ni cuadra ni deja de cuadrar
                        sin_probar.append(f"{activo} {m.isoformat()}: {acc.sin_probar}")
                        if len(sin_probar) == n:
                            raise Pendiente(f"ninguno de sus {n} minutos se pudo probar: {acc.sin_probar}")
                        continue
                    inf["minutos"] += 1
                    g = await guardado_de(db, venue, activo, m)
                    dif = _difiere(acc, g, venue)
                    if venue in SIN_CUENTA:
                        cuenta, dicha = _cuenta_aparte(acc, g, await db.fetch(GRANDES_LEE_SQL, venue, activo, m))
                        inf["volumen"] += not dif
                        inf["cuenta"] = [a + b for a, b in zip(inf["cuenta"], cuenta, strict=True)]
                        inf["aparte"].append(f"{activo} {m.isoformat()}: volumen " + (
                            f"NO exacto, {dif}" if dif else "exacto, por su total" if g.total is not None else
                            f"exacto en los {len(g.filas)} niveles") + f"; {dicha}")
                    if dif:
                        inf["cuadra"] = False
                        inf["difieren"].append(f"{activo} {m.isoformat()}: {dif}")
                    prueba |= not dif and acc.ops > 0
                if prueba:
                    inf["probados"].add(activo)
                inf["sin_probar"] += sin_probar
                break
            except Pendiente as p:
                espera = p.segun(grupos[0].minutos)
                inf["aplazados"].append((activo, grupos.pop(0).minutos, f"sin contraste, {espera}"))
            except Invalido as e:
                inf["cuadra"], inf["invalidos"][activo] = False, e
                inf["difieren"].append(f"{activo}: {e}")
                break
        if grupos:
            inf["listos"][activo] = grupos
    return inf


def _aplaza(inf: dict, log: Callable[[str], None], venue: str, activo: str, minutos: list[datetime], motivo: str) -> None:
    """Minutos que ahora no se pueden hacer: siguen siendo hueco, con su motivo a la vista."""
    inf["cuenta"]["pendientes"] += len(minutos)
    inf["pendientes"].append(f"{venue} {activo} {motivo} ({len(minutos)} minutos)")
    log(f"{venue} {activo}: PENDIENTE, {motivo}: {len(minutos)} minutos ({minutos[0].isoformat()} .. "
        f"{minutos[-1].isoformat()}) quedan para otra corrida")


async def repone(db: Any, red: Any, venues: Iterable[str], desde: datetime, hasta: datetime, *, contraste_n: int,
                 escribe: bool, ahora: datetime | None = None, log: Callable[[str], None] = print,
                 copias: Path | None = None, por_horas: bool = False, lista: dict[str, list[datetime]] | None = None,
                 activo: str | None = None, ficheros: DiasUsdm | None = None) -> dict:
    """`copias`: la carpeta de las copias. El mandato la da siempre que escribe; sin ella no se guarda ninguna.
    `por_horas`: el contraste no sale de [desde, hasta). `lista`: {venue: minutos}, de lo que hay en [desde, hasta) solo esos.
    `activo`: solo ese. `ficheros`: los diarios de un venue de CON_FICHERO (dias_de), de quien llama, y todo sale de ellos."""
    venues = tuple(venues)
    corrida = f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    ahora = ahora or datetime.now(UTC)
    if escribe and copias:
        _cabe(copias)                                    # antes de bajar nada
    umbral = OF.carga_config()["grandes_usd"]
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(PASOS_SQL)}
    gaps = await db.fetch(GAPS_SQL, list(venues), desde, hasta)
    # solo para elegir: lo que decide cada escritura se vuelve a leer bajo el cerrojo (_escribe_minuto, _cuenta)
    cob = {(f["venue"], f["symbol"], f["ts"]): (f["segundos"], f["definitivo"])
           for f in await db.fetch(COB_SQL, list(venues), desde, hasta)}
    elegidos = elige(gaps, cob, desde, hasta, ahora)
    if activo:
        elegidos = {(v, a): ms for (v, a), ms in elegidos.items() if a == activo}
    if lista is not None:
        elegidos = {(v, a): suyos for (v, a), ms in elegidos.items() if (suyos := [m for m in ms if m in set(lista.get(v, ()))])}
        for v in venues:
            if resto := sorted(set(lista.get(v, ())) - {m for (x, _), ms in elegidos.items() if x == v for m in ms}):
                log(f"{v}: {len(resto)} minutos de la lista no estan por reponer en ningun activo (dicen 60 s, no los cubre ningun hueco o aun "
                    f"estan abiertos) y no se tocan: {', '.join(f'{m:%Y-%m-%dT%H:%MZ}' for m in resto[:10])}" + (", ..." if len(resto) > 10 else ""))
    inf: dict[str, Any] = {"contraste": {}, "minutos": [], "pendientes": [], "elegidos": {}, "menos": [],
                           "sin_ordenes": [], "cerrados": [], "abiertos": {}, "invalidos": [], "tramos": [], "escribe": escribe,
                           "cuenta": Counter(hechos=0, por_escribir=0, pendientes=0, fallidos=0)}
    for (v, a), ms in sorted(elegidos.items()):
        inf["elegidos"][f"{v}/{a}"] = len(ms)
        log(f"{v} {a}: {len(ms)} minutos por reponer, {ms[0].isoformat()} .. {ms[-1].isoformat()}")
    if escribe and contraste_n < 1:
        raise ValueError("--escribe exige un contraste previo (--contraste N, N >= 1)")
    with contextlib.closing(DiasUsdm()) as de_usdm, contextlib.closing(DiasOkx(ahora)) as de_okx:
        for venue in venues:
            dias = ficheros or (de_okx if venue in SIN_CUENTA else de_usdm)
            mios = {}
            for a, ms in ((a, ms) for (v, a), ms in elegidos.items() if v == venue):
                if pronto := {m: x for m in ms if (x := aun_no(venue, m, ahora))}:
                    _aplaza(inf, log, venue, a, list(pronto), pronto[min(pronto)])
                if len(pronto) < len(ms):
                    mios[a] = [m for m in ms if m not in pronto]
            if not mios:
                continue
            if venue in SIN_CUENTA and contraste_n:
                log(f"{venue}: su fichero trae cada ejecucion suelta y el canal en vivo junta varias: se reponen las celdas y las ordenes, y "
                    "ninguna grande; esos minutos quedan marcados (cuenta_ajena), y quien da las grandes lo dice")
            if contraste_n:
                grupos = {a: await _grupos(db, venue, a, ms, contraste_n, ahora, dias, ficheros is not None) for a, ms in sorted(mios.items())}
                for activo, gs in grupos.items() if venue in OTRA and (venue != "binance_spot" or ficheros) else ():
                    log(f"{venue} {activo}: {sum(len(g.minutos) for g in gs if g.lee)} minutos salen del "
                        + ("servidor historico" if venue == "deribit_perp" else "fichero diario")
                        + f" y {sum(len(g.minutos) for g in gs if not g.lee)} de la API")
                c = await contrasta(db, red, venue, grupos, contraste_n, pasos, umbral, desde if por_horas else None)
                for activo, ms, motivo in c["aplazados"]:
                    _aplaza(inf, log, venue, activo, ms, motivo)
                mios = {a: [m for g in gs for m in g.minutos] for a, gs in c["listos"].items()}
                if not mios:
                    continue
                inf["contraste"][venue] = c
                if venue in SIN_CUENTA:
                    vivo, fuente, grandes, suyas = c["cuenta"]
                    log(f"{venue}: volumen exacto, celda a celda, en {c['volumen']} de {c['minutos']} minutos; aparte, operaciones: vivo "
                        f"{vivo}, fuente {fuente}; grandes: vivo {grandes}, fuente {suyas}"
                        + "".join(f"\n    {d}" for d in c["aparte"])
                        + "".join(f"\n    no cuenta: {d}" for d in c["sin_probar"] if c["cuadra"]))
                if venue not in SIN_CUENTA or not c["cuadra"]:
                    log(f"{venue}: contraste {'cuadra' if c['cuadra'] else 'NO CUADRA'} ({c['minutos']} minutos)"
                        + "".join(f"\n    {d}" for d in c["difieren"][:10])
                        + "".join(f"\n    no cuenta: {d}" for d in c["sin_probar"]))
                if not c["cuadra"]:
                    log(f"{venue}: NO se escribe")
                    inf["cuenta"]["fallidos"] += sum(map(len, mios.values()))
                    for activo, e in c["invalidos"].items():
                        await _rechaza(db, venue, activo, mios[activo], e, escribe, inf)
                    continue
            if not contraste_n:                             # solo la lista: sin contraste no se baja nada
                inf["cuenta"]["por_escribir"] += sum(map(len, mios.values()))
                continue
            # antes de escribir el primero: lo que esta corrida va a reponer no puede contrastar lo que le sigue
            tramos = {a: await _tramos_de(db, venue, a, gs, contraste_n, a in c["probados"])
                      for a, gs in sorted(c["listos"].items())}
            guardado = await _copia(db, copias, corrida, venue, mios, log) if escribe and copias else None
            for activo, suyos in tramos.items():
                await _escribe(db, red, venue, activo, suyos, pasos[activo], umbral[activo], inf, log, escribe, guardado)
            for g in (guardado or {}).values():
                g.cierra()
    if inf["sin_ordenes"]:
        log(f"{len(inf['sin_ordenes'])} minutos repuestos sin sus ordenes: su hora esta sin sumar o se perdio, y no se leen")
    await _cierra(db, venues, desde, hasta, escribe, inf, log, lista)
    return inf


async def repone_grandes(db: Any, red: Any, venues: Iterable[str], desde: datetime, hasta: datetime, *, escribe: bool,
                         ahora: datetime | None = None, copias: Path | None = None, log: Callable[[str], None] = print) -> Counter:
    """CIN-1: los minutos con sus celdas enteras y no todas sus grandes. Las celdas, exactas contra el fichero del dia, prueban que se
    mira lo mismo; las que ya estan se casan una a una (_casa_grandes), y se escriben las que faltan, con copia."""
    ahora = ahora or datetime.now(UTC)
    corrida, cuenta = f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}", Counter(minutos=0, sin_grandes=0, faltan=0, escritas=0, pendientes=0, fallidos=0)
    umbral = OF.carga_config()["grandes_usd"]
    pasos = {f["symbol"]: Decimal(f["paso"]) for f in await db.fetch(PASOS_SQL)}
    for venue in venues:
        if venue in SIN_CUENTA or venue not in CON_FICHERO:
            log(f"{venue}: no se mira; " + ("su fichero trae cada ejecucion suelta, y de ahi no se sabe cuales son grandes en el vivo"
                                            if venue in SIN_CUENTA else "su bolsa no publica un fichero de cada dia"))
            continue
        faltan: dict[str, dict[datetime, list[tuple]]] = {}
        with contextlib.closing(dias_de(venue, ahora)) as dias:
            for activo in sorted(OF.ACTIVOS):
                enteros = [f["ts"] for f in await db.fetch(ENTEROS_SQL, venue, activo, desde, hasta)]
                for grupo in _por_dias(enteros, venue):
                    quedan = set(grupo)
                    try:
                        for m, acc in reconstruye(red, venue, activo, grupo, pasos[activo], umbral[activo], None if venue in URL_BYBIT else dias.ops):
                            if m not in quedan:
                                continue
                            quedan.discard(m)
                            cuenta["minutos"] += 1
                            if acc.sin_probar:
                                cuenta["pendientes"] += 1
                                log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: PENDIENTE, sin probar que este entero: {acc.sin_probar}")
                            elif acc.grandes and (suyas := await _grandes_que_faltan(db, venue, activo, m, acc, umbral[activo], cuenta, log)):
                                faltan.setdefault(activo, {})[m] = suyas
                    except Pendiente as p:
                        cuenta["pendientes"] += len(quedan)
                        log(f"{venue} {activo}: PENDIENTE, {p}: {len(quedan)} minutos del {_dia_de(grupo[0], venue)}")
                    except Invalido as e:
                        cuenta["fallidos"] += len(quedan)
                        log(f"{venue} {activo}: {e}; no se mira ninguno de sus {len(quedan)} minutos")
        if not (escribe and faltan):
            continue
        guardado = await _copia(db, copias, corrida, venue, {a: sorted(x) for a, x in faltan.items()}, log, solo_grandes=True) if copias else {}
        for activo, suyos in faltan.items():
            for m, _ in sorted(suyos.items()):
                async with db.transaction():
                    await db.execute(OF.HORA_CERROJO)
                    copia = guardado.get(m.date())
                    hay = await db.fetch(GRANDES_LEE_SQL, venue, activo, m)
                    grandes, mal = _casa_grandes(suyos[m], [f for f in hay if f["id"] in {g[7] for g in suyos[m]}], umbral[activo])
                    if await OP.hora_podada(db, activo, m):
                        log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: no se toca, a su hora ya le faltan celdas y no se puede volver a sumar")
                        continue
                    if mal or not grandes or copia and (await _huellas(db, venue, [(activo, m)]))[activo, m] != copia.huellas[activo, m]:
                        log(f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}: no se toca, cambio entre tanto")
                        continue
                    await OF.pon_grandes(db, activo, m, venue, grandes)
                    if copia:
                        copia.apunta(activo, m, copia.huellas[activo, m], [g[7] for g in grandes])
                cuenta["escritas"] += len(grandes)
        for c in guardado.values():
            c.cierra()
    return cuenta


async def _grandes_que_faltan(db: Any, venue: str, activo: str, m: datetime, acc: Acum, umbral: Decimal, cuenta: Counter,
                              log: Callable[[str], None]) -> list[tuple]:
    donde = f"{venue} {activo} {m:%Y-%m-%dT%H:%MZ}"
    if _cuadra(acc, await db.fetch(CELDAS_LEE_SQL, activo, m, venue)):
        cuenta["fallidos"] += 1
        log(f"{donde}: sus celdas no son las de la fuente; las grandes no se tocan (eso lo mira orderflow_bordes.py)")
        return []
    faltan, mal = _casa_grandes(acc.grandes, await db.fetch(GRANDES_LEE_SQL, venue, activo, m), umbral)
    if mal:
        cuenta["fallidos"] += 1
        log(f"{donde}: las grandes no cuadran ({mal}); no se toca")
        return []
    if faltan:
        cuenta["sin_grandes"] += 1
        cuenta["faltan"] += len(faltan)
        log(f"{donde}: celdas enteras y {len(faltan)} de sus {len(acc.grandes)} grandes sin guardar, {sum(g[5] for g in faltan):.0f} USD")
    return faltan


def _contiene(acc: Acum, filas: list, venue: str = "") -> str | None:
    """Lo que el servicio oyo de un minuto parcial es un SUELO: cada celda viva tiene que estar en la de la fuente con
    sus seis valores <= (en SIN_CUENTA, los cuatro del volumen). Si no, a la fuente le falta algo y ese minuto no se escribe."""
    k = 4 if venue in SIN_CUENTA else 6
    for f in filas:
        n = Decimal(f["nivel"])
        vivo = [f["compra_base"], f["venta_base"], f["compra_usd"], f["venta_usd"], f["compras"], f["ventas"]]
        fuente = acc.celdas.get(n)
        if fuente is None or any(v > s for v, s in zip(vivo[:k], fuente[:k], strict=True)):
            return f"nivel {n}: vivo {vivo} fuente {fuente}"
    return None


@dataclass
class Tramo:
    """Un hueco seguido (si sale de ficheros diarios, la parte de un dia), los minutos enteros de antes que lo contrastan y como sale."""
    venue: str
    activo: str
    minutos: list[datetime]
    previos: list[datetime]
    probado: bool                    # el contraste de la corrida, en este activo, comparo alguna operacion
    fichero: bool = False            # este y el siguiente, los de su Grupo
    lee: Callable[..., Iterator[OF.Op]] | None = None
    exactos: int = 0
    vacios: int = 0
    menos: str = ""
    sin_probar: str = ""             # el motivo del ultimo de sus `previos` que no se pudo probar
    entran: list[datetime] = field(default_factory=list)
    dicho: bool = False

    def __str__(self) -> str:
        fuente = "" if self.venue not in OTRA or self.venue == "binance_spot" and self.lee is None else ", de la API" if self.lee is None else \
            ", del fichero diario" if self.fichero else ", del servidor historico"
        return f"{self.venue} {self.activo}: hueco {_rango(self.minutos[0], self.minutos[-1] + MINUTO)}{fuente}"

    def con_el_dia(self) -> bool:
        """Lo que empieza con el dia de un fichero diario (las 00:00; OKX, las 16:00): en el no hay ningun minuto anterior con que
        compararlo."""
        m = self.minutos[0]
        return self.fichero and _dia_de(m - MINUTO, self.venue) != _dia_de(m, self.venue)

    def prueba(self, m: datetime, acc: Acum, g: Guardado) -> None:
        """Uno de sus minutos enteros: lo que se oyo (`g`) contra lo que trae la fuente."""
        if acc.sin_probar:
            self.sin_probar = acc.sin_probar
            return
        falta, dif = _sobra(acc, g, self.venue), _difiere(acc, g, self.venue)
        if self.venue in SIN_CUENTA and dif:
            self.menos = self.menos or f"en {m:%Y-%m-%dT%H:%M} el volumen no es el del vivo ({dif})"
        elif falta:
            self.menos = self.menos or f"en {m:%Y-%m-%dT%H:%M} la fuente trae MENOS que el vivo ({falta})"
        elif not g.operaciones() and not acc.ops:
            self.vacios += 1
        elif dif is None:
            self.exactos += 1

    def motivo(self) -> str | None:
        """Por que no se escribe, o None. Vale cuando ya pasaron todos sus `previos`."""
        n = len(self.previos)
        if self.menos:
            return self.menos
        if self.exactos or self.con_el_dia() and self.probado:
            return None
        if self.con_el_dia():
            return "empieza con el fichero del dia, y en el contraste de antes no hubo operaciones: no prueba nada"
        if not n:
            return "no hay ningun minuto entero en las 6 h anteriores" + (" de ese dia" if self.fichero else "") \
                + " con que contrastarlo"
        if self.vacios == n:
            return f"en los {n} minutos enteros de antes no se oyo ninguna operacion y la fuente tampoco trae: no prueba nada"
        return f"ninguno de los {n} minutos enteros de antes sale exacto"


def _rango(a: datetime, b: datetime) -> str:
    """[a, b) -> el primer minuto y el ultimo."""
    return f"{a:%Y-%m-%dT%H:%M}" + (f" .. {b - MINUTO:%Y-%m-%dT%H:%M}" if b - a > MINUTO else "")


async def _tramos_de(db: Any, venue: str, activo: str, grupos: list[Grupo], n: int, probado: bool) -> list[list[Tramo]]:
    """Los huecos de un activo, por grupos (_grupos), cada uno con sus N minutos enteros de antes: los que haya. Con --desde por
    horas tampoco salen de lo pedido: `contrasta` ya encontro N dentro, delante del primero."""
    out = []
    for g in grupos:
        out.append([])
        for a, b in _tramos(g.minutos):
            previos = sorted(f["ts"] for f in await db.fetch(PREVIOS_SQL, venue, activo, a, n)
                             if not g.fichero or _dia_de(f["ts"], venue) == _dia_de(a, venue))
            out[-1].append(Tramo(venue, activo, [m for m in g.minutos if a <= m < b], previos, probado, g.fichero, g.lee))
    return out


def _casa_grandes(grandes: list[tuple], guardadas: list, umbral: Decimal) -> tuple[list[tuple], str | None]:
    """(las grandes de la fuente que faltan en orderflow_grande, por que no cuadran si no cuadran). Se casan UNA A UNA:
    primero por id; de las que quedan, por contenido (hora, precio, base y lado), donde cada guardada tapa UNA de la
    fuente: dos operaciones iguales en el mismo ms son dos. Al acabar, guardadas + las que faltan = las de la fuente;
    una guardada que la fuente no trae, o que trae con otro contenido, lo impide (una menor que `umbral`, de cuando el
    umbral era otro, no cuenta: la fuente solo se mira desde `umbral`)."""
    def contenido(f: Any) -> tuple:
        return f["ts"], f["precio"], f["base"], f["compra"]

    fuente = {g[7]: (g[0], g[3], g[4], g[6]) for g in grandes}
    por_id = {f.get("id"): contenido(f) for f in guardadas if f.get("id") in fuente}
    for i, c in por_id.items():
        if c != fuente[i]:
            return [], f"grande {i}: vivo {c[1]} x {c[2]} fuente {fuente[i][1]} x {fuente[i][2]}"
    sueltas = [f for f in guardadas if f.get("id") not in por_id]
    libres = Counter(contenido(f) for f in sueltas)
    faltan = []
    for g in grandes:
        if g[7] in por_id:
            continue
        if libres[fuente[g[7]]]:
            libres[fuente[g[7]]] -= 1
        else:
            faltan.append(g)
    for f in sueltas:
        if libres[contenido(f)] and f["usd"] >= umbral:
            return [], f"grande {f['id']} ({f['precio']} x {f['base']}) guardada en vivo y la fuente no la trae"
    return faltan, None


def _ajenos(repone: dict) -> dict[datetime, list]:
    """{minuto: lo que se oyo de el en vivo: [segundos, operaciones, USD], o [] si nada} de repone.cuenta_ajena."""
    out = {}
    for desde, hasta, *oido in repone.get("cuenta_ajena", []):
        m, fin = datetime.fromisoformat(desde), datetime.fromisoformat(hasta)
        while m < fin:
            out[m] = oido
            m += MINUTO
    return out


def _cuenta_ajena(ajenos: dict[datetime, list]) -> list[list]:
    """Al reves: los que nadie oyo, por tramos; los demas, uno a uno."""
    x = [[a, b] for a, b in _tramos(sorted(m for m, oido in ajenos.items() if not oido))]
    x += [[m, m + MINUTO, *oido] for m, oido in ajenos.items() if oido]
    return [[a.isoformat(), b.isoformat(), *oido] for a, b, *oido in sorted(x, key=lambda t: t[0])]


def _de_otra(venue: str, repone: dict) -> set[datetime]:
    """Los minutos de una fila que salieron de la segunda fuente de su venue (OTRA). En repone, por tramos [desde, hasta)."""
    out = set()
    for desde, hasta in repone.get(OTRA[venue][0], []) if venue in OTRA else ():
        m, fin = datetime.fromisoformat(desde), datetime.fromisoformat(hasta)
        while m < fin:
            out.add(m)
            m += MINUTO
    return out


def _fuente(venue: str, repone: dict) -> str:
    """De donde sale lo repuesto de una fila de data_gap: con minutos de las dos fuentes de su venue, las dos."""
    n = len(_de_otra(venue, repone))
    otra = n > 0 or venue in ("binance_usdm", "binance_spot") and "rechazos" in repone         # solo se rechazan ficheros
    api = repone["repuestos"] > n or not otra
    return " + ".join([DOC[venue]] * api + ([OTRA[venue][1]] if otra else []))


def _dichos(g: Any) -> set[datetime]:
    """Los minutos que data_gap ya da por repuestos: los de sus trozos `recovered`, o los suyos si esta cerrada y sin partir. Quien sepa
    otra cosa la pone en g["dichos"]."""
    if (suyos := g.get("dichos")) is not None:
        return suyos
    return {m for f in (g.get("trozos") or [g]) if f["status"] == "recovered" for m in minutos_de(f)}


async def _cubiertos(db: Any, g: Any) -> dict[datetime, int | None]:
    """Los minutos de la fila que tienen ahora 60 s, con sus operaciones. CIN1-N7: a los 30 dias la poda se lleva las filas de 60 s, y un
    minuto repuesto sin su fila no se ha vuelto a perder: se cree a data_gap (_dichos), y sus operaciones salen de su total (None: tampoco
    esta). Una fila de menos de 60 s no la borra nadie, y manda."""
    minutos = set(minutos_de(g))
    suyas = {f["ts"]: f for f in await db.fetch(COB_SQL, [g["venue"]], min(minutos), g["end_ts"])
             if f["symbol"] == g["symbol"] and f["ts"] in minutos}
    out = {m: f["operaciones"] for m, f in suyas.items() if f["segundos"] >= 60}
    if podados := sorted((_dichos(g) & minutos) - suyas.keys()):
        out |= {f["ts"]: f["operaciones"] for f in await db.fetch(OPS_PODADAS_SQL, g["venue"], g["symbol"], podados)}
    return out


async def _cuenta(db: Any, g: Any) -> tuple[dict, bool]:
    """(recovery_metadata.repone, si la fila de data_gap esta completa), con la cobertura de AHORA: se llama bajo el
    cerrojo, y solo con filas de COBERTURA. Los conteos salen de los minutos de la fila que tienen 60 s (uno en vivo
    dentro de una de esas filas nunca los tiene), no de sumar uno a lo que habia: valen lo mismo los repusiera una
    corrida o varias."""
    minutos, cubiertos = set(minutos_de(g)), await _cubiertos(db, g)
    k = {**(_json(g["recovery_metadata"]).get("repone") or {}), "minutos": len(minutos), "repuestos": len(cubiertos),
         "operaciones": sum(n for n in cubiertos.values() if n is not None)}
    if None in cubiertos.values():                # la de alguno no se sabe: la suma de los demas no es la de la fila
        del k["operaciones"]
    if g["venue"] in OTRA:
        clave = OTRA[g["venue"]][0]
        k[clave] = [[a.isoformat(), b.isoformat()] for a, b in _tramos(sorted(_de_otra(g["venue"], k) & cubiertos.keys()))]
        if not k[clave]:
            del k[clave]
    if ajenos := {m: oido for m, oido in _ajenos(k).items() if m in cubiertos}:
        suyos = {_dia_de(m, g["venue"]).isoformat() for m in ajenos}
        k |= {"cuenta_ajena": _cuenta_ajena(ajenos), "metodo": SIN_CUENTA[g["venue"]],
              "ficheros": {f: suma for f, suma in k.get("ficheros", {}).items() if any(d in f for d in suyos)}}
    else:
        for clave in ("cuenta_ajena", "metodo", "ficheros"):
            k.pop(clave, None)
    if cubiertos:
        k["ultimo"] = max(cubiertos).isoformat()
    # el motivo de un fichero que no valio (_rechaza) dura mientras a ese dia le falte algun minuto
    faltan = {_dia_de(m, g["venue"]).isoformat() for m in minutos - cubiertos.keys()}
    k["rechazos"] = {d: motivo for d, motivo in k.get("rechazos", {}).items() if d in faltan}
    if not k["rechazos"]:
        del k["rechazos"]
    k["fuente"] = _fuente(g["venue"], k)
    return k, len(cubiertos) == len(minutos)


async def _filas(db: Any, venue: str, activo: str, desde: datetime, hasta: datetime) -> list[dict]:
    """Las filas abiertas que esta herramienta puede anotar y cerrar (las de COBERTURA), BLOQUEADAS: dentro de una
    transaccion, y lo que se decida se decide con lo que devuelve. Una fila partida sale entera, una vez (_enteras)."""
    return _enteras(await db.fetch(GAPS_BLOQUEA_SQL, venue, activo, desde, hasta, list(COBERTURA)))


def _de_quien(f: Any) -> int:
    """El id de la fila que se partio, si esta es ella o uno de sus trozos; si no, el suyo."""
    return (_json(f["recovery_metadata"]).get("partido") or f)["id"]


def _enteras(filas: Iterable[Any]) -> list[dict]:
    """Las filas de data_gap como antes de partirse: los trozos de cada una, juntos, con lo que dicen de lo repuesto, y en
    `trozos` como estan. El final es el mas tardio: el vivo pudo alargar el ultimo. Una sin partir, tal cual."""
    de: dict[int, list[Any]] = {}
    for f in filas:
        de.setdefault(_de_quien(f), []).append(f)
    out = []
    for gid, suyas in de.items():
        ella = next(f for f in suyas if f["id"] == gid)
        partido = _json(ella["recovery_metadata"]).get("partido")
        if not partido:
            out.append({**ella, "trozos": []})
            continue
        k: dict[str, Any] = {}
        for f in suyas:
            for clave, x in (_json(f["recovery_metadata"]).get("repone") or {}).items():
                k[clave] = [*k.get(clave, []), *x] if isinstance(x, list) else {**k.get(clave, {}), **x} if isinstance(x, dict) else x
        out.append({**ella, "start_ts": datetime.fromisoformat(partido["desde"]),
                    "end_ts": max(datetime.fromisoformat(partido["hasta"]), *(f["end_ts"] for f in suyas)),
                    "resolution_reason": partido["motivo"], "recovery_metadata": {"repone": k} if k else {}, "trozos": suyas})
    return out


async def _anota(db: Any, g: dict, k: dict, completo: bool, intentos: int = 1) -> None:
    """Deja en data_gap lo que `k` (_cuenta) dice de la fila entera `g`. Repuesta a medias, se PARTE (HAL1-N1): cada tramo de
    minutos que faltan, una fila abierta con la identidad, la evidencia y el estado que tenia; cada tramo repuesto, una
    `recovered` con su cuenta. La original se queda con el primero que falta, y el servicio lo sigue alargando como antes. Con
    todos sus minutos (o ninguno) es otra vez una sola. Un tramo que ya dice otra fila abierta igual no se repite."""
    cubiertos = set(await _cubiertos(db, g)) if 0 < k["repuestos"] < k["minutos"] else set()
    trozos = [(max(a, g["start_ts"]), min(b, g["end_ts"]), hecho) for hecho in (False, True)
              for a, b in _tramos([m for m in minutos_de(g) if (m in cubiertos) == hecho])] if cubiertos else []
    if trozos:
        ya = {(f["start_ts"], f["end_ts"]) for f in await db.fetch(GEMELAS_SQL, g["id"], g["start_ts"], g["end_ts"])}
        trozos = [t for t in trozos if t[2] or t[:2] not in ya]
        suyo = next((t for t in trozos if t[:2] not in ya), None)
        if suyo is None:                          # ni un trozo que pueda decir ella: se queda entera, como antes de partir
            trozos = []
    if not trozos:
        if g["trozos"]:
            await DG.quita_trozos(db, g["id"], [f["id"] for f in g["trozos"]])
            await DG.junta(db, g["id"], g["start_ts"], g["end_ts"], g["resolution_reason"])
        await DG.repone(db, g["id"], json.dumps(k), completo, FUENTE, RAZON)
        return
    metas: dict[tuple[datetime, datetime, bool], dict] = {}
    for t in trozos:
        suya, _ = await _cuenta(db, {**g, "start_ts": t[0], "end_ts": t[1], "recovery_metadata": {"repone": k}})
        suya = suya if t[2] else {c: x for c, x in suya.items() if c != "ultimo"}
        metas[t] = {"repone": suya} if t[2] or "rechazos" in suya else {}
    quedan = {(f["start_ts"], f["end_ts"], f["status"] == "recovered"): f["id"] for f in g["trozos"] if f["id"] != g["id"]
              and (t := (f["start_ts"], f["end_ts"], f["status"] == "recovered")) in metas and t != suyo
              and _json(f["recovery_metadata"]).get("repone") == metas[t].get("repone")}
    await DG.quita_trozos(db, g["id"], [f["id"] for f in g["trozos"] if f["id"] not in quedan.values()])
    partido = {"id": g["id"], "desde": g["start_ts"].isoformat(), "hasta": g["end_ts"].isoformat(), "motivo": g["resolution_reason"]}
    await DG.parte(db, g["id"], *suyo[:2], json.dumps({"partido": partido, **metas[suyo]}), suyo[2], FUENTE, RAZON, intentos)
    for t in trozos:
        if t != suyo and t not in quedan:
            await DG.trozo(db, g["id"], *t[:2], json.dumps(metas[t]), t[2], FUENTE, RAZON)


async def _cierra(db: Any, venues: tuple[str, ...], desde: datetime, hasta: datetime, escribe: bool, inf: dict,
                  log: Callable[[str], None], lista: dict[str, list[datetime]] | None = None) -> None:
    """Las filas de COBERTURA de la ventana que siguen abiertas con TODOS sus minutos a 60 s (p. ej. las que dejaron asi
    dos corridas a la vez): no les queda ningun minuto que elegir, asi que ninguna escritura las cerraria. Las demas se
    quedan como estan, y se dice cuantas y por que."""
    otras: Counter = Counter()
    for g in await db.fetch(GAPS_SQL, list(venues), desde, hasta):
        if lista is not None and not set(minutos_de(g)) & set(lista.get(g["venue"], ())):
            continue
        if g["evidence_type"] not in COBERTURA:
            otras[g["venue"], g["symbol"], g["evidence_type"]] += 1
            continue
        if not (await _cuenta(db, g))[1]:
            continue
        if escribe:
            cerrado = False
            async with db.transaction():
                await db.execute(OF.HORA_CERROJO)
                for ahora in await _filas(db, g["venue"], g["symbol"], g["start_ts"], g["end_ts"]):
                    k, completo = await _cuenta(db, ahora)
                    if completo and ahora["trozos"] and ahora["id"] != _de_quien(g):    # sin trozo abierto: lo que le faltaba lo decia otra
                        await _anota(db, ahora, k, True)
                    if ahora["id"] == _de_quien(g):
                        cerrado = completo or any([(await _cuenta(db, f))[1] for f in ahora["trozos"] if f["id"] == g["id"]])
                        if cerrado:
                            await _anota(db, ahora, k, completo)
            if not cerrado:        # entre tanto el vivo la alargo u otra corrida la cerro
                continue
        inf["cerrados"].append(g["id"])
        log(f"{g['venue']} {g['symbol']}: el hueco {g['id']} ({g['start_ts'].isoformat()} .. {g['end_ts'].isoformat()}) "
            f"{'se cierra' if escribe else 'se cerraria'}, todos sus minutos tienen ya 60 s")
    for (venue, activo, tipo), n in sorted(otras.items()):
        motivo = ABIERTO.get(tipo, "no se sabe que perdio")
        inf["abiertos"][f"{venue}/{activo} {tipo}: {motivo}"] = n
        log(f"{venue} {activo}: {n} huecos {tipo} siguen abiertos, {motivo}")


async def _rechaza(db: Any, venue: str, activo: str, minutos: list[datetime], e: Invalido, escribe: bool,
                   inf: dict) -> None:
    """Un fichero que no vale: los `minutos` que dependian de el se quedan como estaban, y las filas de COBERTURA que los
    cubren siguen abiertas con el motivo, por dia, en recovery_metadata.repone.rechazos."""
    inf["invalidos"].append(f"{venue} {activo}: {e}")
    if not escribe:
        return
    async with db.transaction():
        await db.execute(OF.HORA_CERROJO)
        for g in await _filas(db, venue, activo, minutos[0], minutos[-1] + MINUTO):
            if set(minutos_de(g)) & set(minutos):
                k, completo = await _cuenta(db, g)
                k["rechazos"] = {**k.get("rechazos", {}), e.dia: e.motivo}
                k["fuente"] = _fuente(venue, k)
                if not completo:
                    await _anota(db, g, k, False)


@dataclass(frozen=True)
class Podado:
    """Lo que hace falta para reponer un minuto de una hora podada (app.orderflow_poda): lo que le faltaba a la hora de su venue. Se mira antes de
    tomar los cerrojos, porque puede leer la fuente; `hora`: la huella de esa hora entonces."""
    faltaban: dict[Decimal, list] | None
    hora: str


async def _juzga(db: Any, venue: str, activo: str, m: datetime, acc: Acum, umbral: Decimal,
                 copia: Copia | None = None, podado: Podado | None = None) -> tuple[list[tuple] | None, str | None]:
    """Si un minuto se puede escribir: (las grandes que faltan, None); (None, motivo) si la fuente no contiene lo oido en vivo;
    (None, None) si ya tiene 60 s. Lo mismo en el ensayo que, bajo el cerrojo, al escribir."""
    cob = next((f for f in await db.fetch(COB_SQL, [venue], m, m + MINUTO) if f["symbol"] == activo), None)
    if cob and cob["segundos"] >= 60:
        return None, None
    if copia and (await _huellas(db, venue, [(activo, m)], copia.podadas))[activo, m] != copia.huellas[activo, m]:
        raise Cambio
    if podado or cob and cob["operaciones"]:
        falta = _sobra(acc, await guardado_de(db, venue, activo, m), venue)
        if falta:
            return None, f"la fuente trae MENOS que el vivo ({falta})"
    if podado and podado.faltaban is None:
        return None, ("ya no tiene celdas y lo que le falta no va seguido: no se sabe en que niveles estaba lo que se oyo, y la hora de su venue "
                      "(orderflow_celda_hora) se quedaria a medias")
    if venue in SIN_CUENTA:                    # ninguna grande nueva: las de la fuente no son las que el vivo habria visto
        return [], None
    grandes, falta = _casa_grandes(acc.grandes, await db.fetch(GRANDES_LEE_SQL, venue, activo, m), umbral)
    return (None, f"las grandes no cuadran ({falta})") if falta else (grandes, None)


async def _oido(db: Any, venue: str, activo: str, m: datetime) -> list[list]:
    """La marca de un minuto cuya cuenta va a ser ajena, con lo que el vivo oyo de el: su cuenta se pisa con la de la fuente."""
    cob = next((f for f in await db.fetch(COB_SQL, [venue], m, m + MINUTO) if f["symbol"] == activo), None)
    if not cob or not (cob["segundos"] or cob["operaciones"]):
        return _cuenta_ajena({m: []})
    oido = (await guardado_de(db, venue, activo, m)).suma()
    return _cuenta_ajena({m: [cob["segundos"], cob["operaciones"], str(oido[2] + oido[3])]})


async def _pon_ordenes(db: Any, venue: str, activo: str, m: datetime, acc: Acum) -> bool:
    """Las ordenes del minuto, de las ejecuciones de la fuente, como las suma el servicio de la cinta (SUMA_ORDEN_SQL). En OKX tambien: las
    que el vivo junta en un mensaje son de un mismo milisegundo y lado, y su suma es la misma. False si su hora no esta sumada: el
    servicio la sumaria despues desde la cinta, que no las tiene, o ya la dio por perdida y nadie la lee."""
    await db.execute(OF.ORDEN_CERROJO)
    if not await db.fetch(ORDEN_HECHA_SQL, activo, m):
        return False
    tipo = OF.tipo_venue(venue)
    suelo = OF.suelos_efectivos({(f["symbol"], f["tipo"]): f["usd"] for f in await db.fetch(OF.UMBRAL_GRANDE_SQL)})[activo, tipo]
    filas = []
    for (ts_ms, compra), (usd, base, trozos) in sorted(acc.ordenes.items()):
        if usd >= suelo:
            ts = (OF.EPOCH + timedelta(milliseconds=ts_ms)).isoformat()
            filas.append({"ts": ts, "venue": venue, "symbol": activo, "compra": compra, "tipo": tipo, "usd": str(usd), "base": str(base),
                          "trozos": trozos, "ts_ultimo": ts, "suelo_usd": str(suelo)})
    await OF.pon_ordenes(db, activo, m, venue, json.dumps(filas))
    return True


async def _escribe_minuto(db: Any, venue: str, activo: str, m: datetime, acc: Acum, umbral: Decimal,
                          copia: Copia | None = None, sin_ordenes: list[Clave] | None = None,
                          podado: Podado | None = None) -> tuple[int | None, str | None]:
    """UN minuto en su transaccion: el cerrojo PRIMERO y, con el tomado, lo que decide si se escribe y como quedan las
    filas de COBERTURA. Un minuto puede estar en varias (una desconexion dentro de una parada): se anotan todas, se
    cierran las que queden completas y se parten las que queden a medias; si ademas esta en una de otro tipo, esa no se toca. Devuelve (grandes nuevas, None) si
    lo escribe; (None, motivo) si la fuente no contiene lo oido en vivo; (None, None) si otra corrida ya lo cubrio. En los
    dos ultimos no toca nada. Con `copia`, lo que va a cambiar tiene que estar en ella como esta ahora (si no: Cambio, y la
    transaccion se deshace), y lo que deja se apunta justo antes de confirmar. `sin_ordenes`: donde se apunta si no se pusieron.
    `podado`: su hora ya no se puede volver a sumar. Si la poda paso entre tanto, o su hora no es la de entonces: Cambio."""
    async with db.transaction():
        await db.execute(OF.HORA_CERROJO)
        await db.execute(OP.PODA_CELDA_CERROJO)
        if await OP.hora_podada(db, activo, m) != (podado is not None) or copia and podado and (activo, m) not in copia.podadas:
            raise Cambio
        if podado and await db.fetchval(HUELLA_HORA_SQL, activo, m, venue) != podado.hora:
            raise Cambio
        grandes, falta = await _juzga(db, venue, activo, m, acc, umbral, copia, podado)
        if grandes is None:
            return None, falta
        ajena = await _oido(db, venue, activo, m) if venue in SIN_CUENTA else []
        if podado:
            tenia = (await guardado_de(db, venue, activo, m)).filas
            await OF.repone_podado(db, activo, m, venue, _suma(acc.celdas.values()), acc.ops, grandes, podado.faltaban or {},
                                   acc.celdas if tenia else None)
        else:
            await OF.repone_minuto(db, activo, m, venue, acc.celdas, acc.ops, grandes)
        ordenes = await _pon_ordenes(db, venue, activo, m, acc)
        filas = await _filas(db, venue, activo, m, m + MINUTO)
        if copia and not {g["id"] for g in filas} <= copia.huecos:
            raise Cambio
        for g in filas:
            if acc.de_otra:
                k, clave = _json(g["recovery_metadata"]).get("repone") or {}, OTRA[venue][0]
                suyos = [*k.get(clave, []), [m.isoformat(), (m + MINUTO).isoformat()]]
                g = {**g, "recovery_metadata": {"repone": {**k, clave: suyos}}}
            if ajena:
                k = _json(g["recovery_metadata"]).get("repone") or {}
                g = {**g, "recovery_metadata": {"repone": {**k, "cuenta_ajena": [*k.get("cuenta_ajena", []), *ajena],
                                                           "ficheros": {**k.get("ficheros", {}), **acc.origen}}}}
            k, completo = await _cuenta(db, g)
            await _anota(db, g, k, completo)
        if not filas:
            meta = {"fuente": OTRA[venue][1] if acc.de_otra else DOC[venue], "venue": venue, "minuto": m.isoformat(), "minutos": 1,
                    "repuestos": 1, "operaciones": acc.ops}
            if ajena:
                meta |= {"cuenta_ajena": ajena, "metodo": SIN_CUENTA[venue], "ficheros": acc.origen}
            await DG.repone_suelto(db, venue, OF.MERCADOS[venue].mercado, activo, m,
                                   f"orderflow: minuto parcial de {venue} repuesto", FUENTE, json.dumps(meta))
        if copia:
            copia.apunta(activo, m, (await _huellas(db, venue, [(activo, m)], copia.podadas))[activo, m], [g[7] for g in grandes],
                     **({"ordenes": True} if ordenes else {}),
                     **({"hora": await db.fetchval(HUELLA_HORA_SQL, activo, m, venue)} if podado else {}))
    if not ordenes and sin_ordenes is not None:
        sin_ordenes.append((activo, m))
    return len(grandes), None


def _dice(t: Tramo, escribe: bool, inf: dict, log: Callable[[str], None]) -> None:
    """La linea de un hueco: su contraste y los minutos que se escriben, los mismos en el ensayo."""
    t.dicho = True
    contraste = (f"{t.exactos} de {len(t.previos)} minutos exactos" if t.previos else
                 "el de la corrida, porque empieza con el fichero del dia")
    cuales = ", ".join(_rango(a, b) for a, b in _tramos(t.entran))
    log(f"{t}: contraste cuadra ({contraste}); se {'escriben' if escribe else 'escribirian'} {len(t.entran)} minutos"
        + (f": {cuales}" if cuales else ""))
    inf["tramos"].append(t)


async def _mira_el_siguiente(db: Any, red: Any, grupo: list[Tramo], paso: Decimal, umbral: Decimal) -> dict[datetime, str]:
    """SIN_CUENTA: el minuto que sigue a cada hueco, si se oyo entero, tambien tiene que tener el volumen de la fuente. El canal en vivo
    junta varias ejecuciones con una sola hora: si alguna fuera del otro lado del borde, al reponer el hueco se contaria dos veces, o
    ninguna. El de antes ya esta en los `previos`. El de despues de las 16:00 sale del fichero del dia siguiente.
    Si la fuente no prueba que lo da entero, no se puede mirar: {el ultimo minuto de ese hueco: por que}, y ese no se escribe."""
    sin = {}
    for t in grupo:
        m = t.minutos[-1] + MINUTO
        cob = next((f for f in await db.fetch(COB_SQL, [t.venue], m, m + MINUTO) if f["symbol"] == t.activo), None)
        if not (cob and cob["segundos"] == 60 and cob["definitivo"]) and not await db.fetchval(PODADO_ENTERO_SQL, t.venue, t.activo, m):
            continue
        try:
            acc = next(a for _, a in reconstruye(red, t.venue, t.activo, [m], paso, umbral, t.lee))
            motivo = acc.sin_probar
        except (Pendiente, Invalido) as e:
            motivo = str(e)
        if motivo:
            sin[t.minutos[-1]] = f"el que le sigue, {m:%Y-%m-%dT%H:%M}, se oyo entero y no se puede mirar: {motivo}"
        else:
            if dif := _difiere(acc, await guardado_de(db, t.venue, t.activo, m), t.venue):
                t.menos = f"en {m:%Y-%m-%dT%H:%M}, el que sigue al hueco, el volumen no es el del vivo ({dif})"
    return sin


async def _escribe(db: Any, red: Any, venue: str, activo: str, grupos: list[list[Tramo]], paso: Decimal, umbral: Decimal,
                   inf: dict, log: Callable[[str], None], escribe: bool, copias: dict[date, Copia] | None = None) -> None:
    """Los huecos de un activo, en orden, cada uno detras de su contraste. Con el primero que no lo pasa se acaba el activo. Sin
    `escribe`, el ensayo: lo mismo, sin escribir."""
    ajenos = 0
    for i, grupo in enumerate(grupos):
        faltan = {m: t for t in grupo for m in t.minutos}
        previos: dict[datetime, list[Tramo]] = {}
        for t in grupo:
            for m in t.previos:
                previos.setdefault(m, []).append(t)
        try:
            sin_borde = await _mira_el_siguiente(db, red, grupo, paso, umbral) if venue in SIN_CUENTA else {}
            for m, acc in reconstruye(red, venue, activo, sorted(faltan.keys() | previos.keys()), paso, umbral, grupo[0].lee):
                if m in previos:
                    g = await guardado_de(db, venue, activo, m)
                    for t in previos[m]:
                        t.prueba(m, acc, g)
                if m not in faltan:
                    continue
                t = faltan[m]
                if m == t.minutos[0] and (motivo := t.motivo()):
                    if t.sin_probar and not t.menos:         # con la fuente entera podria salir exacto
                        raise Pendiente(f"sin contraste, {motivo}, y no todos se pudieron probar: {t.sin_probar}")
                    resto = len(faltan) + sum(len(x.minutos) for g in grupos[i + 1:] for x in g)
                    inf["cuenta"]["fallidos"] += resto
                    inf["menos"].append(f"{t}: {motivo}")
                    log(f"{t}: contraste NO CUADRA, {motivo}; NO se escribe, ni lo que le sigue: {resto} minutos")
                    inf["tramos"].append(t)
                    return
                del faltan[m]
                try:
                    sin = acc.sin_probar or sin_borde.get(m)
                    podado = None
                    if not sin and await OP.hora_podada(db, activo, m):
                        hora = await db.fetchval(HUELLA_HORA_SQL, activo, m, venue)
                        podado = Podado(await _faltaban(db, red, venue, activo, m, acc, paso, grupo[0].lee), hora)
                    if sin:
                        _aplaza(inf, log, venue, activo, [m], f"sin probar que este entero: {sin}")
                        grandes, falta = None, None
                    elif escribe:
                        grandes, falta = await _escribe_minuto(db, venue, activo, m, acc, umbral, copias[m.date()] if copias else None,
                                                               inf["sin_ordenes"], **({"podado": podado} if podado else {}))
                    else:
                        nuevas, falta = await _juzga(db, venue, activo, m, acc, umbral, podado=podado)
                        grandes = None if nuevas is None else len(nuevas)
                except Cambio:
                    _aplaza(inf, log, venue, activo, [m], "ha cambiado despues de la copia")
                else:
                    if falta:
                        inf["cuenta"]["fallidos"] += 1
                        inf["menos"].append(f"{venue} {activo} {m.isoformat()}: {falta}")
                        log(f"{venue} {activo} {m.isoformat()}: {falta}; NO se escribe")
                    elif grandes is None:
                        ajenos += not sin
                    else:
                        t.entran.append(m)
                        if acc.por_vela:
                            log(f"{venue} {activo} {m.isoformat()}: probado por la vela publicada: {acc.por_vela}")
                        inf["cuenta"]["hechos" if escribe else "por_escribir"] += 1
                        if escribe:
                            inf["minutos"].append({"venue": venue, "activo": activo, "ts": m.isoformat(),
                                                   "operaciones": acc.ops, "grandes": grandes, "escrito": True})
                            if len(inf["minutos"]) % 60 == 0:
                                log(f"{venue} {activo}: repuesto hasta {m.isoformat()} ({acc.ops} operaciones en ese minuto)")
                if m == t.minutos[-1]:
                    _dice(t, escribe, inf, log)
        except Pendiente as p:                       # lo escrito de este grupo queda; lo que falta, para otra corrida
            for t in grupo:
                if t.entran and not t.dicho:
                    _dice(t, escribe, inf, log)
            if faltan:
                _aplaza(inf, log, venue, activo, sorted(faltan), p.segun([m for t in grupo for m in t.minutos]))
        except Invalido as e:
            suyos = sorted(faltan)
            inf["cuenta"]["fallidos"] += len(suyos)
            log(f"{venue} {activo}: {e}; NO se repone ninguno de sus {len(suyos)} minutos")
            await _rechaza(db, venue, activo, suyos, e, escribe, inf)
    if ajenos:
        log(f"{venue} {activo}: {ajenos} minutos los cubrio otra corrida entre tanto; no se tocan")


def codigo(inf: dict) -> int:
    if any(not c["cuadra"] for c in inf["contraste"].values()) or inf["menos"] or inf["invalidos"]:
        return 1
    return 2 if inf["pendientes"] else 0


def resumen(inf: dict) -> str:
    """La ultima linea de la salida: que paso con los minutos elegidos."""
    c = inf["cuenta"]
    ensayo = "" if inf["escribe"] else f"ensayo, no se escribe ({c['por_escribir']} minutos listos para --escribe): "
    return f"{ensayo}minutos hechos {c['hechos']}, pendientes {c['pendientes']}, fallidos {c['fallidos']}"


HORA = re.compile(r"\d{4}-\d\d-\d\dT\d\d", re.ASCII)


def _momento(texto: str) -> datetime:
    t = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


@contextlib.asynccontextmanager
async def _conexion(dsn: str | None) -> AsyncIterator[Any]:
    import asyncpg

    if not dsn:
        from app.config import get_settings

        dsn = get_settings().pg_dsn
    # El guion que la abre dice su nombre a la base: sin el, K77 la toma por una del pool que perdio su configuracion (CTR1-N1).
    conn = await asyncpg.connect(dsn, server_settings={"application_name": Path(sys.argv[0]).stem or "orderflow_repone"})
    try:
        await conn.execute("SET TIME ZONE 'UTC'")
        yield conn
    finally:
        await conn.close()


async def _main_deshace(args: argparse.Namespace) -> int:
    async with _conexion(args.dsn) as conn:
        try:
            return (await deshace(conn, args.deshace, escribe=args.escribe))[1]
        except NoDeshace as e:
            print(f"NO se deshace: {e}")
            return 1


async def _main_parte(args: argparse.Namespace) -> int:
    copias = Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS) if args.escribe else None
    async with _conexion(args.dsn) as conn:
        try:
            cuenta = await (ordenes(conn, escribe=args.escribe, copias=copias) if args.ordenes else
                            parte(conn, args.venue or OF.VENUES_CELDA, escribe=args.escribe, copias=copias))
        except SinCopia as e:
            print(f"NO se escribe: {e}")
            return 1
    print(json.dumps(cuenta))
    return 0


async def _main(args: argparse.Namespace) -> int:
    async with _conexion(args.dsn) as conn:
        try:
            venues = args.venue or OF.VENUES_CELDA
            copias = Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS) if args.escribe else None
            if getattr(args, "grandes", False):
                c = await repone_grandes(conn, Red(), venues, _momento(args.desde), _momento(args.hasta), escribe=args.escribe, copias=copias)
                print(("" if args.escribe else "ensayo, no se escribe: ") + f"minutos comparados {c['minutos']}, con las celdas enteras y sin "
                      f"todas sus grandes {c['sin_grandes']}, grandes que faltan {c['faltan']}, escritas {c['escritas']}, pendientes "
                      f"{c['pendientes']}, fallidos {c['fallidos']}")
                return 1 if c["fallidos"] else 2 if c["pendientes"] else 0
            lista = None
            if getattr(args, "lista", None):
                lista = abre_lista(args)
                ms = [m for suyos in lista.values() for m in suyos]
                venues, args.desde, args.hasta = tuple(lista), min(ms).isoformat(), (max(ms) + MINUTO).isoformat()
            n = args.contraste if args.contraste is not None else 5
            inf = await repone(conn, Red(), venues, _momento(args.desde), _momento(args.hasta), contraste_n=n, escribe=args.escribe,
                               copias=copias, por_horas=any(map(HORA.fullmatch, (args.desde, args.hasta))),
                               **({"lista": lista} if lista else {}))
        except MalaLista as e:
            print(f"la lista no vale, no se hace nada: {e}")
            return 1
        except SinCopia as e:
            print(f"NO se escribe: {e}")
            return 1
    hechos: dict[str, int] = {}
    for m in inf["minutos"]:
        hechos[m["venue"]] = hechos.get(m["venue"], 0) + 1
    print(json.dumps({"elegidos": inf["elegidos"], "repuestos": hechos, "pendientes": inf["pendientes"],
                      "cerrados": len(inf["cerrados"]), "abiertos": inf["abiertos"], "invalidos": inf["invalidos"],
                      "contraste": {v: {"cuadra": c["cuadra"], "minutos": c["minutos"]}
                                    for v, c in inf["contraste"].items()}}, indent=1))
    print(resumen(inf))
    return codigo(inf)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dsn", help="por defecto el del servicio: app.config.get_settings().pg_dsn (su EnvironmentFile)")
    ap.add_argument("--desde", help="AAAA-MM-DD, o AAAA-MM-DDTHH (UTC, hora entera); entra")
    ap.add_argument("--hasta", help="igual; no entra")
    ap.add_argument("--venue", action="append", choices=sorted(OF.VENUES_CELDA), help="uno o varios; por defecto los nueve")
    ap.add_argument("--contraste", type=int, metavar="N")
    ap.add_argument("--escribe", action="store_true")
    ap.add_argument("--lista", type=Path, metavar="FICHERO", help="solo esos minutos: venue<tab>AAAA-MM-DDTHH:MM, uno por linea")
    ap.add_argument("--sha256", help="con --lista: la huella que tiene que tener ese fichero")
    ap.add_argument("--grandes", action="store_true", help="solo las grandes que faltan en minutos con sus celdas enteras")
    ap.add_argument("--deshace", type=Path, metavar="COPIA", help="la copia .jsonl.gz de un dia que dejo --escribe")
    ap.add_argument("--parte", action="store_true", help="parte los huecos repuestos a medias que siguen enteros; no baja nada")
    ap.add_argument("--ordenes", action="store_true", help="da por perdidas las horas repuestas sin sus ordenes; no baja nada")
    TR.argumento(ap)
    args = ap.parse_args()
    TR.instala(args.techo)
    try:
        with una_orden(de_la_orden(args), "repone-cinta"):
            return _corre(ap, args)
    except Ocupada as e:
        print(e)
        return 1


def _corre(ap: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    if args.ordenes:
        if args.desde or args.hasta or args.venue or args.contraste is not None or args.lista or args.grandes or args.deshace or args.parte:
            ap.error("--ordenes solo admite --escribe: busca en todas las horas")
        return asyncio.run(_main_parte(args))
    if args.deshace:
        if args.desde or args.hasta or args.venue or args.parte or args.lista or args.grandes:
            ap.error("--deshace va solo: el dia y el venue los dice la copia")
        return asyncio.run(_main_deshace(args))
    if args.parte:
        if args.desde or args.hasta or args.contraste is not None or args.lista or args.grandes:
            ap.error("--parte solo admite --venue y --escribe: busca en todas las filas")
        return asyncio.run(_main_parte(args))
    if args.lista:
        if args.desde or args.hasta or args.venue or args.grandes:
            ap.error("--lista va sola: los venues y los minutos los dice ella")
        return asyncio.run(_main(args))
    if not (args.desde and args.hasta):
        ap.error("faltan --desde y --hasta")
    return asyncio.run(_main(args))


if __name__ == "__main__":
    sys.exit(main())

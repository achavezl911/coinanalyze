# Impacto · `app/bot/vigia.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

48 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_desde`](#-desde) | 229 | 0 | **0** | 2 ↑ | **0** |
| [`_disco`](#-disco) | 424 | 0 | **0** | 2 ↑ | **0** |
| [`_dura`](#-dura) | 882 | 0 | **0** | 2 ↑ | **0** |
| [`_entero`](#-entero) | 196 | 0 | **0** | 2 ↑ | **0** |
| [`_guarda`](#-guarda) | 1088 | 0 | **0** | 2 ↑ | **0** |
| [`_hora`](#-hora) | 495 | 0 | **0** | 2 ↑ | **0** |
| [`_memoria`](#-memoria) | 803 | 0 | **0** | 2 ↑ | **0** |
| [`_muestras`](#-muestras) | 204 | 0 | **0** | 2 ↑ | **0** |
| [`_nodo`](#-nodo) | 450 | 0 | **0** | 2 ↑ | **0** |
| [`_ojos`](#-ojos) | 288 | 0 | **0** | 2 ↑ | **0** |
| [`_racha_proveedor`](#-racha-proveedor) | 235 | 0 | **0** | 2 ↑ | **0** |
| [`_recupera`](#-recupera) | 373 | 0 | **0** | 2 ↑ | **0** |
| [`_systemctl_show`](#-systemctl-show) | 601 | 0 | **0** | 2 ↑ | **0** |
| [`apunta_disco`](#apunta-disco) | 400 | 0 | **0** | 2 ↑ | **0** |
| [`avisos_fuentes`](#avisos-fuentes) | 887 | 0 | **0** | 2 ↑ | **0** |
| [`desde_fuentes`](#desde-fuentes) | 816 | 0 | **0** | 2 ↑ | **0** |
| [`disco_raiz`](#disco-raiz) | 687 | 0 | **0** | 2 ↑ | **0** |
| [`en_la_base`](#en-la-base) | 1096 | 0 | **0** | 2 ↑ | **0** |
| [`escribe_estado`](#escribe-estado) | 594 | 0 | **0** | 2 ↑ | **0** |
| [`inciertos`](#inciertos) | 360 | 0 | **0** | 2 ↑ | **0** |
| [`juicio_respaldo`](#juicio-respaldo) | 502 | 0 | **0** | 2 ↑ | **0** |
| [`lee_arranque`](#lee-arranque) | 784 | 0 | **0** | 2 ↑ | **0** |
| [`lee_despliegue`](#lee-despliegue) | 733 | 0 | **0** | 2 ↑ | **0** |
| [`lee_estado`](#lee-estado) | 582 | 0 | **0** | 2 ↑ | **0** |
| [`lee_meminfo`](#lee-meminfo) | 722 | 0 | **0** | 2 ↑ | **0** |
| [`lee_nodo`](#lee-nodo) | 619 | 0 | **0** | 2 ↑ | **0** |
| [`lee_ojos`](#lee-ojos) | 746 | 0 | **0** | 2 ↑ | **0** |
| [`lee_recupera`](#lee-recupera) | 677 | 0 | **0** | 2 ↑ | **0** |
| [`lee_serie`](#lee-serie) | 643 | 0 | **0** | 2 ↑ | **0** |
| [`linea_diario`](#linea-diario) | 1120 | 0 | **0** | 2 ↑ | **0** |
| [`mensajes`](#mensajes) | 570 | 0 | **0** | 2 ↑ | **0** |
| [`mide_disco`](#mide-disco) | 661 | 0 | **0** | 2 ↑ | **0** |
| [`mira_fuentes`](#mira-fuentes) | 937 | 0 | **0** | 2 ↑ | **0** |
| [`pasada`](#pasada) | 960 | 0 | **2** | 2 | **2** |
| [`pregunta_api`](#pregunta-api) | 696 | 0 | **0** | 2 ↑ | **0** |
| [`principal`](#principal) | 1108 | 0 | **0** | 2 ↑ | **0** |
| [`problemas`](#problemas) | 133 | 0 | **0** | 2 ↑ | **0** |
| [`recuerda`](#recuerda) | 250 | 0 | **0** | 2 ↑ | **0** |
| [`recuerda_nodo`](#recuerda-nodo) | 441 | 0 | **0** | 2 ↑ | **0** |
| [`repite`](#repite) | 365 | 0 | **0** | 2 ↑ | **0** |
| [`sigue_fuentes`](#sigue-fuentes) | 821 | 0 | **0** | 2 ↑ | **0** |
| [`sin_juzgar`](#sin-juzgar) | 541 | 0 | **0** | 2 ↑ | **0** |
| [`sin_leer`](#sin-leer) | 520 | 0 | **0** | 2 ↑ | **0** |
| [`sin_leer_ojos`](#sin-leer-ojos) | 336 | 0 | **0** | 2 ↑ | **0** |
| [`tapados_por`](#tapados-por) | 929 | 0 | **0** | 2 ↑ | **0** |
| [`transicion`](#transicion) | 555 | 0 | **0** | 2 ↑ | **0** |
| [`unidad_bot`](#unidad-bot) | 610 | 0 | **0** | 2 ↑ | **0** |
| [`unidad_respaldo`](#unidad-respaldo) | 614 | 0 | **0** | 2 ↑ | **0** |

## _desde

`app/bot/vigia.py:229` · clave completa `app.bot.vigia._desde`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _disco

`app/bot/vigia.py:424` · clave completa `app.bot.vigia._disco`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _dura

`app/bot/vigia.py:882` · clave completa `app.bot.vigia._dura`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _entero

`app/bot/vigia.py:196` · clave completa `app.bot.vigia._entero`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 8 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _guarda

`app/bot/vigia.py:1088` · clave completa `app.bot.vigia._guarda`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _hora

`app/bot/vigia.py:495` · clave completa `app.bot.vigia._hora`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 22 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _memoria

`app/bot/vigia.py:803` · clave completa `app.bot.vigia._memoria`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _muestras

`app/bot/vigia.py:204` · clave completa `app.bot.vigia._muestras`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _nodo

`app/bot/vigia.py:450` · clave completa `app.bot.vigia._nodo`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _ojos

`app/bot/vigia.py:288` · clave completa `app.bot.vigia._ojos`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _racha_proveedor

`app/bot/vigia.py:235` · clave completa `app.bot.vigia._racha_proveedor`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _recupera

`app/bot/vigia.py:373` · clave completa `app.bot.vigia._recupera`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _systemctl_show

`app/bot/vigia.py:601` · clave completa `app.bot.vigia._systemctl_show`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 5 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## apunta_disco

`app/bot/vigia.py:400` · clave completa `app.bot.vigia.apunta_disco`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## avisos_fuentes

`app/bot/vigia.py:887` · clave completa `app.bot.vigia.avisos_fuentes`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## desde_fuentes

`app/bot/vigia.py:816` · clave completa `app.bot.vigia.desde_fuentes`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## disco_raiz

`app/bot/vigia.py:687` · clave completa `app.bot.vigia.disco_raiz`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## en_la_base

`app/bot/vigia.py:1096` · clave completa `app.bot.vigia.en_la_base`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## escribe_estado

`app/bot/vigia.py:594` · clave completa `app.bot.vigia.escribe_estado`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## inciertos

`app/bot/vigia.py:360` · clave completa `app.bot.vigia.inciertos`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## juicio_respaldo

`app/bot/vigia.py:502` · clave completa `app.bot.vigia.juicio_respaldo`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_arranque

`app/bot/vigia.py:784` · clave completa `app.bot.vigia.lee_arranque`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_despliegue

`app/bot/vigia.py:733` · clave completa `app.bot.vigia.lee_despliegue`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_estado

`app/bot/vigia.py:582` · clave completa `app.bot.vigia.lee_estado`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_meminfo

`app/bot/vigia.py:722` · clave completa `app.bot.vigia.lee_meminfo`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_nodo

`app/bot/vigia.py:619` · clave completa `app.bot.vigia.lee_nodo`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_ojos

`app/bot/vigia.py:746` · clave completa `app.bot.vigia.lee_ojos`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_recupera

`app/bot/vigia.py:677` · clave completa `app.bot.vigia.lee_recupera`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_serie

`app/bot/vigia.py:643` · clave completa `app.bot.vigia.lee_serie`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## linea_diario

`app/bot/vigia.py:1120` · clave completa `app.bot.vigia.linea_diario`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## mensajes

`app/bot/vigia.py:570` · clave completa `app.bot.vigia.mensajes`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## mide_disco

`app/bot/vigia.py:661` · clave completa `app.bot.vigia.mide_disco`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## mira_fuentes

`app/bot/vigia.py:937` · clave completa `app.bot.vigia.mira_fuentes`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pasada

`app/bot/vigia.py:960` · clave completa `app.bot.vigia.pasada`

**Radio exacto: 2 rutas** de 105 · **cota superior: 2** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 2 rutas · **exacto**

Escribe **ella misma**: `bot_estado`, `bot_evento`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

### Por tabla · k<=2 — 2 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pregunta_api

`app/bot/vigia.py:696` · clave completa `app.bot.vigia.pregunta_api`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## principal

`app/bot/vigia.py:1108` · clave completa `app.bot.vigia.principal`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## problemas

`app/bot/vigia.py:133` · clave completa `app.bot.vigia.problemas`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## recuerda

`app/bot/vigia.py:250` · clave completa `app.bot.vigia.recuerda`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## recuerda_nodo

`app/bot/vigia.py:441` · clave completa `app.bot.vigia.recuerda_nodo`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## repite

`app/bot/vigia.py:365` · clave completa `app.bot.vigia.repite`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sigue_fuentes

`app/bot/vigia.py:821` · clave completa `app.bot.vigia.sigue_fuentes`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sin_juzgar

`app/bot/vigia.py:541` · clave completa `app.bot.vigia.sin_juzgar`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sin_leer

`app/bot/vigia.py:520` · clave completa `app.bot.vigia.sin_leer`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sin_leer_ojos

`app/bot/vigia.py:336` · clave completa `app.bot.vigia.sin_leer_ojos`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## tapados_por

`app/bot/vigia.py:929` · clave completa `app.bot.vigia.tapados_por`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## transicion

`app/bot/vigia.py:555` · clave completa `app.bot.vigia.transicion`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evento` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## unidad_bot

`app/bot/vigia.py:610` · clave completa `app.bot.vigia.unidad_bot`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## unidad_respaldo

`app/bot/vigia.py:614` · clave completa `app.bot.vigia.unidad_respaldo`

**Radio exacto: 0 rutas** de 105 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.vigia.pasada`
- `bot_evento` — la escribe `app.bot.vigia.pasada`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


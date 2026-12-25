# Impacto · `app/bot/vigia.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

52 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_cinta`](#-cinta) | 435 | 0 | **0** | 2 ↑ | **0** |
| [`_cinta_de_ahora`](#-cinta-de-ahora) | 429 | 0 | **0** | 2 ↑ | **0** |
| [`_desde`](#-desde) | 260 | 0 | **0** | 2 ↑ | **0** |
| [`_disco`](#-disco) | 490 | 0 | **0** | 2 ↑ | **0** |
| [`_dura`](#-dura) | 1082 | 0 | **0** | 2 ↑ | **0** |
| [`_entero`](#-entero) | 227 | 0 | **0** | 2 ↑ | **0** |
| [`_guarda`](#-guarda) | 1293 | 0 | **0** | 2 ↑ | **0** |
| [`_hora`](#-hora) | 623 | 0 | **0** | 2 ↑ | **0** |
| [`_memoria`](#-memoria) | 983 | 0 | **0** | 2 ↑ | **0** |
| [`_muestras`](#-muestras) | 235 | 0 | **0** | 2 ↑ | **0** |
| [`_nodo`](#-nodo) | 576 | 0 | **0** | 2 ↑ | **0** |
| [`_ojos`](#-ojos) | 322 | 0 | **0** | 2 ↑ | **0** |
| [`_racha_proveedor`](#-racha-proveedor) | 266 | 0 | **0** | 2 ↑ | **0** |
| [`_recupera`](#-recupera) | 413 | 0 | **0** | 2 ↑ | **0** |
| [`_systemctl_show`](#-systemctl-show) | 734 | 0 | **0** | 2 ↑ | **0** |
| [`apunta_disco`](#apunta-disco) | 466 | 0 | **0** | 2 ↑ | **0** |
| [`avisos_fuentes`](#avisos-fuentes) | 1087 | 0 | **0** | 2 ↑ | **0** |
| [`desde_fuentes`](#desde-fuentes) | 996 | 0 | **0** | 2 ↑ | **0** |
| [`disco_raiz`](#disco-raiz) | 849 | 0 | **0** | 2 ↑ | **0** |
| [`en_la_base`](#en-la-base) | 1301 | 0 | **0** | 2 ↑ | **0** |
| [`escribe_estado`](#escribe-estado) | 727 | 0 | **0** | 2 ↑ | **0** |
| [`inciertos`](#inciertos) | 400 | 0 | **0** | 2 ↑ | **0** |
| [`juicio_respaldo`](#juicio-respaldo) | 630 | 0 | **0** | 2 ↑ | **0** |
| [`lee_arranque`](#lee-arranque) | 964 | 0 | **0** | 2 ↑ | **0** |
| [`lee_cinta`](#lee-cinta) | 827 | 0 | **0** | 2 ↑ | **0** |
| [`lee_despliegue`](#lee-despliegue) | 895 | 0 | **0** | 2 ↑ | **0** |
| [`lee_estado`](#lee-estado) | 715 | 0 | **0** | 2 ↑ | **0** |
| [`lee_meminfo`](#lee-meminfo) | 884 | 0 | **0** | 2 ↑ | **0** |
| [`lee_nodo`](#lee-nodo) | 752 | 0 | **0** | 2 ↑ | **0** |
| [`lee_ojos`](#lee-ojos) | 909 | 0 | **0** | 2 ↑ | **0** |
| [`lee_recupera`](#lee-recupera) | 817 | 0 | **0** | 2 ↑ | **0** |
| [`lee_serie`](#lee-serie) | 783 | 0 | **0** | 2 ↑ | **0** |
| [`linea_diario`](#linea-diario) | 1326 | 0 | **0** | 2 ↑ | **0** |
| [`mensajes`](#mensajes) | 703 | 0 | **0** | 2 ↑ | **0** |
| [`mide_disco`](#mide-disco) | 801 | 0 | **0** | 2 ↑ | **0** |
| [`mira_fuentes`](#mira-fuentes) | 1137 | 0 | **0** | 2 ↑ | **0** |
| [`pasada`](#pasada) | 1161 | 0 | **2** | 2 | **2** |
| [`pregunta_api`](#pregunta-api) | 858 | 0 | **0** | 2 ↑ | **0** |
| [`principal`](#principal) | 1313 | 0 | **0** | 2 ↑ | **0** |
| [`problemas`](#problemas) | 154 | 0 | **0** | 2 ↑ | **0** |
| [`recuerda`](#recuerda) | 284 | 0 | **0** | 2 ↑ | **0** |
| [`recuerda_nodo`](#recuerda-nodo) | 507 | 0 | **0** | 2 ↑ | **0** |
| [`reparte_externo`](#reparte-externo) | 521 | 0 | **0** | 2 ↑ | **0** |
| [`repite`](#repite) | 405 | 0 | **0** | 2 ↑ | **0** |
| [`sigue_fuentes`](#sigue-fuentes) | 1001 | 0 | **0** | 2 ↑ | **0** |
| [`sin_juzgar`](#sin-juzgar) | 674 | 0 | **0** | 2 ↑ | **0** |
| [`sin_leer`](#sin-leer) | 648 | 0 | **0** | 2 ↑ | **0** |
| [`sin_leer_ojos`](#sin-leer-ojos) | 374 | 0 | **0** | 2 ↑ | **0** |
| [`tapados_por`](#tapados-por) | 1129 | 0 | **0** | 2 ↑ | **0** |
| [`transicion`](#transicion) | 688 | 0 | **0** | 2 ↑ | **0** |
| [`unidad_bot`](#unidad-bot) | 743 | 0 | **0** | 2 ↑ | **0** |
| [`unidad_respaldo`](#unidad-respaldo) | 747 | 0 | **0** | 2 ↑ | **0** |

## _cinta

`app/bot/vigia.py:435` · clave completa `app.bot.vigia._cinta`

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

## _cinta_de_ahora

`app/bot/vigia.py:429` · clave completa `app.bot.vigia._cinta_de_ahora`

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

## _desde

`app/bot/vigia.py:260` · clave completa `app.bot.vigia._desde`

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

`app/bot/vigia.py:490` · clave completa `app.bot.vigia._disco`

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

`app/bot/vigia.py:1082` · clave completa `app.bot.vigia._dura`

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

`app/bot/vigia.py:227` · clave completa `app.bot.vigia._entero`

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

<sub>k=0 es exacto. La cota k<=2 sube por 9 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _guarda

`app/bot/vigia.py:1293` · clave completa `app.bot.vigia._guarda`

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

`app/bot/vigia.py:623` · clave completa `app.bot.vigia._hora`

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

<sub>k=0 es exacto. La cota k<=2 sube por 28 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _memoria

`app/bot/vigia.py:983` · clave completa `app.bot.vigia._memoria`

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

`app/bot/vigia.py:235` · clave completa `app.bot.vigia._muestras`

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

`app/bot/vigia.py:576` · clave completa `app.bot.vigia._nodo`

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

`app/bot/vigia.py:322` · clave completa `app.bot.vigia._ojos`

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

`app/bot/vigia.py:266` · clave completa `app.bot.vigia._racha_proveedor`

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

`app/bot/vigia.py:413` · clave completa `app.bot.vigia._recupera`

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

`app/bot/vigia.py:734` · clave completa `app.bot.vigia._systemctl_show`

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

`app/bot/vigia.py:466` · clave completa `app.bot.vigia.apunta_disco`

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

`app/bot/vigia.py:1087` · clave completa `app.bot.vigia.avisos_fuentes`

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

`app/bot/vigia.py:996` · clave completa `app.bot.vigia.desde_fuentes`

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

`app/bot/vigia.py:849` · clave completa `app.bot.vigia.disco_raiz`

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

`app/bot/vigia.py:1301` · clave completa `app.bot.vigia.en_la_base`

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

`app/bot/vigia.py:727` · clave completa `app.bot.vigia.escribe_estado`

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

`app/bot/vigia.py:400` · clave completa `app.bot.vigia.inciertos`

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

`app/bot/vigia.py:630` · clave completa `app.bot.vigia.juicio_respaldo`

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

`app/bot/vigia.py:964` · clave completa `app.bot.vigia.lee_arranque`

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

## lee_cinta

`app/bot/vigia.py:827` · clave completa `app.bot.vigia.lee_cinta`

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

`app/bot/vigia.py:895` · clave completa `app.bot.vigia.lee_despliegue`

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

`app/bot/vigia.py:715` · clave completa `app.bot.vigia.lee_estado`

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

`app/bot/vigia.py:884` · clave completa `app.bot.vigia.lee_meminfo`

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

`app/bot/vigia.py:752` · clave completa `app.bot.vigia.lee_nodo`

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

`app/bot/vigia.py:909` · clave completa `app.bot.vigia.lee_ojos`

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

`app/bot/vigia.py:817` · clave completa `app.bot.vigia.lee_recupera`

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

`app/bot/vigia.py:783` · clave completa `app.bot.vigia.lee_serie`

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

`app/bot/vigia.py:1326` · clave completa `app.bot.vigia.linea_diario`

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

`app/bot/vigia.py:703` · clave completa `app.bot.vigia.mensajes`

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

`app/bot/vigia.py:801` · clave completa `app.bot.vigia.mide_disco`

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

`app/bot/vigia.py:1137` · clave completa `app.bot.vigia.mira_fuentes`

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

`app/bot/vigia.py:1161` · clave completa `app.bot.vigia.pasada`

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

`app/bot/vigia.py:858` · clave completa `app.bot.vigia.pregunta_api`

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

`app/bot/vigia.py:1313` · clave completa `app.bot.vigia.principal`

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

`app/bot/vigia.py:154` · clave completa `app.bot.vigia.problemas`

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

`app/bot/vigia.py:284` · clave completa `app.bot.vigia.recuerda`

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

`app/bot/vigia.py:507` · clave completa `app.bot.vigia.recuerda_nodo`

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

## reparte_externo

`app/bot/vigia.py:521` · clave completa `app.bot.vigia.reparte_externo`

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

`app/bot/vigia.py:405` · clave completa `app.bot.vigia.repite`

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

`app/bot/vigia.py:1001` · clave completa `app.bot.vigia.sigue_fuentes`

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

`app/bot/vigia.py:674` · clave completa `app.bot.vigia.sin_juzgar`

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

`app/bot/vigia.py:648` · clave completa `app.bot.vigia.sin_leer`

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

`app/bot/vigia.py:374` · clave completa `app.bot.vigia.sin_leer_ojos`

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

`app/bot/vigia.py:1129` · clave completa `app.bot.vigia.tapados_por`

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

`app/bot/vigia.py:688` · clave completa `app.bot.vigia.transicion`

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

`app/bot/vigia.py:743` · clave completa `app.bot.vigia.unidad_bot`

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

`app/bot/vigia.py:747` · clave completa `app.bot.vigia.unidad_respaldo`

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


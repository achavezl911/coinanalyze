# Impacto · `app/bot/servicio.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

15 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_sin_nul`](#-sin-nul) | 162 | 0 | **0** | 4 ↑ | **0** |
| [`js`](#js) | 172 | 0 | **0** | 4 ↑ | **0** |
| [`limpia`](#limpia) | 149 | 0 | **0** | 4 ↑ | **0** |
| [`cierre`](#cierre) | 1341 | 0 | **2** | 2 | **2** |
| [`correccion`](#correccion) | 1390 | 0 | **2** | 2 | **2** |
| [`evalua`](#evalua) | 1259 | 0 | **2** | 2 | **2** |
| [`latido`](#latido) | 649 | 0 | **2** | 2 | **2** |
| [`ahora_iso`](#ahora-iso) | 284 | 0 | **0** | 2 ↑ | **0** |
| [`cierres_abiertos`](#cierres-abiertos) | 322 | 0 | **0** | 2 ↑ | **0** |
| [`errores_vigentes`](#errores-vigentes) | 303 | 0 | **0** | 2 ↑ | **0** |
| [`lee_veredicto`](#lee-veredicto) | 208 | 0 | **0** | 2 ↑ | **0** |
| [`mensaje`](#mensaje) | 261 | 0 | **0** | 2 ↑ | **0** |
| [`semana_iso`](#semana-iso) | 288 | 0 | **0** | 2 ↑ | **0** |
| [`veredicto_decide`](#veredicto-decide) | 197 | 0 | **0** | 2 ↑ | **0** |
| [`_registra_cierres`](#-registra-cierres) | 1190 | 0 | **1** | 1 | **1** |

## _sin_nul

`app/bot/servicio.py:162` · clave completa `app.bot.servicio._sin_nul`

**Radio exacto: 0 rutas** de 107 · **cota superior: 4** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 4 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (4 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_crudo` — la escribe `app.bot.servicio.Bot.en_crudo`
- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`, `app.datos.bot.latido`
- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.cierre`, `app.bot.servicio.Bot.correccion`, `app.bot.servicio.Bot.evalua`
- `bot_evento` — la escribe `app.bot.servicio.Bot.evento`, `app.bot.vigia.pasada`, `app.datos.bot.evento`, `app.datos.bot.evento_vigia`
- `bot_llamada` — la escribe `app.bot.servicio.Bot.opus`
- `bot_operacion` — la escribe `app.bot.servicio.Bot._registra_cierres`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**4 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 10 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## js

`app/bot/servicio.py:172` · clave completa `app.bot.servicio.js`

**Radio exacto: 0 rutas** de 107 · **cota superior: 4** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 4 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (4 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_crudo` — la escribe `app.bot.servicio.Bot.en_crudo`
- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`, `app.datos.bot.latido`
- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.cierre`, `app.bot.servicio.Bot.correccion`, `app.bot.servicio.Bot.evalua`
- `bot_evento` — la escribe `app.bot.servicio.Bot.evento`, `app.bot.vigia.pasada`, `app.datos.bot.evento`, `app.datos.bot.evento_vigia`
- `bot_llamada` — la escribe `app.bot.servicio.Bot.opus`
- `bot_operacion` — la escribe `app.bot.servicio.Bot._registra_cierres`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**4 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 10 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## limpia

`app/bot/servicio.py:149` · clave completa `app.bot.servicio.limpia`

**Radio exacto: 0 rutas** de 107 · **cota superior: 4** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 4 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (4 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_crudo` — la escribe `app.bot.servicio.Bot.en_crudo`
- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`, `app.datos.bot.latido`
- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.cierre`, `app.bot.servicio.Bot.correccion`, `app.bot.servicio.Bot.evalua`
- `bot_evento` — la escribe `app.bot.servicio.Bot.evento`, `app.bot.vigia.pasada`, `app.datos.bot.evento`, `app.datos.bot.evento_vigia`
- `bot_llamada` — la escribe `app.bot.servicio.Bot.opus`
- `bot_operacion` — la escribe `app.bot.servicio.Bot._registra_cierres`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**4 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)
- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 19 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## cierre

`app/bot/servicio.py:1341` · clave completa `app.bot.servicio.Bot.cierre`

**Radio exacto: 2 rutas** de 107 · **cota superior: 2** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 2 rutas · **exacto**

Escribe **ella misma**: `bot_evaluacion`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

### Por tabla · k<=2 — 2 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## correccion

`app/bot/servicio.py:1390` · clave completa `app.bot.servicio.Bot.correccion`

**Radio exacto: 2 rutas** de 107 · **cota superior: 2** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 2 rutas · **exacto**

Escribe **ella misma**: `bot_evaluacion`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

### Por tabla · k<=2 — 2 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.correccion`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## evalua

`app/bot/servicio.py:1259` · clave completa `app.bot.servicio.Bot.evalua`

**Radio exacto: 2 rutas** de 107 · **cota superior: 2** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 2 rutas · **exacto**

Escribe **ella misma**: `bot_evaluacion`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

### Por tabla · k<=2 — 2 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## latido

`app/bot/servicio.py:649` · clave completa `app.bot.servicio.Bot.latido`

**Radio exacto: 2 rutas** de 107 · **cota superior: 2** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 2 rutas · **exacto**

Escribe **ella misma**: `bot_estado`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

### Por tabla · k<=2 — 2 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.datos.bot.latido`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## ahora_iso

`app/bot/servicio.py:284` · clave completa `app.bot.servicio.ahora_iso`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 10 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## cierres_abiertos

`app/bot/servicio.py:322` · clave completa `app.bot.servicio.cierres_abiertos`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.datos.bot.latido`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## errores_vigentes

`app/bot/servicio.py:303` · clave completa `app.bot.servicio.errores_vigentes`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.datos.bot.latido`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee_veredicto

`app/bot/servicio.py:208` · clave completa `app.bot.servicio.lee_veredicto`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## mensaje

`app/bot/servicio.py:261` · clave completa `app.bot.servicio.mensaje`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 7 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## semana_iso

`app/bot/servicio.py:288` · clave completa `app.bot.servicio.semana_iso`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

## veredicto_decide

`app/bot/servicio.py:197` · clave completa `app.bot.servicio.veredicto_decide`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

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

- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _registra_cierres

`app/bot/servicio.py:1190` · clave completa `app.bot.servicio.Bot._registra_cierres`

**Radio exacto: 1 rutas** de 107 · **cota superior: 1** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 1 rutas · **exacto**

Escribe **ella misma**: `bot_operacion`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)

### Por tabla · k<=2 — 1 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `bot_operacion` — la escribe `app.bot.servicio.Bot._registra_cierres`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


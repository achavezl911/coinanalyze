# Impacto · `app/bot/errores.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

3 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`limpia`](#limpia) | 27 | 0 | **0** | 2 ↑ | **0** |
| [`nombra`](#nombra) | 47 | 0 | **0** | 2 ↑ | **0** |
| [`texto_error`](#texto-error) | 35 | 0 | **0** | 2 ↑ | **0** |

## limpia

`app/bot/errores.py:27` · clave completa `app.bot.errores.limpia`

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

- `bot_crudo` — la escribe `app.bot.servicio.Bot.en_crudo`
- `bot_estado` — la escribe `app.bot.servicio.Bot.latido`, `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`, `app.datos.bot.latido`
- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.cierre`, `app.bot.servicio.Bot.correccion`, `app.bot.servicio.Bot.evalua`
- `bot_evento` — la escribe `app.bot.servicio.Bot.evento`, `app.bot.vigia.pasada`, `app.datos.bot.evento`, `app.datos.bot.evento_vigia`
- `bot_llamada` — la escribe `app.bot.servicio.Bot.opus`
- `bot_operacion` — la escribe `app.bot.servicio.Bot._registra_cierres`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 19 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## nombra

`app/bot/errores.py:47` · clave completa `app.bot.errores.nombra`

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

- `bot_crudo` — la escribe `app.bot.servicio.Bot.en_crudo`
- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`
- `bot_evento` — la escribe `app.bot.servicio.Bot.evento`, `app.bot.vigia.pasada`, `app.datos.bot.evento`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 20 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## texto_error

`app/bot/errores.py:35` · clave completa `app.bot.errores.texto_error`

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

- `bot_crudo` — la escribe `app.bot.servicio.Bot.en_crudo`
- `bot_estado` — la escribe `app.bot.vigia.pasada`, `app.datos.bot.estado_vigia`
- `bot_evaluacion` — la escribe `app.bot.servicio.Bot.evalua`
- `bot_evento` — la escribe `app.bot.servicio.Bot.evento`, `app.bot.vigia.pasada`, `app.datos.bot.evento`, `app.datos.bot.evento_vigia`

Y esas tablas las leen:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/healthz`](../rutas/api-healthz.md)
- [`/api/posicion`](../rutas/api-posicion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 22 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


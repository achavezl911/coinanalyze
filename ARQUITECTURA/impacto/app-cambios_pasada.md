# Impacto · `app/cambios_pasada.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

6 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_moneda`](#-moneda) | 362 | 0 | **1** | 1 | **1** |
| [`vuelta_segura`](#vuelta-segura) | 499 | 0 | **1** | 1 | **1** |
| [`_hasta`](#-hasta) | 526 | 0 | **0** | 1 ↑ | **0** |
| [`abre_guardado`](#abre-guardado) | 176 | 0 | **0** | 1 ↑ | **0** |
| [`motivo`](#motivo) | 252 | 0 | **0** | 1 ↑ | **0** |
| [`silencios`](#silencios) | 258 | 0 | **0** | 1 ↑ | **0** |

## _moneda

`app/cambios_pasada.py:362` · clave completa `app.cambios_pasada.Pasada._moneda`

**Radio exacto: 1 rutas** de 106 · **cota superior: 1** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 1 rutas · **exacto**

Escribe **ella misma**: `cambio`, `cambio_estado`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

### Por tabla · k<=2 — 1 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `cambio` — la escribe `app.cambios_pasada.Pasada._moneda`
- `cambio_estado` — la escribe `app.cambios_pasada.Pasada._moneda`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/cambios`](../rutas/api-cambios.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## vuelta_segura

`app/cambios_pasada.py:499` · clave completa `app.cambios_pasada.Pasada.vuelta_segura`

**Radio exacto: 1 rutas** de 106 · **cota superior: 1** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 1 rutas · **exacto**

Escribe **ella misma**: `cambio_estado`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

### Por tabla · k<=2 — 1 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `cambio_estado` — la escribe `app.cambios_pasada.Pasada.vuelta_segura`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/cambios`](../rutas/api-cambios.md)

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _hasta

`app/cambios_pasada.py:526` · clave completa `app.cambios_pasada._hasta`

**Radio exacto: 0 rutas** de 106 · **cota superior: 1** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `cambio` — la escribe `app.cambios_pasada.Pasada._moneda`
- `cambio_estado` — la escribe `app.cambios_pasada.Pasada._moneda`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/cambios`](../rutas/api-cambios.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## abre_guardado

`app/cambios_pasada.py:176` · clave completa `app.cambios_pasada.abre_guardado`

**Radio exacto: 0 rutas** de 106 · **cota superior: 1** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `cambio` — la escribe `app.cambios_pasada.Pasada._moneda`
- `cambio_estado` — la escribe `app.cambios_pasada.Pasada._moneda`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/cambios`](../rutas/api-cambios.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## motivo

`app/cambios_pasada.py:252` · clave completa `app.cambios_pasada.motivo`

**Radio exacto: 0 rutas** de 106 · **cota superior: 1** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `cambio` — la escribe `app.cambios_pasada.Pasada._moneda`
- `cambio_estado` — la escribe `app.cambios_pasada.Pasada._moneda`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/cambios`](../rutas/api-cambios.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## silencios

`app/cambios_pasada.py:258` · clave completa `app.cambios_pasada.silencios`

**Radio exacto: 0 rutas** de 106 · **cota superior: 1** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `cambio` — la escribe `app.cambios_pasada.Pasada._moneda`
- `cambio_estado` — la escribe `app.cambios_pasada.Pasada._moneda`

Y esas tablas las leen:

- [`/api/cambios`](../rutas/api-cambios.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/cambios`](../rutas/api-cambios.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


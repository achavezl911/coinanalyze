# Impacto · `app/datos/volatilidad.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

9 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`cierres`](#cierres) | 72 | 0 | **0** | 3 ↑ | **0** |
| [`del_dia`](#del-dia) | 99 | 3 | **0** | 3 ↑ | **3** |
| [`entrada`](#entrada) | 86 | 3 | **0** | 0 | **3** |
| [`guarda_dias`](#guarda-dias) | 76 | 0 | **3** | 3 | **3** |
| [`guarda_pronostico`](#guarda-pronostico) | 91 | 0 | **3** | 3 | **3** |
| [`hay_vela`](#hay-vela) | 64 | 0 | **0** | 3 ↑ | **0** |
| [`historia`](#historia) | 82 | 0 | **0** | 3 ↑ | **0** |
| [`pendientes`](#pendientes) | 68 | 0 | **0** | 3 ↑ | **0** |
| [`puntuables`](#puntuables) | 103 | 3 | **0** | 0 | **3** |

## cierres

`app/datos/volatilidad.py:72` · clave completa `app.datos.volatilidad.cierres`

**Radio exacto: 0 rutas** de 108 · **cota superior: 3** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 3 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (3 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.datos.volatilidad.guarda_dias`, `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## del_dia

`app/datos/volatilidad.py:99` · clave completa `app.datos.volatilidad.del_dia`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (mas ancha)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 3 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (3 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.datos.volatilidad.guarda_pronostico`, `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 5 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## entrada

`app/datos/volatilidad.py:86` · clave completa `app.datos.volatilidad.entrada`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## guarda_dias

`app/datos/volatilidad.py:76` · clave completa `app.datos.volatilidad.guarda_dias`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 3 rutas · **exacto**

Escribe **ella misma**: `volatilidad_dia`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k<=2 — 3 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.datos.volatilidad.guarda_dias`, `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## guarda_pronostico

`app/datos/volatilidad.py:91` · clave completa `app.datos.volatilidad.guarda_pronostico`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 3 rutas · **exacto**

Escribe **ella misma**: `volatilidad_pronostico`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k<=2 — 3 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.datos.volatilidad.guarda_pronostico`, `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## hay_vela

`app/datos/volatilidad.py:64` · clave completa `app.datos.volatilidad.hay_vela`

**Radio exacto: 0 rutas** de 108 · **cota superior: 3** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 3 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (3 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## historia

`app/datos/volatilidad.py:82` · clave completa `app.datos.volatilidad.historia`

**Radio exacto: 0 rutas** de 108 · **cota superior: 3** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 3 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (3 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.datos.volatilidad.guarda_pronostico`, `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pendientes

`app/datos/volatilidad.py:68` · clave completa `app.datos.volatilidad.pendientes`

**Radio exacto: 0 rutas** de 108 · **cota superior: 3** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 3 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (3 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.datos.volatilidad.guarda_dias`, `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## puntuables

`app/datos/volatilidad.py:103` · clave completa `app.datos.volatilidad.puntuables`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 3 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 3 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


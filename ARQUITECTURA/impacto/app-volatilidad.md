# Impacto · `app/volatilidad.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

10 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_media`](#-media) | 86 | 0 | **0** | 3 ↑ | **0** |
| [`calibracion`](#calibracion) | 139 | 3 | **0** | 0 | **3** |
| [`camino`](#camino) | 91 | 0 | **0** | 3 ↑ | **0** |
| [`coeficientes`](#coeficientes) | 127 | 3 | **0** | 3 ↑ | **3** |
| [`ewma_log`](#ewma-log) | 106 | 0 | **0** | 3 ↑ | **0** |
| [`log_usable`](#log-usable) | 77 | 0 | **0** | 3 ↑ | **0** |
| [`medianoche`](#medianoche) | 52 | 3 | **0** | 3 ↑ | **3** |
| [`qlike`](#qlike) | 120 | 3 | **0** | 0 | **3** |
| [`sigma`](#sigma) | 114 | 3 | **0** | 0 | **3** |
| [`varianza_dia`](#varianza-dia) | 56 | 0 | **0** | 3 ↑ | **0** |

## _media

`app/volatilidad.py:86` · clave completa `app.volatilidad._media`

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

## calibracion

`app/volatilidad.py:139` · clave completa `app.volatilidad.calibracion`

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

## camino

`app/volatilidad.py:91` · clave completa `app.volatilidad.camino`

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

## coeficientes

`app/volatilidad.py:127` · clave completa `app.volatilidad.coeficientes`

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

## ewma_log

`app/volatilidad.py:106` · clave completa `app.volatilidad.ewma_log`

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

## log_usable

`app/volatilidad.py:77` · clave completa `app.volatilidad.log_usable`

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

## medianoche

`app/volatilidad.py:52` · clave completa `app.volatilidad.medianoche`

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

- `volatilidad_dia` — la escribe `app.datos.volatilidad.guarda_dias`, `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 6 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## qlike

`app/volatilidad.py:120` · clave completa `app.volatilidad.qlike`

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

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sigma

`app/volatilidad.py:114` · clave completa `app.volatilidad.sigma`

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

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## varianza_dia

`app/volatilidad.py:56` · clave completa `app.volatilidad.varianza_dia`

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


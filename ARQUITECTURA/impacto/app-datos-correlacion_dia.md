# Impacto · `app/datos/correlacion_dia.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

5 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`de_las_velas`](#de-las-velas) | 61 | 1 | **0** | 1 ↑ | **1** |
| [`guarda`](#guarda) | 69 | 0 | **1** | 1 | **1** |
| [`lee`](#lee) | 77 | 1 | **0** | 0 | **1** |
| [`pendientes`](#pendientes) | 65 | 0 | **0** | 1 ↑ | **0** |
| [`poda`](#poda) | 73 | 0 | **1** | 1 | **1** |

## de_las_velas

`app/datos/correlacion_dia.py:61` · clave completa `app.datos.correlacion_dia.de_las_velas`

**Radio exacto: 1 rutas** de 107 · **cota superior: 1** (mas ancha)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/correlacion`](../rutas/api-correlacion.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 1 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (1 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `correlacion_dia` — la escribe `app.correlacion_pasada.pasada`, `app.datos.correlacion_dia.guarda`, `app.datos.correlacion_dia.poda`

Y esas tablas las leen:

- [`/api/correlacion`](../rutas/api-correlacion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## guarda

`app/datos/correlacion_dia.py:69` · clave completa `app.datos.correlacion_dia.guarda`

**Radio exacto: 1 rutas** de 107 · **cota superior: 1** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 1 rutas · **exacto**

Escribe **ella misma**: `correlacion_dia`

Y esas tablas las leen:

- [`/api/correlacion`](../rutas/api-correlacion.md)

### Por tabla · k<=2 — 1 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `correlacion_dia` — la escribe `app.correlacion_pasada.pasada`, `app.datos.correlacion_dia.guarda`, `app.datos.correlacion_dia.poda`

Y esas tablas las leen:

- [`/api/correlacion`](../rutas/api-correlacion.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/correlacion`](../rutas/api-correlacion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lee

`app/datos/correlacion_dia.py:77` · clave completa `app.datos.correlacion_dia.lee`

**Radio exacto: 1 rutas** de 107 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/correlacion`](../rutas/api-correlacion.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pendientes

`app/datos/correlacion_dia.py:65` · clave completa `app.datos.correlacion_dia.pendientes`

**Radio exacto: 0 rutas** de 107 · **cota superior: 1** (mas ancha)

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

- `correlacion_dia` — la escribe `app.correlacion_pasada.pasada`, `app.datos.correlacion_dia.guarda`, `app.datos.correlacion_dia.poda`

Y esas tablas las leen:

- [`/api/correlacion`](../rutas/api-correlacion.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/correlacion`](../rutas/api-correlacion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## poda

`app/datos/correlacion_dia.py:73` · clave completa `app.datos.correlacion_dia.poda`

**Radio exacto: 1 rutas** de 107 · **cota superior: 1** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 1 rutas · **exacto**

Escribe **ella misma**: `correlacion_dia`

Y esas tablas las leen:

- [`/api/correlacion`](../rutas/api-correlacion.md)

### Por tabla · k<=2 — 1 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `correlacion_dia` — la escribe `app.correlacion_pasada.pasada`, `app.datos.correlacion_dia.guarda`, `app.datos.correlacion_dia.poda`

Y esas tablas las leen:

- [`/api/correlacion`](../rutas/api-correlacion.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/correlacion`](../rutas/api-correlacion.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


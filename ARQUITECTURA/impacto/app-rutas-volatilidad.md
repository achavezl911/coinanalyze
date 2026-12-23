# Impacto · `app/rutas/volatilidad.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

5 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_activo`](#-activo) | 61 | 3 | **0** | 0 | **3** |
| [`_en_vivo`](#-en-vivo) | 54 | 3 | **0** | 0 | **3** |
| [`_entrada`](#-entrada) | 26 | 3 | **0** | 0 | **3** |
| [`_por_que_no`](#-por-que-no) | 38 | 3 | **0** | 0 | **3** |
| [`volatilidad`](#volatilidad) | 86 | 1 | **0** | 0 | **1** |

## _activo

`app/rutas/volatilidad.py:61` · clave completa `app.rutas.volatilidad._activo`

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

## _en_vivo

`app/rutas/volatilidad.py:54` · clave completa `app.rutas.volatilidad._en_vivo`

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

## _entrada

`app/rutas/volatilidad.py:26` · clave completa `app.rutas.volatilidad._entrada`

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

## _por_que_no

`app/rutas/volatilidad.py:38` · clave completa `app.rutas.volatilidad._por_que_no`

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

## volatilidad

`app/rutas/volatilidad.py:86` · clave completa `app.rutas.volatilidad.volatilidad`

**Radio exacto: 1 rutas** de 108 · **cota superior: 1** (igual al exacto)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 0 rutas · **cota superior**

_ni ella ni sus llamadores hasta k=2 escriben ninguna tabla._

<sub>k=0 es exacto. La cota k<=2 sube por 0 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>


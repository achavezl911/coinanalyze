# Rollback

El rollback vuelve `current` al release anterior registrado en `deployment.json`
(`previous_commit`), reinicia servicios y hace smoke test. **No** revierte migraciones de
base de datos automáticamente (ver abajo).

## Cómo hacer rollback

Vía GitHub Actions (recomendado, mismo mecanismo que el deploy):

```bash
gh workflow run "Deploy production" -f action=rollback --ref main
gh run watch
```

Internamente ejecuta en prod:

```bash
sudo -n /usr/local/sbin/deploy-coinalyze rollback
```

Que hace:

```
lee deployment.json.previous_commit
        ↓
current -> releases/<previous>   (y se comprueba que apunta ahí)
        ↓
unidades systemd de <previous>
        ↓
systemctl restart (los 5 servicios y los colectores instalados y habilitados)
        ↓
smoke test (/api/healthz, /api/symbols, /api/ai/profiles)
        ↓
escribe deployment.json (commit=<previous>, previous=<el que estaba>, source=manual-rollback)
```

Como `previous_commit` se intercambia, ejecutar rollback de nuevo **rueda hacia adelante** al
release que estaba activo. Así el rollback es bidireccional y no deja prod inconsistente.

El estado vive en **`/var/lib/coinalyze/deployment.json`** (0644, lo escribe `write_state` del
wrapper). Si necesitas saber a dónde va a ir el rollback antes de dispararlo, ese fichero lo dice.

**El árbol al que vuelves también se poda: sólo quedan los CINCO releases más recientes**
(`KEEP_RELEASES=5` en el wrapper, `prune_releases` corre en cada despliegue). Los `legacy-*`
están exentos. Con el ritmo de despliegue de esta casa eso son menos de dos días de historia de
código: **no se puede volver seis despliegues atrás**, y el rollback fallará con
`no previous_commit recorded` o con el directorio ausente. Lo que sí queda siempre es
reconstruir el release desde git.

**`deployment.json` se escribe al final, de una vez (rename) y solo si `current` apunta de verdad al
release que va a nombrar.** Si el enlace, las unidades, el reinicio, el smoke o la escritura fallan, el
rollback no dice éxito: sale con rc 13 y vuelve al release del que salía. El motivo queda en
`/var/lib/coinalyze/ultimo-despliegue.json`. Si `current` no se movió, no se reinicia nada.

## El desenlace: `ultimo-despliegue.json`

Es siempre el de la última orden que llegó a tocar algo, nunca el de otra anterior:

| `resultado` | qué quiere decir |
|---|---|
| `en-curso` | la orden no ha acabado. Se escribe antes de parar nada. Si ya no corre, murió sin poder decir nada más (kill -9, la máquina): el `motivo` trae la orden que arranca lo que corría, y la siguiente orden lo arregla antes de nada |
| `ok` | el release del `candidato` está puesto y pasó el smoke. También si la orden se cortó justo después de confirmarlo |
| `revertido` | se volvió al `anterior`, pasó el smoke y todo lo que corría corre |
| `critico` | se volvió (o no se pudo) y algo no quedó sano; el `motivo` dice qué |

Con el disco lleno, o sin python, se reescribe el fichero que ya había, en su sitio. Si ni eso se puede, se borra: un `ok` de otra
orden no se queda. `coinalyze-bot-vigia` avisa de `revertido` y `critico`; `en-curso` lo cuenta como «sin un resultado legible».

## Volver a un release anterior a L31: parar, esperar 10 s y arrancar

Desde L31 la fila del libro combinado lleva dos horas: `ts`, la del que la escribe, y `oldest_source_ts`, la de su fuente más
lenta. Un release anterior solo mira `ts`: recién arrancado puede dar por fresco, durante 10 s, un libro con una fuente parada.
Un release es anterior a L31 si `grep -c oldest_source_ts /opt/coinalyze/releases/<sha>/sql/schema.sql` da 0. Para volver a
uno de esos, como root en 140:

```bash
systemctl stop coinalyze-api coinalyze-ingest coinalyze-ws coinalyze-scalp coinalyze-daily
sleep 10
/usr/local/sbin/deploy-coinalyze rollback     # las arranca ya en el release anterior
```

- Con la API parada no hay línea base: el smoke juzga sin ella, y lo que ya estuviera mal antes cuenta como fallo.
- Solo esas cinco. Una unidad que el release anterior no tenga la para el rollback, que antes anota si corría: parada a mano,
  constaría como parada y no volvería a arrancar con el despliegue que la traiga.
- El wrapper no hace esta espera, tampoco cuando vuelve solo tras un despliegue fallido.

## Las unidades systemd

Un rollback deja también las unidades del release anterior, aunque entre medias haya fallado otro candidato:

- El deploy guarda cada unidad que cambia en `<unidad>.prev`, compara la copia y solo entonces la da por
  cambiada (`/var/lib/coinalyze/unidades-cambiadas.txt`). Si no puede copiarla (disco lleno), no toca la que
  hay y falla con rc 18.
- Ese juego de `.prev` es el del **último deploy confirmado**. Mientras se prueba otro candidato espera
  en `<unidad>.prev-confirmada`, y si el candidato falla vuelve entero a `.prev`.
- Una unidad que el release anterior **no tenía** no se borra: se para, se deshabilita y sale de systemd. Tras un
  rollback manual queda en `<unidad>.prev`; tras un candidato fallido, en `<unidad>.retirada`. El log lo dice. Si no se deja
  parar, el rollback sigue y lo dice el `motivo` de `ultimo-despliegue.json`. Una que tapaba a otra del sistema operativo con
  el mismo nombre no se para ni se deshabilita: el log avisa de que sigue corriendo.
- Antes de retirarla se anota si estaba habilitada y si corría, en `/var/lib/coinalyze/unidades-retiradas.txt`. Si systemd no
  contesta a eso, no se retira nada y el rollback sale con rc 13.
- **Cuando vuelve, vuelve como estaba**: habilitada si lo estaba y en marcha si corría, la traiga otro rollback o un deploy,
  también si entre medias hubo deploys que no la traían. Arranca con `current` ya en su release y antes del smoke, y el log lo
  dice: `vuelve como estaba al retirarla un rollback: habilitada y en marcha`. Si no se puede habilitar o arrancar, el deploy
  falla con rc 18 y se deshace; el estado anotado sigue ahí para el siguiente.
- Una unidad que ningún release tenía antes se instala sin habilitar ni arrancar.
- Una unidad que el candidato deja de nombrar en `deploy/140/unidades.txt` se queda instalada como estaba.

## Si el deploy o el rollback muere a mitad (kill -9, reinicio de la máquina)

Mientras una orden cambia cosas existe `/var/lib/coinalyze/transicion-en-curso.txt`; `status` lo dice. La
siguiente orden, `deploy` o `rollback`, lo encuentra y **primero** termina lo que quedó a medias: si
`deployment.json` ya nombraba al candidato, lo da por bueno; si no, vuelve al release anterior (enlace,
unidades y servicios) y lo anota como `revertido`. Después hace lo que se le pidió. Un `rollback` va
adonde decía `previous_commit` al lanzarlo.

Si algo que hace falta saber no se puede leer (qué unidades cambiaron, si la copia previa llegó a anotarse, si el candidato
llegó a confirmarse), no se borra ni se mueve nada por suposición: el desenlace es `critico` con el motivo, y la siguiente
orden lo reintenta. También es `critico`, y no `revertido`, una vuelta en la que alguna unidad no arrancó aunque el smoke pase.

**Ninguna unidad que corría se queda parada sin que conste.** Un despliegue que falla vuelve a arrancar lo que corría al empezar,
también si se corta la ssh que lo lanzó, si llega una señal, con el disco lleno o si la guarda no puede leer la transición o
`deployment.json` (entonces el desenlace es `critico` y lo dice). Al acabar, bien o mal, se mira qué corre de verdad, y lo que no,
encabeza el `motivo`:

| el `motivo` dice | qué pasa | qué hacer, como root |
|---|---|---|
| `quedan PARADAS; arrancarlas: systemctl start coinalyze-{...}` | no corren | esa orden, tal cual |
| `se CAEN y systemd las vuelve a arrancar; por que: systemctl status coinalyze-{...}` | arrancan y mueren una y otra vez (están en `activating`, o systemd las ha reiniciado desde que la orden las arrancó) | mirar por qué con esa orden, y después la que da para reiniciarlas |
| `systemd no contesta y pueden estar PARADAS: systemctl start coinalyze-{...}` | no se sabe | primero, qué le pasa a systemd |

- `systemctl start` da por buena una unidad en cuanto nace su proceso, así que se mira al menos 5 s después del último arranque
  (`ASIENTO` en el wrapper). La que muera más tarde, con el desenlace ya escrito, no es cosa de la orden: la ve
  `coinalyze-bot-vigia`, que **no** tiene en su lista a `coinalyze-derivados`.
- Un `ok` también puede llevar uno de esos textos: el smoke solo mira los cinco servicios. Es un colector que murió al arrancar, o
  una unidad que corría **sin estar habilitada**, que el camino completo (con cambio de esquema) para y no arranca con el candidato.
- **La siguiente orden lo hereda**, sea `deploy` o `rollback`: arranca al empezar lo que ese `motivo` manda arrancar, esté o no
  habilitado, y otra vez con el release que ponga. Que siga sin arrancar no niega ni deshace la orden, pero su desenlace lo vuelve
  a nombrar, despliegue o falle, hasta que corra. La que ya se arrancó a mano no se toca.
- Si lo que falló fue la propia orden de arrancar, la transición queda además abierta y la siguiente orden repite la vuelta entera.

**Una señal mientras se juzga la vuelta** (el smoke del release anterior, hasta 450 s) corta ese smoke y la orden acaba con su
desenlace: `critico`, con `una senal corto el smoke: sin juzgar`. El release anterior ya está puesto y arrancado. Antes de eso, las
señales se ignoran mientras se vuelve atrás. Si la que llega es a una orden que está cerrando la anterior, termina de cerrarla y sale
con rc 143 sin empezar lo que se le pidió. Un intento de smoke que no contesta en 600 s se corta y cuenta como fallido.

### `transicion-en-curso.txt` vacío o cortado

Si la máquina cae justo al escribirlo, el fichero puede quedar vacío o a medias. Entonces **toda orden, `deploy` o `rollback`, sale
con rc 11 sin tocar nada, y no se borra solo**: borrarlo sin más puede dejar el enlace de un release con las unidades de otro. El log
dice qué fichero es, qué contiene, qué le falta y la orden exacta que lo rehace. En 140, como root:

1. Copiar del log (`tail -20 /var/log/coinalyze/deploy.log`) la línea que empieza por `printf 'candidato` y ejecutarla. Es esta,
   con los dos valores ya puestos:

   ```bash
   printf 'candidato %s\nanterior %s\norigen a-mano\ncamino completo\nestado -\nconmuta\n' <candidato> <anterior> > /var/lib/coinalyze/transicion-en-curso.txt
   ```

2. Repetir la orden que se pidió. Primero cierra la que quedó a medias (si no estaba confirmada, vuelve al release anterior y
   reinicia los servicios) y después hace lo pedido.

De dónde salen los dos valores, por si hubiera que ponerlos a mano (`readlink /opt/coinalyze/current` y `deployment.json`):

| caso | `<candidato>` | `<anterior>` | qué hará la siguiente orden |
|---|---|---|---|
| `current` no está en el `commit` de `deployment.json` | el de `current` | ese `commit` | volver a él |
| coinciden, y `deployment.json` es más nuevo que la transición | el de `current` | su `previous_commit` | darlo por bueno |
| coinciden, y no es más nuevo | `desconocido` | el de `current` | devolver las unidades y arrancar |

Si el log dice que no se leen `current` o `deployment.json`, hay que arreglar eso antes: sin ellos no se sabe a dónde volver.

Si `current` no se deja devolver, enlace y unidades se quedan en el candidato, `deployment.json` lo nombra (es lo
que corre) y el desenlace es `critico`. La siguiente orden lo reintenta; si sigue sin poder, sale con rc 11 sin
tocar nada nuevo.

## Rollback automático en un deploy fallido

Redesplegar el commit que ya corre no reconstruye nada: el wrapper sale con rc 17 sin tocar el release. Para volver atrás, `rollback`.

Si el smoke test post-deploy falla, el wrapper hace rollback **solo**, al release anterior,
reinicia y verifica, y devuelve código de error a GitHub Actions:

```
CURRENT: releases/A
NUEVO:   releases/B  (build → schema → switch → restart → smoke)
smoke B falla → current -> A → unidades de A → restart → smoke A → job falla
                (deployment.json no cambia: sigue diciendo A y el anterior a A)
```

## Base de datos (IMPORTANTE)

Restaurar el código **no** revierte cambios de esquema. Por eso:

- El wrapper hace `pg_dump` **antes** de cada deploy **que aplica el esquema** (desde el 2026-12-07; un
  deploy sin cambio de `schema.sql` no toca la base y no vuelca: el log dice `skipped`) en
  `/var/backups/coinalyze/predeploy-<sha>-<ts>.sql.gz`.
  El `<sha>` es el del release que **entra**, así que `predeploy-<sha>` es la foto de la base
  justo antes de que ese release aplicara su esquema; **puede no existir uno para `<current>`**: el
  que vale es el del último deploy con cambio de esquema. **Quedan los DOS más recientes, tengan la edad
  que tengan**: el nuevo y el anterior. Los poda por cuenta, nunca por edad, el propio wrapper tras cada
  volcado entero, y con la misma regla el servicio diario (`PREDEPLOY_KEEP=2` en `scripts/backup.sh`).
  Cada intento de deploy que completa su volcado cuenta como uno de los dos, aunque luego falle: tras dos
  intentos más, el de antes del primero ya no está. Ver la tabla de abajo antes de contar con él.
- `schema.sql` debe ser **idempotente y compatible hacia atrás** (regla 16 de
  `AI_ENGINEERING_RULES.md`): un rollback de código sobre el esquema nuevo debe seguir funcionando.
- Cambios de esquema **destructivos** (DROP/rename de columnas en uso) requieren estrategia
  explícita de migración/rollback en dos pasos (expand → migrate → contract), nunca en un solo
  deploy.
- Tras `20260809_temporal_partitioning`, el rollback de aplicación soportado es el release
  bridge `fix: prepare liquidation writes for partition migration`; el escritor raw de
  `5ed802f` no es compatible con la clave de la tabla particionada.
- Restauración de datos (último recurso): descomprimir el dump previo y restaurar con `psql`
  (operación manual y consciente, fuera del flujo automático). **Qué dump te queda depende de
  cuánto haya pasado desde el despliegue: la tabla siguiente.**

## Qué te queda, según cuánto haya pasado

Son tres redes con tres vidas distintas. **Usa la primera que siga viva.**

| red | qué recupera | cuánto vive | quién la poda |
|---|---|---|---|
| `releases/<sha>` | el **código** anterior | los **5** más recientes | `prune_releases`, en cada despliegue |
| `predeploy-<sha>-<ts>.sql.gz` | la base **justo antes de ese despliegue** (solo los que aplican esquema), sin cifrar | los **2** más recientes, sin límite de edad | el wrapper, tras cada volcado, y `backup.sh`, a diario |
| `coinalyze-full-<ts>.tar.gz.enc` | la base entera + rootfs, **cifrada** | **4 días** en 140; la historia larga, en el disco del nodo | `backup.sh`, a diario y solo tras un respaldo correcto |

```
último deploy con esquema     predeploy-<sha> exacto, haga los días que haga. Restaurarlo pierde todo lo escrito desde ese
  y el anterior a él          deploy: cuanto más viejo, más se pierde. Un deploy sin cambio de esquema no vuelca.
deploys con esquema de antes  su volcado ya no está.
los últimos 4 días            además, el cifrado de cada día (~03:15): pierdes hasta 24 h y necesitas /etc/coinalyze/backup.key
más atrás                     los cifrados, en el disco del nodo. El código, si está entre los 5; si no, desde git.
```

**La consecuencia incómoda:** el volcado de antes del esquema que corre sigue ahí, pero en un release que lleva una semana
corriendo restaurarlo tira una semana de datos, y el cifrado de anoche ya lleva dentro el esquema nuevo. Por eso `schema.sql`
tiene que ser compatible hacia atrás: **la compatibilidad no es una buena práctica, es la red que de verdad sostiene el día
cinco.**

Esto **declara** la retención, no la propone ni la cambia.

## De dónde sale lo que corre en 140

El `pg_dump` previo, el intercambio de `previous_commit`, el smoke, `KEEP_RELEASES` y `prune_releases` son de
**`/usr/local/sbin/deploy-coinalyze`**, en 140, cuya fuente es `deploy/140/deploy-coinalyze`. Un deploy **no** lo reinstala:
hasta que se reinstala a mano sigue mandando el de antes, y K100 está en ROJO mientras los dos difieren (ver el orden en
[DEPLOYMENT.md](DEPLOYMENT.md)). El `backup.sh` que corre el servicio diario es el del release activo, por el drop-in
`coinalyze-backup.service.d/10-current.conf`, que instala el deploy.

## Verificación tras rollback

```bash
sudo -n /usr/local/sbin/deploy-coinalyze status     # (en prod)
# o desde el runner por SSH; comprobar servicios activos y el commit en deployment.json
```

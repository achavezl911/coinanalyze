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
están exentos, y también el release del que siga corriendo alguna unidad, por viejo que sea. Con el ritmo de despliegue de esta casa eso son menos de dos días de historia de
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
- **Al empezar cualquier orden** se comparan las instaladas con las del release activo. La que falta, está vacía (para systemd,
  enmascarada: su servicio no arranca) o es distinta se repone de ese release, y el log y el `motivo` lo dicen (`unidades repuestas`).
  Una distinta y con algo dentro, también si la cambió alguien a mano, no se borra: queda en `<unidad>.apartada`.
- **Antes de copiar una unidad de un release se mira que ese fichero sea el que se puso**, con la lista que el wrapper guarda al
  construirlo (`/opt/coinalyze/releases/.<sha>.en-disco`: lo que mide cada fichero y la suma de cada unidad). Uno dañado no sustituye a
  ninguna instalada, y el log lo nombra. Si la instalada está bien, `deploy` y `rollback` siguen. Un release sin lista solo da por
  dañada la unidad vacía o sin su sección (`[Service]`, `[Timer]`).
- El servicio que estaba parado por una unidad que no valía se arranca solo si está habilitado y no ha arrancado desde que arrancó la
  máquina. El que arrancó y después se paró, se nombra con la orden que lo arranca y esa reparación no lo toca. Un `rollback` y un
  `deploy` con cambio de esquema sí arrancan todas las unidades habilitadas: para que una siga parada, `systemctl disable`.
- **La enmascarada a mano** (su fichero es un enlace a `/dev/null`; un corte de luz deja un fichero vacío, nunca ese enlace):
  - la de un colector, un timer o el bot se deja así, no se instala ni se arranca. Si está parada, el `motivo` la nombra
    (`siguen paradas`); la orden que la devuelve está en el log (`esta enmascarada a mano, y se deja asi`);
  - la de uno de los cinco servicios (api, ingest, ws, scalp, daily) se desenmascara y se arranca siempre, porque sin ellos ningún
    release pasa su smoke. El `motivo` lo dice: `unidades repuestas: ... (estaba enmascarada)`;
  - enmascarar no para: la que corre sigue corriendo, y del release de antes. El `motivo` la nombra (`siguen corriendo de otro release`) y
    la orden que la trae está en el log. Hay que pararla también: un cambio de esquema se niega (rc 15) mientras siga conectada a la base.
    Para que un colector siga parado basta `systemctl disable --now`.
- Una unidad que el candidato deja de nombrar en `deploy/140/unidades.txt` se queda instalada como estaba.

### Cuando sale con rc 11

El release activo está dañado, o la orden anterior quedó a medias y no se pudo cerrar. No hay un `OK` sobre un release que no esté
entero: la orden nombra en el log cada fichero dañado y da la salida, que se pega tal cual, como root.

| el mensaje dice | qué pasa | qué hacer, como root |
|---|---|---|
| `danado en <sha>: ...` y `para salir, como root: ... rollback` | al release activo le faltan ficheros o se vaciaron | esa orden: vuelve al release anterior. Si lleva delante un `sed`, va con él: quita de la lista las unidades que perdieron su copia |
| `no tiene bien: ...` y `para salir, como root: install ...` o `mkdir ...` | solo está mal el fichero de una unidad dentro del release; la instalada y lo que corre están bien | esa línea: lo rehace con lo que hay en 140 y enseña el estado. Después, repetir lo que se estaba haciendo. Si dice `aqui no queda una copia entera`, la orden es para 143 |
| `deployment.json no nombra un anterior que este`, o `el anterior, <sha>, tampoco esta entero`, y `para salir a <sha>, el mas nuevo que esta entero` | no consta a qué release volver, o ese también está dañado | la línea que viene debajo, entera. Entre paréntesis va lo que le falta a ese release, si le falta algo |
| `sin el no habria a donde volver` | un `deploy` no entra con el activo dañado | la orden que da, que es `rollback`; y después, el `deploy` |
| `esta vacio, cortado o ilegible` | la transición está rota | `rollback`; ver más abajo |

### Cuando sale con rc 18

Es un problema con las unidades. El mensaje dice cuál, y qué se ha cambiado: `nada se ha tocado`, o `no se ha cambiado mas que esto`
y la lista.

| el mensaje dice | qué pasa | qué hacer, como root |
|---|---|---|
| `no vale la instalada, ni la del release activo ..., ni la trae el que entra` | no queda ninguna copia buena de esa unidad | pegar la orden que da. La rehace con lo que hay en 140: el fichero igual de otro release o el del paquete del que salió el activo. Si no queda ninguno entero, la orden es para 143 y [entrega el release](OPERATIONS.md#entregar-un-release-a-mano-desde-143). Después, repetir `deploy` o `rollback`, que la instala |
| `no son las del release activo y no se pudieron reponer` | hay copia buena y no se pudo escribir | mirar el disco (`df -h /etc /var`) y repetir la orden |
| `no se pudo respaldar`, `no se pudo instalar`, `daemon-reload fallo`, `no se pudo arrancar` | falló a mitad del despliegue, que ya se ha deshecho | mirar el `motivo` de `ultimo-despliegue.json`, arreglarlo y repetir |
| `systemd no dice` | systemd no contesta | `systemctl status`; cuando conteste, repetir |

Si lo dañado no es una unidad, `deploy` sale con rc 11 y `rollback` con rc 12, y el mensaje también da la salida. Con el release activo
dañado es `rollback`; si el anterior tampoco está entero, el log nombra el más nuevo que sí lo está, por la fecha en que se desplegó, y
dice qué le falta. Para dar por bueno un release **tal como está**, la orden cambia su lista por una marca
(`mv -- /opt/coinalyze/releases/.<sha>.en-disco /opt/coinalyze/releases/.<sha>.sin-comprobar`) y se repite lo que se hacía.

Con el release activo dañado, el rc 17 (`is already the active release`) y el rc 12 de un `rollback` sin a donde volver dicen además
qué le falta, qué está parado y por dónde se sale. El desenlace queda en `critico`.

### «sin comprobar»

Cada release guarda el paquete del que salió (`releases/.<sha>.origen.tgz`, solo para root). Uno que no tiene lista de lo que mide, porque
lo puso un wrapper de antes o porque se perdió, se compara con su paquete. Si no hay paquete no se puede comparar: se apunta lo que mide
ahora, y `status`, el log y el `motivo` dicen `sin comprobar` mientras siga ahí. No impide desplegar ni volver a él.

## Si se va la luz a mitad de un deploy o de un rollback

1. Esperar a que la máquina arranque. No hay que borrar ni editar ningún fichero.
2. Como root en 140: `/usr/local/sbin/deploy-coinalyze status`. Dice qué release está puesto y si quedó algo a medias.
3. Lanzar otra vez lo que se estaba haciendo, `deploy` o `rollback`. Antes de nada cierra lo que quedó a medias.
4. Si sale con rc 11 y nombra una orden, lanzar esa tal cual; casi siempre es `/usr/local/sbin/deploy-coinalyze rollback`, y puede
   pedirlo dos veces seguidas. Si nombra dos, es que no se puede saber que release estaba activo: se pega la del que tenga que quedar.
   Ninguna de las que son para 140 necesita GitHub. Si dice `en 143, como devops`, se pega allí: 140 compara lo que llega con el árbol que guardó cuando aceptó ese release, y tampoco le hace falta GitHub.
   Solo de un release que puso un desplegador de antes no lo guardó; entonces el mensaje dice que `hace falta que GitHub conteste`.
5. Mirar el `motivo` de `/var/lib/coinalyze/ultimo-despliegue.json`: si alguna unidad sigue parada, la nombra con la orden que la arranca.

## Si el deploy o el rollback muere a mitad (kill -9, reinicio de la máquina)

Mientras una orden cambia cosas existe `/var/lib/coinalyze/transicion-en-curso.txt`; `status` lo dice. La
siguiente orden, `deploy` o `rollback`, lo encuentra y **primero** termina lo que quedó a medias: si
`deployment.json` ya nombraba al candidato, mira que ese release esté entero, arranca lo que el corte dejó parado y le pasa el
smoke (unos segundos; hasta 450 s si no está sano): si está dañado, sale con rc 11 y dice cómo salir. Si no lo nombraba, vuelve al
release anterior (enlace, unidades y servicios) y lo anota como `revertido`. Después hace lo que se le pidió. Un `rollback` va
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
| `siguen paradas: ... (por que y como arrancarlas, en el log)` | no corren porque alguien las paró, las deshabilitó o las enmascaró: se dejan así | nada, si es a propósito; si no, la orden que da el log |

- `systemctl start` da por buena una unidad en cuanto nace su proceso, así que se mira unos 4 s después del último arranque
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

### `transicion-en-curso.txt` vacío, cortado o ilegible

Lo pudo dejar un envoltorio anterior a DSYNC, o el disco. `deploy` no toca nada y sale con rc 11: dice en una frase qué tiene el
fichero, de qué release corre cada unidad y la orden que lo repara, que es `deploy-coinalyze rollback`. Ese `rollback` vuelve al
release activo **y ahí se queda**: para volver además al anterior hay que repetirlo. Antes de decir `ROLLBACK_OK` mira que esté entero
y le pasa el smoke; si está dañado, sale con rc 11 y con la salida. Cuál es el activo no se supone:

| lo que se lee | el activo |
|---|---|
| `deployment.json` | su `commit`: solo se escribe tras el smoke |
| `deployment.json` no, y `current` está en el `anterior` de `ultimo-despliegue.json` | ese: la orden no llegó a cambiarlo |
| `deployment.json` no, y `current` está en el `candidato` de un desenlace `ok` | ese: la orden acabó |
| nada de eso | `no se puede saber que release estaba activo`: sale con rc 11 sin tocar nada y deja en el log dos órdenes, una por release. Se elige una y se pega entera, como root |

Si `current` no se deja devolver, enlace y unidades se quedan en el candidato, `deployment.json` lo nombra (es lo
que corre) y el desenlace es `critico`. La siguiente orden lo reintenta; si sigue sin poder, sale con rc 11 sin
tocar nada nuevo.

## Rollback automático en un deploy fallido

Redesplegar el commit que ya corre no reconstruye nada: el wrapper sale con rc 17 sin tocar el release. Para volver atrás, `rollback`.
Si llega con su entrega y al release le falta el fichero de una unidad, ese se rehace con ella, pero solo si la entrega es de verdad ese commit
([OPERATIONS.md](OPERATIONS.md#qué-código-entra-en-140-y-quién-lo-decide)). Si no lo es, rc 3 y no se toca nada.

`rollback` nunca pregunta a GitHub: vuelve a un release que ya está en 140. Funciona igual con GitHub caído o con el repositorio privado.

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
  que vale es el del último deploy con cambio de esquema. **Se quedan LOS 2 MÁS RECIENTES, sin
  límite de edad** (`PREDEPLOY_KEEP=2` en `scripts/backup.sh`; pesan ~3,6 GB cada uno). La vida de
  3 días que tuvieron se quitó: no acotaba nada con varios intentos al día (el disco de 140 se
  llenó el 2026-11-23) y una semana sin desplegar borraba el del release activo. Los podan el
  propio wrapper, tras cada volcado entero, y el servicio diario `coinalyze-backup.timer`.
  **Un deploy que falla después de volcar también cuenta:** dos intentos fallidos con cambio de
  esquema se llevan el volcado del release que corre. Ver la tabla de abajo antes de contar con él.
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

Son cuatro redes con cuatro vidas distintas. **Usa la primera que siga viva.**

| red | qué recupera | cuánto vive | quién la poda |
|---|---|---|---|
| `releases/<sha>` | el **código** anterior | los **5** más recientes, y los que ejecute una unidad viva | `prune_releases`, en cada despliegue |
| `predeploy-<sha>-<ts>.sql.gz` | la base **justo antes de ese despliegue** (solo los que aplican esquema), sin cifrar | en 140, **el más reciente**; los de antes, en el disco del nodo | la tarea del nodo, cada 6 h; el wrapper y `backup.sh` dejarían 2 |
| `coinalyze-full-<ts>.tar.gz.enc` | la base entera + rootfs, **cifrada**, en 140 | en 140, **la última**; las de antes, en el disco del nodo | la tarea del nodo, cada 6 h; `backup.sh` guardaría 4 días (`BACKUP_RETENTION_DAYS=4`) |
| la misma, **fuera del nodo** | lo mismo, si 140 o su disco ya no están | las **7** verificadas más recientes | `tools/copia_fuera.py`, desde 143, a las 01:45 y 13:45 UTC |

El respaldo diario sale a las 03:15 hora de 140 (~09:15 UTC), con hasta 10 min de retraso al azar.
El nodo se lleva a su disco los volcados y los cifrados y deja en 140 solo el último de cada uno (visto el
2026-12-25: un volcado, del 23, y un cifrado, del 24). Ahí vive la historia larga, y cuánto se guarda no
está en este repositorio. A ese disco no llega el operador: lo trae quien administra el nodo. La copia de fuera
la trae el operador desde 143.

```
el último deploy              predeploy-<sha> exacto, tenga la edad que tenga (el de antes, en el
  con esquema                 disco del nodo). Pierdes sólo lo escrito desde ese deploy. Un deploy sin cambio de esquema no vuelca.
otro momento del              el cifrado de 140, que es de las ~03:15: pierdes hasta 24 h y
  último día                  necesitas /etc/coinalyze/backup.key
más atrás                     en 140 ya no está. Fuera del nodo, las 7 últimas; más atrás, sólo lo
                              que guarde el disco del nodo.
```

**La consecuencia incómoda, y es la razón de esta tabla:** cuanto más tiempo lleva corriendo un
release, más caro es volver a su `predeploy`. El volcado sigue ahí, pero restaurarlo tira todo lo
escrito desde entonces; el cifrado pierde como mucho un día, y viene ya con el esquema nuevo. Por
eso `schema.sql` tiene que ser compatible hacia atrás: **la compatibilidad no es una buena
práctica, es la red que de verdad sostiene el día cinco.**

Esto **declara** la retención, no la propone ni la cambia: sale de `scripts/backup.sh`,
`deploy/140/deploy-coinalyze`, `deploy/systemd/coinalyze-backup.timer` y `tools/copia_fuera.py`.

## Lo que corre en 140 es una copia de lo que hay aquí

Casi todo lo de arriba —el `pg_dump` previo, el intercambio de `previous_commit`, el smoke test,
`KEEP_RELEASES`, `prune_releases`— vive en **`/usr/local/sbin/deploy-coinalyze`**, en 140. Su
fuente está en este repositorio, `deploy/140/deploy-coinalyze`, con revisión, CI e historia; lo que
corre es la copia instalada. Un deploy **no** la reinstala: hasta que se reinstala a mano sigue mandando la de antes, y
K100 está en ROJO mientras las dos difieren (ver el orden en [DEPLOYMENT.md](DEPLOYMENT.md)). Lo mismo vale para el
drop-in `coinalyze-backup.service.d/10-current.conf` (`deploy/140/`), que hace que el servicio
diario ejecute el `backup.sh` del release en vez de una copia congelada del árbol legacy.

**Consecuencia práctica al leer esto de madrugada:** el wrapper y `backup.sh` podan los
`predeploy-*.sql.gz` con la misma cuenta, los 2 más recientes. Si el servicio diario falla, los
`predeploy` siguen acotados y los cifrados dejan de podarse: no caduca el último bueno.

## Verificación tras rollback

```bash
sudo -n /usr/local/sbin/deploy-coinalyze status     # (en prod)
# o desde el runner por SSH; comprobar servicios activos y el commit en deployment.json
```

# Operaciones

Referencia operativa del entorno DEV/CI-CD (LXC 143) y del deploy a producción (LXC 140).

## Inventario

| Recurso | Valor |
|---|---|
| Proxmox | `prox` <IP_PROXMOX> (PVE 9.2.2, Debian 13) |
| DEV/CI-CD | LXC **143** `coin-cicd`, `<IP_DEV>/<PREFIJO>` vlan10, gw `<GATEWAY>`, DNS `<DNS_INTERNO>,1.1.1.1` |
| DEV recursos | 8 vCPU / 6 GB / rootfs 69 GB (leído el 2026-12-25) |
| Producción | LXC **140** `coinalyze-final`, `<IP_INTERNA>` vlan151 |
| Repo | github.com/achavezl911/coinanalyze (default `main`) |

## Usuarios y privilegios

| Usuario | Host | Rol | Privilegio |
|---|---|---|---|
| `devops` | LXC 143 | desarrollo, asistentes de código, git/gh | login por clave; en grupo sudo (sin NOPASSWD) |
| `github-runner` | LXC 143 | CI runner | sin sudo, solo su grupo |
| `coinalyze` | LXC 140 | runtime de la app | dueño de servicios; sin sudo |
| `coinalyze-deploy` | LXC 140 | recibe el paquete del release (`git archive`, hecho en 143) y se lo da al wrapper con su sha256 y su commit | sudo SOLO a `/usr/local/sbin/deploy-coinalyze` |

Claves SSH:
- `~/.ssh/coin-cicd_ed25519` (Windows) → `devops@<IP_DEV>`.
- `~devops/.ssh/coinalyze_deploy_ed25519` (LXC 143) → `coinalyze-deploy@<IP_INTERNA>`; la privada
  también en el secret `DEPLOY_SSH_KEY`.

## Comandos frecuentes

```bash
# --- DEV (ssh coin-cicd) ---
coin-worktree-create <agente> <slug>     # nueva tarea/rama
coin-worktree-list
cd /srv/coinanalyze/repo && git fetch origin && git -C . log --oneline -3

# --- CI runner ---
systemctl status github-runner ; journalctl -u github-runner -f

# --- Deploy / rollback (GitHub Actions) ---
gh workflow run "Deploy production" -f action=deploy   -f confirm="deploy production" --ref main
gh workflow run "Deploy production" -f action=rollback --ref main
gh run watch

# --- ¿Qué commit corre producción? ---
#   (en prod, vía consola Proxmox o SSH como coinalyze-deploy)
sudo -n /usr/local/sbin/deploy-coinalyze status
cat /var/lib/coinalyze/deployment.json
```

## Qué código entra en 140, y quién lo decide

En 140 solo entra lo que GitHub dice que es `main`, y lo comprueba 140, no quien se lo entrega.

El workflow hace el paquete en 143 (`git archive`) y se lo pasa a 140 con su sha256 y su commit. 140 lo copia y lo abre en una carpeta de root, y entonces:

1. le pregunta a GitHub qué commit es `main`;
2. le pregunta qué **árbol** tiene ese commit: un número que sale de los nombres, los bytes y el permiso de ejecución de todos sus ficheros, y que cambia si
   cambia cualquiera de ellos;
3. calcula ese número con lo que ha abierto, y compara.

Solo si son iguales se instala. Quien tenga la clave de `coinalyze-deploy` puede pedir un despliegue, pero no elegir el código.

| sale | qué pasa | qué hacer |
|---|---|---|
| rc 3, `su arbol no es el de <commit>: ...` | lo que llegó no es ese commit. Dice la primera ruta distinta. No se ha tocado nada | repetir el workflow. Si se repite, **alguien o algo cambió el paquete por el camino**: mirar 143 antes de volver a intentarlo |
| rc 3, otra cosa (`cortada`, `su sha256 no es...`) | el paquete llegó mal | repetir el workflow |
| rc 16, `main=unreachable` o `no dice que arbol tiene` | GitHub no contesta, falla, o se le ha preguntado demasiado desde esta IP | esperar y repetir. Lo que corre sigue corriendo |
| rc 16, `main=<otro>` | `main` ya es otro commit | lanzar un despliegue nuevo |
| rc 16, `repositorio privado o commit inexistente` | GitHub no se lo enseña a 140 | lo que sigue |

### El día que el repositorio sea privado

GitHub deja de contestar a quien pregunta sin credencial, y 140 deja de desplegar: rc 16, y lo que corre sigue corriendo. `rollback` no pregunta a
GitHub y funciona igual. Para volver a desplegar, 140 necesita una credencial **solo de lectura**. La crea y la pone el dueño, si decide hacerlo:

1. Antes de hacerlo privado, tener ya instalado en 140 este desplegador (`coin-op desplegador-instala`, [DEPLOYMENT.md](DEPLOYMENT.md)).
2. En GitHub, un *fine-grained personal access token* para **este repositorio y ninguno más**, con un solo permiso: *Contents: Read-only*. Apuntar cuándo caduca.
3. En 140, como root: `(umask 077; cat > /etc/coinalyze/github-lectura)`, pegarla, Intro y Ctrl-D. Así no queda en el historial de la consola.
4. El fichero tiene que ser de root, con permisos 0600, no ser un enlace, y tener dentro la credencial y nada más, en una línea. Si algo de eso falla, 140 no
   la usa, y el mensaje dice qué.

140 solo la usa cuando GitHub le niega la respuesta sin ella, se la da a GitHub y a nadie más, y no la escribe en ningún sitio. Si caduca o se retira, el mensaje
dice que GitHub contesta lo mismo `tambien con la credencial`: se crea otra y se repite el paso 3.

### Entregar un release a mano, desde 143

Hace falta cuando a un release que **ya está en 140** se le estropeó una unidad en un corte de luz y en 140 no queda otra copia entera. El desplegador lo dice y
da la línea entera que se pega en 143, como `devops`: hace el `git archive`, lo copia a `incoming/` y lanza el deploy con él.

- Para eso no hace falta que GitHub conteste: al aceptar un release, 140 guarda su árbol al lado (`releases/.<sha>.arbol`), y la entrega se compara con ese.
- De los releases que puso un desplegador de antes no se guardó. Con ellos sí hace falta que GitHub conteste, y el mensaje lo dice.
- Un release que 140 no ha aceptado nunca no entra por aquí: se le pide lo mismo que a cualquier despliegue.

## Estado y logs de producción

| Qué | Dónde |
|---|---|
| Release activo | `/opt/coinalyze/current` → `releases/<sha>` |
| Estado del deploy | `/var/lib/coinalyze/deployment.json` |
| Log del wrapper | `/var/log/coinalyze/deploy.log` |
| Backups pre-deploy (BD) | `/var/backups/coinalyze/predeploy-<sha>-<ts>.sql.gz` — **quedan los 2 más recientes y, si no está entre ellos, el del release activo**, sin límite de edad (`PREDEPLOY_KEEP`, `scripts/backup.sh`, y el propio wrapper). Como mucho 3 en reposo, unos 17 GB (5,7 GB cada uno el 2026-12-24), y 4 mientras un despliegue vuelca. Si nada dice cuál es el activo, no se borra ninguno con nombre de release y el journal lo dice; solo vuelca el deploy que aplica esquema. En 140 suele quedar **uno, el más reciente** (visto el 2026-12-25): la tarea del nodo, cada 6 h, se lleva los demás a su disco, donde solo llega quien administra el nodo |
| Backups cifrados diarios | `/var/backups/coinalyze/coinalyze-full-*.tar.gz.enc` — **viven 4 días** (`BACKUP_RETENTION_DAYS`): los borra la pasada diaria (03:15 hora de 140, hasta 10 min después) que los encuentra con 5 cumplidos. En 140 suele quedar solo **el último** (visto el 2026-12-25): la tarea del nodo, cada 6 h, se lleva antes los demás a su disco; de ahí los trae quien administra el nodo. Fuera del nodo quedan las 7 últimas verificadas (`tools/copia_fuera.py`); la historia larga vive en el disco del nodo |
| Servicios | `systemctl status coinalyze-api|-ingest|-ws|-scalp|-daily|-ai-bridge` |
| Qué hay puesto | `sudo -n /usr/local/sbin/deploy-coinalyze status` dice el release, los servicios y los releases que quedan; **no prueba nada**: que contesta se mira con `curl -fsS http://127.0.0.1:8000/api/healthz` en 140 |

**`certificacion de señales sin una pasada entera desde hace N min`** en el latido de `scalp:0/1` (y
`certificacion_atrasada` en el log de `coinalyze-scalp`): lleva 15 minutos o más sin acabar de mirar qué señales faltan
por certificar, y `healthz` sale `degraded` hasta que acabe una. Las capturas siguen y la fila `scalp` no se degrada por
esto, así que DECIDE y la confianza de datos no cambian; lo que no tenga su certificado no cuenta como evidencia. El
motivo está en el mismo log, en `research_visibility_certification_failed`. Reiniciar no pierde nada: el arranque lee de
los certificados ya escritos por dónde iba (`certificacion_arranque`; con `=0` recorre toda la historia por tramos, unos
minutos).

**Recuperar un respaldo completo.** Hacen falta `openssl`, `tar` y `pg_restore`, y la llave, que se guarda aparte y no
va dentro. Las órdenes valen para los respaldos de ahora (el volcado, en trozos `database/coinalyze.dump.000001`…) y para
los de antes de la NV-2 (un solo `database/coinalyze.dump`). Como root, en una carpeta con sitio para dos veces el
fichero, aparte de la base. Van también dentro de cada respaldo, en `RESTORE.txt`.

```bash
COPIA=/var/backups/coinalyze/coinalyze-full-FECHA.tar.gz.enc
LLAVE=/ruta/segura/backup.key
BASE=coinalyze_recuperada
# Lo que sale va en claro: que solo lo lea quien lo hace
umask 077

# 1. El fichero es el que se guardo (lee COPIA.sha256, que va a su lado)
(cd "$(dirname "$COPIA")" && sha256sum -c "$(basename "$COPIA").sha256")
# 2. Descifrar y extraer, sin dejar el tar en claro en el disco
mkdir -m 700 recuperado
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$LLAVE" -in "$COPIA" | tar -xzpf - -C recuperado
# 3. Cada fichero de dentro es el que se guardo: no tiene que salir ninguna linea
(cd recuperado && sha256sum --quiet -c MANIFEST.sha256)
# 4. Juntar el volcado y meterlo en una base nueva. Postgres no conoce a root hasta que se le da un rol (si ya lo tiene, lo
# dice y se sigue). Lo que no entre lo dice pg_restore, que sigue con lo demas
runuser -u postgres -- createuser --superuser root
cat recuperado/database/coinalyze.dump* > volcado.dump
createdb "$BASE"
pg_restore --no-owner --no-privileges --jobs=2 -d "$BASE" volcado.dump

# Solo la base, con sitio para una vez el fichero (en lugar de los pasos 2, 3 y 4):
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$LLAVE" -in "$COPIA" | tar -xzOf - --wildcards 'database/coinalyze.dump*' > solo.dump

# 5. Lo que arrancaba solo, con las unidades ya en /etc/systemd/system, la maquina vieja apagada y las del bot solo si ya tiene
# sus claves. Sin esto todo anda hasta el siguiente corte de luz, y entonces no arranca nada. Las habilita; no las arranca
systemctl daemon-reload
xargs -r -d '\n' -n 1 systemctl enable < recuperado/metadata/habilitadas.txt
# 6. El interruptor de la reposicion diaria de la cinta. Si no esta en el respaldo, estaba apagada y se queda asi
install -d -o coinalyze -g coinalyze -m 750 /var/lib/coinalyze-cinta
install -o coinalyze -g coinalyze -m 640 recuperado/rootfs/var/lib/coinalyze-cinta/encendida.json /var/lib/coinalyze-cinta/
```

Así la base queda a nombre de root y vale para mirar los datos. Para que la use la aplicación tienen que existir antes del
paso 4 los roles `coinalyze` (su clave es `PG_PASSWORD`, en `recuperado/rootfs/etc/coinalyze/coinalyze.env`),
`coinalyze-ai` y `coinalyze_ro`, y en el paso 4 van `createdb -O coinalyze "$BASE"` y `pg_restore` sin `--no-owner` ni
`--no-privileges`. `recuperado/rootfs` lleva `/opt`, `/etc` y `state.db`, que hay que devolver a la cuenta del puente. De
`/etc` van lo de coinalyze, `/etc/postgresql`, `/etc/sudoers.d` y los ajustes de postgresql y de nginx en
`/etc/systemd/system`. Va también `/var/lib/coinalyze`, las copias para deshacer, hasta un techo de 1 GiB sin comprimir y de
lo más nuevo a lo más viejo, y solo si en el disco del respaldo quedan 2 GiB libres. La base va siempre: un fichero de estas
piezas que no se deja leer, se borra o encoge mientras se copia se queda fuera (o va con ceros al final) y el respaldo sigue.
`recuperado/metadata/piezas.txt` dice qué va, qué se quedó fuera y qué no vale, con su motivo, y el journal del respaldo, cuánto
ocupa. K01b falla si falta algo de `/etc`. Los respaldos sin ese fichero son de antes y no llevan nada de esto.

K01b mira también lo que **no** está en la copia: falla si falta una partición cerrada que 140 tiene, si una tabla con filas en 140 no
está o está vacía, o si trae menos filas y no es de las que crecen por el final. De las tablas que el rol de lectura no puede contar
(las privadas del bot) solo mira que estén. No es fallo, y se nombra, la tabla que en 140 no tiene ni una fila de antes del día de la
copia (nació o se estrenó después) ni la partición que en 140 está vacía. Una tabla creada después de la copia y rellenada hacia atrás
sí sale en `FALLO`: se repite la prueba con la copia siguiente. Si 140 no contesta por alguna tabla, la prueba queda **SIN JUZGAR** con su número y su
nombre, y la línea de cada día lo repite hasta la prueba siguiente: no es un respaldo malo, es que no se pudo comparar.

**No van dentro, a propósito:** `/etc/coinalyze-bot` y `/var/lib/coinalyze-bot`, que tienen las claves y los datos privados
del bot. Sin ellos el bot no arranca: hay que volver a poner sus claves a mano y lo que tenía guardado se pierde.

**Qué copia tiene cada cosa** para rehacer 140 desde cero. Los respaldos anteriores a la OPE-1 no traen `metadata/habilitadas.txt` ni el
interruptor de la cinta.

| Qué | Dónde está |
|---|---|
| La base, `/opt/coinalyze`, el puente y su `state.db`, `/etc/coinalyze`, el sitio de nginx con su lista de IP, sus claves y su certificado, las unidades `coinalyze-*`, `/etc/postgresql`, `/etc/sudoers.d`, los ajustes de systemd de postgresql y nginx, `/var/lib/coinalyze` (hasta 1 GiB) | respaldo cifrado |
| Qué unidades `coin*` arrancan solas (`metadata/habilitadas.txt`) y el interruptor de la cinta (`/var/lib/coinalyze-cinta/encendida.json`) | respaldo cifrado |
| `coin-op` y `deploy-coinalyze` de `/usr/local/sbin`, el rol `coinalyze_ro` (`deploy/140/roles.sql`), `archiva.sh`, `nodo-json.sh`; el `.venv` se vuelve a hacer con los requisitos fijados | solo el repositorio |
| Las cuentas del sistema `coinalyze`, `coinalyze-ai` y `coinalyze_ro`; los atributos de los roles `coinalyze` y `coinalyze-ai`; la lista de paquetes; `/etc/nginx/nginx.conf`; si nginx y postgresql estaban habilitados; el acceso ssh de 143 y de los despliegues; la memoria, el disco y la red del contenedor | **ninguna copia** que el repositorio nombre |
| `/var/lib/coin-op`, `/var/lib/coin-op-nginx`, `/var/lib/coinalyze-recupera` y el resto de `/var/lib/coinalyze-cinta` | **ninguna copia**: es estado que se rehace con el uso, salvo lo que hace falta para deshacer un `log-bot-calla` |
| El programa del nodo que saca el cifrado de 140 y lo lleva a `/mnt/k01b/copias` | no está en el repositorio, solo quien lo lee (`tools/copia_fuera.py`) |
| `/etc/coinalyze-bot`, `/var/lib/coinalyze-bot` | fuera a propósito, por lo dicho arriba |
| La llave del respaldo | en 140 y con el dueño; dentro del respaldo no va |

**Reponer minutos del order-flow** (140, como root). `coin-op repone-cinta --desde D --hasta D --venue V` dice
qué haría y lo contrasta con minutos oídos enteros; con `--escribe` guarda una copia de lo que quita y repone.
`D` es `AAAA-MM-DD` o una hora entera en UTC, `AAAA-MM-DDTHH`; el final no entra. Con horas, el contraste solo
mira minutos de dentro del tramo, así que el tramo tiene que empezar al menos cinco minutos enteros antes del
hueco. `--deshace COPIA --escribe` devuelve lo que había: sale 0 si vuelve todo, 1 si no se puede (y no toca
nada) o si quedan minutos que esa corrida no apuntó, y 3 si vuelve lo apuntado por una corrida que se cortó.
Sin argumentos lista las copias de `/var/lib/coinalyze/repone-cinta` y lo que ocupan. Nada las borra.

`coin-op repone-cinta --parte` no baja nada y no lleva venue ni fechas: busca los huecos repuestos a medias que siguen enteros y dice
cuántos minutos de cada uno ya tienen 60 s; con `--escribe` guarda copia y los parte, y solo queda abierto lo que falta. Se deshace como
las demás.

Un minuto solo se escribe si está probado que la bolsa lo dio entero: los números de operación siguen de uno en uno, o
lo leído suma exactamente el volumen de la vela de 1 minuto que publica. Si no, sale `PENDIENTE, sin probar que este
entero` con el motivo, el minuto se queda como estaba, los demás se escriben y la salida es 2: se repite la orden más
tarde. `probado por la vela publicada` quiere decir que falta un número de operación, pedido dos veces, y que el
volumen es el publicado.

`binance_usdm` tiene dos fuentes, y la salida dice de cuál sale cada hueco. Su API solo contesta a lo de las últimas
48 h; un hueco más viejo (o cuyo contraste lo es) sale del fichero público de cada día, que Binance publica al día
siguiente en `data.binance.vision`. Si la API falla, el hueco queda PENDIENTE: no se cambia de fuente. El fichero se
baja a `/var/tmp` (158 MB el de BTC del 2026-12-05; como mucho uno por activo a la vez, si queda 1 GB libre) y se
borra solo, aunque la corrida se corte. Si no vale entero (huella, cabecera, una fila repetida o de otro día) no se
repone nada de ese día y la salida es 1; si le falta una fila, solo esperan los minutos de alrededor. Para el primer
minuto del día y el último lee también el fichero de al lado (el de la víspera, entero). Para los dos cortes de diciembre, primero así y, si cada hueco dice
`contraste cuadra`, otra vez con `--escribe` al final:

```bash
coin-op repone-cinta --desde 2026-12-04 --hasta 2026-12-06 --venue binance_usdm
coin-op repone-cinta --desde 2026-12-19 --hasta 2026-12-20 --venue binance_usdm
```

OKX (`okx_spot`, `okx_swap`) sale solo de su fichero diario de static.okx.com, nunca de su API. El fichero de un día va de las 16:00
UTC de la víspera a las 16:00 UTC de ese día y suele salir entre las 23:15 y las 23:55 UTC. Si aún no ha salido no se escribe
nada de ese día, sus minutos quedan pendientes y la salida es 2: se repite más tarde. Un 403, un 418 o un 429 paran la bolsa entera
hasta otra corrida. Se compara el volumen de cada celda, no la cuenta de operaciones, que en OKX es otra.

Antes de reponer van los minutos que dicen 60 s y tienen menos que su fuente: `coin-op bordes-cinta`, con las mismas opciones que
`repone-cinta`, los lista y, con `--escribe`, baja sus segundos y declara su hueco. En vez del tramo acepta `--dia AAAA-MM-DD`, la
única forma de escribir en el 2026-11-23, que dentro de un tramo solo se lista. Sale 0 si pudo comparar todo, 1 si algo guardado no
está en su fuente o no hay con qué contrastar, y 2 si la fuente aún no da algún minuto. **Con un tramo o un día, solo en OKX guarda copia**: sale en la
lista de `coin-op repone-cinta` y se deshace igual, `coin-op repone-cinta --deshace COPIA --escribe`, después de deshacer lo que se
repuso encima. En las demás bolsas no hay vuelta, y la orden lo dice antes de empezar: el minuto solo sale del hueco reponiéndolo.

Los minutos cortos que no tienen un corte cerca se buscan de dos maneras, y las dos guardan copia en las nueve bolsas (se deshacen
como los de OKX):

- **Una lista.** Un fichero con la cabecera `venue<tab>minuto` y una línea por minuto (`binance_usdm<tab>2026-12-04T18:01`, en UTC). Se
  manda con `--recibe`, que lo deja en `/var/tmp/lista-cinta/filas.tsv`, y después se nombra por su sha256. `bordes-cinta` juzga esos
  minutos y ninguno más, y `repone-cinta` repone esos y ninguno más: ni los vecinos de su hora. Con una sola línea que no se entienda no
  se hace nada. La misma lista sirve para los dos.
- **Un tramo entero.** `bordes-cinta --todo --desde D --hasta D --venue V` compara todos los minutos de 60 s con el fichero de su día. Solo
  en Binance, Bybit y OKX, que publican uno.

Las dos miran también los minutos sin fila de cobertura (hasta el 2026-11-21 18:00Z el servicio solo escribía la de los cortos): si es
corto le ponen la fila y el hueco; si está entero lo dejan como está. `repone-cinta --grandes --desde D --hasta D --venue V` pone solo las
operaciones grandes que faltan en minutos que tienen todo su volumen; en Binance y Bybit.

```bash
sha256sum lista.tsv
coin-op bordes-cinta --recibe --sha256 HUELLA < lista.tsv
coin-op bordes-cinta --lista HUELLA
coin-op bordes-cinta --lista HUELLA --escribe
coin-op repone-cinta --lista HUELLA
coin-op repone-cinta --lista HUELLA --escribe
coin-op repone-cinta --grandes --desde 2026-11-25T13 --hasta 2026-11-25T14 --venue binance_usdm
```

Cada orden, primero así y, si lo que lista es lo que se espera, otra vez con `--escribe`. Una orden por bolsa, y en este orden. Las
del 2026-12-22, cuando haya salido el fichero del 23. Si una reposición dice que el contraste no cuadra, antes va su `bordes-cinta`:

```bash
coin-op repone-cinta --desde 2026-12-19T18 --hasta 2026-12-20 --venue okx_spot
coin-op repone-cinta --desde 2026-12-19T18 --hasta 2026-12-20 --venue okx_swap
coin-op bordes-cinta --desde 2026-12-04T22 --hasta 2026-12-06 --venue okx_spot
coin-op bordes-cinta --desde 2026-12-04T22 --hasta 2026-12-06 --venue okx_swap
coin-op repone-cinta --desde 2026-12-04T22 --hasta 2026-12-06 --venue okx_spot
coin-op repone-cinta --desde 2026-12-04T22 --hasta 2026-12-06 --venue okx_swap
coin-op bordes-cinta --desde 2026-12-22 --hasta 2026-12-23 --venue okx_spot
coin-op bordes-cinta --desde 2026-12-22 --hasta 2026-12-23 --venue okx_swap
coin-op repone-cinta --desde 2026-12-22 --hasta 2026-12-23 --venue okx_spot
coin-op repone-cinta --desde 2026-12-22 --hasta 2026-12-23 --venue okx_swap
```

Las del 4 y 5 de diciembre en `okx_swap` leen unos 80 millones de filas y ocupan un núcleo más de una hora: las dos órdenes corren con
`Nice=10`, por detrás de la captura en vivo. Si se corta la sesión, la corrida sigue en su unidad (`coinop-<orden>-<hora>`).
Una orden que falla sale con su código, lo dice su diario y su unidad no se queda cargada; si se cortó la sesión, el fallo se busca con
`journalctl -u 'coinop-*' --since today | grep -i failed`.

- **Contra la vela.** `tools/minutos_cortos.sql` (solo lee) escribe esa lista con los minutos de los futuros de Binance que dicen 60 s y
  suman menos que su vela desde el 2026-11-11: `psql -XAtq -f tools/minutos_cortos.sql > lista.tsv`. El 2026-12-24 eran tres:
  2026-12-15T12:33, 12-20T13:09 y 12-20T21:37. De las otras bolsas no hay vela
  guardada, y que no salgan no dice que estén enteras.

Un hueco que dice «minuto sin confirmar» es de un minuto que decía 60 s: perdió cinta por su tope y la conexión se cortó en el
siguiente. Sus operaciones oídas siguen ahí, pero no se sabe si son todas; queda en 59 s y la reposición lo toma como a los demás.

**Lo que ocupan de la línea.** Las órdenes de reposición (cinta, bordes, contado, sesiones, velas), la corrida diaria y
`coinalyze-recupera` bajan como mucho 1 MB por segundo cada una. `coin-op repone-oi` también, sin opción para cambiarlo. Una
bajada que no acaba en 5 minutos más lo que tardaría a la cuarta parte de su techo se corta y cuenta como un fallo de la red.
Se cambia con `--techo MEGAS` al final de la orden, de 0.1 a 10:
`coin-op bordes-cinta --lista HUELLA --techo 0.5`. Un fichero de 158 MB tarda así 2 min 45 s como poco, y más si la bolsa contesta lejos:
con 100 ms de ida y vuelta no se pasa de 0,8 MB/s, y con 40 ms, de 2, se pida el techo que se pida. Es prudencia, no el arreglo de los
cortes del socket de futuros: el 2026-12-24 los hubo a las 17:53, 18:04, 18:17 y 18:23Z sin ninguna bajada en marcha. Un corte durante una
orden no es motivo para pararla.

Las celdas de los minutos enteros viven `ORDERFLOW_CELL_RETENTION_DAYS` días. Un minuto que ya no las tiene se lista y no se baja.

**La cinta, sola cada día** (140, como root). `coinalyze-cinta.timer` lanza a las 02:45Z una corrida que hace lo de arriba con los tres
últimos días cerrados de Binance, Bybit y OKX: compara con el fichero público los minutos que dicen 60 s, baja los cortos y repone todos los
que faltan, con copia. Solo pide ficheros públicos, de uno en uno y con 5 s entre medias; no usa ninguna API. Coinbase, Bitget y Deribit no
publican fichero y siguen a mano. A esa hora aún no han salido los futuros de Binance del día anterior: se reponen la noche
siguiente. Se instala apagada y no toca ningún día anterior al de encenderla. Antes de la primera vez, con este
release desplegado, `coin-op desplegador-instala` y `coin-op puerta-instala`: el desplegador de antes ni la para ni la vuelve a arrancar.

```bash
coin-op cinta-diaria --seco        # qué haría ahora; baja los ficheros y no escribe nada
coin-op cinta-diaria --enciende
coin-op cinta-diaria --estado      # la última corrida: qué repuso, qué no y por qué, y los segundos repuestos de cada día
coin-op cinta-diaria --apaga       # si hay una corrida en marcha, la para; lo ya repuesto queda entero
```

- **Deshacer.** Primero `--apaga`: encendida, la corrida siguiente lo volvería a reponer. Después `coin-op repone-cinta` lista las copias, y
  `coin-op repone-cinta --deshace COPIA --escribe` devuelve cada una, de la más nueva a la más vieja.
- **De una en una.** Mientras corre (de 02:45Z a 06:05Z como mucho), `repone-cinta` y `bordes-cinta` dicen que hay otra orden en marcha y no
  hacen nada; si la orden a mano va antes, la que no hace nada es la corrida de ese día. Un despliegue la para sin dejar nada a medias y la
  vuelve a lanzar al acabar.
- **Qué noche se pierde.** Una orden de la cinta en marcha a las 02:45Z deja esa noche sin
  corrida: no se recupera hasta la siguiente. Los futuros de Binance de un día solo se pueden reponer la segunda y la tercera noche; perdidas las dos,
  sus minutos cortos quedan para una orden a mano.
- **Si una bolsa frena** (403, 418 o 429), la corrida para entera y `--estado` dice «PARO». No se lanza `--seco` ni ninguna orden que baje
  ficheros en los 30 minutos siguientes: el freno es de la dirección de producción, y cada orden empieza sin saber de la anterior.
- **Bybit.** Su fichero no numera las operaciones: vale para reponer si trae todo lo que se oyó ese día. Con un solo minuto en que traiga
  menos no se escribe nada de ese día y activo; se vuelve a mirar los dos días siguientes.
- **La puerta de 72 h** cuenta un minuto repuesto como cortado: reponer no quita segundos de corte, y uno que decía 60 s sin tenerlos
  empieza a contar.

`K138` lo mira cada noche: rojo si está encendida y no ha acabado una corrida en 30 h, o si quedan minutos cortos 72 h después de cerrar
su día, que la corrida ya no pide. Los de una bolsa que publicó tarde se reponen a mano con `repone-cinta`. Apagada, sale verde y lo dice.

**Poner bien las velas guardadas** (140, como root). `coin-op repone-velas --desde D --hasta D --intervalo I` compara cada vela de
esos días UTC (el de `--hasta` no entra) con la que sale de los ficheros públicos de órdenes agregadas de Binance USD-M, y dice las
que están mal (campo, la nuestra, la suya), las que faltan, las `parecidas` y las guardadas que la bolsa no tiene. Con `--escribe`
pone enteras las que están mal y las que faltan; no borra ninguna. Mal es: máximo o mínimo distintos, volumen o volumen comprador a
más del 1 % del volumen, o apertura o cierre a más del 0,05 %. El intervalo es `1min`, `5min`, `4hour`, `daily` o `ratio`
(`long_short_ratio`, donde solo pone las que faltan). Sale con 2 si algo quedó sin juzgar, y dice qué y por qué.

Un mes de BTC o de ETH es un fichero de 500 a 1.100 MB, y leerlo ocupa un núcleo varios minutos. Por eso se leen antes, en un servidor
que no es producción; no usa ninguna base ni la red:

1. `python tools/archivo/repone_velas.py --lee ZIP... --en CARPETA` con los ficheros de aggTrades ya bajados: el del mes cerrado, y los de los
   días del mes en curso; y el `trades` de un día con un agujero (abajo), si alguna vela suya hace falta. Uno que no vale lo dice y sigue con los demás; si es el de un mes, se le dan los de sus días.
2. `python tools/archivo/repone_velas.py --junta CARPETA` comprueba lo leído, lo deja en `CARPETA.tar` y dice su sha256, que es `$H`.
3. Desde 143, `harness/bin/prod coin-op repone-velas --recibe --sha256 $H < CARPETA.tar`, como el de `repara-diario` (aquí el tope es 256 MiB).
4. En 140, la prueba: baja y lee allí UNO de los ficheros, el que elija el operador (el de un día son segundos), y lo compara byte a byte con el
   recibido. Si no dice «igual byte a byte», no se sigue.

```
coin-op repone-velas --prueba BTCUSDT-aggTrades-2026-11-02.zip --sha256 $H
```

Con `--sha256` producción solo pide el CHECKSUM de cada fichero. Lo recibido no vale si es de otro fichero, de otros días, de otro lector
(`LECTOR`), si sus minutos no suman lo que dice o si la bolsa publica hoy otro fichero: lo dice, y esas velas quedan sin juzgar. Sin
`--sha256` hace lo mismo bajando y leyendo allí los ficheros enteros.

El orden, con el release ya desplegado y después de una pasada completa del proveedor. Los cuatro intervalos de vela en la misma sesión y
seguidos: con uno arreglado y otro no, K137 sale rojo. `--hasta` es el día siguiente al último leído:

```
coin-op repone-velas --desde 2026-08-01 --hasta 2026-12-23 --intervalo 1min --sha256 $H
coin-op repone-velas --desde 2026-07-01 --hasta 2026-12-23 --intervalo 5min --sha256 $H
coin-op repone-velas --desde 2025-11-01 --hasta 2026-12-23 --intervalo 4hour --sha256 $H
coin-op repone-velas --desde 2024-08-01 --hasta 2026-12-23 --intervalo daily --sha256 $H
coin-op repone-velas --desde 2026-08-18 --hasta 2026-12-23 --intervalo ratio
```

- Cada una, primero así y luego con `--escribe`: `filas` es la suma de `distintas` y `faltan`. Otra vez sin `--escribe` tiene que decir
  `distintas=0 faltan=0`. `ratio` no usa lo recibido: pide sus propios ficheros, que son pequeños.
- Se para, sin escribir, si `sobran` no es 0, si en una `distinta` nuestro volumen es mayor que el de la bolsa, si un «sin juzgar» da un motivo
  que no se esperaba o si sale con 1.
- La de `1min` mira además las de `5min`, `4hour` y `daily` y las sesiones cerradas que contienen los minutos que cambia, o que cambió en otra
  corrida (los dice su marca), y las deja con su suma por poco que se aparten: cada grupo es un lote suyo, con su `--deshace`. Una sesión solo
  se toca si sus dos días entran en el tramo y tiene todas sus velas; si no, la línea dice qué falta y la salida es 2.
- Después de las cuatro de vela, K137 tiene que salir verde.
- Después, una pasada horaria de `daily` (la hora está en `metric_baseline.updated_at`) y, con las velas ya buenas,
  `coin-op repone-sesiones` para las sesiones cerradas que las usan; al acabar, K81 en verde. `coin-op repara-diario` no sirve para esto:
  solo llena celdas vacías.

Los meses van enteros para que los cuatro intervalos salgan de los mismos ficheros. Sin `--sha256`, julio de 2025 en `daily` va en dos órdenes
(del 1 al 31 y del 31 al 1 de agosto): el fichero de ese mes de SOL repite una orden y se rechaza entero, y así salen los de sus días.

Cada petición sale 2 s después de la anterior y ninguna va a la API de la bolsa. Cada tramo puesto deja una marca en `data_gap`
(`detection_source='tools.archivo.repone_velas'`): con ella, el proveedor no la vuelve a pisar. Una copia por lote queda en
`/var/lib/coinalyze/repone-velas`; `coin-op repone-velas --deshace LOTE` dice lo que devolvería y con `--escribe` lo devuelve, o nada si
alguien cambió una fila después. Al deshacer `daily` o `4hour`, el proveedor vuelve a mandar.

Lo que se calcula con ellas: `metric_baseline`, los percentiles y las zonas salen de la vela guardada y se corrigen en su siguiente
pasada; las sesiones ya cerradas, con `coin-op repone-sesiones`; lo que se apuntó en su momento (señales, entradas y sus resultados,
`metrics_snapshot`, `daily_verdict_snapshot`) se queda como se vio.

Lo que la fuente no tiene: el 2026-10-27, de 00:02:46 a 00:30:05Z, los ficheros de órdenes de las tres monedas no traen ninguna. La bolsa sí operó: su fichero de velas de un minuto trae ese rato, y el de operaciones sueltas (`trades`), cada operación. Y el de BTC del
2026-06-04 salta 664 operaciones sueltas entre dos órdenes seguidas, a las 00:24:48Z: tampoco se juzgan sus velas de 4hour y daily.

**Un agujero de las órdenes, desde el fichero `trades`.** Los minutos que un agujero así toca salen del `trades` del mismo día, y solo si a
alguna vela de ese rato le hace falta: no está, se aparta de la que publica la bolsa, tiene un hueco declarado o ya la puso esta orden. Si
no, se queda «sin juzgar» como siempre y no se pide nada más que el fichero de velas de ese día. Un minuto vale con tres cosas, y si falla
una se queda sin juzgar y la línea dice cuál: sus operaciones suman exactamente lo que dice la vela publicada (volumen, cuenta y volumen
comprador), juntándolas salen los minutos de fuera del agujero iguales que en las órdenes (el 99,5 %), y no le faltan más de cinco números
de operación seguidos (`SIN_NUMERO`; que falten sueltos es lo normal en ese fichero). No se mezcla un minuto de los dos
ficheros. La fila que queda en `data_gap` dice en `repone.trades` qué minutos salieron de él. No se prueban el primer minuto del día ni el
último, que no tienen dentro del fichero una operación a cada lado. Leer el de BTC o el de ETH de ese día ocupa un núcleo unos 15 s y
menos de 100 MB; con `--sha256` tiene que venir en lo recibido, y si no viene se dice.

La orden de ese día lleva los dos días de la sesión que contiene las 00:03Z (de 13:30 a 13:30Z), para que también la compare:

```
coin-op repone-velas --desde 2026-10-26 --hasta 2026-10-28 --intervalo 1min
```

Lo que hace ese día, ensayado con las filas de producción del 2026-12-25: por moneda corrige la vela de las 00:02Z, que se guardó a medias, y
pone las 28 de 00:03 a 00:30Z, que faltan todas, no solo la de las 00:03Z; en total, 87 de 1min, 25 de 5min, 9 de 4hour, 6 de daily y 3
sesiones. Se cierran los seis huecos abiertos y los 348 archivados de ese rato, y K04 queda en verde. Sale 2 aunque todo vaya bien: la sesión
del 26, que tiene minutos repuestos antes, empieza el 25 y se dice «sin mirar». La segunda vez no escribe nada.

Un hueco declarado de esas velas no lo cierra nada solo si tiene alguna guardada dentro. `coin-op repone-velas --desde 2026-10-27 --hasta
2026-10-28 --intervalo 1min --certifica` dice cuáles cerraría y por qué, y con `--escribe` las cierra como «la bolsa no lo tiene»: la fila
guarda la pregunta, los ficheros con su sha256, cuándo se miró y qué contestó, y K04 la vuelve a comprobar. No escribe ninguna vela, no
acepta un fichero al que le salten los números de orden, y si el fichero trae la vela lo dice y no cierra nada. Tampoco cierra la que la bolsa
publica con alguna operación en su fichero de velas de un minuto: es el caso de las seis filas de ese día, que cierra la orden de arriba al poner sus velas. `--deshace LOTE --escribe`
las vuelve a abrir. Vale para `1min` y `5min`, con más de nueve días.

**Declarar un libro que se guardó parado** (140). Un libro cuya conexión sigue entregando lo de los otros, y que ya no se mueve, se guardaba
como bueno hasta CIN1-R. Lo dice la columna `ts_libro` de `libro_minuto` (y de `libro_foto`, mientras dure): es la hora del último cambio que
se aplicó, y en un libro parado se repite foto tras foto. `coin-op hueco-libro --desde 2026-12-15T00 --hasta 2026-12-15T03 --venue
coinbase_spot --activo BTC` dice qué tramo declararía y con qué prueba; con `--escribe` abre el hueco (`libro_sin_cobertura`, con la prueba en
la fila) y baja los segundos de los minutos que aún digan más de los que valen. Lo ya declarado no se repite, y un tramo que se sale de las
horas pedidas no se escribe. `--deshace LOTE --escribe` lo devuelve como estaba.

**Poner la configuración de nginx** (140, como root). Ningún despliegue la instala: si un release cambia
`deploy/nginx/coinalyze.conf`, `coin-op nginx-instala` enseña qué cambiaría en el fichero vivo, y con `--escribe` lo hace.
Es el único camino: el fichero vivo lleva el token interno, y ni se edita a mano ni se pasa el token en los argumentos de una
orden (los ve cualquier usuario de la máquina mientras corre). Los `__HUECOS__` del fichero del release (hoy, ese token) se
rellenan con lo que tenga el vivo. Un valor solo sale por pantalla si esa misma directiva está, letra por letra, en el
fichero de nginx de algún release de `/opt/coinalyze/releases`; de lo demás se ve el nombre y `«valor oculto»`, y un
comentario que no es de ningún release se ve `# ***`. Si el vivo tiene una directiva
que el release no trae (alguien lo cambió a mano), o falta el valor de un hueco, dice cuál y en qué línea y no escribe
nada; no cuenta como cambio a mano lo que dejó o devolvió el propio verbo, ni que después cambiara el token: el vivo se
reconoce si es, byte a byte, el fichero de un release de la máquina, o una copia ya devuelta, con los valores que él mismo
lleva. Un release que abriría la página sin clave (sin
`auth_basic` o sin su fichero en el servidor con TLS, con `auth_basic off` o con `satisfy any`) se rechaza antes de escribir
(rc 2). El fichero vivo acaba `0640` de `root:root`, o más cerrado si ya lo estaba, aunque el contenido no cambie: nginx lo
lee siendo root y sus obreros no lo necesitan. Al escribir: copia en `/var/lib/coin-op-nginx` (de root,
cerrada, fuera de lo que nginx incluye; nada las borra, y llevan el token), `nginx -t`, recarga (nunca reinicio) y
comprobación desde la propia máquina; si algo falla, vuelve lo de antes. `coin-op nginx-instala --deshace` enseña la vuelta
a la última copia y `--deshace --escribe` la hace, salvo que alguien haya cambiado el vivo a mano después. Si un
comentario de la copia cita un token de antes, dice en qué línea, sin enseñarlo. Si lo que cambió
es el token, la copia vuelve con el de hoy en la cabecera y lo demás como estaba; si no se sabe hacer (el release que puso el
vivo ya no está en la máquina, o la copia lleva el token en otro sitio), rc 2 y la orden que lo arregla, para pegarla tal cual.
Con cualquier rc 2 el fichero se queda como está: se dice su modo y, si alguien más puede leerlo, la orden que lo cierra.

Lo que no sabe hacer. Volver dos versiones atrás: tras un rc 3, `--deshace` dice «ya es el de antes»; se activa el release de
entonces y se instala el suyo. Un release que cambia de nombre la cabecera del token: rc 2.

**Lo que no acaba, en nginx.** Un websocket o un stream necesita su bloque en `deploy/nginx/coinalyze.conf`: detrás de
`location /` el websocket no abre y un stream se junta y se corta a los 30 s. Hoy son dos, `/api/stream` (el panel viejo, `/panel`) y
`/api/libro/vivo` (`/libro`), y `tests/test_ngxt_rutas_largas.py` falla si el programa tiene otro sin bloque. Los dos gastan de la
misma cuenta: cuatro conexiones a la vez por dirección, sumadas. La quinta recibe un 503 de nginx: `/libro` pasa a pedir el libro
cada segundo y reintenta el websocket cada 30; `/panel` se queda sin sus cifras en vivo hasta recargarlo.

**El token en nginx.** `scripts/configure_secrets.sh` lo lleva de `/etc/coinalyze/coinalyze.env` al fichero vivo, que deja
`0640` de `root:root`, lo prueba y recarga; ningún secreto va en los argumentos de una orden. No vuelve atrás si `nginx -t`
falla, porque el entorno ya lleva el token nuevo: dice el sitio del error y que no está en vigor. Solo dice «Hecho» después
de mirar que el fichero que nginx tiene activado lleva ese token en todas sus cabeceras `X-Internal-Token`, estén escritas en
una línea o en varias. Si no hay ninguna, o alguna no se sabe cambiar, lo dice, sale con 2 y el sitio sigue como estaba. Con
`--solo-nginx` hace solo eso, sin preguntas y sin tocar nada más:
`bash /opt/coinalyze/current/scripts/configure_secrets.sh --solo-nginx`. La
página contesta con el token nuevo cuando se reinicia la API: `sudo systemctl restart coinalyze-api`, que el guion dice al
acabar. El bot y su vigía lo leen de sus propios ficheros de `/etc/coinalyze-bot/`, que este guion no toca.

**Rotar una clave no cambia nada más (OPE-1).** Con preguntas, ENTER deja el valor que hay ahora, también en las dos listas de redes. Lo
que no es un secreto (las retenciones, los topes, `TRUSTED_HOSTS`) solo se escribe si la clave no está en el fichero. Al acabar dice por su
nombre qué claves ha cambiado, nunca un valor, y cuántas faltaban y ha añadido con el de fábrica; si se corta a medias, también. Antes
devolvía `HARD_DATA_RETENTION_DAYS` a 14, y la pasada siguiente de `coinalyze-daily` borraba lo anterior.

Un corte de golpe (`kill -9`) puede dejar un `.coinalyze.secretos` o `.coinalyze.env.secretos` que solo lee quien ya podía
leer el suyo; lo quita la siguiente corrida.
Corre de una en una, con preguntas o con `--solo-nginx`: la segunda espera diez segundos y, si la otra no ha acabado, sale con 1
sin haber tocado nada. El cerrojo es `/etc/coinalyze/.configure_secrets.lock`, vacío y `0600` de root: ningún otro usuario
puede tomarlo. No hace falta borrarlo: lo que cuenta es quién lo tiene abierto, no que exista.

La máquina no tiene la clave de Basic Auth, así que por nginx se comprueba el 401 con todas las cabeceras, y el 200 directo
a la API con el token del fichero. El 200 por nginx se mira desde 143: `harness/bin/api /api/healthz`. La comprobación del
límite deja unos cientos de líneas de `127.0.0.77` y `127.0.0.78` en los registros de nginx; no gasta el cupo de nadie ni
llega a la API. Salidas: 0 hecho o nada que hacer, 1 no se pudo empezar, 2 no vale lo que hay (en las dos no se cambia
nada), 3 se probó y se volvió a lo de antes, 4 quedó algo por mirar, y lo dice. Si se corta a medias, el fichero está
entero, el viejo o el nuevo: la misma orden sin `--escribe` dice cuál y cómo acabar o volver.

**El log de Postgres sin los datos del bot** (140, como root). `coin-op log-bot-calla` dice qué tiene puesto el rol
`coinalyze-ai` y qué haría; con `--escribe` le pone `log_error_verbosity = terse`, y el log guarda el mensaje de un error
y su sentencia, sin la fila rechazada. No toca otra cosa del rol y se puede repetir. Lo que había queda guardado en
`/var/lib/coin-op`, y `--deshace --escribe` lo devuelve (si nadie lo cambió después). No reinicia el bot, que lo toma al
conectar de nuevo: `systemctl restart coinalyze-bot`. Los valores de las sentencias lentas los calla
`coin-op pg-conf-instala`. `K127` sale en rojo mientras falte uno de los dos y dice la orden.

### Lo que la base escribe en el disco del nodo (NV-1)

Postgres escribe varias veces lo que guarda: el registro de cambios (WAL), las páginas en cada punto de control y los ficheros
temporales de las sentencias que no caben en `work_mem`. `10-coinalyze-recarga.conf` comprime las páginas enteras del WAL
(`wal_compression = lz4`) y separa los puntos de control 10 minutos (`checkpoint_timeout`). `fsync`, `synchronous_commit` y
`full_page_writes` siguen como vienen: lo confirmado no se pierde en un corte.

Se instala en 140, como root, con `coin-op pg-conf-instala`, sin reiniciar. Enseña en `cambios:` los dos ajustes y debajo de
`pending_restart:` no tiene que salir nada; si el `coin-op` instalado es anterior no enseña los cambios (antes,
`coin-op puerta-instala`). Si el servidor no acepta el fichero, el verbo devuelve solo el de antes. Para volver más tarde se
activa el release anterior y se repite el verbo. `pg-conf-retira 10-coinalyze-recarga.conf` no vale para esto: quita los
catorce ajustes. Hasta instalarlo, `K127` sale en rojo.

Para medir, esta consulta, que solo lee (`harness/bin/prodsql` desde 143), dos veces con 24 horas entre medias; lo escrito es la
resta. Si `desde` cambia entre las dos, las cuentas empezaron de cero y hay que repetir:

```sql
SELECT now() AS ahora, stats_reset AS desde, 'wal' AS que, round(wal_bytes / 1e9, 2) AS gb, wal_fpi AS veces FROM pg_stat_wal
UNION ALL
SELECT now(), max(stats_reset), 'tablas: ' || backend_type, round(sum((coalesce(writes, 0) + coalesce(extends, 0)) * op_bytes) / 1e9, 2),
       sum(coalesce(writes, 0) + coalesce(extends, 0))::bigint
  FROM pg_stat_io GROUP BY backend_type HAVING sum(coalesce(writes, 0) + coalesce(extends, 0)) > 0
UNION ALL
SELECT now(), stats_reset, 'puntos de control', round(buffers_written * 8192 / 1e9, 2), num_timed + num_requested FROM pg_stat_checkpointer
UNION ALL
SELECT now(), stats_reset, 'temporales', round(temp_bytes / 1e9, 2), temp_files FROM pg_stat_database WHERE datname = current_database()
ORDER BY que;
```

En `wal`, `veces` son las páginas enteras; en `tablas`, los bloques; en `puntos de control`, los puntos (sus GB ya están en
`tablas: checkpointer`); en `temporales`, los ficheros. Antes de NV-1, el 2026-12-23, en las 21,7 h desde que arrancó la base:

| Qué | GB | Veces |
|---|---|---|
| WAL | 15,8 | 901.233 páginas enteras |
| Puntos de control | 14,0 | 260 |
| Tablas que crecen | 5,4 | |
| Autovacuum y escritor de fondo | 3,8 | |
| Temporales | 7,5 | 312 ficheros |
| Todo lo que recibió el disco de 140 | 89 | |

Tras un corte de luz la base repasa el WAL desde el último punto de control antes de atender. En el servidor
de pruebas, compartido, muy cargado y leyendo todo del disco: 230 MB de WAL (lo peor de una hora normal con 10 minutos entre
puntos), de 16 a 45 s; 350 MB (lo mismo con 15), de 22 a 35 s; 730 MB (una hora normal entera, o una con el doble de actividad y
15 minutos), de 48 a más de 64 s. Por eso son 10 y no 15.
Lo que tardó de verdad queda en el log de Postgres: `redo done at ... elapsed: N s`.

### La vela de un minuto que llegó corta se corrige sola (VEL-3)

Al proveedor de `ohlcv` se le escapan operaciones: unas dos veces cada tres días un minuto queda con menos volumen del que hubo, en las tres
monedas a la vez, y sus respuestas siguientes vienen igual de cortas. La ingesta lo mira cada 10 minutos (`app/vela_contraste.py`), sobre los
minutos cerrados de hace entre 5 minutos y 48 horas. Compara cada uno con lo que oyeron nuestras dos capturas y, donde no lo oyeron entero e
igual, con la vela pública de Binance. Si le falta más del 0,5 %, pide a la bolsa las órdenes de ese minuto y, solo si prueban que está
entero, pone la vela de 1 minuto y vuelve a sumar la de 5 minutos que la contiene (si esa la puso `coin-op repone-velas`, ya está entera y no la
toca). Las de 4 horas y del día no las toca: si a una de esas le falta
el máximo o el mínimo que estaba en el minuto corregido, K137 lo dice y la pone `coin-op repone-velas`. Un minuto que falta del todo no es
suyo: es de `recupera_huecos.py`.

**Cómo verlo.** Una línea por vela en el registro de `coinalyze-ingest`, `vela_corregida`, con la moneda, el minuto y sus ocho campos antes y
después. Y el latido `ingest:velas`, con las corregidas en 24 horas, las pendientes, las que no se han podido probar y, si la bolsa pidió parar,
hasta cuándo. Su estado es siempre `ok`: lo que quede mal lo dice K137. Las corregidas, con lo que había:

```sql
SELECT g.id, g.symbol, g.start_ts, g.recovery_metadata->'repone'->'antes'->'1min'->>'volume' AS antes, o.volume AS ahora,
       g.recovery_metadata->'repone'->>'deshecha' AS deshecha
  FROM data_gap g JOIN ohlcv o ON o.symbol = g.symbol AND o.interval = '1min' AND o.ts = g.start_ts
 WHERE g.status = 'recovered' AND g.feed = 'ohlcv_1min' AND g.recovery_metadata->'repone'->>'quien' = 'app.vela_contraste'
 ORDER BY g.start_ts DESC;
```

**Cómo deshacer una.** Con su `id`, en `psql -v ON_ERROR_STOP=1 -v id=...`. Devuelve la vela de 1 minuto como estaba y lo apunta en la marca, que se
queda: ni el proveedor ni la ingesta la vuelven a cambiar. Solo toca lo que sigue siendo lo que puso la corrección, que también está en la marca:

- Si alguien escribió después ese minuto, no hace nada. Deshacer dos veces, tampoco.
- La de 5 minutos vuelve a la de antes si nadie la ha tocado. Si después se sumó otra vez (otra corrección del mismo tramo, u otro minuto que mejoró
  el proveedor), se suma con el minuto devuelto y se queda lo demás, sin bajar de como estaba antes de la primera corrección. Si esa otra suma ya la
  había bajado de ahí, no la vuelve a subir. Si para no bajar habría que perder lo de otro minuto, si es otra cosa, o si la puso
  `coin-op repone-velas`, se queda como está.

Contesta cuántas velas de 1 minuto, cuántas de 5 y cuántas marcas ha cambiado: `1|1|1`, `1|0|1` si la de 5 se queda, o `0|0|0` si no había nada que
deshacer. Con un lote de `coin-op repone-velas` es distinto: `--deshace` quita sus marcas, y si alguno de sus minutos de 1min tiene menos de 48 horas
y vuelve a quedar corto, la ingesta lo corrige otra vez a los pocos minutos. Si no se quiere, primero se apaga (abajo).

Si se deshace un minuto de hace pocas horas, K24 puede salir rojo esa noche: compara los marcos de una de las cinco últimas horas con las velas, y los
que se guardaron entre la corrección y el deshacer vieron la corregida.

```sql
BEGIN;
SET LOCAL lock_timeout = '2s';
LOCK TABLE ohlcv IN SHARE ROW EXCLUSIVE MODE;
WITH marca AS (  -- si su vela de 1 minuto es todavia la que puso
  SELECT g.id, g.symbol, g.start_ts AS ts, date_bin('5 minutes', g.start_ts, 'epoch') AS tramo, g.recovery_metadata->'repone' AS r
    FROM data_gap g JOIN ohlcv o ON o.symbol = g.symbol AND o.interval = '1min' AND o.ts = g.start_ts
   WHERE g.id = :id AND g.recovery_metadata->'repone'->>'quien' = 'app.vela_contraste' AND NOT g.recovery_metadata->'repone' ? 'deshecha'
     AND to_jsonb(o) @> (g.recovery_metadata->'repone'->'puesto'->'1min')),
suma AS (  -- sus cinco minutos sumados: como estan (hoy) y con el de antes en su sitio (vuelta)
  SELECT x.como, (array_agg(v.open ORDER BY v.ts))[1] AS open, max(v.high) AS high, min(v.low) AS low,
         (array_agg(v.close ORDER BY v.ts DESC))[1] AS close, sum(v.volume ORDER BY v.ts) AS volume, sum(v.buy_volume ORDER BY v.ts) AS buy_volume,
         sum(v.tx)::bigint AS tx, sum(v.btx)::bigint AS btx
    FROM marca c JOIN ohlcv m ON m.symbol = c.symbol AND m.interval = '1min' AND m.ts >= c.tramo AND m.ts < c.tramo + interval '5 minutes'
                             AND m.ts = date_trunc('minute', m.ts)
         CROSS JOIN (VALUES ('hoy'), ('vuelta')) x(como)
         CROSS JOIN LATERAL jsonb_populate_record(m, CASE WHEN x.como = 'vuelta' AND m.ts = c.ts THEN c.r->'antes'->'1min' ELSE '{}' END) v
   GROUP BY x.como HAVING count(*) = 5),
cinco AS (  -- lo que le toca a la de 5 minutos; NULL, si no es cosa de la correccion
  SELECT c.symbol, c.tramo, CASE
           WHEN to_jsonb(o) @> (c.r->'puesto'->'5min') THEN coalesce(nullif(c.r->'antes'->'5min', 'null'), to_jsonb(q))
           WHEN (o.open, o.high, o.low, o.close, o.tx, o.btx) = (h.open, h.high, h.low, h.close, h.tx, h.btx)
                AND abs(o.volume - h.volume) <= 1e-9 * h.volume AND abs(o.buy_volume - h.buy_volume) <= 1e-9 * h.volume
           THEN CASE WHEN f.high > o.high OR f.low < o.low OR f.tx > o.tx OR f.btx > o.btx OR f.volume > o.volume * (1 + 1e-6)
                     THEN to_jsonb(q)  -- la otra suma ya la habia bajado: no se sube
                     WHEN f.high > q.high OR f.low < q.low OR f.tx > q.tx OR f.btx > q.btx OR f.volume > q.volume * (1 + 1e-6)
                     THEN CASE WHEN q.high > f.high OR q.low < f.low OR q.tx > f.tx OR q.btx > f.btx OR q.volume > f.volume * (1 + 1e-6)
                               THEN NULL  -- ninguna de las dos lo tiene todo: se queda
                               ELSE to_jsonb(f) END
                     ELSE to_jsonb(q) END
         END AS fila
    FROM marca c JOIN ohlcv o ON o.symbol = c.symbol AND o.interval = '5min' AND o.ts = c.tramo
         LEFT JOIN suma h ON h.como = 'hoy' LEFT JOIN suma q ON q.como = 'vuelta'
         LEFT JOIN LATERAL (SELECT a.* FROM data_gap d CROSS JOIN LATERAL jsonb_populate_record(NULL::ohlcv,
                                   nullif(d.recovery_metadata->'repone'->'antes'->'5min', 'null')) a
                             WHERE d.feed = 'ohlcv_1min' AND d.symbol = c.symbol AND d.start_ts >= c.tramo AND d.start_ts < c.tramo + interval '5 minutes'
                               AND d.recovery_metadata->'repone'->>'quien' = 'app.vela_contraste' ORDER BY d.id LIMIT 1) f ON true
   WHERE NOT EXISTS (SELECT 1 FROM data_gap r WHERE r.feed = 'ohlcv_5min' AND r.symbol = c.symbol AND r.start_ts <= c.tramo AND r.end_ts > c.tramo
                        AND r.status = 'recovered' AND r.detection_source = 'tools.archivo.repone_velas')),
de_una AS (
  UPDATE ohlcv o SET (open, high, low, close, volume, buy_volume, tx, btx) = (v.open, v.high, v.low, v.close, v.volume, v.buy_volume, v.tx, v.btx)
    FROM marca c CROSS JOIN LATERAL jsonb_populate_record(NULL::ohlcv, c.r->'antes'->'1min') v
   WHERE o.symbol = c.symbol AND o.interval = '1min' AND o.ts = c.ts RETURNING 1),
de_cinco AS (
  UPDATE ohlcv o SET (open, high, low, close, volume, buy_volume, tx, btx) = (v.open, v.high, v.low, v.close, v.volume, v.buy_volume, v.tx, v.btx)
    FROM cinco c CROSS JOIN LATERAL jsonb_populate_record(NULL::ohlcv, c.fila) v
   WHERE c.fila IS NOT NULL AND o.symbol = c.symbol AND o.interval = '5min' AND o.ts = c.tramo
     AND (o.open, o.high, o.low, o.close, o.volume, o.buy_volume, o.tx, o.btx) <> (v.open, v.high, v.low, v.close, v.volume, v.buy_volume, v.tx, v.btx)
  RETURNING 1),
apunta AS (
  UPDATE data_gap g SET recovery_metadata = jsonb_set(g.recovery_metadata, '{repone,deshecha}', to_jsonb(now())) FROM marca c WHERE g.id = c.id RETURNING 1)
SELECT (SELECT count(*) FROM de_una) AS de_un_minuto, (SELECT count(*) FROM de_cinco) AS de_cinco, (SELECT count(*) FROM apunta) AS marcas;
COMMIT;
```

**Los resultados ya guardados.** Los de las señales y los de las entradas esperan 42 minutos antes de guardarse, y la corrección llega normalmente
antes de 17. Si llega más tarde (la bolsa no contestó, o pidió parar), un resultado guardado puede no salir igual al recalcularlo: K22 y K107 lo
dirían. Los que tienen dentro un minuto corregido después de guardarse:

```sql
SELECT count(DISTINCT so.outcome_id) AS senales
  FROM data_gap g JOIN signal_observation o ON o.symbol = g.symbol
  JOIN signal_outcome so ON so.observation_id = o.observation_id AND so.window_start <= g.start_ts AND so.window_end > g.start_ts
 WHERE g.status = 'recovered' AND g.feed = 'ohlcv_1min' AND g.recovery_metadata->'repone'->>'quien' = 'app.vela_contraste'
   AND so.status = 'evaluated' AND so.finalized_at < g.recovered_at;
```

**La cuota.** Como mucho una petición cada 2 segundos y 300 de peso en 5 minutos. Con un 403, 418 o 429 para 30 minutos, o lo que pida la bolsa si es
más, y un reinicio no la despierta antes. Para que no pregunte nada en 30 días, sin desplegar, y para que vuelva
(si una pasada estaba esperando su cuota, hasta 5 minutos después):

```sql
INSERT INTO external_api_rate_event(provider, ts, units) VALUES ('binance_velas', now() + interval '30 days', 300);
DELETE FROM external_api_rate_event WHERE provider = 'binance_velas' AND units >= 300;
```

**Si se vuelve a un release anterior.** Al parar bien, la ingesta quita su latido. Si la mataron sin dejarla parar, la fila se queda vieja y
`/api/healthz` dice `degraded`: `DELETE FROM pipeline_heartbeat WHERE service = 'ingest:velas';`

### Si calla el proveedor de derivados: qué se rellena y qué no (PROV-1)

`coinalyze-recupera` (cada 30 min) le pide al proveedor lo que falta. Si no lo da y al hueco le queda menos de un cuarto de su plazo
(6 h de 24 en las velas de 1 min, 48 de 192 en las de 5, 50 de 200 en los largos y cortos), lo rellena con lo que publica Binance, y la
fila de `data_gap` dice de dónde salió (`recovered_by`): la cinta propia, el fichero diario de operaciones, el fichero diario `metrics`
o la API de cuentas. El interés abierto y el funding previsto de Binance salen de la captura propia (L62).

Dos series no se rellenan solas, porque lo que publica la bolsa no es la cifra que da el proveedor:

- El funding pagado: tras el cobro, el proveedor sigue 15 minutos con la tasa anterior en 30 de los 63 cobros mirados. Si no vuelve en
  192 h, esas barras se pierden.
- El interés abierto de Bybit: la apertura y el cierre de cada 5 min difieren del proveedor en 7 a 20 de cada 100 barras, y el máximo y
  el mínimo no los publica. A mano, `coin-op repone-oi`, con su fuente apuntada.

El proveedor deja sin publicar algún bucket suelto de la cuenta de largos y cortos, sobre todo de SOL: del 2026-12-07 al 13 dio de 259
a 270 de los 288 de cada día (BTC y ETH, de 286 a 288). No es que se le pida pronto: se le vuelve a pedir cada 5 min durante 26 h y sigue
contestando sin él. Esos huecos se archivan a los 5 o 10 min (`source_response_absence`) y no esperan a que se agote el plazo: en cuanto
sale el fichero diario de Binance, la corrida siguiente los rellena con él. Lo mismo las velas archivadas. Si el fichero tampoco lo trae,
se mira tres veces, y la fila se queda archivada con el motivo en `recovery_metadata.fichero_publico`.

Tampoco se rellena lo de otra bolsa, ni un minuto en el que a la propia Binance le faltan operaciones: el
2026-10-27 perdió las de 00:02:46 a 00:30:05, y el número de sus órdenes no salta, pero el de sus operaciones sueltas sí. El latido
(`/var/lib/coinalyze-recupera/latido.json`) lleva `rellenados:<serie>:<fuente>`, `publico_avisos` (qué no se pudo usar y por qué),
`publico_frenado` (Binance contestó 403, 418 o 429: esa corrida no le pide más) y, cuando el proveedor vuelve,
`contraste_publico`: cuántas de las nuestras da iguales y cuántas distintas. La nuestra se queda. `RECUPERA_PUBLICO=0` en el entorno
de la unidad lo apaga todo.

### Lo que el proveedor no mandó (ING-1)

Si falla una de las seis series del ciclo de métricas, las otras cinco se guardan. El ciclo acaba en error, como antes, no publica foto y la
serie que falta queda declarada en `data_gap`. Pasados 150 s de ciclo no se piden más series: las que quedan salen como «no se pidio».

La foto no da por actual lo viejo, lo diga o no un hueco. Con la última vela de 1 min a más de 3 minutos del corte salen sin dato el precio y
las cifras de futuros; con la última barra de 5 min a más de 15, el interés abierto, el funding o el funding previsto, cada uno por la suya.

Un cubo sin liquidaciones es normal y no se dice. Falta de verdad cuando nuestro canal en directo de Binance oyó 10.000 USD o más en el tramo sin
filas, o cuando les faltan 24 cubos seguidos (dos horas) a las tres monedas a la vez; en cuatro meses lo más largo en calma fueron 14. Por debajo
de 10.000 USD no se dice: el proveedor se deja algún suceso suelto (del 15 al 21 de diciembre, cinco cubos, 3.919 USD el mayor) y la suma de 24 h
queda corta en eso. Al final de la ventana vale además, para una moneda sola, el límite de 36 del latido.

- Si falta **el final**, el latido `ingest:liquidations_history` certifica solo hasta el último cubo que vino. Con 36 cubos
  (3 h) se pone `degraded` con `missing_tail`, a la vez que `ingest:metrics_5m`: el límite de `healthz` no cambia.
- Si falta **en medio**, hay una fila en `data_gap` con `feed='liquidations_history'`, y el latido `ingest:metrics_5m` da la alarma
  `liquidations@binance` en la pasada que la declara. Se cierra sola si el proveedor lo trae.
- Mientras tanto la suma de 24 h de la foto sale sin dato en las tres monedas, aunque falte en una: el certificado es una sola ventana (ING1-N9).

| Línea del journal | Qué dice |
|---|---|
| `ingest_endpoint_failed serie=…` | esa serie no contestó; las demás se guardaron |
| `metrica_marca_desalineada table=…` | el proveedor mandó una fila con la hora fuera de los 5 minutos; no se guardó |
| `ratio_posiciones_vacia` | respuesta vacía a un tramo de varios cubos: se vuelve a pedir a los 10, 40, 160 y 640 min, y después se da por perdido |

```sql
SELECT symbol, start_ts, end_ts, status, detection_reason FROM data_gap
 WHERE feed = 'liquidations_history' ORDER BY start_ts DESC LIMIT 20;
```

### Una fuente que calla (VIG-1)

`/api/healthz` publica `orderflow`, `libro` y `derivados*` como informativos: una bolsa callada no pone `degraded` ni deshace un
despliegue. Quien lo dice es `coinalyze-bot-vigia` (cada 5 min), por Telegram: un aviso cuando una fuente entera (todas
sus bolsas a la vez) lleva 30 min (cinta y libro; con los 3 que tarda en escribirse un minuto) o 60 (lo demás) sin una lectura
**buena**, y otro cuando vuelve, con lo que duró. Una bolsa o un activo solos, o varias bolsas sin ser todas: a los 180 min. Lo que cae a la vez es un solo aviso. La lectura buena sale de las filas (`orderflow_cobertura`, `libro_cobertura`,
`derivados_vivo`), no del latido; `/estado` y el parte dicen, desde los 10 min, «sin lectura buena desde las HH:MM (CDMX)».

No avisa (ya hay otro aviso) de lo que cayó a menos de 10 min de un despliegue revertido o crítico, o con la máquina apagada;
eso solo sale en `/estado` y en el parte. El rol del bot (`coinalyze-ai`) tiene que poder leer cuatro tablas:
`pipeline_heartbeat`, `orderflow_cobertura`, `libro_cobertura` y `derivados_vivo`. El permiso lo da `sql/schema.sql`. Cada una se
lee por su cuenta: si falta la de una fuente, se juzga entera por su latido (un latido vivo que dice que falla no dice si es una
bolsa o todas: 180 min; uno parado, 30 o 60); si falta la de los latidos, valen las otras. Una fuente sin ninguna de las dos
sale en `/estado` y en el parte: «no puedo vigilar las fuentes: falta permiso». El diario dice cuál no se pudo leer:

```bash
journalctl -u coinalyze-bot-vigia -n 20 --no-pager -o cat | grep -i fuentes
```

### El bot, cuando no lee o Telegram no recibe (BOT-1)

- **Sin leer posiciones desde un arranque.** Si Bybit no deja ni leer la clave, el bot la vuelve a pedir solo (a los 1, 2, 4, 8 y
  16 min, y luego cada 15) y `coinalyze-bot-vigia` lo dice por Telegram pasados 5 min del arranque, con el motivo. Un bot sin clave, o con
  una que Bybit ya rechazó, sigue como antes: el aviso fue el del bot.
- **Con la última lectura de hace más de 3 min**, `/evalua` y el escalado de una ráfaga dicen de qué hora es y no gastan, y el
  seguimiento se para, lo dice una vez y sigue con la primera lectura buena.
- **Una CERRADA o una CORRECCION que Telegram rechaza** sale en cuanto las acepte, una vez y en orden, también tras reiniciar. Mientras,
  `/estado` lo lleva en sus errores. Si Telegram no contestó y no se sabe si llegó, no se repite: `/estado` dice cuál fue.
- **`/api/posicion`** da `null` y el motivo en `funding_pagado`, `max_favor` y `max_contra` cuando no se sabe con qué tamaño o entrada estuvo
  la posición en algún momento de su vida.

### Una operación que falta con la conexión abierta (CAP-1)

Binance numera sus operaciones de una en una, en contado y en futuros, y Bybit solo las de BTC en contado. Si se salta un número, el
minuto de esa moneda dice menos de 60 segundos (`covered_seconds`) y a los dos minutos el journal del colector lo dice con cuántas
faltan: `operaciones_tiradas … saltada`. No se apunta en `data_gap` ni lo cuenta K92c, que mira el order flow: un hueco
`futures_trades` dejaría sin dato el flujo de futuros de la sesión entera.

En los futuros de Bybit no se puede ver: cada operación trae un identificador sin orden. Un minuto suyo con 60 segundos dice que la
conexión no se cortó, no que no falte ninguna. En ETH y SOL del contado de Bybit pasa lo mismo.

### Los futuros de Binance van por dos conexiones (CAP-5)

`coinalyze-scalp` abre tres a Binance, y cada una se corta y vuelve por su cuenta:

| conexión | trae | en el journal | en el latido `scalp` |
|---|---|---|---|
| operaciones | `aggTrade` de las tres monedas, por `/market/stream` | `binance_futures_… conexion=operaciones` | `trade_binance_*` |
| libro | `depth10@100ms` (y el `forceOrder` antiguo), por `/stream` | `binance_futures_… conexion=libro` | `book_binance_*`, `binance_book_stale`, `binance_reconnects` |
| liquidaciones | `forceOrder`, por `/market/stream` | `binance_market_…` | `market_feed_health_shard` |

Hasta CAP-5 las operaciones venían de una en una (`@trade`) y por la misma conexión que el libro, y en las ráfagas la bolsa cortaba
(`code=1006 cerro=red`), diez veces el 2026-12-24 entre las 14:50Z y las 16:08Z. La causa no está probada (CAP5-N4): lo que se sabe es que ahora
son la tercera parte de los mensajes, que el corte del libro no toca las operaciones y que el de las operaciones cuesta un par de segundos y no
de 8 a 15. Si tras el despliegue siguen los 1006 con `conexion=operaciones` en las ráfagas, la causa es otra. Los segundos oídos (`covered_seconds`), los
saltos de numeración y `operaciones_tiradas` hablan solo de la de operaciones.

- Tras un corte de una conexión que estaba sirviendo se vuelve a los 0,5 s (`retry=0.5s`), y si no sale se dobla: 1, 2, 4… hasta 60 (hasta 5 si
  sirvió algo y se cortó antes de 10 s). La que no ha servido nada empieza en 5 s. En 5 minutos se abren como mucho 30 veces la de operaciones y
  15 cada una de las otras dos: un `retry` de más de 60 s es ese freno.
- `error=TimeoutError … conexion=operaciones` es una conexión abierta que pasó 30 s sin traer nada de ninguna moneda mientras el libro sí llegaba.
  Vuelve a los 0,5 s, unas 10 veces en 5 minutos. Si se repite, la bolsa no entrega `aggTrade` por esa dirección; el latido dice
  `trade_binance_*:-1s` y `degraded` mientras dure.
- Si callan las dos, operaciones y libro, está parada la bolsa (un mantenimiento): no se corta hasta los 5 minutos (`binance_futures_canal_mudo`), como
  antes. Un parón de hasta 3 minutos se cuenta como oído; en uno más largo sus minutos dicen 0 s, porque nadie sabe si hubo operaciones. El
  latido dice `degraded` a los 90 s y hasta que vuelve.
- `trade_count`, `large_buy_usd` y `large_sell_usd` de Binance en `futures_trades_agg` y `futures_trades_realtime` cuentan desde CAP-5 lo mismo
  que orderflow y que Bybit: una orden que se cruza a un precio es una operación. Las filas de antes cuentan ejecuciones sueltas (de 2 a 7 por
  operación) y menos volumen de grandes; se quedan como están y se podan a las 168 h (las de 5 s, a las `SCALP_TRADE_RETENTION_HOURS`). El volumen es el mismo en las dos.

### Un corte de `binance_spot` con la máquina saturada (L73S-N1)

Con el procesador saturado y la cinta llena, `binance_spot` puede tardar más de un minuto en contestar y Binance le cuelga
(la única bolsa que cuelga al minuto sin respuesta): cada espera acaba a los 45 s, pero dos seguidas suman. Se vuelve a conectar sola y
lo que faltó queda declarado en `data_gap`. En producción, donde el servicio usa cerca del 4 % de un núcleo, no se ha visto. Está abierto:
las dos curas probadas pierden más cinta que lo que hay, y sus cifras están en `docs/HALLAZGOS.tsv`.

### Una fecha pasada del calendario que su fuente ya no da (MAC-1)

Cada hora la ingesta lee la página de la Fed, el `.ics` de BLS y sus páginas anuales. Una fecha **ya pasada** de `macro_event`
que la fuente que la escribió, leída entera, ya no lista, se retira sola, como mucho tres por lectura (con más no sale
ninguna, y `external_macro_partial` lo repite en cada lectura). Una de BLS sale solo si además está a una hora de Nueva
York que no es la de su publicación en el propio fichero: un nombre retocado no se lleva una publicación de verdad. Lo dice el diario:

```bash
journalctl -u coinalyze-ingest --since "-35 days" --no-pager -o cat | grep macro_event_pasada_
```

- `macro_event_pasada_retirada fila={…}`: ha salido de la tabla. Lo que va tras `fila=` es la fila entera.
- `macro_event_pasada_se_queda motivo=… fila={…}`: su fuente ya no la da y sigue en la tabla, porque no hay prueba de que sobre
  o porque eran más de tres. Suele ser un cambio de nombre o de fecha: mirarlo en la fuente. Sale una vez por fila y por arranque
  del servicio, no en cada lectura.

**Para volver a poner una que salió**, en 140, con lo que va tras `fila=` en lugar de `FILA`:

```sql
INSERT INTO macro_event(event_key, event_at, title, importance, source, fetched_at)
SELECT event_key, event_at, title, importance, 'manual', fetched_at
  FROM json_populate_record(NULL::macro_event, $fila$FILA$fila$);
```

Tiene que ser `source = 'manual'`: así el refresco no la juzga y se queda (hasta los 800 días, como todas); con su fuente de
antes volvería a salir en la lectura siguiente. Las entradas y el contexto la leen igual. Si la fuente la vuelve a dar, la fila
pasa a ser otra vez de ella. **El diario guarda unas 5 semanas** (tope de 1 GB; el 2026-12-23 lo más antiguo era del 15 de
noviembre): después la fila solo está en las copias de la base.

### Una fecha por venir de BLS que su fuente ya no da (MAC-2)

Una publicación **futura** de BLS sale de `macro_event` solo si se movió: su fichero, leído entero, da ese mismo nombre en otra
fecha entre la publicación anterior y la siguiente. Si no hay esa otra fecha, puede ser un nombre retocado: la fila se queda y el
diario lo dice una vez por fila y por arranque del servicio. Las de la Fed siguen su propia regla.

```bash
journalctl -u coinalyze-ingest --since "-35 days" --no-pager -o cat | grep -E "macro_event_futura_|bls_fecha"
```

- `macro_event_futura_se_queda motivo=… fila={…}`: su fuente ya no la da y sigue en la tabla. Mirarla en la página de BLS:
  - **Sigue en esa fecha con otro nombre:** dejarla. Las siguientes con el nombre nuevo no entrarán solas: hay que añadirlo al
    código (`EVENTOS_BLS`).
  - **Se anuló, o pasó más allá de la publicación siguiente:** sobra, y se quita con la orden de abajo.
- `bls_fecha_retirada evento=… fecha=… ahora=…`: se movió. `ahora=` es la fecha nueva, que entra en la misma lectura.
- `bls_fechas_distintas … vale=las_dos`: el `.ics` y la página dan dos fechas a 15 días o menos. Están las dos hasta que ningún
  fichero leído entero dé la vieja. Si el servicio arranca en medio, la vieja se queda hasta su hora, y se dice.

Mientras una que sobra siga ahí, el calendario tiene **un evento de más, nunca uno de menos**: el filtro de eventos manda a sombra
las entradas con esa hora en su ventana, y el contexto macro da riesgo de evento `elevado` a 72 horas y `alto` a 24. Si es la
última guardada de BLS, el calendario parece llegar hasta ella. Pasada su hora deja de contar.

**Para quitarla a mano**, en 140, con lo que va tras `fila=` en lugar de `FILA`:

```sql
DELETE FROM macro_event m
 USING json_populate_record(NULL::macro_event, $fila$FILA$fila$) f
 WHERE (m.event_key, m.event_at, m.source) = (f.event_key, f.event_at, f.source)
RETURNING m.*;
```

Tiene que devolver una fila. No vuelve sola: solo si su fuente la vuelve a dar. Si se quitó por error, la misma línea la repone
con la orden del apartado anterior.

### Las dos copias del disco externo del nodo

El nodo tiene un segundo disco físico (USB, `/mnt/externo`) con la copia cifrada diaria (`coinalyze/copias`) y la del archivo de
mercado (`archivo-nodo`). `deploy/nodo/nodo-json.sh` lo mira cada hora y lo pone en `nodo.json`, y `coinalyze-bot-vigia` avisa por
Telegram, una vez al caer y otra al volver, si:

- el disco no está montado, o lleva más de 3 h sin contestar;
- la cifrada más nueva tiene más de 36 h menos que la del archivo del nodo, o no mide lo mismo, o su `.sha256` no es el mismo;
- algo del archivo de mercado lleva más de 36 h escrito y sin copiar;
- quedan menos de 20 GB.

Son tres claves: `externo` (el disco: sin montar, sin contestar o sin sitio), `externo:cifrada` y `externo:mercado`. Cada una tiene su
aviso y su «resuelto», con la hora de CDMX. Sin montar sale un solo aviso, el del disco; al volver, una copia que siga atrasada da el suyo.

Volver a un release anterior con uno de estos avisos abierto da un «resuelto» falso (en L50-S, solo de las copias, y repite su ALERTA).

El aviso dice cuál de las dos copias es y desde cuándo. No se lee el contenido de ninguna copia. Del archivo de mercado se comparan
los dos `MANIFIESTO.tsv` y los ficheros de los dos últimos días cerrados: uno más viejo que se borre de la copia no se ve aquí.

El guion no llega con el despliegue: lo pone el operador en el nodo, en `/root/coinalyze-nodo/nodo-json.sh`. Hasta entonces las
tres claves salen «sin juzgar». Comprobar en el nodo, como root:

```bash
sha256sum /root/coinalyze-nodo/nodo-json.sh   # el de deploy/nodo/nodo-json.sh del release
systemctl start coinalyze-nodo-json.service && pct exec 140 -- cat /var/lib/coinalyze-bot/nodo.json
```

### La puerta de las 72 horas

`harness/bin/puerta72` (en 143, solo lee) dice si las últimas 72 h cumplen las nueve condiciones: sale con 0 si las
nueve se cumplen, 1 si alguna no y 2 si alguna no se puede contestar (una fuente que no contesta, viene cortada o no
llega 72 h atrás no es un sí). La condición 4 saca de systemd si cada servicio corría al empezar y al acabar la ventana,
también si se arrancó o se paró después; un arranque a más de 15 minutos de su parada no es un reinicio, aunque la parada
fuera ordenada. Un minuto que se repuso con
`coin-op repone-cinta` sigue contando como corte en las condiciones 1 y 2, porque en directo no se capturó; en la 3 su
volumen ya está. La primera línea dice cuántos hay. `--detalle` da una línea por condición y los huecos nuestros de más de 60 s; `--json`, lo
mismo para máquinas; `--hasta 2026-12-28T10:00` (hora de CDMX) mira otra ventana, hasta donde lleguen las fuentes: la
serie de healthz guarda 3 o 4 días. Los tres topes (180 s, 0.5 %, 1 %) están en `TOPES`, al principio del guion;
aprobados por el dueño el 2026-12-22. Un control rojo solo cuenta como explicado si
`harness/checks/rojos-explicados.tsv` trae su nombre entero, su tarea, hasta qué noche vale y la razón; la lista la
lleva el operador y una línea caducada no explica nada. Una noche en la que más de la quinta parte de los controles no
pudo medir no vale como noche sin rojos: la condición 9 no se puede contestar y dice cuántos fueron. Tampoco si a una de las tres
noches le falta un control de los que traía el release que escribió su tabla (salen con su nombre), ni si uno acabó las tres sin
veredicto y no tiene su línea en `harness/checks/nomed-explicados.tsv`; los que la tienen se nombran igual, también cuando la
respuesta es «sí» («Sin medir ninguna de las tres noches: …»). Un corte de luz puede
dejar roto un fichero del journal de 140. Al arrancar, journald lo aparta con la hora en el nombre (`…@HORA-….journal~`) y no
escribe más en él: si lo apartó antes de lo que se pide, no puede faltar nada de ese tramo y la puerta contesta igual. Mientras
el corte esté dentro de las 72 h, o si el fichero roto no lleva esa hora, las condiciones 1, 2, 3, 4 y 7 no se pueden contestar.
La condición 4 (las unidades) lee además hasta 35 días de antes de la ventana, pero solo necesita los 15 minutos anteriores: con
ellos sabe si un arranque fue ordenado. Lo más viejo solo decide si una unidad corría cuando la máquina se apagó después de la ventana; si
entonces falta, no se puede contestar (rc 2) y lo dice. `--detalle` dice desde cuándo sabe el journal de las unidades. El journal de
140 guarda 3 GB y 60 días con `coin-op journal-instala --escribe` (sin `--escribe` solo mira; `--deshace --escribe` deja lo de antes; con
menos de 20 GiB libres se niega). Lo que ninguna regla sabe atribuir cuenta como nuestro; lo del
venue, la línea y el proveedor sale siempre aparte.

### Lo que dice un check cuando no pudo medir (CTL-1)

`VERDE` quiere decir que miró. Si una sola de sus preguntas a 140, al espejo o a GitHub no se contesta, el check sale **NO MEDIDO** y
dice cuál fue; si además encontró algo malo, manda el rojo y lo que faltó va detrás. Un NO MEDIDO por el canal no se arregla en el
check: se mira la línea, la clave de ssh o la carga de 140. La prueba `tests/test_ctl1_canales.py` corta una a una las preguntas de
cada check y falla si alguno sigue en verde. Lo nuevo que puede salir en rojo por la noche:

- K18 `…(ya_no_esta_en_produccion)` y K104 `TABLA QUE YA NO ESTA`: una tabla entera falta en 140. Si se quitó a propósito, K18 la lleva
  en `RETIRADAS` y K104 deja de pedirla al quitar su línea de `K104-tablas.tsv`; hasta entonces sigue en rojo cada noche.
- K81 `falta SOL`: la sesión recién congelada no tiene la fila de una de las tres monedas, o la viva sigue sin ella dos horas después.
- K80 `sin comparar`: el canal de liquidaciones se cortó dentro de la ventana y la ruta lo dice. Los cortes de hasta 90 s no se declaran, a
  propósito; un corte largo que la captura no declarase saldría ahí y no en rojo: en Bybit no lo ve ningún otro control.
- K80 `sobra N %`: la matriz sirve más de lo que se liquidó. K98 `por debajo del minimo`: queda menos de 1 GiB, haya o no suelo medido.
- K119 `candidata ACTIVA y parada`: el cursor de la sombra va más de una hora por detrás de la cinta.
- K125 `falta daemon-reload`: el fichero de la unidad es el bueno y systemd sigue con el de antes.

El aviso del vigía de 143 sale ahora en los mensajes que hagan falta, de 4.000 caracteres como mucho, y solo da por dicho lo que se
entregó. Si lleva tres pasadas sin poder leer la serie de healthz lo dice una vez (`serie_ilegible`), y otra al volver a leerla.

### Checks que llevan noches sin medir, y el reloj (CER-2)

El vigía de 143 avisa cuando un check lleva **tres noches seguidas sin dar veredicto** (`sin_medir:<check>`), con lo que dijo la
última. No cuenta la noche en que su línea empieza por `SIN OCASION`: miró todo lo que había y lo que él mide no ha ocurrido (una
parada, un despliegue parcial, un corte). Tampoco avisa si `harness/checks/nomed-explicados.tsv` trae su nombre entero, su tarea,
hasta qué noche vale y la razón: es la misma forma que `rojos-explicados.tsv`, y una línea caducada no explica nada. Una noche que no
llegó a correr ni suma ni corta la cuenta.

`reloj` avisa si el error del reloj de 143 **puede** pasar de 2 s, o si el núcleo lo da por no sincronizado. Es un límite, no una
medida: el núcleo lo sube despacio mientras nadie corrige la hora. 140, 143 y el nodo comparten ese reloj.

`coin-copia-dato` (00:50Z) y `coin-liq-evento` (00:40Z) copian cada día a `/mnt/k01b` lo que 140 poda: el libro por minuto, el flujo
por minuto y por hora, las velas de 4 h y las liquidaciones por suceso. Desde CER-2 las instala `deploy/143/instala.sh` y se vigilan
como las demás unidades: avisan si fallan, y a las 49 h de la última buena. Para un solo día: `coin-copia-dato.sh todo AAAA-MM-DD`
y `coin-liq-evento.sh AAAA-MM-DD`, en `/opt/coinalyze-143/current/deploy/143`.

Desde la OPE-1 cada noche miran también hacia atrás y copian los días que falten: 4 del libro (140 guarda 3: el tercero sale sin sus primeros
50 minutos y el cuarto suele haberse perdido), 28 del flujo por minuto (guarda 30), y 30 del flujo por hora, las velas y las liquidaciones.
Un día del flujo que 140 reescribió después de copiarlo (una reposición de la cinta, o deshacerla) se rehace mientras 140 lo tenga entero;
la copia de antes queda como `….anterior` hasta que la nueva está leída y con su sha256. Si la nueva trae menos de 9 filas de cada 10, la
de antes no se borra: se queda como `….mas-filas-<hora>` y sale una `FALLA`, una vez. Un día del que 140 ya no tiene nada sale como
`FALLA` una noche, queda marcado con un fichero `….sin-filas` y no vuelve a avisar. «ok» quiere decir fichero escrito y leído otra vez.

En `docs/HALLAZGOS.tsv`, `curado` es un hallazgo con su código y su prueba que nadie ha visto aún funcionar en producción; el motivo
dice qué falta por ver, y pasa a `cerrado` al verse.

## Acortar una retención a propósito (OPE-1)

La pasada de cada hora de `coinalyze-daily` no borra de golpe más de **siete fechas con filas** de una tabla. Lo normal son una o dos, y cinco
días con la máquina parada dan como mucho siete. Si a una sola tabla le tocan más, no borra nada de ninguna, deja en su latido
`retencion=parada: …` con el ajuste que lo pide, y el latido y `healthz` quedan en `degraded` hasta que alguien decida. Vale para
`HARD_DATA_RETENTION_DAYS`, `HTF_DATA_RETENTION_DAYS`, `SNAPSHOT_RETENTION_DAYS` y `DAILY_SESSION_RETENTION_DAYS`. También salta si la máquina
estuvo parada más de cinco días: entonces la orden es la misma. Si el ajuste no lo cambió nadie a propósito, se devuelve a su valor, se
reinicia `coinalyze-daily` y no se ha perdido nada.

Para acortarla de verdad, con el valor nuevo ya en `/etc/coinalyze/coinalyze.env`, como root en 140:

```bash
acorta() { systemd-run --pipe --wait -q -p User=coinalyze -p WorkingDirectory=/opt/coinalyze/current \
  -p EnvironmentFile=/etc/coinalyze/coinalyze.env .venv/bin/python -m app.daily_agg --acorta-retencion "$@"; }
acorta                                  # solo dice qué se iría: tabla, fechas y desde cuándo
systemctl stop coinalyze-daily
acorta --escribe                        # lo borra. No tiene vuelta: solo queda en los respaldos
systemctl start coinalyze-daily
```

## Reparar filas viejas de los resúmenes diarios

`coin-op repara-diario` cambia cifras de `open_interest_daily` y `daily_session_agg` desde un fichero de cambios que
está en `/var/tmp/repara-diario/filas.tsv` (nunca en el repositorio) y que vale por su huella:
`coin-op repara-diario --sha256 <huella>` solo mira y dice, por tabla y columna, cuántas cambiarían, cuántas ya están,
cuántas no valen lo esperado y el mayor cambio; con `--escribe` lo hace en una transacción, y si una sola cifra no vale lo
que el fichero espera no escribe ninguna (rc 3). Antes guarda cada valor en `reparacion_diaria`: `--deshace <lote>`
(también solo mira sin `--escribe`) lo devuelve —si otro lote posterior volvió a cambiar algo suyo no devuelve nada y dice
cuáles van antes, del último al primero—, y esa tabla responde si una cifra se midió o se reconstruyó: tiene línea
con `deshecha_en` NULL y la fila sigue valiendo `valor_nuevo`. Las liquidaciones reconstruidas llevan
`liquidation_coverage_version = 2`; la 1 sigue siendo solo la observación publicada. **Lo que no se deshace:** con precio en
las sesiones del 2026-08-29 y el 2026-11-17, la siguiente pasada de `daily` registra resultados en `daily_verdict_outcome`,
que es inmutable (la muestra dice cuántos); `--sin-precio` deja fuera el precio y los futuros de esas dos sesiones, y sin
el del 11-17 la lectura de medio plazo sigue «datos incompletos» hasta la sesión del 2027-02-16.
Si dice «otra transacción tiene alguna de estas filas», es la pasada horaria de `daily`: repetir.

**Una cifra medida no se cambia:** solo entra la que hoy es NULL, o la de una fila de `open_interest_daily` con menos
muestras de las esperadas. Cualquier otra para el fichero entero con su línea, antes de escribir nada.

**rc 4, «no se sabe»:** la conexión se perdió al confirmar. No repetir con `--escribe` a ciegas: la misma orden sin
`--escribe` lo contesta (todo en «ya estaban» = quedó escrito; todo en «cambiaría» = no se escribió).

**Montar el fichero**, en un servidor que no es producción y con un Postgres de trabajo donde crear una base de usar y tirar:

1. `python tools/archivo/publico_spot.py baja CARPETA AAAA-MM-DD…` baja los ficheros públicos diarios (contado de los dos
   mercados y velas de 1 min de futuros) con su suma, si la fuente la publica.
2. `python tools/archivo/prepara_reparacion.py ENTRADAS SALIDA --publico CARPETA` escribe el fichero, y dice qué columnas y
   filas lleva, qué queda fuera con su motivo y el sha256. Las mismas entradas dan los mismos bytes.

**Llevarlo a 140.** Desde 143; `prod` pasa la entrada estándar solo a esta orden, letra a letra, y a la misma de `repone-oi`,
`repone-oi-historia`, `repone-sesiones` y `repone-velas`:

```bash
H=$(sha256sum < filas.tsv | cut -d' ' -f1)
harness/bin/prod coin-op repara-diario --recibe --sha256 $H < filas.tsv
```

`--recibe` no corre nada ni admite una ruta: lee como mucho 4 MiB, exige la cabecera de la herramienta y la huella, y deja
`filas.tsv` (`root:coinalyze`, 0640) de un golpe. Si algo no cuadra no queda nada de lo recibido, y el fichero que hubiera
sigue como estaba. El release activo tiene que llevar ya este `coin-op` (`coin-op puerta-instala`).

## Dejar las sesiones diarias en una sola definición

Hasta el 2026-06-28 `daily_session_agg` guardaba el día UTC; desde entonces, la sesión de 09:30 a 09:30 de Nueva York.
`coin-op repone-sesiones` rehace las viejas desde los ficheros públicos de futuros de Binance, y corrige las nuevas que salieron de
una ventana a medias. Entre el despliegue y la escritura las lecturas de un año solo ven las sesiones nuevas, y K81 está en rojo.
Para que sean minutos, los ficheros se bajan antes:

1. **Antes de desplegar**, en un servidor que no es producción; no usa ninguna base:
   `python -m scripts.sesiones_repone --baja CARPETA --desde 2025-07-09 --hasta AAAA-MM-DD`. Deja `CARPETA.tar` y dice su sha256. Cortada,
   la misma orden sigue por donde iba; tiene que acabar con rc 0. `--hasta` no entra, y sobra lo que `daily` todavía revisa (13 días).
2. **Desplegado y con `coin-op puerta-instala`**: `coin-op repone-sesiones --recibe --sha256 $H` con el fichero por la entrada, como el de
   `repara-diario` (aquí el tope es 256 MiB).
3. `coin-op repone-sesiones --desde 2025-07-09 --hasta AAAA-MM-DD --sha256 $H` solo mira; con `--escribe`, lo hace. Sin `--sha256` pide los
   ficheros a la red, a su paso: horas. Un mes es un lote con su copia, del más nuevo al más viejo: cortada, lo hecho vale y la misma orden
   sigue. La segunda vez cambia 0.
4. `coin-op repone-sesiones --deshace <lote>` (también solo mira sin `--escribe`) devuelve las filas de ese mes como estaban, o ninguna si
   alguna cambió después.

Lo rehecho queda con `session_coverage_version = 1` y sin contado, funding ni liquidaciones nuevas: la 1 no dice que los haya, lo dicen
sus cuentas (`spot_2v_minutes`, `funding_5m_samples`).

## Reponer barras de interés abierto que faltan

`tools/archivo/repone_oi.py` llena huecos de `open_interest` (Binance) y `oi_bybit` con lo que publica cada bolsa. Vale para
cualquier hueco de días UTC ya cerrados que siga en su histórico. El tramo se da en UTC y el final no entra.

1. **Lo guardado alrededor**, de 48 h antes a 48 h después (con lo que haya dentro del tramo), de cada tabla:
   `COPY (SELECT * FROM oi_bybit WHERE ts >= T AND ts < T ORDER BY ts, symbol) TO STDOUT CSV HEADER`.
2. **Montar el fichero**, en un servidor que no es producción; no usa ninguna base:

   ```bash
   python tools/archivo/repone_oi.py extrae --desde 2026-11-16T15:30Z --hasta 2026-11-17T00:10Z --publico CARPETA --baja \
     --vecinos open_interest=oi.csv --vecinos oi_bybit=oi-bybit.csv --salida filas.tsv
   ```

   Dice cuánto difiere lo guardado de lo público. Si una bolsa pasa del 0,5 % (p99) en una moneda, o casa otro campo, no sale
   ninguna fila suya (rc 3) y dice por qué. Una página de Bybit con menos lecturas de las suyas (144 de interés abierto, 288
   velas) se pide hasta cinco veces y no se guarda; si sigue corta, o ya estaba así en CARPETA y se corre sin `--baja`, sale con
   rc 2, la nombra y no escribe `filas.tsv`. La misma orden, con `--baja`, la vuelve a pedir.
3. **Llevarlo a 140** como el de `repara-diario`, con `coin-op repone-oi --recibe --sha256 $H`; queda en
   `/var/tmp/repone-oi/filas.tsv`.
4. `coin-op repone-oi --sha256 <huella>` solo mira; con `--escribe` inserta las que faltan en una transacción, rehace
   `open_interest_daily` y el interés abierto de `daily_session_agg` de esos días y cierra sus huecos de `data_gap`. La
   segunda vez repone 0. Si un día ya tiene un resumen con todas sus muestras, no escribe nada (rc 3).
5. `coin-op repone-oi --deshace <lote>` (también solo mira sin `--escribe`) quita las que siguen como las puso el lote.

Qué barras son repuestas lo dice `reparacion_diaria` (`tabla` = `open_interest` u `oi_bybit`, clave `símbolo/bucket`). El
cierre es la foto pública; apertura, máximo y mínimo van marcados «aproximado»: el recorrido de dentro de la barra no lo
publica nadie, y el máximo y el mínimo son el mayor y el menor de apertura y cierre.
El rc 4 y el aviso de «otra transacción» significan lo mismo que en `repara-diario`.

### El interés abierto de antes de que empezara la tabla

`repone_oi.py extrae-historia` y `coin-op repone-oi-historia` hacen lo mismo por días UTC enteros, del más nuevo al más viejo.

1. **Los cierres guardados** con que se juzga a Binance, trimestre a trimestre: `sesiones.csv` (`daily_session_agg`: `session_date`,
   `symbol`, `oi_close`).
2. **Montar los ficheros**, fuera de producción. `--hasta` es el primer día que la tabla ya tiene a medias, y entra. Sin `--desde`,
   empieza 14 días después de lo que la poda borraría hoy:

   ```bash
   python tools/archivo/repone_oi.py extrae-historia --hasta 2026-08-18 --publico CARPETA --baja \
     --propias muestra-reparacion --sesiones sesiones.csv --salida CARPETA_NUEVA
   ```

   `--propias` es la carpeta del espejo y del archivo horario, con sus `SHA256SUMS`: donde medimos nosotros van nuestras barras, y lo
   público solo donde no las hay. Tiene que acabar con rc 0. Salen `historia-01.tsv`, `historia-02.tsv`… **en el orden en que se ponen**.
3. Por cada fichero: `coin-op repone-oi-historia --recibe --sha256 $H`; después `--sha256 $H`, que solo mira; después
   `--sha256 $H --lotes 1 --escribe` y, visto el primer lote, `--sha256 $H --escribe`. Si al mirar dice «NO SE ESCRIBE», parar.
4. Se puede cortar cuando sea: la misma orden sigue por donde iba. Cada lote es una transacción de menos de 2,5 s con su número;
   `--deshace <lote> --escribe` lo quita. Para quitar varios, del número más alto al más bajo.

**El instante de cada lectura de Binance lo dice su precio**, no su etiqueta: del 2026-07-21 al 11-15 los ficheros salieron con la etiqueta
5 minutos atrasada, y en diciembre volvieron a salir con la buena. `extrae` y `extrae-historia` bajan por eso las velas de 1 minuto y lo
deciden día a día. Un día sin respuesta clara no se escribe.

## Una hora del archivo con varias versiones

Si a una hora ya archivada le llegan filas, o una reposición reescribe las que tenía, `archiva.sh` la guarda otra vez entera en
`<hora>Z.v2.tsv.gz` (`.v3`…) y añade otra línea a `MANIFIESTO.tsv`; no toca el fichero de antes. **Vale la última**, y es la que carga
`restaura.sh` se pida la que se pida. Mira una vez al día; borrar `/mnt/archivo/coinalyze/.REPASADO.tsv` le obliga a mirarlo todo.

## Devolver al archivo el libro hondo de noviembre y diciembre

`libro_honda` no se archivó del 2026-11-04 al 2026-12-18 13:00Z. En el nodo quedan nueve copias viejas con sus particiones, en
`/mnt/archivo/coinalyze/libro-honda-recuperado`. `tools/archivo/recupera_honda.py` saca de ellas las horas enteras y las deja
como las habría escrito `archiva.sh`: mismo contenido, mismo nombre y su línea en `MANIFIESTO.tsv`. Solo usa la biblioteca
estándar de Python (3.11 o más): basta copiar el fichero junto a `archiva.sh`. Corre en el nodo, como root.

1. `python3 recupera_honda.py` **solo mira**: dice, día a día, cuántas horas saldrían, cuántas están cortadas, contradichas o
   faltan, y las filas; después, el motivo de cada hora cortada o contradicha y la lista de huecos.
2. `python3 recupera_honda.py --escribe` las pone. Usa el candado de `archiva.sh`: si coincide con su pasada, el que llega
   segundo dice que hay otro corriendo y no hace nada. A `archiva.sh` le basta con su pasada siguiente.
3. **La lista de huecos** que imprime va, tal cual, en `HUECOS_HONDA` de `harness/checks/K115-archivo.py`. Hasta que esté en
   main, la noche sale en rojo y nombra esas horas; con ella, solo sale en rojo si falta otra.
4. `python3 recupera_honda.py --deshace <lote>` quita los ficheros y las líneas de ese lote, y nada más. Si un fichero ya no es
   el que puso el lote, se queda y lo dice (rc 1). Después hay que vaciar `HUECOS_HONDA`.

**Si se corta** (lo matan, o el nodo se apaga): repetir `--escribe` termina el lote, y `--deshace` lo quita. Las líneas entran
en el manifiesto de una vez y al final: nunca hay una línea sin su fichero.

**rc 2:** una copia, su `SHA256SUMS` o el manifiesto no están como deben; dice cuál y no ha escrito nada.
Una hora «sin ninguna fila» es una que la copia cubre entera y en la que la base no tenía nada: se archiva vacía, como hace
`archiva.sh`.

## Corregir los cierres del bot apuntados con 0 sin serlo

Hasta L9 (en producción desde el 2026-12-21) un cierre que Bybit mandaba con el importe vacío se apuntaba con resultado 0 y se
puntuaba. `coin-op repara-cierres` los busca desde el 2026-10-25 y, con `--escribe`, los corrige. Corre con el usuario y el
entorno del bot, con el bot en marcha, y a Bybit solo le pide `closed-pnl`. No manda ningún mensaje de Telegram.

1. `coin-op repara-cierres` solo mira y solo dice cuentas: cierres leídos, ceros de verdad, ceros falsos por mes, corregibles, sin
   importe en ningún sitio, en conflicto y cuántas notas cambian. Una cuenta de 0, 1 o 2 sale siempre como «menos de 3»; si
   queda algo por corregir lo dice la última línea.
2. `coin-op repara-cierres --escribe` añade una fila de corrección por cierre, la misma que escribe el bot, y dice el nombre del
   lote. Repetirlo no escribe nada más. `bot_evaluacion` es solo añadir: nada de lo anterior cambia.
3. `coin-op repara-cierres --deshace <lote>` solo mira; con `--escribe` añade la fila que devuelve cada cierre a lo que decía. Los
   que el bot cambió después no se tocan. Los lotes escritos salen al mirar.

**De dónde sale el importe:** de Bybit y de su respuesta guardada en `bot_operacion.detalle`. Si no coinciden, el cierre no se
toca («en conflicto»); si no está en ninguno de los dos, pasa a «sin importe», que no puntúa.

**Salidas:** 0, acabó; 2, el lote no existe o no vale; 3, se paró (Bybit pidió ir más despacio o no contestó, o la base tardó) o
el bot cambió algún cierre mientras tanto: lo escrito vale y la misma orden sigue por lo que queda; 1, no pudo empezar.

**Lo que ve el dueño:** los aciertos de `/informe` y del informe semanal cambian solo en la semana en que se cerró cada vida; la
medición acumulada, entera.

## Mantenimiento del LXC DEV

- Actualizaciones: `sudo apt update && sudo apt upgrade` (Claude Code se actualiza por apt;
  el otro asistente, con su propio instalador como devops).
- Timezone: `America/Mexico_City`. onboot=1.
- Backup del contenedor: `vzdump 143` desde Proxmox (storage `local`).

## Lo que se queda como está

Decisiones y hechos que ningún código va a cambiar. Cada uno tiene su línea en `docs/HALLAZGOS.tsv` como `limite`.

- **Libro perdido (apagon-4):** ninguna bolsa publica la historia de su libro con la profundidad que guardamos: un rato sin libro no se repone nunca.
- **Corte de luz (apagon-7):** que el equipo siga encendido sin corriente depende de su alimentación, no del programa.
- **Cinta de Coinbase, Bitget y Deribit (CIN3-N1):** no publican un fichero diario: sus minutos cortos solo se reponen a mano, con `coin-op repone-cinta`,
  mientras su API los guarda. Pedírselo cada día saldría de la misma dirección que la captura en vivo.
- **Libro quieto (L73T-N4):** un libro hondo sin cambios con la conexión viva cuenta sus segundos hasta los 75 s; un minuto quieto es un cero medido.
- **Combinada con un mercado corto (CAP4-N8):** con un mercado rehecho y el otro corto, la fila combinada guarda la suma de antes y dice menos de 60 s.
- **Vuelta atrás (CAP7-N5):** reinicia las tres capturas seguidas: ese minuto queda corto en las tres, y dice sus segundos.
- **Marcos 1d, 3d y 9d (PAN1-N5):** empiezan de nuevo tras una sesión que falta: 9d necesita 72 sesiones seguidas para tener lado y, hasta entonces, dice sin dato.
- **Número de operaciones (CAP5-N3):** `fut_trades` de una ventana que cruza el cambio de canal de CAP-5 suma ejecuciones sueltas y operaciones juntas; el volumen y el delta son los mismos.

## Troubleshooting

- **CI de un PR en cola y no arranca:** la corre el runner `ucs-pruebas`, en el servidor de pruebas: se mira allí. El de LXC 143 (`systemctl status github-runner`) solo despliega: si es un despliegue lo que no arranca, es ese.
- **Deploy falla en smoke:** el wrapper ya hizo rollback; revisa `/var/log/coinalyze/deploy.log`
  y `journalctl -u coinalyze-api -n 120` en prod.
- **`gh`/git “not logged in” como devops:** la config vive en `~devops/.config/gh`; re-`gh auth login`.
- **`~/.ssh/config` roto tras editar desde PowerShell:** casi siempre es un **BOM UTF-8**;
  reescribir el archivo sin BOM.
- **El clasificador de auto-mode** bloquea acciones salientes/mutaciones (git push, gh api,
  deploy): ejecútalas tú en `ssh coin-cicd` o añade una regla de permiso.

## Lo que cuesta un despliegue (CAP-7)

`coinalyze-ws` (contado) y `coinalyze-scalp` (futuros) oyen las mismas operaciones que `coinalyze-orderflow`, y el minuto que se les corta
lo rehacen de él (CAP-4, más abajo). El 2026-12-24 a las 20:03Z cayeron los tres a la vez: un minuto sin fila en el contado, otros cortos,
y las ventanas de 15 minutos a 1 hora «sin dato» hasta que los dejaron atrás. Desde el desplegador de CAP-7, sin cambio de esquema:

1. Se reinicia `coinalyze-orderflow`, y todo lo demás del plan que no sea ws ni scalp.
2. Se espera a que orderflow tenga en la base un minuto entero de los que empezaron después: de 70 a 135 s, y 230 s como mucho.
3. Se reinician ws y scalp, y después va el smoke, como siempre.

- **Cuánto tarda de más**: esos 70 a 135 s; nunca más de 4 minutos. Solo si el plan trae orderflow y alguna de las otras dos.
- **Qué se pierde**: en contado y futuros, nada: a los 5 minutos de acabar todos sus minutos dicen 60 s. orderflow paga el suyo, uno o dos
  minutos con unos 50 s: a él no se lo rehace nadie.
- **Qué se ve en la pantalla**: las ventanas de 3 a 30 minutos dicen «sin dato» de 3 a 4 minutos, desde que se reinician ws y scalp hasta que
  se rehace su minuto; la de 1 hora sigue con cifra. El 24 de diciembre, sin esto, la de 15 minutos estuvo unos 16 sin dato y la de 1 hora, una hora.
- **Si orderflow no llega** (no corre, o a los 230 s no tiene un minuto entero), ws y scalp se reinician sin él. Lo dicen
  `deploy.log` («WARNING: orderflow …») y el motivo de `deployment.json` y de `ultimo-despliegue.json`. El minuto puede quedarse corto.
- **Si la orden muere esperando** (kill -9, la máquina) nadie queda parado, pero sí dos releases en marcha: `ultimo-despliegue.json` se queda en
  «en-curso» y lo dice. Lo cierra la siguiente orden, deploy o rollback.
- **Mientras se espera** corren dos releases. ws y scalp siguen escribiendo con el de antes y las tablas son las mismas: por aquí solo va un
  despliegue que no cambia `sql/schema.sql`. Es lo que ya pasa con cada servicio que un despliegue no reinicia.
- **Una vuelta atrás no espera**: reinicia todo seguido.
- **Con cambio de esquema** se para todo, se aplica y se arranca: ninguna captura oye mientras tanto. El minuto en que se para y el
  minuto en que se vuelve quedan cortos, y los de en medio, sin fila.
- **Un reinicio de systemd, del guardián o a mano** no tiene orden. ws y scalp guardan al parar el minuto en curso con los segundos que
  oyeron, así que no queda sin fila, y si orderflow siguió en pie lo rehacen. Para reiniciar los tres a mano: orderflow, dos minutos y
  medio, y los otros dos. Un proceso que muere sin aviso (SIGKILL, falta de memoria) no guarda nada: se pierden los tres minutos que tenía en
  memoria, y CAP-4 los rehace si orderflow los oyó.

Este desplegador no llega con el release: hay que instalarlo en 140 (`coin-op desplegador-instala`, [DEPLOYMENT.md](DEPLOYMENT.md)).

## El minuto rehecho con lo que oyó orderflow (CAP-4)

Dos procesos oyen las mismas operaciones de Binance y Bybit: el colector de cada tabla (`coinalyze-scalp`, `futures_trades_agg`;
`coinalyze-ws`, `spot_trades_agg`) y `coinalyze-orderflow`. Un minuto que el colector dejó con menos de 60 s, o sin fila, lo rehace él
mismo entre 190 y 215 s después de empezar si orderflow lo oyó entero, a él y al minuto siguiente: `app/minuto_entero.py`. La fila pasa a decir 60 y la combinada se
vuelve a sumar si los dos mercados están enteros; si no, se queda como estaba y sigue diciendo que es corta.

- En el journal: `minuto_rehecho tabla=… 48 s, compra y venta …; orderflow, entero, …` por cada fila, y `minuto_sin_rehacer` una vez por la
  que no se puede (oímos más que orderflow, o en el contado su cinta no trae todas las operaciones).
- Si orderflow tiene cortado el minuto siguiente no se rehace, y no lo dice: con un corte detrás, su 60 ha sido falso (9 de 17 del
  2026-12-17 al 21). K92 y la comparación de las dos capturas de K108 no verían un 60 falso de orderflow en una fila rehecha: la comparan
  con él. Lo ve la vela: K108 sale en rojo si un minuto de `binance_usdm` que dice 60 no llega al 99 % del volumen de la suya.
- El minuto siguiente tiene que traer además alguna operación, y el cero de un mercado que calla necesita que en ese minuto se oyera a otra moneda
  por la misma conexión (CAP-8). El 2026-12-03 Bybit se quedó muda a las 21:22Z: orderflow dio por enteros ese minuto, con 12.214 de 42.384
  operaciones de BTC, y el siguiente, con ninguna de 65.397. Mientras no se pruebe, la fila combinada no se escribe; si el minuto siguiente se
  cierra entero más tarde, nace en una pasada posterior de la misma hora.
- Mira la última hora. Lo de antes no se toca solo: el contado, con `coin-op repone-spot`; los futuros, con
  `coin-op repone-sesiones --flujo` (abajo).
- La cuenta y las grandes de un minuto rehecho son las de orderflow, también en los futuros de Binance desde CAP-5. Si su cinta no trae todas las
  operaciones, las grandes de futuros son las que se oyeron. En el minuto que escribió la versión de antes la cuenta es la suya y una más.
- Qué garantiza `covered_seconds = 60` en una fila rehecha: el volumen de compra y de venta, y la cuenta. De las grandes de futuros
  (`large_buy_usd`, `large_sell_usd` de `futures_trades_agg`) no garantiza nada: pueden ser una cota por abajo y la fila no lo dice. No las lee nadie;
  `tests/test_ven1_cuentas.py` se pone en rojo si alguien empieza. Las de las filas de 5 s, que son las de `/api/stream`, no se rehacen.
- Hasta CAP-5 una operación junta de Binance a caballo de dos minutos caía entera en uno en orderflow y aquí partida: en esas filas
  el volumen de un minuto suelto puede separarse varios puntos entre las dos capturas sin que falte nada, y lo que sobra en uno es lo que
  falta en el de al lado. K108 no la cuenta; lo demás, si pasa de 3 minutos en 24 h por mercado y moneda, sale en rojo.

### Lo que falta al final de una ventana de flujo (CAP-8)

`app/flujo_ventana.py` juzga las ventanas de CVD, delta, absorción y las dos matrices. Que otra moneda hable prueba que la conexión vivía, no que
esta callara. Lo que falta al final es una de estas cuatro cosas:

| Qué es | Qué lo prueba | Qué se sirve |
|---|---|---|
| Silencio confirmado | una operación suya detrás, aunque sea posterior al corte, o el total del minuto con 60 s y ni una operación más | la cifra, entera |
| Silencio inferido | solo que se oía a otra moneda | sin cifra: `silence_unconfirmed` |
| Captura perdida | no se oyó a nadie, o a una bolsa sola, o el total dice menos de 60 s | sin cifra: `internal_gap` o `agg_minutes_short` |
| Fila que aún puede llegar | es de los 30 s anteriores a la lectura | la cifra; `end_gap_seconds` dice cuánto falta |

El silencio inferido solo sale en una lectura de una hora pasada, o si la respuesta tarda más de 5 s: en vivo esos 30 s no se piden. La serie de una
bolsa sola lo da también en vivo mientras la otra está cortada, si calla un cubo (CAP8-N5).

El total del minuto no ve que se calle una sola moneda con la conexión viva: dice 60 s porque se oía a otra, hasta que lleva 180 s sin operar. Con él,
esa pérdida pasa por silencio confirmado (CAP8-N4).

### Lo que se oyó y no se pudo guardar (CAP-9)

Todo lo que llega de una bolsa queda escrito o queda declarado en `data_gap`. Qué se ve en cada caso:

| En el journal | De quién | Qué pasó | Qué queda |
|---|---|---|---|
| `libro_commit_sin_respuesta` | libro | la base guardó el minuto y la respuesta se perdió | el minuto, una vez; no hay que hacer nada |
| `libro_minuto_apartado` | libro | la base rechaza ese minuto por lo que lleva | hueco `source_failure` de un minuto por serie; los demás entran. El latido dice `degraded` y `escritor=aparta` los dos minutos siguientes. Con más de uno, mirar la traza que va detrás |
| `libro_reloj_atras` | libro | el reloj del servidor retrocedió más de 5 s | no se fotografía hasta que vuelve a su sitio. Hueco `collector_outage` de todo ese rato, y los minutos ya escritos en él dejan de decir 60 s. Mirar `timedatectl` |
| `libro_huecos_sin_declarar` | libro | la base no aceptó uno de esos huecos | se repite cada segundo |
| `liquidation_stop_lost` | scalp | al parar, la base no aceptó en 10 s las liquidaciones pendientes | hueco `collector_outage` por moneda y bolsa. Si delante no hay más que `scalp_drain_failed`, tampoco se pudo declarar y solo quedan esas dos horas del log |
| `liquidation_unreadable` | scalp | una liquidación sin precio, cantidad, lado o fecha, o leída más de 120 s tarde | hueco `source_failure` de un segundo |
| `opciones_oi_foto_sin_escribir` | ingesta | la base no guardó la foto de opciones | se vuelve a pedir a los 1, 3 y 10 minutos |

- Una operación ilegible de orderflow ya no se lleva el mensaje entero. Suma uno en `mal_formados` del latido, como antes, y además su minuto dice
  59 s y se declara. Si `mal_formados` crece sin parar, la bolsa cambió su formato.
- Derivados: `el OI de la respuesta es de mas de 60 s antes que su marca` en el motivo de un hueco es que Binance contesta con un interés abierto
  que ya no se mueve. En los trimestrales el plazo es de 3 horas: esa hora es la de su última operación, y un domingo pasan más de una
  sin ninguna sin que falle nada.
- Una foto de opciones con un grupo sin filas útiles sale `parcial` (o `error`) con `ninguna fila util` en `detalle`; antes salía `ok`.
- `completos_desde`, en `/api/libro/cobertura` y `/api/orderflow/cobertura`, es desde cuándo se guardan los minutos completos
  (`LIBRO_RETENTION_DAYS` y `ORDERFLOW_CELL_RETENTION_DAYS`): los esperados se cuentan desde ahí, y los cortos de antes siguen en `filas`.
  De una serie más joven que eso, desde su primer minuto (CAP-10); con varias bolsas es el de la más antigua, y cada una lleva sus
  `minutos_esperados`.
- `/api/orderflow/grandes-ahora` dice `FALTA DATO`, con los importes en `null`, en una ventana sin una sola operación de la moneda en la cinta.

Al parar, `coinalyze-scalp` tiene 30 s de systemd y a los 25 corta sus conexiones con la base. Con la base sana las liquidaciones pendientes son
un `INSERT` a la vez que los minutos. Con la tabla cerrada: hasta 10 s de cerrar las tareas, 10 de intentarlo y lo que cueste declararlo.

### El umbral de «orden grande» (CAP-10)

`ORDERFLOW_UMBRAL_7_DIAS=1` en `/etc/coinalyze/coinalyze.env`, y reiniciar `coinalyze-orderflow`, hace que el umbral se calibre con los últimos 7 días
completos de los 14 anteriores, aunque no sean seguidos. Viene **apagado**: con los tres días de cinta medidos, lo que se pinta como grande o muy grande
cambia más de un 20 %. `ORDERFLOW_UMBRAL_SEMANA=1` enciende en su lugar la regla de la semana natural entera, que mueve lo mismo el primer lunes en que
la tenga. Sin ninguna de las dos (así viene desde el tren 16, CTR1-N8) el umbral vigente no cambia: encender una es decisión del operador.

- Completo es el 98 % (V-12) de los USD de `orderflow_minuto` en el histograma y de los segundos oídos, en perp y en spot.
- `orderflow_umbral_dias` en el journal dice qué días usa y cuáles deja fuera y por qué; con menos de 7, `el umbral sigue como estaba`.
- `orderflow_umbral_nuevo` es el cambio. Apagarlo después no lo deshace: la fila nueva sigue vigente.
- Una lectura cuyo rango cruza un cambio lo dice al final de `regla`, con los dos importes y la hora.
- `/api/orderflow/tamanos` dice en `fuente` los días cortos: los que tienen al menos un 0,5 % menos que los minutos, porque se reparó un hueco.

La tarjeta «tasa base» se cuenta una vez por hora en `coinalyze-api` (`vigila_tasa_base`), con 120 s de plazo, y dice a qué hora. Tras un reinicio
está sin dato hasta que acaba la primera. Si una cuenta falla queda la anterior, lo dice y se repite a los 5 minutos (`signal_base_rate_failed`).

### Hasta dónde llega cada fuente (VEN-1)

Una ventana más larga que las filas de 5 s se sirve en dos trozos: lo cerrado, con los totales de 1 min y su cuenta de segundos (V-12, 98 %), y
la cola, con las filas de 5 s, juzgada minuto a minuto. La costura es el último total. Se le pregunta a la base por bolsa (`_principios`) y no a
lo que se acaba de leer, porque lo leído depende de qué otras ventanas se pidan:

- El último total de las dos bolsas, si acabó antes del corte y entre él y la primera fila de 5 s no queda ningún minuto. Si no lo hay, el de la
  bolsa que se mira: con una parada, la otra se juzga con lo suyo.
- Si tampoco lo hay, la ventana sale sin cifra. Lo de entre medias no lo guarda nadie.
- La cola se lee desde ese total, esté donde esté, y como mínimo la última hora.

Hasta VEN-1 se leía solo la última hora. Con los totales parados más de 57 minutos y las filas de 5 s llegando, 8 h salía `agg_minutes_missing` pedida
sola o con 5m, 15m, 1h y 4h, y entera con su cifra si se pedía también 3 h; a 4 h le pasaba lo mismo junto a 8 h. Se callaba una cifra buena; nunca
se dio una mala. En producción no llegó a pasar: del 2026-11-18 al 12-25 los totales solo faltaron más de una hora el 12-19 (19:00-22:02Z) y el 12-22
(09:59-12:06Z), con todos los servicios parados, y entonces tampoco había filas de 5 s.

## Cuando cambia la regla de la señal (SEN-1)

La tarjeta «tasa base», la supervivencia y la persistencia se miden solo con las observaciones de la regla que se escribe hoy
(`SCALP_SIGNAL_LOGIC_VERSION`). Tras instalar una versión nueva la cuenta empieza de cero, y es lo esperado:

- la tarjeta dice «pocos casos: N bloques de 60 min …» con la regla y su fecha, hasta tener 30 bloques con su resultado. Son 30 horas
  distintas con alguna señal accionable y cumplida: un día y pico como poco, y más si hay pocas señales;
- la persistencia dice «pocos casos: N episodios …» hasta tener 30, y su `dias` son los que lleva la regla, con decimales;
- nada se borra: las filas de antes siguen guardadas y los informes por versión las leen.

`scripts/calibrate_signals.py` lee `scalp_signal_snapshot`, que no guarda la versión. La fecha del cambio la saca de `signal_observation` y
corta ahí cada moneda; la salida y `signal_rule` del informe dicen dónde cortó, o que el cambio no consta y las filas
pueden ser de reglas distintas.

Un manifiesto nuevo del walk-forward se congela con el spec 5, el de la señal v3 (la orden entera está en `docs/SIGNAL_WALK_FORWARD.md`).
Los manifiestos ya congelados no cambian.

Si se vuelve a una versión anterior y luego otra vez a la nueva dentro de los 30 días, las dos reglas quedan intercaladas. La tarjeta sigue
bien, y K90 y K95 cuentan tambien solo la regla en vigor (SEN1-N12). Los dos dicen NO MEDIDO mientras la tarjeta diga «pocos
casos», y K95 hasta que haya 100 bloques, unos cuatro dias.

## Lo que dicen /flujo, /libro y /terminal cuando falta dato (PAG-1)

Ninguna de estas frases es una avería de la página: es dato que no hay. Lo que hay que mirar es la captura (`/api/orderflow/cobertura`).

- `/flujo`, vela en curso con marca ámbar «en curso · faltan n/N»: n minutos-venue ya pasados que no se escucharon. Un minuto se echa en
  falta a los 30 s de cerrarse (se escribe a los 10). El CVD de sesión con marco ámbar arrastra esa falta.
- `/flujo`, celda de CVD vacía con una sesión que no cae en borde de vela (`eeuu` en 1h, 4h y 1d): la página pide el delta de la sesión a
  `/api/orderflow/sesiones` (una petición por cada 7 sesiones, solo con la fila del CVD encendida). Sin él no hay cifra; se vuelve a pedir
  cada 60 s. La sesión en curso la tiene cuando cierra la vela de su apertura (y 90 s más).
- `/flujo`, panel con marco ámbar y línea a medias: el cubo está incompleto y la línea ocupa la parte de sus puntos que hay, no su hora.
  Rayado a la izquierda, con la página abierta más de 21 h en 1m: más atrás del tope de la ruta (1.500 velas); recargar no lo trae.
- `/flujo`, cinta: tras más de 60 min oculta sale un 422 durante unos 10 s y se recarga sola la última hora, una vez.
- `/libro`, «PARCIAL»: ese nivel solo se conoce en parte al paso guardado; no se pinta ni se suma. Con un paso mayor que el guardado sale
  sobre todo en las columnas del vivo, donde acaba el libro y empieza la capa honda: al recargar se completa.
- `/libro`, volumen de debajo: rayado, nadie escuchó ese minuto; raya ámbar arriba, se escuchó a medias. El aviso cuenta los dos.
- `/libro`, «sin escribir aún» en columnas viejas: la página no las vio y las está pidiendo; si la ruta falla insiste a los 15, 30, 60…
  hasta 300 s. Solo pasa a HUECO cuando la base contesta que no la tiene. Con el reloj del ordenador adelantado, igual.
- `/terminal`, «FALTA DATO en n de 24 horas»: horas de `orderflow_orden_hecha` sin sumar; las cifras son de las otras. La hora recién cerrada
  se suma a los ~11 min: hasta 20 min después dice «aún no está sumada», que no es una falta.

## Las sesiones que se sumaron con minutos cortos (CAP-6)

`cvd_fut_2v_usd` y `cvd_spot_usd` de `daily_session_agg` se suman minuto a minuto con las dos capturas: un minuto que la tabla del colector
tiene corto, o no tiene, sale de orderflow si orderflow lo prueba entero, a él y al minuto siguiente. Un 60 de orderflow con el siguiente
cortado no prueba nada: su suma entra solo si de la del colector se oyó menos, y ese minuto cuenta como corto. Es la misma prueba en el
colector, en la suma, en la orden y en K81: `entero_sql` de `app/minuto_entero.py`. Lo de antes se rehace una vez:

1. `coin-op repone-sesiones --desde 2026-11-11 --hasta AAAA-MM-DD --flujo` solo mira: una línea por sesión que cambiaría, con lo guardado y lo
   que daría, cuántos minutos salen de orderflow y cuáles no tiene enteros ninguna captura. No usa la red. También dice los minutos de
   `futures_trades_agg` de la última semana (la tabla guarda 168 h) que rehace, con la misma cuenta que el colector.
2. Con `--escribe`, lo hace: un mes, un lote, con su copia en la misma carpeta que las demás de `repone-sesiones`. La segunda vez,
   `cambiadas=0`. Sale con 2 si alguna sesión se queda «sin probar»: su cifra no se toca.
3. `coin-op repone-sesiones --deshace LOTE` (y `--escribe`) devuelve las filas, los minutos y los huecos de ese lote, o nada si algo cambió después.

La misma orden cierra los huecos de `futures_trades` que ya no lo son: con todos sus minutos enteros en una de las dos capturas y contados en la
cifra de sus sesiones, pasan a repuestos y `/api/daily` deja de tapar esa cifra. Cada hueco abierto del tramo sale en una línea, con lo que le
falta si se queda. Los de las últimas 24 horas se quedan siempre: tapan también las ventanas cortas.

Una cifra guardada solo se cambia si los minutos sin probar llevan como mucho el 1 % del volumen de la sesión y si la nueva acierta más. Eso
lo dicen las velas de 1 min de Binance sumadas a lo de Bybit: la línea «se queda» da las tres cifras y la duda, y con ella no hay nada que
hacer. Las de noviembre suelen quedarse, porque se sumaron con la tabla entera y orderflow estaba más corto. Donde no había cifra vale la
regla de siempre, el 95 % de los segundos. Las sesiones que la pasada de cada hora aún rehace se dicen y no se escriben aquí: salen con la
misma cuenta. Pero cuando la retención ya se llevó sus filas de `futures_trades_agg` la pasada no cambia una cifra que ya hay.
La misma orden vuelve a sumar `inst_delta_usd` de `spot_trades_agg` (REV4-N1): tras `repone-spot`, una sesión en la que otro minuto solo lo
tenía orderflow se quedaba con el institucional de antes. `inst_2v_minutes` dice con cuántos minutos se sumó; sin dato, es una fila anterior a
esa cuenta: si la retención aún no pasó por ella se cambia, y si pasó, se queda y se dice.
K81 compara las siete últimas con la suma de orderflow, y dice las que no puede juzgar: orderflow no prueba enteros los minutos que llevan
más del 1 % del volumen, o no hay cifra guardada.
Las señales, las entradas y el veredicto del día que usaron esos minutos se quedan como se vieron: es lo que se supo entonces. Antes de esto, los minutos de orderflow tienen que estar repuestos
(`bordes-cinta`, `repone-cinta`): si no, saldrán «sin probar».

`coin-op repone-cinta --ordenes` busca las horas repuestas antes de que las órdenes vinieran con el minuto: dicen que están sumadas y casi no
tienen órdenes grandes. Si los minutos sin las suyas llevan la mitad o más del volumen de la hora, `--escribe` pone en su marca que se
perdieron, y las rutas de órdenes grandes la dan sin dato. Con menos, la deja sumada y apunta
en `orderflow_orden_hecha.falta` qué parte del volumen le falta: las tres rutas la enseñan en `horas_a_medias`. Vacía quiere decir que nadie
la ha medido, no que esté entera. Su copia se llama `repone-…-ordenes-DÍA.jsonl.gz` y
se deshace con `coin-op repone-cinta --deshace`.

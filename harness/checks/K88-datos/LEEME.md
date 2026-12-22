# K88-datos: el arbol fijo del brazo 3 de K88

Un arbol minimo (`app/`, `sql/schema.sql`) con una pregunta de respuesta conocida: en que FICHERO Y LINEA esta cada
sentencia. `esperado.tsv` se escribio a mano, contando las lineas en los ficheros; no lo produce ningun programa.

No es codigo del producto ni se importa: K88 corre sobre el el generador del arbol que mide (`--repo K88-datos --json`)
y compara. Es fijo a proposito: las lineas del arbol vivo cambian en cada commit y un control que hay que corregir en
cada commit se acaba quitando, que es lo que le paso a este (K88-I4). Si se toca un fichero de aqui, se recuentan sus
lineas en `esperado.tsv`; nunca se copia la salida del generador.

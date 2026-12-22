"""Arbol fijo de K88: ver LEEME.md."""
from app.sentencias import AVISA_SQL, GUARDA_SQL


async def guarda(conn, filas):
    await conn.executemany(GUARDA_SQL, filas)
    await conn.executemany(AVISA_SQL, filas)


async def corrige(conn, ts, cierre):
    await conn.execute(
        """
        -- el verbo no esta en la linea que abre la cadena, ni en la siguiente
        UPDATE vela_fija SET cierre = $2 WHERE ts = $1
        """,
        ts, cierre,
    )


async def purga(conn, dias):
    await conn.execute(f"""
        DELETE FROM vela_fija
        WHERE ts < now() - interval '{int(dias)} days'
    """)
    await conn.execute("DELETE FROM aviso_fijo WHERE ts < now() - interval '1 day'")

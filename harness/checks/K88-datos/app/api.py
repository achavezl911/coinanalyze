"""Arbol fijo de K88: ver LEEME.md."""
from fastapi import FastAPI

app = FastAPI()


@app.get("/fijo/velas")
async def velas_fijas(conn):
    return await conn.fetch(
        """

        SELECT ts, cierre
        FROM vela_fija
        """
    )

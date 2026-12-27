import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from redis import Redis

cache = Redis(
    host=os.getenv("REDIS_HOST", "cache"),
    port=int(os.getenv("REDIS_PORT", "6379")),
    password=os.getenv("REDIS_PASSWORD"),
    decode_responses=True,
    socket_timeout=3,
    socket_connect_timeout=3,
)


@contextmanager
def db(owner=None, readonly=False):
    with psycopg.connect(connect_timeout=4, row_factory=dict_row) as c:
        if readonly:
            c.execute("SET TRANSACTION READ ONLY")
        c.execute("SET LOCAL statement_timeout='8s'")
        if owner:
            c.execute("SELECT set_config('quill.owner',%s,true)", (str(owner),))
        yield c

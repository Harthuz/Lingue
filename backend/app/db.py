from contextlib import contextmanager
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

pool: ConnectionPool | None = None


def open_pool() -> None:
    global pool
    if not config.DATABASE_URL:
        raise RuntimeError("DATABASE_URL não definida; rode ./setup.sh")
    pool = ConnectionPool(
        config.DATABASE_URL, min_size=1, max_size=8, open=True,
        kwargs={"row_factory": dict_row, "options": f"-c timezone={config.TIMEZONE}"},
    )
    pool.wait(timeout=30)
    with pool.connection() as conn:
        conn.execute((Path(__file__).parent / "schema.sql").read_text())


def close_pool() -> None:
    if pool:
        pool.close()


@contextmanager
def tx():
    """Uma transação por requisição: qualquer exceção desfaz tudo."""
    assert pool is not None
    with pool.connection() as conn:
        yield conn

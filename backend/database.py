import os
from contextlib import contextmanager
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import RealDictCursor

load_dotenv()

@contextmanager
def connection():
    conn = psycopg2.connect(os.environ['DATABASE_URL'], connect_timeout=5)
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                yield cur
    finally:
        conn.close()


def rows(sql, values=()):
    with connection() as cur:
        cur.execute(sql, values)
        return [dict(row) for row in cur.fetchall()]


def one(sql, values=()):
    result = rows(sql, values)
    return result[0] if result else None


def execute(sql, values=()):
    with connection() as cur:
        cur.execute(sql, values)

import os
import threading

from dotenv import load_dotenv
import mysql.connector

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - optional if running MySQL-only
    psycopg = None
    dict_row = None

load_dotenv()

DB_ERRORS = (
    (mysql.connector.Error, psycopg.Error)
    if psycopg is not None
    else (mysql.connector.Error,)
)

_PG_SCHEMA_LOCK = threading.Lock()
_PG_INITIALIZED_URLS = set()

POSTGRES_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        name VARCHAR(100) NOT NULL,
        email VARCHAR(150) NOT NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chat_history (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        message TEXT NOT NULL,
        response TEXT NOT NULL,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chat_history_user_id ON chat_history (user_id)",
)


class _PostgresConnectionWrapper:
    """Adapter giving psycopg connections mysql-connector-compatible cursor(dictionary=True)."""

    def __init__(self, conn):
        self._conn = conn

    def cursor(self, dictionary=False):
        if dictionary:
            return self._conn.cursor(row_factory=dict_row)
        return self._conn.cursor()

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        return self._conn.close()

    def __enter__(self):
        self._conn.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return self._conn.__exit__(exc_type, exc_val, exc_tb)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def get_db_engine():
    """Select 'postgres' when DATABASE_URL is configured (e.g. Render/Aiven), else 'mysql'."""
    explicit_engine = os.getenv("DB_ENGINE", "").strip().lower()
    if explicit_engine in ("postgres", "postgresql"):
        return "postgres"
    if explicit_engine == "mysql":
        return "mysql"
    if os.getenv("DATABASE_URL", "").strip():
        return "postgres"
    return "mysql"


def _normalize_postgres_url(database_url):
    if database_url.startswith("postgres://"):
        return "postgresql://" + database_url[len("postgres://"):]
    return database_url


def _ensure_postgres_schema(raw_conn, cache_key):
    if cache_key in _PG_INITIALIZED_URLS:
        return

    with _PG_SCHEMA_LOCK:
        if cache_key in _PG_INITIALIZED_URLS:
            return
        cur = raw_conn.cursor()
        try:
            for stmt in POSTGRES_SCHEMA_STATEMENTS:
                cur.execute(stmt)
            raw_conn.commit()
        finally:
            cur.close()
        _PG_INITIALIZED_URLS.add(cache_key)


def _get_mysql_connection():
    connect_kwargs = {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DATABASE", "oly_chat"),
        "connection_timeout": int(os.getenv("MYSQL_CONNECT_TIMEOUT", "10")),
    }

    ssl_ca = os.getenv("MYSQL_SSL_CA", "").strip()
    if ssl_ca:
        connect_kwargs["ssl_ca"] = ssl_ca

    return mysql.connector.connect(**connect_kwargs)


def _get_postgres_connection():
    if psycopg is None:
        raise RuntimeError(
            "psycopg is required for PostgreSQL support. Install psycopg[binary]."
        )

    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("DATABASE_URL environment variable is required for PostgreSQL.")

    dsn = _normalize_postgres_url(database_url)
    connect_kwargs = {
        "connect_timeout": int(
            os.getenv("DB_CONNECT_TIMEOUT", os.getenv("MYSQL_CONNECT_TIMEOUT", "10"))
        )
    }

    sslmode = os.getenv("PG_SSLMODE", "").strip()
    if sslmode and "sslmode=" not in dsn.lower():
        connect_kwargs["sslmode"] = sslmode

    sslrootcert = (
        os.getenv("PG_SSL_ROOTCERT", "").strip()
        or os.getenv("DB_SSL_CA", "").strip()
    )
    if sslrootcert and "sslrootcert=" not in dsn.lower():
        connect_kwargs["sslrootcert"] = sslrootcert

    raw_conn = psycopg.connect(dsn, **connect_kwargs)
    _ensure_postgres_schema(raw_conn, dsn)
    return _PostgresConnectionWrapper(raw_conn)


def init_postgres_schema():
    """Explicitly initialize PostgreSQL tables using DATABASE_URL."""
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("DATABASE_URL environment variable is required.")

    dsn = _normalize_postgres_url(database_url)
    _PG_INITIALIZED_URLS.discard(dsn)
    conn = _get_postgres_connection()
    conn.close()


def get_db_connection():
    """Return a database connection for the active environment (MySQL locally, PostgreSQL on Render)."""
    if get_db_engine() == "postgres":
        return _get_postgres_connection()
    return _get_mysql_connection()

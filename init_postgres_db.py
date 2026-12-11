"""Standalone cloud PostgreSQL schema initialization script for OLY-Chat."""

from database import get_db_engine, init_postgres_schema


def main():
    if get_db_engine() != "postgres":
        raise SystemExit(
            "DATABASE_URL is not set. Set DATABASE_URL to initialize PostgreSQL tables."
        )
    init_postgres_schema()
    print("PostgreSQL schema initialized successfully (users, chat_history).")


if __name__ == "__main__":
    main()

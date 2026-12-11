import os

from dotenv import load_dotenv
import mysql.connector

load_dotenv()


def get_db_connection():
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

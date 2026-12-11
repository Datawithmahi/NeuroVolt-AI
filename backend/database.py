from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Iterable, Sequence


class CursorAdapter:
    def __init__(self, cursor):
        self._cursor = cursor

    def fetchone(self):
        row = self._cursor.fetchone()
        return dict(row) if row is not None and not isinstance(row, dict) else row

    def fetchall(self):
        rows = self._cursor.fetchall()
        return [dict(row) if not isinstance(row, dict) else row for row in rows]


class PostgresConnection:
    def __init__(self, database_url: str):
        import psycopg
        from psycopg.rows import dict_row

        self.connection = psycopg.connect(database_url, row_factory=dict_row)

    @staticmethod
    def translate(sql: str) -> str:
        sql = sql.replace("INSERT OR IGNORE INTO", "INSERT INTO")
        sql = sql.replace("?", "%s")
        if sql.strip().upper().startswith("INSERT INTO") and " ON CONFLICT " not in sql.upper():
            sql = sql.rstrip(";") + " ON CONFLICT DO NOTHING"
        return sql

    def execute(self, sql: str, params: Sequence | tuple = ()) -> CursorAdapter:
        cursor = self.connection.cursor()
        cursor.execute(self.translate(sql), params)
        return CursorAdapter(cursor)

    def executemany(self, sql: str, params_list: Iterable[Sequence]) -> None:
        cursor = self.connection.cursor()
        cursor.executemany(self.translate(sql), params_list)

    def executescript(self, sql: str) -> None:
        with self.connection.cursor() as cursor:
            for statement in (part.strip() for part in sql.split(";")):
                if statement:
                    cursor.execute(statement)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.connection.commit()
        else:
            self.connection.rollback()
        self.connection.close()

    def close(self):
        self.connection.close()


class Database:
    def __init__(self, database_path: Path, database_url: str | None = None):
        self.database_url = database_url or os.getenv("DATABASE_URL")
        self.database_path = database_path
        self.dialect = "postgresql" if self.database_url else "sqlite"

    def connect(self):
        if self.dialect == "postgresql":
            return PostgresConnection(self.database_url)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection


def seed_insert(sql: str, dialect: str) -> str:
    if dialect == "postgresql" and sql.strip().upper().startswith("INSERT INTO"):
        return sql.rstrip(";") + " ON CONFLICT DO NOTHING"
    return sql

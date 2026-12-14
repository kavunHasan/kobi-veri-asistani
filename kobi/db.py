"""Read-only, sandboxed query execution.

Layers of defence, from cheapest to strongest:
1. The SQL is parsed by DuckDB itself; exactly one SELECT statement is allowed.
2. The database is opened read-only, so writes fail even if (1) were bypassed.
3. External access (read_csv('C:/...'), COPY, ATTACH, httpfs) is switched off and the
   configuration is locked, so a SELECT cannot read files outside the database.
4. Results are fetched with a row cap and the query is interrupted after a timeout.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

from kobi.config import DB_PATH

MAX_ROWS = 200
TIMEOUT_S = 10.0


class UnsafeSQLError(ValueError):
    """Raised when generated SQL is not a single read-only SELECT."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]
    truncated: bool = False
    meta: dict = field(default_factory=dict)


_FENCE = re.compile(r"```(?:sql)?\s*(.*?)```", re.S | re.I)


def extract_sql(text: str) -> str:
    """Pull SQL out of a model reply (fenced block or bare text)."""
    m = _FENCE.search(text)
    sql = m.group(1) if m else text
    return sql.strip().rstrip(";").strip()


def connect(path: Path = DB_PATH) -> duckdb.DuckDBPyConnection:
    if not Path(path).exists():
        raise FileNotFoundError(f"{path} not found. Run: python -m kobi.datagen")
    con = duckdb.connect(str(path), read_only=True)
    # Connections to the same file in one process share a database instance; the
    # settings below may already be applied (and locked) by an earlier connection.
    if con.execute("SELECT current_setting('enable_external_access')").fetchone()[0]:
        con.execute("SET enable_external_access = false")
    if not con.execute("SELECT current_setting('lock_configuration')").fetchone()[0]:
        con.execute("SET lock_configuration = true")
    return con


def check_sql(con: duckdb.DuckDBPyConnection, sql: str) -> str:
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQLError("Boş sorgu.")
    try:
        statements = con.extract_statements(sql)
    except duckdb.Error as e:
        raise UnsafeSQLError(f"SQL ayrıştırılamadı: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQLError("Yalnızca tek bir SELECT sorgusuna izin var.")
    if statements[0].type != duckdb.StatementType.SELECT:
        raise UnsafeSQLError(f"Yalnızca SELECT çalıştırılır (gelen: {statements[0].type.name}).")
    return sql


def run_query(
    con: duckdb.DuckDBPyConnection, sql: str, max_rows: int = MAX_ROWS, timeout_s: float = TIMEOUT_S
) -> QueryResult:
    sql = check_sql(con, sql)
    timer = threading.Timer(timeout_s, con.interrupt)
    timer.start()
    try:
        cur = con.execute(sql)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchmany(max_rows + 1)
    finally:
        timer.cancel()
    truncated = len(rows) > max_rows
    return QueryResult(columns=columns, rows=rows[:max_rows], truncated=truncated)

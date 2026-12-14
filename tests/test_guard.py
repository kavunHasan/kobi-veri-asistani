import duckdb
import pytest

from kobi.db import UnsafeSQLError, extract_sql, run_query


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM sales",
        "DROP TABLE customers",
        "UPDATE customers SET credit_limit = 0",
        "SELECT 1; DROP TABLE sales",
        "COPY sales TO 'x.csv'",
        "ATTACH 'other.duckdb' AS o",
        "CREATE TABLE t AS SELECT 1",
        "PRAGMA database_list",
        "",
    ],
)
def test_rejects_non_select(con, sql):
    with pytest.raises(UnsafeSQLError):
        run_query(con, sql)


def test_no_file_access_from_select(con):
    with pytest.raises(duckdb.Error):
        run_query(con, "SELECT * FROM read_csv('C:/Windows/win.ini')")


def test_settings_locked(con):
    with pytest.raises(duckdb.Error):
        con.execute("SET enable_external_access = true")


def test_row_cap(con):
    res = run_query(con, "SELECT * FROM sales", max_rows=50)
    assert len(res.rows) == 50 and res.truncated


def test_extract_sql():
    assert extract_sql("Here:\n```sql\nSELECT 1;\n```") == "SELECT 1"
    assert extract_sql("SELECT 2") == "SELECT 2"

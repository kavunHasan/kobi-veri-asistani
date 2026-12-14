"""Question -> SQL -> guarded execution -> Turkish answer."""

from __future__ import annotations

import datetime as dt
import decimal
import sys
from dataclasses import asdict, dataclass, field

import duckdb

from kobi.answer import grounded, template_answer
from kobi.db import QueryResult, UnsafeSQLError, connect, extract_sql, run_query
from kobi.providers import Provider, get_provider


@dataclass
class Answer:
    question: str
    provider: str
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    truncated: bool = False
    answer: str = ""
    answer_source: str = "template"  # template | model | model-rejected
    error: str | None = None
    error_kind: str | None = None  # generation | unsafe | execution

    def to_dict(self) -> dict:
        return asdict(self)


def _jsonable(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def to_markdown(res: QueryResult, limit: int = 20) -> str:
    head = "| " + " | ".join(res.columns) + " |\n|" + "---|" * len(res.columns) + "\n"
    body = "\n".join("| " + " | ".join(str(_jsonable(v)) for v in r) + " |" for r in res.rows[:limit])
    return head + body


def ask(question: str, provider: Provider | None = None, con: duckdb.DuckDBPyConnection | None = None,
        phrase: bool = True) -> Answer:
    provider = provider or get_provider()
    own = con is None
    con = con or connect()
    out = Answer(question=question, provider=provider.name)
    try:
        try:
            raw = provider.generate_sql(question)
        except Exception as e:  # network, auth, refusal
            out.error, out.error_kind = f"SQL üretilemedi: {e}", "generation"
            out.answer = "Soruyu SQL'e çeviremedim."
            return out
        out.sql = extract_sql(raw)
        try:
            res = run_query(con, out.sql)
        except UnsafeSQLError as e:
            out.error, out.error_kind = str(e), "unsafe"
            out.answer = "Bu sorgu güvenlik kuralına takıldı; yalnızca okuma sorguları çalıştırılır."
            return out
        except duckdb.Error as e:
            out.error, out.error_kind = f"{type(e).__name__}: {e}".splitlines()[0], "execution"
            out.answer = "Sorgu çalıştırılırken hata oluştu."
            return out
        out.columns = res.columns
        out.rows = [[_jsonable(v) for v in r] for r in res.rows]
        out.truncated = res.truncated
        out.answer = template_answer(question, out.sql, res)
        if phrase:
            try:
                text = provider.phrase_answer(question, out.sql, to_markdown(res))
            except Exception:
                text = None
            if text:
                ok, _bad = grounded(text, question, out.sql, res)
                if ok:
                    out.answer, out.answer_source = text.strip(), "model"
                else:
                    out.answer_source = "model-rejected"  # model invented a number -> keep template
        return out
    finally:
        if own:
            con.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    q = " ".join(sys.argv[1:]) or "Bu yıl en çok satan 5 ürün hangileri?"
    a = ask(q)
    print(f"[{a.provider}]\nSQL: {a.sql}\n{a.answer}")
    if a.error:
        print("HATA:", a.error)

"""Turn a query result into a short Turkish answer.

Numbers always come from the query result. A model may phrase the sentence, but
`grounded()` checks every number in its text against the result; if one cannot be
traced back, the deterministic template answer is used instead.
"""

from __future__ import annotations

import datetime as dt
import decimal
import re

from kobi.db import QueryResult

MONTHS_TR = [
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
]
MONEY_HINTS = ("line_total", "amount", "unit_cost", "unit_price", "balance", "credit_sales", "paid", "ciro", "tutar")


def fmt_number(v: float, decimals: int | None = None) -> str:
    """Turkish number format: 1.234.567,89"""
    if decimals is None:
        decimals = 0 if float(v).is_integer() else 2
    s = f"{float(v):,.{decimals}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def _is_money(sql: str, column: str) -> bool:
    text = (sql + " " + column).lower()
    if re.search(r"count\s*\(", column.lower()) or "quantity" in column.lower():
        return False
    return any(h in text for h in MONEY_HINTS)


def fmt_value(v, money: bool = False) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "evet" if v else "hayır"
    if isinstance(v, (int, float, decimal.Decimal)):
        v = float(v)
        if money:
            return fmt_number(v, 2) + " TL"
        return fmt_number(v)
    if isinstance(v, (dt.date, dt.datetime)):
        return v.strftime("%d.%m.%Y")
    return str(v)


def template_answer(question: str, sql: str, res: QueryResult) -> str:
    if not res.rows:
        return "Bu soruya uyan kayıt bulunamadı."
    money = [
        _is_money(sql, c) and isinstance(res.rows[0][i], (int, float, decimal.Decimal))
        for i, c in enumerate(res.columns)
    ]
    if len(res.rows) == 1 and len(res.columns) == 1:
        v = res.rows[0][0]
        col = res.columns[0].lower()
        if isinstance(v, int) and col in ("ay", "month") and 1 <= v <= 12:
            return f"Cevap: {MONTHS_TR[v - 1]}."
        return f"Cevap: {fmt_value(v, money[0])}."
    if len(res.rows) == 1:
        parts = [f"{c}: {fmt_value(v, m)}" for c, v, m in zip(res.columns, res.rows[0], money)]
        return "Cevap: " + ", ".join(parts) + "."
    n = len(res.rows)
    shown = res.rows[:8]
    if len(res.columns) == 1:
        items = ", ".join(fmt_value(r[0], money[0]) for r in shown)
    else:
        items = "; ".join(
            f"{fmt_value(r[0], money[0])}: " + ", ".join(fmt_value(v, m) for v, m in zip(r[1:], money[1:]))
            for r in shown
        )
    more = f" (ve {n - len(shown)} satır daha)" if n > len(shown) else ""
    total = f"{n}{'+' if res.truncated else ''} sonuç"
    return f"{total}: {items}{more}."


# ------------------------------------------------------------------ grounding
_NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)(?![\w])")


def parse_tr_number(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def numbers_in_text(text: str) -> list[float]:
    return [parse_tr_number(m) for m in _NUM.findall(text)]


def _result_numbers(res: QueryResult) -> list[float]:
    out = []
    for row in res.rows:
        for v in row:
            if isinstance(v, (int, float, decimal.Decimal)) and not isinstance(v, bool):
                out.append(float(v))
            elif isinstance(v, (dt.date, dt.datetime)):
                out += [v.day, v.month, v.year]
            elif isinstance(v, str):
                out += numbers_in_text(v)
    out.append(float(len(res.rows)))
    return out


def grounded(answer: str, question: str, sql: str, res: QueryResult) -> tuple[bool, list[float]]:
    """Every number in `answer` must match a result value (allowing rounding), appear in
    the question or the SQL (years, limits), or be a small ordinal (1-12)."""
    sql_numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", sql)]
    allowed = _result_numbers(res) + numbers_in_text(question) + sql_numbers
    bad = []
    for x in numbers_in_text(answer):
        if x <= 12 and x.is_integer():
            continue
        ok = any(abs(x - a) <= max(0.51, abs(a) * 0.005) for a in allowed)
        # percentages written from ratios (0.153 -> %15,3)
        ok = ok or any(abs(x - a * 100) <= max(0.051, abs(a * 100) * 0.005) for a in allowed if abs(a) < 10)
        # "12,3 milyon TL" style abbreviations
        ok = ok or any(abs(x * 1e6 - a) <= abs(a) * 0.01 or abs(x * 1e3 - a) <= abs(a) * 0.01 for a in allowed)
        if not ok:
            bad.append(x)
    return (not bad), bad

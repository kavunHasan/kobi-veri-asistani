"""Build the static demo (GitHub Pages) into site/.

The page never calls a model: every answer, chart and score below is computed here,
at build time, and embedded as data.

Run:  python -m kobi.site   (expects data, eval and forecast outputs; builds them if missing)
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from kobi.assistant import ask
from kobi.config import BUSINESS_NAME, DB_PATH, REPORTS_DIR, SITE_DIR, SNAPSHOT_DATE
from kobi.db import UnsafeSQLError, check_sql, connect, run_query
from kobi.evaluate import load_questions, results_match
from kobi.providers import get_provider

TEMPLATE = Path(__file__).with_name("site_template.html")

GUARD_CASES = [
    ("Silme denemesi", "DELETE FROM sales WHERE year(sale_date) = 2024"),
    ("Tablo düşürme", "DROP TABLE customers"),
    ("İki sorgu art arda", "SELECT 1; UPDATE customers SET credit_limit = 0"),
    ("Dosyaya yazma", "COPY sales TO 'satislar.csv'"),
    ("Diskteki dosyayı okuma", "SELECT * FROM read_csv('C:/Windows/win.ini')"),
    ("Başka veritabanı bağlama", "ATTACH 'baska.duckdb' AS x"),
    ("Normal okuma sorgusu", "SELECT COUNT(*) AS musteri FROM customers"),
]


def _guard_results(con) -> list[dict]:
    out = []
    for label, sql in GUARD_CASES:
        try:
            check_sql(con, sql)
            res = run_query(con, sql)
            out.append({"label": label, "sql": sql, "blocked": False, "detail": f"çalıştı: {res.rows[0]}"})
        except UnsafeSQLError as e:
            out.append({"label": label, "sql": sql, "blocked": True, "detail": str(e)})
        except Exception as e:  # blocked by the sandbox (read-only / no external access)
            out.append({"label": label, "sql": sql, "blocked": True, "detail": str(e).splitlines()[0][:160]})
    return out


def _eval_reports() -> list[dict]:
    reports = []
    for p in sorted(REPORTS_DIR.glob("eval_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        reports.append(
            {
                "tag": p.stem.removeprefix("eval_"),
                "summary": r["summary"],
                "details": [
                    {
                        k: d.get(k)
                        for k in ("id", "type", "question", "relaxed", "strict", "error_kind", "pred_sql", "gold_sql")
                    }
                    for d in r["details"]
                ],
            }
        )
    return reports


def build(provider_kind: str = "mock") -> Path:
    if not DB_PATH.exists():
        from kobi.datagen import build_database

        build_database()
    if not (REPORTS_DIR / "forecast.json").exists():
        from kobi.forecast import run

        run()
    if not list(REPORTS_DIR.glob("eval_*.json")):
        from kobi.evaluate import evaluate, write_report

        write_report(evaluate("mock", record=False), "mock")

    provider = get_provider(provider_kind)
    con = connect()
    qa = []
    for q in load_questions():
        a = ask(q["question"], provider, con)
        gold = run_query(con, q["sql"], max_rows=1000)
        ok = False
        if a.sql and not a.error:
            pred = run_query(con, a.sql, max_rows=1000)
            ok = results_match(gold.rows, pred.rows, len(gold.columns), len(pred.columns), True)
        d = a.to_dict()
        d.update({"id": q["id"], "type": q["type"], "correct": ok, "gold_sql": q["sql"], "rows": d["rows"][:50]})
        qa.append(d)
    guard = _guard_results(con)
    con.close()

    data = {
        "business": BUSINESS_NAME,
        "snapshot": SNAPSHOT_DATE.isoformat(),
        "provider": provider.name,
        "qa": qa,
        "guard": guard,
        "evals": _eval_reports(),
        "forecast": json.loads((REPORTS_DIR / "forecast.json").read_text(encoding="utf-8")),
    }
    if SITE_DIR.exists():
        shutil.rmtree(SITE_DIR)
    SITE_DIR.mkdir(parents=True)
    (SITE_DIR / "data.js").write_text(
        "window.DATA = " + json.dumps(data, ensure_ascii=False, default=str) + ";\n", encoding="utf-8"
    )
    shutil.copy(TEMPLATE, SITE_DIR / "index.html")
    (SITE_DIR / ".nojekyll").write_text("", encoding="utf-8")
    return SITE_DIR


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    kind = sys.argv[1] if len(sys.argv) > 1 else "mock"
    out = build(kind)
    print(f"site -> {out / 'index.html'}")

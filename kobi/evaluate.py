"""Execution-accuracy evaluation on eval/questions.jsonl.

A prediction is correct when its result set equals the gold result set:
rows compared as a multiset (order ignored), numbers compared at 5 significant
digits, and column order ignored.

* strict  - same number of columns.
* relaxed - the prediction may carry extra columns (e.g. the revenue next to the
            product name) as long as some subset of its columns equals the gold result.

Run:  python -m kobi.evaluate --provider mock
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import decimal
import itertools
import json
import math
import sys
import time

from kobi.assistant import ask
from kobi.config import EVAL_DIR, REPORTS_DIR
from kobi.db import connect, run_query
from kobi.providers import CACHE_DIR, MockProvider, get_provider

QUESTIONS = EVAL_DIR / "questions.jsonl"
MAX_ROWS = 1000


def load_questions() -> list[dict]:
    return [json.loads(x) for x in QUESTIONS.read_text(encoding="utf-8").splitlines() if x.strip()]


def norm(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float, decimal.Decimal)):
        f = float(v)
        if f == 0 or math.isnan(f):
            return 0.0
        return float(f"{f:.5g}")
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    s = str(v).strip()
    try:  # dates rendered as text
        return dt.date.fromisoformat(s).isoformat()
    except ValueError:
        return s


def _rows_multiset(rows, cols) -> collections.Counter:
    return collections.Counter(tuple(norm(r[c]) for c in cols) for r in rows)


def results_match(gold_rows, pred_rows, gold_ncols: int, pred_ncols: int, allow_extra: bool) -> bool:
    if len(gold_rows) != len(pred_rows):
        return False
    if pred_ncols < gold_ncols or (not allow_extra and pred_ncols != gold_ncols):
        return False
    target = _rows_multiset(gold_rows, list(range(gold_ncols)))
    for perm in itertools.islice(itertools.permutations(range(pred_ncols), gold_ncols), 5000):
        if _rows_multiset(pred_rows, perm) == target:
            return True
    return False


def evaluate(provider_kind: str = "mock", record: bool = True, limit: int | None = None) -> dict:
    provider = get_provider(provider_kind)
    con = connect()
    questions = load_questions()[:limit]
    details = []
    recorded = []
    t0 = time.time()
    for q in questions:
        gold = run_query(con, q["sql"], max_rows=MAX_ROWS)
        a = ask(q["question"], provider, con, phrase=False)
        rec = {
            "id": q["id"],
            "type": q["type"],
            "question": q["question"],
            "gold_sql": q["sql"],
            "pred_sql": a.sql,
            "error": a.error,
            "error_kind": a.error_kind,
            "gen_source": getattr(provider, "last_source", None) or provider.name,
        }
        if a.sql and not a.error:
            pred = run_query(con, a.sql, max_rows=MAX_ROWS)
            rec["strict"] = results_match(gold.rows, pred.rows, len(gold.columns), len(pred.columns), False)
            rec["relaxed"] = results_match(gold.rows, pred.rows, len(gold.columns), len(pred.columns), True)
            if not rec["relaxed"]:
                rec["error_kind"] = "wrong_result"
                rec["gold_preview"] = [[norm(v) for v in r] for r in gold.rows[:5]]
                rec["pred_preview"] = [[norm(v) for v in r] for r in pred.rows[:5]]
        else:
            rec["strict"] = rec["relaxed"] = False
        details.append(rec)
        if record and a.sql and not isinstance(provider, MockProvider) and provider.name != "rules":
            recorded.append({"question": q["question"], "raw": a.sql, "provider": provider.name})
    con.close()

    n = len(details)
    by_type = collections.defaultdict(lambda: [0, 0, 0])
    for d in details:
        by_type[d["type"]][0] += 1
        by_type[d["type"]][1] += d["strict"]
        by_type[d["type"]][2] += d["relaxed"]
    failures = collections.Counter(d["error_kind"] for d in details if not d["relaxed"])
    summary = {
        "provider": provider.name,
        "run_at": dt.datetime.now().isoformat(timespec="seconds"),
        "seconds": round(time.time() - t0, 1),
        "n": n,
        "strict": sum(d["strict"] for d in details),
        "relaxed": sum(d["relaxed"] for d in details),
        "by_type": {k: {"n": v[0], "strict": v[1], "relaxed": v[2]} for k, v in sorted(by_type.items())},
        "failure_kinds": dict(failures),
    }
    if recorded:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        safe = provider.name.replace(":", "_").replace("/", "_")
        with open(CACHE_DIR / f"{safe}.jsonl", "w", encoding="utf-8") as f:
            for r in recorded:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return {"summary": summary, "details": details}


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "–"


def write_report(result: dict, tag: str) -> str:
    s, details = result["summary"], result["details"]
    lines = [
        f"# Evaluation report: `{s['provider']}`",
        "",
        f"{s['n']} Turkish questions, scored by execution accuracy (result-set equality). Run {s['run_at']}.",
        "",
        "| metric | correct | accuracy |",
        "|---|---|---|",
        f"| relaxed (extra columns allowed) | {s['relaxed']}/{s['n']} | **{pct(s['relaxed'], s['n'])}** |",
        f"| strict (exact columns) | {s['strict']}/{s['n']} | {pct(s['strict'], s['n'])} |",
        "",
        "## By question type",
        "",
        "| type | n | relaxed | strict |",
        "|---|---|---|---|",
    ]
    for k, v in s["by_type"].items():
        lines.append(f"| {k} | {v['n']} | {pct(v['relaxed'], v['n'])} | {pct(v['strict'], v['n'])} |")
    lines += ["", "## Failure kinds", "", "| kind | count |", "|---|---|"]
    for k, v in sorted(s["failure_kinds"].items(), key=lambda x: -x[1]):
        lines.append(f"| {k} | {v} |")
    lines += ["", "## Failed questions", ""]
    for d in details:
        if d["relaxed"]:
            continue
        lines.append(f"- **#{d['id']} [{d['type']}]** {d['question']}  ")
        lines.append(f"  kind: `{d['error_kind']}`  ")
        if d["pred_sql"]:
            lines.append(f"  predicted: `{d['pred_sql']}`  ")
        if d.get("error"):
            lines.append(f"  error: {d['error']}  ")
        if d.get("pred_preview") is not None:
            lines.append(f"  got `{d['pred_preview'][:3]}` expected `{d['gold_preview'][:3]}`")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    md = "\n".join(lines) + "\n"
    (REPORTS_DIR / f"eval_{tag}.md").write_text(md, encoding="utf-8")
    (REPORTS_DIR / f"eval_{tag}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )
    return md


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="mock", help="auto | anthropic | ollama | mock | rules")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--no-record", action="store_true")
    args = ap.parse_args()
    result = evaluate(args.provider, record=not args.no_record, limit=args.limit)
    s = result["summary"]
    tag = s["provider"].split("(")[0].split(":")[0]
    if s["provider"].startswith("mock(replay"):
        tag = "replay"
    write_report(result, tag)
    print(
        f"{s['provider']}: relaxed {s['relaxed']}/{s['n']} ({pct(s['relaxed'], s['n'])}), "
        f"strict {s['strict']}/{s['n']} ({pct(s['strict'], s['n'])})"
    )
    for k, v in s["by_type"].items():
        print(f"  {k:14s} {v['relaxed']}/{v['n']}")
    print("  failures:", s["failure_kinds"])


if __name__ == "__main__":
    main()

import json

from kobi.evaluate import evaluate, load_questions, results_match
from kobi.providers import MockProvider


def test_questions_file():
    qs = load_questions()
    assert len(qs) == 50
    assert len({q["id"] for q in qs}) == 50


def test_gold_sql_runs(con):
    from kobi.db import run_query

    for q in load_questions():
        res = run_query(con, q["sql"], max_rows=1000)
        assert res.rows, f"gold SQL #{q['id']} returned no rows"


def test_results_match():
    gold = [("a", 1.0), ("b", 2.0)]
    assert results_match(gold, [(2.0, "b"), (1.0, "a")], 2, 2, False)  # order + column order ignored
    assert results_match([(1234567.8912,)], [(1234567.89,)], 1, 1, False)  # 5 significant digits
    assert not results_match(gold, [("a", 1.0)], 2, 2, True)
    names = [("a",), ("b",)]
    assert results_match(names, [("a", 10.0), ("b", 5.0)], 1, 2, True)  # extra column: relaxed only
    assert not results_match(names, [("a", 10.0), ("b", 5.0)], 1, 2, False)


def test_mock_eval_end_to_end():
    out = evaluate("mock", record=False, limit=12)
    s = out["summary"]
    assert s["n"] == 12 and s["provider"].startswith("mock")
    assert s["relaxed"] >= 6  # rule baseline handles the simple aggregates


def test_mock_replays_recorded_generations(tmp_path):
    cache = tmp_path / "rec.jsonl"
    cache.write_text(
        json.dumps(
            {"question": "Kaç kayıtlı müşterimiz var?", "raw": "SELECT COUNT(*) FROM customers", "provider": "x:y"}
        )
        + "\n",
        encoding="utf-8",
    )
    p = MockProvider(cache)
    assert p.name == "mock(replay:x:y)"
    assert p.generate_sql("  kaç kayıtlı MÜŞTERİMİZ var? ") == "SELECT COUNT(*) FROM customers"
    assert p.last_source == "replay"
    p.generate_sql("Toplam açık alacağımız ne kadar?")
    assert p.last_source == "rules"

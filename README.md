# kobi-veri-asistani

Ask a small business's data a question in Turkish and get an answer whose numbers come from a real SQL query. The same
data also drives demand forecasts and stock-out alerts.

The business is a fictional agricultural-input dealer (fertilizer, seed, crop protection, irrigation, feed) in central
Anatolia. All of its data is synthetic.

**Demo:** the static page in `site/` (GitHub Pages) shows the Q&A results, forecasts, stock alerts, the eval report and
the read-only guard. It never calls a model: everything is computed at build time. `streamlit run app.py` runs a local
app for live questions.

## Problem

The owner of a small dealer keeps sales, credit (*veresiye*) and stock in a database they cannot query. Their questions
are simple and urgent. *"Geçen ay ne kadar sattık?"* (How much did we sell last month?) *"En çok kim borçlu?"* (Who
owes us the most?) *"Hangi gübre bitmek üzere?"* (Which fertilizer is about to run out?) An LLM can write the SQL. The
hard parts are not letting it write to or read beyond the database, not letting it invent numbers, and knowing how often
it is right.

## How it works

```mermaid
flowchart LR
  Q["Turkish question"] --> P["Schema + business definitions prompt"]
  P --> G{"SQL generator"}
  G -->|ANTHROPIC_API_KEY| C["Claude"]
  G -->|local| O["Ollama"]
  G -->|offline / CI| M["Mock: replay recorded SQL,<br/>else rule-based baseline"]
  C & O & M --> V["Guard: single SELECT (DuckDB parser),<br/>read-only DB, no file access, row cap, timeout"]
  V --> X[("DuckDB")]
  X --> A["Answer: numbers from the result;<br/>model wording kept only if every number checks out"]
  X --> F["Weekly demand forecast<br/>+ reorder alerts"]
```

- **Data** (`kobi/datagen.py`): seeded and reproducible. It has 40 products, 320 customers with generated Turkish names
  across 18 villages, about 16k sale lines (Jan 2024 to Nov 2026), purchase lots with costs and expiry dates, and credit
  repayments. Demand follows the crop calendar: wheat sowing in Oct–Nov, top dressing in Feb–Apr, spraying in May–Jul.
  Prices rise with monthly inflation, most credit is paid back after harvest, and the dealer's own reordering is
  imperfect, so some items run out.
- **Text-to-SQL** (`kobi/providers.py`, `kobi/assistant.py`): one prompt carries the schema plus business definitions
  (revenue, weighted average cost, gross margin, "this year" = 2026), because relative dates and cost definitions are
  where generation goes wrong. The default Claude model is `claude-opus-5-5`, overridable with `KOBI_CLAUDE_MODEL`.
- **Guard** (`kobi/db.py`): four layers. DuckDB's own parser must see exactly one `SELECT`. The connection is read-only.
  `enable_external_access=false` is set and the configuration locked, so a `SELECT` cannot call
  `read_csv('C:/...')`. Results are capped at 200 rows and queries time out.
- **Grounded answers** (`kobi/answer.py`): a deterministic Turkish template always works. When a model writes the
  sentence, every number in it must match the result (rounding, "milyon" and percent forms allowed). Otherwise the
  template answer is used.
- **Forecast** (`kobi/forecast.py`): weekly units per product. The model is last year's demand around the target week,
  smoothed over ±2 weeks and scaled by the product's 26-week year-over-year growth. Reorder alerts compare stock with
  the forecast over the lead time, plus a safety stock sized from each product's backtest error.

## Results

**Text-to-SQL, execution accuracy on 50 Turkish questions** (`eval/questions.jsonl`, hand-written gold SQL). A
prediction counts when its result set equals the gold result. Row order and column order are ignored, and numbers are
compared at 5 significant digits. The *relaxed* score also lets the prediction add extra columns, such as revenue next
to a product name.

| generator | relaxed | strict |
|---|---|---|
| rule-based baseline (offline mock; this repo's CI) | **66%** (33/50) | 48% (24/50) |
| Claude (`claude-opus-5-5`) | not run yet: needs a key, see below | |

The baseline gets all 6 ranking questions and both customer lookups right. It fails on anything outside its patterns: margins, expiry
windows, growth rates, anti-joins ("customers with debt but no payment this year") and "how many customers" without a
sales context. Per-type and per-question failures are in [`reports/eval_mock.md`](reports/eval_mock.md). One caveat:
the same person wrote the questions and the rules, so 66% is an optimistic floor, not an independent benchmark.

**Demand forecast backtest**: 40 products, 1–8 weeks ahead, 23 rolling origins (Nov 2025 to Sep 2026), WAPE (lower is
better):

| model | WAPE | bias |
|---|---|---|
| seasonal ratio (used) | **46.1%** | −1.2% |
| same week last year | 51.1% | −7.2% |
| last-4-weeks average | 87.0% | −11.1% |

The seasonal ratio is the best of the three on 27 of 40 products. Details and the current alert list are in
[`reports/forecast_backtest.md`](reports/forecast_backtest.md).

## Limitations

- The data is synthetic. Patterns are plausible but were designed in, so the forecast backtest checks the method, not a
  real market.
- Sales are censored by stock-outs (sold ≠ demanded). Weeks with zero stock pull every model down.
- Lead time is assumed (2 weeks), because the data has no order dates.
- 50 questions is a small eval. One schema and one prompt are tested; there is no paraphrase robustness set yet.
- The answer grounding check verifies numbers, not claims: a correct number attached to the wrong product would pass.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m kobi.pipeline                             # data -> eval (mock) -> forecast -> site/
python -m pytest -q
streamlit run app.py                                # live questions
python -m kobi.assistant "Bu yıl en çok borcu olan 5 müşteri kim?"
```

**Using Claude.** Set `ANTHROPIC_API_KEY`, then:

```bash
python -m kobi.evaluate --provider anthropic        # writes reports/eval_anthropic.md
```

The run also records the generated SQL to `eval/cache/`. If you commit that file, the mock provider replays it, so CI
and the Pages build show Claude's answers without a key. **Using Ollama.** Start Ollama with a code model
(default `qwen2.5-coder:7b`, override with `OLLAMA_MODEL`) and use `--provider ollama`. With `--provider auto`, Claude
is used if a key is set, else Ollama if it is running, else the mock.

Keys are read from the environment only and never written to the repo.

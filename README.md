<div align="center">

# KOBİ Veri Asistanı

**Ask a small business's database questions in Turkish. Get answers backed by real SQL.**
Text-to-SQL with a read-only guard, a 50-question execution-accuracy eval, and per-product demand forecasting.

[![CI](https://github.com/kavunHasan/kobi-veri-asistani/actions/workflows/ci.yml/badge.svg)](https://github.com/kavunHasan/kobi-veri-asistani/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-read--only-FFF000?logo=duckdb&logoColor=black)
![LLM](https://img.shields.io/badge/LLM-Claude%20%7C%20Ollama%20%7C%20offline-6a4ce2)

[**Live demo**](https://kavunhasan.github.io/kobi-veri-asistani/) · [Eval report](reports/eval_mock.md) · [Forecast report](reports/forecast_backtest.md)

<img src="docs/qa.png" alt="Turkish question, generated SQL, result table and answer" width="860">

</div>

## Why

A small agricultural-input dealer has years of sales, credit and stock data, and questions like
*"Geçen ay ne kadar sattık?"* or *"Hangi gübre bitmek üzere?"*. An LLM can write the SQL. This project covers
the rest: keeping the query read-only, making sure the answer never contains a number the database didn't return,
and **measuring how often the SQL is actually right**.

## Features

- **Turkish question → SQL → answer.** A schema prompt carries business definitions (revenue, weighted cost, gross margin, "this year").
- **Pluggable models.** Claude via `ANTHROPIC_API_KEY`, a local model via Ollama, or a fully offline mock for CI.
- **Read-only by construction.** DuckDB's parser allows a single `SELECT`, on a read-only connection with file access disabled and locked, plus a row cap and a timeout.
- **No invented numbers.** If a model phrases the answer, every number in it is checked against the query result. Otherwise a template answer is used.
- **Execution-accuracy eval.** 50 hand-written questions with gold SQL, scored by result-set equality, with a failure breakdown by question type.
- **Demand forecasting.** Weekly forecasts per product, backtested against two baselines, plus reorder and stock-out alerts.
- **Static demo.** Built by GitHub Actions, served from Pages, with zero model calls at view time.

## Results

<table>
<tr><td valign="top">

**Text-to-SQL** (50 questions)

| generator | accuracy |
|---|---|
| rule-based baseline | **66%** |
| ↳ strict (exact columns) | 48% |

</td><td valign="top">

**Forecast backtest** (40 products, 1–8 weeks)

| model | WAPE ↓ |
|---|---|
| seasonal ratio | **46.1%** |
| same week last year | 51.1% |
| 4-week average | 87.0% |

</td></tr>
</table>

The baseline is the floor an LLM has to beat. Run `python -m kobi.evaluate --provider anthropic` to score Claude on the same set.

<p align="center">
  <img src="docs/forecast.png" alt="Weekly demand history and 12-week forecast with 80% band" width="49%">
  <img src="docs/alerts.png" alt="Stock-out and reorder alerts" width="49%">
</p>

## How it works

```mermaid
flowchart LR
  Q[Turkish question] --> G{SQL generator<br/>Claude · Ollama · mock}
  G --> V[Guard<br/>single SELECT · read-only]
  V --> DB[(DuckDB)]
  DB --> A[Grounded answer]
  DB --> F[Forecast + alerts]
```

The data is a synthetic, seeded dealer: 40 products, 320 customers in 18 villages, about 16k sale lines (2024–2026).
Demand follows the crop calendar, prices follow monthly inflation, and most credit is paid back after harvest.

## Quickstart

```bash
git clone https://github.com/kavunHasan/kobi-veri-asistani && cd kobi-veri-asistani
pip install -r requirements.txt

python -m kobi.pipeline        # generate data → eval → forecast → build site/
streamlit run app.py           # ask your own questions
python -m pytest               # 30 tests
```

No API key is needed. Set `ANTHROPIC_API_KEY` to use Claude, or start Ollama to use a local model.

## Project structure

```
kobi/
  datagen.py     synthetic dealer data → DuckDB
  db.py          read-only guard and query execution
  providers.py   Claude / Ollama / offline mock
  rules.py       rule-based text-to-SQL baseline
  answer.py      Turkish formatting + number grounding check
  evaluate.py    execution-accuracy eval
  forecast.py    backtest, forecast, reorder alerts
  site.py        static demo build
eval/questions.jsonl   50 questions with gold SQL
app.py                 Streamlit app
```

## Limitations

- The data is synthetic, so the seasonality was designed in. The forecast backtest validates the method, not a real market.
- Sales stop when stock runs out, so they understate true demand. Supplier lead time is assumed to be 2 weeks.
- The eval questions and the baseline rules were written by the same person, so the baseline score is optimistic.

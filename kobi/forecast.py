"""Weekly demand forecasting per product, backtest, and reorder alerts.

Models (all forecast h = 1..8 weeks ahead from an origin week):
  * naive_seasonal - the same week last year.
  * moving_average - mean of the last 4 weeks (flat).
  * seasonal_ratio - last year's demand around the target week (smoothed over +/-2 weeks),
                     scaled by the product's recent growth: last 26 weeks vs the same 26
                     weeks a year earlier (shrunk towards 1 and clipped).

Backtest: rolling origins every 2 weeks over the last 52 weeks of data, scored by WAPE
(sum |error| / sum actual) and bias, overall and per product.

Note: sales are what was sold, not what was demanded. Weeks with stock-outs understate
true demand (censoring), which biases every model downward for those products.

Run:  python -m kobi.forecast
"""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from kobi.config import REPORTS_DIR, SNAPSHOT_DATE
from kobi.db import connect

HORIZON = 8
LEAD_TIME_WEEKS = 2  # assumed supplier lead time (not stored in the data)
REVIEW_WEEKS = 4  # how far an order should cover beyond the lead time
SERVICE_Z = 1.28  # ~90% cycle service level
SMOOTH = np.array([1, 2, 3, 2, 1], dtype=float) / 9.0


def weekly_demand(con=None) -> pd.DataFrame:
    """Weeks x products matrix of units sold (complete weeks only, Monday start)."""
    own = con is None
    con = con or connect()
    df = con.execute(
        """
        SELECT date_trunc('week', sale_date) AS week, product_id, SUM(quantity) AS qty
        FROM sales WHERE sale_date < date_trunc('week', ?::DATE)
        GROUP BY ALL
        """,
        [SNAPSHOT_DATE],
    ).df()
    products = con.execute("SELECT product_id, product_name, category, unit FROM products ORDER BY 1").df()
    if own:
        con.close()
    m = df.pivot(index="week", columns="product_id", values="qty")
    full = pd.date_range(m.index.min(), m.index.max(), freq="7D")
    m = m.reindex(index=full, columns=products["product_id"]).fillna(0.0)
    m.attrs["products"] = products
    return m


# ------------------------------------------------------------------ models
def naive_seasonal(y: np.ndarray, t0: int, h: int) -> np.ndarray:
    idx = np.arange(t0 + 1, t0 + h + 1) - 52
    return np.where(idx >= 0, y[np.clip(idx, 0, None)], y[t0])


def moving_average(y: np.ndarray, t0: int, h: int, k: int = 4) -> np.ndarray:
    return np.full(h, y[max(0, t0 - k + 1) : t0 + 1].mean())


def _smoothed_last_year(y: np.ndarray, w: int) -> float:
    lo = w - 52 - 2
    if lo < 0:
        return float(y[max(0, w - 52)]) if w >= 52 else float("nan")
    return float(np.dot(y[lo : lo + 5], SMOOTH))


def growth_ratio(y: np.ndarray, t0: int, window: int = 26) -> float:
    if t0 - 52 - window + 1 < 0:
        return 1.0
    recent = y[t0 - window + 1 : t0 + 1].sum()
    before = y[t0 - 52 - window + 1 : t0 - 52 + 1].sum()
    prior = max(1.0, 0.25 * y[: t0 + 1].mean() * window)  # shrink low-volume ratios towards 1
    return float(np.clip((recent + prior) / (before + prior), 0.6, 1.8))


def seasonal_ratio(y: np.ndarray, t0: int, h: int) -> np.ndarray:
    g = growth_ratio(y, t0)
    out = []
    for w in range(t0 + 1, t0 + h + 1):
        base = _smoothed_last_year(y, w)
        if np.isnan(base):
            base = y[max(0, t0 - 3) : t0 + 1].mean()
        out.append(g * base)
    return np.array(out)


MODELS = {"naive_seasonal": naive_seasonal, "moving_average": moving_average, "seasonal_ratio": seasonal_ratio}


# ---------------------------------------------------------------- backtest
def backtest(m: pd.DataFrame, weeks_back: int = 52, step: int = 2) -> dict:
    n = len(m)
    origins = list(range(n - weeks_back - 1, n - HORIZON, step))
    rows = []
    for pid in m.columns:
        y = m[pid].to_numpy()
        for t0 in origins:
            actual = y[t0 + 1 : t0 + HORIZON + 1]
            for name, fn in MODELS.items():
                f = fn(y, t0, HORIZON)
                for h in range(HORIZON):
                    rows.append((pid, t0, h + 1, name, actual[h], f[h]))
    bt = pd.DataFrame(rows, columns=["product_id", "origin", "h", "model", "actual", "forecast"])
    bt["abs_err"] = (bt["forecast"] - bt["actual"]).abs()
    bt["err"] = bt["forecast"] - bt["actual"]

    def wape(g):
        return g["abs_err"].sum() / max(g["actual"].sum(), 1e-9)

    overall = {
        name: {
            "wape": round(float(wape(g)), 4),
            "bias": round(float(g["err"].sum() / g["actual"].sum()), 4),
        }
        for name, g in bt.groupby("model")
    }
    by_h = {name: [round(float(wape(gg)), 4) for _, gg in g.groupby("h")] for name, g in bt.groupby("model")}
    per_product = bt.groupby(["product_id", "model"]).apply(wape, include_groups=False).unstack("model").round(4)
    return {
        "origins": len(origins),
        "first_origin": str(m.index[origins[0]].date()),
        "last_origin": str(m.index[origins[-1]].date()),
        "overall": overall,
        "by_horizon": by_h,
        "per_product": per_product,
        "frame": bt,
    }


# ------------------------------------------------------------------ alerts
def forecast_now(m: pd.DataFrame, bt: dict, horizon: int = 12) -> dict[int, dict]:
    """Forecast from the last complete week. Uncertainty is relative: the product's
    backtest WAPE (a mean absolute error) times 1.25 approximates a standard deviation
    as a share of the forecast, so quiet off-season weeks get narrow bands."""
    t0 = len(m) - 1
    out = {}
    for pid in m.columns:
        y = m[pid].to_numpy()
        f = np.maximum(seasonal_ratio(y, t0, horizon), 0)
        wape = float(bt["per_product"].at[pid, "seasonal_ratio"])
        rel_sigma = 1.25 * min(wape, 2.0)
        out[pid] = {"forecast": f, "sigma": f * rel_sigma, "rel_sigma": rel_sigma}
    return out


def reorder_alerts(m: pd.DataFrame, fc: dict[int, dict], con=None) -> pd.DataFrame:
    own = con is None
    con = con or connect()
    stock = con.execute("SELECT product_id, quantity FROM stock_on_hand").df().set_index("product_id")["quantity"]
    if own:
        con.close()
    products = m.attrs["products"].set_index("product_id")
    rows = []
    for pid, d in fc.items():
        f = d["forecast"]
        lead = f[:LEAD_TIME_WEEKS].sum()
        cover = f[: LEAD_TIME_WEEKS + REVIEW_WEEKS].sum()
        safety = SERVICE_Z * d["rel_sigma"] * (lead / LEAD_TIME_WEEKS) * np.sqrt(LEAD_TIME_WEEKS)
        rop = lead + safety
        s = float(stock.get(pid, 0.0))
        cum = np.cumsum(f)
        weeks_left = int(np.searchsorted(cum, s, side="right")) if s > 0 else 0
        weekly = f[: LEAD_TIME_WEEKS + REVIEW_WEEKS].mean()
        if s <= 0 and cover > 0.5:
            level = "stok bitti"
        elif s < lead:
            level = "kritik"
        elif s < rop:
            level = "sipariş ver"
        else:
            level = "yeterli"
        order = max(0.0, cover + safety - s) if level != "yeterli" else 0.0
        rows.append(
            {
                "product_id": int(pid),
                "product_name": products.at[pid, "product_name"],
                "category": products.at[pid, "category"],
                "unit": products.at[pid, "unit"],
                "stock": s,
                "forecast_lead_time": round(float(lead), 1),
                "forecast_6w": round(float(cover), 1),
                "safety_stock": round(float(safety), 1),
                "reorder_point": round(float(rop), 1),
                "weeks_of_cover": None if weekly < 0.05 else round(s / weekly, 1),
                "stockout_week": weeks_left + 1 if s < cum[-1] else None,
                "suggested_order": float(np.ceil(order)),
                "level": level,
            }
        )
    order = {"stok bitti": 0, "kritik": 1, "sipariş ver": 2, "yeterli": 3}
    df = pd.DataFrame(rows)
    return df.sort_values(["level", "forecast_6w"], key=lambda c: c.map(order) if c.name == "level" else -c)


def run() -> dict:
    con = connect()
    m = weekly_demand(con)
    bt = backtest(m)
    fc = forecast_now(m, bt)
    alerts = reorder_alerts(m, fc, con)
    con.close()

    products = m.attrs["products"].set_index("product_id")
    future = pd.date_range(m.index[-1] + pd.Timedelta(days=7), periods=12, freq="7D")
    series = []
    for pid in m.columns:
        hist = m[pid].iloc[-104:]
        series.append(
            {
                "product_id": int(pid),
                "product_name": products.at[pid, "product_name"],
                "category": products.at[pid, "category"],
                "unit": products.at[pid, "unit"],
                "history": {"weeks": [str(d.date()) for d in hist.index], "qty": [float(v) for v in hist]},
                "forecast": {
                    "weeks": [str(d.date()) for d in future],
                    "qty": [round(float(v), 1) for v in fc[pid]["forecast"]],
                    "lo": [
                        round(max(0.0, float(v - 1.28 * sd)), 1) for v, sd in zip(fc[pid]["forecast"], fc[pid]["sigma"])
                    ],
                    "hi": [round(float(v + 1.28 * sd), 1) for v, sd in zip(fc[pid]["forecast"], fc[pid]["sigma"])],
                },
                "backtest_wape": {k: float(v) for k, v in bt["per_product"].loc[pid].items()},
            }
        )
    summary = {k: v for k, v in bt.items() if k not in ("frame", "per_product")}
    pp = bt["per_product"]
    summary["products_where_model_wins"] = int(
        ((pp["seasonal_ratio"] < pp["naive_seasonal"]) & (pp["seasonal_ratio"] < pp["moving_average"])).sum()
    )
    summary["n_products"] = int(len(pp))
    summary["lead_time_weeks"] = LEAD_TIME_WEEKS
    summary["review_weeks"] = REVIEW_WEEKS
    out = {"summary": summary, "series": series, "alerts": alerts.to_dict(orient="records")}
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "forecast.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (REPORTS_DIR / "forecast_backtest.md").write_text(_report_md(summary, alerts), encoding="utf-8")
    return out


def _report_md(s: dict, alerts: pd.DataFrame) -> str:
    lines = [
        "# Demand forecast backtest",
        "",
        f"Weekly units per product, {s['n_products']} products, horizon 1-{HORIZON} weeks, "
        f"{s['origins']} rolling origins ({s['first_origin']} to {s['last_origin']}).",
        "",
        "| model | WAPE | bias |",
        "|---|---|---|",
    ]
    for k, v in sorted(s["overall"].items(), key=lambda x: x[1]["wape"]):
        lines.append(f"| {k} | {v['wape']:.1%} | {v['bias']:+.1%} |")
    lines += [
        "",
        f"`seasonal_ratio` has the lowest WAPE of the three for {s['products_where_model_wins']} of "
        f"{s['n_products']} products.",
        "",
        "WAPE by horizon (weeks ahead):",
        "",
        "| model | " + " | ".join(f"h{i}" for i in range(1, HORIZON + 1)) + " |",
        "|---|" + "---|" * HORIZON,
    ]
    for k, v in s["by_horizon"].items():
        lines.append(f"| {k} | " + " | ".join(f"{x:.0%}" for x in v) + " |")
    lines += ["", f"## Reorder alerts on {SNAPSHOT_DATE} (lead time {LEAD_TIME_WEEKS} weeks assumed)", ""]
    lines += ["| level | product | stock | 6-week forecast | suggested order |", "|---|---|---|---|---|"]
    for r in alerts[alerts["level"] != "yeterli"].itertuples():
        lines.append(
            f"| {r.level} | {r.product_name} | {r.stock:g} {r.unit} | {r.forecast_6w:g} | {r.suggested_order:g} |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out = run()
    s = out["summary"]
    for k, v in sorted(s["overall"].items(), key=lambda x: x[1]["wape"]):
        print(f"{k:16s} WAPE {v['wape']:.1%}  bias {v['bias']:+.1%}")
    print(f"seasonal_ratio best on {s['products_where_model_wins']}/{s['n_products']} products")
    for a in out["alerts"]:
        if a["level"] != "yeterli":
            print(f"  [{a['level']}] {a['product_name']}: stok {a['stock']:g}, 6 hafta {a['forecast_6w']:g}")

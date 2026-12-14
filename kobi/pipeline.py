"""Run everything offline: data -> eval -> forecast -> static site.

    python -m kobi.pipeline [provider]     # provider defaults to "mock"
"""

from __future__ import annotations

import sys

from kobi import datagen, forecast, site
from kobi.evaluate import evaluate, pct, write_report


def main(provider: str = "mock") -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    counts = datagen.build_database()
    print("data:", ", ".join(f"{k}={v:,}" for k, v in counts.items()))
    result = evaluate(provider, record=provider not in ("mock", "rules"))
    s = result["summary"]
    tag = "replay" if s["provider"].startswith("mock(replay") else s["provider"].split("(")[0].split(":")[0]
    write_report(result, tag)
    print(f"eval [{s['provider']}]: relaxed {pct(s['relaxed'], s['n'])}, strict {pct(s['strict'], s['n'])}")
    fc = forecast.run()["summary"]["overall"]
    print("forecast WAPE:", ", ".join(f"{k} {v['wape']:.1%}" for k, v in fc.items()))
    print("site:", site.build(provider) / "index.html")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "mock")

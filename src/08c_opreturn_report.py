"""
Stage 08c: check our OP_RETURN counts against orangesurf's mempool-research OP_RETURN report.

The report (orangesurf, "OP_RETURN Report", mempool research, 16 February 2026; read from the Internet Archive copy
of 9 May 2026 because research.mempool.space/opreturn-report/ does not load) counts OP_RETURN outputs that were
nonstandard under the pre-v30 rules, network-wide, by month. It names three spikes in the two years before it was
written: March 2024 and August 2025 (multiple OP_RETURN outputs per transaction, none oversized) and May 2025
(mostly oversized outputs), and finds no increase after v30.0. It has no per-pool breakdown.

From stage 04's transaction table (blocks 800,000..974,394) this stage counts, per calendar month, the transactions
and OP_RETURN outputs that break the pre-v30 rules (one output > 83 bytes, or more than one OP_RETURN output), and
  1. ranks the months before the report's date by outputs: are the report's three spikes our top three, and is each
     of the cause the report names (multiple vs oversized)?
  2. measures what the report could not yet see: monthly counts in the full months between v30.0 and the report
     (the period it covered) versus the months after the network T50 for R6a (stage 06).

  python3 src/08c_opreturn_report.py      # seconds; reads data/work only
"""

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA_DIR, H1, POOLS_H0, V30_DATE, WORK_DIR, pools_file  # noqa: E402

REPORT_DATE = "2026-02-16"
REPORT_SPIKES = {"2024-03": "multiple", "2025-05": "oversized", "2025-08": "multiple"}


def main() -> int:
    tx = pd.read_parquet(WORK_DIR / f"r6_split_txs_{POOLS_H0}_{H1}.parquet")
    t = pd.read_parquet(pools_file(), columns=["height", "time"])
    tx = tx.merge(t, on="height", how="left")
    assert tx["time"].notna().all()
    tx["month"] = pd.to_datetime(tx["time"], unit="s", utc=True).dt.strftime("%Y-%m")
    tx["oversized"] = tx["max_len"] > 83
    tx["multiple"] = tx["n_opret"] > 1
    g = tx.groupby("month").agg(txs=("tx_key", "size"), outputs=("n_opret", "sum"),
                                oversized_txs=("oversized", "sum"), multiple_txs=("multiple", "sum"),
                                multiple_outputs=("n_opret", lambda s: int(s[s > 1].sum()))).astype(int)
    first_full = pd.Timestamp(t.loc[t["height"] == POOLS_H0, "time"].iloc[0], unit="s").to_period("M") + 1  # scan start
    report_cut = pd.Timestamp(REPORT_DATE).to_period("M")          # the report's month is partial: excluded
    before = g[(g.index >= str(first_full)) & (g.index < str(report_cut))]
    top3 = before.sort_values("outputs", ascending=False).head(3)
    cause = {m: ("multiple" if r["multiple_outputs"] > r["outputs"] / 2 else "oversized") for m, r in top3.iterrows()}
    spikes_match = sorted(top3.index) == sorted(REPORT_SPIKES) and all(cause[m] == c for m, c in REPORT_SPIKES.items())

    res = json.loads((DATA_DIR / "results.json").read_text(encoding="utf-8"))["rules"]
    t50 = pd.Timestamp(res["R6A_OP_RETURN_SINGLE_BIG"]["curve"]["T50"]["date"]).to_period("M")
    v30 = pd.Timestamp(V30_DATE).to_period("M")
    last_full = pd.Timestamp(tx["time"].max(), unit="s").to_period("M") - 1
    post_v30 = g[(g.index > str(v30)) & (g.index < str(report_cut))]
    post_t50 = g[(g.index > str(t50)) & (g.index <= str(last_full))]
    out = {"report": {"author": "orangesurf", "title": "OP_RETURN Report", "date": REPORT_DATE,
                      "url": "https://research.mempool.space/opreturn-report/",
                      "read_from": "http://web.archive.org/web/20260509132817/https://research.mempool.space/opreturn-report/",
                      "spikes": REPORT_SPIKES, "per_pool_breakdown": False},
           "months_compared": [str(first_full), str(report_cut - 1)],
           "top3_before_report": {m: {**{k: int(v) for k, v in r.items()}, "cause": cause[m]} for m, r in top3.iterrows()},
           "spikes_match": bool(spikes_match),
           "largest_single_tx_outputs": {"month": tx.loc[tx["n_opret"].idxmax(), "month"],
                                         "height": int(tx.loc[tx["n_opret"].idxmax(), "height"]),
                                         "outputs": int(tx["n_opret"].max())},
           "after_v30_to_report": {"months": [post_v30.index.min(), post_v30.index.max()],
                                  "median_txs": float(post_v30["txs"].median()), "max_txs": int(post_v30["txs"].max())},
           "after_r6a_t50": {"t50_month": str(t50), "months": [post_t50.index.min(), post_t50.index.max()],
                             "median_txs": float(post_t50["txs"].median()), "max_txs": int(post_t50["txs"].max()),
                             "max_month": post_t50["txs"].idxmax()},
           "by_month": {m: {k: int(v) for k, v in r.items()} for m, r in g.iterrows()}}
    (DATA_DIR / "opreturn_report_check.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: out[k] for k in ("top3_before_report", "spikes_match", "largest_single_tx_outputs",
                                          "after_v30_to_report", "after_r6a_t50")}, indent=1))
    return 0 if spikes_match else 1


if __name__ == "__main__":
    sys.exit(main())

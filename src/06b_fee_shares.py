"""
Stage 06b: how much each rule paid the pools that adopted it.

Reads data/work/fees_blocks.parquet (stage 03b), the per-block pool table (stage 01) and data/results.json (stage 06:
each pool's regime date and the network T50 per rule) and writes data/fee_shares.json.

For each rule, three views of the fees its transactions paid (gross: what the mining pool collected):
  adopters_90d   blocks of curve pools mined on or after their own regime date, in the 90 days from the network T50
                 (the primary number: what a pool that had adopted earned from the rule while the majority moved)
  adopters_post  the same pools' blocks from their regime date to the end of the window
  network_90d    every block in the 90 days from the network T50
Each view gives the rule's share of fee income, its share of total block revenue (fees + subsidy), and satoshis per
block. Empty blocks count, with zero fees. The block subsidy is 3.125 BTC throughout 850,000..974,394.
Also: the pre-v30.0 OP_RETURN fees in the two direct-intake pools (F2Pool, MARA Pool), from 850,000 to v30.0's tag.

  python3 src/06b_fee_shares.py
"""

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA_DIR, H0, H1, V30_DATE, WORK_DIR, pools_file  # noqa: E402

SUBSIDY = 312_500_000                     # sat, heights 840,000..1,049,999
WINDOW_DAYS = 90
FEE_COL = {"R5_SUB_1_SAT_VB": "fee_r5_sub1", "R6A_OP_RETURN_SINGLE_BIG": "fee_r6a", "R6B_OP_RETURN_MULTI": "fee_r6b",
           "R1_TRUC_V3": "fee_r1_truc", "R10_ZERO_FEE_PARENT_1P1C": "fee_r10_pkg", "R4_EPHEMERAL_DUST": "fee_r4_pkg",
           "R3_P2A_SPEND": "fee_r3_l2"}
DIRECT_INTAKE = ["f2pool", "marapool"]


def view(d: pd.DataFrame, col: str) -> dict:
    fees, rule = int(d["fee_total"].sum()), int(d[col].sum())
    n = len(d)
    return {"blocks": n, "rule_fees_sat": rule, "fee_income_sat": fees,
            "share_of_fees": rule / fees if fees else None,
            "share_of_revenue": rule / (fees + SUBSIDY * n) if n else None,
            "sat_per_block": rule / n if n else None,
            "median_block_fees_sat": float(d["fee_total"].median()) if n else None}


def main() -> int:
    assert 840_000 <= H0 and H1 < 1_050_000
    fees = pd.read_parquet(WORK_DIR / "fees_blocks.parquet")
    pools = pd.read_parquet(pools_file(), columns=["height", "time", "pool_slug"])
    b = pools[pools["height"].between(H0, H1)].merge(fees, on="height", how="left")
    cols = list(FEE_COL.values()) + ["fee_total"]
    b[cols] = b[cols].fillna(0).astype("int64")
    assert len(b) == H1 - H0 + 1
    b["day"] = pd.to_datetime(b["time"], unit="s", utc=True).dt.tz_localize(None).dt.normalize()
    res = json.loads((DATA_DIR / "results.json").read_text(encoding="utf-8"))["rules"]

    out = {"window": [H0, H1], "subsidy_sat": SUBSIDY, "window_days": WINDOW_DAYS,
           "empty_blocks": int((b["fee_total"] == 0).sum()), "rules": {}}
    for rid, col in FEE_COL.items():
        r = res[rid]
        t50 = pd.Timestamp(r["curve"]["T50"]["date"])
        end = t50 + pd.Timedelta(days=WINDOW_DAYS)
        reg = {p["pool"]: pd.Timestamp(p["regime"]) for p in r["pools"] if p.get("regime")}
        since = b["pool_slug"].map(reg)
        adopted = b[since.notna() & (b["day"] >= since)]
        in90 = (b["day"] >= t50) & (b["day"] < end)
        out["rules"][rid] = {
            "column": col, "t50": str(t50.date()), "window_end": str((end - pd.Timedelta(days=1)).date()),
            "adopting_pools": len(reg),
            "adopters_90d": view(adopted[(adopted["day"] >= t50) & (adopted["day"] < end)], col),
            "adopters_post": view(adopted, col),
            "network_90d": view(b[in90], col)}

    pre = b[b["pool_slug"].isin(DIRECT_INTAKE) & (b["day"] < pd.Timestamp(V30_DATE))]
    pre = pre.assign(fee_r6=pre["fee_r6a"] + pre["fee_r6b"])
    rest = b[~b["pool_slug"].isin(DIRECT_INTAKE) & (b["day"] < pd.Timestamp(V30_DATE))]
    rest = rest.assign(fee_r6=rest["fee_r6a"] + rest["fee_r6b"])
    out["pre_v30_opreturn"] = {"pools": DIRECT_INTAKE, "until": V30_DATE,
                               "direct_intake": view(pre, "fee_r6"), "other_pools": view(rest, "fee_r6")}

    a90 = {k: v["adopters_90d"]["share_of_fees"] for k, v in out["rules"].items()}
    others = {k: v for k, v in a90.items() if k != "R5_SUB_1_SAT_VB"}
    top_other = max(others, key=others.get)
    out["summary"] = {"sub1_share_of_fees": a90["R5_SUB_1_SAT_VB"], "max_other_rule": top_other,
                      "max_other_share_of_fees": others[top_other],
                      "sub1_over_max_other": a90["R5_SUB_1_SAT_VB"] / others[top_other],
                      "code_rules_max_share_of_fees": max(a90[k] for k in ("R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C",
                                                                         "R4_EPHEMERAL_DUST", "R3_P2A_SPEND"))}
    (DATA_DIR / "fee_shares.json").write_text(json.dumps(out, indent=1) + "\n")
    for k, v in out["rules"].items():
        a = v["adopters_90d"]
        print(f"{k:28s} T50 {v['t50']}  adopters 90d: {100 * a['share_of_fees']:.3f}% of fees, "
              f"{100 * a['share_of_revenue']:.4f}% of revenue, {a['sat_per_block']:,.0f} sat/block ({a['blocks']:,} blocks)")
    p = out["pre_v30_opreturn"]
    print(f"pre-v30 OP_RETURN: direct-intake {100 * p['direct_intake']['share_of_fees']:.3f}% of fees "
          f"({p['direct_intake']['blocks']:,} blocks), others {100 * p['other_pools']['share_of_fees']:.4f}%")
    print(json.dumps(out["summary"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

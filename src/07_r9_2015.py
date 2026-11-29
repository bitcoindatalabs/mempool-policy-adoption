"""
Stage 07: the 2015 out-of-sample test (R9, OP_RETURN data 41-80 bytes standard by default in v0.11.0).

Core facts (data/policy_registry.json, R9): v0.9.x fixed 40-byte push limit with no option
(v0.9.5:src/script.cpp:1379); v0.10.0 (tag 2015-02-13) added -datacarriersize (v0.10.0:src/init.cpp:747, default 40,
v0.10.0:src/script/standard.h:28); v0.11.0 (tag 2015-07-10) raised the default to 80 (v0.11.0:src/script/standard.h:28).
So 41-80 B was code before 2015-02-13, a setting from then, the default from 2015-07-10.

Blocks 300,000-420,000 (May 2014 - July 2016). Pools: data/work/blocks_pools_300000_420000.parquet (src/01_pool_attribution.py
300000 420000). Per non-coinbase tx: OP_RETURN outputs that are one push of L data bytes; classes le40 (L <= 40),
r9 (41 <= L <= 80). Then the frozen estimator (rare class, src/mpa/estimator.py).
  python3 src/07_r9_2015.py
Output: data/work/r9_blocks_300000_420000.parquet, data/r9_2015.json
"""
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (DATA_DIR, FROZEN, GRID_M, GRID_S, GRID_W, MIN_BLOCKS_UNIT, PARTS_DIR as PARTS, R9_H0 as H0,  # noqa: E402
                    R9_H1 as H1, WORK_DIR, pools_file)
from mpa.estimator import Ctx, curve_series  # noqa: E402

POOLS = pools_file(H0, H1)
DATES = {"v0.10.0_setting": "2015-02-13", "merge": "2015-02-03", "v0.11.0_default": "2015-07-10"}


def push_len(sc: bytes):
    """Data length if the script is OP_RETURN followed by exactly one push, else None."""
    if len(sc) < 2 or sc[0] != 0x6a:
        return None
    op = sc[1]
    if op <= 0x4b:
        return op if len(sc) == 2 + op else None
    if op == 0x4c and len(sc) >= 3:
        return sc[2] if len(sc) == 3 + sc[2] else None
    return None


def main():
    con = duckdb.connect()
    con.execute("SET threads=8")
    files = [str(sorted(PARTS.glob(f"outputs_{c * 1000}_*.parquet"))[0]) for c in range(H0 // 1000, H1 // 1000 + 1)]
    o = con.execute(f"""SELECT tx_key, height, script FROM read_parquet({files})
                        WHERE script_type = 'op_return' AND (tx_key & 32767) <> 0
                          AND height BETWEEN {H0} AND {H1}""").df()
    o["L"] = o["script"].map(lambda b: push_len(bytes(b)))
    o["le40"] = o["L"].le(40)
    o["r9"] = o["L"].between(41, 80)
    tx = o.groupby("tx_key").agg(height=("height", "first"), le40=("le40", "any"), r9=("r9", "any"))
    blk = tx.groupby("height")[["le40", "r9"]].sum().astype(int).reset_index()
    pools = pd.read_parquet(POOLS)
    B = pools.merge(blk, on="height", how="left").fillna({"le40": 0, "r9": 0})
    B["t"] = pd.to_datetime(B["time"], unit="s", utc=True)
    B.to_parquet(WORK_DIR / f"r9_blocks_{H0}_{H1}.parquet", index=False)
    ts = {k: pd.Timestamp(v, tz="UTC").timestamp() for k, v in DATES.items()}
    B["period"] = np.where(B["time"] < ts["v0.10.0_setting"], "1_code_pre_v0.10",
                           np.where(B["time"] < ts["v0.11.0_default"], "2_setting_v0.10", "3_default_v0.11"))
    res = {"span": [H0, H1], "op_return_outputs": len(o), "single_push_outputs": int(o["L"].notna().sum()),
           "attribution_resolved_share": round(float((B["pool_slug"] != "unknown").mean()), 4),
           "core_dates": DATES}
    per = B.groupby("period").agg(blocks=("height", "size"), r9_txs=("r9", "sum"),
                                  r9_blocks=("r9", lambda s: int((s > 0).sum())), le40_txs=("le40", "sum"),
                                  resolved=("pool_slug", lambda s: round(float((s != "unknown").mean()), 4)))
    res["by_period"] = per.reset_index().to_dict(orient="records")
    bp = B.groupby(["pool_slug", "period"]).agg(blocks=("height", "size"), r9_blocks=("r9", lambda s: int((s > 0).sum())),
                                                r9_txs=("r9", "sum")).reset_index()
    bp = bp[bp.groupby("pool_slug")["blocks"].transform("sum") >= MIN_BLOCKS_UNIT]
    res["by_pool_period"] = bp.to_dict(orient="records")
    mon = B.assign(mo=B["t"].dt.strftime("%Y-%m")).groupby("mo").agg(share=("r9", lambda s: round(float((s > 0).mean()), 4)),
                                                                     txs=("r9", "sum"))
    res["network_by_month"] = mon.reset_index().to_dict(orient="records")
    # feasibility (method.md section 6): >= 90% attribution and >= 3 pools with >= 3 carrying blocks
    pools_3 = B[B["r9"] > 0].groupby("pool_slug").size()
    pools_3 = pools_3[(pools_3 >= 3) & (pools_3.index != "unknown")]
    res["feasible"] = bool(res["attribution_resolved_share"] >= 0.9 and len(pools_3) >= 3)
    res["pools_with_3_carrying_blocks"] = int(len(pools_3))
    if res["feasible"]:
        ctx = Ctx(B)
        fz = FROZEN["rare"]
        core = {"primary": DATES["v0.11.0_default"], "merge": DATES["merge"], "setting": DATES["v0.10.0_setting"]}
        cnt = B["r9"].to_numpy()
        H = ctx.regime(cnt, fz["m"], fz["W"], fz["s"], fz["K"], fz["ref"])
        cens = set(ctx.censored)
        cv = ctx.curve(H)
        res["unknown_blocks"] = int((B["pool_slug"] == "unknown").sum())
        res["small_pool_blocks"] = int((~B["pool_slug"].isin(ctx.big) & (B["pool_slug"] != "unknown")).sum())
        res["frozen"] = {"params": fz, "curve": ctx.tlevels(cv, core), "curve_bound": ctx.bound(cv, core),
                         "curve_series": curve_series(ctx, H, cv),
                         "pools": sorted([{"pool": u, "blocks": int(len(ctx.uidx[u])),
                                           "carrying_blocks": int((cnt[ctx.uidx[u]] > 0).sum()),
                                           "regime": ctx.dates[i] if i is not None else None,
                                           "d_v0.11.0": ctx.days(i, core["primary"]) if i is not None else None,
                                           "regime_from_first_block": u in cens} for u, i in H.items()],
                                         key=lambda x: (x["regime"] is None, x["regime"] or ""))}
        grid = []
        for W in GRID_W:
            for sv in GRID_S:
                for m in GRID_M["rare"]:
                    for ref in ("relative", "absolute"):
                        tl = ctx.tlevels(ctx.curve(ctx.regime(cnt, m, W, sv, 3, ref)), core)
                        grid.append({"W": W, "s": sv, "m": m, "ref": ref, "T50": tl["T50"], "T80": tl["T80"],
                                     "share_end": tl["share_end"]})
        res["grid"] = grid
        sg = [None if c["T50"] is None else int(np.sign(c["T50"]["d_primary"])) for c in grid]
        res["grid_sign_T50_vs_v0.11.0"] = {str(k): sg.count(k) for k in (-1, 0, 1, None)}
    (DATA_DIR / "r9_2015.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("op_return_outputs", "attribution_resolved_share", "feasible",
                                          "pools_with_3_carrying_blocks", "by_period")}, default=str))
    if res["feasible"]:
        print(res["frozen"]["curve"], res["grid_sign_T50_vs_v0.11.0"])


if __name__ == "__main__":
    main()

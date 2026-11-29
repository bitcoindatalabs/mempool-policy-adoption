"""
Stage 06: adoption dates, curves and the sensitivity grid under the frozen estimator,
and the setting-vs-code test.

  python3 src/06_adoption.py      # a few seconds; needs stages 01-05

Inputs: data/work/scan (stage 03), data/work/r6_split_blocks (04), data/work/p2a_l2_blocks (05), pools (01) and
data/policy_registry.json (02). For each rule: every pool's regime date (frozen relative rule), its "first evidence"
date (>= 3 blocks and >= 5 txs) and first sighting, the opportunity (Poisson) test before each, the adopted block
share curve with T50/T80 against three Core dates (first release incl. backports, merge, major release), the adopted
share on v30.0's tag date, the network's monthly carrying share, and the 54-cell sensitivity grid with a robustness
flag. R3 is the filtered series; R3_P2A_SPEND_UNFILTERED is the unfiltered series.
Outputs: data/results.json, data/sensitivity.json.
"""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (ANTPOOL_FRIENDS, DATA_DIR, FROZEN, GRID_M, GRID_S, GRID_W, H0, H1, POOLS_H0, REF_PAD,  # noqa: E402
                    REGISTRY_ID, RULES, RUNES_BURST_H0, SCAN_DIR as SCAN, SUST_BLOCKS, SUST_TXS, TAPROOT_ACTIVATION,
                    TAPROOT_H0, TAPROOT_H1, V30_DATE, WORK_DIR, pools_file)
from mpa.estimator import Ctx, curve_series, opportunity, rule_class  # noqa: E402

POOLS = pools_file()
R6SPLIT = WORK_DIR / f"r6_split_blocks_{POOLS_H0}_{H1}.parquet"
P2A_L2 = WORK_DIR / "p2a_l2_blocks.parquet"
REGISTRY = DATA_DIR / "policy_registry.json"
PROVISIONAL = {"R3_P2A_SPEND_UNFILTERED": "unfiltered: from July 2026 set by the Alkanes runestone chains; "
                                          "unfiltered reference series"}


def load_blocks() -> pd.DataFrame:
    con = duckdb.connect()
    b = con.execute(f"SELECT * FROM '{SCAN}/blocks_*.parquet' WHERE height <= {H1} ORDER BY height").df()
    p = con.execute(f"SELECT height, sum(r3_p2a_spends) r3_p2a_spends, sum(r3_p2a_spend_txs) r3_p2a_spend_txs "
                    f"FROM '{SCAN}/p2a_spends_*.parquet' WHERE height <= {H1} GROUP BY 1").df()
    r6 = pd.read_parquet(R6SPLIT)
    l2 = pd.read_parquet(P2A_L2)
    pools = pd.read_parquet(POOLS)
    full = pools[(pools["height"] >= H0) & (pools["height"] <= H1)].merge(b, on="height", how="left") \
        .merge(p, on="height", how="left").merge(r6, on="height", how="left").merge(l2, on="height", how="left")
    for col in full.columns:
        if col.startswith(("r", "n_tx", "zero")) and full[col].dtype != object:
            full[col] = full[col].fillna(0)
    assert len(full) == H1 - H0 + 1
    full["t"] = pd.to_datetime(full["time"], unit="s", utc=True)
    return full


def core_dates(r: dict) -> dict:
    cd = r["core_dates"]
    return {"primary": cd["primary_first_release_incl_backports"]["date"], "merge": cd["merge"]["date"],
            "major": cd["major_release"]["date"]}


def cmd_analyze():
    B = load_blocks()
    ctx = Ctx(B)
    reg = {r["id"]: r for r in json.loads(REGISTRY.read_text())["rules"]}
    assert json.loads(REGISTRY.read_text())["all_verified"]
    i_v30 = int(np.searchsorted(ctx.ts, pd.Timestamp(V30_DATE, tz="UTC").timestamp()) - 1)      # last block before v30.0's tag date
    units = B["pool_slug"]
    res = {"window": [H0, H1], "blocks": ctx.N, "first_time": str(B["t"].iloc[0]), "last_time": str(B["t"].iloc[-1]),
           "unknown_blocks": int((units == "unknown").sum()),
           "small_pool_blocks": int((~units.isin(ctx.big) & (units != "unknown")).sum()),
           "data": f"chain lake through block {H1:,}; pools: stage 01 (data/work/blocks_pools_{POOLS_H0}_{H1}.parquet)",
           "frozen": FROZEN, "ref_pad_blocks": REF_PAD, "pools_in_curves": ctx.big, "rules": {}}
    # consistency: the split's r6_sprint must equal the sprint scan's r6_opret on every block
    res["check_r6_split_vs_sprint_scan"] = {"blocks_differing": int((B["r6_sprint"] != B["r6_opret"]).sum()),
                                            "txs_split": int(B["r6_sprint"].sum()), "txs_sprint": int(B["r6_opret"].sum())}
    sens = {"grid": {"W": GRID_W, "s": GRID_S, "m": GRID_M, "ref": ["relative", "absolute"], "K": 3}, "rules": {}}
    for rid, col in RULES.items():
        r = reg[REGISTRY_ID.get(rid, rid)]
        core = core_dates(r)
        cls = rule_class(rid)
        fz = FROZEN[cls]
        cnt = B[col].to_numpy()
        H = ctx.regime(cnt, fz["m"], fz["W"], fz["s"], fz["K"], fz["ref"])
        censored = set(ctx.censored)
        cv = ctx.curve(H)
        # first evidence (spec rule) and first sighting per pool
        pools = []
        for u in ctx.big:
            ui = ctx.uidx[u]
            c = cnt[ui]
            hit = c > 0
            ok = (np.cumsum(hit) >= SUST_BLOCKS) & (np.cumsum(c) >= SUST_TXS)
            hs = int(ui[int(np.argmax(ok))]) if ok.any() else None
            hf = int(ui[int(np.argmax(hit))]) if hit.any() else None
            hr = H[u]
            pools.append({"pool": u, "blocks": int(len(ui)), "carrying_blocks": int((c >= fz["m"]).sum()),
                          "txs": int(c.sum()),
                          "first_tx": ctx.dates[hf] if hf is not None else None,
                          "first_evidence_spec": ctx.dates[hs] if hs is not None else None,
                          "regime": ctx.dates[hr] if hr is not None else None,
                          "regime_d_primary": ctx.days(hr, core["primary"]) if hr is not None else None,
                          "regime_from_first_block": u in censored,
                          "opportunity_before_regime": opportunity(ctx, cnt, fz["m"], u, hr),
                          "opportunity_before_spec": opportunity(ctx, cnt, 1, u, hs)})
        mon = B.assign(mo=B["t"].dt.strftime("%Y-%m"), c=(B[col] >= fz["m"])).groupby("mo")["c"].mean().round(4)
        entry = {"column": col, "class": cls, "frozen": fz, "core_dates": core,
                 "setting_or_code": r["setting_or_code"]["class"], "provisional": PROVISIONAL.get(rid),
                 "total_txs": int(cnt.sum()), "blocks_with_any": int((cnt > 0).sum()),
                 "curve": ctx.tlevels(cv, core), "curve_bound": ctx.bound(cv, core),
                 "curve_series": curve_series(ctx, H, cv),
                 "adopted_share_at_v30": round(float(cv[i_v30]), 4),
                 "pools": sorted(pools, key=lambda x: (x["regime"] is None, x["regime"] or "", -x["blocks"])),
                 "network_carrying_share_by_month": mon.to_dict()}
        # sensitivity grid
        cells = []
        for W in GRID_W:
            for s in GRID_S:
                for m in GRID_M[cls]:
                    for ref in ("relative", "absolute"):
                        Hc = ctx.regime(cnt, m, W, s, 3, ref)
                        cvc = ctx.curve(Hc)
                        tl = ctx.tlevels(cvc, core)
                        cells.append({"W": W, "s": s, "m": m, "ref": ref, **tl,
                                      "adopted_share_at_v30": round(float(cvc[i_v30]), 4),
                                      "frozen": (W, s, m, ref) == (fz["W"], fz["s"], fz["m"], fz["ref"]),
                                      "pools": {u: (ctx.dates[i] if i is not None else None) for u, i in Hc.items()}})
        rel = [c for c in cells if c["ref"] == "relative"]
        fz_cell = next(c for c in cells if c["frozen"])
        sign = (lambda c: None if c["T50"] is None else int(np.sign(c["T50"]["d_primary"])))
        fs = sign(fz_cell)
        reached = [c for c in rel if c["T50"] is not None]
        same = sum(sign(c) == fs for c in reached)
        t50s = sorted(c["T50"]["date"] for c in reached)
        entry["robustness"] = {
            "frozen_sign_T50_vs_primary": fs,
            "relative_cells": len(rel), "relative_cells_with_T50": len(reached),
            "relative_cells_same_sign": same,
            "flag": ("no T50" if fs is None else "robust" if same >= 0.9 * len(reached) else "fragile"),
            "T50_range_relative": [t50s[0], t50s[-1]] if t50s else None,
            "absolute_cells_with_T50": sum(c["T50"] is not None for c in cells if c["ref"] == "absolute"),
            "sign_counts_all_cells": {str(k): sum(sign(c) == k for c in cells) for k in (-1, 0, 1, None)}}
        sens["rules"][rid] = cells
        res["rules"][rid] = entry
        print(f"{rid:26s} T50={entry['curve']['T50'] and entry['curve']['T50']['date']} "
              f"T80={entry['curve']['T80'] and entry['curve']['T80']['date']} end={entry['curve']['share_end']} "
              f"at_v30={entry['adopted_share_at_v30']} flag={entry['robustness']['flag']}", flush=True)
    # Setting-vs-code test: frozen verdict, verdict in every grid cell, and who mined each class pre-v30
    def verdict(a: float, b: float) -> str:
        if b >= a:
            return "not supported"
        return "supported" if (a > 0 and a >= 2 * b) else "inconclusive"
    ra, rb = res["rules"]["R6A_OP_RETURN_SINGLE_BIG"], res["rules"]["R6B_OP_RETURN_MULTI"]
    cell_v = [verdict(ca["adopted_share_at_v30"], cb["adopted_share_at_v30"])
              for ca, cb in zip(sens["rules"]["R6A_OP_RETURN_SINGLE_BIG"], sens["rules"]["R6B_OP_RETURN_MULTI"])
              if (ca["W"], ca["s"], ca["ref"]) == (cb["W"], cb["s"], cb["ref"])]
    con = duckdb.connect()
    pre = con.execute(f"""SELECT t.cls, p.pool_slug, count(*) txs, count(DISTINCT t.height) blocks,
                                 strftime(to_timestamp(min(p.time)), '%Y-%m-%d') first_date
                          FROM '{WORK_DIR}/r6_split_txs_{POOLS_H0}_{H1}.parquet' t
                          JOIN '{POOLS}' p USING (height)
                          WHERE p.time < {int(pd.Timestamp(V30_DATE, tz="UTC").timestamp())}
                          GROUP BY 1, 2 ORDER BY 1, 3 DESC""").df()
    # Monthly OP_RETURN split carrying blocks by pool group (for Fig. 4)
    focus_pools = {"foundryusa", "antpool", "viabtc", "f2pool", "spiderpool", "marapool", "braiinspool", "oceanxyz"}
    grp = np.where(B["pool_slug"].isin(focus_pools), B["pool_slug"],
                   np.where(B["pool_slug"].isin(ANTPOOL_FRIENDS - {"antpool", "braiinspool"}), "antpool_friends_other",
                            np.where(B["pool_slug"] == "unknown", "unknown", "other_named")))
    mob = B.assign(mo=B["t"].dt.strftime("%Y-%m"), grp=grp, r6a_blk=(B["r6a"] > 0).astype(int),
                   r6b_blk=(B["r6b"] > 0).astype(int)) \
        .groupby(["mo", "grp"], as_index=False).agg(blocks=("height", "size"), r6a_blocks=("r6a_blk", "sum"),
                                                    r6b_blocks=("r6b_blk", "sum"), r6a_txs=("r6a", "sum"), r6b_txs=("r6b", "sum"))
    res["d2_test"] = {
        "adopted_share_at_v30": {"R6a": ra["adopted_share_at_v30"], "R6b": rb["adopted_share_at_v30"]},
        "frozen_verdict": verdict(ra["adopted_share_at_v30"], rb["adopted_share_at_v30"]),
        "grid_verdicts": {v: cell_v.count(v) for v in sorted(set(cell_v))},
        "pre_v30_by_pool_from_800000": pre.to_dict(orient="records"),
        "monthly_opreturn_by_pool": mob.to_dict(orient="records")}
    print("setting_vs_code:", res["d2_test"]["frozen_verdict"], res["d2_test"]["grid_verdicts"])

    # O6: Runestone/Alkanes P2A mint chains (compound tracer: P2A spend standard + sub-1 sat/vB floor)
    burst = B[B["height"] >= RUNES_BURST_H0]
    runes_pools = {}
    for u in ctx.big:
        du = burst[burst["pool_slug"] == u]
        nb = int(len(du))
        rb_cnt = int((du["r3_runes"] > 0).sum())
        runes_pools[u] = {"blocks": nb, "carrying_blocks": rb_cnt, "txs": int(du["r3_runes"].sum()),
                          "share": round(rb_cnt / nb, 6) if nb else 0.0}
    def grp_runes(slugs: list[str]) -> dict:
        nb = sum(runes_pools[s]["blocks"] for s in slugs)
        rb_cnt = sum(runes_pools[s]["carrying_blocks"] for s in slugs)
        return {"pools": slugs, "blocks": nb, "carrying_blocks": rb_cnt,
                "txs": sum(runes_pools[s]["txs"] for s in slugs),
                "share": round(rb_cnt / nb, 6) if nb else 0.0}
    friends_big = sorted((ANTPOOL_FRIENDS - {"antpool"}) & set(ctx.big))
    pmap = {rid: {p["pool"]: p for p in res["rules"][rid]["pools"]} for rid in res["rules"]}
    code_rules = ("R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C", "R4_EPHEMERAL_DUST", "R3_P2A_SPEND")
    friends_never = [u for u in friends_big if all(not pmap[rid][u]["regime"] for rid in code_rules)]
    friends_never_nolux = [u for u in friends_never if u != "luxor"]
    res["r3_runes_compound"] = {
        "start_height": RUNES_BURST_H0, "start_date": str(burst["t"].iloc[0])[:10],
        "blocks": int(len(burst)), "total_txs": int(burst["r3_runes"].sum()),
        "by_pool": runes_pools,
        "summary": {"antpool": runes_pools["antpool"], "braiinspool": runes_pools["braiinspool"],
                    "friends_never_code_with_luxor": grp_runes(friends_never),
                    "friends_never_code_without_luxor": grp_runes(friends_never_nolux),
                    "non_friends_big": grp_runes(sorted(set(ctx.big) - ANTPOOL_FRIENDS))}}

    # O5: AntPool & friends template-sharing test, reported with and without Luxor
    ant_r5 = pd.Timestamp(pmap["R5_SUB_1_SAT_VB"]["antpool"]["regime"])
    f_rows = []
    for u in friends_big:
        r5 = pmap["R5_SUB_1_SAT_VB"][u]
        r1 = pmap["R1_TRUC_V3"][u]
        lag5 = int((pd.Timestamp(r5["regime"]) - ant_r5).days) if r5["regime"] else None
        f_rows.append({"pool": u, "blocks": r5["blocks"], "in_with_luxor": True, "in_without_luxor": u != "luxor",
                       "r5_regime": r5["regime"], "r5_lag_days_vs_antpool": lag5,
                       **{rid: pmap[rid][u]["regime"] for rid in code_rules},
                       "adopted_any_code_rule": any(pmap[rid][u]["regime"] for rid in code_rules),
                       "truc_opp_before_regime": r1["opportunity_before_regime"],
                       "r3_runes_jul_blocks": runes_pools[u]["blocks"],
                       "r3_runes_jul_carrying": runes_pools[u]["carrying_blocks"],
                       "r3_runes_jul_share": runes_pools[u]["share"]})
    def summarize_friends(rows: list[dict]) -> dict:
        nv = [r for r in rows if not r["adopted_any_code_rule"]]
        lags = [r["r5_lag_days_vs_antpool"] for r in rows if r["r5_lag_days_vs_antpool"] is not None]
        return {"friends_count": len(rows), "never_code_count": len(nv),
                "adopted_code_pools": [r["pool"] for r in rows if r["adopted_any_code_rule"]],
                "never_code_truc_exp": round(sum(r["truc_opp_before_regime"]["exp"] for r in nv), 2),
                "never_code_truc_obs": sum(r["truc_opp_before_regime"]["obs"] for r in nv),
                "sub1_adopted": len(lags), "sub1_lag_min": min(lags), "sub1_lag_max": max(lags),
                "sub1_max_abs_lag": max(abs(x) for x in lags)}
    res["friends_test"] = {
        "antpool": {"blocks": pmap["R5_SUB_1_SAT_VB"]["antpool"]["blocks"],
                    "r5_regime": pmap["R5_SUB_1_SAT_VB"]["antpool"]["regime"],
                    **{rid: pmap[rid]["antpool"]["regime"] for rid in code_rules},
                    "truc_opp_before_regime": pmap["R1_TRUC_V3"]["antpool"]["opportunity_before_regime"],
                    "r3_runes_jul": runes_pools["antpool"]},
        "rows": f_rows,
        "with_luxor": summarize_friends(f_rows),
        "without_luxor": summarize_friends([r for r in f_rows if r["in_without_luxor"]])}

    tp = SCAN / f"taproot_{TAPROOT_H0}_{TAPROOT_H1}.parquet"
    if tp.exists():
        T = pd.read_parquet(tp)
        r7 = {"first_block_with_p2tr_spend": int(T.loc[T["r7_p2tr_inputs"] > 0, "height"].min()),
              "activation_height": TAPROOT_ACTIVATION,
              "p2tr_inputs_709632_715999": int(T.loc[T["height"] >= TAPROOT_ACTIVATION, "r7_p2tr_inputs"].sum())}
        # O7: Frozen rare estimator across the Taproot activation window (simultaneous availability baseline)
        tp_pools_path = WORK_DIR / f"blocks_pools_{TAPROOT_H0}_{TAPROOT_H1}.parquet"
        if tp_pools_path.exists():
            B7 = pd.read_parquet(tp_pools_path).merge(T, on="height", how="left") \
                .fillna({"r7_p2tr_inputs": 0, "r7_p2tr_spend_txs": 0})
            B7["t"] = pd.to_datetime(B7["time"], unit="s", utc=True)
            ctx7 = Ctx(B7)
            fz7 = FROZEN["rare"]
            cnt7 = B7["r7_p2tr_spend_txs"].to_numpy()
            H7 = ctx7.regime(cnt7, fz7["m"], fz7["W"], fz7["s"], fz7["K"], fz7["ref"])
            cv7 = ctx7.curve(H7)
            act_date = str(B7.loc[B7["height"] == TAPROOT_ACTIVATION, "t"].iloc[0])[:10]
            cd7 = core_dates(reg["R7_TAPROOT_SPEND"])
            core7 = {"primary": act_date, "merge": cd7["merge"], "major": cd7["major"], "v0211": cd7["primary"]}
            r7.update({"window": [TAPROOT_H0, TAPROOT_H1], "blocks": ctx7.N,
                       "unknown_blocks": int((B7["pool_slug"] == "unknown").sum()),
                       "pools_in_curves": ctx7.big, "activation_date": act_date,
                       "v0211_tag_date": core7["major"],
                       "day0_adopters": sum(H7[u] is not None and ctx7.dates[H7[u]] == act_date for u in ctx7.big),
                       "curve": ctx7.tlevels(cv7, core7), "curve_bound": ctx7.bound(cv7, core7),
                       # daily series for the Taproot panel of the node figure
                       "curve_series": curve_series(ctx7, H7, cv7),
                       "pools": [{"pool": u, "blocks": int(len(ctx7.uidx[u])),
                                  "regime": ctx7.dates[i] if i is not None else None} for u, i in H7.items()]})
        res["R7_taproot_baseline"] = r7
    # block dates stage 09 prints, so that it runs from committed data alone (the public repo has no data/work)
    pw = pd.read_parquet(POOLS, columns=["height", "time"])
    res["pool_block_dates"] = {
        "wide_start": str(pd.to_datetime(pw.loc[pw["height"] == POOLS_H0, "time"].iloc[0], unit="s").date()),
        "last_block_in_window": {u: str(d.date()) for u, d in B.groupby("pool_slug")["t"].max().sort_index().items()}}
    (DATA_DIR / "results.json").write_text(json.dumps(res, indent=1, default=str) + "\n")
    (DATA_DIR / "sensitivity.json").write_text(json.dumps(sens, default=str) + "\n")
    print("wrote results.json, sensitivity.json")


if __name__ == "__main__":
    cmd_analyze()

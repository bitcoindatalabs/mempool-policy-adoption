"""
Stage 08: our scan and dates against published figures.

  python3 src/08_validation.py      # seconds; needs stages 01, 03, 06

1. 0xB10C, "Bitcoin Core versions run by mining pools" (bnoc.xyz, 2025-11-19, updated 2026-09-03): per-pool first
   P2A spend and first ephemeral-dust spend heights, copied by hand from
   https://mirror.b10c.me/bnoc-xyz/2025-11-19-bitcoin-core-versions-run-by-mining-pools-id57.html (2026-11-11).
   Ours: first block of each pool with any P2A spend (unfiltered, as he counts) or ephemeral-dust spend. Also the
   pools he lists with P2A creations but no spends.
2. mononaut (X, quoted on stacker.news/items/1225291, 2025-09-17): "As of height 915000, pools have mined a total of
   9,002,455 sub-sat transactions across 4743 blocks" (start height not stated). Ours: 0.1-1 sat/vB, from 850,000.
3. mononaut via CriptoNoticias: "more than 26%" of hashrate mined < 1 sat/vB on 2025-07-15 (MARA, F2Pool, SpiderPool,
   Luxor); "85%" on 2025-07-27. Ours: block share, trailing 1,008 and 4,320 blocks, of pools whose frozen R5 regime
   date is on or before that day (noon US Eastern).
4. AJ Towns, Delving "Recent OP_RETURN output statistics" (2026-02-11), heights 915,800-936,000: 61 transactions with
   several OP_RETURN outputs; 396 with total OP_RETURN script size > 83 B (ours counts the largest single script).
5. 0xB10C, observation 04 (2021): the first P2TR spends were mined in block 709,635 (F2Pool's 709,632 and AntPool's
   709,633-709,634 had none).
Output: data/validation.json
"""

import datetime
import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA_DIR, H0, H1, SCAN_DIR, TAPROOT_H0, TAPROOT_H1, chunk_file, pools_file  # noqa: E402

B10C = {  # our pool_slug -> (first P2A spend height, first ephemeral-dust spend height); None = not listed
    "marapool": (867278, 894455), "viabtc": (883626, 949140), "foundryusa": (896194, 949159),
    "f2pool": (898061, 901146), "antpool": (900676, 900676), "spiderpool": (907615, 913602),
    "oceanxyz": (925458, None), "braiinspool": (956252, 956252)}
B10C_NO_SPENDS = ["luxor", "cloverpool", "binancepool", "secpool", "miningsquared"]   # cloverpool = BTC.com (renamed)
MONONAUT_COUNT = {"height": 915000, "txs": 9002455, "blocks": 4743}
PRESS = [("2025-07-15", 0.26, "more than"), ("2025-07-27", 0.85, "")]
TOWNS = {"h0": 915800, "h1": 936000, "multi": 61, "total_gt83": 396}
B10C_FIRST_P2TR = 709635
ISSUE_101_POOLS = ["foundryusa", "antpool", "f2pool", "braiinspool", "whitepool", "secpool",
                   "sbicrypto", "binancepool", "viabtc", "marapool", "spiderpool", "oceanxyz"]


def measure_f2pool_fee_floor_2025(con: duckdb.DuckDBPyConnection, pools: pd.DataFrame) -> dict:
    """Measure F2Pool's strict childless sub-1 sat/vB feerate bands across June-Aug 2025 (O12)."""
    con.execute("SET threads=8")
    f2 = set(pools.loc[(pools["height"].between(900000, 916999)) & (pools["pool_slug"] == "f2pool"), "height"].tolist())
    tmap = dict(zip(pools["height"], pools["time"]))
    parts = []
    for c in range(900, 917):
        f = {k: str(chunk_file(k, c)) for k in ("txs", "txs_link", "outputs", "outputs_link")}
        df = con.execute(f"""
            WITH T AS (
                SELECT t.tx_key, t.height, l.fee, ceil(t.weight / 4.0) AS vsize
                FROM '{f["txs"]}' t JOIN '{f["txs_link"]}' l USING (tx_key)
                WHERE (t.tx_key & 32767) <> 0
            ),
            S AS (
                SELECT DISTINCT o.tx_key
                FROM '{f["outputs"]}' o JOIN '{f["outputs_link"]}' ol USING (tx_key, vout)
                WHERE (ol.spend_tx_key >> 15) = (o.tx_key >> 15)
            )
            SELECT T.height,
                   count(*) FILTER (WHERE T.fee >= 0.1 * T.vsize AND T.fee < 0.2 * T.vsize) AS s01_02,
                   count(*) FILTER (WHERE T.fee >= 0.2 * T.vsize AND T.fee < 0.5 * T.vsize) AS s02_05,
                   count(*) FILTER (WHERE T.fee >= 0.5 * T.vsize AND T.fee < 1.0 * T.vsize) AS s05_10,
                   min(CASE WHEN T.fee >= 0.1 * T.vsize AND T.fee < 1.0 * T.vsize THEN T.fee * 1.0 / T.vsize END) AS min_strict
            FROM T ANTI JOIN S USING (tx_key)
            GROUP BY T.height
        """).df()
        parts.append(df[df["height"].isin(f2)])
    all_df = pd.concat(parts, ignore_index=True)
    all_df["date"] = pd.to_datetime(all_df["height"].map(tmap), unit="s", utc=True).dt.strftime("%Y-%m-%d")
    g = all_df.groupby("date", as_index=False).agg(blocks=("height", "size"), s01_02=("s01_02", "sum"),
                                                   s02_05=("s02_05", "sum"), s05_10=("s05_10", "sum"),
                                                   min_strict=("min_strict", "min"))
    def psum(d0: str, d1: str) -> dict:
        s = g[g["date"].between(d0, d1)]
        mr = s["min_strict"].min()
        return {"start": d0, "end": d1, "blocks": int(s["blocks"].sum()),
                "strict_01_02": int(s["s01_02"].sum()), "strict_02_05": int(s["s02_05"].sum()),
                "strict_05_10": int(s["s05_10"].sum()),
                "min_strict": None if pd.isna(mr) else round(float(mr), 6)}
    pr_blks = all_df[all_df["height"].isin([909413, 909423])].sort_values("height")
    return {
        "periods": {"floor_05": psum("2025-06-29", "2025-08-17"),
                    "step_025": psum("2025-08-18", "2025-08-23"),
                    "floor_01": psum("2025-08-24", "2025-08-27")},
        "pr33106_blocks": [{"height": int(r["height"]), "date": r["date"],
                            "strict_01_02": int(r["s01_02"]), "strict_02_05": int(r["s02_05"]),
                            "strict_05_10": int(r["s05_10"]),
                            "min_strict": None if pd.isna(r["min_strict"]) else round(float(r["min_strict"]), 6)}
                           for _, r in pr_blks.iterrows()],
        "by_day": g[g["date"].between("2025-06-27", "2025-08-27")].to_dict(orient="records"),
    }


def main() -> int:
    con = duckdb.connect()
    b = con.execute(f"SELECT * FROM '{SCAN_DIR}/blocks_*.parquet' WHERE height <= {H1}").df()
    p = con.execute(f"SELECT height, sum(r3_p2a_spends) AS r3_p2a_spends FROM '{SCAN_DIR}/p2a_spends_*.parquet' "
                    f"WHERE height <= {H1} GROUP BY 1").df()
    pools = pd.read_parquet(pools_file())
    B = pools[(pools["height"] >= H0) & (pools["height"] <= H1)].merge(b, on="height", how="left") \
        .merge(p, on="height", how="left").fillna({"r3_p2a_spends": 0})
    res = {}

    rows = []
    for u, (bp, be) in B10C.items():
        d = B[B["pool_slug"] == u]
        fp = d.loc[d["r3_p2a_spends"] > 0, "height"].min()
        fe = d.loc[d["r4_eph_dust"] > 0, "height"].min()
        rows.append({"pool": u, "b10c_p2a": bp, "ours_p2a": int(fp), "b10c_eph_dust": be,
                     "ours_eph_dust": None if pd.isna(fe) else int(fe)})
    res["b10c_first_spends"] = {
        "rows": rows, "p2a_exact": sum(r["b10c_p2a"] == r["ours_p2a"] for r in rows), "p2a_listed": len(rows),
        "eph_dust_exact": sum(r["b10c_eph_dust"] == r["ours_eph_dust"] for r in rows if r["b10c_eph_dust"]),
        "eph_dust_listed": sum(r["b10c_eph_dust"] is not None for r in rows),
        "no_spend_pools": {u: {"blocks": int((B["pool_slug"] == u).sum()),
                               "p2a_spend_blocks": int(((B["pool_slug"] == u) & (B["r3_p2a_spends"] > 0)).sum()),
                               "eph_dust_blocks": int(((B["pool_slug"] == u) & (B["r4_eph_dust"] > 0)).sum())}
                           for u in B10C_NO_SPENDS}}

    d = B[B["height"] <= MONONAUT_COUNT["height"]]
    res["mononaut_sub1_count"] = {"published": MONONAUT_COUNT, "ours_txs": int(d["r5_sub1_all"].sum()),
                                  "ours_blocks": int((d["r5_sub1_all"] > 0).sum()), "ours_from": H0,
                                  "ratio_txs": round(float(d["r5_sub1_all"].sum()) / MONONAUT_COUNT["txs"], 4)}

    r5 = json.loads((DATA_DIR / "results.json").read_text())["rules"]["R5_SUB_1_SAT_VB"]["pools"]
    reg = {x["pool"]: x["regime"] for x in r5 if x["regime"]}
    out = []
    for day, pub, qual in PRESS:
        ts = datetime.datetime.strptime(day + " 12:00 -0400", "%Y-%m-%d %H:%M %z").timestamp()
        h = int(B.loc[B["time"] <= ts, "height"].max())
        adopted = sorted(u for u, r in reg.items() if r <= day)
        sh = {w: round(float(B[(B["height"] > h - w) & (B["height"] <= h)]["pool_slug"].isin(adopted).mean()), 4)
              for w in (1008, 4320)}
        out.append({"date": day, "published": pub, "qualifier": qual, "height": h, "pools_in_regime": adopted,
                    "share_last_1008": sh[1008], "share_last_4320": sh[4320]})
    res["mononaut_sub1_hashrate"] = out

    d = B[(B["height"] >= TOWNS["h0"]) & (B["height"] <= TOWNS["h1"])]
    res["towns_opreturn"] = {"published": TOWNS, "ours_multi": int(d["r6_multi"].sum()),
                             "ours_single_gt83": int(d["r6_big"].sum()), "ours_either": int(d["r6_opret"].sum())}

    tp = SCAN_DIR / f"taproot_{TAPROOT_H0}_{TAPROOT_H1}.parquet"
    if tp.exists():
        T = pd.read_parquet(tp)
        first = int(T.loc[T["r7_p2tr_inputs"] > 0, "height"].min())
        res["b10c_first_p2tr"] = {"published": B10C_FIRST_P2TR, "ours": first, "match": first == B10C_FIRST_P2TR}

    # O12: F2Pool's 0.5 -> ~0.25 -> 0.1 sat/vB step-down (June-Aug 2025) and mainnet-observer#101 reconciliation
    res["f2pool_fee_floor_2025"] = measure_f2pool_fee_floor_2025(con, pools)
    full_res = json.loads((DATA_DIR / "results.json").read_text())
    rmap = {rid: {p["pool"]: p for p in full_res["rules"][rid]["pools"]}
            for rid in ("R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C", "R4_EPHEMERAL_DUST", "R3_P2A_SPEND")}
    res["issue_101_reconciliation"] = {
        "window": ["2025-11-17", "2026-02-02"],
        "pools": {u: {rid: {"regime": rmap[rid][u]["regime"], "carrying_blocks": rmap[rid][u]["carrying_blocks"]}
                      for rid in rmap}
                  for u in ISSUE_101_POOLS}}

    (DATA_DIR / "validation.json").write_text(json.dumps(res, indent=1) + "\n")
    f = res["b10c_first_spends"]
    print(f"b10c P2A {f['p2a_exact']}/{f['p2a_listed']}, ED {f['eph_dust_exact']}/{f['eph_dust_listed']}; "
          f"mononaut txs ratio {res['mononaut_sub1_count']['ratio_txs']}; press {[(o['date'], o['share_last_1008']) for o in out]}; "
          f"Towns multi {res['towns_opreturn']['ours_multi']}; P2TR {res.get('b10c_first_p2tr')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

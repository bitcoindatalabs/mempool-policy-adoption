"""
Stage 05: P2A spends per block with the 2026 runestone chains filtered out.

From July 2026 almost every Pay-to-Anchor output belongs to Alkanes DIESEL-mint chains: long chains of fee-paying
version-2 transactions linked through keyless P2A outputs, each carrying a Runes runestone (OP_RETURN OP_13, script
starting 0x6a5d). They are not the zero-fee-parent use P2A was made for, and they set the unfiltered R3 curve.

Filter: a P2A-spending transaction is a runestone-chain spend if any P2A output it spends was created by,
or is spent by, a transaction with a runestone. Everything else is R3 proper (r3_l2).

  python3 src/05_p2a_filter.py          # about a minute; reads CHAIN_LAKE_DIR parts/ + linked/

Per spending block (850,000..974,394), distinct P2A-spending transactions:
  r3_all          every P2A spend (counted once per spending tx; the stage-03 scan counts a tx once per creation
                  chunk, so the two differ where a tx spends P2As created in two chunks)
  r3_l2           spends outside the runestone chains (the R3 series of the paper)
  r3_l2_truc0     the subset whose P2A parent is a zero-fee TRUC (version 3) transaction
  r3_runes        runestone-chain spends only
Outputs: data/work/p2a_l2_blocks.parquet and data/p2a_filter.json (totals, by month, by pool, checks).
"""

import json
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA_DIR, H0, H1, SCAN_DIR, WORK_DIR, chunk_file, pools_file  # noqa: E402


def main() -> int:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET threads=8")
    t0 = time.time()
    P = []
    for c in range(H0 // 1000, H1 // 1000 + 1):
        P.append(con.execute(f"""
            SELECT o.tx_key AS create_key, o.vout, ol.spend_tx_key AS spend_key
            FROM '{chunk_file('outputs', c)}' o LEFT JOIN '{chunk_file('outputs_link', c)}' ol USING (tx_key, vout)
            WHERE o.script_type = 'p2a' AND o.height BETWEEN {H0} AND {H1}""").df())
    p2a = pd.concat(P, ignore_index=True)
    p2a["spend_key"] = p2a["spend_key"].astype("Int64")          # NULL = unspent at 974,394
    # runestones, looked up only for P2A parents and spenders
    keys = pd.Series(pd.concat([p2a["create_key"], p2a["spend_key"].dropna()]).astype("int64").unique())
    keys = keys[(keys.to_numpy() >> 15) <= H1]
    RS = []
    for c, ks in keys.groupby((keys.to_numpy() >> 15) // 1000):
        con.register("k", pd.DataFrame({"tx_key": ks.values}))
        RS.append(con.execute(f"""
            SELECT DISTINCT o.tx_key FROM '{chunk_file('outputs', int(c))}' o SEMI JOIN k USING (tx_key)
            WHERE o.script_type = 'op_return' AND hex(o.script) LIKE '6A5D%'""").df())
        con.unregister("k")
    rs = pd.concat(RS, ignore_index=True)
    print(f"P2A outputs {len(p2a):,}, runestone txs among their parents and spenders {len(rs):,}  "
          f"{time.time() - t0:.0f}s", flush=True)
    con.register("p2a", p2a)
    con.register("rs", rs)
    sp = con.execute(f"""
        WITH s AS (
            SELECT spend_key, create_key,
                   (create_key IN (SELECT tx_key FROM rs)) OR (spend_key IN (SELECT tx_key FROM rs)) AS runes
            FROM p2a WHERE spend_key IS NOT NULL AND (spend_key >> 15) <= {H1})
        SELECT spend_key, bool_or(runes) AS runes, min(create_key) AS any_parent, count(*) AS p2a_inputs
        FROM s GROUP BY spend_key""").df()
    sp["spend_key"] = sp["spend_key"].astype("int64")
    # zero-fee TRUC parents, for the L2 spends only
    par = p2a.merge(sp.loc[~sp["runes"], ["spend_key"]], on="spend_key")["create_key"].drop_duplicates()
    T = []
    for c, ks in par.groupby((par.astype("int64").to_numpy() >> 15) // 1000):
        con.register("k", pd.DataFrame({"tx_key": ks.values}))
        T.append(con.execute(f"""
            SELECT t.tx_key, t.version, l.fee FROM '{chunk_file('txs', int(c))}' t
            JOIN '{chunk_file('txs_link', int(c))}' l USING (tx_key) SEMI JOIN k USING (tx_key)""").df())
        con.unregister("k")
    pt = pd.concat(T, ignore_index=True)
    truc0 = set(pt.loc[(pt["version"] == 3) & (pt["fee"] == 0), "tx_key"])
    l2 = p2a.merge(sp.loc[~sp["runes"], ["spend_key"]], on="spend_key")
    l2_truc0 = set(l2.loc[l2["create_key"].isin(truc0), "spend_key"])
    sp["height"] = (sp["spend_key"].to_numpy() >> 15).astype(int)
    sp["truc0"] = sp["spend_key"].isin(l2_truc0)
    per = sp.groupby("height").agg(r3_all=("spend_key", "size"), r3_l2=("runes", lambda s: int((~s).sum())),
                                   r3_runes=("runes", "sum"), r3_l2_truc0=("truc0", "sum")).astype(int).reset_index()
    per.to_parquet(WORK_DIR / "p2a_l2_blocks.parquet", index=False)
    # per spending tx: lets stage 03b sum the fees of R3 spends without repeating the filter
    sp[["spend_key", "height", "runes", "truc0"]].to_parquet(WORK_DIR / "p2a_spend_txs.parquet", index=False)

    # checks: totals against the stage-03 scan (which counts a tx once per creation chunk)
    scan = con.execute(f"SELECT height, sum(r3_p2a_spend_txs)::BIGINT AS scan FROM '{SCAN_DIR}/p2a_spends_*.parquet' "
                       f"WHERE height <= {H1} GROUP BY 1").df()
    m = scan.merge(per, on="height", how="outer").fillna(0)
    diff = m.loc[m["scan"] != m["r3_all"], "height"].astype(int).tolist()
    pools = pd.read_parquet(pools_file(), columns=["height", "time", "pool_slug"])
    pp = per.merge(pools, on="height", how="left")
    pp["month"] = pd.to_datetime(pp["time"], unit="s", utc=True).dt.strftime("%Y-%m")
    res = {"window": [H0, H1],
           "filter": "drop a P2A spend if its P2A parent or the spending tx carries an OP_RETURN starting 6a5d "
                     "(a Runes runestone); in this window these are the Alkanes DIESEL-mint chains",
           "p2a_outputs": int(len(p2a)), "p2a_outputs_spent": int(p2a["spend_key"].notna().sum()),
           "p2a_outputs_in_runestone_txs": int((p2a["create_key"].isin(set(rs["tx_key"])) |
                                                p2a["spend_key"].isin(set(rs["tx_key"]))).sum()),
           "totals": {k: {"spend_txs": int(per[k].sum()), "blocks_with_any": int((per[k] > 0).sum())}
                      for k in ("r3_all", "r3_l2", "r3_l2_truc0", "r3_runes")},
           "check_vs_scan": {"blocks_differing": diff, "scan_total": int(m["scan"].sum()),
                             "r3_all_total": int(m["r3_all"].sum())},
           "r3_l2_by_month": pp.groupby("month")["r3_l2"].sum().astype(int).to_dict(),
           "r3_runes_by_month": pp.groupby("month")["r3_runes"].sum().astype(int).to_dict(),
           "r3_l2_by_pool": pp.groupby("pool_slug")["r3_l2"].sum().astype(int).sort_values(ascending=False)
           .to_dict()}
    (DATA_DIR / "p2a_filter.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res["totals"]), "scan-vs-r3_all blocks differing:", diff, f"{time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

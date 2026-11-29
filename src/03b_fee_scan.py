"""
Stage 03b: fees paid by each rule's transactions, per block, from the chain lake.

Decision O11 (reopened 2026-11-25): the paper's "pays" label becomes a measurement. For every block in
850,000..974,394 this stage sums the fees (satoshis) of the transactions each rule counts, using the same
definitions as stages 03, 04 and 05, and checks its own counts against theirs block by block.

  python3 src/03b_fee_scan.py            # about 3 minutes; reads CHAIN_LAKE_DIR parts/ + linked/ (read-only)

Per block (coinbase excluded throughout; fee from linked/txs_link):
  n_tx, fee_total         every non-coinbase transaction (check: n_tx = stage 03)
  fee_r5_sub1             0.1 <= fee/vsize < 1 sat/vB, no paying same-block child (stage 03 r5_sub1)
  fee_r1_truc             version-3 transactions; a TRUC package's child is also version 3, so this is the package
  fee_r10_pkg             zero-fee parents with a same-block child paying >= 1 sat/vB (stage 03
                          r10_zero_fee_parent): the parents pay nothing, so this sums the distinct paying children
  fee_r4_pkg              zero-fee transactions with a dust output spent in the same block (stage 03 r4_eph_dust):
                          the distinct same-block children that spend any of their outputs
  fee_r6a, fee_r6b        stage 04's classes (one push-only OP_RETURN > 83 B; several OP_RETURN outputs)
  fee_r3_l2               stage 05's P2A spends outside the runestone chains, at the spending block (the zero-fee
                          parent of a TRUC anchor pays nothing, so the spend's fee is the package's)
Fees count gross: what a pool that mined these transactions collected, not what it would have lost without them
(users may have paid a higher rate in another form). Output: data/work/fees/fees_<chunk>.parquet.
"""

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import H0, H1, POOLS_H0, SCAN_DIR, WORK_DIR, chunk_file  # noqa: E402

FEES = WORK_DIR / "fees"
DUST = """3 * (8 + 1 + o.script_len + CASE WHEN o.script_type IN ('p2wpkh','p2wsh','p2tr','p2a','witness_unknown')
                                         THEN 67 ELSE 148 END)"""


def fee_chunk(con, c: int) -> pd.DataFrame:
    tx, txl, out, outl = (chunk_file(k, c) for k in ("txs", "txs_link", "outputs", "outputs_link"))
    return con.execute(f"""
    WITH t AS (
        SELECT t.tx_key, t.height, t.version, t.vsize, l.fee
        FROM '{tx}' t JOIN '{txl}' l USING (tx_key)
        WHERE (t.tx_key & 32767) <> 0 AND t.height BETWEEN {H0} AND {H1}),
    o AS (
        SELECT o.tx_key, o.value, o.script_type, o.script_len, ol.spend_tx_key,
               coalesce((ol.spend_tx_key >> 15) = (o.tx_key >> 15), false) AS same_blk,
               CASE WHEN (ol.spend_tx_key >> 15) = (o.tx_key >> 15) THEN ct.fee * 1.0 / ct.vsize END AS child_rate
        FROM '{out}' o LEFT JOIN '{outl}' ol USING (tx_key, vout)
        LEFT JOIN t ct ON ct.tx_key = ol.spend_tx_key
        WHERE (o.tx_key & 32767) <> 0 AND o.height BETWEEN {H0} AND {H1}),
    ot AS (
        SELECT tx_key, coalesce(max(child_rate), 0) >= 1.0 AS paying_child_same_blk,
               count(*) FILTER (WHERE script_type <> 'op_return' AND value < {DUST} AND same_blk) AS n_dust_same_blk
        FROM o GROUP BY tx_key),
    f AS (
        SELECT t.*, ot.paying_child_same_blk,
               (t.fee >= 0.1 * t.vsize AND t.fee < t.vsize AND NOT ot.paying_child_same_blk) AS is_sub1,
               (t.fee = 0 AND ot.paying_child_same_blk) AS is_r10_parent,
               (t.fee = 0 AND ot.n_dust_same_blk > 0) AS is_r4_parent
        FROM t JOIN ot USING (tx_key)),
    kids AS (
        SELECT DISTINCT o.spend_tx_key AS child, f.height, f.is_r10_parent, f.is_r4_parent
        FROM o JOIN f USING (tx_key)
        WHERE o.same_blk AND (f.is_r10_parent OR f.is_r4_parent)),
    k10 AS (SELECT DISTINCT child, height FROM kids WHERE is_r10_parent),
    k4 AS (SELECT DISTINCT child, height FROM kids WHERE is_r4_parent),
    per AS (
        SELECT height, count(*) AS n_tx, sum(fee)::BIGINT AS fee_total,
               coalesce(sum(fee) FILTER (WHERE is_sub1), 0)::BIGINT AS fee_r5_sub1,
               count(*) FILTER (WHERE is_sub1) AS n_r5_sub1,
               coalesce(sum(fee) FILTER (WHERE version = 3), 0)::BIGINT AS fee_r1_truc,
               count(*) FILTER (WHERE version = 3) AS n_r1_truc,
               count(*) FILTER (WHERE is_r10_parent) AS n_r10_parents,
               count(*) FILTER (WHERE is_r4_parent) AS n_r4_parents
        FROM f GROUP BY height),
    c10 AS (SELECT k10.height, sum(t.fee)::BIGINT AS fee_r10_pkg FROM k10 JOIN t ON t.tx_key = k10.child GROUP BY 1),
    c4 AS (SELECT k4.height, sum(t.fee)::BIGINT AS fee_r4_pkg FROM k4 JOIN t ON t.tx_key = k4.child GROUP BY 1)
    SELECT per.*, coalesce(c10.fee_r10_pkg, 0)::BIGINT AS fee_r10_pkg, coalesce(c4.fee_r4_pkg, 0)::BIGINT AS fee_r4_pkg
    FROM per LEFT JOIN c10 USING (height) LEFT JOIN c4 USING (height) ORDER BY height""").df()


def tx_fees(con, keys: pd.Series) -> pd.DataFrame:
    """Fees of the given tx_keys, read chunk by chunk."""
    keys = keys.astype("int64")
    out = []
    for c, ks in keys.groupby((keys.to_numpy() >> 15) // 1000):
        con.register("k", pd.DataFrame({"tx_key": ks.values}))
        out.append(con.execute(f"SELECT tx_key, fee FROM '{chunk_file('txs_link', int(c))}' SEMI JOIN k USING (tx_key)")
                   .df())
        con.unregister("k")
    return pd.concat(out, ignore_index=True)


def main() -> int:
    FEES.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET threads=8")
    t0 = time.time()
    for c in range(H0 // 1000, H1 // 1000 + 1):
        p = FEES / f"fees_{c}.parquet"
        if not p.exists():
            fee_chunk(con, c).to_parquet(p, index=False)
    blk = pd.concat([pd.read_parquet(FEES / f"fees_{c}.parquet") for c in range(H0 // 1000, H1 // 1000 + 1)],
                    ignore_index=True)
    print(f"fee scan: {len(blk):,} blocks, {time.time() - t0:.0f}s", flush=True)

    # R6a / R6b and R3 (L2) from the tx-level outputs of stages 04 and 05
    r6 = pd.read_parquet(WORK_DIR / f"r6_split_txs_{POOLS_H0}_{H1}.parquet", columns=["tx_key", "height", "cls"])
    r6 = r6[r6["height"].between(H0, H1) & r6["cls"].isin(["r6a", "r6b"])]
    r6 = r6.merge(tx_fees(con, r6["tx_key"]), on="tx_key", how="left")
    assert r6["fee"].notna().all()
    r6g = r6.pivot_table(index="height", columns="cls", values="fee", aggfunc=["sum", "size"], fill_value=0)
    r6g.columns = [f"{'fee' if a == 'sum' else 'n'}_{b}" for a, b in r6g.columns]
    p2a = pd.read_parquet(WORK_DIR / "p2a_spend_txs.parquet")
    l2 = p2a[~p2a["runes"] & p2a["height"].between(H0, H1)]
    l2 = l2.merge(tx_fees(con, l2["spend_key"]).rename(columns={"tx_key": "spend_key"}), on="spend_key", how="left")
    assert l2["fee"].notna().all()
    l2g = l2.groupby("height").agg(fee_r3_l2=("fee", "sum"), n_r3_l2=("fee", "size"))
    blk = blk.set_index("height").join(r6g, how="left").join(l2g, how="left").fillna(0).astype("int64").reset_index()

    # checks against stages 03, 04 and 05, block by block
    scan = pd.concat([pd.read_parquet(SCAN_DIR / f"blocks_{c}.parquet") for c in range(H0 // 1000, H1 // 1000 + 1)],
                     ignore_index=True).set_index("height")
    b = blk.set_index("height")
    checks = {
        "n_tx": (b["n_tx"], scan["n_tx"]),
        "r5_sub1": (b["n_r5_sub1"], scan["r5_sub1"]),
        "r1_truc": (b["n_r1_truc"], scan["r1_truc"]),
        "r10_zero_fee_parent": (b["n_r10_parents"], scan["r10_zero_fee_parent"]),
        "r4_eph_dust": (b["n_r4_parents"], scan["r4_eph_dust"]),
    }
    r6b_ = pd.read_parquet(WORK_DIR / f"r6_split_blocks_{POOLS_H0}_{H1}.parquet").set_index("height")
    r6b_ = r6b_[(r6b_.index >= H0) & (r6b_.index <= H1)]
    checks["r6a"] = (b["n_r6a"], r6b_["r6a"])
    checks["r6b"] = (b["n_r6b"], r6b_["r6b"])
    l2b = pd.read_parquet(WORK_DIR / "p2a_l2_blocks.parquet").set_index("height")
    checks["r3_l2"] = (b["n_r3_l2"], l2b["r3_l2"])
    bad = {}
    for k, (mine, theirs) in checks.items():
        m = pd.concat([mine.rename("a"), theirs.rename("b")], axis=1).fillna(0)
        n = int((m["a"] != m["b"]).sum())
        if n:
            bad[k] = n
    print("checks against stages 03/04/05 (blocks differing):", bad or "none", flush=True)
    if bad:
        return 1
    blk.to_parquet(WORK_DIR / "fees_blocks.parquet", index=False)
    print(f"wrote {WORK_DIR / 'fees_blocks.parquet'}  ({time.time() - t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Stage 03: per-block counts of every relay-policy rule, from the chain lake.

  python3 src/03_scan.py scan      # chain lake -> data/work/scan/{blocks,p2a_spends}_<chunk>.parquet (about 2 min)
  python3 src/03_scan.py taproot   # baseline R7 (blocks 709,000..715,999)

Read-only on CHAIN_LAKE_DIR (parts/ + linked/). The scan is one DuckDB query per 1,000-block chunk,
850,000..974,394, cached per chunk so it can resume. No Lightning lake, no RPC.

Per block it counts, over non-coinbase transactions (fee from linked/txs_link, vsize = weight/4 rounded up):
  r1_truc            version = 3 (TRUC; non-standard before v28.0)
  r2_p2a_txs/outs    transactions creating / outputs that are Pay-to-Anchor (OP_1 <0x4e73>)
  r3_p2a_spends      inputs spending a P2A output (and r3_p2a_spend_txs), counted at the spending block
  r4_eph_dust        zero-fee transactions with an output below its dust threshold that is spent in the same block
  r5_sub1            0.1 <= fee/vsize < 1 sat/vB and no same-block child paying >= 1 sat/vB (so no child could
                     have pulled it in by CPFP); chains of low-fee transactions still count
  r5_sub1_strict     the spec's rule: 0.1 <= fee/vsize < 1 and no output spent in the same block at all
  r5_sub1_all        no exclusion (the naive count)
  r5_below01         0 < fee/vsize < 0.1 and no paying same-block child (below even the new relay floor)
  zero_fee_solo      fee = 0 and not a CPFP parent (out of band by construction)
  r6_opret           an OP_RETURN script longer than 83 bytes, or more than one OP_RETURN output
  r10_zero_fee_parent fee = 0 with a same-block child paying >= 1 sat/vB (needs package relay or out-of-band)
Dust threshold per output (src/policy/policy.cpp GetDustThreshold at 3 sat/vB): 3 * (8 + 1 + script_len +
67 for witness programs | 148 otherwise).
"""

import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import H0, H1, SCAN_DIR as SCAN, TAPROOT_H0, TAPROOT_H1, chunk_file  # noqa: E402


def chunk_files(c: int) -> dict:
    return {kind: chunk_file(kind, c) for kind in ("txs", "outputs", "txs_link", "outputs_link")}


DUST = """3 * (8 + 1 + o.script_len + CASE WHEN o.script_type IN ('p2wpkh','p2wsh','p2tr','p2a','witness_unknown')
                                         THEN 67 ELSE 148 END)"""


def scan_chunk(con, c: int) -> pd.DataFrame:
    f = chunk_files(c)
    q = f"""
    WITH t AS (
        SELECT t.tx_key, t.height, t.version, t.vsize, l.fee
        FROM '{f['txs']}' t JOIN '{f['txs_link']}' l USING (tx_key)
        WHERE (t.tx_key & 32767) <> 0 AND t.height BETWEEN {H0} AND {H1}),
    o AS (
        SELECT o.tx_key, o.vout, o.value, o.script_type, o.script_len, ol.spend_tx_key,
               coalesce((ol.spend_tx_key >> 15) = (o.tx_key >> 15), false) AS same_blk,
               CASE WHEN (ol.spend_tx_key >> 15) = (o.tx_key >> 15) THEN ct.fee * 1.0 / ct.vsize END AS child_rate
        FROM '{f['outputs']}' o LEFT JOIN '{f['outputs_link']}' ol USING (tx_key, vout)
        LEFT JOIN t ct ON ct.tx_key = ol.spend_tx_key
        WHERE (o.tx_key & 32767) <> 0 AND o.height BETWEEN {H0} AND {H1}),
    ot AS (
        SELECT tx_key, bool_or(same_blk) AS child_same_blk,
               coalesce(max(child_rate), 0) >= 1.0 AS paying_child_same_blk,
               count(*) FILTER (WHERE script_type = 'op_return') AS n_opret,
               max(script_len) FILTER (WHERE script_type = 'op_return') AS max_opret,
               count(*) FILTER (WHERE script_type = 'p2a') AS n_p2a,
               count(*) FILTER (WHERE script_type <> 'op_return' AND value < {DUST} AND same_blk) AS n_dust_same_blk
        FROM o GROUP BY tx_key)
    SELECT t.height,
        count(*) AS n_tx,
        count(*) FILTER (WHERE version = 3) AS r1_truc,
        count(*) FILTER (WHERE version = 3 AND fee = 0) AS r1_truc_zero_fee,
        count(*) FILTER (WHERE n_p2a > 0) AS r2_p2a_txs,
        coalesce(sum(n_p2a), 0) AS r2_p2a_outs,
        count(*) FILTER (WHERE fee = 0 AND n_dust_same_blk > 0) AS r4_eph_dust,
        count(*) FILTER (WHERE fee >= 0.1 * vsize AND fee < vsize AND NOT paying_child_same_blk) AS r5_sub1,
        count(*) FILTER (WHERE fee >= 0.1 * vsize AND fee < vsize AND NOT child_same_blk) AS r5_sub1_strict,
        count(*) FILTER (WHERE fee >= 0.1 * vsize AND fee < vsize) AS r5_sub1_all,
        count(*) FILTER (WHERE fee > 0 AND fee < 0.1 * vsize AND NOT paying_child_same_blk) AS r5_below01,
        count(*) FILTER (WHERE fee = 0 AND NOT child_same_blk) AS zero_fee_solo,
        count(*) FILTER (WHERE max_opret > 83 OR n_opret > 1) AS r6_opret,
        count(*) FILTER (WHERE max_opret > 83) AS r6_big,
        count(*) FILTER (WHERE n_opret > 1) AS r6_multi,
        count(*) FILTER (WHERE fee = 0 AND paying_child_same_blk) AS r10_zero_fee_parent
    FROM t JOIN ot USING (tx_key)
    GROUP BY t.height ORDER BY t.height"""
    blocks = con.execute(q).df()
    # P2A spends, attributed to the spending block (the spend may sit in a later chunk)
    p2a = con.execute(f"""
        SELECT (ol.spend_tx_key >> 15)::INTEGER AS height, count(*) AS r3_p2a_spends,
               count(DISTINCT ol.spend_tx_key) AS r3_p2a_spend_txs,
               count(*) FILTER (WHERE (ol.spend_tx_key >> 15) = (o.tx_key >> 15)) AS r3_p2a_spends_same_blk
        FROM '{f['outputs']}' o JOIN '{f['outputs_link']}' ol USING (tx_key, vout)
        WHERE o.script_type = 'p2a' AND ol.spend_tx_key IS NOT NULL AND o.height BETWEEN {H0} AND {H1}
        GROUP BY 1""").df()
    return blocks, p2a


def cmd_scan():
    SCAN.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET threads=8")
    for c in range(H0 // 1000, H1 // 1000 + 1):
        out_b, out_p = SCAN / f"blocks_{c}.parquet", SCAN / f"p2a_spends_{c}.parquet"
        if out_b.exists() and out_p.exists():
            continue
        t0 = time.time()
        b, p = scan_chunk(con, c)
        b.to_parquet(out_b, index=False)
        p.to_parquet(out_p, index=False)
        print(f"chunk {c}: {len(b)} blocks, {int(b['n_tx'].sum()):,} txs, {time.time() - t0:.1f}s", flush=True)


def cmd_taproot():
    """R7 baseline: inputs spending P2TR outputs per block, 709,000..715,999 (activation at 709,632)."""
    con = duckdb.connect()
    con.execute("SET threads=8")
    files = [chunk_file("inputs_link", c) for c in range(TAPROOT_H0 // 1000, TAPROOT_H1 // 1000 + 1)]
    df = con.execute(f"""
        SELECT (tx_key >> 15)::INTEGER AS height, count(*) FILTER (WHERE prev_script_type = 'p2tr') AS r7_p2tr_inputs,
               count(DISTINCT tx_key) FILTER (WHERE prev_script_type = 'p2tr') AS r7_p2tr_spend_txs
        FROM read_parquet({files}) GROUP BY 1 ORDER BY 1""").df()
    SCAN.mkdir(parents=True, exist_ok=True)
    df.to_parquet(SCAN / f"taproot_{TAPROOT_H0}_{TAPROOT_H1}.parquet", index=False)
    print(df[df["r7_p2tr_inputs"] > 0].head(10).to_string(index=False))


if __name__ == "__main__":
    {"scan": cmd_scan, "taproot": cmd_taproot}[sys.argv[1]]()

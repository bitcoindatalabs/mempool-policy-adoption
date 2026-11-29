"""
Stage 04: split R6 (OP_RETURN beyond the pre-v30 default) into
  R6a  exactly one OP_RETURN output, script > 83 bytes, push-only after OP_RETURN (admissible before v30 with
       -datacarriersize; v29.0:src/node/mempool_args.cpp:85, v29.0:src/policy/policy.cpp:95,
       v29.0:src/script/solver.cpp:185)
  R6a_nonpush  same but not push-only (non-standard under any setting before v30)
  R6b  two or more OP_RETURN outputs in one transaction (non-standard under any setting before v30:
       v29.0:src/policy/policy.cpp:163-164; -acceptnonstdtxn refused on mainnet v29.0:src/node/mempool_args.cpp:90-92)
Coinbase transactions are excluded. Reads CHAIN_LAKE_DIR/parts/outputs_* only (read-only). About 30 s.

  python3 src/04_opreturn_split.py [H0 H1]     # default 800000 974394
Outputs: data/work/r6_split_txs_<H0>_<H1>.parquet (one row per qualifying tx) and data/work/r6_split_blocks_<H0>_<H1>.parquet
(per block: r6a, r6a_nonpush, r6b, r6b_any_big, r6_sprint = max>83 or n>1).
"""
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import H1 as _H1, PARTS_DIR as PARTS, POOLS_H0, WORK_DIR as DATA  # noqa: E402

H0, H1 = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) == 3 else (POOLS_H0, _H1)


def push_only(script: bytes) -> bool:
    """CScript::IsPushOnly over script[1:] (after OP_RETURN): every opcode <= OP_16 and every push complete."""
    i, n = 1, len(script)
    while i < n:
        op = script[i]
        i += 1
        if op <= 0x4b:
            i += op
        elif op == 0x4c:
            if i + 1 > n:
                return False
            i += 1 + script[i]
        elif op == 0x4d:
            if i + 2 > n:
                return False
            i += 2 + int.from_bytes(script[i:i + 2], "little")
        elif op == 0x4e:
            if i + 4 > n:
                return False
            i += 4 + int.from_bytes(script[i:i + 4], "little")
        elif op > 0x60:
            return False
        if i > n:
            return False
    return True


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET threads=8")
    frames = []
    for c in range(H0 // 1000, H1 // 1000 + 1):
        hits = sorted(PARTS.glob(f"outputs_{c * 1000}_*.parquet"))
        assert len(hits) == 1, (c, hits)
        t0 = time.time()
        df = con.execute(f"""
            WITH o AS (
              SELECT tx_key, height, script_len, CASE WHEN script_len > 83 THEN script END AS sc
              FROM '{hits[0]}' WHERE script_type = 'op_return' AND (tx_key & 32767) <> 0
                AND height BETWEEN {H0} AND {H1})
            SELECT tx_key, any_value(height) AS height, count(*) AS n_opret, max(script_len) AS max_len,
                   sum(script_len) AS total_len, first(sc) FILTER (WHERE sc IS NOT NULL) AS big_script
            FROM o GROUP BY tx_key HAVING count(*) > 1 OR max(script_len) > 83""").df()
        frames.append(df)
        if c % 25 == 0:
            print(f"chunk {c}: {len(df)} txs, {time.time() - t0:.1f}s", flush=True)
    tx = pd.concat(frames, ignore_index=True)
    tx["push_only"] = tx["big_script"].map(lambda s: push_only(bytes(s)) if not pd.isna(s) else None)
    single_big = (tx["n_opret"] == 1) & (tx["max_len"] > 83)
    tx["cls"] = "r6b"
    tx.loc[single_big & (tx["push_only"] == True), "cls"] = "r6a"  # noqa: E712
    tx.loc[single_big & (tx["push_only"] == False), "cls"] = "r6a_nonpush"  # noqa: E712
    tx.drop(columns=["big_script"]).to_parquet(DATA / f"r6_split_txs_{H0}_{H1}.parquet", index=False)
    blk = tx.assign(r6a=tx["cls"] == "r6a", r6a_nonpush=tx["cls"] == "r6a_nonpush", r6b=tx["cls"] == "r6b",
                    r6b_any_big=(tx["cls"] == "r6b") & (tx["max_len"] > 83), r6_sprint=True) \
        .groupby("height")[["r6a", "r6a_nonpush", "r6b", "r6b_any_big", "r6_sprint"]].sum().astype(int).reset_index()
    blk.to_parquet(DATA / f"r6_split_blocks_{H0}_{H1}.parquet", index=False)
    print(tx["cls"].value_counts().to_dict(), "blocks with any:", len(blk))


if __name__ == "__main__":
    main()

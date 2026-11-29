"""
Stage 01: block -> mining pool unit and template family.

  python3 src/01_pool_attribution.py                           # blocks 800,000..974,394 (the main window)
  python3 src/01_pool_attribution.py 300000 420000             # the 2015 test (R9)
  python3 src/01_pool_attribution.py [H0 H1] --verify          # also re-resolve the range from the chain lake

Attribution: unified pool resolver (`scripts/pool_resolver.py`), frozen per block in
POOL_ATTRIBUTION (config.py: path, md5, pools-repo commit, registry version). Per block it takes, in order:
  1. a specific coinbase tag or mempool regex (longest match), unless a known payout address of another pool is
     paid, in which case 2. the payout address wins (tag = sub-account or proxy name), except for pools that pay
     miners in the coinbase (OCEAN, Eligius, ckpool.org, solo pools);
  3. the frozen jlopp label (<= 869,305); 4. a generic pool-software tag ('ckpool', 'BTCPool'); 5. unknown.
Registry: bitcoin-data/mining-pools `generated` + mempool/mining-pools `pools-v2.json` + a cited supplement, all
pinned (data/pool_attribution_source.json); the registry is frozen in data/pools_enriched.json.

Units: the unit is the resolver's slug, except that a block resolved only by a generic software tag (rule 4)
gets the unit 'unknown' (unit_reason 'software_tag_only'): the tag names software that many operators run, not an
operator. 'unknown' is never an estimator unit; its blocks stay in every denominator.

--verify re-runs the resolver over the range from the chain lake (coinbase scriptSig + non-OP_RETURN coinbase output
scripts in vout order, as bitcoin-mining-pools' extract_coinbase.py) with the frozen registry and POOLS_REPO's
resolver at POOLS_REPO_COMMIT, and counts blocks whose slug, method or tag differ from the frozen file.

Template family (who builds the block template), from 0xB10C's published work, not from the chain (config.py):
  antpool_friends   mainnet.observer's "AntPool & friends" list (build 2026-09-22); membership is "assumed";
  antpool_core      the pools with direct template evidence in b10c.me observations 12 and 14;
  every other pool  its own family. F2Pool is explicitly not in the group.

Output: data/work/blocks_pools_<H0>_<H1>.parquet
  height, time (unix), pool_slug (the unit), resolver_slug, method (tag | regex | payout | jlopp | unknown),
  unit_reason (pool | software_tag_only | no_evidence), coinbase_tag, jlopp_slug, template_family,
  template_family_core
and data/pool_attribution_<H0>_<H1>.json (pins, coverage, unknowns by reason, agreement with jlopp, verify result).
Seconds (minutes with --verify); reads POOL_ATTRIBUTION (and CHAIN_LAKE_DIR/parts with --verify).
"""

import hashlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (ANTPOOL_CORE, ANTPOOL_FRIENDS, DATA_DIR, FROZEN_BDL063_ATTRIBUTION, H1 as _H1,  # noqa: E402
                    MINING_LAKE_DIR, PAPER_ROOT, PARTS_DIR, POOL_SOURCES, POOLS_DATA_COMMIT, POOLS_DATA_REPO,
                    POOLS_ENRICHED, POOLS_ENRICHED_MD5, POOLS_H0, POOLS_REGISTRY_VERSION, POOLS_YEAR_MD5S,
                    UNKNOWN, WORK_DIR, pools_file)

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
VERIFY = "--verify" in sys.argv
H0, H1 = (int(ARGS[0]), int(ARGS[1])) if len(ARGS) == 2 else (POOLS_H0, _H1)
JLOPP_MAX = 869_305


def rel(p: Path) -> str:
    try:
        return str(Path(p).resolve().relative_to(PAPER_ROOT))
    except ValueError:
        return str(p)


def md5(p: Path) -> str:
    return hashlib.md5(Path(p).read_bytes()).hexdigest()


def load_registry() -> dict:
    got = md5(POOLS_ENRICHED)
    assert got == POOLS_ENRICHED_MD5, f"{POOLS_ENRICHED}: md5 {got} != pinned {POOLS_ENRICHED_MD5}"
    reg = json.loads(POOLS_ENRICHED.read_text())
    assert reg["registry_version"] == POOLS_REGISTRY_VERSION, reg["registry_version"]
    return reg


def _git_bytes(rel_path: str) -> bytes:
    subprocess.run(["git", "-C", str(POOLS_DATA_REPO), "cat-file", "-e", f"{POOLS_DATA_COMMIT}^{{commit}}"], check=True)
    return subprocess.run(
        ["git", "-C", str(POOLS_DATA_REPO), "show", f"{POOLS_DATA_COMMIT}:{rel_path}"],
        check=True, capture_output=True,
    ).stdout


def load_pinned_attribution(h0: int, h1: int) -> tuple[pd.DataFrame, dict[int, str]]:
    """Read yearly attribution Parquets from POOLS_DATA_COMMIT, verify MD5s, and filter to h0..h1."""
    frames, used_md5s = [], {}
    for yr in sorted(POOLS_YEAR_MD5S):
        rel_path = f"attribution/blocks_{yr}.parquet"
        raw = _git_bytes(rel_path)
        got_md5 = hashlib.md5(raw).hexdigest()
        assert got_md5 == POOLS_YEAR_MD5S[yr], f"{POOLS_DATA_COMMIT}:{rel_path} md5 {got_md5} != {POOLS_YEAR_MD5S[yr]}"
        meta = pq.read_schema(io.BytesIO(raw)).metadata or {}
        assert meta.get(b"registry_version", b"").decode() == POOLS_REGISTRY_VERSION
        t = pq.read_table(
            io.BytesIO(raw),
            columns=["height", "time", "pool_slug", "method", "coinbase_tag", "jlopp_slug", "pool", "host_pool"],
        ).to_pandas()
        sub = t[(t["height"] >= h0) & (t["height"] <= h1)]
        if not sub.empty:
            frames.append(sub)
            used_md5s[yr] = got_md5
    df = pd.concat(frames, ignore_index=True).sort_values("height").reset_index(drop=True)
    return df, used_md5s


def verify(df: pd.DataFrame, reg: dict) -> dict:
    """Re-resolve H0..H1 from the chain lake with the pinned commit's resolver and compare with pinned attribution."""
    import duckdb
    with tempfile.TemporaryDirectory(prefix="p05_verify_") as td:
        tdir = Path(td)
        for rel_p in ("scripts/paths.py", "scripts/build_pools_lookup.py", "scripts/pool_facts.py",
                      "scripts/pool_resolver.py", "scripts/resolve_blocks.py",
                      "status/cooccurrence_scripts.json"):
            dst = tdir / rel_p
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(_git_bytes(rel_p))
        sys.path.insert(0, str(tdir / "scripts"))
        from pool_resolver import PoolResolver  # noqa: E402
        from resolve_blocks import load_jlopp  # noqa: E402
        cooc_table = {e["script"]: e["pool"] for e in json.loads(
            (tdir / "status/cooccurrence_scripts.json").read_text(encoding="utf-8")).get("scripts", [])}
        res = PoolResolver(reg, cooccurrence=cooc_table)
        lo, hi = H0 // 1000, H1 // 1000
        bfiles = sorted(str(p) for p in PARTS_DIR.glob("blocks_*.parquet") if lo <= int(p.name.split("_")[1]) // 1000 <= hi)
        ofiles = [f.replace("/blocks_", "/outputs_") for f in bfiles]
        con = duckdb.connect()
        con.execute("SET threads=6")
        cb = con.execute(f"""
            WITH b AS (SELECT height, coinbase_scriptsig AS sig FROM read_parquet({bfiles}) WHERE height BETWEEN {H0} AND {H1}),
                 o AS (SELECT height, list(script ORDER BY vout) AS pay FROM read_parquet({ofiles})
                       WHERE tx_key = (CAST(height AS BIGINT) << 15) AND height BETWEEN {H0} AND {H1}
                         AND script IS NOT NULL AND octet_length(script) > 0 AND script_type <> 'op_return'
                       GROUP BY height)
            SELECT b.height, b.sig, coalesce(o.pay, []::BLOB[]) AS pay FROM b LEFT JOIN o USING (height) ORDER BY 1""").df()
        assert len(cb) == H1 - H0 + 1
        jl = load_jlopp(MINING_LAKE_DIR / "blocks.csv")
        rows = []
        for h, sig, pay in zip(cb["height"], cb["sig"], cb["pay"]):
            j = jl.get(int(h)) if h <= JLOPP_MAX else None
            a = res.resolve(bytes(sig or b""), [bytes(x) for x in pay], j if isinstance(j, str) else None)
            rows.append((int(h), a.slug, a.method, a.tag))
    v = pd.DataFrame(rows, columns=["height", "v_slug", "v_method", "v_tag"]).merge(
        df[["height", "resolver_slug", "method", "coinbase_tag"]], on="height")
    diff = v[(v["v_slug"] != v["resolver_slug"]) | (v["v_method"] != v["method"]) |
             (v["v_tag"].fillna("") != v["coinbase_tag"].fillna(""))]
    out = {"pools_data_commit": POOLS_DATA_COMMIT, "blocks": len(v), "blocks_differing": len(diff),
           "examples": diff.head(5).to_dict(orient="records")}
    if FROZEN_BDL063_ATTRIBUTION.exists():
        b63 = pd.read_parquet(FROZEN_BDL063_ATTRIBUTION, columns=["height", "host_pool", "method", "coinbase_tag"])
        b63 = b63[(b63["height"] >= H0) & (b63["height"] <= H1)]
        m63 = b63.merge(df[["height", "resolver_slug", "method", "coinbase_tag"]], on="height")
        d63 = m63[(m63["host_pool"] != m63["resolver_slug"]) | (m63["method_x"] != m63["method_y"]) |
                  (m63["coinbase_tag_x"].fillna("") != m63["coinbase_tag_y"].fillna(""))]
        out["bdl063_blocks_differing"] = len(d63)
    return out


def main() -> int:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    reg = load_registry()
    src = json.loads(POOL_SOURCES.read_text())
    assert src["pools_data_commit"] == POOLS_DATA_COMMIT
    generic_tags, generic_slugs = set(reg.get("generic_tags", [])), set(reg.get("generic_slugs", []))

    a, used_year_md5s = load_pinned_attribution(H0, H1)
    col = "host_pool" if "host_pool" in a.columns else "pool_slug"
    df = a.rename(columns={col: "resolver_slug"}).copy()
    assert len(df) == H1 - H0 + 1 and df["height"].is_unique
    df["height"] = df["height"].astype("int64")
    software = df["coinbase_tag"].isin(generic_tags) | df["resolver_slug"].isin(generic_slugs) | (df["method"] == "generic")
    df["unit_reason"] = "pool"
    df.loc[software, "unit_reason"] = "software_tag_only"
    df.loc[df["resolver_slug"] == UNKNOWN, "unit_reason"] = "no_evidence"
    df["pool_slug"] = df["resolver_slug"].where(df["unit_reason"] == "pool", UNKNOWN)
    df["template_family"] = df["pool_slug"].where(~df["pool_slug"].isin(ANTPOOL_FRIENDS), "antpool_friends")
    df["template_family_core"] = df["pool_slug"].where(~df["pool_slug"].isin(ANTPOOL_CORE), "antpool_core")
    df = df[["height", "time", "pool_slug", "resolver_slug", "method", "unit_reason", "coinbase_tag", "jlopp_slug",
             "template_family", "template_family_core"]]
    df.to_parquet(pools_file(H0, H1), index=False)

    # ---- pins and checks -----------------------------------------------------------------------------------------
    checks: dict = {"attribution": {"source": f"mining-pools-data@{POOLS_DATA_COMMIT[:7]} (attribution/blocks_<year>.parquet)",
                                    "pools_data_commit": POOLS_DATA_COMMIT,
                                    "year_md5s": {str(k): v for k, v in used_year_md5s.items()},
                                    "registry": rel(POOLS_ENRICHED), "registry_md5": POOLS_ENRICHED_MD5,
                                    "registry_version": reg["registry_version"],
                                    "resolver_version": reg.get("resolver_version"),
                                    "sources": {k: {kk: v.get(kk) for kk in ("repo", "branch", "sha", "file", "md5")
                                                    if v.get(kk)} for k, v in src["sources"].items()},
                                    "jlopp": src["jlopp"]},
                    "generic_tags": sorted(generic_tags), "generic_slugs": sorted(generic_slugs)}

    def cov(lo, hi):
        d = df[(df["height"] >= lo) & (df["height"] <= hi)]
        unk = d[d["pool_slug"] == UNKNOWN]
        return {"blocks": len(d), "unknown": len(unk), "resolved_share": round(1 - len(unk) / len(d), 5),
                "unknown_by_reason": unk["unit_reason"].value_counts().to_dict(),
                "software_tag_only_by_tag": unk.loc[unk["unit_reason"] == "software_tag_only", "coinbase_tag"]
                .value_counts().to_dict(),
                "resolved_share_min_10000_bucket": round(float(
                    (d["pool_slug"] != UNKNOWN).groupby((d["height"] - lo) // 10000).mean().min()), 5),
                "by_method": d["method"].value_counts().to_dict(),
                "resolved_by_method": d.loc[d["pool_slug"] != UNKNOWN, "method"].value_counts().to_dict()}
    spans = [(H0, H1)] + [(lo, H1) for lo in (850000, 949460) if H0 < lo < H1]
    checks["coverage"] = {f"{lo}-{hi}": cov(lo, hi) for lo, hi in spans}
    present = set(df["pool_slug"])
    checks["antpool_friends_slugs_seen"] = sorted(ANTPOOL_FRIENDS & present)
    checks["antpool_friends_slugs_never_seen"] = sorted(ANTPOOL_FRIENDS - present)
    last_year = df[df["height"] > H1 - 52560]
    checks["share_last_52560_blocks_top15"] = last_year["pool_slug"].value_counts(normalize=True).round(4).head(15).to_dict()
    checks["antpool_friends_share_last_52560_blocks"] = round(float((last_year["template_family"] ==
                                                                    "antpool_friends").mean()), 4)
    # agreement with the frozen jlopp labels (mempool.space's), where they exist and both sides name a pool
    j = df[(df["height"] <= JLOPP_MAX) & df["jlopp_slug"].notna()]
    if len(j):
        both = j[(j["pool_slug"] != UNKNOWN) & (j["jlopp_slug"] != UNKNOWN)]
        dis = both[both["pool_slug"] != both["jlopp_slug"]]
        checks["jlopp_agreement"] = {
            "blocks": len(j), "both_known": len(both), "agree_share": round(1 - len(dis) / max(len(both), 1), 5),
            "top_disagreements": dis.groupby(["jlopp_slug", "pool_slug"]).size().sort_values(ascending=False)
            .head(12).rename("n").reset_index().to_dict(orient="records"),
            "we_unknown_jlopp_known": int(((j["pool_slug"] == UNKNOWN) & (j["jlopp_slug"] != UNKNOWN)).sum()),
            "we_known_jlopp_unknown": int(((j["pool_slug"] != UNKNOWN) & (j["jlopp_slug"] == UNKNOWN)).sum())}
    out_json = DATA_DIR / f"pool_attribution_{H0}_{H1}.json"
    if VERIFY:
        checks["verify_from_chain_lake"] = verify(df, reg)
    elif out_json.exists():      # keep the last verify result if the inputs it checked are unchanged
        prev = json.loads(out_json.read_text())
        old = prev.get("verify_from_chain_lake")
        if old and old.get("pools_data_commit") == POOLS_DATA_COMMIT and prev.get("attribution", {}).get("year_md5s") == checks["attribution"]["year_md5s"]:
            checks["verify_from_chain_lake"] = old
    out_json.write_text(json.dumps(checks, indent=1, default=str) + "\n")
    print(json.dumps({k: {kk: v[kk] for kk in ("blocks", "unknown", "resolved_share", "unknown_by_reason")}
                      for k, v in checks["coverage"].items()}, default=str))
    if "verify_from_chain_lake" in checks:
        print("verify:", {k: v for k, v in checks["verify_from_chain_lake"].items() if k != "examples"})
    return 0


if __name__ == "__main__":
    sys.exit(main())

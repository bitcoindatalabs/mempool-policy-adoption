"""
Paths and frozen parameters shared by the pipeline stages of paper 05 (miner adoption of Bitcoin Core relay policy).

Every input path comes from the environment, with defaults for the author's server:
  CHAIN_LAKE_DIR         the chain lake (parts/ + linked/ parquet, 1,000-block chunks), read-only
  BITCOIN_REPO           a clone of bitcoin/bitcoin with its release tags (read with `git show <tag>:<path>` only)
  MINING_POOLS_DATA_DIR  public mining-pools-data repo (or clone) holding POOLS_DATA_COMMIT (local until pushed)
  POOLS_ENRICHED_JSON    pool registry that attribution was resolved with; default: the frozen copy in data/
  MINING_LAKE_DIR        the author's private mining lake (provides frozen blocks.csv for `01_pool_attribution.py --verify`)

Outputs: data/*.json (small aggregates, committed), data/work/ (scan cache and per-block tables, not committed),
paper/numbers.tex.
"""

import os
from pathlib import Path

# --- paths ---------------------------------------------------------------------------------------------------------
SRC_DIR = Path(__file__).resolve().parent
PAPER_ROOT = SRC_DIR.parent
PAPER_DIR = PAPER_ROOT / "paper"
FIGURES_DIR = PAPER_DIR / "figures"
TABLES_DIR = PAPER_DIR / "tables"
DATA_DIR = PAPER_ROOT / "data"            # *.json aggregates are released; everything else is ignored by git
INPUTS_DIR = DATA_DIR                     # frozen small inputs (pool definitions: pools_*.json), committed
WORK_DIR = DATA_DIR / "work"              # scan cache and per-block tables (not committed)
SCAN_DIR = WORK_DIR / "scan"

CHAIN_LAKE_DIR = Path(os.environ.get("CHAIN_LAKE_DIR", "/data/bitcoin/data/chain"))
PARTS_DIR = CHAIN_LAKE_DIR / "parts"
LINKED_DIR = CHAIN_LAKE_DIR / "linked"
BITCOIN_REPO = Path(os.environ.get("BITCOIN_REPO", "bitcoin"))
# Bitcoin Knots source, for its version -> default relay rules (stage 02b; read with `git show <tag>:<path>` only)
KNOTS_REPO = Path(os.environ.get("KNOTS_REPO", "bitcoinknots"))
KNOTS_URL = "https://github.com/bitcoinknots/bitcoin"
# Node versions: the frozen KIT DSN extract cut by stage 00. Stage 08b reads only this folder and checks both md5s before every run.
NODES_LAKE_DIR = Path(os.environ.get("NODES_LAKE_DIR", "/data/bitcoin/data/nodes"))
NODE_EXTRACT_NAME = "paper05_node_adoption"
NODE_EXTRACT_VERSION = "895106f6b7a998bb"       # dataset_version of daily/node_versions_daily.parquet when cut
NODE_EXTRACT_DIR = Path(os.environ.get("NODE_EXTRACT_DIR",
                                       NODES_LAKE_DIR / "extracts" / f"{NODE_EXTRACT_NAME}_{NODE_EXTRACT_VERSION}"))
NODE_EXTRACT_MD5 = {"kit_versions_daily.parquet": "0bc16694e3dc96b7fb73c5c4e5ed46af",
                    "kit_node_groups_daily.parquet": "12bc904ee74c9eefe25ee1cab765d08e"}
NODE_EXTRACT_DATA_DATE = "2026-11-15"             # newest KIT snapshot date in the extract
# Pool attribution: read directly from the pinned commit of
# `mining-pools-data` (pushed to `main` at `59dc205`), using `host_pool` (the pool that built the block
# and was paid; sub-pools count toward their host).
POOLS_DATA_REPO = Path(os.environ.get("MINING_POOLS_DATA_DIR", "mining-pools-data"))
POOLS_DATA_COMMIT = "59dc20540b328e4c329c858ed213776cc6543cb2"  # mining-pools-data main@59dc205
POOLS_REPO = POOLS_DATA_REPO
POOLS_REPO_COMMIT = POOLS_DATA_COMMIT
POOLS_REGISTRY_VERSION = "5fed73568dacbed3"
POOLS_ENRICHED = Path(os.environ.get("POOLS_ENRICHED_JSON", INPUTS_DIR / "pools_enriched.json"))
POOLS_ENRICHED_MD5 = "4d261ec50634ae801528ad97f64642bd"         # = POOLS_DATA_COMMIT:registry/pools_enriched.json
POOLS_YEAR_MD5S = {
    2009: "a1b39411474c462918fd0bce84fd8ce6",
    2010: "42b8e8334bded12c3c919727f80fbfbd",
    2011: "e3aeeb52b4ced73362bbcde6779e8c69",
    2012: "57d74c238a788f0773bfd413bdfac18c",
    2013: "fe418be1d049ce6d8b5371d978fc61eb",
    2014: "e37aa2baa5bac899042e412a70a9e36f",
    2015: "00db49758bfe684bae04969f58403289",
    2016: "ebf929d6e786d09fc362cb295f42524a",
    2017: "fadcb776943f9f7c9bdc28f53f54b8d3",
    2018: "5333fbfaa92f09c69b68382ef6baf66d",
    2019: "88d64aaec34e5c88265fe9600f437395",
    2020: "d5da7384cee3b4b0b081edd017c64b72",
    2021: "ed5412fc1a1c1b923aa653f147096d1d",
    2022: "b985a008b5643c390005873b280dea95",
    2023: "9c7694c9614dbc90113449d5212545cf",
    2024: "ba53497374efd85d1b39357037ed83c9",
    2025: "ef19a2aacbb2b8b1f1d9d1f3c5e46edf",
    2026: "8b30a6fb3bea61f9113fd08e1409cf4a",
}
MINING_LAKE_DIR = Path(os.environ.get("MINING_LAKE_DIR", "/data/bitcoin/data/mining"))
FROZEN_BDL063_ATTRIBUTION = Path(os.environ.get("ATTRIBUTION_PARQUET", "data/block_pool_attribution.parquet"))
POOL_SOURCES = INPUTS_DIR / "pool_attribution_source.json"
# Units: a block whose only evidence is a pool-*software* tag (registry generic_tags: bare 'ckpool', 'BTCPool')
# names no operator, so its unit is 'unknown'. 'unknown' is never a unit of the estimator; its blocks stay in every
# denominator (counted as not adopted), and stage 06/07 report the bound with them counted as adopted.
UNKNOWN = "unknown"

# --- windows -------------------------------------------------------------------------------------------------------
# The chain lake is validated (spends linked) through block 974,394 (2026-11-03). The estimator runs on
# 850,000..974,394 (2024-06-29 on); pools and the OP_RETURN split start at 800,000 so 2024 behaviour before v30 is
# visible. The 2015 test (R9) uses 300,000..420,000.
H0, H1 = 850_000, 974_394
POOLS_H0 = 800_000
R9_H0, R9_H1 = 300_000, 420_000
TAPROOT_H0, TAPROOT_H1 = 709_000, 715_999      # R7 baseline scan (activation at 709,632)
TAPROOT_ACTIVATION = 709_632


def pools_file(h0: int = POOLS_H0, h1: int = H1) -> Path:
    return WORK_DIR / f"blocks_pools_{h0}_{h1}.parquet"


def chunk_file(kind: str, c: int) -> str:
    """The chain-lake file of `kind` (txs, outputs, inputs, blocks, txs_link, outputs_link, inputs_link) for chunk c."""
    d = LINKED_DIR if kind.endswith("_link") else PARTS_DIR
    hits = sorted(d.glob(f"{kind}_{c * 1000}_*.parquet"))
    assert len(hits) == 1, (kind, c, hits)
    return str(hits[0])


# --- the frozen estimator (frozen 2026-11-11 before any run) -------------------------------------------------------
# Relative regime rule: a pool is in regime for rule r from the first window of its next W blocks in which >= K blocks
# carry >= m qualifying transactions and its carrying share is >= s times that of the other pools over the same
# heights padded by REF_PAD blocks each side. Dated at the first carrying block of that window (logged deviation 1).
HIGH_VOLUME = {"R5_SUB_1_SAT_VB"}
FROZEN = {"high_volume": dict(m=100, W=20, s=0.5, K=3, ref="relative"),
          "rare": dict(m=1, W=50, s=0.5, K=3, ref="relative")}
REF_PAD = 504
DATE_AT_FIRST_CARRYING = True
GRID_W, GRID_S = (10, 20, 50), (0.3, 0.5, 0.7)
GRID_M = {"high_volume": (10, 100, 500), "rare": (1, 2, 3)}
SUST_BLOCKS, SUST_TXS = 3, 5           # "first evidence" (the sprint spec rule)
OPP_WIN = 1008                         # opportunity test: other pools within +-1,008 blocks
HASH_WIN = 4320                        # block share over the trailing 4,320 blocks stands in for hashrate
MIN_BLOCKS_UNIT = 100                  # pools with fewer blocks in the window are listed, not used in curves
V30_DATE = "2025-10-09"                # v30.0 tag date: setting-vs-code test reads adopted shares on this day
RUNES_BURST_H0 = 956295                # start of high-volume Alkanes/runestone P2A mint chains (2026-07-02 UTC)

# Rules measured, with their per-block column. R2 (P2A creation) is not a tracer; R7 is the taproot baseline; R8
# (full-RBF) is not observable on-chain. R3 is measured on spends outside the 2026 runestone chains;
# the unfiltered series is kept as a variant as an unfiltered reference.
RULES = {"R1_TRUC_V3": "r1_truc", "R3_P2A_SPEND": "r3_l2", "R4_EPHEMERAL_DUST": "r4_eph_dust",
         "R5_SUB_1_SAT_VB": "r5_sub1", "R6_OP_RETURN_UNCAPPED": "r6_opret", "R6A_OP_RETURN_SINGLE_BIG": "r6a",
         "R6B_OP_RETURN_MULTI": "r6b", "R10_ZERO_FEE_PARENT_1P1C": "r10_zero_fee_parent",
         "R3_P2A_SPEND_UNFILTERED": "r3_p2a_spend_txs"}
REGISTRY_ID = {"R3_P2A_SPEND_UNFILTERED": "R3_P2A_SPEND"}     # rules that share a registry entry

# Template families (pool-level results are primary; the family is a hypothesis tested by behaviour). From
# mainnet.observer's "AntPool & friends" page (build 2026-09-22) and b10c.me observations 12 and 14.
ANTPOOL_FRIENDS = {"antpool", "poolin", "braiinspool", "ultimuspool", "binancepool", "secpool", "sigmapool",
                   "rawpool", "luxor", "cloverpool", "btccom", "miningsquared"}
ANTPOOL_CORE = {"antpool", "poolin", "btccom", "cloverpool", "braiinspool", "ultimuspool", "binancepool"}

# Canonical display names for tables and figures (TrustPool -> ViaBTC, BTC.com -> CloverPool, UUID Miner).
POOL_LABELS = {
    "foundryusa": "Foundry USA", "antpool": "AntPool", "viabtc": "ViaBTC", "f2pool": "F2Pool",
    "spiderpool": "SpiderPool", "marapool": "MARA Pool", "secpool": "SECPOOL", "luxor": "Luxor",
    "binancepool": "Binance Pool", "braiinspool": "Braiins Pool", "sbicrypto": "SBI Crypto",
    "oceanxyz": "OCEAN", "cloverpool": "CloverPool", "whitepool": "WhitePool",
    "ultimuspool": "Ultimus Pool", "miningsquared": "Mining Squared", "poolin": "Poolin",
    "carbonnegative": "Carbon Negative", "uuidminer": "UUID Miner", "nicehash": "NiceHash",
    "innopolistech": "Innopolis Tech", "gdpool": "GDPOOL",
}


def pool_label(slug: str) -> str:
    return POOL_LABELS.get(slug, slug)


RANDOM_SEED = 42

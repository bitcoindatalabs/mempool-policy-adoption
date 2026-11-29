"""
Stage 09: every number quoted in the text, as LaTeX macros, recomputed from the stage outputs. Also the thesis
table (paper/tables/table_thesis.tex).

Reads data/{results,policy_registry,p2a_filter,r9_2015,validation,pool_attribution_800000_974394}.json (and
data/node_adoption.json from stage 08b when present, for the Node* macros) and writes
  data/supporting_numbers.json   name -> value (as printed)
  paper/numbers.tex              one \\newcommand per number
  paper/tables/table_thesis.tex  one row per rule: setting or code, T50, days to Core's three dates, T80, share at end

Usage:  python3 src/09_numbers.py
"""

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (ANTPOOL_FRIENDS, DATA_DIR, FROZEN, GRID_M, GRID_S, GRID_W, H0, H1, HASH_WIN,  # noqa: E402
                    MIN_BLOCKS_UNIT, OPP_WIN, PAPER_DIR, POOLS_H0, POOLS_REPO_COMMIT, R9_H0, R9_H1, REF_PAD, TABLES_DIR,
                    V30_DATE, pool_label, pools_file)

# rule id -> macro prefix (letters only), table label
PREFIX = {"R1_TRUC_V3": ("Truc", "TRUC (version 3)"), "R10_ZERO_FEE_PARENT_1P1C": ("OnePc", "1p1c package"),
          "R3_P2A_SPEND": ("Pta", "P2A spend"), "R4_EPHEMERAL_DUST": ("EphDust", "Ephemeral dust"),
          "R5_SUB_1_SAT_VB": ("SubOne", "Sub-1 sat/vB"), "R6_OP_RETURN_UNCAPPED": ("OpRet", "OP\\_RETURN, all"),
          "R6A_OP_RETURN_SINGLE_BIG": ("OpRetOne", "One OP\\_RETURN $>$ 83 B"),
          "R6B_OP_RETURN_MULTI": ("OpRetMany", "Several OP\\_RETURNs"),
          "R3_P2A_SPEND_UNFILTERED": ("PtaAll", "P2A spend, unfiltered")}
TABLE_ORDER = ["R5_SUB_1_SAT_VB", "R6A_OP_RETURN_SINGLE_BIG", "R6B_OP_RETURN_MULTI", "R1_TRUC_V3",
               "R10_ZERO_FEE_PARENT_1P1C", "R4_EPHEMERAL_DUST", "R3_P2A_SPEND"]
CODE_RULES = ["R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C", "R4_EPHEMERAL_DUST", "R3_P2A_SPEND"]
SOC_LABEL = {"setting": "setting", "code": "code", "code_pattern_settable": "code$^\\ast$", "mixed": "mixed"}


def load(name: str):
    return json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8"))


def num(x) -> str:
    return f"{int(round(x)):,}".replace(",", "{,}")


def pct(x, nd: int = 1) -> str:
    return f"{100 * x:.{nd}f}"


def signed(d: int) -> str:
    return f"$+${d}" if d > 0 else (f"$-${-d}" if d < 0 else "0")


def long_date(d: str) -> str:
    t = pd.Timestamp(d)
    return f"{t.day}~{t:%B}~{t.year}"


# --- relay nodes (stage 08b): new macros only, all prefixed "Node" ---------------------------------------------
NODE_PREFIX = {"R1_TRUC_V3": "Truc", "R3_P2A_SPEND": "Pta", "R4_EPHEMERAL_DUST": "EphDust",
               "R5_SUB_1_SAT_VB": "SubOne", "R6A_OP_RETURN_SINGLE_BIG": "OpRetOne", "R6B_OP_RETURN_MULTI": "OpRetMany",
               "R10_ZERO_FEE_PARENT_1P1C": "OnePc", "R7_TAPROOT_SPEND": "Taproot", "R8_FULL_RBF_DEFAULT": "FullRbf"}
NODE_WAVE = ["R5_SUB_1_SAT_VB", "R6A_OP_RETURN_SINGLE_BIG", "R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C",
             "R4_EPHEMERAL_DUST", "R3_P2A_SPEND"]


def node_numbers() -> dict:
    nd = load("node_adoption")
    M = {}
    ex = nd["extract"]
    M["NodeDataEndDate"] = long_date(nd["data_date"])
    M["NodeFirstDate"] = long_date(ex["data_dates"]["first"])
    M["NodeDays"] = num(ex["data_dates"]["days"])
    M["NodeExtractVersion"] = ex["dataset_version"]
    nvar = len(nd["rules"]["R1_TRUC_V3"]["variants"])
    M["NodeVariants"] = num(nvar)
    for rid, P in NODE_PREFIX.items():
        r = nd["rules"][rid]
        t50, t80 = r["node"]["T50"], r["node"]["T80"]
        M[f"Node{P}TFiftyDate"] = long_date(t50["date"]) if t50 else "not reached"
        M[f"Node{P}TEightyDate"] = long_date(t80["date"]) if t80 else "not reached"
        if t50:
            M[f"Node{P}DCore"] = num(t50["d_core"])
            if t50["d_hash_T50"] is not None:
                M[f"Node{P}DHash"] = signed(t50["d_hash_T50"])
                M[f"Node{P}DHashAbs"] = num(abs(t50["d_hash_T50"]))
        M[f"Node{P}EndPct"] = pct(r["node"]["share_end"], 0)
        M[f"Node{P}VariantsTFifty"] = num(r["variants_with_T50"])
        if r["node_T50_range_all_variants"]:
            M[f"Node{P}RangeFirst"] = long_date(r["node_T50_range_all_variants"][0])
            M[f"Node{P}RangeLast"] = long_date(r["node_T50_range_all_variants"][1])
        at = r["share_at"]
        if at.get("hash_T50"):
            M[f"Node{P}AtHashPct"] = pct(at["hash_T50"]["share"], 0)
            M[f"Node{P}AtHashWithFleetPct"] = pct(at["hash_T50_with_fleet"]["share"], 0)
        M[f"Node{P}CoreRelease"] = r["core_first_release"]["tag"]
        if r["knots_first_release"]:
            M[f"Node{P}KnotsRelease"] = r["knots_first_release"]["tag"].replace("_", "\\_")
    # sub-1: KIT has no snapshot on the hashrate T50 day (gap 2025-07-15..07-28); the last snapshot before it is used
    M["NodeSubOneAtHashSnapDate"] = long_date(nd["rules"]["R5_SUB_1_SAT_VB"]["share_at"]["hash_T50"]["date"])
    # OP_RETURN rules share one node series (Core >= v30.0); the paper quotes R6a
    first = [rid for rid in NODE_WAVE if nd["rules"][rid]["node"]["T50"] is None
             or nd["rules"][rid]["node"]["T50"]["d_hash_T50"] > 0]
    M["NodeRulesMinersFirst"] = num(len(first))
    M["NodeRulesWave"] = num(len(NODE_WAVE))
    shares = [nd["rules"][rid]["share_at"]["hash_T50"]["share"] for rid in first]
    M["NodeMinersFirstShareMaxPct"] = pct(max(shares), 0)
    M["NodeMinersFirstShareMinPct"] = pct(min(shares), 0)
    rest = [nd["rules"][rid]["share_at"]["hash_T50"]["share"] for rid in first if rid != "R5_SUB_1_SAT_VB"]
    M["NodeMinersFirstOtherMinPct"] = pct(min(rest), 0)
    M["NodeMinersFirstOtherMaxPct"] = pct(max(rest), 0)
    M["NodeMinersFirstOtherCount"] = num(len(rest))
    # Knots (OP_RETURN dissent at node level)
    ka = nd["knots"]["at"]
    M["NodeKnotsAtVthirtyPct"] = pct(ka["v30_tag"]["of_with_ua__ex_fleet"]["share"], 1)
    M["NodeKnotsAtOpRetHashPct"] = pct(ka["hash_R6_T50"]["of_with_ua__ex_fleet"]["share"], 1)
    M["NodeKnotsEndPct"] = pct(ka["data_end"]["of_with_ua__ex_fleet"]["share"], 1)
    M["NodeKnotsEndWithFleetPct"] = pct(ka["data_end"]["of_with_ua__with_fleet"]["share"], 1)
    M["NodeKnotsMaxPct"] = pct(ka["max_since_2024_ex_fleet"]["share"], 1)
    M["NodeKnotsMaxDate"] = long_date(ka["max_since_2024_ex_fleet"]["date"])
    M["NodeKnotsMaxWithFleetPct"] = pct(ka["max_since_2024_with_fleet"]["share"], 1)
    M["NodeKnotsMaxWithFleetDate"] = long_date(ka["max_since_2024_with_fleet"]["date"])
    M["NodeNotRelayOpRetAtHashPct"] = pct(ka["hash_R6_T50"]["not_relaying_r6_of_mapped__ex_fleet"]["share"], 0)
    M["NodeNotRelayOpRetEndPct"] = pct(ka["data_end"]["not_relaying_r6_of_mapped__ex_fleet"]["share"], 0)
    # full-RBF (R8) node side and service bit 26
    ra = nd["r8"]["at"]
    M["NodeBitTwentySixAtCore"] = num(ra["core_v28"]["ex_fleet"]["bit26"])
    M["NodeBitTwentySixMax"] = num(ra["bit26_max_since_2022"]["nodes"])
    M["NodeBitTwentySixMaxDate"] = long_date(ra["bit26_max_since_2022"]["date"])
    ser = nd["r8"]["series"]
    i = ser["dates"].index(ra["bit26_max_since_2022"]["date"])
    M["NodeBitTwentySixMaxKnotsPct"] = pct(ser["bit26_knots"][i] / ser["bit26_all"][i], 0)
    M["NodeBitTwentySixEnd"] = num(ra["data_end"]["ex_fleet"]["bit26"])
    M["NodeBitTwentySixEndKnots"] = num(ra["data_end"]["ex_fleet"]["bit26_knots"])
    M["NodeFullRbfAtCorePct"] = pct(ra["core_v28"]["ex_fleet"]["relay_share_mapped"], 1)
    # taproot baseline
    tp = nd["rules"]["R7_TAPROOT_SPEND"]["share_at"]
    M["NodeTaprootAtActivationPct"] = pct(tp["hash_activation"]["share"], 0)
    M["NodeTaprootAtActivationWithFleetPct"] = pct(tp["hash_activation_with_fleet"]["share"], 0)
    # other clients and unmapped versions; network size at the end
    o = nd["others"]
    M["NodeOtherMaxPct"] = pct(o["max_other_share_since_2024_06"], 1)
    M["NodeUnmappedMaxPct"] = pct(o["max_unmapped_share_since_2024_06"], 1)
    M["NodeEndWithUa"] = num(o["data_end"]["ex_fleet"]["with_ua"])
    M["NodeEndWithUaWithFleet"] = num(o["data_end"]["with_fleet"]["with_ua"])
    # cross-check against btcnodes.io and bitnod.es
    xc = nd["crosscheck"]
    sm = xc["summary_excluding_incomplete_files"]
    M["NodeXcheckDates"] = num(len(xc["dates"]))
    M["NodeXcheckSourceDates"] = num(sm["all"]["n_source_dates"])
    M["NodeXcheckMedianPp"] = f"{sm['all']['rule_share_median_abs_pp']:.1f}"
    M["NodeXcheckMaxPp"] = f"{sm['all']['rule_share_max_abs_pp']:.1f}"
    M["NodeXcheckKitHighPp"] = f"{sm['all']['kit_minus_other_mean_pp']:.1f}"
    M["NodeXcheckKnotsMaxPp"] = f"{sm['all']['knots_share_max_abs_pp']:.1f}"
    M["NodeXcheckExMedianPp"] = f"{sm['ex_27_0_0']['rule_share_median_abs_pp']:.1f}"
    M["NodeXcheckExMaxPp"] = f"{sm['ex_27_0_0']['rule_share_max_abs_pp']:.1f}"
    M["NodeXcheckExKitHighPp"] = f"{sm['ex_27_0_0']['kit_minus_other_mean_pp']:.1f}"
    M["NodeXcheckExKnotsMaxPp"] = f"{sm['ex_27_0_0']['knots_share_max_abs_pp']:.1f}"
    c27 = xc["core_27_0_0_hosts"]
    first_date = xc["dates"][0]
    ext = [r for r in xc["rows"] if r["date"] == first_date and r["variant"] == "all" and r["metric"] == "knots_of_with_ua"]
    M["NodeXcheckFirstDate"] = long_date(first_date)
    M["NodeXcheckLastDate"] = long_date(xc["dates"][-1])
    M["NodeXcheckTwentySevenBitnodes"] = num(c27["external"][f"bitnodes_bitmex|{first_date}"])
    M["NodeXcheckTwentySevenBitnodesOf"] = num(next(r["with_ua"] for r in ext if r["source"] == "bitnodes_bitmex"))
    M["NodeXcheckTwentySevenKit"] = num(c27["kit_with_fleet"][first_date])
    for k in M:
        assert k.isalpha(), k
    return M


# --- fees per rule (stage 06b): new macros only, all prefixed "Fee" ------------------------------------------
def fee_pct(x: float) -> str:
    """Share as a percentage: one decimal from 1% up, three below (the small rules differ in the second decimal)."""
    return f"{100 * x:.1f}" if x >= 0.01 else f"{100 * x:.3f}"


def fee_numbers() -> dict:
    fs = load("fee_shares")
    M = {"FeeWindowDays": num(fs["window_days"])}
    for rid, v in fs["rules"].items():
        P = PREFIX[rid][0]
        a = v["adopters_90d"]
        M[f"Fee{P}Pct"] = fee_pct(a["share_of_fees"])
        M[f"Fee{P}RevPct"] = f"{100 * a['share_of_revenue']:.2f}" if a["share_of_revenue"] >= 0.0001 else "0.00"
        M[f"Fee{P}SatBlock"] = num(a["sat_per_block"])
        M[f"Fee{P}PostPct"] = fee_pct(v["adopters_post"]["share_of_fees"])
        M[f"Fee{P}NetworkPct"] = fee_pct(v["network_90d"]["share_of_fees"])
    s = fs["summary"]
    M["FeeSubOneTimesNext"] = num(int(s["sub1_over_max_other"]))          # floor: "more than N times"
    M["FeeOtherMaxPct"] = fee_pct(s["max_other_share_of_fees"])
    M["FeeCodeMaxPct"] = fee_pct(s["code_rules_max_share_of_fees"])
    sub = fs["rules"]["R5_SUB_1_SAT_VB"]["adopters_90d"]
    M["FeeSubOneMedianBlockBtc"] = f"{sub['median_block_fees_sat'] / 1e8:.3f}"
    M["FeeSubsidyBtc"] = f"{fs['subsidy_sat'] / 1e8:.3f}"
    pre = fs["pre_v30_opreturn"]
    M["FeePreVthirtyDirectPct"] = fee_pct(pre["direct_intake"]["share_of_fees"])
    M["FeePreVthirtyOtherPct"] = fee_pct(pre["other_pools"]["share_of_fees"])
    write_fee_table(fs)
    return M


def write_fee_table(fs: dict) -> None:
    """Table: what each rule's transactions paid the pools that adopted it."""
    groups = [("Fee floor", ["R5_SUB_1_SAT_VB"]),
              ("Lightning safety", ["R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C", "R4_EPHEMERAL_DUST", "R3_P2A_SPEND"]),
              ("Data carrier", ["R6A_OP_RETURN_SINGLE_BIG", "R6B_OP_RETURN_MULTI"])]
    t = ["% Generated by src/09_numbers.py -- do not edit by hand.",
         "\\begin{tabular}{@{}lrrrrrr@{}}", "\\toprule",
         f"& \\multicolumn{{4}}{{c}}{{Adopters, {fs['window_days']} days from $T_{{50}}$}} & Adopters, & Network, \\\\",
         "\\cmidrule(lr){2-5}",
         f"Rule & blocks & of fees & of revenue & sat/block & since adoption & {fs['window_days']} days \\\\", "\\midrule"]
    for gi, (g, rids) in enumerate(groups):
        if gi:
            t.append("\\addlinespace")
        t.append(f"\\multicolumn{{7}}{{@{{}}l}}{{\\emph{{{g}}}}} \\\\")
        for rid in rids:
            v = fs["rules"][rid]
            a = v["adopters_90d"]
            rev = 100 * a["share_of_revenue"]
            t.append(" & ".join(["\\quad " + PREFIX[rid][1], num(a["blocks"]), fee_pct(a["share_of_fees"]) + "\\%",
                                 (f"{rev:.3f}" if rev >= 0.001 else "$<$0.001") + "\\%", num(a["sat_per_block"]),
                                 fee_pct(v["adopters_post"]["share_of_fees"]) + "\\%",
                                 fee_pct(v["network_90d"]["share_of_fees"]) + "\\%"]) + " \\\\")
    t += ["\\bottomrule", "\\end{tabular}"]
    (TABLES_DIR / "table_fees.tex").write_text("\n".join(t) + "\n", encoding="utf-8")


def orep_numbers() -> dict:
    """Stage 08c: our counts against orangesurf's OP_RETURN report. New macros only, prefixed "Orep"."""
    o = load("opreturn_report_check")
    t3 = o["top3_before_report"]
    a, b = o["after_v30_to_report"], o["after_r6a_t50"]
    return {"OrepReportDate": long_date(o["report"]["date"]),
            "OrepSpikeMarTxs": num(t3["2024-03"]["txs"]), "OrepSpikeMayTxs": num(t3["2025-05"]["txs"]),
            "OrepLargestTxOutputs": num(o["largest_single_tx_outputs"]["outputs"]),
            "OrepAfterVthirtyMedianTxs": num(a["median_txs"]), "OrepAfterVthirtyMaxTxs": num(a["max_txs"]),
            "OrepAfterVthirtyFirstMonth": f"{pd.Timestamp(a['months'][0]):%B}~{pd.Timestamp(a['months'][0]).year}",
            "OrepAfterVthirtyLastMonth": f"{pd.Timestamp(a['months'][1]):%B}~{pd.Timestamp(a['months'][1]).year}",
            "OrepAfterTfiftyMedianTxs": num(b["median_txs"]), "OrepAfterTfiftyMaxTxs": num(b["max_txs"]),
            "OrepAfterTfiftyMaxMonth": f"{pd.Timestamp(b['max_month']):%B}~{pd.Timestamp(b['max_month']).year}"}


def review_numbers(res: dict, r9: dict) -> dict:
    """Additional macros: numbers the corrected sentences need. New macros only."""
    M = {}
    # 2015: F2Pool's carrying-block rate against the other pools' (the old macro compares F2Pool with itself)
    bpp = pd.DataFrame(r9["by_pool_period"])
    s = bpp[bpp["period"] == "2_setting_v0.10"]
    f2, rest = s[s["pool_slug"] == "f2pool"].iloc[0], s[s["pool_slug"] != "f2pool"]
    M["FifteenFTwoPeerRatio"] = f"{(f2['r9_blocks'] / f2['blocks']) / (rest['r9_blocks'].sum() / rest['blocks'].sum()):.0f}"
    # pre-v30.0 OP_RETURN counts of the two direct-intake pools alone (the totals also hold 22 unknown-miner txs)
    pre = pd.DataFrame(res["d2_test"]["pre_v30_by_pool_from_800000"])
    direct = pre[pre["pool_slug"].isin(load("fee_shares")["pre_v30_opreturn"]["pools"])]
    M["PreVThirtyOneTxsDirect"] = num(direct.loc[direct["cls"] == "r6a", "txs"].sum())
    M["PreVThirtyManyTxsDirect"] = num(direct.loc[direct["cls"] == "r6b", "txs"].sum())
    # sub-1 sat/vB: the pools in the curves that never adopted, and when they stopped mining
    never = [p for p in res["rules"]["R5_SUB_1_SAT_VB"]["pools"] if p["regime"] is None]
    big = max(never, key=lambda p: p["blocks"])
    last = max(res["pool_block_dates"]["last_block_in_window"][p["pool"]] for p in never)
    M["SubOneNeverPools"] = num(len(never))
    M["SubOneNeverLargestPool"] = pool_label(big["pool"])
    M["SubOneNeverLargestBlocks"] = num(big["blocks"])
    M["SubOneNeverLastDate"] = long_date(last)
    # Braiins Pool's TRUC lag without a sign, for prose
    br = next(p for p in res["rules"]["R1_TRUC_V3"]["pools"] if p["pool"] == "braiinspool")
    M["TrucBraiinsLagAbs"] = num(abs(br["regime_d_primary"]))
    # how far the node data run past the last block
    nd = load("node_adoption")
    M["NodeDaysPastBlocks"] = num((pd.Timestamp(nd["data_date"]) - pd.Timestamp(res["last_time"][:10])).days)
    return M


def main() -> int:
    res, reg, pf, r9, val = (load(k) for k in ("results", "policy_registry", "p2a_filter", "r9_2015", "validation"))
    att = load(f"pool_attribution_{POOLS_H0}_{H1}")
    regs = {r["id"]: r for r in reg["rules"]}
    N = {}

    # --- data and method ----------------------------------------------------------------------------------------
    N["WindowStartHeight"] = num(H0)
    N["WindowEndHeight"] = num(H1)
    N["WindowStartDate"] = long_date(res["first_time"][:10])
    N["WindowEndDate"] = long_date(res["last_time"][:10])
    N["NBlocks"] = num(res["blocks"])
    cov = att["coverage"][f"{H0}-{H1}"]
    N["PoolResolvedPct"] = pct(cov["resolved_share"], 1)
    # attribution coverage: resolved share per range, unknown blocks by reason, how blocks were resolved
    att9 = load(f"pool_attribution_{R9_H0}_{R9_H1}")
    cov9 = att9["coverage"][f"{R9_H0}-{R9_H1}"]
    wide = att["coverage"][f"{POOLS_H0}-{H1}"]
    N["PoolsRepoCommit"] = POOLS_REPO_COMMIT[:7]
    for pre, c in (("Pool", cov), ("PoolWide", wide), ("Fifteen", cov9)):
        N[f"{pre}ResolvedPctPrecise"] = pct(c["resolved_share"], 2)
        N[f"{pre}UnknownBlocks"] = num(c["unknown"])
        N[f"{pre}UnknownNoEvidence"] = num(c["unknown_by_reason"].get("no_evidence", 0))
        N[f"{pre}UnknownSoftwareTag"] = num(c["unknown_by_reason"].get("software_tag_only", 0))
        rbm = c["resolved_by_method"]
        tot = sum(rbm.values())
        N[f"{pre}ByTagPct"] = pct((rbm.get("tag", 0) + rbm.get("regex", 0)) / tot, 1)
        N[f"{pre}ByPayoutPct"] = pct(rbm.get("payout", 0) / tot, 1)
        N[f"{pre}ByJloppBlocks"] = num(rbm.get("jlopp", 0))
        N[f"{pre}ByCooccurrenceBlocks"] = num(rbm.get("cooccurrence", 0))
        N[f"{pre}MinBucketPct"] = pct(c["resolved_share_min_10000_bucket"], 1)
    N["FifteenJloppAgreePct"] = pct(att9["jlopp_agreement"]["agree_share"], 2)
    N["FifteenJloppBothKnown"] = num(att9["jlopp_agreement"]["both_known"])
    N["PoolVerifyBlocks"] = num(att["verify_from_chain_lake"]["blocks"] + att9["verify_from_chain_lake"]["blocks"])
    N["PoolVerifyDiffering"] = num(att["verify_from_chain_lake"]["blocks_differing"] +
                                   att9["verify_from_chain_lake"]["blocks_differing"])
    bnd = {rid: e["curve_bound"] for rid, e in res["rules"].items()}
    N["NonUnitMaxSharePct"] = pct(max(b["max_trailing_nonunit_share"] for b in bnd.values()), 2)
    N["BoundTFiftyMovedRules"] = num(sum(res["rules"][rid]["curve"]["T50"] != b["T50_T80_nonunits_adopted"]["T50"]
                                         for rid, b in bnd.items()))
    N["NPoolsCurves"] = num(len(res["pools_in_curves"]))
    N["MinBlocksPool"] = num(MIN_BLOCKS_UNIT)
    rare, hv = FROZEN["rare"], FROZEN["high_volume"]
    N["FrozenWindowRare"] = num(rare["W"])
    N["FrozenWindowSubOne"] = num(hv["W"])
    N["FrozenMinTxsSubOne"] = num(hv["m"])
    N["FrozenShare"] = f"{rare['s']:.1f}"
    N["FrozenFloor"] = num(rare["K"])
    N["RefPadBlocks"] = num(REF_PAD)
    N["HashWinBlocks"] = num(HASH_WIN)
    N["GridCells"] = num(len(GRID_W) * len(GRID_S) * len(GRID_M["rare"]) * 2)
    N["CoreTagsFinal"] = num(reg["tags_final"])

    # --- per rule -----------------------------------------------------------------------------------------------
    rows = []
    for rid, (p, label) in PREFIX.items():
        e = res["rules"][rid]
        r = regs[rid if rid in regs else "R3_P2A_SPEND"]
        cd = r["core_dates"]
        N[f"{p}Txs"] = num(e["total_txs"])
        N[f"{p}BlocksAny"] = num(e["blocks_with_any"])
        N[f"{p}CoreRelease"] = cd["primary_first_release_incl_backports"]["release"]
        N[f"{p}CoreDate"] = long_date(cd["primary_first_release_incl_backports"]["date"])
        N[f"{p}MajorRelease"] = cd["major_release"]["release"]
        N[f"{p}MergeDate"] = long_date(cd["merge"]["date"])
        N[f"{p}PR"] = f"\\#{r['pr']}"
        t50, t80 = e["curve"]["T50"], e["curve"]["T80"]
        if t50:
            N[f"{p}TFiftyDate"] = long_date(t50["date"])
            N[f"{p}DTFifty"] = signed(t50["d_primary"])
            N[f"{p}DTFiftyAbs"] = num(abs(t50["d_primary"]))
            N[f"{p}DTFiftyMerge"] = signed(t50["d_merge"])
            N[f"{p}DTFiftyMergeAbs"] = num(abs(t50["d_merge"]))
            N[f"{p}DTFiftyMajor"] = signed(t50["d_major"])
            N[f"{p}DTFiftyMajorAbs"] = num(abs(t50["d_major"]))
            N[f"{p}DTFiftyMonths"] = f"{abs(t50['d_primary']) / 30.44:.0f}"
        N[f"{p}TEightyDate"] = long_date(t80["date"]) if t80 else "never"
        if t80:
            N[f"{p}DTEighty"] = signed(t80["d_primary"])
        N[f"{p}AdoptedEndPct"] = pct(e["curve"]["share_end"], 0)
        N[f"{p}AdoptedVThirtyPct"] = pct(e["adopted_share_at_v30"], 1)
        rb = e["robustness"]
        N[f"{p}RobustSame"] = num(rb["relative_cells_same_sign"])
        N[f"{p}RobustCells"] = num(rb["relative_cells_with_T50"])
        sc = rb["sign_counts_all_cells"]
        N[f"{p}CellsNoTFifty"] = num(sc.get("None", 0))
        N[f"{p}CellsAbsReached"] = num(rb["absolute_cells_with_T50"])
        if rb.get("T50_range_relative"):
            N[f"{p}RelMinDate"] = long_date(rb["T50_range_relative"][0])
            N[f"{p}RelMaxDate"] = long_date(rb["T50_range_relative"][1])
            d0 = res["rules"][rid]["core_dates"]["primary"]
            N[f"{p}RelSpanDays"] = num((pd.Timestamp(rb["T50_range_relative"][1]) - pd.Timestamp(rb["T50_range_relative"][0])).days)
        rows.append((rid, label, e, r))

    # --- pool-level highlights used in prose -------------------------------------------------------------------
    pmap = {rid: {x["pool"]: x for x in res["rules"][rid]["pools"]} for rid in res["rules"]}
    N["VThirtyDate"] = long_date(V30_DATE)
    for rid, p in PREFIX.items():
        if p[0] not in ("SubOne", "Truc", "OnePc", "EphDust", "Pta", "OpRetOne", "OpRetMany"):
            continue
        pref = p[0]
        for slug, ps in (("marapool", "Mara"), ("f2pool", "FTwo"), ("foundryusa", "Foundry"),
                         ("antpool", "Ant"), ("viabtc", "Via"), ("spiderpool", "Spider"),
                         ("braiinspool", "Braiins"), ("oceanxyz", "Ocean"), ("luxor", "Luxor")):
            x = pmap[rid].get(slug)
            if x and x["regime"]:
                N[f"{pref}{ps}Date"] = long_date(x["regime"])
                N[f"{pref}{ps}Lag"] = signed(x["regime_d_primary"])
            if x:
                N[f"{pref}{ps}CarryBlocks"] = num(x["carrying_blocks"])
                N[f"{pref}{ps}Txs"] = num(x["txs"])
    N["SubOneFTwoOppExp"] = num(round(pmap["R5_SUB_1_SAT_VB"]["f2pool"]["opportunity_before_regime"]["exp"]))
    N["SubOneMaraOppExp"] = num(round(pmap["R5_SUB_1_SAT_VB"]["marapool"]["opportunity_before_regime"]["exp"]))
    N["TrucWaitMergeToTagDays"] = num((pd.Timestamp(res["rules"]["R1_TRUC_V3"]["core_dates"]["primary"]) -
                                       pd.Timestamp(res["rules"]["R1_TRUC_V3"]["core_dates"]["merge"])).days)
    N["PtaNonRuneSharePct"] = pct(pf["totals"]["r3_l2"]["spend_txs"] / pf["totals"]["r3_all"]["spend_txs"], 2)
    N["PtaAllDiffDays"] = num(abs(res["rules"]["R3_P2A_SPEND"]["curve"]["T50"]["d_primary"] -
                                  res["rules"]["R3_P2A_SPEND_UNFILTERED"]["curve"]["T50"]["d_primary"]))
    N["TrucMaxNonUnitBoundDate"] = long_date(res["rules"]["R1_TRUC_V3"]["curve_bound"]["T50_T80_nonunits_adopted"]["T50"]["date"])
    N["TrucFirstSingleWaitDays"] = num((pd.Timestamp(pmap["R1_TRUC_V3"]["f2pool"]["regime"]) -
                                        pd.Timestamp(pmap["R1_TRUC_V3"]["f2pool"]["first_tx"])).days)
    N["TrucFtwoFirstDate"] = long_date(pmap["R1_TRUC_V3"]["f2pool"]["first_tx"])
    N["PtaMaraFirstDate"] = long_date(pmap["R3_P2A_SPEND"]["marapool"]["first_tx"])
    N["PtaMaraWaitDays"] = num((pd.Timestamp(pmap["R3_P2A_SPEND"]["marapool"]["regime"]) -
                                pd.Timestamp(pmap["R3_P2A_SPEND"]["marapool"]["first_tx"])).days)
    N["UnknownEndMaxPct"] = pct(max(b["max_trailing_unknown_share"] for b in bnd.values()), 2)

    # thesis table: the paper's one-table summary. Per rule: what kind of change it is, Core's first
    # release, when half the hashrate mined it, when half of reachable nodes relayed it by default, the hashrate share
    # at the end, and what it paid adopters. Merge/major-release offsets and T80 moved to table_dates (appendix).
    nd = load("node_adoption") if (DATA_DIR / "node_adoption.json").exists() else None
    fs = load("fee_shares") if (DATA_DIR / "fee_shares.json").exists() else None
    lines = ["% Generated by src/09_numbers.py -- do not edit by hand.",
             "\\begin{tabular}{@{}llllrlrrr@{}}", "\\toprule",
             "& & & \\multicolumn{2}{c}{Half of hashrate} & \\multicolumn{2}{c}{Half of nodes} & Hashrate & Fees \\\\",
             "\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}",
             "Rule & Change is & First Core release & date & days & date & days & at end & paid \\\\",
             "\\midrule"]
    by_id = {x[0]: x for x in rows}
    groups = [["R5_SUB_1_SAT_VB"], ["R1_TRUC_V3", "R10_ZERO_FEE_PARENT_1P1C", "R4_EPHEMERAL_DUST", "R3_P2A_SPEND"],
              ["R6A_OP_RETURN_SINGLE_BIG", "R6B_OP_RETURN_MULTI"]]
    gname = ["\\emph{Fee floor}", "\\emph{Lightning safety}", "\\emph{Data carrier}"]
    for gi, grp in enumerate(groups):
        if gi:
            lines.append("\\addlinespace")
        lines.append(f"\\multicolumn{{9}}{{@{{}}l}}{{{gname[gi]}}} \\\\")
        for rid in grp:
            _, label, e, r = by_id[rid]
            t50 = e["curve"]["T50"]
            tag = nd["rules"][rid]["core_first_release"]["tag"] if nd else "Core"
            ndt = nd["rules"][rid]["node"]["T50"] if nd else None
            frag = nd and nd["rules"][rid]["variants_with_T50"] < len(nd["rules"][rid]["variants"])
            node_date = (ndt["date"] + ("$^\\dagger$" if frag else "")) if ndt else "not yet"
            node_d = signed(ndt["d_core"]) if ndt else "---"
            fee = fs["rules"][rid]["adopters_90d"]["share_of_fees"] if fs else None
            fee_s = (f"{100 * fee:.1f}\\%" if fee >= 0.01 else f"{100 * fee:.3f}\\%") if fee is not None else "---"
            lines.append(" & ".join(["\\quad " + label,
                                     SOC_LABEL.get(r["setting_or_code"]["class"], r["setting_or_code"]["class"]),
                                     f"{tag}, {e['core_dates']['primary']}", t50["date"], signed(t50["d_primary"]),
                                     node_date, node_d, pct(e["curve"]["share_end"], 0) + "\\%", fee_s]) + " \\\\")
    t = r9["frozen"]["curve"]
    lines.append("\\midrule")
    lines.append(" & ".join(["OP\\_RETURN 41--80 B (2015)", "setting", f"v0.11.0, {r9['core_dates']['v0.11.0_default']}", t["T50"]["date"],
                             signed(t["T50"]["d_primary"]), "---", "---", pct(t["share_end"], 0) + "\\%", "---"])
                 + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}"]
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    (TABLES_DIR / "table_thesis.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # appendix: the reference dates (merge, major release) and T80, which left the main table
    ld = ["% Generated by src/09_numbers.py -- do not edit by hand.",
          "\\begin{tabular}{@{}lrrrr@{}}", "\\toprule",
          "& \\multicolumn{3}{c}{$\\Delta T_{50}$ (days) vs} & $\\Delta T_{80}$ \\\\", "\\cmidrule(lr){2-4}",
          "Rule & first tag & merge & major & (days) \\\\", "\\midrule"]
    for rid in TABLE_ORDER:
        _, label, e, r = by_id[rid]
        t50, t80 = e["curve"]["T50"], e["curve"]["T80"]
        ld.append(" & ".join([label, signed(t50["d_primary"]), signed(t50["d_merge"]), signed(t50["d_major"]),
                              signed(t80["d_primary"]) if t80 else "never"]) + " \\\\")
    ld.append("\\midrule")
    ld.append(" & ".join(["OP\\_RETURN 41--80 B (2015)", signed(t["T50"]["d_primary"]), signed(t["T50"]["d_merge"]),
                          signed(t["T50"]["d_primary"]), signed(t["T80"]["d_primary"]) if t["T80"] else "never"])
              + " \\\\")
    ld += ["\\bottomrule", "\\end{tabular}"]
    (TABLES_DIR / "table_dates.tex").write_text("\n".join(ld) + "\n", encoding="utf-8")

    # --- setting vs code (OP_RETURN split) ---------------------------------------------------------------------
    d2 = res["d2_test"]
    N["DTwoShareOnePct"] = pct(d2["adopted_share_at_v30"]["R6a"], 1)
    N["DTwoShareManyPct"] = pct(d2["adopted_share_at_v30"]["R6b"], 1)
    N["DTwoVerdict"] = d2["frozen_verdict"]
    gv = d2["grid_verdicts"]
    N["DTwoGridNotSupported"] = num(gv.get("not supported", 0))
    N["DTwoGridSupported"] = num(gv.get("supported", 0))
    N["DTwoGridCells"] = num(sum(gv.values()))
    pre = pd.DataFrame(d2["pre_v30_by_pool_from_800000"])
    named = pre[pre["pool_slug"] != "unknown"]
    N["PreVThirtyPools"] = num(named.loc[named["cls"].isin(["r6a", "r6b"]), "pool_slug"].nunique())
    N["PreVThirtyOneTxs"] = num(pre.loc[pre["cls"] == "r6a", "txs"].sum())
    N["PreVThirtyManyTxs"] = num(pre.loc[pre["cls"] == "r6b", "txs"].sum())
    N["PreVThirtyFirstDate"] = long_date(named.loc[named["cls"].isin(["r6a", "r6b"]), "first_date"].min())

    # --- P2A filter ----------------------------------------------------------------------------------------
    N["PtaOutputs"] = num(pf["p2a_outputs"])
    N["PtaRunesOutputPct"] = pct(pf["p2a_outputs_in_runestone_txs"] / pf["p2a_outputs"], 2)
    N["PtaLtwoSpends"] = num(pf["totals"]["r3_l2"]["spend_txs"])
    N["PtaLtwoBlocks"] = num(pf["totals"]["r3_l2"]["blocks_with_any"])
    N["PtaLtwoTrucZero"] = num(pf["totals"]["r3_l2_truc0"]["spend_txs"])
    N["PtaRunesSpends"] = num(pf["totals"]["r3_runes"]["spend_txs"])

    # --- demand: TRUC's network carrying share before June 2025 (why the absolute rule fails) ----------------------
    mon = res["rules"]["R1_TRUC_V3"]["network_carrying_share_by_month"]
    N["TrucNetShareMaxPreJunePct"] = pct(max(v for k, v in mon.items() if "2024-10" <= k <= "2025-05"), 2)

    # --- template families: AntPool against proxy-template friends (with & without Luxor) -------------
    ft = res["friends_test"]
    for suf, key in (("", "with_luxor"), ("NoLux", "without_luxor")):
        s = ft[key]
        N[f"FriendsBig{suf}"] = num(s["friends_count"])
        N[f"FriendsAdoptedCodeMax{suf}"] = num(s["friends_count"] - s["never_code_count"])
        N[f"FriendsNeverCode{suf}"] = num(s["never_code_count"])
        N[f"FriendsNeverCodeTrucExp{suf}"] = num(s["never_code_truc_exp"])
        N[f"FriendsNeverCodeTrucObs{suf}"] = num(s["never_code_truc_obs"])
        N[f"FriendsSubOneAdopted{suf}"] = num(s["sub1_adopted"])
        N[f"FriendsSubOneMaxLag{suf}"] = num(s["sub1_max_abs_lag"])
        N[f"FriendsSubOneLagMin{suf}"] = signed(s["sub1_lag_min"])
        N[f"FriendsSubOneLagMax{suf}"] = signed(s["sub1_lag_max"])
    # Backward-compatible un-suffixed macro alias (keep exact pre-existing names)
    ant_opp = ft["antpool"]["truc_opp_before_regime"]
    N["AntPreTrucBlocks"] = num(ant_opp["blocks"])
    N["AntPreTrucExp"] = f"{ant_opp['exp']:.1f}"
    br_row = next(r for r in ft["rows"] if r["pool"] == "braiinspool")
    N["BraiinsPreTrucBlocks"] = num(br_row["truc_opp_before_regime"]["blocks"])
    N["BraiinsPreTrucExp"] = num(round(br_row["truc_opp_before_regime"]["exp"]))

    # O6: July+ 2026 Runes/Alkanes P2A mint chains (compound: P2A spend + sub-1 sat/vB)
    rn = res["r3_runes_compound"]
    N["RunesBurstHeight"] = num(rn["start_height"])
    N["RunesBurstDate"] = long_date(rn["start_date"])
    N["RunesBurstBlocks"] = num(rn["blocks"])
    N["RunesBurstTxs"] = num(rn["total_txs"])
    for key, pre in (("antpool", "RunesAnt"), ("braiinspool", "RunesBraiins"),
                     ("friends_never_code_with_luxor", "RunesFriends"),
                     ("friends_never_code_without_luxor", "RunesFriendsNoLux"),
                     ("non_friends_big", "RunesNonFriends")):
        x = rn["summary"][key]
        N[f"{pre}Blocks"] = num(x["blocks"])
        N[f"{pre}Carry"] = num(x["carrying_blocks"])
        N[f"{pre}Txs"] = num(x["txs"])
        N[f"{pre}SharePct"] = pct(x["share"], 1)

    # O7: Taproot simultaneous-activation baseline control (709,000-715,999)
    if "R7_taproot_baseline" in res and "curve" in res["R7_taproot_baseline"]:
        r7 = res["R7_taproot_baseline"]
        N["TaprootWindowStart"] = num(r7["window"][0])
        N["TaprootWindowEnd"] = num(r7["window"][1])
        N["TaprootBlocks"] = num(r7["blocks"])
        N["TaprootUnknownBlocks"] = num(r7["unknown_blocks"])
        N["TaprootPools"] = num(len(r7["pools_in_curves"]))
        N["TaprootDayZeroPools"] = num(r7["day0_adopters"])
        N["TaprootActivationDate"] = long_date(r7["activation_date"])
        N["TaprootActivationHeight"] = num(r7["activation_height"])
        N["TaprootTFiftyDate"] = long_date(r7["curve"]["T50"]["date"])
        N["TaprootDTFiftyAct"] = signed(r7["curve"]["T50"]["d_primary"])
        N["TaprootDTFiftyTag"] = signed(r7["curve"]["T50"]["d_v0211"])
        N["TaprootTEightyDate"] = long_date(r7["curve"]["T80"]["date"])
        N["TaprootDTEightyAct"] = signed(r7["curve"]["T80"]["d_primary"])
        N["TaprootEndPct"] = pct(r7["curve"]["share_end"], 1)
        N["TaprootMaxNonUnitPct"] = pct(r7["curve_bound"]["max_trailing_nonunit_share"], 1)
        N["TaprootInputsCount"] = num(r7["p2tr_inputs_709632_715999"])

    # --- the 2015 test (R9) -----------------------------------------------------------------------------------------
    N["FifteenAttribPct"] = pct(r9["attribution_resolved_share"], 1)
    b9 = r9["frozen"]["curve_bound"]
    N["FifteenUnknownMaxSharePct"] = pct(b9["max_trailing_nonunit_share"], 1)
    N["FifteenBoundTFiftyMoved"] = "no" if b9["T50_T80_nonunits_adopted"]["T50"] == r9["frozen"]["curve"]["T50"] else "yes"
    N["FifteenPools"] = num(r9["pools_with_3_carrying_blocks"])
    N["FifteenTFiftyDate"] = long_date(t["T50"]["date"])
    N["FifteenDTFifty"] = signed(t["T50"]["d_primary"])
    N["FifteenDTFiftyAbs"] = num(t["T50"]["d_primary"])
    N["FifteenDTEightyAbs"] = num(t["T80"]["d_primary"])
    sg = r9["grid_sign_T50_vs_v0.11.0"]
    N["FifteenGridPositive"] = num(sg.get("1", 0))
    N["FifteenGridNoTFifty"] = num(sg.get("None", 0))
    bpp = pd.DataFrame(r9["by_pool_period"])
    f2 = bpp[bpp["pool_slug"] == "f2pool"].set_index("period")
    a, b = f2.loc["1_code_pre_v0.10"], f2.loc["2_setting_v0.10"]
    N["FifteenFTwoRateRatio"] = f"{(b['r9_blocks'] / b['blocks']) / (a['r9_blocks'] / a['blocks']):.0f}"
    per = pd.DataFrame(r9["by_period"]).set_index("period")
    N["FifteenOptionTxs"] = num(per.loc["2_setting_v0.10", "r9_txs"])
    N["FifteenOptionFTwoTxs"] = num(b["r9_txs"])
    N["FifteenPreBlocks"] = num(per.loc["1_code_pre_v0.10", "blocks"])
    N["FifteenOptionBlocks"] = num(per.loc["2_setting_v0.10", "blocks"])
    N["FifteenDefaultBlocks"] = num(per.loc["3_default_v0.11", "blocks"])
    N["FifteenDefaultTxs"] = num(per.loc["3_default_v0.11", "r9_txs"])
    N["FifteenStartHeight"] = num(R9_H0)
    N["FifteenEndHeight"] = num(R9_H1)
    N["FifteenTEightyDate"] = long_date(t["T80"]["date"])
    N["FifteenSettingDate"] = long_date(r9["core_dates"]["v0.10.0_setting"])
    N["FifteenDefaultDate"] = long_date(r9["core_dates"]["v0.11.0_default"])
    N["FifteenMergeDate"] = long_date(r9["core_dates"]["merge"])
    N["FifteenDTFiftySetting"] = signed(t["T50"]["d_setting"])
    N["FifteenDTFiftyMerge"] = signed(t["T50"]["d_merge"])

    # --- validation & F2Pool fee floor -------------------------------------------------------
    v = val["b10c_first_spends"]
    N["ValBnocPtaExact"] = num(v["p2a_exact"])
    N["ValBnocPtaListed"] = num(v["p2a_listed"])
    N["ValBnocEdExact"] = num(v["eph_dust_exact"])
    N["ValBnocEdListed"] = num(v["eph_dust_listed"])
    m = val["mononaut_sub1_count"]
    N["ValMononautTxs"] = num(m["published"]["txs"])
    N["ValOursSubOneTxs"] = num(m["ours_txs"])
    N["ValMononautRatioPct"] = pct(m["ratio_txs"], 1)
    pr = val["mononaut_sub1_hashrate"]
    N["ValPressOnePubPct"] = pct(pr[0]["published"], 0)
    N["ValPressOneOursPct"] = pct(pr[0]["share_last_1008"], 1)
    N["ValPressTwoPubPct"] = pct(pr[1]["published"], 0)
    N["ValPressTwoOursPct"] = pct(pr[1]["share_last_1008"], 1)
    N["ValTownsMulti"] = num(val["towns_opreturn"]["ours_multi"])
    N["ValTownsMultiPub"] = num(val["towns_opreturn"]["published"]["multi"])
    if "b10c_first_p2tr" in val:
        N["ValFirstPtrHeight"] = num(val["b10c_first_p2tr"]["ours"])
    if "f2pool_fee_floor_2025" in val:
        f2p = val["f2pool_fee_floor_2025"]["periods"]
        N["ValFtwoHalfBlocks"] = num(f2p["floor_05"]["blocks"])
        N["ValFtwoHalfTxs"] = num(f2p["floor_05"]["strict_05_10"])
        N["ValFtwoHalfBelowZeroFiveTxs"] = num(f2p["floor_05"]["strict_02_05"])
        N["ValFtwoHalfOutlierTxs"] = num(f2p["floor_05"]["strict_01_02"])
        N["ValFtwoQuarterBlocks"] = num(f2p["step_025"]["blocks"])
        N["ValFtwoQuarterTxs"] = num(f2p["step_025"]["strict_02_05"])
        N["ValFtwoQuarterMinRate"] = f"{f2p['step_025']['min_strict']:.2f}"
        N["ValFtwoPointOneTxs"] = num(f2p["floor_01"]["strict_01_02"])
        N["ValFtwoQuarterDate"] = long_date("2025-08-18")
        N["ValFtwoPointOneDate"] = long_date("2025-08-24")

    write_additional_tables(res, regs, r9, val)

    if (DATA_DIR / "node_adoption.json").exists():        # stage 08b: new macros only
        M = node_numbers()
        clash = sorted(set(M) & set(N))
        assert not clash, f"node macros would overwrite existing ones: {clash}"
        N.update(M)

    # estimator parameters as configured
    G = {"GridWList": ", ".join(str(x) for x in GRID_W), "GridSList": ", ".join(str(x) for x in GRID_S),
         "GridMRare": ", ".join(str(x) for x in GRID_M["rare"]),
         "GridMHigh": ", ".join(str(x) for x in GRID_M["high_volume"]),
         "GridSMinPct": f"{100 * min(GRID_S):.0f}", "GridHalfCells": num(len(GRID_W) * len(GRID_S) * 3),
         "OppWinBlocks": num(OPP_WIN), "FrozenSharePct": f"{100 * FROZEN['rare']['s']:.0f}",
         "FifteenBlocks": num(R9_H1 - R9_H0 + 1), "WideStartHeight": num(POOLS_H0),
         "WideStartDate": long_date(res["pool_block_dates"]["wide_start"])}
    clash = sorted(set(G) & set(N))
    assert not clash, f"grid macros would overwrite existing ones: {clash}"
    N.update(G)

    if (DATA_DIR / "fee_shares.json").exists():           # stage 06b: new macros only
        M = fee_numbers()
        clash = sorted(set(M) & set(N))
        assert not clash, f"fee macros would overwrite existing ones: {clash}"
        N.update(M)

    if (DATA_DIR / "opreturn_report_check.json").exists():  # stage 08c: new macros only
        M = orep_numbers()
        clash = sorted(set(M) & set(N))
        assert not clash, f"orep macros would overwrite existing ones: {clash}"
        N.update(M)

    M = review_numbers(res, r9)                             # additional macros
    clash = sorted(set(M) & set(N))
    assert not clash, f"review macros would overwrite existing ones: {clash}"
    N.update(M)

    for k in N:
        assert k.isalpha(), k
    (DATA_DIR / "supporting_numbers.json").write_text(json.dumps(N, indent=1, sort_keys=True) + "\n")
    out = ["% Generated by src/09_numbers.py -- do not edit by hand."]
    out += [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in sorted(N.items())]
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    (PAPER_DIR / "numbers.tex").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {len(N)} macros to paper/numbers.tex and 5 tables to paper/tables/")
    return 0


def write_additional_tables(res: dict, regs: dict, r9: dict, val: dict) -> None:
    """Emit Table I (registry), Table III (validation), Table IV (templates), and Appendix sensitivity table."""
    reg_order = [
        ("R5_SUB_1_SAT_VB", "Sub-1 sat/vB relay"),
        ("R6A_OP_RETURN_SINGLE_BIG", "One OP\\_RETURN $>$ 83~B"),
        ("R6B_OP_RETURN_MULTI", "Several OP\\_RETURNs"),
        ("R1_TRUC_V3", "TRUC (version~3)"),
        ("R10_ZERO_FEE_PARENT_1P1C", "1p1c package relay"),
        ("R4_EPHEMERAL_DUST", "Ephemeral dust"),
        ("R3_P2A_SPEND", "P2A spend"),
        ("R9_OP_RETURN_80", "OP\\_RETURN 41--80~B (2015)"),
        ("R7_TAPROOT_SPEND", "Taproot spend (2021)"),
        ("R8_FULL_RBF_DEFAULT", "Full-RBF default (unobs.)"),
    ]
    mech = {
        "R5_SUB_1_SAT_VB": "\\texttt{-minrelaytxfee=100}, \\texttt{-blockmintxfee=1}",
        "R6A_OP_RETURN_SINGLE_BIG": "\\texttt{-datacarriersize=100000}",
        "R6B_OP_RETURN_MULTI": "Lift one-output limit in \\texttt{policy.cpp}",
        "R1_TRUC_V3": "Raise \\texttt{TX\\_MAX\\_STANDARD\\_VERSION} to 3",
        "R10_ZERO_FEE_PARENT_1P1C": "Opportunistic 1p1c package validation",
        "R4_EPHEMERAL_DUST": "One dust output if spent in package",
        "R3_P2A_SPEND": "Standardize \\texttt{OP\\_1 <0x4e73>} spends",
        "R9_OP_RETURN_80": "\\texttt{-datacarriersize} default 40 $\\to$ 80~B",
        "R7_TAPROOT_SPEND": "BIP~341/342 consensus soft fork",
        "R8_FULL_RBF_DEFAULT": "\\texttt{-mempoolfullrbf=1} by default",
    }
    t1 = ["% Generated by src/09_numbers.py -- do not edit by hand.",
          "\\begin{tabular}{@{}lllcccc@{}}", "\\toprule",
          "Rule & Mechanism & Class & PR & Merge & First tag & Major tag \\\\", "\\midrule"]
    for rid, lbl in reg_order:
        r = regs[rid]
        cd = r["core_dates"]
        if rid == "R7_TAPROOT_SPEND":
            t1.append(" & ".join([lbl, mech[rid], "soft fork", f"\\#{r['pr']}", cd["merge"]["date"],
                                  "2021-11-14 (act.)", cd["major_release"]["date"] + " (v0.21.1)"]) + " \\\\")
            continue
        cls_lbl = SOC_LABEL.get(r["setting_or_code"]["class"], r["setting_or_code"]["class"])
        pr_str = f"\\#{r['pr']}" if r.get("pr") else "---"
        t1.append(" & ".join([lbl, mech[rid], cls_lbl, pr_str, cd["merge"]["date"],
                              f"{cd['primary_first_release_incl_backports']['date']} ({cd['primary_first_release_incl_backports']['release']})",
                              f"{cd['major_release']['date']} ({cd['major_release']['release']})"]) + " \\\\")
        if rid == "R3_P2A_SPEND":
            t1.append("\\midrule")
    t1 += ["\\bottomrule", "\\end{tabular}"]
    (TABLES_DIR / "table_registry.tex").write_text("\n".join(t1) + "\n", encoding="utf-8")

    # Table III: external validation and negative control benchmarks
    v_b = val["b10c_first_spends"]
    v_m = val["mononaut_sub1_count"]
    v_p = val["mononaut_sub1_hashrate"]
    v_t = val["towns_opreturn"]
    v_f2 = val["f2pool_fee_floor_2025"]["periods"]
    r7 = res["R7_taproot_baseline"]
    orep = load("opreturn_report_check")
    t3 = ["% Generated by src/09_numbers.py -- do not edit by hand.",
          "\\begin{tabular}{@{}llll@{}}", "\\toprule",
          "Benchmark / Source & Metric & Published & This paper \\\\", "\\midrule",
          f"0xB10C BNOC \\cite{{b10c2025bnocversions}} & First P2A / eph.-dust block heights & {v_b['p2a_listed']} / {v_b['eph_dust_listed']} pools & "
          f"{v_b['p2a_exact']}/{v_b['p2a_listed']} and {v_b['eph_dust_exact']}/{v_b['eph_dust_listed']} exact \\\\",
          f"0xB10C P2TR obs.~04 \\cite{{b10c2022p2tr}} & First block with Taproot spend & 709{{,}}635 & {num(val['b10c_first_p2tr']['ours'])} (exact) \\\\",
          f"mononaut tx count \\cite{{scoresby2025mononaut}} & Sub-1 sat/vB txs to block 915{{,}}000 & {num(v_m['published']['txs'])} & "
          f"{num(v_m['ours_txs'])} ({pct(v_m['ratio_txs'], 1)}\\%, from 850{{,}}000) \\\\",
          f"mononaut press \\cite{{scandizzo2025normalizan,scandizzo2025foundry}} & Adopted sub-1 share (15~Jul / 27~Jul) & $>$26\\% / 85\\% & "
          f"{pct(v_p[0]['share_last_1008'], 1)}\\% / {pct(v_p[1]['share_last_1008'], 1)}\\% (1{{,}}008-blk) \\\\",
          f"Towns Delving \\cite{{towns2026opreturn}} & Multi-OP\\_RETURN txs (915{{,}}800--936{{,}}000) & {v_t['published']['multi']} & {v_t['ours_multi']} (exact) \\\\",
          f"F2Pool floor (vs PR~\\#33106) & Strict childless min rate, 29~Jun--17~Aug & 0.50~sat/vB floor & "
          f"{num(v_f2['floor_05']['strict_05_10'])} in [0.5,1), {v_f2['floor_05']['strict_02_05']} in [0.2,0.5), {v_f2['floor_05']['strict_01_02']} in [0.1,0.2) \\\\",
          f"orangesurf, mempool research \\cite{{orangesurf2026opreturnreport}} & Nonstandard OP\\_RETURN spike months before Feb.~2026 & "
          f"Mar.~2024, May 2025, Aug.~2025 & {'same 3 months and causes' if orep['spikes_match'] else 'differ'} \\\\",
          f"Taproot simultaneous control & Frozen $T_{{50}}$ / $T_{{80}}$ vs activation ({r7['activation_date']}) & Day 0 consensus & "
          f"{r7['curve']['T50']['d_primary']}~d / {signed(r7['curve']['T80']['d_primary'])}~d (0/{num(r7['blocks'])} unknown) \\\\",
          "\\bottomrule", "\\end{tabular}"]
    (TABLES_DIR / "table_validation.tex").write_text("\n".join(t3) + "\n", encoding="utf-8")

    # Table IV: AntPool & friends template-sharing test (O5, O6)
    ft = res["friends_test"]
    def fmt_lag(x):
        return "---" if x is None else signed(x)
    def fmt_d(x):
        return "never" if x is None else x
    def fmt_f1(x):
        return f"{x:,.1f}".replace(",", "{,}")
    t4 = ["% Generated by src/09_numbers.py -- do not edit by hand.",
          "\\begin{tabular}{@{}lrrrrrrr@{}}", "\\toprule",
          "Pool & Blocks & Sub-1 lag & TRUC & 1p1c / dust / P2A & TRUC blocks before & \\multicolumn{2}{c}{Runes P2A (Jul+ 2026)} \\\\",
          " & (850k--974k) & (days) & from & from & adoption, obs / exp & carrying / total & share \\\\", "\\midrule"]
    a = ft["antpool"]
    ar = a["r3_runes_jul"]
    t4.append(f"AntPool (reference) & {num(a['blocks'])} & 0 ({a['r5_regime']}) & {a['R1_TRUC_V3']} & "
              f"{a['R3_P2A_SPEND'] if a['R10_ZERO_FEE_PARENT_1P1C'] == a['R4_EPHEMERAL_DUST'] == a['R3_P2A_SPEND'] else 'mixed'} & {a['truc_opp_before_regime']['obs']} / {fmt_f1(a['truc_opp_before_regime']['exp'])} & "
              f"{num(ar['carrying_blocks'])} / {num(ar['blocks'])} & {pct(ar['carrying_blocks'] / ar['blocks'], 1)}\\% \\\\")
    t4.append("\\midrule")
    for r in ft["rows"]:
        name = pool_label(r["pool"]) + ("$^{\\dagger}$" if r["pool"] == "luxor" else "")
        c_other = r["R3_P2A_SPEND"] if (r["R10_ZERO_FEE_PARENT_1P1C"] == r["R4_EPHEMERAL_DUST"] == r["R3_P2A_SPEND"]) else "mixed"
        if r["R10_ZERO_FEE_PARENT_1P1C"] is None:
            c_other = "never"
        opp = r["truc_opp_before_regime"]
        rb, rc = r["r3_runes_jul_blocks"], r["r3_runes_jul_carrying"]
        r_share = "---" if rb == 0 else f"{pct(rc / rb, 1)}\\%"
        t4.append(f"{name} & {num(r['blocks'])} & {fmt_lag(r['r5_lag_days_vs_antpool'])} & {fmt_d(r['R1_TRUC_V3'])} & "
                  f"{c_other} & {opp['obs']} / {fmt_f1(opp['exp'])} & "
                  f"{num(rc)} / {num(rb)} & {r_share} \\\\")
    t4.append("\\midrule")
    rn = res["r3_runes_compound"]["summary"]
    wl, nl = ft["with_luxor"], ft["without_luxor"]
    rwl, rnl = rn["friends_never_code_with_luxor"], rn["friends_never_code_without_luxor"]
    t4.append(f"Holdouts (7, with Luxor) & {num(sum(r['blocks'] for r in ft['rows'] if not r['adopted_any_code_rule']))} & "
              f"{signed(wl['sub1_lag_min'])}..{signed(wl['sub1_lag_max'])} & 0 / 7 & 0 / 7 & "
              f"{wl['never_code_truc_obs']} / {fmt_f1(wl['never_code_truc_exp'])} & "
              f"{num(rwl['carrying_blocks'])} / {num(rwl['blocks'])} & 0.0\\% \\\\")
    t4.append(f"Holdouts (6, excl.\\ Luxor) & {num(sum(r['blocks'] for r in ft['rows'] if not r['adopted_any_code_rule'] and r['pool'] != 'luxor'))} & "
              f"{signed(nl['sub1_lag_min'])}..{signed(nl['sub1_lag_max'])} & 0 / 6 & 0 / 6 & "
              f"{nl['never_code_truc_obs']} / {fmt_f1(nl['never_code_truc_exp'])} & "
              f"{num(rnl['carrying_blocks'])} / {num(rnl['blocks'])} & 0.0\\% \\\\")
    t4 += ["\\bottomrule", "\\end{tabular}"]
    (TABLES_DIR / "table_templates.tex").write_text("\n".join(t4) + "\n", encoding="utf-8")

    # Appendix Table: 54-cell sensitivity grid summary
    ta = ["% Generated by src/09_numbers.py -- do not edit by hand.",
          "\\begin{tabular}{@{}lcccccc@{}}", "\\toprule",
          "Rule & Frozen $(W, s, m)$ & Rel.\\ $T_{50}$ & Same sign & Rel.\\ $T_{50}$ range & Abs.\\ $T_{50}$ & Status \\\\", "\\midrule"]
    all_rules = list(TABLE_ORDER) + ["R3_P2A_SPEND_UNFILTERED", "R6_OP_RETURN_UNCAPPED"]
    pref_lbl = {rid: PREFIX[rid][1] for rid in all_rules}
    for rid in all_rules:
        e = res["rules"][rid]
        fz = e["frozen"]
        rb = e["robustness"]
        rng = f"{rb['T50_range_relative'][0]}..{rb['T50_range_relative'][1]}" if rb["T50_range_relative"] else "---"
        ta.append(f"{pref_lbl[rid]} & $({fz['W']}, {fz['s']}, {fz['m']})$ & "
                  f"{rb['relative_cells_with_T50']}/{rb['relative_cells']} & "
                  f"{rb['relative_cells_same_sign']}/{rb['relative_cells_with_T50']} & {rng} & "
                  f"{rb['absolute_cells_with_T50']}/{rb['relative_cells']} & {rb['flag']} \\\\")
    ta.append("\\midrule")
    r9p = r9["frozen"]["params"]
    t9_cells = [c for c in r9["grid"] if c["ref"] == "relative" and c["T50"] is not None]
    t9_same = sum(c["T50"]["d_primary"] > 0 for c in t9_cells)
    t9_abs = [c for c in r9["grid"] if c["ref"] == "absolute" and c["T50"] is not None]
    t9_dates = sorted(c["T50"]["date"] for c in t9_cells)
    ta.append(f"OP\\_RETURN 41--80~B (2015) & $({r9p['W']}, {r9p['s']}, {r9p['m']})$ & {len(t9_cells)}/27 & "
              f"{t9_same}/{len(t9_cells)} & {t9_dates[0]}..{t9_dates[-1]} & {len(t9_abs)}/27 & robust \\\\")
    ta += ["\\bottomrule", "\\end{tabular}"]
    (TABLES_DIR / "table_sensitivity.tex").write_text("\n".join(ta) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

"""
Stage 08b: the relay network beside the miners. For each rule, the share of reachable nodes whose client
version relays it by default, its node T50/T80, and how those dates sit against Core's release and the hashrate T50.

  python3 src/08b_node_adoption.py      # seconds; needs stages 00 (extract), 02b (mapping) and 06 (results.json)

Inputs (read-only):
  NODE_EXTRACT_DIR/kit_node_groups_daily.parquet   frozen KIT DSN counts (stage 00), md5 checked against config.py
  data/node_rule_mapping.json                      Core and Knots release -> rules relayed by default (stage 02b)
  data/results.json                                hashrate curves and T50/T80 (stage 06)
  data/node_crosscheck_external.json               btcnodes.io and bitnod.es counts on four dates (aggregated external snapshots)
Output: data/node_adoption.json.

Definitions (written into the output):
  * A node relays a rule when its announced release relays it under default settings (stage 02b). Core: real
    releases only; Core master builds (x.99) and versions that were never released are "unmapped". Knots: the
    tagged build with the same base version and build date, or, for an untagged build, the build date against the
    first Knots tag that relays the rule (every later tag relays it too; checked in stage 02b). Other clients
    (btcd, bcoin, libbitcoin, forks, crawlers) are left out of the primary share; their share is reported, and the
    `with_ua` denominator counts them (and unmapped nodes) as not relaying, a lower bound.
  * Primary scope: KIT's daily primary snapshot, clearnet, every listed peer (`listed`), fleets removed
    (fleet_flag or svc_mismatch). Variants: with fleets; connections <= 30 days old; `with_ua` denominator;
    a trailing 30-day mean of the daily share (the hashrate curves use a trailing 4,320-block, about 30-day, window
    for pool weights; a node count needs no such window, so the raw daily share is primary).
  * Node T50/T80 = first snapshot day whose share is >= 0.5 / 0.8, the same first-crossing rule as the hashrate
    T50/T80 (estimator.tlevels). Shares are counts of nodes, not hashrate.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (DATA_DIR, NODE_EXTRACT_DATA_DATE, NODE_EXTRACT_DIR, NODE_EXTRACT_MD5, NODE_EXTRACT_NAME,  # noqa: E402
                    NODE_EXTRACT_VERSION, V30_DATE)

MAPPING = DATA_DIR / "node_rule_mapping.json"
RESULTS = DATA_DIR / "results.json"
XCHECK = DATA_DIR / "node_crosscheck_external.json"
OUT = DATA_DIR / "node_adoption.json"
RULES = ["R1_TRUC_V3", "R3_P2A_SPEND", "R4_EPHEMERAL_DUST", "R5_SUB_1_SAT_VB", "R6_OP_RETURN_UNCAPPED",
         "R6A_OP_RETURN_SINGLE_BIG", "R6B_OP_RETURN_MULTI", "R7_TAPROOT_SPEND", "R8_FULL_RBF_DEFAULT",
         "R10_ZERO_FEE_PARENT_1P1C"]
SERIES_FROM = "2021-01-01"
SMOOTH_DAYS, SMOOTH_MIN = 30, 10
LEVELS = (0.5, 0.8)


def md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def vkey(v) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v)))


def line_of(v: str) -> str:
    k = vkey(v)
    return f"0.{k[1]}" if k[0] == 0 else str(k[0])


class Mapper:
    def __init__(self, m: dict):
        self.m = m
        self.core_ver = {r["tag"]: r["version"] for r in m["core_releases"]}
        self.knots_tags = {(r["version"], r["knots_date"]): r for r in m["knots_releases"]}

    def core(self, version: str, rid: str) -> bool:
        c = self.m["rules"][rid]["core"]
        lines = c["first_by_release_line"]
        v, ln = vkey(version), line_of(version)
        if ln in lines:
            return v >= vkey(lines[ln]["version"])
        first = vkey(self.core_ver[c["first_release"]["tag"]])
        return bool(c["no_gaps_after_first"]) and v > first

    def knots(self, version: str, kdate: str, rid: str) -> tuple[bool, str]:
        hit = self.knots_tags.get((version, kdate))
        if hit is not None:
            return hit["relays"][rid], "tag"
        k = self.m["rules"][rid]["knots"]
        if not k["first_release"]:
            return False, "date"
        first = next(r for r in self.m["knots_releases"] if r["tag"] == k["first_release"]["tag"])
        assert k["all_later_releases_relay"], rid
        return kdate >= first["knots_date"], "date"


def classify(df: pd.DataFrame, mp: Mapper) -> pd.DataFrame:
    """Adds `cls` (core, knots, other, unmapped, no_ua), `map_how` and one bool column per rule."""
    keys = ["client", "version", "knots_date", "dev_build", "release_known"]
    u = df[keys].drop_duplicates().reset_index(drop=True)
    cls, how, rel = [], [], {r: [] for r in RULES}
    for row in u.itertuples(index=False):
        kd = None if row.knots_date is None or pd.isna(row.knots_date) else str(row.knots_date)[:10]
        rk = row.release_known is not None and not pd.isna(row.release_known) and bool(row.release_known)
        if row.client == "Core" and rk and not row.dev_build and row.version:
            c, h, f = "core", "release", (lambda r: mp.core(row.version, r))
        elif row.client == "Knots" and kd and row.version:
            c = "knots"
            h = mp.knots(row.version, kd, RULES[0])[1]
            f = (lambda r: mp.knots(row.version, kd, r)[0])
        elif row.client in ("Core", "Knots"):
            c, h, f = "unmapped", None, (lambda r: False)
        elif row.client == "unknown":
            c, h, f = "no_ua", None, (lambda r: False)
        else:
            c, h, f = "other", None, (lambda r: False)
        cls.append(c)
        how.append(h)
        for r in RULES:
            rel[r].append(bool(f(r)))
    u["cls"], u["map_how"] = cls, how
    for r in RULES:
        u[r] = rel[r]
    return df.merge(u, on=keys, how="left", validate="many_to_one")


def daily(df: pd.DataFrame, extra: dict | None = None) -> pd.DataFrame:
    """Per date: counts by class, relaying counts per rule, service-bit counts."""
    w = df["nodes"]
    parts = {"n_core": w.where(df["cls"] == "core", 0), "n_knots": w.where(df["cls"] == "knots", 0),
             "n_other": w.where(df["cls"] == "other", 0), "n_unmapped": w.where(df["cls"] == "unmapped", 0),
             "n_no_ua": w.where(df["cls"] == "no_ua", 0)}
    for r in RULES:
        parts[f"relay_{r}"] = w.where(df[r] & df["cls"].isin(["core", "knots"]), 0)
    if extra:
        for k, mask in extra.items():
            parts[k] = w.where(mask, 0)
    agg = pd.DataFrame(parts).assign(date=df["date"]).groupby("date").sum()
    agg["n_mapped"] = agg["n_core"] + agg["n_knots"]
    agg["n_with_ua"] = agg["n_mapped"] + agg["n_other"] + agg["n_unmapped"]
    return agg.sort_index()


def kit_with_all(df: pd.DataFrame) -> pd.DataFrame:
    return daily(df, {"bit26_all": df["svc_fullrbf"]})


def kit_ex_all(df: pd.DataFrame) -> pd.DataFrame:
    m = ~(df["fleet_flag"] | df["svc_mismatch"])
    return daily(df[m], {"bit26_all": df["svc_fullrbf"][m]})


def first_crossing(s: pd.Series, lvl: float):
    ok = s[s >= lvl]
    return None if ok.empty else ok.index[0]


def smooth(s: pd.Series) -> pd.Series:
    x = s.copy()
    x.index = pd.to_datetime(x.index)
    return x.rolling(f"{SMOOTH_DAYS}D", min_periods=SMOOTH_MIN).mean().set_axis(s.index)


def share_on(s: pd.Series, date: str, max_back: int = 14):
    """Share on the last snapshot day on or before `date` (within max_back days: KIT has gaps such as
    2025-07-15..07-28), else None. The date used is returned with the share."""
    d = pd.Timestamp(date).date()
    sub = s[[x <= d for x in s.index]]
    if sub.empty or (d - sub.index[-1]).days > max_back:
        return None
    return {"date": str(sub.index[-1]), "share": round(float(sub.iloc[-1]), 4)}


def days(a, b) -> int | None:
    return None if a is None or b is None else int((pd.Timestamp(a) - pd.Timestamp(b)).days)


def main() -> int:
    for name, want in NODE_EXTRACT_MD5.items():
        got = md5(NODE_EXTRACT_DIR / name)
        assert got == want, f"{name}: md5 {got} != pinned {want} (config.NODE_EXTRACT_MD5)"
    manifest = json.loads((NODE_EXTRACT_DIR / "MANIFEST.json").read_text())
    mp = Mapper(json.loads(MAPPING.read_text()))
    res = json.loads(RESULTS.read_text())

    g = pd.read_parquet(NODE_EXTRACT_DIR / "kit_node_groups_daily.parquet")
    for c in ("fleet_flag", "svc_mismatch", "active_connect_30d", "svc_fullrbf", "svc_libre_relay", "dev_build"):
        g[c] = g[c].fillna(False).astype(bool)
    g["release_known"] = g["release_known"].astype(object).where(g["release_known"].notna(), None)
    g["date"] = pd.to_datetime(g["snapshot_date"]).dt.date
    assert set(g["net"].unique()) <= {"ipv4", "ipv6"}, g["net"].unique()     # primary KIT files are clearnet only
    g = classify(g, mp)
    knots_by_date = g[g["cls"] == "knots"].groupby("map_how")["nodes"].sum().to_dict()

    extra = {"bit26_all": g["svc_fullrbf"], "bit26_core": g["svc_fullrbf"] & (g["cls"] == "core"),
             "bit26_knots": g["svc_fullrbf"] & (g["cls"] == "knots"), "bit29_all": g["svc_libre_relay"],
             "knots_relays_r8": (g["cls"] == "knots") & g["R8_FULL_RBF_DEFAULT"],
             "core_relays_r8": (g["cls"] == "core") & g["R8_FULL_RBF_DEFAULT"]}
    scopes = {}
    for fleet in ("ex_fleet", "with_fleet"):
        for active in ("listed", "connect_le_30d"):
            m = pd.Series(True, index=g.index)
            if fleet == "ex_fleet":
                m &= ~(g["fleet_flag"] | g["svc_mismatch"])
            if active == "connect_le_30d":
                m &= g["active_connect_30d"]
            sub = g[m]
            scopes[(fleet, active)] = daily(sub, {k: v[m] for k, v in extra.items()})
    P = scopes[("ex_fleet", "listed")]

    out = {
        "generated_by": "src/08b_node_adoption.py",
        "extract": {"name": NODE_EXTRACT_NAME, "dataset_version": NODE_EXTRACT_VERSION, "dir": str(NODE_EXTRACT_DIR),
                    "md5": NODE_EXTRACT_MD5, "created_at": manifest["created_at"], "data_dates": manifest["data_dates"],
                    "source": manifest["source"], "parser_version": manifest["parser_version"],
                    "curate_version": manifest["curate_version"]},
        "data_date": NODE_EXTRACT_DATA_DATE,
        "definitions": {
            "relays": "the announced release relays the rule under default settings (data/node_rule_mapping.json)",
            "primary": "KIT primary daily snapshot, clearnet, listed peers, ex_fleet, share = relaying / (Core + "
                       "Knots nodes with a mapped release), raw daily share, first crossing",
            "variants": {"fleet": ["ex_fleet", "with_fleet"], "active": ["listed", "connect_le_30d"],
                         "denominator": {"mapped": "Core + Knots with a mapped release",
                                         "with_ua": "every node with a user agent; other clients and unmapped "
                                                    "versions count as not relaying (lower bound)"},
                         "smoothing": {"raw": "daily share",
                                       "trailing30": f"mean of the daily shares over the trailing {SMOOTH_DAYS} "
                                                     f"calendar days, at least {SMOOTH_MIN} snapshots"}},
            "T": "first snapshot day with share >= level (same first-crossing rule as the hashrate curves)",
            "gaps": "KIT has no snapshots 2023-12-17..2024-04-25 and in 33 shorter gaps; series show gaps as gaps"},
        "knots_mapping_rows": {k: int(v) for k, v in knots_by_date.items()},
        "rules": {}, "series": {}, "knots": {}, "r8": {}, "others": {}, "crosscheck": {}}

    # --- per rule: node T50/T80 under every variant, against Core and the hashrate -----------------------------------
    mapping = mp.m["rules"]
    for rid in RULES:
        core_first = mapping[rid]["core"]["first_release"]
        knots_first = mapping[rid]["knots"]["first_release"]
        if rid == "R7_TAPROOT_SPEND":
            hc = res["R7_taproot_baseline"]["curve"]
            hash_ref = {"T50": hc["T50"] and hc["T50"]["date"], "T80": hc["T80"] and hc["T80"]["date"],
                        "activation": res["R7_taproot_baseline"]["activation_date"]}
        elif rid == "R8_FULL_RBF_DEFAULT":
            hash_ref = {"T50": None, "T80": None, "note": "not observable on-chain"}
        else:
            hc = res["rules"][rid]["curve"]
            hash_ref = {"T50": hc["T50"] and hc["T50"]["date"], "T80": hc["T80"] and hc["T80"]["date"],
                        "share_end": hc["share_end"], "adopted_share_at_v30": res["rules"][rid]["adopted_share_at_v30"]}
        variants = {}
        for (fleet, active), D in scopes.items():
            for den in ("mapped", "with_ua"):
                s = (D[f"relay_{rid}"] / D[f"n_{den}"]).where(D[f"n_{den}"] > 0)
                for sm in ("raw", "trailing30"):
                    x = s if sm == "raw" else smooth(s)
                    key = f"{fleet}/{active}/{den}/{sm}"
                    v = {}
                    for lvl in LEVELS:
                        t = first_crossing(x.dropna(), lvl)
                        v[f"T{int(lvl * 100)}"] = None if t is None else {
                            "date": str(t), "d_core": days(t, core_first["date"]),
                            "d_hash_T50": days(t, hash_ref.get("T50")) if hash_ref.get("T50") else None}
                    v["share_end"] = round(float(x.dropna().iloc[-1]), 4)
                    variants[key] = v
        s_p = (P[f"relay_{rid}"] / P["n_mapped"]).where(P["n_mapped"] > 0).dropna()
        s_w = scopes[("with_fleet", "listed")]
        s_w = (s_w[f"relay_{rid}"] / s_w["n_mapped"]).where(s_w["n_mapped"] > 0).dropna()
        at = {"core_first_release": share_on(s_p, core_first["date"])}
        for k in ("T50", "T80", "activation"):
            if hash_ref.get(k):
                at[f"hash_{k}"] = share_on(s_p, hash_ref[k])
                at[f"hash_{k}_with_fleet"] = share_on(s_w, hash_ref[k])
        at["v30_tag"] = share_on(s_p, V30_DATE)
        at["data_end"] = share_on(s_p, NODE_EXTRACT_DATA_DATE)
        prim = variants["ex_fleet/listed/mapped/raw"]
        tvals = [v["T50"]["date"] for v in variants.values() if v["T50"]]
        out["rules"][rid] = {
            "core_first_release": core_first, "knots_first_release": knots_first,
            "registry_primary": mapping[rid]["core"]["registry_primary"],
            "hash": hash_ref, "node": prim, "variants": variants, "share_at": at,
            "node_T50_range_all_variants": [min(tvals), max(tvals)] if tvals else None,
            "variants_with_T50": len(tvals)}
        print(f"{rid:26s} node T50 {prim['T50'] and prim['T50']['date']} (d_core {prim['T50'] and prim['T50']['d_core']},"
              f" d_hash {prim['T50'] and prim['T50']['d_hash_T50']}) T80 {prim['T80'] and prim['T80']['date']} "
              f"end {prim['share_end']} | hash T50 {hash_ref.get('T50')} | at hash T50 {at.get('hash_T50')}")

    # --- series for the figure (2021 on), primary and with fleets ------------------------------------------------------
    Wf = scopes[("with_fleet", "listed")]
    keep = [d for d in P.index if str(d) >= SERIES_FROM]
    ser = {"dates": [str(d) for d in keep]}
    for rid in RULES:
        ser[rid] = [None if not P.loc[d, "n_mapped"] else round(P.loc[d, f"relay_{rid}"] / P.loc[d, "n_mapped"], 4)
                    for d in keep]
        ser[f"{rid}__with_fleet"] = [None if not Wf.loc[d, "n_mapped"] else
                                     round(Wf.loc[d, f"relay_{rid}"] / Wf.loc[d, "n_mapped"], 4) for d in keep]
        ser[f"{rid}__trailing30"] = [None if pd.isna(v) else round(float(v), 4) for v in
                                     smooth((P[f"relay_{rid}"] / P["n_mapped"]).where(P["n_mapped"] > 0)).loc[keep]]
    out["series"] = ser

    # --- Knots: node-level dissent on OP_RETURN (Q2) ---------------------------------------------------------------
    def frac(D, num, den):
        return (D[num] / D[den]).where(D[den] > 0)
    kn = {}
    for (fleet, active), D in scopes.items():
        if active != "listed":
            continue
        kn[fleet] = {"of_with_ua": frac(D, "n_knots", "n_with_ua"), "of_mapped": frac(D, "n_knots", "n_mapped"),
                     "not_relaying_r6_of_mapped": 1 - frac(D, "relay_R6_OP_RETURN_UNCAPPED", "n_mapped")}
    ks = {"dates": ser["dates"]}
    for fleet, d in kn.items():
        for k, s in d.items():
            ks[f"{k}__{fleet}"] = [None if pd.isna(s.get(x)) else round(float(s.get(x)), 4) for x in keep]
    marks = {"v30_tag": V30_DATE, "hash_R6_T50": out["rules"]["R6_OP_RETURN_UNCAPPED"]["hash"]["T50"],
             "data_end": NODE_EXTRACT_DATA_DATE, "2025-06-16": "2025-06-16", "2025-09-09": "2025-09-09"}
    summ = {}
    for name, d in marks.items():
        summ[name] = {f"{k}__{fleet}": share_on(s.dropna(), d) for fleet, dd in kn.items() for k, s in dd.items()}
    pk = kn["ex_fleet"]["of_with_ua"].dropna()
    pk = pk[[str(x) >= "2024-01-01" for x in pk.index]]
    summ["max_since_2024_ex_fleet"] = {"date": str(pk.idxmax()), "share": round(float(pk.max()), 4)}
    pkw = kn["with_fleet"]["of_with_ua"].dropna()
    pkw = pkw[[str(x) >= "2024-01-01" for x in pkw.index]]
    summ["max_since_2024_with_fleet"] = {"date": str(pkw.idxmax()), "share": round(float(pkw.max()), 4)}
    out["knots"] = {"series": ks, "at": summ}

    # --- R8 full-RBF: default share and service bit 26 over time (Q3) -----------------------------------------------
    r8 = {"dates": ser["dates"]}
    for col in ("bit26_all", "bit26_core", "bit26_knots", "bit29_all", "n_with_ua", "n_mapped",
                "relay_R8_FULL_RBF_DEFAULT", "knots_relays_r8", "core_relays_r8"):
        r8[col] = [int(P.loc[d, col]) for d in keep]
        r8[f"{col}__with_fleet"] = [int(Wf.loc[d, col]) for d in keep]
    r8_at = {}
    for name, d in {"core_v28": mapping["R8_FULL_RBF_DEFAULT"]["core"]["first_release"]["date"],
                    "knots_25_1": mapping["R8_FULL_RBF_DEFAULT"]["knots"]["first_release"]["date"],
                    "2024-12-31": "2024-12-31", "2025-06-30": "2025-06-30", "data_end": NODE_EXTRACT_DATA_DATE}.items():
        row = {}
        for sc, D in (("ex_fleet", P), ("with_fleet", Wf)):
            dd = [x for x in D.index if x <= pd.Timestamp(d).date()]
            if not dd or (pd.Timestamp(d).date() - dd[-1]).days > 7:
                continue
            x = D.loc[dd[-1]]
            row[sc] = {"date": str(dd[-1]), "relay_share_mapped": round(x["relay_R8_FULL_RBF_DEFAULT"] / x["n_mapped"], 4),
                       "bit26": int(x["bit26_all"]), "bit26_knots": int(x["bit26_knots"]),
                       "bit26_core": int(x["bit26_core"]), "bit26_share_with_ua": round(x["bit26_all"] / x["n_with_ua"], 4),
                       "bit29": int(x["bit29_all"]), "with_ua": int(x["n_with_ua"])}
        r8_at[name] = row
    b26 = P["bit26_all"]
    b26 = b26[[str(x) >= "2022-01-01" for x in b26.index]]
    r8_at["bit26_max_since_2022"] = {"date": str(b26.idxmax()), "nodes": int(b26.max())}
    out["r8"] = {"series": r8, "at": r8_at,
                 "note": "bit 26 (NODE_REPLACE_BY_FEE) is not set by Core; Knots sets it when its RBF policy is "
                         "'always' (v25.1.knots20231115 to v29.1.knots20250903; not from v29.2.knots20251010, init.cpp), and Peter Todd's full-RBF peering "
                         "patches and Libre Relay set it. It counts advertisements, not behaviour."}

    # --- other clients and unmapped versions -------------------------------------------------------------------------
    oth = {}
    for name, d in {"core_v28": "2024-10-01", "v30_tag": V30_DATE, "data_end": NODE_EXTRACT_DATA_DATE}.items():
        for sc, D in (("ex_fleet", P), ("with_fleet", Wf)):
            dd = [x for x in D.index if x <= pd.Timestamp(d).date()]
            x = D.loc[dd[-1]]
            oth.setdefault(name, {})[sc] = {"date": str(dd[-1]), "with_ua": int(x["n_with_ua"]),
                                            "other_share": round(x["n_other"] / x["n_with_ua"], 4),
                                            "unmapped_share": round(x["n_unmapped"] / x["n_with_ua"], 4),
                                            "knots_share": round(x["n_knots"] / x["n_with_ua"], 4)}
    recent = P[[str(x) >= "2024-06-01" for x in P.index]]
    oth["max_other_share_since_2024_06"] = round(float((recent["n_other"] / recent["n_with_ua"]).max()), 4)
    oth["max_unmapped_share_since_2024_06"] = round(float((recent["n_unmapped"] / recent["n_with_ua"]).max()), 4)
    out["others"] = oth

    # --- cross-check against btcnodes.io and bitnod.es on four dates --------------------------------------------------
    xc = json.loads(XCHECK.read_text())
    X = pd.DataFrame(xc["rows"])
    X["knots_date"] = X["knots_date"].where(X["knots_date"].notna(), None)
    X["release_known"] = X["release_known"].astype(object).where(X["release_known"].notna(), None)
    X["dev_build"] = X["dev_build"].fillna(False).astype(bool)
    X["svc_fullrbf"] = X["svc_fullrbf"].fillna(False).astype(bool)
    X = classify(X, mp)
    metrics = {"knots_of_with_ua": lambda D: D["n_knots"] / D["n_with_ua"],
               "R1_TRUC_V3": lambda D: D["relay_R1_TRUC_V3"] / D["n_mapped"],
               "R4_EPHEMERAL_DUST": lambda D: D["relay_R4_EPHEMERAL_DUST"] / D["n_mapped"],
               "R5_SUB_1_SAT_VB": lambda D: D["relay_R5_SUB_1_SAT_VB"] / D["n_mapped"],
               "R6_OP_RETURN_UNCAPPED": lambda D: D["relay_R6_OP_RETURN_UNCAPPED"] / D["n_mapped"],
               "R8_FULL_RBF_DEFAULT": lambda D: D["relay_R8_FULL_RBF_DEFAULT"] / D["n_mapped"],
               "bit26_of_with_ua": lambda D: D["bit26_all"] / D["n_with_ua"]}
    # Variant "ex_27_0_0": drop Core /Satoshi:27.0.0/ in every source. The AS63949 host group announces exactly this
    # string; btcnodes.io and bitnod.es count about 1,000 of its hosts in May-July 2026, KIT's monitor mostly does
    # not (it lists open connections, and the group drops idle ones), so the raw comparison mixes a
    # vantage difference into every share.
    is27 = (g["client"] == "Core") & (g["version"] == "27.0.0")
    xdates = {pd.Timestamp(d).date() for d in X["date"].unique()}
    gx = g[g["date"].isin(xdates)]
    kit_variants = {"all": {"with_fleet": kit_with_all(gx), "ex_fleet": kit_ex_all(gx)},
                    "ex_27_0_0": {"with_fleet": kit_with_all(gx[~is27.loc[gx.index]]),
                                  "ex_fleet": kit_ex_all(gx[~is27.loc[gx.index]])}}
    clear_med = X.groupby(["source", "date"])["nodes"].sum().groupby("source").median()
    rows = []
    for (src, date), sub0 in X.groupby(["source", "date"]):
        incomplete = bool(sub0["nodes"].sum() < 0.8 * clear_med[src])
        for var in ("all", "ex_27_0_0"):
            sub = sub0 if var == "all" else sub0[~((sub0["client"] == "Core") & (sub0["version"] == "27.0.0"))]
            D = daily(sub.assign(date=date), {"bit26_all": sub["svc_fullrbf"]}).iloc[0]
            kd = pd.Timestamp(date).date()
            for mname, f in metrics.items():
                r = {"date": date, "source": src, "variant": var, "metric": mname, "value": round(float(f(D)), 4),
                     "with_ua": int(D["n_with_ua"]), "incomplete_file": incomplete}
                for sc, S in kit_variants[var].items():
                    r[f"kit_{sc}"] = round(float(f(S.loc[kd])), 4) if kd in S.index else None
                r["diff_pp_vs_kit_with_fleet"] = None if r["kit_with_fleet"] is None else \
                    round(100 * (r["value"] - r["kit_with_fleet"]), 2)
                rows.append(r)
    xdf = pd.DataFrame(rows)
    summ = {}
    for var in ("all", "ex_27_0_0"):
        ok = xdf[(xdf["variant"] == var) & ~xdf["incomplete_file"]]
        rm = ok[ok["metric"].str.startswith("R")]["diff_pp_vs_kit_with_fleet"].abs()
        km = ok[ok["metric"] == "knots_of_with_ua"]["diff_pp_vs_kit_with_fleet"].abs()
        summ[var] = {"rule_share_max_abs_pp": round(float(rm.max()), 2),
                     "rule_share_median_abs_pp": round(float(rm.median()), 2),
                     "knots_share_max_abs_pp": round(float(km.max()), 2),
                     "knots_share_median_abs_pp": round(float(km.median()), 2),
                     "kit_minus_other_mean_pp": round(float(-ok[ok["metric"].str.startswith("R")]
                                                            ["diff_pp_vs_kit_with_fleet"].mean()), 2),
                     "n_source_dates": int(ok.groupby(["source", "date"]).ngroups)}
    c27 = X[(X["client"] == "Core") & (X["version"] == "27.0.0")].groupby(["source", "date"])["nodes"].sum()
    k27 = g[is27 & g["date"].isin(xdates)].groupby("date")["nodes"].sum()
    out["crosscheck"] = {
        "sources": xc["files"], "credits": xc["credits"], "archive": xc["archive"], "rows": rows,
        "summary_excluding_incomplete_files": summ,
        "core_27_0_0_hosts": {"external": {f"{a}|{b}": int(v) for (a, b), v in c27.items()},
                              "kit_with_fleet": {str(k): int(v) for k, v in k27.items()}},
        "dates": sorted(xdf["date"].unique().tolist()),
        "incomplete_files": sorted({f"{r['source']}|{r['date']}" for r in rows if r["incomplete_file"]}),
        "note": "KIT with fleets is compared, because the other crawlers count every reachable host. A file whose "
                "clearnet count is below 80% of its source's median is flagged incomplete (btcnodes.io 2026-11-15) "
                "and left out of the summary."}
    out["crosscheck"]["max_abs_diff_pp_rule_shares"] = summ["all"]["rule_share_max_abs_pp"]
    print("cross-check:", json.dumps(summ))
    OUT.write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

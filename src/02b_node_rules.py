"""
Stage 02b: which Bitcoin Core and Bitcoin Knots releases relay each rule by default.

  python3 src/02b_node_rules.py        # about a minute; reads BITCOIN_REPO and KNOTS_REPO with `git show` only

For every final release tag of Core (v0.20.0 on) and of Knots (every `*.knots*` tag that is not an rc or a
release-notes tag), each rule's default is decided by explicit source checks: a regex that must (or must not) match a
file at that tag. Core rules reuse the code checks in data/policy_registry.json (stage 02), so a node counts as
relaying a rule on exactly the evidence that dates the rule for miners; R8 adds the v29.0 removal of the option.
Knots gets its own checks: its defaults differ from Core's. Every check records file:line at
the tag, so each entry is citable as `<tag>:<file>:<line>`.

Output: data/node_rule_mapping.json.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import BITCOIN_REPO, DATA_DIR, KNOTS_REPO, KNOTS_URL  # noqa: E402

REGISTRY = DATA_DIR / "policy_registry.json"
OUT = DATA_DIR / "node_rule_mapping.json"
NODE_RULES = ["R1_TRUC_V3", "R3_P2A_SPEND", "R4_EPHEMERAL_DUST", "R5_SUB_1_SAT_VB", "R6_OP_RETURN_UNCAPPED",
              "R6A_OP_RETURN_SINGLE_BIG", "R6B_OP_RETURN_MULTI", "R7_TAPROOT_SPEND", "R8_FULL_RBF_DEFAULT",
              "R10_ZERO_FEE_PARENT_1P1C"]

# --- checks --------------------------------------------------------------------------------------------------------
# A check is (file, regex, expect): expect True = must match, False = must not match. A rule's default is "relays"
# when every check of one alternative holds ("any" of "all"s). An absent file never matches.


R7_ALTS = [[("src/chainparams.cpp", r"min_activation_height = 709632", True)],
           [("src/kernel/chainparams.cpp", r"min_activation_height = 709632", True)],
           [("src/kernel/chainparams.cpp", r"MinBIP9WarningHeight = 711648; // taproot activation height", True)]]


def core_checks(reg: dict) -> dict:
    out = {}
    for rid in NODE_RULES:
        r = reg[rid]
        alt = [(c["file"], c["pattern"], True) for c in r["code_checks"]]
        out[rid] = [alt]
    # TRUC: v32.0 writes the TRUC size constant with a digit separator (TRUC_MAX_VSIZE{10'000}); same rule
    out["R1_TRUC_V3"].append([("src/policy/policy.h", r"TX_MAX_STANDARD_VERSION\{3\}", True),
                              ("src/policy/truc_policy.h", r"TRUC_MAX_VSIZE\{10'000\}", True),
                              ("src/policy/truc_policy.h", r"TRUC_CHILD_MAX_VSIZE\{1000\}", True)])
    # R7: chainparams moved to src/kernel/ (v24.0) and the deployment was later buried; the activation height stays
    out["R7_TAPROOT_SPEND"] = R7_ALTS
    # R8: v28.0 sets -mempoolfullrbf to 1 by default; v29.0 removes the option and always allows replacement
    # (v29.0:doc/release-notes.md "the option has been removed, making full replace-by-fee the standard behavior").
    out["R8_FULL_RBF_DEFAULT"] = [
        [("src/kernel/mempool_options.h", r"DEFAULT_MEMPOOL_FULL_RBF\{true\}", True)],
        [("src/validation.cpp", r"m_allow_replacement", True),
         ("src/validation.cpp", r"SignalsOptInRBF", False),
         ("src/kernel/mempool_options.h", r"full_rbf", False)],
    ]
    return out


# Knots: the v3 version must be standard and -mempooltruc must not default to "reject"; zero-fee transactions are
# admitted below -minrelaytxfee only when -mempooltruc=enforce (validation.cpp), which is not the default, so the
# zero-fee parents of R4 and R10 are not relayed by default; -permitephemeral defaults to "anchor,-send,-dust".
KNOTS_ZERO_FEE_NEEDS_ENFORCE = ("src/validation.cpp",
                                r"\(ws\.m_ptx->version != TRUC_VERSION \|\| m_pool\.m_opts\.truc_policy != "
                                r"TRUCPolicy::Enforce\) && ws\.m_modified_fees < m_pool\.m_opts\.min_relay_feerate", True)
KNOTS_TRUC_DEFAULT_ACCEPT = ("src/kernel/mempool_options.h",
                             r"DEFAULT_MEMPOOL_TRUC_POLICY\{TRUCPolicy::Accept\}", True)
KNOTS = {
    "R1_TRUC_V3": [[("src/policy/policy.h", r"TX_MAX_STANDARD_VERSION\{3\}", True),
                    ("src/kernel/mempool_options.h", r"DEFAULT_MEMPOOL_TRUC_POLICY\{TRUCPolicy::(Accept|Enforce)\}",
                     True)]],
    "R3_P2A_SPEND": [[("src/policy/policy.cpp", r"IsPayToAnchor", True),
                      ("src/script/interpreter.cpp", r"IsPayToAnchor", True)]],
    # relays only if the ephemeral code exists AND a zero-fee parent is admitted by default AND dust is permitted
    "R4_EPHEMERAL_DUST": [[("src/policy/ephemeral_policy.cpp", r"PreCheckEphemeralTx|CheckEphemeralSpends", True),
                           ("src/policy/policy.h", r"DEFAULT_PERMITEPHEMERAL_DUST\{false\}", False),
                           (KNOTS_ZERO_FEE_NEEDS_ENFORCE[0], KNOTS_ZERO_FEE_NEEDS_ENFORCE[1], False)]],
    "R5_SUB_1_SAT_VB": [[("src/policy/policy.h", r"DEFAULT_MIN_RELAY_TX_FEE\{100\}", True),
                         ("src/policy/policy.h", r"DEFAULT_INCREMENTAL_RELAY_FEE\{100\}", True)]],
    "R6_OP_RETURN_UNCAPPED": [[("src/policy/policy.h",
                                r"MAX_OP_RETURN_RELAY\s*(=|\{)\s*(MAX_STANDARD_TX_WEIGHT|100'?000)", True)]],
    "R6A_OP_RETURN_SINGLE_BIG": [[("src/policy/policy.h",
                                   r"MAX_OP_RETURN_RELAY\s*(=|\{)\s*(MAX_STANDARD_TX_WEIGHT|100'?000)", True)]],
    "R6B_OP_RETURN_MULTI": [[("src/policy/policy.cpp", r"multi-op-return", False),
                             ("src/policy/policy.cpp", r"IsStandardTx", True)]],
    "R7_TAPROOT_SPEND": R7_ALTS,
    "R8_FULL_RBF_DEFAULT": [[("src/kernel/mempool_options.h", r"DEFAULT_MEMPOOL_RBF_POLICY\{RBFPolicy::Always\}",
                              True)]],
    "R10_ZERO_FEE_PARENT_1P1C": [[("src/net_processing.cpp", r"1p1c|Find1P1CPackage|package_to_validate", True),
                                  (KNOTS_ZERO_FEE_NEEDS_ENFORCE[0], KNOTS_ZERO_FEE_NEEDS_ENFORCE[1], False)]],
}
# Context lines cited with the Knots entries (not decisive; the checks above are).
KNOTS_CONTEXT = {
    "R1_TRUC_V3": [("src/init.cpp", r'"-mempooltruc"')],
    "R4_EPHEMERAL_DUST": [("src/init.cpp", r'"-permitephemeral'), KNOTS_TRUC_DEFAULT_ACCEPT[:2],
                          KNOTS_ZERO_FEE_NEEDS_ENFORCE[:2]],
    "R10_ZERO_FEE_PARENT_1P1C": [KNOTS_TRUC_DEFAULT_ACCEPT[:2], KNOTS_ZERO_FEE_NEEDS_ENFORCE[:2]],
    "R5_SUB_1_SAT_VB": [("src/policy/policy.h", r"DEFAULT_MIN_RELAY_TX_FEE\{")],
    "R6_OP_RETURN_UNCAPPED": [("src/policy/policy.h", r"MAX_OP_RETURN_RELAY\s*(=|\{)")],
    "R6A_OP_RETURN_SINGLE_BIG": [("src/policy/policy.h", r"MAX_OP_RETURN_RELAY\s*(=|\{)")],
    "R6B_OP_RETURN_MULTI": [("src/policy/policy.cpp", r"multi-op-return")],
    "R8_FULL_RBF_DEFAULT": [("src/init.cpp", r"rbf_policy == RBFPolicy::Always")],
}


# --- git helpers ---------------------------------------------------------------------------------------------------
_cache: dict = {}


def show(repo: Path, tag: str, path: str) -> str | None:
    key = (str(repo), tag, path)
    if key not in _cache:
        p = subprocess.run(["git", "-C", str(repo), "show", f"{tag}:{path}"], capture_output=True)
        _cache[key] = p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None
    return _cache[key]


def find(repo: Path, tag: str, path: str, pattern: str) -> dict:
    text = show(repo, tag, path)
    if text is None:
        return {"cite": f"{tag}:{path}", "line": None, "match": False, "file": False}
    rx = re.compile(pattern)
    for n, line in enumerate(text.splitlines(), 1):
        if rx.search(line):
            return {"cite": f"{tag}:{path}:{n}", "line": n, "match": True, "file": True, "text": line.strip()[:160]}
    return {"cite": f"{tag}:{path}", "line": None, "match": False, "file": True}


def evaluate(repo: Path, tag: str, alts: list) -> tuple[bool, list]:
    ev_all = []
    for alt in alts:
        ev = []
        ok = True
        for path, pat, expect in alt:
            f = find(repo, tag, path, pat)
            f.update(pattern=pat, expect=expect, ok=(f["match"] == expect))
            ok &= f["ok"]
            ev.append(f)
        ev_all.append(ev)
        if ok:
            return True, ev
    return False, ev_all[0] if len(ev_all) == 1 else [e for alt in ev_all for e in alt]


def tags(repo: Path) -> list[tuple[str, str]]:
    out = subprocess.run(["git", "-C", str(repo), "for-each-ref", "--format=%(refname:short) %(creatordate:short)",
                          "refs/tags"], capture_output=True, text=True, check=True).stdout.split("\n")
    return [tuple(x.split()) for x in out if x.strip()]


def vkey(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v))


CORE_TAG = re.compile(r"^v(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?$")
KNOTS_TAG = re.compile(r"^v(\d+(?:\.\d+){1,3})\.knots(\d{8})$")


def core_tags() -> list[dict]:
    out = []
    for t, d in tags(BITCOIN_REPO):
        m = CORE_TAG.match(t)
        if not m:
            continue
        parts = [int(x) for x in m.groups() if x is not None]
        if parts[0] == 0 and parts[1] < 20:
            continue                                       # rules here start with v0.21.1 (R7); older lines relay none
        while len(parts) < 3:
            parts.append(0)
        version = ".".join(str(x) for x in parts)        # as announced in the user agent: /Satoshi:28.1.0/
        line = f"0.{parts[1]}" if parts[0] == 0 else str(parts[0])
        out.append({"tag": t, "date": d, "version": version, "release_line": line})
    return sorted(out, key=lambda x: vkey(x["version"]))


def knots_tags() -> list[dict]:
    out = []
    for t, d in tags(KNOTS_REPO):
        m = KNOTS_TAG.match(t)
        if not m:
            continue
        base = [int(x) for x in m.group(1).split(".")]
        if base[0] == 0 and base[1] < 20:
            continue
        while len(base) < 3:
            base.append(0)
        kd = m.group(2)
        out.append({"tag": t, "date": d, "version": ".".join(str(x) for x in base),
                    "knots_date": f"{kd[:4]}-{kd[4:6]}-{kd[6:]}",
                    "release_line": f"0.{base[1]}" if base[0] == 0 else str(base[0])})
    return sorted(out, key=lambda x: (x["knots_date"], vkey(x["version"])))


def main() -> int:
    registry = json.loads(REGISTRY.read_text())
    reg = {r["id"]: r for r in registry["rules"]}
    cchecks = core_checks(reg)
    res = {"generated_by": "src/02b_node_rules.py",
           "meaning": "relays = the release's default configuration accepts the rule's transactions into its mempool "
                      "and relays them (R8: replaces without the BIP 125 signal). A default is not a setting: an "
                      "operator can change most of these (registry setting_or_code).",
           "repos": {"core": {"path": str(BITCOIN_REPO), "url": "https://github.com/bitcoin/bitcoin",
                              "registry_newest_tag": registry["newest_tag"]},
                     "knots": {"path": str(KNOTS_REPO), "url": KNOTS_URL,
                               "head": subprocess.run(["git", "-C", str(KNOTS_REPO), "rev-parse", "HEAD"],
                                                      capture_output=True, text=True).stdout.strip()}},
           "rules": {}, "core_releases": [], "knots_releases": []}
    ct, kt = core_tags(), knots_tags()
    for t in ct:
        row = {**t, "relays": {}}
        for rid in NODE_RULES:
            ok, ev = evaluate(BITCOIN_REPO, t["tag"], cchecks[rid])
            row["relays"][rid] = ok
            t.setdefault("_ev", {})[rid] = ev
        res["core_releases"].append(row)
    for t in kt:
        row = {**t, "relays": {}}
        for rid in NODE_RULES:
            ok, ev = evaluate(KNOTS_REPO, t["tag"], KNOTS[rid])
            row["relays"][rid] = ok
            t.setdefault("_ev", {})[rid] = ev
        res["knots_releases"].append(row)
    for rows in (res["core_releases"], res["knots_releases"]):
        for r in rows:
            r.pop("_ev", None)

    for rid in NODE_RULES:
        entry = {"core": {}, "knots": {}}
        # Core: first relaying release per release line, and the rule as a version predicate
        lines: dict = {}
        for t in ct:
            if t["_ev"][rid] is not None and res_relays(res, "core", t["tag"], rid):
                lines.setdefault(t["release_line"], t)
        first_overall = min(lines.values(), key=lambda t: t["date"]) if lines else None
        monotone = all(res_relays(res, "core", t["tag"], rid) for t in ct
                       if t["release_line"] in lines and vkey(t["version"]) >= vkey(lines[t["release_line"]]["version"]))
        later_lines_all = all(res_relays(res, "core", t["tag"], rid) for t in ct
                              if first_overall and vkey(t["version"]) > vkey(first_overall["version"])
                              and t["release_line"] not in lines)
        entry["core"] = {
            "first_release": first_overall and {"tag": first_overall["tag"], "date": first_overall["date"]},
            "first_by_release_line": {k: {"tag": v["tag"], "date": v["date"], "version": v["version"]}
                                      for k, v in sorted(lines.items(), key=lambda kv: vkey(kv[1]["version"]))},
            "monotone_within_lines": monotone, "no_gaps_after_first": later_lines_all,
            "evidence_first": first_overall and first_overall["_ev"][rid],
            "evidence_before": last_without(ct, res, "core", rid, first_overall),
            "registry_primary": reg[rid]["core_dates"]["primary_first_release_incl_backports"],
        }
        # Knots
        kl = [t for t in kt if res_relays(res, "knots", t["tag"], rid)]
        kfirst = kl[0] if kl else None
        entry["knots"] = {
            "relays_in_any_release": bool(kl),
            "first_release": kfirst and {"tag": kfirst["tag"], "date": kfirst["date"]},
            "all_later_releases_relay": bool(kfirst) and all(res_relays(res, "knots", t["tag"], rid) for t in kt
                                                              if t["knots_date"] >= kfirst["knots_date"]),
            "evidence_first": kfirst and kfirst["_ev"][rid],
            "evidence_latest": kt[-1]["_ev"][rid],
            "evidence_before": last_without(kt, res, "knots", rid, kfirst),
            "context_latest": [find(KNOTS_REPO, kt[-1]["tag"], p, x) for p, x in KNOTS_CONTEXT.get(rid, [])],
        }
        res["rules"][rid] = entry
        kf = kfirst["tag"] if kfirst else "never"
        print(f"{rid:26s} core first {entry['core']['first_release']} lines {list(lines)}  knots {kf}")
    # sanity: Core's first relaying release must equal the registry's primary date (backports included)
    for rid in NODE_RULES:
        a = res["rules"][rid]["core"]["first_release"]
        b = reg[rid]["core_dates"]["primary_first_release_incl_backports"]
        assert a and a["tag"] == b["release"], (rid, a, b)
    OUT.write_text(json.dumps(res, indent=1) + "\n")
    print(f"wrote {OUT} ({len(ct)} Core tags, {len(kt)} Knots tags)")
    return 0


def res_relays(res: dict, client: str, tag: str, rid: str) -> bool:
    rows = res["core_releases"] if client == "core" else res["knots_releases"]
    return next(r for r in rows if r["tag"] == tag)["relays"][rid]


def last_without(rows: list, res: dict, client: str, rid: str, first) -> list | None:
    """Evidence at the newest release before `first` (or the newest release overall) that does not relay the rule."""
    cand = [t for t in rows if not res_relays(res, client, t["tag"], rid)
            and (first is None or t["date"] <= first["date"])]
    return cand[-1]["_ev"][rid] if cand else None


if __name__ == "__main__":
    sys.exit(main())

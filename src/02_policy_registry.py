"""
Stage 02: a verified registry of Bitcoin Core relay-policy rules, with git provenance. Reads BITCOIN_REPO, a clone with upstream tags
(`git fetch --tags https://github.com/bitcoin/bitcoin.git`; fetched 2026-11-10, v0.1..v32.1).
Read-only: only `git log`, `git tag --contains`, `git show <tag>:<path>`, `git ls-tree` and `git for-each-ref`.

For each rule the script records, and checks against the source tree:
  - the merge commit of the PR (found by its merge-message number), its date and the PR number;
  - the first final release tag (no rc) that contains that commit, with the tag date;
  - any older release line that got the change as a backport, from that line's release notes;
  - one or more source-code facts at the release tag that must be true (and false at the release before it);
  - setting_or_code: whether operators could reach the behaviour by configuration before the change, with
    tag:file:line evidence found by regex;
  - core_dates: primary = first release tag incl. backports; merge; major release.

Output: data/policy_registry.json (exit 1 if any check fails). About 15 s.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import BITCOIN_REPO as REPO, DATA_DIR  # noqa: E402

NOTES_REF = "v32.1"            # newest tag: holds doc/release-notes/release-notes-*.md for every release


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True, text=True).stdout


def show(tag: str, path: str) -> str:
    try:
        return git("show", f"{tag}:{path}")
    except subprocess.CalledProcessError:
        return ""


def vkey(tag: str):
    return tuple(int(x) for x in tag[1:].split("."))


FINAL = re.compile(r"^v\d+(\.\d+)+$")


def tag_date(tag: str) -> str:
    out = git("for-each-ref", "--format=%(taggerdate:short)|%(committerdate:short)", f"refs/tags/{tag}").strip()
    tagger, committer = out.split("|")
    return tagger or committer


def merge_commit(pr: int, ref: str) -> tuple[str, str, str]:
    pats = [f"Merge bitcoin/bitcoin#{pr}:", f"Merge #{pr}:", f"Merge pull request #{pr}"]
    for p in pats:
        out = git("log", ref, "--merges", "--fixed-strings", f"--grep={p}", "--format=%H|%cs|%s").strip()
        if out:
            line = out.splitlines()[-1]          # the earliest such merge on that ref
            sha, date, subj = line.split("|", 2)
            return sha, date, subj
    raise SystemExit(f"PR #{pr}: no merge commit found on {ref}")


def first_release(sha: str) -> str:
    tags = [t for t in git("tag", "--contains", sha).split() if FINAL.match(t)]
    if not tags:
        raise SystemExit(f"{sha}: in no final release")
    return min(tags, key=vkey)


def prev_release(tag: str) -> str:
    """The previous major release (vN.0 -> v(N-1).0; v0.x.y -> v0.(x-1).0)."""
    v = vkey(tag)
    if v[0] == 0:
        return f"v0.{v[1] - 1}.0" if len(v) > 2 and v[2] == 0 or v[1] > 0 else tag
    return f"v{v[0] - 1}.0"


def backports(pr: int, first: str) -> list[str]:
    files = [f for f in git("ls-tree", "--name-only", f"{NOTES_REF}:doc/release-notes/").split()
             if f.startswith("release-notes-") and f.endswith(".md")]
    hits = []
    for f in files:
        ver = f[len("release-notes-"):-3]
        if not re.match(r"^\d+(\.\d+)+$", ver):
            continue
        tag = "v" + ver
        if vkey(tag) >= vkey(first):
            continue
        if re.search(rf"#{pr}\b", show(NOTES_REF, f"doc/release-notes/{f}")):
            hits.append(tag)
    return sorted(hits, key=vkey)


# ---- the ten rules ---------------------------------------------------------------------------------------------------
# checks: (path, regex that must match at the release tag and must NOT match at the release before it)
RULES = [
    {"id": "R1_TRUC_V3", "category": "protocol_safety", "pr": 29496,
     "change": "TRUC (version 3) transactions become standard (BIP 431); TRUC rules from PR #28948",
     "related_prs": [28948],
     "checks": [("src/policy/policy.h", r"TX_MAX_STANDARD_VERSION\{3\}"),
                ("src/policy/truc_policy.h", r"TRUC_MAX_VSIZE\{10000\}"),
                ("src/policy/truc_policy.h", r"TRUC_CHILD_MAX_VSIZE\{1000\}")],
     "predicate": "txs.version = 3",
     "observable": True},
    {"id": "R2_P2A_CREATE", "category": "protocol_safety", "pr": 30352,
     "change": "Pay-to-Anchor output OP_1 <0x4e73> recognised as standard (TxoutType::ANCHOR); creating one was "
               "already standard as an unknown witness v1 program, spending it was not",
     "checks": [("src/script/script.cpp", r"IsPayToAnchor")],
     "predicate": "outputs.script = '\\x51\\x02\\x4e\\x73'::BLOB (script_len = 4)",
     "observable": True},
    {"id": "R3_P2A_SPEND", "category": "protocol_safety", "pr": 30352,
     "change": "spending a Pay-to-Anchor output (empty witness) becomes standard",
     "checks": [("src/policy/policy.cpp", r"IsPayToAnchor")],
     "predicate": "an input whose previous output is a P2A output (outputs_link.spend_tx_key of R2 outputs)",
     "observable": True},
    {"id": "R4_EPHEMERAL_DUST", "category": "protocol_safety", "pr": 30239,
     "change": "ephemeral dust: a zero-fee parent may carry one dust output if a child in the same package spends it",
     "checks": [("src/policy/ephemeral_policy.cpp", r"PreCheckEphemeralTx|CheckEphemeralSpends")],
     "predicate": "a non-OP_RETURN output below the dust threshold, in a tx paying 0 fee, spent in the same block",
     "observable": True},
    {"id": "R5_SUB_1_SAT_VB", "category": "fee_revenue", "pr": 33106,
     "change": "default -minrelaytxfee and -incrementalrelayfee lowered to 100 sat/kvB (0.1 sat/vB), "
               "-blockmintxfee to 1 sat/kvB (0.001 sat/vB)",
     "checks": [("src/policy/policy.h", r"DEFAULT_MIN_RELAY_TX_FEE\{100\}"),
                ("src/policy/policy.h", r"DEFAULT_INCREMENTAL_RELAY_FEE\{100\}"),
                ("src/policy/policy.h", r"DEFAULT_BLOCK_MIN_TX_FEE\{1\}")],
     "predicate": "0.1 <= txs_link.fee / txs.vsize < 1.0, no output spent in the same block (not a CPFP parent)",
     "observable": True},
    {"id": "R6_OP_RETURN_UNCAPPED", "category": "fee_revenue", "pr": 32406,
     "change": "-datacarriersize default raised to 100,000 bytes (effectively uncapped) and several OP_RETURN "
               "outputs per transaction allowed (the limit applies to their total size)",
     "checks": [("src/policy/policy.h", r"MAX_OP_RETURN_RELAY\{MAX_STANDARD_TX_WEIGHT\s*/\s*WITNESS_SCALE_FACTOR\}|"
                                        r"MAX_OP_RETURN_RELAY\s*=\s*MAX_STANDARD_TX_WEIGHT|DEFAULT_DATACARRIER_SIZE|"
                                        r"MAX_OP_RETURN_RELAY\{100000\}|MAX_OP_RETURN_RELAY\{100'000\}")],
     "predicate": "a tx with an OP_RETURN script longer than 83 bytes, or with more than one OP_RETURN output",
     "observable": True},
    {"id": "R6A_OP_RETURN_SINGLE_BIG", "category": "fee_revenue", "pr": 32406, "parent": "R6_OP_RETURN_UNCAPPED",
     "change": "R6 split: exactly one OP_RETURN output with a push-only script over 83 bytes (default cap lifted)",
     "checks": [("src/policy/policy.h", r"MAX_OP_RETURN_RELAY\s*=\s*MAX_STANDARD_TX_WEIGHT")],
     "predicate": "one OP_RETURN output, script_len > 83, push-only after OP_RETURN (04_opreturn_split.py)",
     "observable": True},
    {"id": "R6B_OP_RETURN_MULTI", "category": "fee_revenue", "pr": 32406, "parent": "R6_OP_RETURN_UNCAPPED",
     "change": "R6 split: two or more OP_RETURN outputs in one transaction become standard",
     "checks": [("src/policy/policy.cpp", r"datacarrier_bytes_left")],
     "predicate": "two or more OP_RETURN outputs in one non-coinbase transaction (04_opreturn_split.py)",
     "observable": True},
    {"id": "R7_TAPROOT_SPEND", "category": "baseline", "pr": 21701, "ref": "v0.21.1",
     "change": "Taproot (BIP 341/342) activation by Speedy Trial; taproot spends standard from block 709,632",
     "checks": [("src/chainparams.cpp", r"min_activation_height = 709632")],
     "predicate": "an input spending a witness v1 (P2TR) output, from block 709,632",
     "observable": True},
    {"id": "R8_FULL_RBF_DEFAULT", "category": "fee_revenue", "pr": 30493,
     "change": "-mempoolfullrbf defaults to on: unconfirmed transactions are replaceable without BIP 125 signalling",
     "checks": [("src/policy/settings.h|src/kernel/mempool_options.h|src/policy/policy.h",
                 r"DEFAULT_MEMPOOL_FULL_RBF\{true\}")],
     "predicate": None,
     "observable": False,
     "why_not_observable": "a block shows only the winning transaction; whether it replaced a non-signalling one "
                           "needs mempool observations (e.g. 0xB10C's full-RBF tracking), not chain data"},
    {"id": "R9_OP_RETURN_80", "category": "fee_revenue", "pr": 5286, "ref": "v0.11.0",
     "change": "OP_RETURN data limit raised from 40 to 80 bytes (MAX_OP_RETURN_RELAY 83-byte script)",
     "checks": [("src/script/standard.h", r"MAX_OP_RETURN_RELAY = 80|MAX_OP_RETURN_RELAY = 83")],
     "predicate": "an OP_RETURN script of 43..83 bytes (historic; before the scan window)",
     "observable": True},
    {"id": "R10_ZERO_FEE_PARENT_1P1C", "category": "protocol_safety", "pr": 28970,
     "change": "opportunistic one-parent-one-child package relay: a parent below the minimum relay feerate can "
               "enter the mempool together with a child that pays for it",
     "checks": [("src/net_processing.cpp", r"1p1c|Find1P1CPackage|package_to_validate")],
     "predicate": "a tx paying 0 fee whose output is spent by a fee-paying child in the same block",
     "observable": True},
]


# Setting or code: could an operator get the on-chain behaviour from a stock Bitcoin Core option before the
# release that made it default? Each evidence item is (tag, file, regex, must_match); the script records the matching
# line numbers (tag:file:line) and fails if a must_match item is missing or a must-not item is present.
SETTING_OR_CODE = {
    "R1_TRUC_V3": ("code", "version 3 was non-standard by a compile-time constant; no option changes it, and "
                   "-acceptnonstdtxn is refused on mainnet", [
        ("v27.0", "src/policy/policy.h", r"TX_MAX_STANDARD_VERSION\{2\}", True),
        ("v27.0", "src/policy/policy.cpp", r"tx.nVersion > TX_MAX_STANDARD_VERSION", True),
        ("v27.0", "src/node/mempool_args.cpp", r"acceptnonstdtxn is not currently supported", True)]),
    "R2_P2A_CREATE": ("n/a", "creating a P2A output was already standard (unknown witness v1 program); not a tracer", []),
    "R3_P2A_SPEND": ("code", "spending a witness v1 non-taproot program fails the standard script flag "
                     "DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM; script flags are not configurable on mainnet", [
        ("v27.0", "src/policy/policy.h", r"SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM", True),
        ("v27.0", "src/script/interpreter.cpp", r"if \(flags & SCRIPT_VERIFY_DISCOURAGE_UPGRADABLE_WITNESS_PROGRAM\)", True),
        ("v27.0", "src/node/mempool_args.cpp", r"acceptnonstdtxn is not currently supported", True)]),
    "R4_EPHEMERAL_DUST": ("code_pattern_settable", "the ephemeral-dust exemption is new code (v29.0), but the "
                          "on-chain pattern (a zero-fee parent with a dust output spent in the same block) was "
                          "admissible to a v28 miner's own mempool with -dustrelayfee=0 -minrelaytxfee=0 "
                          "-blockmintxfee=0, or via 1p1c for the fee", [
        ("v28.0", "src/policy/policy.cpp", r'reason = "dust"', True),
        ("v28.0", "src/node/mempool_args.cpp", r'"-dustrelayfee"', True),
        ("v28.0", "src/node/mempool_args.cpp", r'"-minrelaytxfee"', True),
        ("v28.0", "src/node/miner.cpp", r'"-blockmintxfee"', True),
        ("v28.0", "src/policy/ephemeral_policy.h", r"PreCheckEphemeralTx", False),
        ("v29.0", "src/policy/ephemeral_policy.h", r"PreCheckEphemeralTx", True)]),
    "R5_SUB_1_SAT_VB": ("setting", "every floor between a 0.1 sat/vB transaction and a block was an option: "
                        "-minrelaytxfee, -incrementalrelayfee (the full-mempool floor) and -blockmintxfee, none "
                        "bounded below; -dustrelayfee touches outputs only", [
        ("v29.0", "src/policy/policy.h", r"DEFAULT_MIN_RELAY_TX_FEE\{1000\}", True),
        ("v29.0", "src/node/mempool_args.cpp", r'"-minrelaytxfee"', True),
        ("v29.0", "src/node/mempool_args.cpp", r'"-incrementalrelayfee"', True),
        ("v29.0", "src/node/miner.cpp", r'"-blockmintxfee"', True),
        ("v29.0", "src/node/miner.cpp", r"m_options.blockMinFeeRate.GetFee", True),
        ("v29.0", "src/txmempool.cpp", r"return std::max\(CFeeRate\(llround\(rollingMinimumFeeRate\)\), m_opts.incremental_relay_feerate\)", True),
        ("v29.0", "src/validation.cpp", r"min relay fee not met", True)]),
    "R6_OP_RETURN_UNCAPPED": ("mixed", "R6a (one large output) was a setting, R6b (several outputs) needed code", []),
    "R6A_OP_RETURN_SINGLE_BIG": ("setting", "-datacarriersize (no upper bound) sets the maximum OP_RETURN script "
                                 "size; data must be push-only", [
        ("v29.0", "src/node/mempool_args.cpp", r'GetIntArg\("-datacarriersize"', True),
        ("v29.0", "src/policy/policy.cpp", r"scriptPubKey.size\(\) > \*max_datacarrier_bytes", True),
        ("v29.0", "src/script/solver.cpp", r"scriptPubKey\[0\] == OP_RETURN && scriptPubKey.IsPushOnly", True)]),
    "R6B_OP_RETURN_MULTI": ("code", "a second OP_RETURN output was rejected unconditionally (multi-op-return); "
                            "-acceptnonstdtxn is refused on mainnet", [
        ("v29.0", "src/policy/policy.cpp", r'reason = "multi-op-return"', True),
        ("v29.2", "src/policy/policy.cpp", r'reason = "multi-op-return"', True),
        ("v29.0", "src/node/mempool_args.cpp", r"acceptnonstdtxn is not currently supported", True),
        ("v30.0", "src/policy/policy.cpp", r'reason = "multi-op-return"', False)]),
    "R7_TAPROOT_SPEND": ("code", "consensus soft fork (activation parameters in code)", []),
    "R8_FULL_RBF_DEFAULT": ("setting", "-mempoolfullrbf existed before v28.0 made it the default", [
        ("v27.0", "src/node/mempool_args.cpp", r'"-mempoolfullrbf"', True)]),
    "R9_OP_RETURN_80": ("setting", "from v0.10.0 -datacarriersize set the data-push limit (default 40); v0.9.x "
                        "had a fixed 40-byte constant with no option", [
        ("v0.10.0", "src/script/standard.h", r"MAX_OP_RETURN_RELAY = 40", True),
        ("v0.10.0", "src/init.cpp", r'nMaxDatacarrierBytes = GetArg\("-datacarriersize"', True),
        ("v0.10.0", "src/script/standard.cpp", r"vch1.size\(\) > nMaxDatacarrierBytes", True),
        ("v0.10.0", "src/main.cpp", r'reason = "multi-op-return"', True),
        ("v0.9.5", "src/init.cpp", r"datacarriersize", False),
        ("v0.9.5", "src/script.cpp", r"vch1.size\(\) > MAX_OP_RETURN_RELAY", True),
        ("v0.11.0", "src/script/standard.h", r"MAX_OP_RETURN_RELAY = 80", True)]),
    "R10_ZERO_FEE_PARENT_1P1C": ("code_pattern_settable", "1p1c package relay is new code (v28.0), but a zero-fee "
                                 "parent was admissible to a v27 miner's own mempool with -minrelaytxfee=0 "
                                 "-blockmintxfee=0 (its peers would not relay it)", [
        ("v27.0", "src/net_processing.cpp", r"Find1P1CPackage", False),
        ("v28.0", "src/net_processing.cpp", r"Find1P1CPackage", True),
        ("v27.0", "src/node/mempool_args.cpp", r'"-minrelaytxfee"', True),
        ("v27.0", "src/validation.cpp", r"min relay fee not met", True),
        ("v27.0", "src/node/miner.cpp", r'"-blockmintxfee"', True)]),
}


def setting_or_code(rid: str) -> dict:
    cls, why, items = SETTING_OR_CODE[rid]
    ev, ok = [], True
    for tag, path, rx, must in items:
        lines = [i + 1 for i, ln in enumerate(show(tag, path).splitlines()) if re.search(rx, ln)]
        good = bool(lines) == must
        ok &= good
        ev.append({"cite": f"{tag}:{path}:{','.join(map(str, lines))}" if lines else f"{tag}:{path} (absent)",
                   "pattern": rx, "must_match": must, "ok": good})
    return {"class": cls, "why": why, "evidence": ev, "evidence_ok": ok}


def check_rule(r: dict) -> dict:
    sha, date, subj = merge_commit(r["pr"], r.get("ref", NOTES_REF))
    rel = first_release(sha)
    prev = prev_release(rel)
    out = {k: v for k, v in r.items() if k not in ("checks", "ref")}
    out.update({"merge_commit": sha, "merge_date": date, "merge_subject": subj,
                "first_release": rel, "first_release_date": tag_date(rel),
                "backported_to": [], "previous_release_checked": prev, "code_checks": []})
    for b in backports(r["pr"], rel):
        out["backported_to"].append({"release": b, "date": tag_date(b)})
    ok = True
    for paths, rx in r["checks"]:
        at_rel = next((p for p in paths.split("|") if re.search(rx, show(rel, p))), None)
        at_prev = next((p for p in paths.split("|") if re.search(rx, show(prev, p))), None)
        fine = at_rel is not None and at_prev is None
        ok &= fine
        out["code_checks"].append({"pattern": rx, "file": at_rel or paths, "true_at_release": at_rel is not None,
                                   "true_at_previous": at_prev is not None, "ok": fine})
    for b in out["backported_to"]:
        for paths, rx in r["checks"]:
            hit = any(re.search(rx, show(b["release"], p)) for p in paths.split("|"))
            b.setdefault("code_checks_true", []).append(hit)
    for rp in r.get("related_prs", []):
        s2, d2, sub2 = merge_commit(rp, NOTES_REF)
        out.setdefault("related", []).append({"pr": rp, "merge_commit": s2, "merge_date": d2, "subject": sub2,
                                              "first_release": first_release(s2)})
    soc = setting_or_code(r["id"])
    out["setting_or_code"] = soc
    ok &= soc["evidence_ok"]
    dates = [(out["first_release"], out["first_release_date"])] + [(b["release"], b["date"]) for b in out["backported_to"]]
    prim = min(dates, key=lambda x: x[1])
    out["core_dates"] = {"primary_first_release_incl_backports": {"release": prim[0], "date": prim[1]},
                         "merge": {"commit": sha[:12], "date": date},
                         "major_release": {"release": out["first_release"], "date": out["first_release_date"]}}
    out["verified"] = ok
    return out


def main() -> int:
    tags = [t for t in git("tag").split() if FINAL.match(t)]
    reg = {"repo": "bitcoin/bitcoin", "tags_final": len(tags), "newest_tag": max(tags, key=vkey),
           "fetched_from": "https://github.com/bitcoin/bitcoin.git (git fetch --tags, 2026-11-10)",
           "rules": [check_rule(r) for r in RULES]}
    bad = [r["id"] for r in reg["rules"] if not r["verified"]]
    reg["all_verified"] = not bad
    (DATA_DIR / "policy_registry.json").write_text(json.dumps(reg, indent=1) + "\n")
    for r in reg["rules"]:
        bp = ",".join(b["release"] for b in r["backported_to"])
        print(f"{r['id']:26s} PR #{r['pr']:<6} {r['merge_date']}  first {r['first_release']:8s} "
              f"({r['first_release_date']})  backport [{bp}]  verified={r['verified']}")
        for c in r["code_checks"]:
            if not c["ok"]:
                print("    FAILED", c)
        for e in r["setting_or_code"]["evidence"]:
            if not e["ok"]:
                print("    EVIDENCE FAILED", e)
    if bad:
        print("unverified:", bad)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

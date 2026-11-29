"""
Stage 11: the per-pool adoption dates as one reusable CSV.

Reads data/results.json (stage 06) and writes data/pool_adoption_dates.csv: one row per rule and curve pool (pools
with at least 100 blocks in 850,000..974,394), with the pool's blocks in the window, its blocks carrying the rule,
its first carrying transaction, the date it entered the regime under the frozen estimator (empty if never) and the
days from Core's first release carrying the rule (negative = before Core).

  python3 src/11_export.py
"""

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA_DIR, pool_label  # noqa: E402

RULES = {"R5_SUB_1_SAT_VB": "sub-1 sat/vB", "R1_TRUC_V3": "TRUC (version 3)",
         "R10_ZERO_FEE_PARENT_1P1C": "1p1c zero-fee parent", "R4_EPHEMERAL_DUST": "ephemeral dust",
         "R3_P2A_SPEND": "P2A spend (runestone chains removed)", "R6A_OP_RETURN_SINGLE_BIG": "one OP_RETURN > 83 B",
         "R6B_OP_RETURN_MULTI": "several OP_RETURN outputs"}


def main() -> int:
    res = json.loads((DATA_DIR / "results.json").read_text(encoding="utf-8"))["rules"]
    rows = []
    for rid, name in RULES.items():
        e = res[rid]
        for p in e["pools"]:
            rows.append({"rule_id": rid, "rule": name, "core_first_release_date": e["core_dates"]["primary"],
                         "pool_slug": p["pool"], "pool": pool_label(p["pool"]), "blocks": p["blocks"],
                         "carrying_blocks": p["carrying_blocks"], "first_carrying_tx": p.get("first_tx") or "",
                         "adopted": p.get("regime") or "",
                         "days_vs_core_release": p.get("regime_d_primary") if p.get("regime") else ""})
    out = DATA_DIR / "pool_adoption_dates.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

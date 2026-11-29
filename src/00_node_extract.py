"""
Stage 00 (run once, by the author): cut the frozen KIT DSN node extract that paper 05's node stage reads.

The node lake (set via NODES_LAKE_DIR) is live:
other sources will add rows to its daily table. Papers never read it directly. This script reads it once and writes an
immutable folder

    <NODES_LAKE_DIR>/extracts/paper05_node_adoption_<daily dataset_version>/
        kit_versions_daily.parquet   daily/node_versions_daily.parquet rows with source = 'kit' (every scope), verbatim
        kit_node_groups_daily.parquet  node counts per primary KIT snapshot grouped by client, version, Knots build date,
                                       service flags (bits 3, 11, 26, 29), fleet flags and the 30-day connection flag;
                                       aggregates only: no node ids, addresses, ASNs or user-agent comments
        MANIFEST.json                written last; md5/sha256 of every input and output

`config.py` pins the folder name and the output md5s; stage 08b checks them before every run. The script refuses to
write into an existing folder (extracts are immutable). Source: KIT DSN Bitcoin monitoring, CC BY 4.0,
doi:10.5281/zenodo.14627525.
"""

import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

NODES_LAKE_DIR = Path(os.environ.get("NODES_LAKE_DIR", "/data/bitcoin/data/nodes"))
DAILY = NODES_LAKE_DIR / "daily" / "node_versions_daily.parquet"
CURATED_GLOB = NODES_LAKE_DIR / "curated" / "kit" / "nodes_*.parquet"
EXTRACTS = NODES_LAKE_DIR / "extracts"
NAME = "paper05_node_adoption"

VERSIONS_QUERY = """
select * from read_parquet('{daily}') where source = 'kit'
order by date, network, active_rule, fleet_rule, client, client_detail, version, knots_date
"""

# One row per (primary snapshot, group). The group keys are functions of the user agent and the services field plus
# node flags; no column identifies a node.
GROUP_KEYS = ["snapshot_date", "snapshot_file", "net", "client", "client_detail", "chain", "version", "version_major",
              "version_minor", "version_patch", "release_line", "knots_date", "dev_build", "release_known", "ua_flags",
              "parse_status", "svc_witness", "svc_p2p_v2", "svc_fullrbf", "svc_libre_relay", "fleet_flag",
              "svc_mismatch", "active_connect_30d"]
GROUPS_QUERY = f"""
select {', '.join(GROUP_KEYS)}, count(*)::bigint as nodes
from read_parquet('{{curated}}')
where snapshot_primary
group by all
order by {', '.join(GROUP_KEYS)}
"""


def digests(path: Path) -> dict:
    md5, sha = hashlib.md5(), hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            md5.update(chunk)
            sha.update(chunk)
    return {"md5": md5.hexdigest(), "sha256": sha.hexdigest(), "bytes": path.stat().st_size}


def meta(path: Path) -> dict:
    md = pq.ParquetFile(path).schema_arrow.metadata or {}
    return {k.decode(): v.decode() for k, v in md.items()}


def git_state() -> dict:
    here = Path(__file__).resolve()
    def git(*a):
        return subprocess.run(["git", "-C", str(here.parent), *a], capture_output=True, text=True).stdout.strip()
    rel = git("ls-files", "--full-name", str(here))
    return {"path": rel, "commit": git("rev-parse", "HEAD"), "clean": git("status", "--porcelain", str(here)) == ""}


def main() -> int:
    dmeta = meta(DAILY)
    version = dmeta["dataset_version"]
    out = EXTRACTS / f"{NAME}_{version}"
    if out.exists():
        print(f"{out} exists; extracts are immutable. Nothing written.")
        return 1
    script = git_state()
    if not script["clean"]:
        print("commit this script before cutting the extract (MANIFEST cites its commit)")
        return 1

    curated = sorted(CURATED_GLOB.parent.glob(CURATED_GLOB.name))
    inputs = [{"path": str(DAILY.relative_to(NODES_LAKE_DIR)), "dataset_version": version,
               "rules_version": dmeta.get("rules_version"), **digests(DAILY)}]
    for p in curated:
        m = meta(p)
        inputs.append({"path": str(p.relative_to(NODES_LAKE_DIR)), "dataset_version": m["dataset_version"],
                       "rules_version": m.get("rules_version"), **digests(p)})

    tmp = EXTRACTS / f".{NAME}_{version}.tmp"
    tmp.mkdir(parents=True, exist_ok=True)      # a failed earlier run may have left it; its files are overwritten
    assert {f.name for f in tmp.iterdir()} <= {"kit_versions_daily.parquet", "kit_node_groups_daily.parquet"}, tmp
    con = duckdb.connect()
    q1 = VERSIONS_QUERY.format(daily=DAILY)
    q2 = GROUPS_QUERY.format(curated=CURATED_GLOB)
    f1, f2 = tmp / "kit_versions_daily.parquet", tmp / "kit_node_groups_daily.parquet"
    con.sql(f"copy ({q1}) to '{f1}' (format parquet, compression zstd)")
    con.sql(f"copy ({q2}) to '{f2}' (format parquet, compression zstd)")

    # inputs must not have changed while we read them
    for i in inputs:
        assert digests(NODES_LAKE_DIR / i["path"])["md5"] == i["md5"], f"input changed during the cut: {i['path']}"

    outputs = []
    for f in (f1, f2):
        n = con.execute(f"select count(*) from read_parquet('{f}')").fetchone()[0]
        outputs.append({"path": f.name, "rows": n, **digests(f)})
    stats = con.execute(f"select min(date), max(date), count(distinct date) from read_parquet('{f1}')").fetchone()
    manifest = {
        "name": NAME,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "script": script,
        "query": {"kit_versions_daily.parquet": " ".join(q1.split()),
                  "kit_node_groups_daily.parquet": " ".join(q2.split())},
        "inputs": inputs,
        "outputs": outputs,
        "data_dates": {"first": str(stats[0]), "last": str(stats[1]), "days": stats[2],
                       "last_snapshot_file": con.execute(
                           f"select max(snapshot_file) from read_parquet('{f1}')").fetchone()[0]},
        "source": "KIT DSN Bitcoin network monitoring (dsn.kastel.kit.edu/bitcoin), CC BY 4.0, "
                  "doi:10.5281/zenodo.14627525",
        "parser_version": dmeta.get("parser_version"),
        "curate_version": dmeta.get("curate_version"),
        "contract": "frozen KIT DSN daily extract",
        "public": "aggregates only; per-node rows are not in this extract",
    }
    (tmp / "MANIFEST.json.part").write_text(json.dumps(manifest, indent=2) + "\n")
    tmp.rename(out)
    (out / "MANIFEST.json.part").rename(out / "MANIFEST.json")   # last: its appearance marks the extract complete
    for p in [out, *out.iterdir()]:
        os.chmod(p, 0o555 if p.is_dir() else 0o444)
    print(json.dumps({"extract": str(out), "outputs": outputs, "data_dates": manifest["data_dates"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

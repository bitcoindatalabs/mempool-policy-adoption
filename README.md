# Who Sets Bitcoin's Mempool Policy? Evidence from Blocks and Node Snapshots, 2024–2026

Saurabh Kumar, Bitcoin Data Labs

**Paper:** [arXiv:2611.39760](https://arxiv.org/abs/2611.39760) ([HTML](https://arxiv.org/html/2611.39760),
[PDF](https://arxiv.org/pdf/2611.39760)) · DOI [10.48550/arXiv.2611.39760](https://doi.org/10.48550/arXiv.2611.39760)
· [Bitcoin Data Labs research](https://bitcoindatalabs.org/research.html#mempool-policy-adoption) ·
[plain-language guide](https://bitcoindatalabs.github.io/deep-dives/analyses/2026-11-who-sets-mempool-policy/)
Part of a series on how Bitcoin's open-source software reaches the people who run it, after
[*Does Client Diversity Protect the Lightning Network?*](https://github.com/bitcoindatalabs/ln-client-diversity)
(arXiv:2610.20952), [*Who Patches the Lightning Network?*](https://github.com/bitcoindatalabs/ln-upgrade-dynamics)
(arXiv:2610.30350) and [*What Does It Cost to Force-Close a Lightning Channel?*](https://github.com/bitcoindatalabs/ln-force-close-costs)
(arXiv:2611.16311), whose zero-fee exits depend on the rules studied here.

Code, aggregate data and LaTeX source for the paper. arXiv categories: `cs.CR`, cross-list `cs.NI`.
Data cutoff: block 974,394 (3 November 2026); node snapshots to 15 November 2026.

## Summary
Every Bitcoin node and mining pool decides which unconfirmed transactions to accept with a local mempool policy, and
Bitcoin Core changes the defaults in its releases. Core writes the defaults, node operators choose what to run and pools
choose what to mine. The paper dates seven policy changes of 2024–2026 at three points: Core's first release carrying
the change, the day half the hashrate mined it, and the day half of reachable nodes relayed it by default. It covers
22 pools across 124,395 blocks (850,000 to 974,394), uses an estimator fixed before it was run, and measures the fees
each change paid the pools that adopted it. Who set the policy depended on whether a change needed only a setting and
whether it paid.

## Key findings

**Fee floor: who moved first?** Miners. Half the hashrate mined sub-1 sat/vB transactions 43 days before Core v29.1
shipped the lower floor, when no release relayed them by default. They brought adopters 3.1% of their fee income, 42
times the share of any other rule.

**Lightning safety rules (TRUC, 1p1c packages, P2A anchors, ephemeral dust)?** Core first, miners 8 to 20 months later.
The rules needed new code and paid adopters at most 0.016% of fee income. Seven of the eight pools grouped with AntPool
by template similarity never adopted any of them.

**Large `OP_RETURN` outputs?** Contested. Half the hashrate mined them 7 months after Core allowed them, while 69% of
reachable nodes still did not relay them. A test fixed in advance, of whether a startup setting lets pools move first,
fails: on v30.0's release day the setting form and the code form each had 16.0% of hashrate.

**Nodes?** Last on most rules. On 5 of the 6 rules with their own node defaults, half the hashrate mined the rule
before half of reachable nodes relayed it.

## Repository structure
* `paper/`: LaTeX source (`main.tex`, `sections/`, `references.bib`, `figures/`, `tables/`, `numbers.tex`) and the
  compiled `main.pdf`.
* `src/00_*.py` … `src/11_*.py`: the pipeline stages; `src/mpa/estimator.py`: the adoption estimator;
  `src/mpa/useragent.py`: the user-agent parser (version 1.0.0) that produced the client and version columns of the
  node extract (no stage imports it); `src/config.py`: the window, the frozen estimator parameters, input locations
  and the md5 pins of every frozen input.
* `data/*.json`: the aggregates behind every figure, table and in-text number; `data/pools_enriched.json`: the frozen
  pool registry; `data/pool_adoption_dates.csv`: each pool's adoption date for each rule.
* `scripts/package_arxiv.py`: builds the arXiv upload bundle.

## Reproducing the results

### 1. Dependencies
```bash
pip install -r requirements.txt
```

### 2. Input data
Every input is public or derived from public data. Set these environment variables (defaults are the author's paths):
* `CHAIN_LAKE_DIR`: an index of the Bitcoin chain (blocks, transactions, inputs and outputs as Parquet). Our index is
  available from the author on request.
* `BITCOIN_REPO` and `KNOTS_REPO`: clones of [bitcoin/bitcoin](https://github.com/bitcoin/bitcoin) and
  [bitcoinknots/bitcoin](https://github.com/bitcoinknots/bitcoin) with their tags (stages 02 and 02b read release
  facts at tags).
* `MINING_POOLS_DATA_DIR`: a clone of [bitcoindatalabs/mining-pools-data](https://github.com/bitcoindatalabs/mining-pools-data),
  read at the pinned commit `59dc205` (stage 01 checks the md5 of every yearly attribution file).
* `NODE_EXTRACT_DIR`: the frozen extract of KIT's Bitcoin network monitor snapshots
  ([doi:10.5281/zenodo.14627525](https://doi.org/10.5281/zenodo.14627525), CC BY 4.0), 2015 to 15 November 2026.
  Stage 08b checks both md5s pinned in `src/config.py`; the extract is available from the author on request.

### 3. Pipeline
No stage reads past block 974,394. Stages write figures to `paper/figures/`, tables to `paper/tables/` and numbers to
`data/*.json`. Scan caches go to `data/work/` (not published).
```bash
python src/01_pool_attribution.py                   # pools for blocks 800,000-974,394
python src/01_pool_attribution.py 300000 420000     # pools for the 2015 test
python src/02_policy_registry.py                    # Core release facts per rule, from the Core repository
python src/02b_node_rules.py                        # Core and Knots releases -> the rules they relay by default
python src/03_scan.py scan && python src/03_scan.py taproot
python src/04_opreturn_split.py
python src/05_p2a_filter.py
python src/03b_fee_scan.py                          # fees per rule per block, checked against 03/04/05
python src/06_adoption.py
python src/06b_fee_shares.py                        # what each rule paid adopting pools
python src/07_r9_2015.py
python src/08_validation.py
python src/08b_node_adoption.py                     # relay nodes, from the frozen extract
python src/08c_opreturn_report.py                   # our OP_RETURN counts against orangesurf's report
python src/09_numbers.py                            # every number quoted in the text -> paper/numbers.tex
python src/10_figures.py
python src/11_export.py                             # data/pool_adoption_dates.csv
```
Stage 09 needs only `data/*.json`, so `python src/09_numbers.py` reproduces `paper/numbers.tex` from this repository
alone.

### 4. Paper
```bash
cd paper && latexmk -pdf main.tex
cd .. && python scripts/package_arxiv.py            # -> dist/mempool-policy-adoption-arxiv.tar.gz
```

## Data policy
Pools are named, as in public pool-attribution data. Node data are published only as aggregate shares: no node
address or per-node record is released. Node shares derive from KIT's Bitcoin network monitor (CC BY 4.0). The
cross-check in `data/node_crosscheck_external.json` keeps btcnodes.io's counts, with credit; bitnod.es publishes no
licence, so its counts appear only as agreement figures in `data/node_adoption.json`.

## How to cite
Please cite the paper (GitHub's *Cite this repository* button gives the same entry from [`CITATION.cff`](./CITATION.cff)):
```bibtex
@misc{kumar2026mempoolpolicy,
  title  = {Who Sets Bitcoin's Mempool Policy? Evidence from Blocks and Node Snapshots, 2024--2026},
  author = {Saurabh Kumar},
  year   = {2026},
  eprint = {2611.39760},
  archivePrefix = {arXiv},
  primaryClass  = {cs.CR},
  doi    = {10.48550/arXiv.2611.39760},
  url    = {https://arxiv.org/abs/2611.39760}
}
```

## License
Code: MIT (see `LICENSE`). Aggregates derived from KIT's monitor data are shared under CC BY 4.0 with attribution to
KIT; aggregates from btcnodes.io require credit to btcnodes.io.

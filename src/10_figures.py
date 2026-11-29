"""
Stage 10: render all publication figures (Figures 1-6) as vector PDFs strictly from JSON outputs
(data/results.json, data/r9_2015.json and, for Figure 6, data/node_adoption.json from stage 08b).

  python3 src/10_figures.py
  python3 src/10_figures.py --preview <dir>   # also write 200-DPI PNG previews for visual QA
  python3 src/10_figures.py --only fig6       # Figure 6 only (leaves Figures 1-5 untouched)
"""

import argparse
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA_DIR, FIGURES_DIR, GRID_S, V30_DATE, pool_label  # noqa: E402

# Colorblind-safe Okabe-Ito palette
PALETTE = {
    "blue": "#0072B2",
    "orange": "#E69F00",
    "vermilion": "#D55E00",
    "green": "#009E73",
    "purple": "#CC79A7",
    "sky": "#56B4E9",
    "yellow": "#F0E442",
    "charcoal": "#2B2B2B",
    "gray": "#888888",
    "lightgray": "#E6E6E6",
}


def setup_style() -> None:
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["DejaVu Serif", "Times New Roman", "Liberation Serif"],
        "font.size": 8.5,
        "axes.titlesize": 9.5,
        "axes.labelsize": 8.5,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "legend.fontsize": 7.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "grid.linewidth": 0.5,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.04,
    })


def ts_series(curve_series: list[dict]) -> tuple[pd.DatetimeIndex, np.ndarray]:
    dates = pd.to_datetime([p["d"] for p in curve_series])
    shares = np.array([100.0 * p["s"] for p in curve_series])
    return dates, shares


def save_fig(fig: plt.Figure, name: str, preview_dir: Path | None) -> Path:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / f"{name}.pdf"
    fig.savefig(out, format="pdf", metadata={"CreationDate": None})   # byte-identical rebuilds
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        fig.savefig(preview_dir / f"{name}.png", format="png", dpi=200)
    plt.close(fig)
    return out


def fig1_adoption_curves(res: dict, preview_dir: Path | None) -> None:
    rules = res["rules"]
    # panel titles quote numbers exactly as the text prints them (stage 09's supporting_numbers.json)
    N = json.loads((DATA_DIR / "supporting_numbers.json").read_text(encoding="utf-8"))
    fig, axes = plt.subplots(3, 1, figsize=(7.15, 6.2), sharex=True, gridspec_kw={"hspace": 0.26})

    t_min = pd.Timestamp("2024-07-01")
    t_max = pd.Timestamp("2026-11-18")

    # Panel (a): Fee-paying setting (Sub-1 sat/vB)
    ax = axes[0]
    r5 = rules["R5_SUB_1_SAT_VB"]
    d, s = ts_series(r5["curve_series"])
    ax.step(d, s, where="post", color=PALETTE["blue"], lw=1.8, label="Sub-1 sat/vB (setting)")
    for ref_k, lbl, ls, col, xoff in (
        ("merge", "merge (2025-08-15)", ":", PALETTE["gray"], -4),
        ("primary", "v29.1 tag (2025-09-03)", "--", PALETTE["charcoal"], 4),
        ("major", "v30.0 (2025-10-09)", "-.", PALETTE["purple"], 4),
    ):
        dt = pd.Timestamp(r5["core_dates"][ref_k])
        ax.axvline(dt, color=col, ls=ls, lw=1.0)
        y_pos = 94 if ref_k == "merge" else (58 if ref_k == "primary" else 22)   # merge label above the curve
        ha = "right" if xoff < 0 else "left"
        ax.text(dt + pd.Timedelta(days=xoff), y_pos, lbl, fontsize=7.0, color=col, ha=ha, va="center")
    t50_d = pd.Timestamp(r5["curve"]["T50"]["date"])
    ax.scatter([t50_d], [50], color=PALETTE["blue"], s=24, zorder=5)
    ax.annotate(f"$T_{{50}}$: {r5['curve']['T50']['date']} ({r5['curve']['T50']['d_primary']} d)",
                xy=(t50_d, 50), xytext=(t50_d - pd.Timedelta(days=245), 62),
                arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["blue"]),
                bbox=dict(facecolor="white", alpha=0.88, edgecolor="none", pad=0.8),
                fontsize=7.2, color=PALETTE["blue"], fontweight="bold")
    ax.set_title(f"(a) Fee floor (a setting): half the hashrate {N['SubOneDTFiftyAbs']} days before Core's release", loc="left", pad=4)

    # Panel (b): Protocol-safety code rules
    ax = axes[1]
    specs = [
        ("R1_TRUC_V3", "TRUC v3 (v28.0)", PALETTE["blue"], "-", 1.7),
        ("R10_ZERO_FEE_PARENT_1P1C", "1p1c package (v28.0)", PALETTE["sky"], "--", 1.5),
        ("R4_EPHEMERAL_DUST", "Ephemeral dust (v29.0)", PALETTE["vermilion"], "-", 1.7),
        ("R3_P2A_SPEND", "P2A spend (v28.0, filtered)", PALETTE["green"], ":", 1.8),
    ]
    for rid, lbl, col, ls, lw in specs:
        d, s = ts_series(rules[rid]["curve_series"])
        ax.step(d, s, where="post", color=col, ls=ls, lw=lw, label=lbl)
    v28 = pd.Timestamp("2024-10-01")
    v29 = pd.Timestamp("2025-04-11")
    ax.axvline(v28, color=PALETTE["charcoal"], ls="--", lw=1.0)
    ax.axvline(v29, color=PALETTE["vermilion"], ls="--", lw=1.0)
    ax.text(v28 + pd.Timedelta(days=4), 32, "v28.0 tag (TRUC, 1p1c, P2A)", fontsize=7.0, color=PALETTE["charcoal"])
    ax.text(v29 - pd.Timedelta(days=4), 56, "v29.0 tag\n(eph. dust)", fontsize=6.9, color=PALETTE["vermilion"], ha="right")
    ax.annotate("TRUC / 1p1c $T_{50}$\n(+246 / +256 d)",
                xy=(pd.Timestamp("2025-06-04"), 50), xytext=(pd.Timestamp("2025-10-05"), 56),
                arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["blue"]),
                fontsize=7.0, color=PALETTE["blue"])
    ax.annotate("Ephemeral dust / P2A $T_{50}$\n(+414 / +606 d)",
                xy=(pd.Timestamp("2026-05-30"), 50), xytext=(pd.Timestamp("2026-01-05"), 20),
                arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["vermilion"]),
                fontsize=7.0, color=PALETTE["vermilion"])
    ax.set_title(f"(b) Lightning safety rules (code): half the hashrate {N['TrucDTFiftyMonths']} to {N['PtaDTFiftyMonths']} months after Core's releases", loc="left", pad=4)

    # Panel (c): Contested data-carrier (OP_RETURN)
    ax = axes[2]
    for rid, lbl, col, ls in (
        ("R6A_OP_RETURN_SINGLE_BIG", "One OP_RETURN > 83 B (setting)", PALETTE["orange"], "-"),
        ("R6B_OP_RETURN_MULTI", "Several OP_RETURNs (code)", PALETTE["purple"], "--"),
    ):
        d, s = ts_series(rules[rid]["curve_series"])
        ax.step(d, s, where="post", color=col, ls=ls, lw=1.7, label=lbl)
    m_dt = pd.Timestamp(rules["R6A_OP_RETURN_SINGLE_BIG"]["core_dates"]["merge"])
    v30_dt = pd.Timestamp(V30_DATE)
    ax.axvline(m_dt, color=PALETTE["gray"], ls=":", lw=1.0)
    ax.axvline(v30_dt, color=PALETTE["charcoal"], ls="--", lw=1.0)
    ax.text(m_dt - pd.Timedelta(days=4), 56, "PR #32406\nmerge", fontsize=6.9, color=PALETTE["gray"], ha="right", va="center")
    ax.text(v30_dt + pd.Timedelta(days=4), 88, "v30.0 tag\n(both 16.0%)", fontsize=7.0, color=PALETTE["charcoal"], va="top")
    c1, c2 = rules["R6A_OP_RETURN_SINGLE_BIG"]["curve"]["T50"], rules["R6B_OP_RETURN_MULTI"]["curve"]["T50"]
    ax.annotate(f"$T_{{50}}$: {c1['date']} / {c2['date'][5:]}\n({c1['d_primary']:+d} / {c2['d_primary']:+d} d; "
                f"plateaus at {N['OpRetOneAdoptedEndPct']}% / {N['OpRetManyAdoptedEndPct']}%)",
                xy=(pd.Timestamp(c1["date"]), 50), xytext=(pd.Timestamp("2025-07-12"), 41),
                arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["charcoal"]),
                bbox=dict(facecolor="white", alpha=0.88, edgecolor="none", pad=0.8),
                fontsize=7.0, color=PALETTE["charcoal"])
    ax.set_title(f"(c) OP_RETURN (contested): the setting and code forms move together, {N['OpRetOneAdoptedEndPct']}% at the end", loc="left", pad=4)

    for ax in axes:
        ax.set_ylim(-2, 105)
        ax.set_xlim(t_min, t_max)
        ax.axhline(50, color="#666666", lw=0.6, ls=":")
        ax.axhline(80, color="#999999", lw=0.6, ls=":")
        ax.set_ylabel("Adopted share (%)")
        ax.legend(loc="upper left", frameon=True, framealpha=0.94, edgecolor="none",
                  ncol=2 if ax is axes[1] else 1)
    axes[2].xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    axes[2].xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    save_fig(fig, "fig1_adoption_curves", preview_dir)


def fig2_pool_heatmap(res: dict, preview_dir: Path | None) -> None:
    rule_order = [
        ("R5_SUB_1_SAT_VB", "Sub-1\nsat/vB"),
        ("R6A_OP_RETURN_SINGLE_BIG", "1 OP_RET\n>83 B"),
        ("R6B_OP_RETURN_MULTI", "Several\nOP_RETs"),
        ("R1_TRUC_V3", "TRUC\n(v3)"),
        ("R10_ZERO_FEE_PARENT_1P1C", "1p1c\npackage"),
        ("R4_EPHEMERAL_DUST", "Eph.\ndust"),
        ("R3_P2A_SPEND", "P2A\nspend"),
    ]
    r5_pools = sorted(res["rules"]["R5_SUB_1_SAT_VB"]["pools"], key=lambda x: -x["blocks"])
    pool_slugs = [p["pool"] for p in r5_pools]
    pool_blocks = {p["pool"]: p["blocks"] for p in r5_pools}
    pmap = {rid: {p["pool"]: p for p in res["rules"][rid]["pools"]} for rid, _ in rule_order}

    mat = np.full((len(pool_slugs), len(rule_order)), np.nan)
    labels = [["" for _ in rule_order] for _ in pool_slugs]
    for i, u in enumerate(pool_slugs):
        for j, (rid, _) in enumerate(rule_order):
            x = pmap[rid][u]
            if x["regime"] is not None:
                d = x["regime_d_primary"]
                mat[i, j] = d
                labels[i][j] = f"{d:+d}" if d != 0 else "0"
            else:
                labels[i][j] = "never"

    fig, ax = plt.subplots(figsize=(7.15, 6.2))
    cmap = plt.get_cmap("RdBu_r").copy()
    cmap.set_bad("#F0F0F0")
    from matplotlib.colors import TwoSlopeNorm
    norm = TwoSlopeNorm(vmin=-120, vcenter=0, vmax=650)
    im = ax.imshow(np.ma.masked_invalid(mat), cmap=cmap, norm=norm, aspect="auto")

    for i in range(len(pool_slugs)):
        for j in range(len(rule_order)):
            val = mat[i, j]
            if np.isnan(val):
                col = "#777777"
            elif val < -70 or val > 380:
                col = "white"
            else:
                col = "#111111"
            ax.text(j, i, labels[i][j], ha="center", va="center", fontsize=6.9, color=col,
                    fontweight="normal" if np.isnan(val) else "bold")

    ax.set_xticks(range(len(rule_order)))
    ax.set_xticklabels([lbl for _, lbl in rule_order], fontsize=7.6)
    ax.xaxis.tick_top()
    ylabels = [f"{pool_label(u)} ({pool_blocks[u]:,})" for u in pool_slugs]
    ax.set_yticks(range(len(pool_slugs)))
    ax.set_yticklabels(ylabels, fontsize=7.3)
    ax.grid(False)
    for spine in ax.spines.values():
        spine.set_visible(False)

    # Subtle gridlines separating cells
    ax.set_xticks(np.arange(-0.5, len(rule_order), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(pool_slugs), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.2)
    ax.tick_params(which="minor", length=0)

    cbar = fig.colorbar(im, ax=ax, fraction=0.028, pad=0.02, shrink=0.75, extend="both")  # cells beyond -120/+650 saturate
    cbar.set_label("Days relative to first Core release tag\n(negative = led Core; positive = followed Core)", fontsize=7.8)
    cbar.ax.tick_params(labelsize=7.0)
    save_fig(fig, "fig2_pool_heatmap", preview_dir)


def fig3_demand_vs_adoption(res: dict, preview_dir: Path | None) -> None:
    r1 = res["rules"]["R1_TRUC_V3"]
    mon = r1["network_carrying_share_by_month"]
    m_dates = pd.to_datetime([k + "-15" for k in sorted(mon.keys())])
    m_vals = np.array([100.0 * mon[k] for k in sorted(mon.keys())])
    d, s = ts_series(r1["curve_series"])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(3.55, 3.9), sharex=True,
                                   gridspec_kw={"height_ratios": [1.35, 1.0], "hspace": 0.22})

    # Top panel: Adopted share (relative estimator) vs Monthly network carrying share
    ax1.bar(m_dates, m_vals, width=22, color=PALETTE["sky"], alpha=0.65, label="Blocks carrying TRUC (% of all blocks)")
    ax1.step(d, s, where="post", color=PALETTE["blue"], lw=1.7, label="Adopted hashrate share (relative est.)")
    v28 = pd.Timestamp(r1["core_dates"]["primary"])
    t50 = pd.Timestamp(r1["curve"]["T50"]["date"])
    ax1.axvline(v28, color=PALETTE["charcoal"], ls="--", lw=0.9)
    ax1.axvline(t50, color=PALETTE["vermilion"], ls=":", lw=1.0)
    ax1.text(v28 + pd.Timedelta(days=6), 92, "v28.0\n(Oct 2024)", fontsize=6.6, va="top", color=PALETTE["charcoal"])
    ax1.annotate("$T_{50}$\n(Jun 2025)", xy=(t50, 50), xytext=(t50 + pd.Timedelta(days=38), 46),
                 arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["vermilion"]),
                 fontsize=6.6, va="center", color=PALETTE["vermilion"])
    ax1.set_ylim(0, 104)
    ax1.set_ylabel("Share (%)")
    ax1.set_title("(a) Adopted hashrate vs. raw block frequency", loc="left", fontsize=8.3, pad=3)
    ax1.legend(loc="center left", bbox_to_anchor=(0.0, 0.42), fontsize=6.5, frameon=True, framealpha=0.92,
               edgecolor="none")   # empty area before the first TRUC block, clear of the bars

    # Bottom panel: Zoomed carrying share explaining absolute failure
    pre_max_pct = 100.0 * max(mon[k] for k in mon if k <= "2025-05")
    pre_mask = np.array([k <= "2025-05" for k in sorted(mon.keys())])
    colors = [PALETTE["vermilion"] if p else PALETTE["sky"] for p in pre_mask]
    ax2.bar(m_dates, m_vals, width=22, color=colors, alpha=0.8)
    # the absolute rule needs a share s of a pool's last W blocks to carry the rule; the grid's smallest s (
    # this line was hand-set at 10%, below the grid's smallest value)
    s_min = 100.0 * min(GRID_S)
    ax2.axhline(s_min, color="#555555", ls=":", lw=0.8)
    ax2.text(pd.Timestamp("2024-07-10"), s_min + 4.0, f"Smallest grid threshold ({s_min:.0f}%)",
             fontsize=6.3, color="#555555")
    ax2.text(pd.Timestamp("2024-07-10"), 20.0, f"Pre-June 2025 max: {pre_max_pct:.2f}%", fontsize=6.5, color=PALETTE["vermilion"], fontweight="bold")
    ax2.set_ylim(0, 86)
    ax2.set_ylabel("TRUC blocks (%)")
    ax2.set_title("(b) Monthly carrying rate: scarce demand masks early policy", loc="left", fontsize=8.3, pad=3)
    ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax2.set_xlim(pd.Timestamp("2024-06-20"), pd.Timestamp("2026-11-25"))
    save_fig(fig, "fig3_demand_vs_adoption", preview_dir)


def fig4_opreturn_pre_post_v30(res: dict, preview_dir: Path | None) -> None:
    df = pd.DataFrame(res["d2_test"]["monthly_opreturn_by_pool"])
    months = sorted(df["mo"].unique())
    x = np.arange(len(months))
    tot_mo = df.groupby("mo")["blocks"].sum().reindex(months).to_numpy()

    stack_groups = [
        ("f2pool", "F2Pool", PALETTE["orange"]),
        ("marapool", "MARA Pool", PALETTE["vermilion"]),
        ("spiderpool", "SpiderPool", PALETTE["purple"]),
        ("foundryusa", "Foundry USA", PALETTE["blue"]),
        ("viabtc", "ViaBTC", PALETTE["green"]),
        ("braiinspool", "Braiins Pool", PALETTE["sky"]),
        ("oceanxyz", "OCEAN / other", PALETTE["gray"]),
    ]

    fig, axes = plt.subplots(1, 2, figsize=(7.15, 3.2), sharey=True, gridspec_kw={"wspace": 0.10})
    v30_idx = months.index("2025-10") - 0.15  # 2025-10-09 near early Oct

    for ax, col, title in (
        (axes[0], "r6a_blocks", "(a) One OP_RETURN > 83 B (setting)"),
        (axes[1], "r6b_blocks", "(b) Several OP_RETURNs (code)"),
    ):
        piv = df.pivot_table(index="mo", columns="grp", values=col, fill_value=0).reindex(months).fillna(0)
        piv["oceanxyz"] = piv.get("oceanxyz", 0) + piv.get("other_named", 0) + piv.get("antpool_friends_other", 0) + piv.get("unknown", 0)
        bottom = np.zeros(len(months))
        for g, lbl, color in stack_groups:
            vals = 100.0 * piv[g].to_numpy() / tot_mo if g in piv.columns else np.zeros(len(months))
            ax.bar(x, vals, bottom=bottom, width=0.82, color=color, label=lbl, edgecolor="none")
            bottom += vals
        ax.axvline(v30_idx, color=PALETTE["charcoal"], ls="--", lw=1.1)
        ax.text(v30_idx - 0.35, 58.0, "v30.0\n(2025-10-09)", ha="right", va="top", fontsize=6.9, color=PALETTE["charcoal"])
        ax.set_title(title, loc="left", pad=4)
        ax.set_xticks(range(0, len(months), 4))
        ax.set_xticklabels([months[i] for i in range(0, len(months), 4)], rotation=30, ha="right", fontsize=7.0)
        ax.set_ylim(0, 62)

    axes[0].set_ylabel("Carrying blocks (% of monthly total)")
    axes[0].annotate("Braiins Pool:\nthis form only\n(Jul 2026 on)", xy=(months.index("2026-10"), 55.2),
                     xytext=(months.index("2025-11"), 47.0), ha="left", va="center",
                     arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["blue"], shrinkA=2),
                     bbox=dict(facecolor="white", alpha=0.9, edgecolor="none", pad=0.6),
                     fontsize=6.7, color=PALETTE["charcoal"])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.07), ncol=7,
               frameon=False, fontsize=7.0, handlelength=1.2, columnspacing=0.9)
    save_fig(fig, "fig4_opreturn_pre_post_v30", preview_dir)


def fig5_r9_2015(r9: dict, preview_dir: Path | None) -> None:
    fz = r9["frozen"]
    d, s = ts_series(fz["curve_series"])
    mon = pd.DataFrame(r9["network_by_month"])
    m_dates = pd.to_datetime(mon["mo"] + "-15")
    m_vals = 100.0 * mon["share"].to_numpy()

    fig, ax = plt.subplots(figsize=(3.55, 2.55))
    ax.bar(m_dates, m_vals, width=22, color=PALETTE["lightgray"], edgecolor="none",
           label="Monthly blocks carrying 41\u201380 B (%)")
    ax.step(d, s, where="post", color=PALETTE["blue"], lw=1.8, label="Adopted hashrate share (frozen est.)")

    dt_mrg = pd.Timestamp(r9["core_dates"]["merge"])
    dt_v10 = pd.Timestamp(r9["core_dates"]["v0.10.0_setting"])
    dt_v11 = pd.Timestamp(r9["core_dates"]["v0.11.0_default"])
    t50_dt = pd.Timestamp(fz["curve"]["T50"]["date"])
    t80_dt = pd.Timestamp(fz["curve"]["T80"]["date"])

    ax.axvline(dt_v10, color=PALETTE["orange"], ls="--", lw=1.0)
    ax.axvline(dt_v11, color=PALETTE["charcoal"], ls="--", lw=1.1)
    ax.text(dt_v10 - pd.Timedelta(days=6), 92, "v0.10.0\n(-datacarriersize)", ha="right", va="top",
            fontsize=6.5, color=PALETTE["vermilion"])
    ax.text(dt_v11 - pd.Timedelta(days=6), 63, "v0.11.0\ndefault (80 B)", ha="right", va="top",
            fontsize=6.6, color=PALETTE["charcoal"])
    ax.scatter([t50_dt, t80_dt], [50, 80], color=PALETTE["blue"], s=20, zorder=5)
    ax.annotate(f"$T_{{50}}$: 2015-10-21 (+103 d)", xy=(t50_dt, 50),
                xytext=(pd.Timestamp("2015-10-25"), 36), ha="left", va="center",
                arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["blue"]),
                bbox=dict(facecolor="white", alpha=0.85, edgecolor="none", pad=0.5),
                fontsize=6.5, color=PALETTE["blue"])
    ax.annotate("$T_{80}$: 2015-12-03\n(+146 d)", xy=(t80_dt, 80),
                xytext=(pd.Timestamp("2016-01-05"), 67), ha="left", va="center",
                arrowprops=dict(arrowstyle="->", lw=0.7, color=PALETTE["blue"]),
                bbox=dict(facecolor="white", alpha=0.85, edgecolor="none", pad=0.5),
                fontsize=6.5, color=PALETTE["blue"])
    ax.axhline(50, color="#666666", lw=0.6, ls=":")
    ax.axhline(80, color="#999999", lw=0.6, ls=":")
    ax.set_ylim(0, 105)
    ax.set_xlim(pd.Timestamp("2014-05-01"), pd.Timestamp("2016-08-01"))
    ax.set_ylabel("Share (%)")
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=6))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.legend(loc="lower right", fontsize=6.3, frameon=True, framealpha=0.92, edgecolor="none")
    save_fig(fig, "fig5_r9_2015", preview_dir)


def _node_series(node: dict, key: str) -> pd.Series:
    """Daily node share (%) on a calendar index, NaN on days without a KIT snapshot (gaps stay gaps)."""
    ser = node["series"]
    s = pd.Series([np.nan if v is None else 100.0 * v for v in ser[key]], index=pd.to_datetime(ser["dates"]))
    return s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"))


def fig6_nodes_vs_hashrate(res: dict, node: dict, preview_dir: Path | None) -> None:
    """Fig. 6: share of reachable nodes whose release relays each rule by default, beside the hashrate."""
    panels = [
        ("R5_SUB_1_SAT_VB", "(a) Sub-1 sat/vB (setting)"),
        ("R6A_OP_RETURN_SINGLE_BIG", "(b) OP_RETURN > 83 B"),
        ("R1_TRUC_V3", "(c) TRUC (version 3)"),
        ("R10_ZERO_FEE_PARENT_1P1C", "(d) 1p1c package"),
        ("R4_EPHEMERAL_DUST", "(e) Ephemeral dust"),
        ("R3_P2A_SPEND", "(f) P2A spend"),
        ("R8_FULL_RBF_DEFAULT", "(g) Full-RBF default"),
        ("R7_TAPROOT_SPEND", "(h) Taproot (2021)"),
    ]
    fig, axes = plt.subplots(2, 4, figsize=(7.15, 4.3), gridspec_kw={"hspace": 0.42, "wspace": 0.12}, sharey=True)
    for ax, (rid, title) in zip(axes.flat, panels):
        nr = node["rules"][rid]
        core_d = pd.Timestamp(nr["core_first_release"]["date"])
        if rid == "R7_TAPROOT_SPEND":
            t_min, t_max = pd.Timestamp("2021-03-01"), pd.Timestamp("2022-09-30")
        else:
            t_min, t_max = pd.Timestamp("2024-07-01"), pd.Timestamp("2026-11-18")
        hs = (res["rules"][rid]["curve_series"] if rid in res["rules"] else
              res["R7_taproot_baseline"].get("curve_series") if rid == "R7_TAPROOT_SPEND" else None)
        if hs:   # full-RBF has no hashrate curve: blocks cannot show it (panel g)
            d, s = ts_series(hs)
            ax.step(d, s, where="post", color=PALETTE["blue"], lw=1.5, label="hashrate (blocks)")
        ns = _node_series(node, rid)
        nw = _node_series(node, f"{rid}__with_fleet")
        ax.plot(nw.index, nw.values, color=PALETTE["gray"], lw=0.6, label="nodes, with fleets")
        ax.plot(ns.index, ns.values, color=PALETTE["charcoal"], lw=1.2, label="nodes (primary)")
        if rid == "R6A_OP_RETURN_SINGLE_BIG":
            ks = node["knots"]["series"]
            k = pd.Series([np.nan if v is None else 100.0 * v for v in ks["of_with_ua__ex_fleet"]],
                          index=pd.to_datetime(ks["dates"]))
            k = k.reindex(pd.date_range(k.index.min(), k.index.max(), freq="D"))
            ax.plot(k.index, k.values, color=PALETTE["orange"], lw=1.0, ls="--", label="Knots share of nodes")
        if rid == "R8_FULL_RBF_DEFAULT":
            r8 = node["r8"]["series"]
            b = pd.Series([100.0 * a / n if n else np.nan for a, n in zip(r8["bit26_all"], r8["n_with_ua"])],
                          index=pd.to_datetime(r8["dates"]))
            b = b.reindex(pd.date_range(b.index.min(), b.index.max(), freq="D"))
            ax.plot(b.index, b.values, color=PALETTE["vermilion"], lw=1.0, ls="--", label="service bit 26")
        ax.axvline(core_d, color=PALETTE["charcoal"], ls="--", lw=0.8)
        ax.text(core_d + pd.Timedelta(days=6), 96, nr["core_first_release"]["tag"], fontsize=6.4,
                color=PALETTE["charcoal"], va="top")
        t50 = nr["node"]["T50"]
        if t50:
            ax.scatter([pd.Timestamp(t50["date"])], [50], color=PALETTE["charcoal"], s=14, zorder=6)
        h50 = nr["hash"].get("T50")
        if h50:
            ax.scatter([pd.Timestamp(h50)], [50], color=PALETTE["blue"], s=14, zorder=6, marker="s")
        ax.axhline(50, color="#666666", lw=0.5, ls=":")
        ax.set_xlim(t_min, t_max)
        ax.set_ylim(-2, 102)
        ax.set_title(title, loc="left", fontsize=7.6, pad=3)
        # January ticks carry the year, July ticks "Jul"
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(
            lambda v, _: (lambda d: str(d.year) if d.month == 1 else "Jul")(mdates.num2date(v))))
        ax.tick_params(axis="x", labelsize=6.4, rotation=0)
        ax.tick_params(axis="y", labelsize=6.6)
    for ax in axes[:, 0]:
        ax.set_ylabel("Share (%)", fontsize=7.5)
    h1, l1 = axes[0, 0].get_legend_handles_labels()
    h2, l2 = axes[0, 1].get_legend_handles_labels()
    h3, l3 = axes[1, 2].get_legend_handles_labels()
    extra = [(h, l) for h, l in zip(h2 + h3, l2 + l3) if l not in l1]
    from matplotlib.lines import Line2D
    marks = [(Line2D([], [], color=PALETTE["blue"], marker="s", ls="", ms=4), "hashrate $T_{50}$"),
             (Line2D([], [], color=PALETTE["charcoal"], marker="o", ls="", ms=4), "node $T_{50}$")]
    extra += marks
    fig.legend(h1 + [h for h, _ in extra], l1 + [l for _, l in extra], loc="lower center", ncol=4,
               frameon=False, fontsize=6.8, bbox_to_anchor=(0.5, -0.035))
    save_fig(fig, "fig6_nodes_vs_hashrate", preview_dir)


def fig0_upgrade_chain(res: dict, node: dict, fees: dict | None, preview_dir: Path | None) -> None:
    """Summary figure: per rule, Core's first release, the day half the hashrate mined the rule and the day
    half of reachable nodes relayed it by default, on one time axis; the fees the rule paid adopters on the right."""
    rows = [("R5_SUB_1_SAT_VB", "Sub-1 sat/vB fee floor"),
            ("R1_TRUC_V3", "TRUC (version 3)"), ("R10_ZERO_FEE_PARENT_1P1C", "1p1c package relay"),
            ("R4_EPHEMERAL_DUST", "Ephemeral dust"), ("R3_P2A_SPEND", "P2A anchor spend"),
            ("R6A_OP_RETURN_SINGLE_BIG", "One OP_RETURN > 83 B"), ("R6B_OP_RETURN_MULTI", "Several OP_RETURNs")]
    groups = [(0, 0, "Fee floor"), (1, 4, "Lightning safety"), (5, 6, "Data carrier")]
    fig, ax = plt.subplots(figsize=(7.15, 2.75))
    y = np.arange(len(rows))[::-1].astype(float)
    for (i0, i1, _), shade in zip(groups, [True, False, True]):
        if shade:
            ax.axhspan(y[i1] - 0.5, y[i0] + 0.5, color=PALETTE["lightgray"], alpha=0.55, lw=0, zorder=0)
    for yi, (rid, label) in zip(y, rows):
        e = res["rules"][rid]
        tag = pd.Timestamp(e["core_dates"]["primary"])
        h50 = pd.Timestamp(e["curve"]["T50"]["date"])
        nr = node["rules"][rid]
        n50 = pd.Timestamp(nr["node"]["T50"]["date"]) if nr["node"]["T50"] else None
        frag = nr["variants_with_T50"] < len(nr["variants"])
        pts = [tag, h50] + ([n50] if n50 is not None else [])
        ax.plot([min(pts), max(pts)], [yi, yi], color=PALETTE["gray"], lw=1.0, zorder=1)
        ax.plot(tag, yi, marker="D", ms=6.5, mfc="white", mec=PALETTE["charcoal"], mew=1.2, ls="none", zorder=3)
        ax.plot(h50, yi, marker="o", ms=7, color=PALETTE["blue"], ls="none", zorder=4)
        if n50 is not None:
            ax.plot(n50, yi, marker="s", ms=6, ls="none", zorder=4, mec=PALETTE["charcoal"], mew=1.1,
                    mfc="white" if frag else PALETTE["charcoal"])
        if fees is not None:
            f = fees["rules"][rid]["adopters_90d"]["share_of_fees"]
            ax.text(1.005, yi, (f"{100 * f:.1f}%" if f >= 0.01 else f"{100 * f:.3f}%"), transform=ax.get_yaxis_transform(),
                    va="center", ha="left", fontsize=7.5, color=PALETTE["charcoal"])
    ax.set_yticks(y)
    ax.set_yticklabels([r[1] for r in rows])
    for i0, i1, g in groups:
        ax.text(-0.285, (y[i0] + y[i1]) / 2, g, transform=ax.get_yaxis_transform(), rotation=90, va="center",
                ha="center", fontsize=7.5, style="italic", color=PALETTE["charcoal"])
    if fees is not None:
        ax.text(1.005, y[0] + 0.85, "Fees paid", transform=ax.get_yaxis_transform(), ha="left", va="bottom",
                fontsize=7.5, weight="bold")
    ax.set_ylim(y[-1] - 0.6, y[0] + 0.6)
    ax.set_xlim(pd.Timestamp("2024-08-01"), pd.Timestamp("2026-12-15"))
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 4, 7, 10]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    h = [plt.Line2D([], [], marker="D", ms=6, mfc="white", mec=PALETTE["charcoal"], ls="none"),
         plt.Line2D([], [], marker="o", ms=6.5, color=PALETTE["blue"], ls="none"),
         plt.Line2D([], [], marker="s", ms=5.5, color=PALETTE["charcoal"], ls="none"),
         plt.Line2D([], [], marker="s", ms=5.5, mfc="white", mec=PALETTE["charcoal"], ls="none")]
    ax.legend(h, ["First Core release", "Half of hashrate mines it", "Half of nodes relay it",
                  "Half of nodes (some variants)"], loc="upper center", bbox_to_anchor=(0.43, 1.17), ncol=4,
              frameon=False, handletextpad=0.3, columnspacing=1.2)
    save_fig(fig, "fig0_upgrade_chain", preview_dir)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=Path, default=None, help="Optional dir for PNG previews")
    ap.add_argument("--only", default=None, help="Render one figure only, e.g. fig6")
    args = ap.parse_args()
    setup_style()
    res = json.loads((DATA_DIR / "results.json").read_text(encoding="utf-8"))
    r9 = json.loads((DATA_DIR / "r9_2015.json").read_text(encoding="utf-8"))
    node_path = DATA_DIR / "node_adoption.json"
    node = json.loads(node_path.read_text(encoding="utf-8")) if node_path.exists() else None
    fee_path = DATA_DIR / "fee_shares.json"
    fees = json.loads(fee_path.read_text(encoding="utf-8")) if fee_path.exists() else None
    if args.only == "fig0":
        fig0_upgrade_chain(res, node, fees, args.preview)
        print(f"wrote fig0 to {FIGURES_DIR}")
        return 0
    if args.only == "fig6":
        fig6_nodes_vs_hashrate(res, node, args.preview)
        print(f"wrote fig6 to {FIGURES_DIR}")
        return 0
    fig1_adoption_curves(res, args.preview)
    fig2_pool_heatmap(res, args.preview)
    fig3_demand_vs_adoption(res, args.preview)
    fig4_opreturn_pre_post_v30(res, args.preview)
    fig5_r9_2015(r9, args.preview)
    if node is not None:                       # stage 08b: relay nodes beside the hashrate
        fig6_nodes_vs_hashrate(res, node, args.preview)
        fig0_upgrade_chain(res, node, fees, args.preview)      # summary figure
    print(f"wrote {5 + 2 * (node is not None)} PDFs to {FIGURES_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

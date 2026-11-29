"""
The frozen adoption estimator of paper 05 (frozen 2026-11-11 before any run).

Ctx holds per-block arrays (heights, dates, pools, trailing block shares). Ctx.regime dates each pool with the
relative regime rule (or the absolute variant kept in the sensitivity grid); Ctx.curve turns pool dates into the
adopted block share; Ctx.tlevels reads T50/T80 and the days to each Core date; opportunity() is the Poisson test.
"""

import math

import numpy as np
import pandas as pd

from config import DATE_AT_FIRST_CARRYING, HASH_WIN, HIGH_VOLUME, MIN_BLOCKS_UNIT, OPP_WIN as WIN, REF_PAD


def poisson_cdf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0
    s, term = 0.0, math.exp(-lam)
    for i in range(k + 1):
        if i > 0:
            term *= lam / i
        s += term
    return min(1.0, s)


def rule_class(rid: str) -> str:
    return "high_volume" if rid in HIGH_VOLUME else "rare"


class Ctx:
    """Per-block arrays shared by every cell: heights, dates, units, per-pool block indices and hashrate shares."""

    def __init__(self, B: pd.DataFrame):
        self.B = B
        self.h = B["height"].to_numpy()
        self.N = len(self.h)
        self.ts = B["time"].to_numpy().astype(np.int64)
        self.dates = B["t"].dt.strftime("%Y-%m-%d").to_numpy()
        units = B["pool_slug"].to_numpy()
        vc = pd.Series(units).value_counts()
        self.big = [u for u, n in vc.items() if n >= MIN_BLOCKS_UNIT and u != "unknown"]
        self.uidx = {u: np.flatnonzero(units == u) for u in vc.index}
        n = np.arange(1, self.N + 1)
        lo = np.searchsorted(self.h, self.h - HASH_WIN, side="right")
        self.share = {}
        for u in self.big:
            cs = np.concatenate([[0], np.cumsum(units == u)])
            self.share[u] = (cs[n] - cs[lo]) / (n - lo)
        # Blocks outside the curve units : 'unknown' and pools under MIN_BLOCKS_UNIT. They stay in every
        # denominator as not adopted; these trailing shares give the bound with all of them adopted from the start.
        # Only full trailing windows count (at a window's first blocks the share of one block can be 1/2).
        full = (n - lo) >= HASH_WIN
        cs = np.concatenate([[0], np.cumsum(units == "unknown")])
        self.unknown_share = np.where(full, (cs[n] - cs[lo]) / (n - lo), 0.0)
        cs = np.concatenate([[0], np.cumsum(~np.isin(units, self.big))])
        self.nonunit_share = np.where(full, (cs[n] - cs[lo]) / (n - lo), 0.0)

    def regime(self, cnt: np.ndarray, m: int, W: int, s: float, K: int, ref: str) -> dict:
        """H_regime index per big pool (None if never)."""
        carry = cnt >= m
        csum = np.concatenate([[0], np.cumsum(carry)])
        out = {}
        self.censored = set()
        for u in self.big:
            ui = self.uidx[u]
            if len(ui) < W:
                out[u] = None
                continue
            uc = carry[ui].astype(np.int64)
            k = np.convolve(uc, np.ones(W, dtype=np.int64), "valid")
            if ref == "absolute":
                ok = k >= s * W
            else:
                a = np.maximum(ui[: len(k)] - REF_PAD, 0)
                b = np.minimum(ui[W - 1:] + REF_PAD + 1, self.N)
                ucar = ui[uc.astype(bool)]
                rest_c = (csum[b] - csum[a]) - (np.searchsorted(ucar, b) - np.searchsorted(ucar, a))
                rest_n = (b - a) - (np.searchsorted(ui, b) - np.searchsorted(ui, a))
                q = rest_c / np.maximum(rest_n, 1)
                ok = (k >= K) & (k / W >= s * q)
            if ok.any():
                # Deviation from method.md (logged in report.md): date the regime at the first carrying block of the
                # first qualifying window, not at the window's first block. For small pools a W-block window spans
                # months, and the window start can precede any evidence.
                j = int(np.argmax(ok))
                out[u] = int(ui[j + int(np.argmax(uc[j:j + W]))]) if DATE_AT_FIRST_CARRYING else int(ui[j])
                if j == 0:
                    self.censored.add(u)
            else:
                out[u] = None
        return out

    def curve(self, H: dict) -> np.ndarray:
        acc = np.zeros(self.N)
        for u, i in H.items():
            if i is not None and u in self.share:
                acc[i:] += self.share[u][i:]
        return acc

    def bound(self, cv: np.ndarray, core: dict) -> dict:
        """T50/T80 if every block outside the curve units had adopted from the first full trailing window."""
        return {"T50_T80_nonunits_adopted": self.tlevels(np.minimum(cv + self.nonunit_share, 1.0), core),
                "max_trailing_unknown_share": round(float(self.unknown_share.max()), 5),
                "max_trailing_nonunit_share": round(float(self.nonunit_share.max()), 5)}

    def days(self, i: int, date: str) -> int:
        return int((self.ts[i] - pd.Timestamp(date, tz="UTC").timestamp()) // 86400)

    def tlevels(self, cv: np.ndarray, core: dict) -> dict:
        res = {}
        for lvl in (0.5, 0.8):
            ok = cv >= lvl
            key = f"T{int(lvl * 100)}"
            if not ok.any():
                res[key] = None
                continue
            i = int(np.argmax(ok))
            res[key] = {"height": int(self.h[i]), "date": self.dates[i],
                        **{f"d_{k}": self.days(i, v) for k, v in core.items()}}
        res["share_end"] = round(float(cv[-1]), 4)
        return res


def opportunity(ctx: Ctx, cnt: np.ndarray, m: int, u: str, before_idx) -> dict:
    """Blocks of u carrying the rule before before_idx vs expected if u matched other pools within +-WIN blocks."""
    carry = cnt >= m
    csum = np.concatenate([[0], np.cumsum(carry)])
    ui = ctx.uidx[u]
    ui = ui[ui < before_idx] if before_idx is not None else ui
    if len(ui) == 0:
        return {"blocks": 0, "obs": 0, "exp": 0.0, "p": None}
    allu = ctx.uidx[u]
    ucar = allu[carry[allu]]
    a = np.maximum(ui - WIN, 0)
    b = np.minimum(ui + WIN + 1, ctx.N)
    rest_c = (csum[b] - csum[a]) - (np.searchsorted(ucar, b) - np.searchsorted(ucar, a))
    rest_n = (b - a) - (np.searchsorted(allu, b) - np.searchsorted(allu, a))
    exp_ = float((rest_c / np.maximum(rest_n, 1)).sum())
    obs = int(carry[ui].sum())
    return {"blocks": int(len(ui)), "obs": obs, "exp": round(exp_, 2),
            "p": (round(poisson_cdf(obs, exp_), 6) if exp_ > 0 else None)}


def curve_series(ctx: Ctx, H: dict[str, int | None], cv: np.ndarray) -> list[dict]:
    """Compact adopted-share series: daily endpoints plus exact regime-jump transitions."""
    idxs = {0, ctx.N - 1}
    # Last block of each UTC date preserves trailing-share curve across quiet periods
    _, first_next = np.unique(ctx.dates, return_index=True)
    for k in first_next:
        if k > 0:
            idxs.add(int(k - 1))
    for i in H.values():
        if i is not None:
            idxs.add(int(i))
            if i > 0:
                idxs.add(int(i - 1))
    return [{"h": int(ctx.h[idx]), "d": str(ctx.dates[idx]), "s": round(float(cv[idx]), 4)}
            for idx in sorted(idxs)]


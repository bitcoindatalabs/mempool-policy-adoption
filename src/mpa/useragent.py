"""
Bitcoin P2P user-agent parser, version 1.0.0: the parser that produced the client, version and Knots-date
columns of this paper's node extract (stage 00; parser_version in data/node_adoption.json). Published with the
paper so that the client mapping can be checked against KIT's raw snapshots. Not used by any stage here.

A node announces a free-text user agent ("subversion") in its version message, BIP 14 style:
``/Name:Version(comment; comment)/Name:Version/``. Bitcoin Core announces ``/Satoshi:28.1.0/``; Knots announces
``/Satoshi:28.1.0/Knots:20250305/``; anyone can announce anything.

``parse_useragent(s)`` returns a dict with:

    client          coarse group: Core | Knots | btcd | bcoin | libbitcoin | other | unknown
                    (``unknown`` = no user agent: None or empty string)
    client_detail   the specific implementation: Core, Knots, btcd, bcoin, libbitcoin, Unlimited, Classic, XT,
                    btc1, Bitcoin ABC, BUCash, Bitcoin SV, ... or the first component's name for anything unlisted
    chain           btc | bch | bsv | other | unknown   (chain the implementation follows; fork clients that
                    reached a Bitcoin monitor still show up, and denominators may want to drop them)
    version         the announced version as digits, e.g. "0.15.1", "28.1.0", "0.19.0.1" (None if absent)
    version_major / version_minor / version_patch / version_build   ints (build = 4th part, None if absent)
    release_line    Core-style maintenance line: "0.15" for 0.x versions, "28" for 22+ (None if not Core/Knots)
    knots_date      Knots build date as "YYYY-MM-DD" (Knots only)
    dev_build       True when minor or patch is 99 (Core's pre-release master builds)
    ua_comments     every parenthesised comment, in order, joined by "; " (e.g. "UASFSegWitBIP148", "BIP110")
    ua_extra        components after the client's own, e.g. "UASFSegwit:0.3(BIP148)" (joined by "/")
    ua_flags        normalised tags found anywhere in the string, sorted, joined by ";": bip148, bip110,
                    segwit2x, no2x, bitcore, omni, crawler (KIT's own monitors, btcnodes.io's crawler)
    release_known   Core only: True when the version is a Bitcoin Core release (CORE_RELEASES), else False;
                    None for every other client (Knots carries its own patch numbers, e.g. 29.4.2)
    parse_status    ok | empty | unknown_client | malformed | implausible_version

"Satoshi" strings whose version is no Core release line (0.0.x, 1.x-21.x, 0.22+, or a major beyond the newest
known release + 1) are not counted as Core: client "other", client_detail "Satoshi (not a Core version)",
parse_status "implausible_version" (e.g. the 600 AS63949 endpoints announcing /Satoshi:0.0.0/ in 2021). The
SegWit2x client btc1 announced /Satoshi:1.14.5(2x)/ and is labelled btc1.

The raw string is always kept by callers; this parser never edits it. Bump ``PARSER_VERSION`` whenever a change
alters any output for any input.
"""

from __future__ import annotations

import re
from functools import lru_cache

PARSER_VERSION = "1.0.0"

CLIENTS = ("Core", "Knots", "btcd", "bcoin", "libbitcoin", "other", "unknown")

# Bitcoin Core releases as (major, minor, patch, build): the union of doc/release-notes/ in bitcoin/bitcoin master
# (checked out 2026-11-13) and the non-rc release folders of bitcoin-core/guix.sigs (adds 32.0). Extend it when a
# new release ships; a newer major than the last one + 1 is treated as implausible.
CORE_RELEASES_AS_OF = "2026-11-13"
_CORE_RELEASES_TXT = """
0.3.12 0.3.13 0.3.14 0.3.15 0.3.16 0.3.17 0.3.18 0.3.19 0.3.20 0.3.20.1 0.3.20.2 0.3.21 0.3.22 0.3.23 0.3.24
0.4.0 0.4.1 0.4.2 0.4.3 0.4.4 0.4.5 0.4.6 0.5.0 0.5.1 0.5.2 0.5.3 0.5.4 0.5.5 0.6.0 0.6.1 0.6.2 0.6.3
0.7.0 0.7.1 0.7.2 0.8.0 0.8.1 0.8.2 0.8.3 0.8.4 0.8.5 0.8.6 0.9.0 0.9.1 0.9.2 0.9.2.1 0.9.3 0.9.4 0.9.5
0.10.0 0.10.1 0.10.2 0.10.3 0.10.4 0.11.0 0.11.1 0.11.2 0.12.0 0.12.1 0.13.0 0.13.1 0.13.2
0.14.0 0.14.1 0.14.2 0.14.3 0.15.0 0.15.0.1 0.15.1 0.15.2 0.16.0 0.16.1 0.16.2 0.16.3 0.17.0 0.17.0.1 0.17.1
0.18.0 0.18.1 0.19.0 0.19.0.1 0.19.1 0.20.0 0.20.1 0.20.2 0.21.0 0.21.1 0.21.2
22.0 22.1 23.0 23.1 23.2 24.0 24.0.1 24.1 24.2 25.0 25.1 25.2 26.0 26.1 26.2 27.0 27.1 27.2
28.0 28.1 28.2 28.3 28.4 29.0 29.1 29.2 29.3 29.4 29.5 30.0 30.1 30.2 30.3 30.4 31.0 31.1 31.2 32.0 32.1
"""


def _vtuple(v: str) -> tuple[int, int, int, int]:
    parts = [int(x) for x in v.split(".")] + [0, 0, 0]
    return tuple(parts[:4])  # type: ignore[return-value]


CORE_RELEASES = frozenset(_vtuple(v) for v in _CORE_RELEASES_TXT.split())
CORE_MAX_MAJOR = max(t[0] for t in CORE_RELEASES)

_FLAG_PATTERNS = (
    ("bip148", re.compile(r"bip\s*148", re.I)),
    ("bip110", re.compile(r"bip\s*110", re.I)),
    ("no2x", re.compile(r"no\s*2x", re.I)),
    ("segwit2x", re.compile(r"(?<![a-z])(?<!no)(?<!no )2x\b|btc1|segwit2x", re.I)),
    ("omni", re.compile(r"\bomni\s*:", re.I)),
)

# One component: name ":" version, optional "(comments)". Names may contain spaces, dots and dashes.
_COMPONENT = re.compile(r"(?P<name>[^/:()]+?)\s*:\s*(?P<ver>[^/:()]*?)\s*(?:\((?P<cmt>[^()]*)\))?\s*(?=/|$)")
_NUMVER = re.compile(r"^v?(?P<num>\d+(?:\.\d+){0,3})(?P<rest>.*)$")
_KNOTS_DATE = re.compile(r"^(?P<y>20\d\d)(?P<m>[01]\d)(?P<d>[0-3]\d)")

# Lower-cased component name -> (client group, client_detail, chain).
_NAMED = {
    "satoshi": ("Core", "Core", "btc"),
    "knots": ("Knots", "Knots", "btc"),
    "btcd": ("btcd", "btcd", "btc"),
    "btcwire": ("btcd", "btcd", "btc"),
    "bcoin": ("bcoin", "bcoin", "btc"),
    "libbitcoin": ("libbitcoin", "libbitcoin", "btc"),
    "bitcoinunlimited": ("other", "Unlimited", "btc"),
    "classic": ("other", "Classic", "btc"),
    "bitcoin xt": ("other", "XT", "btc"),
    "xt": ("other", "XT", "btc"),
    "btc1": ("other", "btc1", "btc"),
    "statoshi": ("other", "Statoshi", "btc"),
    "bitcoin abc": ("other", "Bitcoin ABC", "bch"),
    "bucash": ("other", "BUCash", "bch"),
    "bitcoin cash node": ("other", "Bitcoin Cash Node", "bch"),
    "bchd": ("other", "bchd", "bch"),
    "bitcoin xbc": ("other", "Bitcoin XBC", "bch"),
    "bitcoin core sq": ("other", "Bitcoin Core SQ", "bch"),
    "flowee": ("other", "Flowee", "bch"),
    "bitcoin verde": ("other", "Bitcoin Verde", "bch"),
    "kth": ("other", "Knuth", "bch"),
    "knuth": ("other", "Knuth", "bch"),
    "bitcoin sv": ("other", "Bitcoin SV", "bsv"),
    "bitcoin gold": ("other", "Bitcoin Gold", "other"),
    "bitcoingold": ("other", "Bitcoin Gold", "other"),
    "bitcore": ("other", "BitCore (BTX)", "other"),
    "superbitcoin": ("other", "SuperBitcoin", "other"),
    "btcc": ("other", "BTCC", "btc"),
    "therealbitcoin.org": ("other", "TheRealBitcoin (TRB)", "btc"),
    "therealbitcoin": ("other", "TheRealBitcoin (TRB)", "btc"),
    "bitcoin-seeder": ("other", "bitcoin-seeder", "btc"),
    "bitcoinj": ("other", "bitcoinj", "btc"),
    "breadwallet": ("other", "breadwallet", "btc"),
    "bither": ("other", "Bither", "btc"),
    "gocoin": ("other", "Gocoin", "btc"),
    "bitcoin knots": ("Knots", "Knots", "btc"),
    "floresta": ("other", "Floresta", "btc"),
    "cornellfalconnetwork": ("other", "Falcon relay network", "btc"),
    "utreexod": ("other", "utreexod", "btc"),
}

# Measurement crawlers (not nodes anyone runs): matched anywhere in the lower-cased string.
_CRAWLERS = (("kitdsn", "KIT DSN monitor"), ("kit.edu", "KIT DSN monitor"), ("btcnodes:", "btcnodes.io crawler"))

# Fork clients that keep the "Satoshi" name but follow another chain: matched on a comment token.
_SATOSHI_CHAIN_COMMENTS = {"bitcoin abc": "bch"}


def _int(x: str | None) -> int | None:
    return int(x) if x is not None and x != "" else None


def _split_version(ver: str | None) -> dict:
    out = {"version": None, "version_major": None, "version_minor": None, "version_patch": None,
           "version_build": None}
    if not ver:
        return out
    m = _NUMVER.match(ver.strip())
    if not m:
        return out
    parts = m.group("num").split(".")
    if any(len(x) > 9 for x in parts):  # not a version (dates, garbage): keep only the raw string
        return out
    parts += [None] * (4 - len(parts))
    out["version"] = m.group("num")
    out["version_major"], out["version_minor"], out["version_patch"], out["version_build"] = map(_int, parts)
    return out


def _release_line(major: int | None, minor: int | None) -> str | None:
    if major is None:
        return None
    if major == 0:
        return f"0.{minor}" if minor is not None else None
    return str(major)


def _components(s: str) -> list[dict]:
    comps = []
    for m in _COMPONENT.finditer(s):
        name = m.group("name").strip()
        if not name:
            continue
        comps.append({"name": name, "ver": (m.group("ver") or "").strip(), "cmt": m.group("cmt"),
                      "text": m.group(0).strip()})
    return comps


def _lookup(name: str) -> tuple[str, str, str] | None:
    key = name.strip().lower()
    if key in _NAMED:
        return _NAMED[key]
    # Prefixed names such as "Free the Markets ... https://btcpop.co /BitcoinUnlimited" end with the real name,
    # and "BitcoinUnlimited  https://btcpop.co" starts with it.
    for k, v in _NAMED.items():
        if key.endswith(" " + k) or key.startswith(k + " "):
            return v
    return None


@lru_cache(maxsize=200_000)
def _parse_cached(s: str) -> tuple:
    res = parse_useragent_uncached(s)
    return tuple(sorted(res.items()))


def parse_useragent(s: str | None) -> dict:
    """Parse one user-agent string. Cached; returns a fresh dict each call."""
    if s is None:
        return parse_useragent_uncached(None)
    return dict(_parse_cached(s))


def parse_useragent_uncached(s: str | None) -> dict:
    out = {"client": "unknown", "client_detail": None, "chain": "unknown", "release_line": None,
           "knots_date": None, "dev_build": False, "ua_comments": None, "ua_extra": None, "ua_flags": None,
           "release_known": None, "parse_status": "empty"}
    out.update(_split_version(None))
    if s is None or s.strip() == "" or s.strip("/ ") == "":
        return out

    comps = _components(s)
    comments = [c["cmt"].strip() for c in comps if c["cmt"] is not None and c["cmt"].strip()]
    out["ua_comments"] = "; ".join(comments) if comments else None
    flags = {name for name, rx in _FLAG_PATTERNS if rx.search(s)}
    if any(re.search(r"bitcore", c, re.I) for c in comments):
        flags.add("bitcore")  # BitPay's Bitcore patch set (a comment), not the BitCore (BTX) client name
    low = s.lower()
    crawler = next((label for token, label in _CRAWLERS if token in low), None)
    if crawler:
        flags.add("crawler")
    out["ua_flags"] = ";".join(sorted(flags)) if flags else None
    if crawler:
        out.update(client="other", client_detail=crawler, chain="btc", parse_status="ok")
        out.update(_split_version(comps[0]["ver"] if comps else None))
        _finish(out)
        return out
    if not comps:
        out.update(client="other", client_detail=s.strip("/ ")[:64] or None, chain="unknown",
                   parse_status="malformed")
        return out

    names = [c["name"].lower() for c in comps]
    lookups = [_lookup(c["name"]) for c in comps]
    status = "ok"

    # Knots: any component named Knots (or "Bitcoin Knots"), or a "knots" comment on a Satoshi component.
    knots_idx = next((i for i, lk in enumerate(lookups) if lk and lk[0] == "Knots"), None)
    satoshi_idx = next((i for i, n in enumerate(names) if n == "satoshi"), None)
    knots_comment = satoshi_idx is not None and any(
        re.search(r"\bknots\b", c["cmt"] or "", re.I) for c in comps[satoshi_idx:satoshi_idx + 1])

    if knots_idx is not None or knots_comment:
        base = comps[satoshi_idx] if satoshi_idx is not None else comps[knots_idx]
        out.update(client="Knots", client_detail="Knots", chain="btc")
        if satoshi_idx is not None:
            out.update(_split_version(base["ver"]))
        if knots_idx is not None:
            km = _KNOTS_DATE.match(comps[knots_idx]["ver"])
            if km:
                out["knots_date"] = f"{km.group('y')}-{km.group('m')}-{km.group('d')}"
            if satoshi_idx is None:
                # "Bitcoin Knots:29.1.0" style: the version sits on the Knots component.
                out.update(_split_version(comps[knots_idx]["ver"]))
        own = {i for i in (satoshi_idx, knots_idx) if i is not None}
    else:
        # The client is the first component we recognise; btcd puts btcwire first, so prefer btcd's own entry.
        idx = next((i for i, lk in enumerate(lookups) if lk), None)
        if idx is not None and names[idx] == "btcwire":
            idx = next((i for i, n in enumerate(names) if n == "btcd"), idx)
        if idx is None:
            first = comps[0]
            out.update(client="other", client_detail=first["name"][:64], chain="unknown",
                       parse_status="unknown_client")
            out.update(_split_version(first["ver"]))
            out["ua_extra"] = "/".join(c["text"] for c in comps[1:]) or None
            _finish(out)
            return out
        group, detail, chain = lookups[idx]
        out.update(_split_version(comps[idx]["ver"]))
        if names[idx] == "satoshi":
            for c in comments:
                for token, ch in _SATOSHI_CHAIN_COMMENTS.items():
                    if token in c.lower():
                        group, detail, chain = "other", "Bitcoin ABC", ch
            if group == "Core":
                mj, mn = out["version_major"], out["version_minor"]
                if mj == 1 and mn in (14, 15) and "segwit2x" in flags:
                    group, detail = "other", "btc1"
                elif (mj is None or (mj == 0 and (mn is None or mn == 0 or mn > 21))
                      or (1 <= mj <= 21 and not (mj == 21 and mn == 99))  # 21.99 = master before 22.0
                      or mj > CORE_MAX_MAJOR + 1):
                    group, detail, chain, status = "other", "Satoshi (not a Core version)", "unknown", \
                        "implausible_version"
        out.update(client=group, client_detail=detail, chain=chain)
        own = {idx}
        if names[idx] == "btcd":
            own |= {i for i, n in enumerate(names) if n == "btcwire"}

    out["ua_extra"] = "/".join(c["text"] for i, c in enumerate(comps) if i not in own) or None
    out["parse_status"] = status
    _finish(out)
    return out


def _finish(out: dict) -> None:
    if out["client"] in ("Core", "Knots"):
        out["release_line"] = _release_line(out["version_major"], out["version_minor"])
    out["dev_build"] = bool(out["version_minor"] == 99 or out["version_patch"] == 99)
    if out["client"] == "Core":
        v = (out["version_major"], out["version_minor"], out["version_patch"] or 0, out["version_build"] or 0)
        out["release_known"] = v in CORE_RELEASES

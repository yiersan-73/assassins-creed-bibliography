"""
Post-Ingestion Zotero Library Auditor & Batch Rollback CLI
==========================================================
Audits a live Zotero library (via `.env` credentials) or any read-only public
Zotero Group (`--group-id`, zero API keys required) against rules externalized in
`domain_config.json` and `taxonomy.json`.

Capabilities:
  1. Audit Targets: `--full` (entire library), `--latest-batch` / `--batch-index`
     (via `batch_history.json`), or explicit `--keys` (checked against the full pool).
  2. Duplicate & Mirror Detection: exact DOI, exact normalized title, and fuzzy /
     cross-language / prefix-truncated mirrors (shared author + close year + similarity).
  3. Metadata Hygiene: empty title/date/creators, inline HTML tags, OCR leading
     page/chapter digits, dirty creator tokens, blocked noise hits, and suspect
     repository/placeholder venues (preserving the legitimate `Loading...` journal).
  4. 4D Taxonomy & Tag Consistency: missing root/dimension collections, redundant
     generic-other buckets, `rel:` / `type:` presence, collection-vs-tag drift, and
     script-to-language heuristics.
  5. Safe Remediation (`.env` write key + Zotero v3 optimistic locking):
     - `--fix-html` strips safe inline HTML tags with `If-Unmodified-Since-Version`.
     - `--rollback-batch` deletes target batch items safely and records them into
       `rejected_cache.json` (requires explicit `--yes`, otherwise previews only).

Usage Examples:
  python audit_library.py --group-id 6777746 --full
  python audit_library.py --latest-batch --export-report audit_report.md
  python audit_library.py --full --fix-html --yes
  python audit_library.py --latest-batch --rollback-batch          # dry-run preview
  python audit_library.py --latest-batch --rollback-batch --yes    # execute rollback
"""

import argparse
import datetime
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import harvest_multisource as multi
import openalextest as core

ZOTERO_API_BASE = "https://api.zotero.org"
PREFERRED_DIM_ORDER = ["Games", "Subjects", "Topics", "Languages"]
HTML_FIELDS = (
    "title",
    "publicationTitle",
    "bookTitle",
    "proceedingsTitle",
    "university",
    "publisher",
)
HTML_TAG_RE = re.compile(r"</?(?:i|em|b|strong|sup|sub|span|p)\b[^>]*>", re.IGNORECASE)
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")

# OCR leading chapter/page artifacts while preserving legitimate historical years (e.g., "1984: ...")
_OCR_LEADING_RE = re.compile(
    r"^\s*(?:"
    r"chapter\s+\d+\b"
    r"|\d{1,4}\s*(?:\u2666)"
    r"|\d{2,4}[A-Z\u00c0-\u024f]"
    r"|\d{1,3}\s+[A-Z\u00c0-\u024f\u201c\u2018\"']"
    r"|\d{1,2}\.\s+[A-Z\u00c0-\u024f]"
    r")",
    re.IGNORECASE,
)
_HISTORICAL_YEAR_PREFIX_RE = re.compile(r"^\s*(?:1[0-9]{3}|20[0-2][0-9])(?:\s*[:\-\u2013\u2014]|\s+(?=[A-Z]))")

_SUSPECT_REPO_EXACT = {
    "hal",
    "dialnet",
    "zenodo",
    "elsevier bv",
    "la referencia",
    "dergipark",
    "theses.fr",
    "cairn.info",
    "srce",
}
_SUSPECT_REPO_PREFIXES = (
    "digital repository (",
    "dialnet (",
    "la referencia (",
    "institutional repository ",
    "theses.fr (",
    "diva (",
    "lirias (",
)
_DATACITE_PLACEHOLDER_HINTS = (":none", ":unkn", ":unav", "(:unkn)")
_DIRTY_CREATOR_EXACT = {"unknown", "anonymous", ":unkn", ":none", ":unav"}
_GENERIC_SHORT_TITLES = {
    "introduction",
    "preface",
    "foreword",
    "editorial",
    "afterword",
    "conclusion",
}
_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "about", "that", "this", "their",
    "dans", "pour", "avec", "des", "les", "une", "sur", "par", "l", "d", "du",
    "los", "las", "del", "una", "con", "por", "para", "que", "das", "dos", "nos",
    "der", "die", "und", "mit", "von", "zur", "zum", "ein", "eine",
    "video", "game", "games", "gaming", "videogame", "videogames", "digital",
    "play", "playing", "history", "historical", "story", "study",
}

_CJK_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_JAPANESE_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_LATIN_PT_MARKERS_RE = re.compile(r"\b(?:jogos|ensino|patrim[\u00f4o]nio|franquia|atrav[\u00e9e]s|educa[\u00e7c][\u00e3a]o)\b", re.IGNORECASE)
_LATIN_ES_MARKERS_RE = re.compile(r"\b(?:videojuegos|ense[\u00f1n]anza|educaci[\u00f3o]n|patrimonio|mediante|trav[\u00e9e]s)\b", re.IGNORECASE)
_LATIN_FR_MARKERS_RE = re.compile(r"\b(?:jeux\s+vid[\u00e9e]o|jeu\s+vid[\u00e9e]o|p[\u00e9e]dagogique|enseignement|patrimoine|histoire|appr[\u00e9e]hender)\b", re.IGNORECASE)
_LATIN_DE_MARKERS_RE = re.compile(r"\b(?:computerspiele?|geschichtswissenschaft|geschichte|rezeption|untersuchung|darstellung|zwischen)\b", re.IGNORECASE)


def atomic_write_text(filepath: Path, content: str) -> None:
    """Atomically write UTF-8 text to disk using a temporary file and os.replace."""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=str(filepath.parent), delete=False, encoding="utf-8", newline=""
    ) as tf:
        tf.write(content)
        temp_name = tf.name
    os.replace(temp_name, filepath)


def _norm_ws(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _extract_year(date_str: Any) -> Optional[int]:
    m = YEAR_RE.search(str(date_str or ""))
    return int(m.group(1)) if m else None


def _venue_of(data: Dict[str, Any]) -> Tuple[str, str]:
    """Return (primary_venue_string, primary_venue_field_name) for a Zotero item."""
    itype = (data.get("itemType") or "").strip()
    if itype == "journalArticle":
        return (data.get("publicationTitle") or "").strip(), "publicationTitle"
    if itype == "bookSection":
        v = (data.get("bookTitle") or data.get("publicationTitle") or data.get("publisher") or "").strip()
        f = "bookTitle" if data.get("bookTitle") else ("publicationTitle" if data.get("publicationTitle") else "publisher")
        return v, f
    if itype == "conferencePaper":
        v = (data.get("proceedingsTitle") or data.get("publicationTitle") or "").strip()
        f = "proceedingsTitle" if data.get("proceedingsTitle") else "publicationTitle"
        return v, f
    if itype == "thesis":
        return (data.get("university") or "").strip(), "university"
    if itype == "book":
        return (data.get("publisher") or "").strip(), "publisher"
    for f in ("publicationTitle", "bookTitle", "proceedingsTitle", "university", "publisher"):
        if (data.get(f) or "").strip():
            return data[f].strip(), f
    return "", "publicationTitle"


def _creator_display_list(data: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for c in (data.get("creators") or []):
        if not isinstance(c, dict):
            continue
        if (c.get("name") or "").strip():
            out.append(_norm_ws(c["name"]))
        else:
            full = _norm_ws(f"{c.get('firstName') or ''} {c.get('lastName') or ''}")
            if full:
                out.append(full)
    return out


def _creator_last_tokens(data: Dict[str, Any]) -> Set[str]:
    tokens: Set[str] = set()
    for c in (data.get("creators") or []):
        if not isinstance(c, dict):
            continue
        if (c.get("creatorType") or "author") == "editor":
            continue
        raw = (c.get("lastName") or c.get("name") or "").lower()
        clean = re.sub(r"[^a-z\u00c0-\u024f]+", " ", raw).strip()
        for tok in clean.split():
            if len(tok) >= 3:
                tokens.add(tok)
    return tokens


def _title_content_tokens(title: str, extra_ignore: Set[str]) -> Set[str]:
    norm = re.sub(r"[^a-z0-9\u00c0-\u024f\u4e00-\u9fff\u3040-\u30ff]+", " ", (title or "").lower())
    return {
        tok for tok in norm.split()
        if len(tok) >= 3 and tok not in _STOPWORDS and tok not in extra_ignore
    }


def _topic_ignore_tokens() -> Set[str]:
    ignore: Set[str] = set()
    for phrase in (core.SEARCH_PHRASES or []):
        for tok in re.split(r"[^a-z0-9]+", phrase.lower()):
            if len(tok) >= 2:
                ignore.add(tok)
    return ignore


def _is_generic_short_or_topic_title(strict_title: str) -> bool:
    if not strict_title:
        return True
    if strict_title in _GENERIC_SHORT_TITLES:
        return True
    for phrase in (core.SEARCH_PHRASES_NORM or []):
        p_strict = multi.normalize_title_strict(phrase)
        if not p_strict:
            continue
        if strict_title == p_strict or strict_title in {
            f"{p_strict} ii",
            f"{p_strict} iii",
            f"{p_strict} iv",
            f"{p_strict} unity",
            f"{p_strict} syndicate",
            f"{p_strict} origins",
            f"{p_strict} odyssey",
            f"{p_strict} valhalla",
            f"{p_strict} mirage",
            f"{p_strict} shadows",
        }:
            return True
    return False


# ==========================================
# Live Zotero HTTP Client & Collection Index
# ==========================================
def build_session(api_key: str) -> requests.Session:
    session = requests.Session()
    headers = {
        "Zotero-API-Version": "3",
        "User-Agent": core.BOT_NAME or "Academic_Literature_Bot/1.0",
    }
    if api_key:
        headers["Zotero-API-Key"] = api_key
    session.headers.update(headers)
    return session


def zotero_get_paginated(session: requests.Session, url: str) -> Tuple[List[dict], int]:
    results: List[dict] = []
    start = 0
    limit = 100
    last_ver = 0
    while True:
        resp = session.get(url, params={"limit": limit, "start": start}, timeout=30)
        resp.raise_for_status()
        hdr_ver = resp.headers.get("Last-Modified-Version")
        if hdr_ver and str(hdr_ver).isdigit():
            last_ver = max(last_ver, int(hdr_ver))
        batch = resp.json()
        if not batch:
            break
        results.extend(batch)
        if len(batch) < limit:
            break
        start += len(batch)
    return results, last_ver


def resolve_target_library(args: argparse.Namespace) -> Dict[str, Any]:
    """Determine Zotero REST prefix, credentials, and whether writes are permitted."""
    if args.group_id:
        gid = str(args.group_id).strip()
        api_key = "" if core._is_placeholder(core.ZOTERO_API_KEY) else core.ZOTERO_API_KEY
        return {
            "mode": "group",
            "id": gid,
            "prefix": f"{ZOTERO_API_BASE}/groups/{gid}",
            "api_key": api_key,
            "root_key": (args.root_collection or "").strip(),
            "can_write": bool(api_key),
        }

    core.validate_runtime_credentials(require_llm=False, require_zotero=True)
    lib_type = "groups" if core.ZOTERO_LIBRARY_TYPE == "group" else "users"
    return {
        "mode": core.ZOTERO_LIBRARY_TYPE,
        "id": core.ZOTERO_USER_ID,
        "prefix": f"{ZOTERO_API_BASE}/{lib_type}/{core.ZOTERO_USER_ID}",
        "api_key": core.ZOTERO_API_KEY,
        "root_key": (args.root_collection or core.ROOT_COLLECTION_KEY).strip(),
        "can_write": True,
    }


def build_live_taxonomy(
    collections: List[dict],
    explicit_root_key: str = "",
) -> Dict[str, Any]:
    """
    Reconstruct `(root_key, dim_keys, col_to_pair, taxonomy_tree)` dynamically
    from live `/collections`, supporting both private libraries and public groups.
    """
    configured_dims = list((core.TAXONOMY or {}).keys()) or list(PREFERRED_DIM_ORDER)
    dim_name_set = set(configured_dims)
    by_key = {c["key"]: c["data"] for c in collections}

    root_key = explicit_root_key
    if not root_key:
        parent_hits: Dict[str, int] = {}
        for c in collections:
            nm = (c["data"].get("name") or "").strip()
            p = (c["data"].get("parentCollection") or "").strip()
            if nm in dim_name_set and p:
                parent_hits[p] = parent_hits.get(p, 0) + 1
        if parent_hits:
            root_key = max(parent_hits, key=parent_hits.get)
        else:
            top_cols = [c["key"] for c in collections if not c["data"].get("parentCollection")]
            if len(top_cols) == 1:
                root_key = top_cols[0]

    dim_key_to_name: Dict[str, str] = {}
    dim_name_to_key: Dict[str, str] = {}
    for c in collections:
        d = c["data"]
        nm = (d.get("name") or "").strip()
        p = (d.get("parentCollection") or "").strip()
        if nm in dim_name_set and ((root_key and p == root_key) or (not root_key and not p)):
            dim_key_to_name[c["key"]] = nm
            dim_name_to_key[nm] = c["key"]

    col_to_pair: Dict[str, Tuple[str, str]] = {}
    taxonomy_tree: Dict[str, Set[str]] = {d: set() for d in dim_name_to_key.keys()}
    for c in collections:
        d = c["data"]
        p = (d.get("parentCollection") or "").strip()
        sub = (d.get("name") or "").strip()
        if p in dim_key_to_name and sub:
            dim = dim_key_to_name[p]
            col_to_pair[c["key"]] = (dim, sub)
            taxonomy_tree.setdefault(dim, set()).add(sub)

    # Fallback to configured taxonomy.json keys if remote has flat or custom hierarchy
    if not col_to_pair and core.TAXONOMY:
        for dim, sub_map in core.TAXONOMY.items():
            for sub, k in sub_map.items():
                col_to_pair[k] = (dim, sub)
                taxonomy_tree.setdefault(dim, set()).add(sub)

    return {
        "root_key": root_key,
        "dim_keys": dim_key_to_name,
        "col_to_pair": col_to_pair,
        "taxonomy_tree": taxonomy_tree,
    }


def build_expected_tag_rules() -> Tuple[Dict[str, str], Dict[Tuple[str, str], str], Dict[str, Set[str]]]:
    """
    Build config-driven tag expectations directly from `domain_config.json`:
      - dim_to_prefix: {dim_name -> tag_prefix}
      - pair_to_tag: {(dim_name, sub_name) -> "<prefix>:<slug>"}
      - generic_other_names: {dim_name -> {fallback/other sub_names}}
    """
    cfg = core.DOMAIN_CONFIG or {}
    tag_dim_cfg = cfg.get("tag_dimensions") or {}
    dim_to_prefix: Dict[str, str] = {}
    pair_to_tag: Dict[Tuple[str, str], str] = {}

    for dim_name, spec in tag_dim_cfg.items():
        spec_dict = spec if isinstance(spec, dict) else {}
        prefix = str(spec_dict.get("prefix") or core._slugify_tag_part(dim_name)).strip()
        dim_to_prefix[dim_name] = prefix
        aliases = spec_dict.get("aliases") or {}
        for sub_name in (core.TAXONOMY.get(dim_name) or {}).keys():
            slug = str(aliases.get(sub_name) or core._slugify_tag_part(sub_name)).strip()
            pair_to_tag[(dim_name, sub_name)] = f"{prefix}:{slug}"

    generic_other_names: Dict[str, Set[str]] = {}
    cfg_other = cfg.get("generic_other_categories") or {}
    for dim_name, ref in cfg_other.items():
        if not ref:
            continue
        dim_map = core.TAXONOMY.get(dim_name) or {}
        if ref in dim_map:
            generic_other_names[dim_name] = {ref}
        else:
            matched = {sub_nm for sub_nm, sub_k in dim_map.items() if sub_k == ref}
            if matched:
                generic_other_names[dim_name] = matched

    return dim_to_prefix, pair_to_tag, generic_other_names


# ==========================================
# Core Audit Detectors
# ==========================================
def detect_duplicates(
    all_items: List[dict],
    target_keys: Optional[Set[str]] = None,
    similarity_threshold: float = 0.78,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Detect exact DOI collisions, exact strict-title duplicates, and fuzzy /
    cross-language / truncated-subtitle mirrors across `all_items`.
    Returns {"hard": [...], "warning": [...]}.
    """
    hard_dups: List[Dict[str, Any]] = []
    warn_dups: List[Dict[str, Any]] = []
    seen_pairs: Set[Tuple[str, str]] = set()
    ignore_toks = _topic_ignore_tokens()

    # Precompute item metadata
    pre = []
    for it in all_items:
        d = it["data"]
        t = (d.get("title") or "").strip()
        st = multi.normalize_title_strict(t)
        pre.append(
            {
                "key": it["key"],
                "title": t,
                "strict_title": st,
                "doi": multi.clean_doi(d.get("DOI")),
                "year": _extract_year(d.get("date")),
                "authors": _creator_last_tokens(d),
                "tokens": _title_content_tokens(t, ignore_toks),
                "venue": _venue_of(d)[0],
            }
        )

    def _in_scope(k1: str, k2: str) -> bool:
        return target_keys is None or k1 in target_keys or k2 in target_keys

    # 1. Exact DOI & Exact Strict Title
    doi_index: Dict[str, List[dict]] = {}
    st_index: Dict[str, List[dict]] = {}
    for p in pre:
        if p["doi"]:
            doi_index.setdefault(p["doi"], []).append(p)
        if p["strict_title"] and len(p["strict_title"]) >= 16 and not _is_generic_short_or_topic_title(p["strict_title"]):
            st_index.setdefault(p["strict_title"], []).append(p)

    for doi, group in doi_index.items():
        if len(group) < 2:
            continue
        base = group[0]
        for dup in group[1:]:
            if not _in_scope(base["key"], dup["key"]):
                continue
            pair = tuple(sorted((base["key"], dup["key"])))
            seen_pairs.add(pair)
            hard_dups.append(
                {
                    "kind": "DUP_DOI",
                    "key_a": base["key"],
                    "key_b": dup["key"],
                    "detail": f"Exact DOI collision: {doi}",
                    "title_a": base["title"],
                    "title_b": dup["title"],
                }
            )

    for st, group in st_index.items():
        if len(group) < 2:
            continue
        base = group[0]
        for dup in group[1:]:
            pair = tuple(sorted((base["key"], dup["key"])))
            if pair in seen_pairs or not _in_scope(base["key"], dup["key"]):
                continue
            seen_pairs.add(pair)
            hard_dups.append(
                {
                    "kind": "DUP_STRICT_TITLE",
                    "key_a": base["key"],
                    "key_b": dup["key"],
                    "detail": f"Exact normalized title collision",
                    "title_a": base["title"],
                    "title_b": dup["title"],
                }
            )

    # 2. Fuzzy / Cross-Language / Prefix-Truncated Mirror Detection
    n = len(pre)
    for i in range(n):
        a = pre[i]
        for j in range(i + 1, n):
            b = pre[j]
            if not _in_scope(a["key"], b["key"]):
                continue
            pair = tuple(sorted((a["key"], b["key"])))
            if pair in seen_pairs:
                continue

            ya, yb = a["year"], b["year"]
            close_year = (ya is not None and yb is not None and abs(ya - yb) <= 2)
            same_or_adj_year = (ya is not None and yb is not None and abs(ya - yb) <= 1)
            shared_auth = a["authors"] & b["authors"]
            sta, stb = a["strict_title"], b["strict_title"]
            min_len = min(len(sta), len(stb))

            prefix_match = False
            if min_len >= 18 and not _is_generic_short_or_topic_title(sta) and not _is_generic_short_or_topic_title(stb):
                shorter, longer = (sta, stb) if len(sta) <= len(stb) else (stb, sta)
                if longer.startswith(shorter) and same_or_adj_year:
                    prefix_match = True

            shared_toks = a["tokens"] & b["tokens"]
            ratio = 0.0
            if min_len >= 16 and (shared_auth or same_or_adj_year):
                ratio = SequenceMatcher(None, sta, stb).ratio()

            reason = ""
            if prefix_match:
                reason = f"Prefix-contained title mirror ({ya} vs {yb})"
            elif shared_auth and close_year and (ratio >= 0.55 or len(shared_toks) >= 2):
                reason = (
                    f"Shared author {sorted(shared_auth)} + close year ({ya} vs {yb}), "
                    f"sim={ratio:.2f}, shared_tokens={sorted(shared_toks)[:4]}"
                )
            elif (
                ratio >= similarity_threshold
                and same_or_adj_year
                and min_len >= 22
                and not _is_generic_short_or_topic_title(sta)
                and not _is_generic_short_or_topic_title(stb)
            ):
                reason = f"High title similarity ({ratio:.2f}) within {ya}/{yb}"

            if reason:
                seen_pairs.add(pair)
                warn_dups.append(
                    {
                        "kind": "DUP_FUZZY_MIRROR",
                        "key_a": a["key"],
                        "key_b": b["key"],
                        "detail": reason,
                        "title_a": a["title"],
                        "title_b": b["title"],
                    }
                )

    return {"hard": hard_dups, "warning": warn_dups}


def audit_item_metadata(data: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Return `(hard_flags, warning_flags)` for metadata hygiene on a single Zotero item."""
    hard: List[str] = []
    warn: List[str] = []

    itype = (data.get("itemType") or "").strip()
    title = (data.get("title") or "").strip()
    date_str = (data.get("date") or "").strip()
    creators = data.get("creators") or []
    venue, venue_field = _venue_of(data)

    if not title:
        hard.append("EMPTY_TITLE")
    if not date_str:
        hard.append("EMPTY_DATE")
    if not creators:
        # Legacy Crossref book chapters sometimes lack chapter-level creators; flag as review warning
        if itype == "bookSection":
            warn.append("MISSING_CREATORS:bookSection")
        else:
            hard.append("EMPTY_CREATORS")

    for field in HTML_FIELDS:
        val = data.get(field)
        if isinstance(val, str) and HTML_TAG_RE.search(val):
            hard.append(f"HTML_TAG_IN:{field}")

    plain_title = re.sub(r"\s+", " ", HTML_TAG_RE.sub("", title)).strip() if title else ""
    if plain_title and _OCR_LEADING_RE.search(plain_title):
        is_safe_year_prefix = bool(_HISTORICAL_YEAR_PREFIX_RE.match(plain_title)) and ("\u2666" not in plain_title[:12])
        if not is_safe_year_prefix:
            warn.append("OCR_LEADING_PREFIX")

    for cname in _creator_display_list(data):
        clow = cname.lower()
        if "#idabnull" in clow or cname.startswith(".") or "http://" in clow or "https://" in clow or "@" in cname:
            hard.append(f"DIRTY_CREATOR:{cname}")
        elif clow in _DIRTY_CREATOR_EXACT or any(ph in clow for ph in _DATACITE_PLACEHOLDER_HINTS):
            hard.append(f"PLACEHOLDER_CREATOR:{cname}")

    # Venue checks (respecting domain-configured preserved venues)
    v_low = venue.lower()
    if itype != "book" and not venue:
        warn.append(f"EMPTY_VENUE:{venue_field}")
    elif venue and not core.is_preserved_venue(venue):
        if v_low in _SUSPECT_REPO_EXACT or any(v_low.startswith(p) for p in _SUSPECT_REPO_PREFIXES):
            warn.append(f"SUSPECT_REPO_VENUE:{venue[:60]}")
        elif any(ph in v_low for ph in _DATACITE_PLACEHOLDER_HINTS):
            hard.append(f"DATACITE_PLACEHOLDER_VENUE:{venue[:60]}")
        elif len(venue) > 140:
            warn.append(f"VERBOSE_VENUE_LEN:{len(venue)}")

    # Check domain blocklists from domain_config.json
    title_low = title.lower()
    for b_auth in (core.BLOCKED_AUTHORS or set()):
        if any(b_auth == c.lower() for c in _creator_display_list(data)):
            hard.append(f"BLOCKED_AUTHOR:{b_auth}")
    if core.is_venue_blocked(v_low):
        hard.append(f"BLOCKED_VENUE:{venue[:60]}")
    for b_kw in (core.BLOCKED_TITLE_KEYWORDS or []):
        if b_kw in title_low:
            hard.append(f"BLOCKED_TITLE_KEYWORD:{b_kw}")

    return hard, warn


def audit_item_taxonomy(
    data: Dict[str, Any],
    live_tax: Dict[str, Any],
    dim_to_prefix: Dict[str, str],
    pair_to_tag: Dict[Tuple[str, str], str],
    generic_other_names: Dict[str, Set[str]],
) -> Tuple[List[str], List[str]]:
    """Return `(hard_flags, warning_flags)` for 4D taxonomy memberships & controlled tags."""
    hard: List[str] = []
    warn: List[str] = []

    cols = set(data.get("collections") or [])
    root_key = live_tax.get("root_key") or ""
    col_to_pair = live_tax.get("col_to_pair") or {}
    tax_tree = live_tax.get("taxonomy_tree") or {}
    tags = {t.get("tag", "").strip() for t in (data.get("tags") or []) if (t.get("tag") or "").strip()}

    if root_key and root_key not in cols:
        hard.append(f"MISSING_ROOT_COLLECTION:{root_key}")

    dim_subs: Dict[str, Set[str]] = {}
    for c in cols:
        pair = col_to_pair.get(c)
        if pair:
            dim, sub = pair
            dim_subs.setdefault(dim, set()).add(sub)

    for dim in tax_tree.keys():
        if not dim_subs.get(dim):
            hard.append(f"MISSING_DIMENSION:{dim}")

    # Generic fallback redundancy vs domain-allowed secondary fallback mounts
    for dim, subs in dim_subs.items():
        other_names = generic_other_names.get(dim) or set()
        if (subs & other_names) and len(subs) > 1:
            if dim in core.ALLOW_SECONDARY_FALLBACK_DIMENSIONS:
                warn.append(f"SECONDARY_FALLBACK_MOUNT:{dim}")
            else:
                hard.append(f"REDUNDANT_GENERIC_OTHER:{dim}")

    if not any(t.startswith("rel:") for t in tags):
        hard.append("MISSING_TAG:rel:*")
    if not any(t.startswith("type:") for t in tags):
        hard.append("MISSING_TAG:type:*")

    # Controlled tag consistency against live collection assignments
    for dim, prefix in dim_to_prefix.items():
        expected_tags: Set[str] = set()
        for sub in dim_subs.get(dim, set()):
            if (dim, sub) in pair_to_tag:
                expected_tags.add(pair_to_tag[(dim, sub)])
            else:
                expected_tags.add(f"{prefix}:{core._slugify_tag_part(sub)}")
        actual_tags = {t for t in tags if t.startswith(f"{prefix}:")}
        if expected_tags != actual_tags:
            hard.append(f"TAG_COLLECTION_DRIFT:{dim}(exp={sorted(expected_tags)},act={sorted(actual_tags)})")

    # Script-to-language heuristic warnings (using Unicode escapes per Rule 9)
    langs_tree = tax_tree.get("Languages") or set()
    assigned_langs = dim_subs.get("Languages") or set()
    title = (data.get("title") or "").strip()
    if langs_tree and assigned_langs and title:
        has_kana = bool(_JAPANESE_KANA_RE.search(title))
        has_han = bool(_CJK_HAN_RE.search(title))
        if has_kana and "Japanese" in langs_tree and "Japanese" not in assigned_langs:
            warn.append("LANG_SCRIPT_MISMATCH:expected=Japanese")
        elif has_han and not has_kana and "Chinese" in langs_tree and "Chinese" not in assigned_langs:
            warn.append("LANG_SCRIPT_MISMATCH:expected=Chinese")
        elif "Other languages" in assigned_langs:
            if "Portuguese" in langs_tree and _LATIN_PT_MARKERS_RE.search(title):
                warn.append("LANG_HINT_MISMATCH:maybe=Portuguese")
            elif "Spanish" in langs_tree and _LATIN_ES_MARKERS_RE.search(title):
                warn.append("LANG_HINT_MISMATCH:maybe=Spanish")
            elif "French" in langs_tree and _LATIN_FR_MARKERS_RE.search(title):
                warn.append("LANG_HINT_MISMATCH:maybe=French")
            elif "German" in langs_tree and _LATIN_DE_MARKERS_RE.search(title):
                warn.append("LANG_HINT_MISMATCH:maybe=German")

    return hard, warn


# ==========================================
# Batch History & Cloud Write Actions
# ==========================================
def load_history_file(history_path: str) -> List[dict]:
    if not os.path.exists(history_path):
        raise SystemExit(
            f"History file '{history_path}' does not exist yet. "
            "Run an ingestion pipeline first or use `--full` / `--group-id`."
        )
    with open(history_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list) or not data:
        raise SystemExit(f"History file '{history_path}' contains no recorded batches.")
    return data


def apply_html_fixes(
    session: requests.Session,
    lib_prefix: str,
    target_items: List[dict],
    execute: bool,
) -> int:
    """Strip safe inline HTML tags from target items using optimistic locking."""
    candidates: List[Tuple[str, int, Dict[str, str]]] = []
    for it in target_items:
        d = it["data"]
        patch: Dict[str, str] = {}
        for field in HTML_FIELDS:
            val = d.get(field)
            if isinstance(val, str) and HTML_TAG_RE.search(val):
                cleaned = re.sub(r"\s+", " ", HTML_TAG_RE.sub("", val)).strip()
                if cleaned != val:
                    patch[field] = cleaned
        if patch:
            candidates.append((it["key"], it["version"], patch))

    if not candidates:
        print("HTML cleanup: 0 items contain inline HTML tags.")
        return 0

    print(f"HTML cleanup: found {len(candidates)} items with inline HTML tags.")
    if not execute:
        for key, _, patch in candidates[:15]:
            print(f"  [DRY-RUN --fix-html] {key} -> {patch}")
        print("Pass `--fix-html --yes` to apply these patches with optimistic locking.")
        return 0

    fixed = 0
    for key, version, patch in candidates:
        resp = session.patch(
            f"{lib_prefix}/items/{key}",
            headers={"If-Unmodified-Since-Version": str(version), "Content-Type": "application/json"},
            json=patch,
            timeout=20,
        )
        resp.raise_for_status()
        fixed += 1
        print(f"  [FIXED HTML] {key} -> {list(patch.keys())}")
        time.sleep(0.12)
    return fixed


def rollback_target_items(
    session: requests.Session,
    lib_prefix: str,
    target_items: List[dict],
    execute: bool,
    history_path: Optional[str] = None,
    batch_idx: Optional[int] = None,
) -> int:
    """Safely delete target batch items with optimistic locking and record to rejected_cache.json."""
    if not target_items:
        print("Rollback: 0 matching live items found to roll back.")
        return 0

    print(f"Rollback target: {len(target_items)} live items.")
    if not execute:
        for idx, it in enumerate(target_items[:15], 1):
            d = it["data"]
            print(f"  [DRY-RUN ROLLBACK {idx:2d}] {it['key']} | {(d.get('date') or '')[:4]} | {(d.get('title') or '')[:68]}")
        if len(target_items) > 15:
            print(f"  ... ({len(target_items) - 15} more items)")
        print("Preview only. Re-run with `--rollback-batch --yes` to delete from Zotero and update rejected_cache.json.")
        return 0

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rej_records: List[dict] = []
    deleted = 0
    for it in target_items:
        d = it["data"]
        resp = session.delete(
            f"{lib_prefix}/items/{it['key']}",
            headers={"If-Unmodified-Since-Version": str(it["version"])},
            timeout=20,
        )
        resp.raise_for_status()
        deleted += 1
        rej_records.append(
            {
                "title": d.get("title") or "",
                "doi": multi.clean_doi(d.get("DOI")),
                "reason": "audit_rollback",
                "timestamp": now_str,
            }
        )
        print(f"  [ROLLED BACK] {it['key']} | {(d.get('title') or '')[:68]}")
        time.sleep(0.12)

    core.save_rejected_cache(rej_records)
    print(f"Recorded {len(rej_records)} rolled-back items into {core.REJECTED_CACHE_FILE}.")

    if history_path and batch_idx is not None and os.path.exists(history_path):
        try:
            with open(history_path, "r", encoding="utf-8") as f:
                history = json.load(f)
            if isinstance(history, list) and -len(history) <= batch_idx < len(history):
                history[batch_idx]["rolled_back_at"] = now_str
                history[batch_idx]["rolled_back_count"] = deleted
                core.atomic_json_write(history_path, history)
        except Exception as e:
            print(f"Warning: failed to annotate {history_path}: {e}")

    return deleted


# ==========================================
# Reporting
# ==========================================
def render_markdown_report(summary: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# Zotero Library Audit Report",
        "",
        f"- **Generated (UTC)**: `{summary['generated_at']}`",
        f"- **Target**: `{summary['target_mode']}:{summary['target_id']}` (Collections: `{summary['total_collections']}`, Library Version: `v{summary['library_version']}`)",
        f"- **Scope**: `{summary['scope']}` (`{summary['target_count']}` audited items / `{summary['total_items']}` total top-level items)",
        f"- **Hard Defects**: **`{summary['hard_defect_total']}`** (`{summary['hard_item_count']}` items + `{len(summary['dup_hard'])}` exact duplicates)",
        f"- **Review Warnings**: **`{summary['warning_total']}`** (`{summary['warning_item_count']}` items + `{len(summary['dup_warn'])}` fuzzy/mirror duplicate pairs)",
        "",
    ]

    if summary["dup_hard"]:
        lines.extend(["## 1. Exact Duplicates (Hard Defects)", ""])
        for d in summary["dup_hard"]:
            lines.append(f"- **[{d['kind']}]** `{d['key_a']}` vs `{d['key_b']}` — {d['detail']}")
            lines.append(f"  - A: {d['title_a']}")
            lines.append(f"  - B: {d['title_b']}")
        lines.append("")

    if summary["hard_items"]:
        lines.extend(["## 2. Item Hard Defects", ""])
        for rec in summary["hard_items"]:
            lines.append(f"- **`{rec['key']}`** ({rec['item_type']}, `{rec['year'] or 'n.d.'}`) — `{', '.join(rec['flags'])}`")
            lines.append(f"  - Title: {rec['title']}")
        lines.append("")

    if summary["dup_warn"]:
        lines.extend(["## 3. Fuzzy / Cross-Language / Prefix Duplicate Candidates (Review)", ""])
        for d in summary["dup_warn"]:
            lines.append(f"- **[{d['kind']}]** `{d['key_a']}` vs `{d['key_b']}` — {d['detail']}")
            lines.append(f"  - A: {d['title_a']}")
            lines.append(f"  - B: {d['title_b']}")
        lines.append("")

    if summary["warning_items"]:
        lines.extend(["## 4. Metadata & Taxonomy Warnings (Review Queue)", ""])
        for rec in summary["warning_items"]:
            lines.append(f"- **`{rec['key']}`** ({rec['item_type']}, `{rec['year'] or 'n.d.'}`) — `{', '.join(rec['flags'])}`")
            lines.append(f"  - Title: {rec['title']}")
        lines.append("")

    if not summary["dup_hard"] and not summary["hard_items"] and not summary["dup_warn"] and not summary["warning_items"]:
        lines.append("All checked items passed with 0 hard defects and 0 warnings.")

    return "\n".join(lines).rstrip() + "\n"


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Post-ingestion Zotero library auditor and optimistic-locking batch rollback CLI."
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--full", action="store_true", help="Audit all top-level items in the target library (default if no batch flags).")
    scope.add_argument("--latest-batch", action="store_true", help="Audit only keys from the latest batch in batch_history.json (cross-checked against full pool).")
    scope.add_argument("--batch-index", type=int, default=None, help="Audit a specific batch index from batch_history.json (e.g., -1, 0).")
    scope.add_argument("--keys", default="", help="Comma-separated list of Zotero item keys to audit.")

    parser.add_argument("--group-id", default="", help="Public Zotero Group ID for zero-key read-only audit (e.g., 6777746).")
    parser.add_argument("--root-collection", default="", help="Optional root collection key override.")
    parser.add_argument("--history-file", default=core.HISTORY_FILE, help="Path to batch_history.json (default: batch_history.json).")
    parser.add_argument("--similarity-threshold", type=float, default=0.78, help="Fuzzy title similarity threshold (default: 0.78).")
    parser.add_argument("--export-report", default="", help="Write full audit report to .md or .json path.")
    parser.add_argument("--fix-html", action="store_true", help="Strip inline HTML tags (preview unless --yes is set).")
    parser.add_argument("--rollback-batch", action="store_true", help="Delete target batch items and add to rejected_cache.json (preview unless --yes is set).")
    parser.add_argument("--yes", action="store_true", help="Confirm destructive/write actions (--fix-html or --rollback-batch).")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    target = resolve_target_library(args)

    if (args.fix_html or args.rollback_batch) and not target["can_write"]:
        raise SystemExit("Write operations (--fix-html / --rollback-batch) require ZOTERO_API_KEY; omit --group-id or configure .env.")

    target_keys: Optional[Set[str]] = None
    history_batch_idx: Optional[int] = None
    scope_label = "full"

    if args.latest_batch or args.batch_index is not None:
        history = load_history_file(args.history_file)
        history_batch_idx = -1 if args.latest_batch else args.batch_index
        try:
            entry = history[history_batch_idx]
        except IndexError:
            raise SystemExit(f"Batch index {history_batch_idx} out of range for {args.history_file} (len={len(history)}).")
        target_keys = {str(k).strip() for k in (entry.get("keys") or []) if str(k).strip()}
        scope_label = f"batch[{history_batch_idx}] ({entry.get('timestamp', '?')})"
    elif args.keys.strip():
        target_keys = {k.strip() for k in args.keys.split(",") if k.strip()}
        scope_label = f"explicit_keys({len(target_keys)})"

    if args.rollback_batch and target_keys is None:
        raise SystemExit("--rollback-batch requires `--latest-batch`, `--batch-index`, or `--keys` to prevent accidental full-library deletion.")

    session = build_session(target["api_key"])
    print(f"Fetching collections from {target['prefix']}/collections ...")
    collections, col_ver = zotero_get_paginated(session, f"{target['prefix']}/collections")
    live_tax = build_live_taxonomy(collections, explicit_root_key=target["root_key"])

    items_endpoint = (
        f"{target['prefix']}/collections/{live_tax['root_key']}/items/top"
        if (target["mode"] == "user" and live_tax["root_key"])
        else f"{target['prefix']}/items/top"
    )
    print(f"Fetching top-level items from {items_endpoint} ...")
    raw_items, item_ver = zotero_get_paginated(session, items_endpoint)
    all_items = [it for it in raw_items if it["data"].get("itemType") not in ("attachment", "note")]
    lib_ver = item_ver or col_ver

    audited_items = [it for it in all_items if (target_keys is None or it["key"] in target_keys)]

    dim_to_prefix, pair_to_tag, generic_other_names = build_expected_tag_rules()
    dup_res = detect_duplicates(all_items, target_keys=target_keys, similarity_threshold=args.similarity_threshold)

    hard_items: List[Dict[str, Any]] = []
    warning_items: List[Dict[str, Any]] = []
    for it in audited_items:
        d = it["data"]
        h_meta, w_meta = audit_item_metadata(d)
        h_tax, w_tax = audit_item_taxonomy(d, live_tax, dim_to_prefix, pair_to_tag, generic_other_names)
        h_all = h_meta + h_tax
        w_all = w_meta + w_tax
        base_rec = {
            "key": it["key"],
            "item_type": d.get("itemType") or "",
            "year": _extract_year(d.get("date")),
            "title": (d.get("title") or "").strip(),
        }
        if h_all:
            hard_items.append({**base_rec, "flags": h_all})
        if w_all:
            warning_items.append({**base_rec, "flags": w_all})

    summary: Dict[str, Any] = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target_mode": target["mode"],
        "target_id": target["id"],
        "library_version": lib_ver,
        "total_collections": len(collections),
        "total_items": len(all_items),
        "scope": scope_label,
        "target_count": len(audited_items),
        "dup_hard": dup_res["hard"],
        "dup_warn": dup_res["warning"],
        "hard_items": hard_items,
        "warning_items": warning_items,
        "hard_item_count": len(hard_items),
        "warning_item_count": len(warning_items),
        "hard_defect_total": sum(len(x["flags"]) for x in hard_items) + len(dup_res["hard"]),
        "warning_total": sum(len(x["flags"]) for x in warning_items) + len(dup_res["warning"]),
    }

    print(
        f"\nAudit Summary ({scope_label} | {len(audited_items)}/{len(all_items)} items | v{lib_ver}):\n"
        f"  Hard defects : {summary['hard_defect_total']} "
        f"({summary['hard_item_count']} items, {len(dup_res['hard'])} exact duplicates)\n"
        f"  Warnings     : {summary['warning_total']} "
        f"({summary['warning_item_count']} items, {len(dup_res['warning'])} fuzzy/mirror pairs)"
    )

    if dup_res["hard"]:
        print("\n[Exact Duplicates]")
        for d in dup_res["hard"][:20]:
            print(f"  {d['kind']}: {d['key_a']} vs {d['key_b']} | {d['detail']}")
    if hard_items:
        print("\n[Item Hard Defects]")
        for rec in hard_items[:20]:
            print(f"  {rec['key']} ({rec['year'] or 'n.d.'}): {rec['flags']} | {rec['title'][:64]}")
    if dup_res["warning"]:
        print("\n[Fuzzy / Cross-Language Mirror Candidates]")
        for d in dup_res["warning"][:15]:
            print(f"  {d['kind']}: {d['key_a']} vs {d['key_b']} | {d['detail']}")
    if warning_items:
        print("\n[Review Warnings Sample]")
        for rec in warning_items[:15]:
            print(f"  {rec['key']} ({rec['year'] or 'n.d.'}): {rec['flags']} | {rec['title'][:64]}")

    if args.export_report:
        out_path = Path(args.export_report)
        if out_path.suffix.lower() == ".json":
            atomic_write_text(out_path, json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        else:
            atomic_write_text(out_path, render_markdown_report(summary))
        print(f"\nExported audit report -> {out_path}")

    if args.fix_html:
        apply_html_fixes(session, target["prefix"], audited_items, execute=args.yes)

    if args.rollback_batch:
        rollback_target_items(
            session,
            target["prefix"],
            audited_items,
            execute=args.yes,
            history_path=args.history_file,
            batch_idx=history_batch_idx,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

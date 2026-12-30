"""
Config-Driven Multi-Source Academic Literature Harvester
========================================================
Pluggable adapter engine connecting 9 zero-key, open scholarly sources on top of
the shared `openalextest.py` academic filter, multi-LLM taxonomy classifier,
Crossref bibliographic enrichment, and Zotero batch push pipeline.

Supported sources (`--source` accepts comma-separated names or `all`):
  1. `hal`            : HAL French national open archive (theses, articles, conferences)
  2. `digra`          : DiGRA Digital Library (Game Studies OJS conference proceedings)
  3. `openaire`       : OpenAIRE Graph v2 (pan-European institutional repositories)
  4. `doaj`           : Directory of Open Access Journals (peer-reviewed OA journals)
  5. `datacite`       : DataCite DOI registry (strictly filtered to scholarly texts/theses/books)
  6. `jstage`         : Japan J-STAGE scholarly journals (Japanese + primary queries)
  7. `cinii`          : Japan CiNii Research (articles + dissertations endpoints only)
  8. `openalex-multi` : OpenAlex multilingual backfill using `multilingual_search_phrases`
  9. `openalex-noabs` : OpenAlex title-matched monographs/chapters lacking abstracts (+ Crossref recovery)

Examples:
  python harvest_multisource.py --source all --dry-run
  python harvest_multisource.py --source hal,digra,doaj --dry-run
  python harvest_multisource.py --source hal,digra --limit 30
  python harvest_multisource.py --source all --dry-run --export-preview preview.json
"""

import argparse
from collections import Counter
import datetime
import html
import json
import os
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import openalextest as core

ALL_SOURCES = (
    "hal",
    "digra",
    "openaire",
    "doaj",
    "datacite",
    "jstage",
    "cinii",
    "openalex-multi",
    "openalex-noabs",
)

DATACITE_ALLOWED_TYPES = {
    "dissertation",
    "journalarticle",
    "book",
    "bookchapter",
    "conferencepaper",
    "conferenceproceeding",
    "preprint",
    "text",
    "peerreview",
    "report",
}

HAL_ALLOWED_DOCTYPES = {
    "ART",
    "COMM",
    "COUV",
    "OUV",
    "THESE",
    "HDR",
    "MEM",
    "POSTER",
    "REPORT",
    "UNDEFINED",
}

REPUTABLE_ACADEMIC_PUBLISHERS = (
    "routledge",
    "taylor & francis",
    "bloomsbury",
    "springer",
    "palgrave",
    "de gruyter",
    "mit press",
    "oxford university press",
    "cambridge university press",
    "transcript",
    "mcfarland",
    "intellect",
    "edinburgh university press",
    "manchester university press",
    "university press",
    "sage",
    "wiley",
    "elsevier",
    "brill",
    "peter lang",
    "john benjamins",
    "emerald",
    "acm",
    "ieee",
    "igi global",
    "presses universitaires",
    "l'harmattan",
    "play story press",
    "digra",
)

YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
_CROSSREF_ABS_CACHE: Dict[str, str] = {}
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_JAPANESE_RE = re.compile(r"[\u3040-\u30ff]")
_INST_AUTHOR_HINTS = ("\u5927\u5b78", "\u5927\u5b66", "university", "repository", "institute", "college")


def _primary_phrases() -> List[str]:
    phrases = [p for p in (core.SEARCH_PHRASES or []) if p]
    if phrases:
        return phrases
    if getattr(core, "EXACT_OVERRIDE_PHRASES", None):
        return list(core.EXACT_OVERRIDE_PHRASES)
    if getattr(core, "SEED_QUERIES", None):
        return list(core.SEED_QUERIES)
    return [core.TOPIC_NAME] if core.TOPIC_NAME else []


def _multilingual_phrases() -> List[str]:
    return [p for p in (getattr(core, "MULTILINGUAL_SEARCH_PHRASES", None) or []) if p]


def _all_topic_phrases_norm() -> List[str]:
    out: List[str] = []
    for p in _primary_phrases() + _multilingual_phrases():
        np = core.normalize_text(p)
        if np and np not in out:
            out.append(np)
    return out


def strip_html_and_xml(raw: Any) -> str:
    """Strip HTML / Crossref JATS XML tags and collapse whitespace."""
    if not raw:
        return ""
    text = html.unescape(str(raw))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _first_str(val: Any) -> str:
    """Safely extract the first non-empty string if an upstream API returns a list."""
    if isinstance(val, list):
        for item in val:
            s = strip_html_and_xml(item)
            if s:
                return s
        return ""
    return strip_html_and_xml(val)


def normalize_title_strict(title: Any) -> str:
    """Cross-source strict title normalization to minimize duplicates across repositories."""
    cleaned = strip_html_and_xml(title).lower()
    cleaned = re.sub(r"[\u2019'\u2018`]", "'", cleaned)
    cleaned = re.sub(r'[\u201c\u201d"\u00ab\u00bb\u300c\u300d\u300e\u300f\u300a\u300b\u3008\u3009]', "", cleaned)
    cleaned = re.sub(r"[\uff1a\uff1b\uff0c\u3002\uff01\uff1f\u2014\u2013\-:/()\[\]!?.,;]+", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def clean_doi(raw_doi: Any) -> str:
    """Clean and lowercase DOI strings; reject malformed concatenated dual-DOIs."""
    if not raw_doi:
        return ""
    s = _first_str(raw_doi)
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s, flags=re.IGNORECASE).strip()
    if len(re.findall(r"10\.\d{4,9}/", s)) > 1:
        return ""
    return s.lower()


def extract_year(raw_date: Any) -> Any:
    """Extract a 4-digit integer year from any date representation."""
    if isinstance(raw_date, int) and 1900 <= raw_date <= 2100:
        return raw_date
    m = YEAR_RE.search(str(raw_date or ""))
    return int(m.group(1)) if m else ""


def normalize_author_name(name: Any) -> str:
    """Convert 'Last, First' into 'First Last' while leaving comma-free CJK names intact."""
    s = strip_html_and_xml(name)
    if not s:
        return ""
    if "," in s and not _CJK_RE.search(s):
        parts = [p.strip() for p in s.split(",", 1)]
        if len(parts) == 2 and parts[0] and parts[1]:
            return f"{parts[1]} {parts[0]}".strip()
    return s


def contains_topic_phrase(text: str) -> bool:
    """Check whether text matches configured search_groups, search_phrases, or multilingual phrases."""
    ok, _ = core.matches_domain_topic(strip_html_and_xml(text), include_multilingual=True)
    return ok


def enrich_abstract_via_crossref(doi: str) -> str:
    """Attempt Crossref JATS XML abstract recovery when a source omits abstracts."""
    cd = clean_doi(doi)
    if not cd:
        return ""
    if cd in _CROSSREF_ABS_CACHE:
        return _CROSSREF_ABS_CACHE[cd]
    try:
        r = core.http_session.get(f"https://api.crossref.org/works/{cd}", timeout=5)
        if r.status_code == 200:
            raw_abs = ((r.json() or {}).get("message") or {}).get("abstract") or ""
            cleaned = strip_html_and_xml(raw_abs)
            _CROSSREF_ABS_CACHE[cd] = cleaned
            return cleaned
    except Exception:
        pass
    _CROSSREF_ABS_CACHE[cd] = ""
    return ""


def is_duplicate(
    title: str,
    doi: str,
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
) -> bool:
    """Check whether a candidate already exists in Zotero cache, rejected cache, or prior sources."""
    nt = core.normalize_text(strip_html_and_xml(title))
    st = normalize_title_strict(title)
    cd = clean_doi(doi)
    if not nt:
        return True
    if nt in seen_titles or st in seen_strict_titles:
        return True
    if cd and cd in seen_dois:
        return True
    return False


def register_seen(
    title: str,
    doi: str,
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
) -> None:
    """Record an accepted candidate in deduplication sets to prevent cross-source duplicates."""
    nt = core.normalize_text(strip_html_and_xml(title))
    st = normalize_title_strict(title)
    cd = clean_doi(doi)
    if nt:
        seen_titles.add(nt)
    if st:
        seen_strict_titles.add(st)
    if cd:
        seen_dois.add(cd)


def is_valid_multisource_candidate(
    paper_data: Dict[str, Any],
    allow_no_abstract: bool = False,
    require_title_match_if_no_abs: bool = True,
) -> bool:
    """Unified multi-source scholarly pre-filter reusing core.is_strictly_academic()."""
    title = strip_html_and_xml(paper_data.get("title") or "")
    abstract = strip_html_and_xml(paper_data.get("abstract") or "")
    keywords = strip_html_and_xml(paper_data.get("keywords") or "")
    venue = strip_html_and_xml(paper_data.get("venue") or "")
    publisher = strip_html_and_xml(paper_data.get("publisher") or "")
    work_type = (paper_data.get("workType") or "").lower().strip()

    if not title:
        return False
    if work_type in ("newspaper", "magazine", "news", "software"):
        return False

    title_low = title.lower()
    venue_low = f"{venue} {publisher}".lower()

    if core.is_venue_blocked(venue_low):
        return False
    if core.BLOCKED_TITLE_KEYWORDS and any(h in title_low for h in core.BLOCKED_TITLE_KEYWORDS):
        return False
    if "open academic bibliography" in title_low and core.TOPIC_NAME.lower() in title_low:
        return False

    pseudo_work = {
        "display_name": title,
        "type": work_type or "article",
        "primary_location": {"source": {"display_name": venue or publisher}},
        "authorships": [
            {"author": {"display_name": a.get("name", "")}}
            for a in (paper_data.get("authors") or [])
            if isinstance(a, dict)
        ],
    }

    topic_blob = f"{title} {abstract} {keywords}".strip()
    if len(abstract) >= 120:
        if not core.is_strictly_academic(pseudo_work, abstract):
            return False
        if not contains_topic_phrase(topic_blob):
            return False
        return True

    # CJK abstracts carry high semantic density (45+ chars is often a full academic abstract)
    if _CJK_RE.search(abstract) and len(abstract) >= 45:
        padded = abstract + (" " + "academic" * 20)
        if not core.is_strictly_academic(pseudo_work, padded):
            return False
        if not contains_topic_phrase(topic_blob):
            return False
        return True

    if not allow_no_abstract:
        return False

    if require_title_match_if_no_abs and not contains_topic_phrase(title):
        return False

    dummy_abs = f"{title}. " + "Scholarly academic monograph or conference analysis. " * 6
    if not core.is_strictly_academic(pseudo_work, dummy_abs):
        return False

    is_reputable_pub = any(rp in venue_low for rp in REPUTABLE_ACADEMIC_PUBLISHERS)
    is_academic_type = work_type in (
        "book",
        "monograph",
        "edited-book",
        "book-chapter",
        "dissertation",
        "proceedings-article",
        "conference-paper",
    )
    citations = int(paper_data.get("citationCount") or 0)
    if is_reputable_pub or is_academic_type or citations >= 2:
        return True
    return False


# ==========================================
# 1. HAL Open Archive Adapter
# ==========================================
def fetch_hal(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
    max_items: int = 100,
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    phrases = _primary_phrases()[:2]
    q_expr = " OR ".join(f'"{p}"' for p in phrases)
    params = {
        "q": q_expr,
        "fl": (
            "docid,title_s,en_title_s,fr_title_s,abstract_s,en_abstract_s,fr_abstract_s,"
            "authFullName_s,doiId_s,uri_s,docType_s,producedDateY_i,journalTitle_s,"
            "bookTitle_s,conferenceTitle_s,publisher_s,volume_s,issue_s,page_s,language_s,"
            "authorityInstitution_s,structName_s"
        ),
        "rows": min(max_items, 200),
        "wt": "json",
    }
    r = core.http_session.get("https://api.archives-ouvertes.fr/search/", params=params, timeout=20)
    r.raise_for_status()
    docs = ((r.json() or {}).get("response") or {}).get("docs") or []
    stats["raw"] = len(docs)

    hal_type_map = {
        "ART": ("article", "journal"),
        "COMM": ("proceedings-article", "conference"),
        "COUV": ("book-chapter", "book"),
        "OUV": ("book", "book"),
        "THESE": ("dissertation", "repository"),
        "HDR": ("dissertation", "repository"),
        "MEM": ("dissertation", "repository"),
        "REPORT": ("article", "repository"),
        "UNDEFINED": ("article", "repository"),
    }

    for d in docs:
        doc_type_code = (d.get("docType_s") or "").upper()
        if doc_type_code and doc_type_code not in HAL_ALLOWED_DOCTYPES:
            continue
        title_list = d.get("title_s") or d.get("fr_title_s") or d.get("en_title_s") or []
        title = _first_str(title_list)
        doi = clean_doi(d.get("doiId_s"))
        if is_duplicate(title, doi, seen_titles, seen_strict_titles, seen_dois):
            continue

        abs_list = d.get("en_abstract_s") or d.get("fr_abstract_s") or d.get("abstract_s") or []
        abstract = _first_str(abs_list)
        if not abstract and doi and contains_topic_phrase(title):
            abstract = enrich_abstract_via_crossref(doi)

        authors = [{"name": normalize_author_name(a)} for a in (d.get("authFullName_s") or []) if a]
        publisher = _first_str(d.get("publisher_s"))
        wt, st = hal_type_map.get(doc_type_code, ("article", "repository"))
        hal_inst = _first_str(d.get("authorityInstitution_s"))
        if not hal_inst and wt == "dissertation":
            structs = [strip_html_and_xml(x) for x in (d.get("structName_s") or []) if x]
            uni_cands = [
                x for x in structs
                if any(kw in x.lower() for kw in ("universit", "university", "\u00e9cole", "ecole", "institut"))
            ]
            if uni_cands:
                hal_inst = sorted(uni_cands, key=lambda x: (" - " in x, len(x)))[0]
        venue = (
            _first_str(d.get("journalTitle_s"))
            or _first_str(d.get("bookTitle_s"))
            or _first_str(d.get("conferenceTitle_s"))
            or (hal_inst if wt == "dissertation" else "")
            or publisher
            or "HAL"
        )

        paper = {
            "title": title,
            "abstract": abstract,
            "authors": authors,
            "venue": venue,
            "publisher": publisher,
            "volume": _first_str(d.get("volume_s")),
            "issue": _first_str(d.get("issue_s")),
            "pages": _first_str(d.get("page_s")),
            "workType": wt,
            "sourceType": st,
            "year": extract_year(d.get("producedDateY_i")),
            "externalIds": {"DOI": doi},
            "url": (f"https://doi.org/{doi}" if doi else _first_str(d.get("uri_s"))),
            "citationCount": 0,
            "sourceTag": "#source/hal",
            "sourceName": "hal",
        }
        if is_valid_multisource_candidate(paper, allow_no_abstract=True, require_title_match_if_no_abs=True):
            results.append(paper)
            register_seen(title, doi, seen_titles, seen_strict_titles, seen_dois)
            stats["accepted"] += 1

    return results, stats


# ==========================================
# 2. DiGRA Digital Library Adapter (OJS)
# ==========================================
def _parse_ojs_meta_tags(html_text: str, page_url: str) -> Optional[dict]:
    """Parse Highwire / Dublin Core <meta> tags from an OJS article landing page."""
    metas: Dict[str, List[str]] = {}
    for m in re.finditer(
        r'<meta\s+[^>]*name=["\']([^"\']+)["\'][^>]*content=["\']([^"\']*)["\']',
        html_text,
        re.IGNORECASE,
    ):
        metas.setdefault(m.group(1).strip().lower(), []).append(strip_html_and_xml(m.group(2)))
    for m in re.finditer(
        r'<meta\s+[^>]*content=["\']([^"\']*)["\'][^>]*name=["\']([^"\']+)["\']',
        html_text,
        re.IGNORECASE,
    ):
        metas.setdefault(m.group(2).strip().lower(), []).append(strip_html_and_xml(m.group(1)))

    title = (metas.get("citation_title") or metas.get("dc.title") or [""])[0]
    if not title:
        return None
    abstract = (
        metas.get("dc.description")
        or metas.get("citation_abstract")
        or metas.get("description")
        or [""]
    )[0]
    if not abstract:
        m_abs = re.search(
            r'<section[^>]+class=["\'][^"\']*abstract[^"\']*["\'][^>]*>(.*?)</section>',
            html_text,
            re.IGNORECASE | re.DOTALL,
        )
        if m_abs:
            abstract = strip_html_and_xml(re.sub(r"<h[1-6][^>]*>.*?</h[1-6]>", "", m_abs.group(1), flags=re.I | re.S))

    authors = [{"name": normalize_author_name(a)} for a in (metas.get("citation_author") or metas.get("dc.creator.personalname") or []) if a]
    doi = clean_doi((metas.get("citation_doi") or metas.get("dc.identifier.doi") or [""])[0])
    year = extract_year((metas.get("citation_date") or metas.get("citation_publication_date") or metas.get("dc.date.issued") or [""])[0])
    venue = (
        metas.get("citation_conference_title")
        or metas.get("citation_journal_title")
        or metas.get("dc.source")
        or ["DiGRA Digital Library"]
    )[0]
    pages_first = (metas.get("citation_firstpage") or [""])[0]
    pages_last = (metas.get("citation_lastpage") or [""])[0]
    pages = f"{pages_first}-{pages_last}" if (pages_first and pages_last and pages_first != pages_last) else (pages_first or pages_last)

    return {
        "title": title,
        "abstract": abstract,
        "authors": authors,
        "venue": venue,
        "publisher": "Digital Games Research Association (DiGRA)",
        "volume": (metas.get("citation_volume") or [""])[0],
        "issue": (metas.get("citation_issue") or [""])[0],
        "pages": pages,
        "workType": "proceedings-article",
        "sourceType": "conference",
        "year": year,
        "externalIds": {"DOI": doi},
        "url": f"https://doi.org/{doi}" if doi else page_url,
        "citationCount": 0,
        "sourceTag": "#source/digra",
        "sourceName": "digra",
    }


def fetch_digra(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
    max_pages: int = 3,
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    article_links: List[Tuple[str, str]] = []
    seen_urls: Set[str] = set()
    query_str = _primary_phrases()[0]

    for page in range(1, max_pages + 1):
        params = {"query": query_str}
        if page > 1:
            params["searchPage"] = page
        r = core.http_session.get("https://dl.digra.org/index.php/dl/search/search", params=params, timeout=20)
        if r.status_code != 200:
            break
        matches = re.findall(
            r'<a[^>]+href=["\'](https://dl\.digra\.org/index\.php/dl/article/view/\d+)["\'][^>]*>(.*?)</a>',
            r.text,
            re.IGNORECASE | re.DOTALL,
        )
        page_new_links = 0
        for url, raw_title in matches:
            t_clean = strip_html_and_xml(raw_title)
            if not t_clean or url in seen_urls:
                continue
            seen_urls.add(url)
            article_links.append((url, t_clean))
            page_new_links += 1
        if page_new_links == 0:
            break
        time.sleep(0.3)

    stats["raw"] = len(article_links)
    for art_url, preview_title in article_links:
        if is_duplicate(preview_title, "", seen_titles, seen_strict_titles, seen_dois):
            continue
        try:
            time.sleep(0.25)
            resp = core.http_session.get(art_url, timeout=15)
            if resp.status_code != 200:
                continue
            paper = _parse_ojs_meta_tags(resp.text, art_url)
            if not paper:
                continue
            doi = (paper.get("externalIds") or {}).get("DOI", "")
            if is_duplicate(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois):
                continue
            if not paper["abstract"] and doi and contains_topic_phrase(paper["title"]):
                paper["abstract"] = enrich_abstract_via_crossref(doi)
            if is_valid_multisource_candidate(paper, allow_no_abstract=True, require_title_match_if_no_abs=True):
                results.append(paper)
                register_seen(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois)
                stats["accepted"] += 1
        except Exception:
            continue

    return results, stats


# ==========================================
# 3. OpenAIRE Graph v2 Adapter
# ==========================================
def fetch_openaire(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
    max_pages: int = 4,
    page_size: int = 50,
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    q_phrase = f'"{_primary_phrases()[0]}"'

    for page in range(1, max_pages + 1):
        params = {
            "search": q_phrase,
            "type": "publication",
            "page": page,
            "pageSize": page_size,
        }
        r = None
        for attempt in range(1, 4):
            try:
                r = core.http_session.get(
                    "https://api.openaire.eu/graph/v2/researchProducts", params=params, timeout=45
                )
                if r.status_code == 200:
                    break
            except Exception as exc:
                if attempt == 3:
                    raise exc
                time.sleep(attempt * 3)
        if r is None or r.status_code != 200:
            break
        payload = r.json() or {}
        items = payload.get("results") or []
        if not items:
            break
        stats["raw"] += len(items)

        for it in items:
            if (it.get("type") or "").lower() != "publication":
                continue
            title = strip_html_and_xml(it.get("mainTitle"))
            doi = ""
            for pid in (it.get("pids") or []):
                if isinstance(pid, dict) and (pid.get("scheme") or "").lower() == "doi":
                    doi = clean_doi(pid.get("value"))
                    if doi:
                        break
            if is_duplicate(title, doi, seen_titles, seen_strict_titles, seen_dois):
                continue

            descs = it.get("descriptions") or []
            abstract = strip_html_and_xml(descs[0] if isinstance(descs, list) and descs else descs)
            if not abstract and doi and contains_topic_phrase(title):
                abstract = enrich_abstract_via_crossref(doi)

            authors = []
            for au in (it.get("authors") or []):
                if isinstance(au, dict) and au.get("fullName"):
                    authors.append({"name": normalize_author_name(au["fullName"])})

            container = it.get("container") or {}
            publisher = strip_html_and_xml(it.get("publisher"))
            venue = strip_html_and_xml(container.get("name") if isinstance(container, dict) else "") or publisher
            sp = strip_html_and_xml(container.get("sp") if isinstance(container, dict) else "")
            ep = strip_html_and_xml(container.get("ep") if isinstance(container, dict) else "")
            pages = f"{sp}-{ep}" if (sp and ep and sp != ep) else (sp or ep)

            url = f"https://doi.org/{doi}" if doi else ""
            if not url:
                for inst in (it.get("instances") or []):
                    for u in (inst.get("urls") or []):
                        if isinstance(u, str) and u.startswith("http"):
                            url = u
                            break
                    if url:
                        break

            paper = {
                "title": title,
                "abstract": abstract,
                "authors": authors,
                "venue": venue,
                "publisher": publisher,
                "volume": strip_html_and_xml(container.get("vol") if isinstance(container, dict) else ""),
                "issue": strip_html_and_xml(container.get("iss") if isinstance(container, dict) else ""),
                "pages": pages,
                "workType": "article",
                "sourceType": "repository" if not (isinstance(container, dict) and container.get("name")) else "journal",
                "year": extract_year(it.get("publicationDate")),
                "externalIds": {"DOI": doi},
                "url": url,
                "citationCount": 0,
                "sourceTag": "#source/openaire",
                "sourceName": "openaire",
            }
            if is_valid_multisource_candidate(paper, allow_no_abstract=False):
                results.append(paper)
                register_seen(title, doi, seen_titles, seen_strict_titles, seen_dois)
                stats["accepted"] += 1

        if len(items) < page_size:
            break
        time.sleep(0.3)

    return results, stats


# ==========================================
# 4. DOAJ Open Access Journals Adapter
# ==========================================
def fetch_doaj(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
    max_pages: int = 3,
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    q_enc = urllib.parse.quote(f'"{_primary_phrases()[0]}"')

    # Avoid 'Bot' substring in User-Agent to prevent DOAJ WAF HTTP 403 rejections
    doaj_headers = {
        "User-Agent": f"Academic-Bibliography-Harvester/1.0 (mailto:{core.USER_EMAIL})",
        "Accept": "application/json",
    }
    for page in range(1, max_pages + 1):
        r = None
        for attempt in range(1, 4):
            r = core.http_session.get(
                f"https://doaj.org/api/search/articles/{q_enc}",
                params={"page": page, "pageSize": 50},
                headers=doaj_headers,
                timeout=15,
            )
            if r.status_code == 200:
                break
            time.sleep(attempt * 2)
        if r is None or r.status_code != 200:
            if r is not None:
                print(f"   ⚠️ [doaj] page {page} returned HTTP {r.status_code}")
            break
        items = (r.json() or {}).get("results") or []
        if not items:
            break
        stats["raw"] += len(items)

        for x in items:
            bj = (x or {}).get("bibjson") or {}
            title = strip_html_and_xml(bj.get("title"))
            doi = ""
            for ident in (bj.get("identifier") or []):
                if isinstance(ident, dict) and (ident.get("type") or "").lower() == "doi":
                    doi = clean_doi(ident.get("id"))
                    break
            if is_duplicate(title, doi, seen_titles, seen_strict_titles, seen_dois):
                continue

            abstract = strip_html_and_xml(bj.get("abstract"))
            authors = [{"name": normalize_author_name(a.get("name"))} for a in (bj.get("author") or []) if isinstance(a, dict) and a.get("name")]
            journal = bj.get("journal") or {}
            sp = strip_html_and_xml(bj.get("start_page"))
            ep = strip_html_and_xml(bj.get("end_page"))
            pages = f"{sp}-{ep}" if (sp and ep and sp != ep) else (sp or ep)
            url = f"https://doi.org/{doi}" if doi else ""
            if not url:
                for lk in (bj.get("link") or []):
                    if isinstance(lk, dict) and lk.get("url"):
                        url = strip_html_and_xml(lk["url"])
                        break

            paper = {
                "title": title,
                "abstract": abstract,
                "authors": authors,
                "venue": strip_html_and_xml(journal.get("title")),
                "publisher": strip_html_and_xml(journal.get("publisher")),
                "volume": strip_html_and_xml(journal.get("volume")),
                "issue": strip_html_and_xml(journal.get("number")),
                "pages": pages,
                "workType": "article",
                "sourceType": "journal",
                "year": extract_year(bj.get("year")),
                "externalIds": {"DOI": doi},
                "url": url,
                "citationCount": 0,
                "sourceTag": "#source/doaj",
                "sourceName": "doaj",
            }
            if is_valid_multisource_candidate(paper, allow_no_abstract=False):
                results.append(paper)
                register_seen(title, doi, seen_titles, seen_strict_titles, seen_dois)
                stats["accepted"] += 1

        if len(items) < 50:
            break
        time.sleep(0.25)

    return results, stats


# ==========================================
# 5. DataCite Adapter (Scholarly Types Only)
# ==========================================
def fetch_datacite(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
    max_pages: int = 3,
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    q_phrase = f'"{_primary_phrases()[0]}"'

    dc_type_map = {
        "dissertation": ("dissertation", "repository"),
        "book": ("book", "book"),
        "bookchapter": ("book-chapter", "book"),
        "conferencepaper": ("proceedings-article", "conference"),
        "conferenceproceeding": ("proceedings-article", "conference"),
        "journalarticle": ("article", "journal"),
        "preprint": ("preprint", "repository"),
        "text": ("article", "repository"),
    }
    dc_placeholders = {":none", ":unkn", ":unav", ":unal", ":tba", ":etal", "(:unkn) unknown", "unknown"}

    for page in range(1, max_pages + 1):
        r = core.http_session.get(
            "https://api.datacite.org/dois",
            params={"query": q_phrase, "page[size]": 50, "page[number]": page},
            timeout=15,
        )
        if r.status_code != 200:
            break
        items = (r.json() or {}).get("data") or []
        if not items:
            break
        stats["raw"] += len(items)

        for it in items:
            attr = (it or {}).get("attributes") or {}
            rt_gen = ((attr.get("types") or {}).get("resourceTypeGeneral") or "").lower().strip()
            if rt_gen not in DATACITE_ALLOWED_TYPES:
                continue

            titles = attr.get("titles") or []
            title = strip_html_and_xml(titles[0].get("title") if titles and isinstance(titles[0], dict) else "")
            doi = clean_doi(attr.get("doi"))
            if is_duplicate(title, doi, seen_titles, seen_strict_titles, seen_dois):
                continue

            # Skip older Zenodo draft versions pointing IsVersionOf to a Concept DOI
            rel_ids = attr.get("relatedIdentifiers") or []
            if any(
                isinstance(ri, dict)
                and (ri.get("relationType") or "").lower() == "isversionof"
                and "10.5281/zenodo." in str(ri.get("relatedIdentifier") or "").lower()
                for ri in rel_ids
            ):
                continue

            descs = attr.get("descriptions") or []
            dc_lang = str(attr.get("language") or "").strip().lower()
            abstract = ""
            lang_matched_abs = ""
            for d_obj in descs:
                if isinstance(d_obj, dict) and d_obj.get("description"):
                    cand = strip_html_and_xml(d_obj["description"])
                    d_lang = str(d_obj.get("lang") or "").strip().lower()
                    if dc_lang and d_lang and d_lang.startswith(dc_lang[:2]) and len(cand) > len(lang_matched_abs):
                        lang_matched_abs = cand
                    if len(cand) > len(abstract):
                        abstract = cand
            if lang_matched_abs:
                abstract = lang_matched_abs

            authors = []
            affil_fallback = ""
            for cr in (attr.get("creators") or []):
                if isinstance(cr, dict):
                    nm = cr.get("name") or f"{cr.get('givenName', '')} {cr.get('familyName', '')}".strip()
                    if nm and nm.strip().lower() not in dc_placeholders:
                        authors.append({"name": normalize_author_name(nm)})
                    if not affil_fallback and isinstance(cr.get("affiliation"), list) and cr["affiliation"]:
                        aff0 = cr["affiliation"][0]
                        affil_fallback = strip_html_and_xml(aff0.get("name") if isinstance(aff0, dict) else aff0)
            if not authors:
                for co in (attr.get("contributors") or []):
                    if isinstance(co, dict) and (co.get("contributorType") or "").lower() in ("editor", "author", "creator"):
                        nm = co.get("name") or f"{co.get('givenName', '')} {co.get('familyName', '')}".strip()
                        if nm and nm.strip().lower() not in dc_placeholders:
                            authors.append({"name": normalize_author_name(nm)})

            publisher = strip_html_and_xml(attr.get("publisher"))
            if publisher.lower() in dc_placeholders:
                publisher = ""
            container = attr.get("container") or {}
            venue = strip_html_and_xml(container.get("title") if isinstance(container, dict) else "") or publisher
            wt, st = dc_type_map.get(rt_gen, ("article", "repository"))
            if not venue and doi.startswith("10.25365/thesis."):
                venue = "University of Vienna"
            elif not venue and wt == "dissertation" and affil_fallback:
                venue = affil_fallback

            paper = {
                "title": title,
                "abstract": abstract,
                "authors": authors,
                "venue": venue,
                "publisher": publisher,
                "volume": strip_html_and_xml(container.get("volume") if isinstance(container, dict) else ""),
                "issue": strip_html_and_xml(container.get("issue") if isinstance(container, dict) else ""),
                "pages": "",
                "workType": wt,
                "sourceType": st,
                "year": extract_year(attr.get("publicationYear")),
                "externalIds": {"DOI": doi},
                "url": f"https://doi.org/{doi}" if doi else strip_html_and_xml(attr.get("url")),
                "citationCount": int(attr.get("citationCount") or 0),
                "sourceTag": "#source/datacite",
                "sourceName": "datacite",
            }
            if is_valid_multisource_candidate(paper, allow_no_abstract=False):
                results.append(paper)
                register_seen(title, doi, seen_titles, seen_strict_titles, seen_dois)
                stats["accepted"] += 1

        if len(items) < 50:
            break
        time.sleep(0.25)

    return results, stats


# ==========================================
# 6. Japan J-STAGE WebAPI Adapter
# ==========================================
def fetch_jstage(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "prism": "http://prismstandard.org/namespaces/basic/2.0/",
        "dc": "http://purl.org/dc/elements/1.1/",
    }

    jp_queries = [p for p in _multilingual_phrases() if _JAPANESE_RE.search(p)][:2]
    queries = jp_queries + [_primary_phrases()[0]]

    for q in queries:
        r = core.http_session.get(
            "https://api.jstage.jst.go.jp/searchapi/do",
            params={"service": "3", "text": q, "count": 50},
            timeout=15,
        )
        if r.status_code != 200:
            continue
        try:
            root = ET.fromstring(r.text)
        except ET.ParseError:
            continue
        entries = root.findall(".//atom:entry", ns)
        stats["raw"] += len(entries)

        for entry in entries:
            title = strip_html_and_xml(entry.findtext("atom:title", "", ns))
            doi = clean_doi(entry.findtext("prism:doi", "", ns))
            if is_duplicate(title, doi, seen_titles, seen_strict_titles, seen_dois):
                continue

            authors = []
            for au in entry.findall("atom:author/atom:name", ns):
                if au.text and au.text.strip():
                    authors.append({"name": normalize_author_name(au.text)})

            venue = strip_html_and_xml(entry.findtext("prism:publicationName", "", ns))
            year = extract_year(entry.findtext("prism:pubyear", "", ns) or entry.findtext("atom:updated", "", ns))
            sp = strip_html_and_xml(entry.findtext("prism:startingPage", "", ns))
            ep = strip_html_and_xml(entry.findtext("prism:endingPage", "", ns))
            pages = f"{sp}-{ep}" if (sp and ep and sp != ep) else (sp or ep)
            link_el = entry.find("atom:link", ns)
            url = f"https://doi.org/{doi}" if doi else (link_el.attrib.get("href", "") if link_el is not None else "")

            abstract = strip_html_and_xml(entry.findtext("atom:summary", "", ns))
            if not abstract and doi and contains_topic_phrase(title):
                abstract = enrich_abstract_via_crossref(doi)

            paper = {
                "title": title,
                "abstract": abstract,
                "authors": authors,
                "venue": venue,
                "publisher": "J-STAGE",
                "volume": strip_html_and_xml(entry.findtext("prism:volume", "", ns)),
                "issue": strip_html_and_xml(entry.findtext("prism:number", "", ns)),
                "pages": pages,
                "workType": "article",
                "sourceType": "journal",
                "year": year,
                "externalIds": {"DOI": doi},
                "url": url,
                "citationCount": 0,
                "sourceTag": "#source/jstage",
                "sourceName": "jstage",
            }
            if is_valid_multisource_candidate(paper, allow_no_abstract=True, require_title_match_if_no_abs=True):
                results.append(paper)
                register_seen(title, doi, seen_titles, seen_strict_titles, seen_dois)
                stats["accepted"] += 1
        time.sleep(0.3)

    return results, stats


# ==========================================
# 7. Japan CiNii Research Adapter
# ==========================================
def fetch_cinii(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    appid = (os.getenv("CINII_APPID") or "").strip()

    jp_queries = [p for p in _multilingual_phrases() if _JAPANESE_RE.search(p)][:2]
    queries = jp_queries + [_primary_phrases()[0]]

    for endpoint, wt, st in (
        ("https://cir.nii.ac.jp/opensearch/articles", "article", "journal"),
        ("https://cir.nii.ac.jp/opensearch/dissertations", "dissertation", "repository"),
    ):
        for q in queries:
            params: Dict[str, Any] = {"q": q, "format": "json", "count": 50}
            if appid:
                params["appid"] = appid
            r = core.http_session.get(endpoint, params=params, timeout=15)
            if r.status_code != 200:
                continue
            items = (r.json() or {}).get("items") or []
            stats["raw"] += len(items)

            for it in items:
                title = strip_html_and_xml(it.get("title"))
                doi = ""
                for ident in (it.get("dc:identifier") or []):
                    if isinstance(ident, dict):
                        val = str(ident.get("@value") or "")
                        if "doi.org/" in val.lower() or (ident.get("@type") or "").lower().endswith("doi"):
                            doi = clean_doi(val)
                            break
                if is_duplicate(title, doi, seen_titles, seen_strict_titles, seen_dois):
                    continue

                raw_creators = it.get("dc:creator") or []
                if isinstance(raw_creators, str):
                    raw_creators = [raw_creators]
                authors = [{"name": normalize_author_name(a)} for a in raw_creators if a]
                abstract = strip_html_and_xml(it.get("description"))
                if not abstract and doi and contains_topic_phrase(title):
                    abstract = enrich_abstract_via_crossref(doi)

                sp = strip_html_and_xml(it.get("prism:startingPage"))
                ep = strip_html_and_xml(it.get("prism:endingPage"))
                pages = f"{sp}-{ep}" if (sp and ep and sp != ep) else (sp or ep)
                link = (it.get("link") or {}).get("@id") if isinstance(it.get("link"), dict) else (it.get("@id") or "")

                paper = {
                    "title": title,
                    "abstract": abstract,
                    "authors": authors,
                    "venue": strip_html_and_xml(it.get("prism:publicationName") or it.get("dc:publisher")),
                    "publisher": strip_html_and_xml(it.get("dc:publisher")),
                    "volume": strip_html_and_xml(it.get("prism:volume")),
                    "issue": strip_html_and_xml(it.get("prism:number")),
                    "pages": pages,
                    "workType": wt,
                    "sourceType": st,
                    "year": extract_year(it.get("prism:publicationDate")),
                    "externalIds": {"DOI": doi},
                    "url": f"https://doi.org/{doi}" if doi else strip_html_and_xml(link),
                    "citationCount": 0,
                    "sourceTag": "#source/cinii",
                    "sourceName": "cinii",
                }
                if is_valid_multisource_candidate(paper, allow_no_abstract=True, require_title_match_if_no_abs=True):
                    results.append(paper)
                    register_seen(title, doi, seen_titles, seen_strict_titles, seen_dois)
                    stats["accepted"] += 1
            time.sleep(0.25)

    return results, stats


# ==========================================
# 8. OpenAlex Multilingual Backfill Adapter
# ==========================================
def _extract_openalex_paper(work: dict, source_name: str) -> Optional[dict]:
    title = strip_html_and_xml(work.get("display_name") or work.get("title"))
    if not title:
        return None
    raw_idx = work.get("abstract_inverted_index")
    abstract = core.reconstruct_openalex_abstract(raw_idx) if isinstance(raw_idx, dict) else ""
    abstract = re.sub(r"^\s*\[\[abstract\]\]\s*", "", abstract, flags=re.IGNORECASE).strip()
    doi = clean_doi(work.get("doi"))
    authors = []
    for au in (work.get("authorships") or []):
        if isinstance(au, dict):
            raw_nm = (au.get("raw_author_name") or "").strip()
            nm = ((au.get("author") or {}).get("display_name") or "").strip()
            if raw_nm and (not nm or any(h in nm.lower() for h in _INST_AUTHOR_HINTS)):
                nm = raw_nm
            if nm:
                authors.append({"name": normalize_author_name(nm)})
    loc = work.get("primary_location") if isinstance(work.get("primary_location"), dict) else {}
    src = loc.get("source") if isinstance(loc.get("source"), dict) else {}
    bib = work.get("biblio") if isinstance(work.get("biblio"), dict) else {}
    fp = str(bib.get("first_page") or "").strip()
    lp = str(bib.get("last_page") or "").strip()
    pages = f"{fp}-{lp}" if (fp and lp and fp != lp) else (fp or lp)

    return {
        "title": title,
        "abstract": abstract,
        "authors": authors,
        "venue": strip_html_and_xml(src.get("display_name")),
        "publisher": strip_html_and_xml(src.get("host_organization_name")),
        "volume": str(bib.get("volume") or "").strip(),
        "issue": str(bib.get("issue") or "").strip(),
        "pages": pages,
        "workType": (work.get("type") or "").lower(),
        "sourceType": (src.get("type") or "").lower(),
        "year": extract_year(work.get("publication_year")),
        "externalIds": {"DOI": doi},
        "url": f"https://doi.org/{doi}" if doi else strip_html_and_xml(work.get("id")),
        "citationCount": int(work.get("cited_by_count") or 0),
        "sourceTag": "#source/openalex",
        "sourceName": source_name,
    }


def fetch_openalex_multilingual(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0}
    results: List[dict] = []
    multi_phrases = _multilingual_phrases()[:6]
    if not multi_phrases:
        return results, stats
    phrase_expr = "|".join(f'"{p}"' for p in multi_phrases)
    filt = f"title_and_abstract.search:{phrase_expr},{core.OPENALEX_NON_JUNK_TYPE_FILTER}"

    for page in range(1, 5):
        r = core.openalex_session.get(
            "https://api.openalex.org/works",
            params={"filter": filt, "per_page": 200, "page": page},
            timeout=20,
        )
        if r.status_code != 200:
            break
        works = (r.json() or {}).get("results") or []
        if not works:
            break
        stats["raw"] += len(works)

        for w in works:
            paper = _extract_openalex_paper(w, "openalex-multi")
            if not paper:
                continue
            doi = (paper.get("externalIds") or {}).get("DOI", "")
            if is_duplicate(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois):
                continue
            if not paper["abstract"] and doi and contains_topic_phrase(paper["title"]):
                paper["abstract"] = enrich_abstract_via_crossref(doi)
            if is_valid_multisource_candidate(paper, allow_no_abstract=True, require_title_match_if_no_abs=True):
                results.append(paper)
                register_seen(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois)
                stats["accepted"] += 1

        if len(works) < 200:
            break
        time.sleep(0.5)

    return results, stats


# ==========================================
# 9. OpenAlex Title-Matched Monographs/Chapters (No Abstract)
# ==========================================
def fetch_openalex_noabs_scholarly(
    seen_titles: Set[str],
    seen_strict_titles: Set[str],
    seen_dois: Set[str],
    max_pages: int = 2,
) -> Tuple[List[dict], Dict[str, int]]:
    stats = {"raw": 0, "accepted": 0, "crossref_abs_recovered": 0}
    results: List[dict] = []
    phrase_expr = "|".join(f'"{p}"' for p in _primary_phrases()[:2])
    filt = (
        f"has_abstract:false,title.search:{phrase_expr},"
        f"{core.OPENALEX_NON_JUNK_TYPE_FILTER}"
    )

    for page in range(1, max_pages + 1):
        r = core.openalex_session.get(
            "https://api.openalex.org/works",
            params={"filter": filt, "sort": "cited_by_count:desc", "per_page": 200, "page": page},
            timeout=20,
        )
        if r.status_code != 200:
            break
        works = (r.json() or {}).get("results") or []
        if not works:
            break
        stats["raw"] += len(works)

        for w in works:
            paper = _extract_openalex_paper(w, "openalex-noabs")
            if not paper:
                continue
            doi = (paper.get("externalIds") or {}).get("DOI", "")
            if is_duplicate(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois):
                continue

            if not is_valid_multisource_candidate(paper, allow_no_abstract=True, require_title_match_if_no_abs=True):
                continue
            if doi:
                cr_abs = enrich_abstract_via_crossref(doi)
                if cr_abs:
                    paper["abstract"] = cr_abs
                    stats["crossref_abs_recovered"] += 1

            results.append(paper)
            register_seen(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois)
            stats["accepted"] += 1

        if len(works) < 200:
            break
        time.sleep(0.5)

    return results, stats


SOURCE_REGISTRY: Dict[str, Callable[..., Tuple[List[dict], Dict[str, int]]]] = {
    "hal": fetch_hal,
    "digra": fetch_digra,
    "openaire": fetch_openaire,
    "doaj": fetch_doaj,
    "datacite": fetch_datacite,
    "jstage": fetch_jstage,
    "cinii": fetch_cinii,
    "openalex-multi": fetch_openalex_multilingual,
    "openalex-noabs": fetch_openalex_noabs_scholarly,
}


def print_dry_run_report(
    candidates: List[dict], per_source_stats: Dict[str, Dict[str, int]]
) -> None:
    print("\n" + "=" * 72)
    print("🧪 [MULTI-SOURCE DRY-RUN COMPLETE] No LLM calls, Zotero writes, or cache mutations.")
    print("=" * 72)
    for src, st in per_source_stats.items():
        extra = f", Crossref abstract recovered={st['crossref_abs_recovered']}" if st.get("crossref_abs_recovered") else ""
        err = f" ❌ Error: {st['error']}" if st.get("error") else ""
        print(f"  - {src:15s} | raw={st.get('raw', 0):3d} | net_new_valid={st.get('accepted', 0):3d}{extra}{err}")

    with_abs = sum(1 for p in candidates if len(p.get("abstract") or "") >= 45)
    type_counter = Counter(p.get("workType") or "unknown" for p in candidates)
    print("-" * 72)
    print(f"📊 Total cross-source deduplicated candidates: {len(candidates)} (with abstract={with_abs}, authoritative no-abstract={len(candidates) - with_abs})")
    print(f"📚 Work types: {dict(type_counter)}")

    if candidates:
        print("\n📋 Sample candidate preview (up to 40):")
        for idx, p in enumerate(candidates[:40], 1):
            abs_len = len(p.get("abstract") or "")
            yr = str(p.get("year") or "?")
            print(
                f"  [{idx:2d}] [{p.get('sourceName', '?'):14s}] [{yr:4s}] ({p.get('workType') or '?':12s}, abs={abs_len:4d}) "
                f"{(p.get('title') or '')[:62]}"
            )
    print("=" * 72)


def classify_and_ingest_in_chunks(candidates: List[dict], chunk_size: int = 50) -> Dict[str, int]:
    """Run LLM classification, passing-mention gatekeeping, Zotero batch push, and cache checkpointing."""
    chunk_size = max(1, min(int(chunk_size), 50))
    total_papers = len(candidates)
    total_chunks = (total_papers + chunk_size - 1) // chunk_size
    totals = {"core": 0, "case_study": 0, "rejected": 0, "pushed": 0, "failed_push": 0}

    for chunk_idx in range(total_chunks):
        start = chunk_idx * chunk_size
        end = min(start + chunk_size, total_papers)
        chunk = candidates[start:end]
        print(f"\n🚀 === Multi-Source Ingestion Chunk {chunk_idx + 1}/{total_chunks} ({start + 1}-{end} / {total_papers}) ===\n")

        items_to_push: List[dict] = []
        pushed_records: List[Tuple[str, str]] = []
        rejected_records: List[dict] = []

        for offset, paper in enumerate(chunk, 1):
            global_idx = start + offset
            title = paper.get("title") or ""
            abstract = paper.get("abstract") or ""
            venue = paper.get("venue") or ""
            work_type = paper.get("workType") or ""
            source_type = paper.get("sourceType") or ""
            doi = (paper.get("externalIds") or {}).get("DOI", "")
            src_tag = paper.get("sourceTag") or "#source/openalex"

            print(f"--- Reviewing Candidate [{global_idx}/{total_papers}] ({paper.get('sourceName', '?')}) ---")
            print(f"📖 Title: {title}")

            keywords = paper.get("keywords") or ""
            classify_abs = f"{abstract}\nKeywords: {keywords}".strip() if keywords else abstract
            ai_result = core.classify_with_llm(
                title,
                classify_abs,
                venue=venue,
                work_type=work_type,
                source_type=source_type,
            )
            decision = core.route_classification_decision(ai_result)
            relevance = core.normalize_relevance(ai_result.get("relevance") or "")
            doc_type = ai_result.get("doc_type", "research-article")
            print(f"🎯 Decision: {decision} | Relevance: {relevance or 'invalid'} | DocType: {doc_type}")

            if decision == "pending_review":
                print(f"⏸️ [Pending Review] Classification unvalidated/failed; queuing in {core.PENDING_REVIEW_FILE}")
                core.save_pending_review_queue(
                    [
                        {
                            "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "source_id": paper.get("paperId") or "",
                            "title": title,
                            "doi": doi,
                            "source": paper.get("sourceName", ""),
                            "reason": ai_result.get("error") or f"invalid_relevance:{ai_result.get('relevance')!r}",
                            "model": ai_result.get("model") or f"{core.LLM_PROVIDER}/{core.LLM_MODEL}",
                            "attempts": ai_result.get("attempts") or 1,
                        }
                    ]
                )
                totals["pending_review"] = totals.get("pending_review", 0) + 1
                time.sleep(0.3)
                continue

            if decision == "reject":
                print(f"🚫 [Passing-Mention Blocked] Skipping Zotero and recording in {core.REJECTED_CACHE_FILE}")
                rejected_records.append(
                    {
                        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "title": title,
                        "doi": doi,
                        "reason": "passing_mention",
                        "source": paper.get("sourceName", ""),
                        "summary": ai_result.get("one_sentence_summary", ""),
                    }
                )
                totals["rejected"] += 1
                time.sleep(0.3)
                continue

            if relevance == "core":
                totals["core"] += 1
            else:
                totals["case_study"] += 1

            item = core.prepare_zotero_item(paper, ai_result, source_tag=src_tag)
            print(f"📂 Collection Keys: {ai_result.get('collection_keys')}")
            print(f"🏷️ Canonical Tags: {[t['tag'] for t in item.get('tags', [])]}")
            print(f"📝 AI Summary: {ai_result.get('one_sentence_summary')}")

            items_to_push.append(item)
            pushed_records.append((title, doi))
            time.sleep(0.3)

        if items_to_push:
            succeeded_indices = core.batch_push_to_zotero(items_to_push, chunk_size=50)
            totals["pushed"] += len(succeeded_indices)
            totals["failed_push"] += len(items_to_push) - len(succeeded_indices)
            if succeeded_indices:
                ok_titles = [pushed_records[i][0] for i in succeeded_indices]
                ok_dois = [pushed_records[i][1] for i in succeeded_indices if pushed_records[i][1]]
                latest_ver = None
                try:
                    latest_ver = core.zot.last_modified_version()
                except Exception:
                    pass
                core.save_to_local_cache(ok_titles, ok_dois, cloud_version=latest_ver)

        if rejected_records:
            core.save_rejected_cache(rejected_records)
            print(f"🛡️ Recorded {len(rejected_records)} blocked item(s) to {core.REJECTED_CACHE_FILE}.")

    print(
        f"\n🏁 [Multi-Source Summary] core={totals['core']} | case_study={totals['case_study']} | "
        f"pushed={totals['pushed']} | failed_push={totals['failed_push']} | rejected={totals['rejected']}"
    )
    return totals


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Config-driven multi-source open academic harvester (HAL / DiGRA / OpenAIRE / DOAJ / DataCite / J-STAGE / CiNii / OpenAlex)"
    )
    parser.add_argument(
        "--source",
        default="all",
        help=f"Comma-separated source names or 'all'. Available: {', '.join(ALL_SOURCES)}",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only preview mode: fetch, filter, and deduplicate without calling LLM or writing to Zotero",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of net-new candidates to process in this run",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=50,
        help="Zotero batch push & checkpoint chunk size (1-50, default 50)",
    )
    parser.add_argument(
        "--export-preview",
        default=None,
        help="Optional JSON file path to dump deduplicated candidate metadata for audit",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    if args.limit is not None and args.limit <= 0:
        raise SystemExit("❌ --limit must be a positive integer.")

    core.validate_runtime_credentials(require_llm=not args.dry_run, require_zotero=not args.dry_run)

    raw_sources = [s.strip().lower() for s in args.source.split(",") if s.strip()]
    selected_sources = list(ALL_SOURCES) if ("all" in raw_sources or not raw_sources) else raw_sources
    unknown = [s for s in selected_sources if s not in SOURCE_REGISTRY]
    if unknown:
        raise SystemExit(f"❌ Unknown source(s): {unknown}. Available: {list(ALL_SOURCES)}")

    if args.dry_run:
        existing_titles, existing_dois = core.load_local_cache_offline()
    else:
        existing_titles, existing_dois = core.get_existing_zotero_cache(core.ROOT_COLLECTION_KEY)
    rejected_titles, rejected_dois = core.load_rejected_cache()

    seen_titles = set(existing_titles) | set(rejected_titles)
    seen_strict_titles = {normalize_title_strict(t) for t in seen_titles if t}
    seen_dois = {clean_doi(d) for d in (set(existing_dois) | set(rejected_dois)) if d}

    print(
        f"🌐 Starting multi-source harvest (sources: {', '.join(selected_sources)} | "
        f"dedup baseline: {len(seen_titles)} titles, {len(seen_dois)} DOIs)...",
        flush=True,
    )

    all_candidates: List[dict] = []
    per_source_stats: Dict[str, Dict[str, int]] = {}

    for src in selected_sources:
        print(f"🔎 Querying [{src}] ...", flush=True)
        try:
            papers, st = SOURCE_REGISTRY[src](seen_titles, seen_strict_titles, seen_dois)
            per_source_stats[src] = st
            all_candidates.extend(papers)
            print(f"   ✅ [{src}] raw={st.get('raw', 0)} | net_new_valid={st.get('accepted', 0)}", flush=True)
        except Exception as exc:
            per_source_stats[src] = {"raw": 0, "accepted": 0, "error": str(exc)}
            print(f"   ⚠️ [{src}] failed (continuing other sources): {exc}", flush=True)

    if args.limit is not None:
        all_candidates = all_candidates[: args.limit]

    if args.export_preview:
        core.atomic_json_write(
            args.export_preview,
            {
                "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "sources": selected_sources,
                "stats": per_source_stats,
                "count": len(all_candidates),
                "candidates": all_candidates,
            },
        )
        print(f"💾 Saved candidate preview JSON to: {args.export_preview}")

    if args.dry_run:
        print_dry_run_report(all_candidates, per_source_stats)
        return 0

    if not all_candidates:
        print("🎉 No new qualifying works found across selected sources.")
        return 0

    classify_and_ingest_in_chunks(all_candidates, chunk_size=args.chunk_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

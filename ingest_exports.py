"""
Compliant Local Bibliographic Export Importer
=============================================
Zero-extra-dependency importer for standard bibliographic export files downloaded
legally from databases without open personal APIs (e.g., CNKI, NSSD, Wanfang,
Airiti, Google Scholar, ProQuest, Scopus, Web of Science).

Supported formats (auto-detected with UTF-8-BOM / UTF-8 / GB18030 decoding):
  1. `.ris` : Standard RIS format (NSSD, Wanfang, Airiti, ProQuest, Scopus, WoS, Zotero)
  2. `.txt` : RefWorks Tagged format (CNKI standard export: RT/T1/A1/JF/YR/VO/IS/OP/K1/AB/DO)
  3. `.enw` : EndNote Tagged format (CNKI, Google Scholar, Wanfang: %0/%T/%A/%J/%D/%K/%X)
  4. `.bib` : BibTeX format (CNKI, Google Scholar, DBLP, ACM/IEEE)

Examples:
  python ingest_exports.py --input cnki_export.txt --source cnki --dry-run
  python ingest_exports.py --input nssd.ris wanfang.enw --source nssd --dry-run
  python ingest_exports.py --input cnki_export.txt --source cnki --limit 30
"""

import argparse
from collections import Counter
import glob
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import harvest_multisource as multi
import openalextest as core

VALID_SOURCES = ("cnki", "nssd", "wanfang", "cqvip", "airiti", "scholar", "proquest", "scopus", "wos", "import")

_THESIS_CUES = ("thes", "dissertation", "\u7855\u58eb", "\u535a\u58eb", "\u5b66\u4f4d")
_NEWS_CUES = ("newspaper", "news", "magazine", "\u62a5\u7eb8", "\u65b0\u95fb")
_CHAPTER_CUES = ("chap", "incollection", "book section", "\u4e66\u7ae0")
_CONF_CUES = ("conf", "inproceedings", "proceedings", "\u4f1a\u8bae")
_BOOK_CUES = ("book", "monograph", "\u4e13\u8457", "\u56fe\u4e66")


def read_text_auto_encoding(filepath: str) -> str:
    """Read bibliographic export text with UTF-8-BOM, UTF-8, and GB18030/GBK fallback."""
    raw = Path(filepath).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def detect_format(filepath: str, content: str, forced: str = "auto") -> str:
    """Auto-detect RIS, RefWorks, EndNote, or BibTeX from extension and header lines."""
    if forced != "auto":
        return forced
    ext = Path(filepath).suffix.lower()
    if ext == ".ris":
        return "ris"
    if ext == ".enw":
        return "endnote"
    if ext == ".bib":
        return "bibtex"
    head = content[:1500]
    if re.search(r"^\s*TY\s{1,2}-\s", head, re.M):
        return "ris"
    if re.search(r"^\s*RT\s+", head, re.M) and re.search(r"^\s*T1\s+", head, re.M):
        return "refworks"
    if re.search(r"^\s*%0\s+", head, re.M):
        return "endnote"
    if re.search(r"^\s*@\w+\s*\{", head, re.M):
        return "bibtex"
    return "refworks"


def _map_record_type(raw_type: str) -> Tuple[str, str]:
    t = (raw_type or "").lower().strip()
    if any(k in t for k in _NEWS_CUES):
        return "newspaper", "newspaper"
    if any(k in t for k in _THESIS_CUES):
        return "dissertation", "repository"
    if any(k in t for k in _CHAPTER_CUES):
        return "book-chapter", "book"
    if any(k in t for k in _CONF_CUES):
        return "proceedings-article", "conference"
    if t in _BOOK_CUES:
        return "book", "book"
    return "article", "journal"


def _split_authors(raw_vals: List[str]) -> List[Dict[str, str]]:
    """Split semicolon- or newline-delimited author lists and normalize formatting."""
    authors: List[Dict[str, str]] = []
    seen: Set[str] = set()
    for val in raw_vals:
        for piece in re.split(r"[;\uff1b\n]+", str(val or "")):
            cleaned = multi.normalize_author_name(piece)
            if cleaned and cleaned.lower() not in seen:
                seen.add(cleaned.lower())
                authors.append({"name": cleaned})
    return authors


def _make_paper(fields: Dict[str, Any], source_name: str) -> Optional[dict]:
    title = multi.strip_html_and_xml(fields.get("title"))
    if not title:
        return None
    doi = multi.clean_doi(fields.get("doi"))
    url = f"https://doi.org/{doi}" if doi else multi.strip_html_and_xml(fields.get("url"))
    wt, st = _map_record_type(fields.get("raw_type", ""))
    sp = multi.strip_html_and_xml(fields.get("start_page"))
    ep = multi.strip_html_and_xml(fields.get("end_page"))
    pages = multi.strip_html_and_xml(fields.get("pages")) or (
        f"{sp}-{ep}" if (sp and ep and sp != ep) else (sp or ep)
    )
    kw_raw = fields.get("keywords") or ""
    if isinstance(kw_raw, list):
        keywords = "; ".join(multi.strip_html_and_xml(k) for k in kw_raw if k)
    else:
        keywords = multi.strip_html_and_xml(kw_raw)

    return {
        "title": title,
        "abstract": multi.strip_html_and_xml(fields.get("abstract")),
        "keywords": keywords,
        "authors": _split_authors(fields.get("authors") or []),
        "venue": multi.strip_html_and_xml(fields.get("venue")),
        "publisher": multi.strip_html_and_xml(fields.get("publisher")),
        "volume": multi.strip_html_and_xml(fields.get("volume")),
        "issue": multi.strip_html_and_xml(fields.get("issue")),
        "pages": pages,
        "workType": wt,
        "sourceType": st,
        "year": multi.extract_year(fields.get("year")),
        "externalIds": {"DOI": doi},
        "url": url,
        "citationCount": 0,
        "sourceTag": f"#source/{source_name}",
        "sourceName": source_name,
    }


def parse_ris(content: str, source_name: str) -> List[dict]:
    """Parse standard RIS (.ris) bibliographic exports."""
    records: List[dict] = []
    cur: Dict[str, Any] = {}
    last_tag = ""

    def flush():
        nonlocal cur
        if cur:
            p = _make_paper(cur, source_name)
            if p:
                records.append(p)
        cur = {}

    for line in content.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "TY":
                flush()
                cur = {"raw_type": val, "authors": []}
            elif tag == "ER":
                flush()
                last_tag = ""
            elif tag in ("TI", "T1"):
                cur["title"] = (cur.get("title", "") + " " + val).strip()
            elif tag in ("AU", "A1"):
                cur.setdefault("authors", []).append(val)
            elif tag in ("AB", "N2"):
                cur["abstract"] = (cur.get("abstract", "") + " " + val).strip()
            elif tag == "KW":
                cur.setdefault("keywords", []).append(val)
            elif tag in ("JO", "JF", "T2", "BT"):
                if not cur.get("venue"):
                    cur["venue"] = val
            elif tag == "PB":
                cur["publisher"] = val
            elif tag in ("PY", "Y1", "DA"):
                if not cur.get("year"):
                    cur["year"] = val
            elif tag == "VL":
                cur["volume"] = val
            elif tag == "IS":
                cur["issue"] = val
            elif tag == "SP":
                cur["start_page"] = val
            elif tag == "EP":
                cur["end_page"] = val
            elif tag == "DO":
                cur["doi"] = val
            elif tag in ("UR", "L1", "LK"):
                if not cur.get("url"):
                    cur["url"] = val
        elif last_tag in ("AB", "N2", "TI", "T1") and line.strip():
            key = "abstract" if last_tag in ("AB", "N2") else "title"
            cur[key] = (cur.get(key, "") + " " + line.strip()).strip()
    flush()
    return records


def parse_refworks(content: str, source_name: str) -> List[dict]:
    """Parse RefWorks Tagged (.txt) exports (including CNKI lowercase 'vo' and 'OP' page ranges)."""
    records: List[dict] = []
    cur: Dict[str, Any] = {}
    last_tag = ""

    def flush():
        nonlocal cur
        if cur:
            p = _make_paper(cur, source_name)
            if p:
                records.append(p)
        cur = {}

    for line in content.splitlines():
        if not line.strip():
            flush()
            last_tag = ""
            continue
        m = re.match(r"^([A-Za-z][A-Za-z0-9])\s+(.*)$", line)
        if m:
            tag, val = m.group(1).upper(), m.group(2).strip()
            last_tag = tag
            if tag == "RT":
                if cur.get("title"):
                    flush()
                cur = {"raw_type": val, "authors": []}
            elif tag == "T1":
                cur["title"] = val
            elif tag in ("A1", "A2"):
                cur.setdefault("authors", []).append(val)
            elif tag == "AB":
                cur["abstract"] = (cur.get("abstract", "") + " " + val).strip()
            elif tag in ("K1", "KW"):
                cur.setdefault("keywords", []).append(val)
            elif tag in ("JF", "JO", "T2"):
                if not cur.get("venue"):
                    cur["venue"] = val
            elif tag in ("PB", "AD"):
                if not cur.get("publisher"):
                    cur["publisher"] = val
                if not cur.get("venue") and any(k in cur.get("raw_type", "").lower() for k in _THESIS_CUES):
                    cur["venue"] = val
            elif tag == "YR":
                cur["year"] = val
            elif tag == "FD":
                if not cur.get("year"):
                    cur["year"] = val
            elif tag == "VO":
                cur["volume"] = val
            elif tag == "IS":
                cur["issue"] = val
            elif tag == "SP":
                cur["start_page"] = val
            elif tag == "OP":
                if ("-" in val or "+" in val) or not cur.get("start_page"):
                    cur["pages"] = val
                else:
                    cur["end_page"] = val
            elif tag == "DO":
                cur["doi"] = val
            elif tag in ("LK", "UL"):
                if not cur.get("url"):
                    cur["url"] = val
        elif last_tag in ("AB", "T1") and line.strip():
            key = "abstract" if last_tag == "AB" else "title"
            cur[key] = (cur.get(key, "") + " " + line.strip()).strip()
    flush()
    return records


def parse_endnote(content: str, source_name: str) -> List[dict]:
    """Parse EndNote Tagged (.enw) exports."""
    records: List[dict] = []
    cur: Dict[str, Any] = {}
    last_tag = ""

    def flush():
        nonlocal cur
        if cur:
            p = _make_paper(cur, source_name)
            if p:
                records.append(p)
        cur = {}

    for line in content.splitlines():
        if not line.strip():
            flush()
            last_tag = ""
            continue
        m = re.match(r"^(%[A-Za-z0-9])\s+(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "%0":
                if cur.get("title"):
                    flush()
                cur = {"raw_type": val, "authors": []}
            elif tag == "%T":
                cur["title"] = val
            elif tag == "%A":
                cur.setdefault("authors", []).append(val)
            elif tag == "%X":
                cur["abstract"] = (cur.get("abstract", "") + " " + val).strip()
            elif tag == "%K":
                cur.setdefault("keywords", []).append(val)
            elif tag in ("%J", "%B"):
                if not cur.get("venue"):
                    cur["venue"] = val
            elif tag == "%I":
                cur["publisher"] = val
                if not cur.get("venue") and any(k in cur.get("raw_type", "").lower() for k in _THESIS_CUES):
                    cur["venue"] = val
            elif tag == "%D":
                cur["year"] = val
            elif tag == "%V":
                cur["volume"] = val
            elif tag == "%N":
                cur["issue"] = val
            elif tag == "%P":
                cur["pages"] = val
            elif tag == "%R":
                cur["doi"] = val
            elif tag == "%U":
                cur["url"] = val
        elif last_tag in ("%X", "%T") and line.strip():
            key = "abstract" if last_tag == "%X" else "title"
            cur[key] = (cur.get(key, "") + " " + line.strip()).strip()
    flush()
    return records


def parse_bibtex(content: str, source_name: str) -> List[dict]:
    """Lightweight zero-dependency BibTeX (.bib) parser supporting nested braces and multiline values."""
    records: List[dict] = []
    entry_starts = [m.start() for m in re.finditer(r"@(\w+)\s*\{", content)]
    for i, start_pos in enumerate(entry_starts):
        end_pos = entry_starts[i + 1] if i + 1 < len(entry_starts) else len(content)
        block = content[start_pos:end_pos]
        m_head = re.match(r"@(\w+)\s*\{\s*[^,]+,(.*)", block, re.S)
        if not m_head:
            continue
        entry_type = m_head.group(1).lower()
        if entry_type in ("comment", "preamble", "string"):
            continue
        body = m_head.group(2)

        fields: Dict[str, str] = {}
        pos = 0
        n = len(body)
        while pos < n:
            m_key = re.search(r"([a-zA-Z_][a-zA-Z0-9_\-]*)\s*=\s*", body[pos:])
            if not m_key:
                break
            fkey = m_key.group(1).lower()
            pos += m_key.end()
            while pos < n and body[pos].isspace():
                pos += 1
            if pos >= n:
                break
            if body[pos] == "{":
                depth = 1
                pos += 1
                v_start = pos
                while pos < n and depth > 0:
                    if body[pos] == "{":
                        depth += 1
                    elif body[pos] == "}":
                        depth -= 1
                    pos += 1
                fval = body[v_start : pos - 1]
            elif body[pos] == '"':
                pos += 1
                v_start = pos
                while pos < n and not (body[pos] == '"' and body[pos - 1] != "\\"):
                    pos += 1
                fval = body[v_start:pos]
                pos += 1
            else:
                v_start = pos
                while pos < n and body[pos] not in ",}\n":
                    pos += 1
                fval = body[v_start:pos]
            fields[fkey] = re.sub(r"[{}]", "", fval).strip()

        raw_authors = [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", ""), flags=re.I) if a.strip()]
        p = _make_paper(
            {
                "raw_type": entry_type,
                "title": fields.get("title", ""),
                "authors": raw_authors,
                "abstract": fields.get("abstract", ""),
                "keywords": fields.get("keywords", ""),
                "venue": fields.get("journal") or fields.get("booktitle") or fields.get("school") or "",
                "publisher": fields.get("publisher", ""),
                "year": fields.get("year", ""),
                "volume": fields.get("volume", ""),
                "issue": fields.get("number", ""),
                "pages": fields.get("pages", "").replace("--", "-"),
                "doi": fields.get("doi", ""),
                "url": fields.get("url", ""),
            },
            source_name,
        )
        if p:
            records.append(p)
    return records


def load_export_file(filepath: str, source_name: str, fmt: str = "auto") -> Tuple[List[dict], str]:
    text = read_text_auto_encoding(filepath)
    detected = detect_format(filepath, text, forced=fmt)
    parsers = {
        "ris": parse_ris,
        "refworks": parse_refworks,
        "endnote": parse_endnote,
        "bibtex": parse_bibtex,
    }
    parsed = parsers[detected](text, source_name)
    return parsed, detected


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compliant local bibliographic export importer (CNKI RefWorks .txt / RIS .ris / EndNote .enw / BibTeX .bib)"
    )
    parser.add_argument(
        "--input",
        nargs="+",
        required=True,
        help="One or more export file paths or glob patterns (e.g., exports/*.ris cnki.txt)",
    )
    parser.add_argument(
        "--format",
        choices=("auto", "ris", "refworks", "endnote", "bibtex"),
        default="auto",
        help="Input file format (default: auto-detect)",
    )
    parser.add_argument(
        "--source",
        choices=VALID_SOURCES,
        default="import",
        help="Provenance tag suffix written as #source/<source> (default: import)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Read-only preview mode: parse, deduplicate, and filter without calling LLM or writing to Zotero",
    )
    parser.add_argument(
        "--allow-no-abstract",
        action="store_true",
        help="Allow title-matched records lacking abstracts to pass pre-filtering",
    )
    parser.add_argument(
        "--skip-topic-check",
        action="store_true",
        help="Skip hard topic-phrase matching if the export file was already manually curated",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of qualifying records to ingest in this run",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=50,
        help="Zotero batch push & checkpoint chunk size (1-50, default 50)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    if args.limit is not None and args.limit <= 0:
        raise SystemExit("❌ --limit must be a positive integer.")

    core.validate_runtime_credentials(require_llm=not args.dry_run, require_zotero=not args.dry_run)

    resolved_files: List[str] = []
    for pattern in args.input:
        matched = sorted(glob.glob(pattern))
        if matched:
            resolved_files.extend(matched)
        elif os.path.exists(pattern):
            resolved_files.append(pattern)
    if not resolved_files:
        raise SystemExit(f"❌ No files matched: {args.input}")

    if args.dry_run and (core._is_placeholder(core.ZOTERO_API_KEY) or core._is_placeholder(core.ZOTERO_USER_ID)):
        existing_titles, existing_dois = set(), set()
    else:
        existing_titles, existing_dois = core.get_existing_zotero_cache(core.ROOT_COLLECTION_KEY)
    rejected_titles, rejected_dois = core.load_rejected_cache()
    seen_titles = set(existing_titles) | set(rejected_titles)
    seen_strict_titles = {multi.normalize_title_strict(t) for t in seen_titles if t}
    seen_dois = {multi.clean_doi(d) for d in (set(existing_dois) | set(rejected_dois)) if d}

    candidates: List[dict] = []
    raw_total = 0
    dup_skipped = 0
    filtered_out = 0

    for fp in resolved_files:
        parsed, fmt = load_export_file(fp, source_name=args.source, fmt=args.format)
        raw_total += len(parsed)
        print(f"📄 Parsed {fp} (format={fmt}, records={len(parsed)})")

        for paper in parsed:
            doi = (paper.get("externalIds") or {}).get("DOI", "")
            if multi.is_duplicate(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois):
                dup_skipped += 1
                continue
            if not paper.get("abstract") and doi and multi.contains_topic_phrase(paper["title"]):
                paper["abstract"] = multi.enrich_abstract_via_crossref(doi)

            if args.skip_topic_check:
                venue_low = f"{paper.get('venue', '')} {paper.get('publisher', '')}".lower()
                ok = (paper.get("workType") != "newspaper") and not any(bv in venue_low for bv in (core.BLOCKED_VENUES or []))
            else:
                ok = multi.is_valid_multisource_candidate(
                    paper,
                    allow_no_abstract=args.allow_no_abstract or paper.get("workType") in ("dissertation", "book", "book-chapter"),
                    require_title_match_if_no_abs=True,
                )

            if not ok:
                filtered_out += 1
                continue

            candidates.append(paper)
            multi.register_seen(paper["title"], doi, seen_titles, seen_strict_titles, seen_dois)

    if args.limit is not None:
        candidates = candidates[: args.limit]

    print(
        f"\n📊 Local import filter summary: raw={raw_total} | duplicates_skipped={dup_skipped} | "
        f"non_academic_or_offtopic_filtered={filtered_out} | valid_candidates={len(candidates)}"
    )

    if args.dry_run:
        type_c = Counter(p.get("workType") or "unknown" for p in candidates)
        print(f"🧪 [DRY-RUN Preview] Work types: {dict(type_c)}")
        for idx, p in enumerate(candidates[:30], 1):
            print(
                f"  [{idx:2d}] [{str(p.get('year') or '?'):4s}] ({p.get('workType') or '?':12s}, abs={len(p.get('abstract') or ''):3d}) "
                f"{(p.get('title') or '')[:60]} | {(p.get('venue') or '')[:22]}"
            )
        return 0

    if not candidates:
        print("🎉 No new qualifying works found in the supplied export file(s).")
        return 0

    multi.classify_and_ingest_in_chunks(candidates, chunk_size=args.chunk_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

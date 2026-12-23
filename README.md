# Assassin's Creed Open Academic Bibliography

English | [简体中文](./README.zh-CN.md)

An open, Zotero-backed scholarly bibliography of **703** curated academic works on *Assassin's Creed* (Game Studies & Digital Humanities), maintained with a reusable multi-source + Multi-LLM curation pipeline.

[![Web Catalog](https://img.shields.io/badge/Web_Catalog-Interactive_Search-2563EB?style=flat-square&logo=githubpages&logoColor=white)](https://yiersan-73.github.io/assassins-creed-bibliography/) [![Open Zotero Library](https://img.shields.io/badge/Zotero_Library-703_Works-CC2936?style=flat-square&logo=zotero&logoColor=white)](https://www.zotero.org/groups/6777746/assassins_creed_research/library) [![Taxonomy](https://img.shields.io/badge/Taxonomy-60_Collections_%7C_43_Tags-2B6CB0?style=flat-square)](https://www.zotero.org/groups/6777746/assassins_creed_research/library) [![Languages](https://img.shields.io/badge/Languages-11_Language_Buckets-0D9488?style=flat-square)](https://www.zotero.org/groups/6777746/assassins_creed_research/library) [![Multi-LLM Pipeline](https://img.shields.io/badge/Pipeline-OpenAI_%7C_Claude_%7C_Ollama-10A37F?style=flat-square)](#-automated-curation-pipeline-for-developers) [![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24557853-1682D4?style=flat-square&logo=zenodo&logoColor=white)](https://doi.org/10.5281/zenodo.24557853) [![YouTube Walkthrough](https://img.shields.io/badge/YouTube-Video_Tour-FF0000?style=flat-square&logo=youtube&logoColor=white)](https://youtu.be/JqVSZuQq6NA) [![Bilibili 导览](https://img.shields.io/badge/Bilibili-%E8%A7%86%E9%A2%91%E5%AF%BC%E8%A7%88-00A1D6?style=flat-square&logo=bilibili&logoColor=white)](https://www.bilibili.com/video/BV1dPmfzhECv/) [![License: MIT](https://img.shields.io/badge/Code_License-MIT-F7DF1E?style=flat-square)](./LICENSE)

> [!TIP]
> **Looking for papers or writing a literature review? No login or coding needed!** Search 4D facets and copy citations instantly in the **[Interactive Web Catalog](https://yiersan-73.github.io/assassins-creed-bibliography/)**, or browse all 60 folders & 43 tags directly inside the **[Zotero Public Group (703 Works)](https://www.zotero.org/groups/6777746/assassins_creed_research/library)**.

### 🎬 Interactive Catalog Walkthrough

> Watch in 1080p 60fps: **[YouTube](https://youtu.be/JqVSZuQq6NA)** · **[Bilibili (中文)](https://www.bilibili.com/video/BV1dPmfzhECv/)**

https://github.com/user-attachments/assets/b5f83f04-64f7-407a-84d6-b424bc2ac772

---

## 📚 Collection Highlights & Coverage

- **Curated Scholarly Scale**: **`703`** verified works (`334` journal articles, `148` theses, `142` book chapters, `51` conference papers, `28` monographs; `400` `core` + `303` `case_study`), filtered against `passing_mention` noise.
- **High Currency**: **`32.3%`** (`227` works) were published between **2024 and 2026**, covering recent entries (*Mirage*, *Shadows*) alongside foundational scholarship.
- **Multi-Source & Citation Ready**: Aggregated across **OpenAlex**, **OpenAIRE**, **HAL**, **DataCite**, **DiGRA**, **DOAJ**, **CiNii**, and **CNKI**, where records carry verified publication years, publisher DOI/URL links, and concise English `AI Summary` triage notes, enriched via Crossref with `volume`, `issue`, `pages`, `publisher`, and `editor` fields.

### Top Coverage Snapshot

| Dimension | Highest-Volume Categories | Scale |
| :--- | :--- | :--- |
| **Installments** | `Odyssey` (`136`), `Ezio Trilogy` (`121`), `Origins` (`100`), `Unity` (`90`), `AC1` (`84`), `AC3` (`84`) | 12 folders |
| **Research Topics** | `History Memory` (`151`), `Pedagogy` (`134`), `Authenticity` (`117`), `Gender&Race` (`81`) | 19 folders |
| **Languages** | `English` (`402`), `Portuguese` (`70`), `French` (`62`), `Spanish` (`57`), `German` (`25`), `Chinese` (`6`), `Japanese` (`1`) | 11 folders |

### What's Inside Every Record

Each entry in Zotero combines standardized citation fields with AI-assisted triage metadata:

| Zotero Field | Included Content | Research Value |
| :--- | :--- | :--- |
| **Citation (`Info`)** | Native `Item Type`, cleaned `Author`/`Editor`, sanitized `Publication`, `Date`, `Volume`, `Issue`, `Pages` | 1-click **APA 7th** / **Chicago** / **GB/T 7714** export |
| **Full-Text Links** | Verified `DOI` + official publisher, OpenAlex, OpenAIRE, HAL, or CNKI `URL` | Jump directly to the legal source |
| **Abstract** | Original scholarly abstract preserved in Zotero whenever available | Screen relevance without leaving Zotero |
| **AI Triage (`Extra`)** | `Relevance`, `DocType`, retrieval `Citations`, and a concise **English `AI Summary`** | Skim core findings fast—even for non-English works |
| **4D Index & Tags** | Cross-mounted `Collections` (`60`) + controlled `Tags` (`rel:*`, `type:*`, `game:*`, `lang:*`, `#source/*`) | Intersect folder + tags in seconds |

<details>
<summary>Preview a sample Zotero record (Info + Extra AI Summary)</summary>

```yaml
Item Type:  Journal Article
Title:      Translation Techniques Used in Assassin Creed: Renaissance Novel
Authors:    Arbain; Nababan, M.; Santosa, R.; Wiratno, T.
Venue:      Academic Journal of Interdisciplinary Studies, Vol. 11, Issue 3, p. 179 (2022)
DOI / URL:  10.36941/ajis-2022-0076 (direct publisher / Semantic Scholar link)
Extra:
  Relevance:  core
  DocType:    research-article
  Citations:  2
  AI Summary: Concise English summary of the paper's core argument, method, and findings.
Abstract:   Full original scholarly abstract preserved verbatim.
Tags:       Controlled tags (rel:* / type:* / game:* / lang:* / #source/*)
```

</details>

<details>
<summary>Methodology, inclusion criteria & multi-source architecture</summary>

- **Current Sources & Maintenance**: Built from **OpenAlex** (including multilingual queries and reputable-publisher no-abstract book chapters), **OpenAIRE Graph v2**, **HAL**, **DataCite**, **DiGRA Digital Library**, **DOAJ**, **CiNii Research**, and legal local **CNKI** RefWorks exports, paired with **Crossref** bibliographic enrichment and manual quality audits (current snapshot: **2026-12**, `703` works).
- **Inclusion & Filtering Criteria**: Passes multi-layer academic pre-filtering (excluding guides, trailers, official tie-in novels, art/puzzle/cookbooks, consumer magazines, 3D assets, and structural index pages), cross-source DOI + strict-title deduplication, and Multi-LLM triage retaining only verified `core` and `case_study` scholarship (`passing_mention` rejected).
- **Known Limitations**: Coverage of non-DOI regional monographs and paywalled East Asian databases (CNKI/Wanfang/KCI) continues to expand incrementally via manual RIS/RefWorks exports. The `AI Summary` in `Extra` is meant for rapid triage—always verify claims against the original full text before citing.

</details>

> [!NOTE]
> **Metadata-Only Compliance**: This public Zotero library shares standardized bibliographic metadata, abstracts, and official publisher DOI/URL links only—no copyrighted PDF full texts are hosted or redistributed.

---

## ⚡ 30-Second Quick Search Guide

Zotero lets you intersect **`1 Folder` + `N Controlled Tags`** for precise, multi-dimensional discovery:

- **1. Choose a Folder Entry**: Click **1** primary topic, discipline, or game folder on the left (e.g., `Topics → Authenticity` or `Games → Unity`).
- **2. Stack Tag Filters**: Multi-select controlled tags at the bottom-left (e.g., `lang:en` + `game:odyssey` + `rel:core`) to narrow results in seconds.
- **3. Separate Peer-Reviewed Literature**: Select `type:research-article`, `type:book`, or `type:book-chapter` while omitting `type:thesis` and `type:book-review` for formal literature reviews.
- **4. Clean Tag View & Instant Export**: Uncheck **Display All Tags in This Library** in Zotero's tag-selector gear menu to hide empty gray tags, then right-click items to copy **APA 7th**, **Chicago**, or **GB/T 7714** references.
- **5. Sync to Local Zotero (Word / LaTeX)**: Multi-select items in the read-only Zotero Web Library, click the **Export** icon to download `.ris` or `.bib` (BibTeX), and import them into your own Zotero Desktop for Word/LaTeX citation plugins.

<details>
<summary>Expand full 4-dimensional taxonomy (60 collections) & 43 controlled tags</summary>

### Four-Dimensional Collection Tree (`taxonomy.json`)

> `60` collections total = `1` root collection + `4` dimension folders + `55` leaf subcollections below.

| Dimension | Count | Included Subcollections |
| :--- | :---: | :--- |
| **Games** | 12 | `AC1`, `Ezio Trilogy`, `AC3`, `Black Flag`, `Unity`, `Syndicate`, `Origins`, `Odyssey`, `Valhalla`, `Mirage`, `Shadows`, `Other games` |
| **Subjects** | 13 | `History`, `Education`, `Games studies`, `Narrative`, `Media&Adaptation Studies`, `Identity`, `Culture`, `Architecture`, `Heritage`, `Tourism&Spatial Studies`, `Religious Studies`, `Linguistics&Localization`, `Other subjects` |
| **Topics** | 19 | `History Memory`, `Authenticity`, `Game-Based Learning & Pedagogy`, `Gender&Race`, `Game mechanism`, `Transmedia Adaptation`, `Player Experience & Affect`, `Power&Ideology`, `Virtual Tourism`, `Mythology & Classical Reception`, `Semiotics & Character Analysis`, `Games Industry`, `Postcolonialism`, `Audio&Music`, `Philosophy & Ontology of Game Worlds`, `Archaeogaming`, `Translation&Localization`, `Game AI, Rendering & Computational Methods`, `Other topics` |
| **Languages** | 11 | `Chinese`, `English`, `French`, `German`, `Indonesian`, `Italian`, `Japanese`, `Polish`, `Portuguese`, `Spanish`, `Other languages` |

### 43 Controlled Tags (5 Orthogonal Namespaces)

- **`rel:*` (`2`)**: `rel:core`, `rel:case-study`
- **`type:*` (`7`)**: `type:research-article`, `type:thesis`, `type:book-chapter`, `type:conference-paper`, `type:book`, `type:book-review`, `type:other`
- **`game:*` (`12`)**: `game:ac1` through `game:valhalla`, plus `game:other-games`
- **`lang:*` (`11`)**: `lang:zh`, `lang:en`, `lang:fr`, `lang:de`, `lang:id`, `lang:it`, `lang:ja`, `lang:pl`, `lang:pt`, `lang:es`, `lang:other`
- **`#source/*` (`11`)**: `#source/openalex`, `#source/auto-retrieved`, `#source/openaire`, `#source/hal`, `#source/datacite`, `#source/digra`, `#source/doaj`, `#source/cinii`, `#source/cnki`, `#source/manual-curated`, `#source/author-suggested`

</details>

---

## 🛠️ Automated Curation Pipeline (For Developers)

If you only need scholarly references, the Zotero link at the top is all you need—the sections below document the reusable automation codebase for curating your own topic.

```mermaid
flowchart LR
    A["OpenAlex + 9-Source Harvester + RIS/RefWorks"] --> B["Pre-Filter & Strict Dedup"]
    B --> C["Multi-LLM Classifier"]
    C -->|"passing_mention"| D["rejected_cache.json"]
    C -->|"core / case_study"| E["Crossref Biblio & Lang Guardrail"]
    E --> F["Zotero Cloud + audit_library.py QA"]
    F --> G["Static Web Catalog & Datasets"]
```

- **Config-Driven & Cross-Domain Ready**: All search phrases (or Boolean CNF AND-of-ORs `search_groups` for interdisciplinary queries), multilingual terms, `seed_dois` bidirectional citation snowballing, venue aliases, student-filter rules, taxonomy mappings, and prompt rules live in `domain_config.json` and `taxonomy.json`. All `--dry-run` workflows are strictly side-effect-free (no parent `.env` leakage, no Zotero API calls, no state writes).
- **Zero-Key Multi-Source Harvester + Local Export Importer**: `harvest_multisource.py` fans out across `9` zero-key academic adapters (`hal`, `digra`, `openaire`, `doaj`, `datacite`, `jstage`, `cinii`, `openalex-multi`, `openalex-noabs`), while `ingest_exports.py` parses legal user-exported CNKI RefWorks `.txt`, `.ris`, `.enw`, and `.bib` files with zero extra dependencies.
- **Post-Ingestion QA & Rollback CLI**: `audit_library.py` inspects any live library or public Zotero group (`--group-id`) for exact/fuzzy/cross-language duplicate mirrors, OCR prefixes, dirty creators, inline HTML, and 4D taxonomy-tag drift, with safe optimistic-locking `--fix-html` and `--rollback-batch`.
- **Provider-Agnostic LLM Engine**: Supports OpenAI-compatible endpoints (OpenAI, DeepSeek, Gemini, Qwen, OpenRouter, local Ollama) alongside Anthropic Claude with prompt caching.
- **OpenAlex Free-Plan Incremental Sync**: `openalex_incremental.py` combines `from_publication_date` + 30-day safety overlap (`publication`) and 4-call `full-diff` modes.
- **Sustainable Catalog Auto-Sync**: `export_catalog.py` (`python export_catalog.py --group-id 6777746 --skip-if-unchanged`) & `.github/workflows/sync-catalog.yml` export sanitized CC0/CC BY snapshots (`data/`, `docs/data/catalog.json`) weekly with zero API secrets.

### Project Structure

| File | Role | Edit for New Topic? |
| :--- | :--- | :---: |
| `openalextest.py` | Shared core engine (OpenAlex CNF/snowball, pre-filter, Multi-LLM, Crossref, Zotero) | No |
| `openalex_sweep.py` | Stage-1 full-pool sweep CLI (`--dry-run`, `--sort`, `--from-year`, `--export-preview`) | No |
| `openalex_incremental.py` | Free-Plan incremental monitor (`publication` & `full-diff` modes) | No |
| `harvest_multisource.py` | 9-source zero-key academic harvester (HAL, OpenAIRE, DataCite, DiGRA, DOAJ, J-STAGE, CiNii, OpenAlex) | No |
| `ingest_exports.py` | Zero-dependency local importer for CNKI RefWorks `.txt`, `.ris`, `.enw`, and `.bib` exports | No |
| `audit_library.py` | Post-ingestion auditor (`--full`, `--latest-batch`, `--fix-html`, `--rollback-batch`) | No |
| `export_catalog.py` | Public Zotero group exporter (`data/` CSV/JSON + web `catalog.json`) | Pass `--group-id` |
| `test_core.py` | Zero-network offline regression test suite (CNF, normalization, isolation, mocks) | No |
| `docs/index.html` | Zero-dependency GitHub Pages 4D catalog with Feedback/Report & GoatCounter config (`CATALOG_CONFIG`) | Optional |
| `.github/ISSUE_TEMPLATE/` | Structured YAML forms (`suggest-paper`, `fix-metadata`, `reuse-showcase`) | Optional |
| `data/` | CC0/CC BY sanitized `bibliography.csv`, `bibliography.json`, & data card | Auto-generated |
| `domain_config.json` | Search phrases, multilingual queries, tag rules, & domain filters | Yes |
| `taxonomy.json` | Zotero 8-character Collection Keys across custom dimensions | Yes |
| `CITATION.cff` | Standard GitHub citation metadata (`Cite this repository`) | Yes |
| `.github/workflows/sync-catalog.yml` | Weekly zero-secret GitHub Actions Zotero-to-Pages sync | Update `--group-id` |
| `.env.example` | Credential & Multi-LLM configuration template | Copy to `.env` |
| `requirements.txt` | Minimal dependencies (`pyzotero`, `requests`, `python-dotenv`) | No |

---

## 🚀 Quick Start & Multi-LLM Setup

> [!IMPORTANT]
> Requires **Python 3.9+**, a **Zotero API key**, and any **OpenAI-compatible or Anthropic LLM endpoint**. With `LLM_PROVIDER=openai`, the optional `anthropic` package is not required.

```bash
git clone https://github.com/yiersan-73/assassins-creed-bibliography.git
cd assassins-creed-bibliography
python -m venv .venv
# Activate venv: source .venv/bin/activate (macOS/Linux) or .venv\Scripts\Activate.ps1 (Windows)
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your LLM endpoint/key, Zotero credentials, and ZOTERO_ROOT_COLLECTION_KEY

python test_core.py
python openalex_sweep.py --dry-run --sort cited_by_count:desc --limit 30 --export-preview preview.csv
python openalextest.py --dry-run --snowball-only --export-preview snowball.json
python openalex_incremental.py --days 30 --dry-run
python harvest_multisource.py --source hal,digra,openaire --dry-run
python ingest_exports.py --input path/to/cnki_or_ris_export.txt --dry-run
python audit_library.py --group-id 6777746 --full
python audit_library.py --latest-batch --export-report audit_report.md
```

<details>
<summary>Expand latest Multi-LLM provider presets (.env examples) & core variables</summary>

### Core `.env` Variables

| Variable | Purpose | Placeholder |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | Protocol selector (`openai` or `anthropic`) | `openai` |
| `LLM_API_KEY` | API key for your selected LLM provider | `your_llm_api_key_here` |
| `LLM_BASE_URL` | Base URL for OpenAI-compatible or custom endpoints | `https://api.openai.com/v1` |
| `LLM_MODEL` | Model identifier used for classification | `gpt-5.4-mini` |
| `ZOTERO_USER_ID` | Zotero numeric user ID or group ID | `your_zotero_user_or_group_id_here` |
| `ZOTERO_LIBRARY_TYPE` | Library scope (`user` or `group`) | `user` |
| `ZOTERO_API_KEY` | Zotero API key with library write permission | `your_zotero_api_key_here` |
| `ZOTERO_ROOT_COLLECTION_KEY` | Target root folder 8-char key (from Zotero web URL `.../collections/<KEY>`) | `your_root_collection_key_here` |
| `OPENALEX_API_KEY` | Optional OpenAlex API key for dedicated daily quota | `your_openalex_api_key_here` |
| `USER_EMAIL` | Contact email sent in polite API `User-Agent` headers | `your_email@example.com` |

### Latest Verified Provider Presets

```ini
# 1. OpenAI (use gpt-5.4-nano for ultra-low-cost classification)
LLM_PROVIDER=openai
LLM_API_KEY=your_llm_api_key_here
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-5.4-mini

# 2. DeepSeek
LLM_PROVIDER=openai
LLM_API_KEY=your_llm_api_key_here
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-flash

# 3. Google Gemini (OpenAI-Compatible Endpoint; or gemini-3.1-flash-lite)
LLM_PROVIDER=openai
LLM_API_KEY=your_llm_api_key_here
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-3-flash

# 4. Local Free Ollama (qwen3:8b or qwen3:14b)
LLM_PROVIDER=openai
LLM_API_KEY=ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen3:14b

# 5. Anthropic Claude (requires optional: pip install anthropic)
LLM_PROVIDER=anthropic
LLM_API_KEY=your_llm_api_key_here
LLM_BASE_URL=
LLM_MODEL=claude-haiku-5-5
```

</details>

<details>
<summary>Expand minimal domain_config.json example for reusing on another research topic</summary>

```json
{
  "topic_name": "Urban Street-Canyon Microclimate",
  "topic_domain": "Urban geography & pedestrian thermal/PM2.5 exposure",
  "search_groups": [
    ["street canyon", "sky view factor", "shade", "building morphology"],
    ["microclimate", "thermal comfort", "PM2.5", "air quality"],
    ["pedestrian", "walkability", "sidewalk", "urban street"]
  ],
  "search_match_min_groups": 3,
  "exact_override_phrases": ["pedestrian thermal comfort"],
  "seed_dois": ["10.3390/su152416884"],
  "snowball": {
    "directions": ["cites", "cited_by"],
    "filter_mode": "relaxed",
    "relaxed_min_groups": 1,
    "extra_terms": ["walkability", "street environment"],
    "max_per_seed": 20
  },
  "blocked_student_keywords": ["9th grade", "homework", "coursework"],
  "entities": ["street canyon", "pedestrian corridor"],
  "perspectives": ["thermal comfort", "PM2.5", "mobile monitoring"],
  "taxonomy_defaults": {
    "Dimensions": "General",
    "Languages": "English"
  },
  "tag_dimensions": {
    "Languages": { "prefix": "lang", "aliases": { "English": "en" } }
  }
}
```
> **Note**: Simple single-entity topics (such as *Digital Dunhuang* or *Assassin's Creed*) can simply use flat `"search_phrases": [...]` instead of `"search_groups"`. Unicode subscripts (`PM₂.₅`), hyphens (`pedestrian-level`), and short-acronym word boundaries (`GIS`, `SVF`) are normalized automatically during local matching.

</details>

> [!WARNING]
> **Never commit `.env` or local state JSON files** (`zotero_cache.json`, `rejected_cache.json`, `batch_history.json`). Enable GitHub **Secret scanning** and **Push protection** before publishing any fork.

---

## 🤝 Contributing, Citation & Acknowledgments

- **Suggest Missing Papers, Report Errors, or Share Your Reuse**: The Zotero group stays read-only (`Public, Closed Membership`) to preserve curation quality. Use the **Feedback / Suggest** button or per-card **Report** action directly in the **[Interactive Web Catalog](https://yiersan-73.github.io/assassins-creed-bibliography/)** (configured via `CATALOG_CONFIG` in `docs/index.html` with optional zero-login Tally & Tencent Forms plus prefilled GitHub links), or pick a structured **[GitHub Issue Form](https://github.com/yiersan-73/assassins-creed-bibliography/issues/new/choose)** (`Suggest a Missing Paper`, `Fix Metadata`, or `Submit a Reuse Showcase`). Pull Requests for pipeline enhancements are also welcome.
- **Acknowledgments**: Built upon open scholarly metadata infrastructure provided by **OpenAlex**, **Crossref**, and **Zotero**.

<details>
<summary>How to cite this bibliography (APA & BibTeX)</summary>

**Plain Text (APA 7th):**

> yiersan-73. (2026). *Assassin's Creed Open Academic Bibliography* [Dataset & software]. Zenodo & GitHub. https://doi.org/10.5281/zenodo.24557853

```bibtex
@misc{yiersan73_2026_ac_bibliography,
  author       = {yiersan-73},
  title        = {Assassin's Creed Open Academic Bibliography},
  year         = {2026},
  howpublished = {Zotero Public Group, Zenodo \& GitHub},
  doi          = {10.5281/zenodo.24557853},
  url          = {https://github.com/yiersan-73/assassins-creed-bibliography},
  note         = {Public Zotero Library: https://www.zotero.org/groups/6777746/assassins_creed_research/library}
}
```

</details>

---

## 📄 License & Disclaimer

- **Source Code & Templates**: Released under the [MIT License](./LICENSE).
- **Objective Bibliographic Metadata**: Factual citation metadata (titles, authors, years, venues, DOIs, URLs) is dedicated under **CC0 1.0**.
- **Human-Designed 4D Taxonomy Structure**: The four-dimensional collection taxonomy (`Games`, `Subjects`, `Topics`, `Languages`) and controlled tag architecture are licensed under **CC BY 4.0**.
- **LLM-Generated One-Sentence Triage Summaries (`ai_summary`)**: Provided under **CC0 1.0 / as-is** with no copyright claim.

> **Disclaimer**: Independent open-source academic bibliography project; not affiliated with, endorsed by, or sponsored by Ubisoft.

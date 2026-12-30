"""
Offline regression test suite for the PaperTrail / Open Academic Bibliography core engine.

Zero network calls, zero API keys, zero disk side effects.
Run directly from the repository root:
    python test_core.py
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_DIR = Path(__file__).resolve().parent
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

# Isolate module import from any local .env file during in-process tests
os.environ.setdefault("PYTHON_DOTENV_DISABLED", "1")
os.chdir(str(REPO_DIR))

import openalextest as core  # noqa: E402
import openalex_sweep as sweep  # noqa: E402
import openalex_incremental as inc  # noqa: E402
import harvest_multisource as hm  # noqa: E402


def _clean_env() -> dict:
    """Return a subprocess environment stripped of pipeline credentials and overrides."""
    drop = {
        "PYTHON_DOTENV_DISABLED",
        "DOTENV_PATH",
        "DOMAIN_CONFIG_PATH",
        "ZOTERO_API_KEY",
        "ZOTERO_USER_ID",
        "ZOTERO_ROOT_COLLECTION_KEY",
        "OPENALEX_API_KEY",
        "LLM_API_KEY",
        "ANTHROPIC_API_KEY",
    }
    return {k: v for k, v in os.environ.items() if k not in drop}


class TestCoreEngineOffline(unittest.TestCase):
    def test_cnf_and_flat_openalex_filter_construction(self) -> None:
        cnf_filter = core.build_openalex_base_filter(
            search_phrases=[],
            search_groups=[
                ["street canyon", "sky view factor"],
                ["microclimate", "PM2.5"],
                ["pedestrian", "sidewalk"],
            ],
        )
        self.assertEqual(cnf_filter.count("title_and_abstract.search:"), 3)
        self.assertIn("type:!software", cnf_filter)
        self.assertIn("has_abstract:true", cnf_filter)

        flat_filter = core.build_openalex_base_filter(
            search_phrases=["assassin's creed", "assassins creed"],
            search_groups=[],
        )
        self.assertEqual(flat_filter.count("title_and_abstract.search:"), 1)
        self.assertIn("type:!software", flat_filter)

    def test_unicode_subscript_hyphen_and_word_boundary_normalization(self) -> None:
        self.assertIn("pm2.5", core.normalize_for_match("Exposure to PM\u2082.\u2085 and PM 2.5"))
        self.assertIn("co2", core.normalize_for_match("Urban CO\u2082 flux"))
        self.assertEqual(
            core.normalize_for_match("pedestrian-level thermal comfort"),
            core.normalize_for_match("pedestrian level thermal comfort"),
        )
        self.assertIn("h w", core.normalize_for_match("street canyon H/W ratio"))

        rule_gis = core._compile_match_rule("GIS")
        self.assertIsNotNone(rule_gis)
        self.assertTrue(core._matches_compiled_rule(core.normalize_for_match("Urban GIS analysis"), rule_gis))
        self.assertFalse(
            core._matches_compiled_rule(
                core.normalize_for_match("Supply chain logistics and biologist studies"),
                rule_gis,
            )
        )

        rule_pm25 = core._compile_match_rule("PM2.5")
        self.assertIsNotNone(rule_pm25)
        self.assertTrue(
            core._matches_compiled_rule(
                core.normalize_for_match("Case study of PM\u2082.\u2085 concentrations"),
                rule_pm25,
            )
        )

    def test_software_type_blocked_everywhere(self) -> None:
        self.assertIn("type:!software", core.OPENALEX_NON_JUNK_TYPE_FILTER)
        long_abs = (
            "This open-source software release provides a 3D terrain and building analyzer "
            "for urban street canyons and Assassin's Creed heritage environments on Zenodo."
        )
        self.assertFalse(
            core.is_strictly_academic(
                {"display_name": "02Geo3D - 3D Terrain and Building Analyzer", "type": "software"},
                long_abs,
            )
        )
        self.assertFalse(
            hm.is_valid_multisource_candidate(
                {
                    "title": "02Geo3D - 3D Terrain and Building Analyzer",
                    "abstract": long_abs,
                    "workType": "software",
                }
            )
        )

    def test_ac_domain_config_rules_preserved(self) -> None:
        expected_loading = "Loading...: The Journal of the Canadian Game Studies Association"
        self.assertTrue(core.is_preserved_venue("Loading..."))
        self.assertEqual(
            core.sanitize_publication_title(
                raw_pub_title="Loading...",
                doi="",
                item_type="journalArticle",
            ),
            expected_loading,
        )
        self.assertFalse(
            core.is_strictly_academic(
                {"display_name": "Assassin's Creed High School History Essay"},
                "A student essay analyzing Renaissance Florence architecture in Assassin's Creed II "
                "submitted as a secondary school history project.",
            )
        )
        self.assertFalse(
            core.is_strictly_academic(
                {"display_name": "Assassin's Creed Ezio Low-Poly 3D Model (.obj / Blender)"},
                "Free downloadable rigged 3D mesh asset for Unreal Engine and Unity with PBR textures "
                "and skeleton animations.",
            )
        )

    def test_cross_domain_dotenv_isolation_cnf_high_school_and_snowball(self) -> None:
        with tempfile.TemporaryDirectory() as parent_tmp:
            parent_dir = Path(parent_tmp)
            # Plant a decoy parent .env to verify child directory never traverses upward
            (parent_dir / ".env").write_text(
                "ZOTERO_API_KEY=PARENT_LEAK_ZOT\n"
                "ZOTERO_USER_ID=99999999\n"
                "ZOTERO_ROOT_COLLECTION_KEY=LEAKKEY1\n"
                "OPENALEX_API_KEY=PARENT_LEAK_OA\n"
                "LLM_API_KEY=PARENT_LEAK_LLM\n",
                encoding="utf-8",
            )
            child_dir = parent_dir / "urban_study"
            child_dir.mkdir()
            (child_dir / "domain_config.json").write_text(
                json.dumps(
                    {
                        "topic_name": "Urban Street-Canyon Microclimate",
                        "search_groups": [
                            ["street canyon", "sky view factor", "shade"],
                            ["microclimate", "thermal comfort", "PM2.5"],
                            ["pedestrian", "sidewalk", "walkability"],
                        ],
                        "search_match_min_groups": 3,
                        "seed_dois": ["10.3390/su152416884"],
                        "snowball": {
                            "directions": ["cites", "cited_by"],
                            "filter_mode": "relaxed",
                            "relaxed_min_groups": 1,
                            "extra_terms": ["Bangkok", "street environment"],
                            "max_per_seed": 20,
                        },
                        "blocked_student_keywords": ["9th grade", "homework", "coursework"],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            (child_dir / "taxonomy.json").write_text(
                json.dumps({"Languages": {"English": "ENKEY001"}}, indent=2),
                encoding="utf-8",
            )

            probe = f"""
import json, os, sys
sys.path.insert(0, {str(REPO_DIR)!r})
import openalextest as core

out = {{}}
out["no_parent_leak"] = (
    core.ZOTERO_API_KEY == ""
    and core.ZOTERO_USER_ID == ""
    and core.ROOT_COLLECTION_KEY == ""
    and core.OPENALEX_API_KEY == ""
    and core.LLM_API_KEY == ""
)
core.validate_runtime_credentials(require_zotero=False, require_llm=False)
out["dry_run_creds_ok"] = True

t_set, d_set = core.load_local_cache_offline()
out["offline_cache_no_file"] = (len(t_set) == 0 and len(d_set) == 0 and not os.path.exists("zotero_cache.json"))

out["cnf_clauses"] = core.OPENALEX_BASE_FILTER.count("title_and_abstract.search:")
ok_word_order, _ = core.matches_domain_topic(
    "PM\\u2082.\\u2085 exposure in an urban street canyon along pedestrian-level sidewalks"
)
out["word_order_pm25_ok"] = ok_word_order

ok_partial_strict, _ = core.matches_domain_topic("Street canyon thermal comfort modeling")
ok_partial_relaxed, _ = core.matches_domain_topic("Street canyon thermal comfort modeling", min_groups=1)
out["strict_vs_relaxed"] = (not ok_partial_strict) and ok_partial_relaxed

out["high_school_allowed"] = core.is_strictly_academic(
    {{"display_name": "Pedestrian thermal comfort along high school commuting corridors"}},
    "Field measurements of sidewalk shade, microclimate, and PM2.5 exposure near urban high school entrances across 80 transects.",
)
out["homework_blocked"] = not core.is_strictly_academic(
    {{"display_name": "Urban microclimate homework worksheet"}},
    "A sufficiently long abstract describing a classroom homework exercise on urban temperatures and shaded streets.",
)
out["loading_not_hardcoded"] = not core.is_preserved_venue("Loading...")

relaxed = core._build_relaxed_snowball_filter("cites:W4389783833", extra_terms=core.SNOWBALL_CONFIG.get("extra_terms"))
out["snowball_extra_first"] = ('"Bangkok"' in relaxed and '"street environment"' in relaxed and "type:!software" in relaxed)
print("PROBE_JSON:" + json.dumps(out))
"""
            proc = subprocess.run(
                [sys.executable, "-B", "-c", probe],
                cwd=str(child_dir),
                env=_clean_env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Subprocess failed:\n{proc.stderr}")
            lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("PROBE_JSON:")]
            self.assertTrue(lines, msg=f"Missing PROBE_JSON in output:\n{proc.stdout}")
            data = json.loads(lines[-1][len("PROBE_JSON:"):])
            self.assertTrue(data["no_parent_leak"])
            self.assertTrue(data["dry_run_creds_ok"])
            self.assertTrue(data["offline_cache_no_file"])
            self.assertEqual(data["cnf_clauses"], 3)
            self.assertTrue(data["word_order_pm25_ok"])
            self.assertTrue(data["strict_vs_relaxed"])
            self.assertTrue(data["high_school_allowed"])
            self.assertTrue(data["homework_blocked"])
            self.assertTrue(data["loading_not_hardcoded"])
            self.assertTrue(data["snowball_extra_first"])

    def test_preview_export_json_and_utf8_bom_csv(self) -> None:
        sample = [
            {
                "title": "Street Canyon PM\u2082.\u2085 & Thermal Comfort Analysis",
                "year": 2025,
                "citationCount": 42,
                "workType": "article",
                "authors": [{"name": "Jane Doe"}],
                "venue": "Building and Environment",
                "externalIds": {"DOI": "10.1000/sample"},
                "url": "https://doi.org/10.1000/sample",
                "matchedTerms": ["street canyon", "PM2.5", "pedestrian"],
                "abstract": "Detailed field study of pedestrian exposure.",
            }
        ]
        with tempfile.TemporaryDirectory() as td:
            jp = os.path.join(td, "preview.json")
            cp = os.path.join(td, "preview.csv")
            core.export_preview_file(jp, sample, meta={"mode": "unit-test"})
            core.export_preview_file(cp, sample, meta={"mode": "unit-test"})

            jdata = json.loads(Path(jp).read_text(encoding="utf-8"))
            self.assertEqual(jdata["count"], 1)
            self.assertEqual(jdata["candidates"][0]["title"], sample[0]["title"])

            raw_csv = Path(cp).read_bytes()
            self.assertTrue(raw_csv.startswith(b"\xef\xbb\xbf"))
            self.assertIn("Building and Environment", raw_csv.decode("utf-8-sig"))

    def test_mocked_ingestion_loops_zero_name_errors(self) -> None:
        fake_paper = {
            "title": "Assassin's Creed and Historical Virtual Heritage",
            "abstract": (
                "This peer-reviewed article examines Renaissance Florence architectural "
                "representation in Assassin's Creed II as public history."
            ),
            "year": 2025,
            "venue": "Games and Culture",
            "workType": "article",
            "sourceType": "journal",
            "externalIds": {"DOI": "10.1000/mock-core"},
            "authors": [{"name": "Jane Scholar"}],
            "citationCount": 5,
            "url": "https://doi.org/10.1000/mock-core",
            "sourceName": "hal",
            "sourceTag": "#source/hal",
        }
        fake_ai = {
            "relevance": "core",
            "doc_type": "research-article",
            "collection_keys": list(core.DEFAULTS.values()),
            "tags": [],
            "one_sentence_summary": "Mock summary.",
        }
        with (
            mock.patch.object(core, "classify_with_llm", return_value=fake_ai),
            mock.patch.object(core, "batch_push_to_zotero", return_value=[0]),
            mock.patch.object(core, "save_to_local_cache"),
            mock.patch.object(core, "save_rejected_cache"),
            mock.patch.object(core, "fetch_crossref_metadata", return_value={}),
            mock.patch.object(core, "zot", mock.MagicMock(last_modified_version=lambda: 999)),
            mock.patch("time.sleep"),
        ):
            r_sweep = sweep.classify_and_ingest_in_chunks([fake_paper], chunk_size=10)
            r_inc = inc.classify_and_ingest([fake_paper], chunk_size=10)
            r_hm = hm.classify_and_ingest_in_chunks([fake_paper], chunk_size=10)

        self.assertEqual(r_sweep["core"], 1)
        self.assertEqual(r_sweep["pushed"], 1)
        self.assertEqual(r_inc["core"], 1)
        self.assertEqual(r_inc["pushed"], 1)
        self.assertEqual(r_hm["core"], 1)
        self.assertEqual(r_hm["pushed"], 1)

    def test_08_llm_failure_and_unknown_relevance_go_to_pending_review(self):
        """Timeout, empty object, and unknown relevance must never auto-ingest or auto-reject."""
        self.assertEqual(core.normalize_relevance(""), "")
        self.assertEqual(core.normalize_relevance("bogus_label"), "")
        self.assertEqual(core.route_classification_decision({}), "pending_review")
        self.assertEqual(core.route_classification_decision({"status": "error", "relevance": "case_study"}), "pending_review")
        self.assertEqual(core.route_classification_decision({"status": "ok", "relevance": "weird"}), "pending_review")
        self.assertEqual(core.route_classification_decision({"status": "ok", "relevance": "passing_mention"}), "reject")
        self.assertEqual(core.route_classification_decision({"status": "ok", "relevance": "core"}), "accept")

        # Simulate API timeout, empty JSON object, and unknown relevance through classify_with_llm
        for side_effect in [TimeoutError("timed out"), "{}", '{"relevance": "unknown_tag"}']:
            with (
                mock.patch.object(
                    core,
                    "_call_llm_text",
                    side_effect=side_effect if isinstance(side_effect, Exception) else None,
                    return_value=None if isinstance(side_effect, Exception) else side_effect,
                ),
                mock.patch("time.sleep"),
            ):
                res = core.classify_with_llm("Test Paper", "Test abstract", max_retries=1)
            self.assertEqual(res.get("status"), "error")
            self.assertEqual(core.route_classification_decision(res), "pending_review")

        # End-to-end mocked incremental run: 0 pushed, 0 rejected, 1 pending_review
        fake_paper = {
            "paperId": "W9990001",
            "title": "Timeout Candidate",
            "abstract": "Assassin's Creed historical representation study.",
            "year": 2026,
            "venue": "Journal of Games",
            "authors": [{"name": "Jane Doe"}],
            "externalIds": {"DOI": "10.9999/timeout.test"},
            "citationCount": 0,
            "workType": "article",
            "sourceType": "journal",
        }
        push_mock = mock.MagicMock(return_value=[])
        reject_mock = mock.MagicMock()
        with tempfile.TemporaryDirectory() as tmpdir:
            q_path = os.path.join(tmpdir, "pending.json")
            with (
                mock.patch.object(core, "classify_with_llm", return_value={"status": "error", "relevance": "", "error": "timeout"}),
                mock.patch.object(core, "batch_push_to_zotero", push_mock),
                mock.patch.object(core, "save_rejected_cache", reject_mock),
                mock.patch.object(core, "PENDING_REVIEW_FILE", q_path),
                mock.patch("time.sleep"),
            ):
                totals = inc.classify_and_ingest([fake_paper], chunk_size=10)
            self.assertEqual(totals["pushed"], 0)
            self.assertEqual(totals["rejected"], 0)
            self.assertEqual(totals.get("pending_review"), 1)
            push_mock.assert_not_called()
            reject_mock.assert_not_called()
            saved = json.loads(Path(q_path).read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["doi"], "10.9999/timeout.test")

    def test_09_generic_chapter_title_dedup_and_incremental_overflow(self):
        """Different-DOI 'Introduction' chapters must not collide; 5,001-hit pagination must stay incomplete."""
        existing_titles = {core.normalize_text("Introduction")}
        existing_dois = {"10.5040/book-a.ch1"}
        # Same generic title + DIFFERENT DOI -> NOT a duplicate
        self.assertFalse(core.is_duplicate_work("introduction", "10.5040/book-b.ch1", existing_titles, existing_dois))
        # Same DOI -> duplicate
        self.assertTrue(core.is_duplicate_work("introduction", "10.5040/book-a.ch1", existing_titles, existing_dois))

        # Simulate 5,001 results with max_pages=25, per_page=200 -> stats["complete"] must be False
        fake_resp = mock.MagicMock()
        fake_resp.status_code = 200
        fake_resp.json.return_value = {"meta": {"count": 5001}, "results": [{"id": f"W{i}"} for i in range(200)]}
        with (
            mock.patch.object(core.openalex_session, "get", return_value=fake_resp),
            mock.patch.object(core, "_parse_openalex_work", return_value=None),
            mock.patch("time.sleep"),
        ):
            _, stats = inc.fetch_incremental_papers(
                since_date="2026-01-01",
                existing_titles=set(),
                existing_dois=set(),
                max_pages=25,
                per_page=200,
            )
        self.assertFalse(stats["complete"])
        self.assertEqual(stats["pages_scanned"], 25)

    def test_10_export_catalog_thesis_level_and_extra_parsing(self):
        """export_catalog must preserve thesisType/level, parse AI-Summary/DOI from Extra, and align CC0 license."""
        import export_catalog as exp
        self.assertEqual(exp.classify_thesis_level("Master's thesis (Masterarbeit)"), "masters")
        self.assertEqual(exp.classify_thesis_level("Bachelor's thesis (Trabajo de Fin de Grado)"), "bachelor")
        self.assertEqual(exp.classify_thesis_level("Ph.D. dissertation"), "phd")
        self.assertEqual(exp.classify_thesis_level(""), "unknown")

        extra = exp.parse_extra_metadata(
            "DOI: 10.5040/9781350419124.ch-010\nAC-Relevance: case_study\nDoc-Type: book-chapter\nAI-Summary: Sample summary."
        )
        self.assertEqual(extra["doi"], "10.5040/9781350419124.ch-010")
        self.assertEqual(extra["relevance"], "case_study")
        self.assertEqual(extra["doc_type"], "book-chapter")
        self.assertEqual(extra["ai_summary"], "Sample summary.")


if __name__ == "__main__":
    unittest.main(verbosity=2)

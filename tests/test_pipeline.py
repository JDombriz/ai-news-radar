"""Unit tests for AI & WIRED News Radar validation, site generation, and template invariants."""

from __future__ import annotations

import copy
import json
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_site  # noqa: E402
import validate_digest  # noqa: E402


class TestValidateDigest(unittest.TestCase):
    def _load_daily(self, name: str = "2026-12-22.json") -> dict:
        return json.loads((REPO_ROOT / "docs" / "data" / "daily" / name).read_text(encoding="utf-8"))

    def test_existing_editions_pass_validation(self) -> None:
        for rel in ("docs/data/daily/2026-12-18.json", "docs/data/daily/2026-12-22.json", "docs/data/weekly/2026-W52.json"):
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), f"Missing edition: {rel}")
            data = json.loads(p.read_text(encoding="utf-8"))
            errs = validate_digest.validate_digest(data)
            self.assertEqual(errs, [], f"{rel} failed validation: {errs}")

    def test_rejects_blocked_homepage_url(self) -> None:
        data = self._load_daily()
        data["items"][0]["url"] = "https://www.theverge.com/ai-artificial-intelligence"
        errs = validate_digest.validate_digest(data)
        self.assertTrue(any("portada o índice" in e for e in errs), errs)

    def test_rejects_paywalled_without_distinct_open_source(self) -> None:
        data = self._load_daily()
        data["items"][0]["paywalled"] = True
        data["items"][0]["url"] = "https://www.wired.com/story/example-test-piece/"
        data["items"][0]["openSources"] = []
        errs = validate_digest.validate_digest(data)
        self.assertTrue(any("paywalled" in e for e in errs), errs)

    def test_rejects_mismatched_sources_status_count(self) -> None:
        data = self._load_daily()
        for st in data["meta"]["sourcesStatus"]:
            if st["status"] == "active":
                st["itemCount"] += 1
                break
        errs = validate_digest.validate_digest(data)
        self.assertTrue(any("no coincide" in e for e in errs), errs)

    def test_rejects_duplicate_url(self) -> None:
        data = self._load_daily()
        dup = copy.deepcopy(data["items"][0])
        dup["id"] = "duplicate-item-id"
        data["items"].append(dup)
        errs = validate_digest.validate_digest(data)
        self.assertTrue(any("url duplicada" in e for e in errs), errs)


class TestBuildSite(unittest.TestCase):
    def test_rebuild_index_outputs_all_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_repo = Path(td)
            daily = tmp_repo / "docs" / "data" / "daily"
            weekly = tmp_repo / "docs" / "data" / "weekly"
            daily.mkdir(parents=True)
            weekly.mkdir(parents=True)
            for name in ("2026-12-18.json", "2026-12-22.json"):
                (daily / name).write_text((REPO_ROOT / "docs" / "data" / "daily" / name).read_text(encoding="utf-8"), encoding="utf-8")
            (weekly / "2026-W52.json").write_text((REPO_ROOT / "docs" / "data" / "weekly" / "2026-W52.json").read_text(encoding="utf-8"), encoding="utf-8")

            rc = build_site.cmd_rebuild_index(tmp_repo)
            self.assertEqual(rc, 0)

            idx = json.loads((tmp_repo / "docs" / "data" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx["daily"]), 2)
            self.assertEqual(len(idx["weekly"]), 1)
            self.assertEqual(idx["latestWeekly"], "2026-W52")

            rss_root = ET.fromstring((tmp_repo / "docs" / "data" / "feed.xml").read_text(encoding="utf-8"))
            self.assertEqual(rss_root.tag, "rss")
            self.assertGreaterEqual(len(rss_root.findall("./channel/item")), 20)

            search_idx = json.loads((tmp_repo / "docs" / "data" / "search-index.json").read_text(encoding="utf-8"))
            self.assertEqual(search_idx["editionsCount"], 2)
            self.assertEqual(search_idx["totalItems"], len(search_idx["items"]))
            self.assertEqual(search_idx["totalItems"], 32)

            trends = json.loads((tmp_repo / "docs" / "data" / "trends.json").read_text(encoding="utf-8"))
            self.assertEqual(trends["editionsCount"], 2)
            self.assertEqual(trends["totalItems"], 32)
            self.assertTrue(len(trends["topTags"]) > 0)
            self.assertTrue(len(trends["emergingTags"]) > 0)
            self.assertTrue(all(tg["isNewInLatest"] for tg in trends["emergingTags"]))

    def test_truncate_respects_word_boundaries(self) -> None:
        sample = "Anthropic Claude Opus 5.6 y Sonnet 5.6: nuevo techo en el Artificial Analysis Intelligence Index"
        out = build_site._truncate(sample, 68)
        self.assertTrue(out.endswith("…"))
        self.assertNotIn("….", out)
        # Ensure we didn't slice mid-word (last token before … must appear verbatim in sample)
        last_word = out[:-1].split()[-1]
        self.assertIn(last_word, sample.split())

    def test_build_weekly_produces_valid_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "2026-W52.json"
            rc = build_site.cmd_build_weekly(
                REPO_ROOT / "docs" / "data" / "daily",
                "2026-12-16",
                "2026-12-22",
                "2026-W52",
                out_file,
                max_items=12,
            )
            self.assertEqual(rc, 0)
            payload = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["editionType"], "weekly")
            self.assertEqual(payload["meta"]["title"], "AI & WIRED News Radar")
            for trend in payload["meta"]["weeklyHighlights"]["dominantTrends"]:
                self.assertNotIn("….", trend["summary"])
            self.assertLessEqual(len(payload["items"]), 12)
            errs = validate_digest.validate_digest(payload)
            self.assertEqual(errs, [], errs)

    def test_build_weekly_includes_active_supplemental_sources_in_status(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            daily_dir = Path(td) / "daily"
            daily_dir.mkdir(parents=True)
            sample = json.loads((REPO_ROOT / "docs" / "data" / "daily" / "2027-01-01.json").read_text(encoding="utf-8"))
            (daily_dir / "2027-01-01.json").write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
            out_file = Path(td) / "2027-W01.json"

            rc = build_site.cmd_build_weekly(
                daily_dir, "2026-12-26", "2027-01-01", "2027-W01", out_file, max_items=14
            )
            self.assertEqual(rc, 0)
            payload = json.loads(out_file.read_text(encoding="utf-8"))
            by_name = {s["name"]: s for s in payload["meta"]["sourcesStatus"]}
            self.assertIn("TechCrunch AI", by_name)
            self.assertEqual(by_name["TechCrunch AI"]["status"], "active")
            tc_count = sum(1 for it in payload["items"] if it["source"] == "TechCrunch AI")
            self.assertEqual(by_name["TechCrunch AI"]["itemCount"], tc_count)
            self.assertGreater(tc_count, 0)
            errs = validate_digest.validate_digest(payload)
            self.assertEqual(errs, [], errs)

    def test_build_artifact_escapes_script_close_and_sets_title(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            data = json.loads((REPO_ROOT / "docs" / "data" / "daily" / "2026-12-22.json").read_text(encoding="utf-8"))
            data["items"][0]["summary"] = "Prueba segura </script><script>alert(1)</script> en el resumen editorial."
            data_path = Path(td) / "in.json"
            out_path = Path(td) / "out.html"
            data_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

            rc = build_site.cmd_build_artifact(data_path, REPO_ROOT / "assets" / "template.html", out_path)
            self.assertEqual(rc, 0)
            html = out_path.read_text(encoding="utf-8")
            self.assertNotIn("</script><script>alert(1)</script>", html)
            self.assertIn("<\\/script>", html)
            self.assertIn("<title>AI & WIRED News Radar | 22 de diciembre de 2026</title>", html)


class TestTemplateInvariants(unittest.TestCase):
    def test_docs_index_and_template_match_without_root_vars(self) -> None:
        docs_html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        tpl_html = (REPO_ROOT / "assets" / "template.html").read_text(encoding="utf-8")
        self.assertEqual(docs_html, tpl_html, "docs/index.html and assets/template.html are out of sync")
        self.assertNotIn(":root", docs_html, "Template must not define :root CSS variables")
        self.assertNotIn("=== ITERATION 2 POLISH ===", docs_html, "Consolidated template should drop legacy override banner")
        # Fonts must only be loaded in Pages mode, never inside setupTheme()
        setup_theme_block = docs_html.split("function setupTheme()", 1)[1].split("function applyStandaloneTheme", 1)[0]
        self.assertNotIn("ensureEditorialFonts", setup_theme_block)
        self.assertIn('if (appState.isStandaloneTheme) ensureEditorialFonts();', docs_html)
        # highlightText must split raw text before escaping HTML entities
        hl_block = docs_html.split("function highlightText(raw)", 1)[1].split("function renderCategoryLegendHtml", 1)[0]
        self.assertIn("str.split(re)", hl_block)
        # Modern 2026-2027 model families must appear in cross-radar chips
        for fam in ('"gpt-6"', '"grok"', '"kimi"', '"gpt-5.6"'):
            self.assertIn(fam, docs_html, f"Missing modern cross-radar family {fam}")
        for req_id in (
            'id="reader-drawer"',
            'id="modal-watchlist"',
            'id="audio-player-bar"',
            'id="btn-toggle-hide-top3"',
            'id="btn-my-radar"',
            'id="btn-toggle-filters"',
            'id="filters-secondary"',
            'id="drawer-note"',
        ):
            self.assertIn(req_id, docs_html, f"Missing required v3 element: {req_id}")
        self.assertTrue((REPO_ROOT / "docs" / "manifest.webmanifest").exists())
        self.assertTrue((REPO_ROOT / "docs" / "assets" / "icon-192.png").exists())
        self.assertTrue((REPO_ROOT / "docs" / "assets" / "icon-512.png").exists())
        # Hybrid story media invariants: SVG fallback + strict remote https loading only in Pages mode
        for token in ("buildEditorialCoverSvg", "story-media-img", 'referrerpolicy="no-referrer"'):
            self.assertIn(token, docs_html, f"Missing media token: {token}")
        media_fn = docs_html.split("function renderStoryMediaHtml(item, variant)", 1)[1].split("function highlightText", 1)[0]
        self.assertIn('appState.mode === "pages"', media_fn)

    def test_og_card_png_dimensions(self) -> None:
        og_path = REPO_ROOT / "docs" / "assets" / "og-card.png"
        self.assertTrue(og_path.exists(), "Missing docs/assets/og-card.png")
        header = og_path.read_bytes()[:24]
        self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n", "og-card.png is not a valid PNG")
        self.assertEqual(header[12:16], b"IHDR", "og-card.png missing IHDR chunk")
        width, height = struct.unpack(">II", header[16:24])
        self.assertEqual((width, height), (1200, 630), f"Unexpected og-card.png size: {(width, height)}")

    def test_v5_preview_invariants(self) -> None:
        v5_dir = REPO_ROOT / "docs" / "v5"
        html_path = v5_dir / "index.html"
        css_path = v5_dir / "styles.css"
        js_path = v5_dir / "app.js"
        for p in (html_path, css_path, js_path):
            self.assertTrue(p.exists(), f"Missing v5 preview file: {p}")
        html = html_path.read_text(encoding="utf-8")
        css = css_path.read_text(encoding="utf-8")
        js = js_path.read_text(encoding="utf-8")
        first_tab_idx = html.find('class="suite-tab')
        self.assertGreater(first_tab_idx, 0, "Missing .suite-tab in v5 index.html")
        first_tab_chunk = html[first_tab_idx : first_tab_idx + 120]
        self.assertIn(">Hub<", first_tab_chunk, "Hub must be the first .suite-tab in v5 index.html")
        self.assertIn("ai-radar-suite-theme", html)
        self.assertIn("ai-radar-suite-theme", js)
        self.assertIn("☀", html)
        self.assertIn("☀", js)
        self.assertIn("☾", js)
        self.assertIn("--accent: #E86A58", css)
        self.assertIn("initSuitePulse", js)
        self.assertIn('referrerpolicy="no-referrer"', js)


if __name__ == "__main__":
    unittest.main()

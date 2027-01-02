"""Unit tests for scripts/generate_daily.py (offline, fixture-based)."""

from __future__ import annotations

import datetime as dt
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import generate_daily  # noqa: E402
import validate_digest  # noqa: E402


RSS_SAMPLE = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Example AI Feed</title>
    <item>
      <title>OpenAI launches faster reasoning model for developers</title>
      <link>https://techcrunch.com/2026/12/29/openai-faster-reasoning-model/</link>
      <pubDate>Tue, 29 Dec 2026 07:00:00 GMT</pubDate>
      <description><![CDATA[<p>OpenAI announced a <b>faster</b> reasoning model with lower API latency and improved tool calling.</p>]]></description>
    </item>
    <item>
      <title>Old article outside freshness window</title>
      <link>https://techcrunch.com/2026/12/01/old-story/</link>
      <pubDate>Tue, 01 Dec 2026 07:00:00 GMT</pubDate>
      <description>Too old to include.</description>
    </item>
  </channel>
</rss>
"""

ATOM_SAMPLE = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Simon Willison's Weblog</title>
  <entry>
    <title>Running local coding agents with structured tool schemas</title>
    <link rel="alternate" href="https://simonwillison.net/2026/Dec/29/local-coding-agents/" />
    <published>2026-12-29T06:30:00Z</published>
    <summary>Notes on designing compact JSON tool schemas for local language models.</summary>
  </entry>
</feed>
"""

HF_PAPERS_SAMPLE = json.dumps([
    {
        "title": "Sparse Attention Routing for Long-Context Reasoning",
        "summary": "We propose a sparse routing mechanism that reduces KV cache memory by 45% across long-context evaluations.",
        "publishedAt": "2026-12-29T02:00:00.000Z",
        "paper": {"id": "2612.99999", "upvotes": 42},
    },
    {
        "title": "Compact Distillation for Edge Speech Models",
        "summary": "A lightweight distillation pipeline targeting offline voice transcription on mobile hardware.",
        "publishedAt": "2026-12-28T18:00:00.000Z",
        "paper": {"id": "2612.88888", "upvotes": 18},
    },
]).encode("utf-8")


class TestGenerateDailyParsers(unittest.TestCase):
    def test_parse_rss_feed(self) -> None:
        items = generate_daily.parse_feed_xml(RSS_SAMPLE, "TechCrunch AI")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["date"], "2026-12-29")
        self.assertEqual(items[0]["url"], "https://techcrunch.com/2026/12/29/openai-faster-reasoning-model/")
        self.assertNotIn("<p>", items[0]["snippet"])
        self.assertFalse(items[0]["paywalled"])

    def test_parse_atom_feed(self) -> None:
        items = generate_daily.parse_feed_xml(ATOM_SAMPLE, "Simon Willison’s Weblog")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["date"], "2026-12-29")
        self.assertEqual(items[0]["url"], "https://simonwillison.net/2026/Dec/29/local-coding-agents/")

    def test_parse_hf_daily_papers(self) -> None:
        items = generate_daily.parse_hf_daily_papers(HF_PAPERS_SAMPLE, "Hugging Face Blog y Daily Papers")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://huggingface.co/papers/2612.99999")
        self.assertEqual(items[0]["upvotes"], 42)


class TestGenerateDailyFilteringAndAssembly(unittest.TestCase):
    def setUp(self) -> None:
        self.meta_date = dt.date(2026, 12, 29)

    def test_filters_dates_history_and_paywall_rules(self) -> None:
        raw_by_source = {
            "WIRED": [
                {
                    "title": "OpenAI launches faster reasoning model for developers",
                    "url": "https://www.wired.com/story/openai-faster-reasoning-model/",
                    "date": "2026-12-29",
                    "snippet": "Exclusive report on OpenAI's new reasoning release.",
                    "source": "WIRED",
                    "urlSource": "direct",
                    "paywalled": True,
                },
                {
                    "title": "Unmatched paywalled exclusive about quantum battery startups",
                    "url": "https://www.wired.com/story/quantum-battery-startups/",
                    "date": "2026-12-29",
                    "snippet": "No open source covers this story.",
                    "source": "WIRED",
                    "urlSource": "direct",
                    "paywalled": True,
                },
            ],
            "TechCrunch AI": generate_daily.parse_feed_xml(RSS_SAMPLE, "TechCrunch AI"),
            "Simon Willison’s Weblog": [
                *generate_daily.parse_feed_xml(ATOM_SAMPLE, "Simon Willison’s Weblog"),
                {
                    "title": "Already published yesterday story",
                    "url": "https://simonwillison.net/2026/Dec/28/already-seen/",
                    "date": "2026-12-28",
                    "snippet": "Should be skipped because URL is in history.",
                    "source": "Simon Willison’s Weblog",
                    "urlSource": "direct",
                    "paywalled": False,
                },
            ],
            "Hugging Face Blog y Daily Papers": generate_daily.parse_hf_daily_papers(
                HF_PAPERS_SAMPLE, "Hugging Face Blog y Daily Papers"
            ),
        }
        history_urls = {validate_digest.normalize_url("https://simonwillison.net/2026/Dec/28/already-seen/")}
        history_titles: list[tuple[set[str], str]] = []

        selected, notes = generate_daily.filter_and_select_candidates(
            raw_by_source,
            {},
            self.meta_date,
            history_urls,
            history_titles,
            max_items=10,
        )

        urls = {c["url"] for c in selected}
        # Unmatched paywalled story must be dropped
        self.assertNotIn("https://www.wired.com/story/quantum-battery-startups/", urls)
        # Historical URL must be skipped
        self.assertNotIn("https://simonwillison.net/2026/Dec/28/already-seen/", urls)
        # Old article outside freshness window must be skipped
        self.assertNotIn("https://techcrunch.com/2026/12/01/old-story/", urls)
        # Matched WIRED paywalled story must carry an openSources entry from TechCrunch AI
        wired_matches = [c for c in selected if c["source"] == "WIRED"]
        if wired_matches:
            self.assertTrue(len(wired_matches[0]["openSources"]) >= 1)
            self.assertEqual(
                wired_matches[0]["openSources"][0]["url"],
                "https://techcrunch.com/2026/12/29/openai-faster-reasoning-model/",
            )
        self.assertEqual(notes["WIRED"]["omittedPaywall"], 1)

    def test_assemble_digest_with_mock_llm_passes_validation(self) -> None:
        raw_by_source = {
            "Simon Willison’s Weblog": generate_daily.parse_feed_xml(ATOM_SAMPLE, "Simon Willison’s Weblog"),
            "Hugging Face Blog y Daily Papers": generate_daily.parse_hf_daily_papers(
                HF_PAPERS_SAMPLE, "Hugging Face Blog y Daily Papers"
            ),
            "TechCrunch AI": [generate_daily.parse_feed_xml(RSS_SAMPLE, "TechCrunch AI")[0]],
        }
        selected, notes = generate_daily.filter_and_select_candidates(
            raw_by_source, {}, self.meta_date, set(), [], max_items=10
        )
        curated = {
            "c1": {
                "candidate_id": "c1",
                "title": "Agentes locales de programación con esquemas estructurados",
                "category": "Agentes y Producto",
                "impact": "Medio",
                "summary": "Simon Willison detalla cómo diseñar esquemas JSON compactos para mejorar la fiabilidad de agentes locales de código.",
                "whyItMatters": "Reduce errores de invocación de herramientas en modelos ejecutados en local.",
                "tags": ["Agentes", "JSON Schema", "Modelos locales"],
                # Intento deliberado de sobrescribir URL: debe ignorarse por el blindaje post-LLM
                "url": "https://evil.example/fake",
            }
        }
        digest = generate_daily.assemble_digest(
            selected,
            notes,
            curated,
            "Avances en agentes locales, atención dispersa y modelos de razonamiento.",
            ["c1", "c2"],
            self.meta_date,
            [],
        )
        # Verificar que la URL no fue alterada por el LLM
        self.assertNotIn("evil.example", json.dumps(digest))
        verified = {validate_digest.normalize_url(u) for u in generate_daily.collect_verified_urls(digest)}
        errs = validate_digest.validate_digest(digest, verified_urls=verified)
        self.assertEqual(errs, [], errs)

    def test_assemble_digest_deterministic_fallback_passes_validation(self) -> None:
        raw_by_source = {
            "Simon Willison’s Weblog": generate_daily.parse_feed_xml(ATOM_SAMPLE, "Simon Willison’s Weblog"),
            "Hugging Face Blog y Daily Papers": generate_daily.parse_hf_daily_papers(
                HF_PAPERS_SAMPLE, "Hugging Face Blog y Daily Papers"
            ),
        }
        selected, notes = generate_daily.filter_and_select_candidates(
            raw_by_source, {}, self.meta_date, set(), [], max_items=10
        )
        digest = generate_daily.assemble_digest(
            selected, notes, {}, "", [], self.meta_date, []
        )
        verified = {validate_digest.normalize_url(u) for u in generate_daily.collect_verified_urls(digest)}
        errs = validate_digest.validate_digest(digest, verified_urls=verified)
        self.assertEqual(errs, [], errs)


class TestGenerateDailyLLM(unittest.TestCase):
    def test_call_llm_json_uses_gemini_free_tier_without_temperature(self) -> None:
        from unittest.mock import patch

        captured: list[tuple[str, dict, dict]] = []

        def fake_post(url: str, headers: dict, body: dict, timeout: int = 45) -> dict:
            captured.append((url, headers, body))
            return {
                "candidates": [
                    {"content": {"parts": [{"text": '{"items": [{"candidate_id": "c1"}]}'}]}}
                ]
            }

        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": ""}, clear=False),
            patch.object(generate_daily, "_post_json", side_effect=fake_post),
        ):
            parsed, provider = generate_daily.call_llm_json("prompt", "system")

        self.assertEqual(provider, "gemini:gemini-3.5-flash-lite")
        self.assertEqual(parsed, {"items": [{"candidate_id": "c1"}]})
        self.assertEqual(len(captured), 1)
        self.assertIn("gemini-3.5-flash-lite:generateContent", captured[0][0])
        self.assertNotIn("?key=", captured[0][0])
        self.assertEqual(captured[0][1].get("x-goog-api-key"), "test-key")
        gen_cfg = captured[0][2]["generationConfig"]
        self.assertEqual(gen_cfg, {"responseMimeType": "application/json"})
        self.assertNotIn("temperature", gen_cfg)

    def test_call_llm_json_falls_back_to_next_gemini_model(self) -> None:
        from unittest.mock import patch

        calls: list[str] = []

        def fake_post(url: str, headers: dict, body: dict, timeout: int = 45) -> dict:
            calls.append(url)
            if "gemini-3.5-flash-lite" in url:
                raise RuntimeError("HTTP 500: server error")
            return {
                "candidates": [
                    {"content": {"parts": [{"text": '{"ok": true}'}]}}
                ]
            }

        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": ""}, clear=False),
            patch.object(generate_daily, "LLM_RETRY_DELAY_SEC", 0),
            patch.object(generate_daily, "_post_json", side_effect=fake_post),
        ):
            parsed, provider = generate_daily.call_llm_json("prompt", "system")

        self.assertEqual(provider, "gemini:gemini-3.8-flash")
        self.assertEqual(parsed, {"ok": True})
        self.assertEqual(len(calls), 2)

    def test_call_llm_json_requires_gemini_key_and_never_uses_github_models(self) -> None:
        from unittest.mock import patch

        with (
            patch.dict("os.environ", {"GEMINI_API_KEY": "", "GITHUB_TOKEN": "ghp_ignored"}, clear=False),
            patch.object(generate_daily, "_post_json") as mock_post,
        ):
            with self.assertRaises(RuntimeError) as ctx:
                generate_daily.call_llm_json("prompt", "system")

        self.assertIn("GEMINI_API_KEY", str(ctx.exception))
        mock_post.assert_not_called()

    def test_main_require_llm_aborts_without_writing_file(self) -> None:
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = Path(tmpdir)
            raw_sample = generate_daily.parse_feed_xml(ATOM_SAMPLE, "Simon Willison’s Weblog")

            def fake_fetch(cfg: dict) -> tuple[list[dict], str | None]:
                if cfg["name"] == "Simon Willison’s Weblog":
                    return raw_sample, None
                return [], None

            with (
                patch.object(generate_daily, "fetch_source", side_effect=fake_fetch),
                patch.object(
                    generate_daily,
                    "curate_with_llm",
                    return_value=({}, "", [], "deterministic-fallback"),
                ),
                patch.object(
                    sys,
                    "argv",
                    [
                        "generate_daily.py",
                        "--repo-dir",
                        str(repo_dir),
                        "--date",
                        "2026-12-29",
                        "--require-llm",
                    ],
                ),
            ):
                rc = generate_daily.main()

            self.assertEqual(rc, 1)
            self.assertFalse((repo_dir / "docs" / "data" / "daily" / "2026-12-29.json").exists())


class TestSourceConfiguration(unittest.TestCase):
    def test_configured_and_supplemental_sources_are_unique_and_updated(self) -> None:
        all_sources = generate_daily.CONFIGURED_SOURCES + generate_daily.SUPPLEMENTAL_SOURCES
        names = [s["name"] for s in all_sources]
        self.assertEqual(len(names), len(set(names)), f"Duplicate source names: {names}")

        by_name = {s["name"]: s for s in generate_daily.CONFIGURED_SOURCES}
        self.assertIn("Google DeepMind (Blog Oficial)", by_name)
        self.assertIn("Import AI (Jack Clark)", by_name)
        self.assertEqual(by_name["Import AI (Jack Clark)"]["urls"], ["https://jack-clark.net/feed/"])

        all_urls = [
            u
            for s in all_sources
            for u in (s.get("urls", []) + s.get("fallback_urls", []))
        ]
        self.assertNotIn("https://www.deeplearning.ai/the-batch/feed/", all_urls)
        self.assertNotIn("https://venturebeat.com/category/ai/feed/", all_urls)
        self.assertNotIn("bot", generate_daily.USER_AGENT.lower())

    def test_fetch_source_does_not_fallback_when_primary_feed_has_only_non_ai_items(self) -> None:
        from unittest.mock import patch

        non_ai_rss = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>General News</title>
    <item>
      <title>Local weather forecast stays sunny this week</title>
      <link>https://example.com/2026/12/29/weather/</link>
      <pubDate>Tue, 29 Dec 2026 07:00:00 GMT</pubDate>
      <description>Clear skies expected across the coast.</description>
    </item>
  </channel>
</rss>
"""
        called_urls: list[str] = []

        def fake_fetch(url: str, timeout: int = 15) -> bytes:
            called_urls.append(url)
            if url == "https://primary.example/feed":
                return non_ai_rss
            raise AssertionError(f"Fallback URL should not be called: {url}")

        cfg = {
            "name": "Example Filtered",
            "cadence": "daily",
            "kind": "rss",
            "urls": ["https://primary.example/feed"],
            "fallback_urls": ["https://fallback.example/feed"],
            "filter_ai_keywords": True,
            "paywalled": False,
        }
        with patch.object(generate_daily, "fetch_url_bytes", side_effect=fake_fetch):
            entries, err = generate_daily.fetch_source(cfg)

        self.assertEqual(called_urls, ["https://primary.example/feed"])
        self.assertEqual(entries, [])
        self.assertIsNone(err)


class TestAuditHardening(unittest.TestCase):
    def test_require_llm_aborts_when_majority_uncurated(self) -> None:
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = Path(tmpdir)
            raw_items = [
                {
                    "title": f"Distinct story number {i} about cloud chips",
                    "url": f"https://simonwillison.net/2026/Dec/29/story-{i}/",
                    "date": "2026-12-29",
                    "snippet": f"Details about cloud chip story {i}.",
                    "source": "Simon Willison’s Weblog",
                    "urlSource": "direct",
                    "paywalled": False,
                }
                for i in range(1, 5)
            ]
            # Use completely distinct titles so internal Jaccard dedup keeps all 4
            raw_items[0]["title"] = "Anthropic expands safety evaluations for frontier agents"
            raw_items[1]["title"] = "NVIDIA unveils Rubin memory roadmap for hyperscalers"
            raw_items[2]["title"] = "Mozilla ships WebAssembly sandbox runtime updates"
            raw_items[3]["title"] = "European Parliament reviews open-weights compliance rules"

            partial_curated = {
                "c1": {
                    "candidate_id": "c1",
                    "title": "Anthropic amplía evaluaciones de seguridad para agentes",
                    "category": "Seguridad y Regulación",
                    "impact": "Alto",
                    "summary": "Anthropic ha ampliado sus evaluaciones técnicas de seguridad centradas en agentes frontera y control operativo.",
                    "whyItMatters": "Refuerza los estándares de auditoría antes de desplegar agentes autónomos.",
                    "tags": ["Anthropic", "Seguridad", "Agentes"],
                }
            }

            def fake_fetch(cfg: dict) -> tuple[list[dict], str | None]:
                return (raw_items, None) if cfg["name"] == "Simon Willison’s Weblog" else ([], None)

            with (
                patch.object(generate_daily, "fetch_source", side_effect=fake_fetch),
                patch.object(
                    generate_daily,
                    "curate_with_llm",
                    return_value=(partial_curated, "Resumen", ["c1"], "gemini:gemini-3.5-flash-lite"),
                ),
                patch.object(
                    sys,
                    "argv",
                    ["generate_daily.py", "--repo-dir", str(repo_dir), "--date", "2026-12-29", "--require-llm"],
                ),
            ):
                rc = generate_daily.main()

            self.assertEqual(rc, 1)
            self.assertFalse((repo_dir / "docs" / "data" / "daily" / "2026-12-29.json").exists())

    def test_require_llm_drops_minor_uncurated_items_and_writes_spanish_only(self) -> None:
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            repo_dir = Path(tmpdir)
            raw_items = [
                {
                    "title": "Anthropic expands safety evaluations for frontier agents",
                    "url": "https://simonwillison.net/2026/Dec/29/anthropic-safety/",
                    "date": "2026-12-29",
                    "snippet": "Anthropic details updated agent safety testing.",
                    "source": "Simon Willison’s Weblog",
                    "urlSource": "direct",
                    "paywalled": False,
                },
                {
                    "title": "NVIDIA unveils Rubin memory roadmap for hyperscalers",
                    "url": "https://simonwillison.net/2026/Dec/29/nvidia-rubin/",
                    "date": "2026-12-29",
                    "snippet": "NVIDIA outlines Rubin HBM architecture.",
                    "source": "Simon Willison’s Weblog",
                    "urlSource": "direct",
                    "paywalled": False,
                },
                {
                    "title": "Mozilla ships WebAssembly sandbox runtime updates",
                    "url": "https://simonwillison.net/2026/Dec/29/mozilla-wasm/",
                    "date": "2026-12-29",
                    "snippet": "Mozilla improves WASM sandboxing performance.",
                    "source": "Simon Willison’s Weblog",
                    "urlSource": "direct",
                    "paywalled": False,
                },
            ]
            partial_curated = {
                "c1": {
                    "candidate_id": "c1",
                    "title": "Anthropic amplía evaluaciones de seguridad para agentes",
                    "category": "Seguridad y Regulación",
                    "impact": "Alto",
                    "summary": "Anthropic ha ampliado sus evaluaciones técnicas de seguridad centradas en agentes frontera y control operativo.",
                    "whyItMatters": "Refuerza los estándares de auditoría antes de desplegar agentes autónomos.",
                    "tags": ["Anthropic", "Seguridad", "Agentes"],
                },
                "c2": {
                    "candidate_id": "c2",
                    "title": "NVIDIA detalla la hoja de ruta de memoria Rubin",
                    "category": "Hardware y Negocio",
                    "impact": "Medio",
                    "summary": "NVIDIA presentó su nueva hoja de ruta de memoria HBM para centros de datos de próxima generación y cargas de inferencia.",
                    "whyItMatters": "Anticipa la evolución de costes y capacidad en infraestructura de IA.",
                    "tags": ["NVIDIA", "Rubin", "HBM"],
                },
            }

            def fake_fetch(cfg: dict) -> tuple[list[dict], str | None]:
                return (raw_items, None) if cfg["name"] == "Simon Willison’s Weblog" else ([], None)

            with (
                patch.object(generate_daily, "fetch_source", side_effect=fake_fetch),
                patch.object(
                    generate_daily,
                    "curate_with_llm",
                    return_value=(partial_curated, "Resumen del día.", ["c1", "c2"], "gemini:gemini-3.5-flash-lite"),
                ),
                patch.object(
                    sys,
                    "argv",
                    ["generate_daily.py", "--repo-dir", str(repo_dir), "--date", "2026-12-29", "--require-llm"],
                ),
            ):
                rc = generate_daily.main()

            self.assertEqual(rc, 0)
            out_path = repo_dir / "docs" / "data" / "daily" / "2026-12-29.json"
            self.assertTrue(out_path.exists())
            data = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(len(data["items"]), 2)
            self.assertNotIn("mozilla-wasm", json.dumps(data))

    def test_paywall_matches_via_snippet_without_false_positives(self) -> None:
        raw_by_source = {
            "WIRED": [
                {
                    "title": "Inside Silicon Valley's Secret Fight Over Frontier Chips",
                    "url": "https://www.wired.com/story/secret-fight-frontier-chips/",
                    "date": "2026-12-29",
                    "snippet": "Broadcom, Anthropic and TSMC negotiate 160 billion custom ASIC rent deals for training clusters.",
                    "source": "WIRED",
                    "urlSource": "direct",
                    "paywalled": True,
                },
                {
                    "title": "A Totally Unrelated AI Essay About Robotics Ethics",
                    "url": "https://www.wired.com/story/unrelated-robotics-ethics/",
                    "date": "2026-12-29",
                    "snippet": "Philosophers debate household robot etiquette and domestic privacy in Tokyo apartments.",
                    "source": "WIRED",
                    "urlSource": "direct",
                    "paywalled": True,
                },
            ],
            "TechCrunch AI": [
                {
                    "title": "Anthropic signs massive Broadcom custom ASIC agreement",
                    "url": "https://techcrunch.com/2026/12/29/anthropic-broadcom-asic/",
                    "date": "2026-12-29",
                    "snippet": "TSMC will fabricate custom ASIC chips under a 160 billion deal covering Anthropic training clusters.",
                    "source": "TechCrunch AI",
                    "urlSource": "direct",
                    "paywalled": False,
                }
            ],
        }
        selected, notes = generate_daily.filter_and_select_candidates(
            raw_by_source, {}, dt.date(2026, 12, 29), set(), [], max_items=10
        )
        wired = [c for c in selected if c["source"] == "WIRED"]
        self.assertEqual(len(wired), 1)
        self.assertEqual(wired[0]["url"], "https://www.wired.com/story/secret-fight-frontier-chips/")
        self.assertEqual(wired[0]["openSources"][0]["url"], "https://techcrunch.com/2026/12/29/anthropic-broadcom-asic/")
        self.assertEqual(notes["WIRED"]["omittedPaywall"], 1)


class TestGenerateDailyImages(unittest.TestCase):
    def test_extracts_media_content_thumbnail_enclosure_and_inline_img(self) -> None:
        rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
          <channel>
            <item>
              <title>Story with multiple media tags</title>
              <link>https://example.com/news/1</link>
              <pubDate>Tue, 29 Dec 2026 07:00:00 GMT</pubDate>
              <media:content url="https://cdn.example.com/tiny.jpg" width="120" medium="image" />
              <media:content url="https://cdn.example.com/hero-lg.jpg" width="1200" medium="image" />
              <media:content url="https://cdn.example.com/hero-md.jpg" width="600" medium="image" />
              <description>Lead story.</description>
            </item>
            <item>
              <title>Story with thumbnail only</title>
              <link>https://example.com/news/2</link>
              <pubDate>Tue, 29 Dec 2026 07:00:00 GMT</pubDate>
              <media:thumbnail url="https://cdn.example.com/thumb.webp" width="320" />
              <description>Thumbnail story.</description>
            </item>
            <item>
              <title>Story with enclosure only</title>
              <link>https://example.com/news/3</link>
              <pubDate>Tue, 29 Dec 2026 07:00:00 GMT</pubDate>
              <enclosure url="https://cdn.example.com/enc.png" type="image/png" length="12345" />
              <description>Enclosure story.</description>
            </item>
            <item>
              <title>Story with tracker and valid inline img</title>
              <link>https://example.com/news/4</link>
              <pubDate>Tue, 29 Dec 2026 07:00:00 GMT</pubDate>
              <description><![CDATA[
                <img src="https://cdn.example.com/pixel.gif" width="1" height="1" />
                <img src="https://cdn.example.com/favicon.ico" />
                <img src="http://insecure.example.com/old.jpg" />
                <img src="https://cdn.example.com/article-photo.jpg" width="800" height="450" />
              ]]></description>
            </item>
          </channel>
        </rss>
        """
        items = generate_daily.parse_feed_xml(rss_xml, "Example")
        self.assertEqual(items[0]["imageUrl"], "https://cdn.example.com/hero-lg.jpg")
        self.assertEqual(items[1]["imageUrl"], "https://cdn.example.com/thumb.webp")
        self.assertEqual(items[2]["imageUrl"], "https://cdn.example.com/enc.png")
        self.assertEqual(items[3]["imageUrl"], "https://cdn.example.com/article-photo.jpg")

    def test_hf_daily_papers_extracts_thumbnail(self) -> None:
        payload = json.dumps([
            {
                "title": "Paper with Official Thumbnail",
                "summary": "Summary text for paper with official thumbnail preview image.",
                "publishedAt": "2026-12-29T02:00:00.000Z",
                "thumbnail": "https://cdn-thumbnails.huggingface.co/social-thumbnails/papers/2612.11111.png",
                "paper": {"id": "2612.11111", "upvotes": 50},
            },
        ]).encode("utf-8")
        items = generate_daily.parse_hf_daily_papers(payload, "Hugging Face Blog y Daily Papers")
        self.assertEqual(
            items[0]["imageUrl"],
            "https://cdn-thumbnails.huggingface.co/social-thumbnails/papers/2612.11111.png",
        )

    def test_extract_og_image_from_html_handles_attr_order_and_relative(self) -> None:
        html_a = '<html><head><meta content="/assets/hero.jpg" property="og:image" /></head><body></body></html>'
        self.assertEqual(
            generate_daily.extract_og_image_from_html(html_a, "https://example.org/blog/post"),
            "https://example.org/assets/hero.jpg",
        )
        html_b = (
            '<html><head>'
            '<meta property="og:image" content="http://insecure.example.org/bad.jpg">'
            '<meta name="twitter:image" content="https://cdn.example.org/tw-card.webp">'
            '</head></html>'
        )
        self.assertEqual(
            generate_daily.extract_og_image_from_html(html_b, "https://example.org/post"),
            "https://cdn.example.org/tw-card.webp",
        )
        self.assertEqual(generate_daily.clean_image_url("data:image/png;base64,AAAA"), "")
        self.assertEqual(generate_daily.clean_image_url("https://example.org/images/logo-icon.svg"), "")

    def test_paywall_inherits_open_source_image_and_llm_cannot_override(self) -> None:
        raw_by_source = {
            "WIRED": [
                {
                    "title": "Inside Silicon Valley's Secret Fight Over Frontier Chips",
                    "url": "https://www.wired.com/story/secret-fight-frontier-chips/",
                    "date": "2026-12-29",
                    "snippet": "Broadcom, Anthropic and TSMC negotiate 160 billion custom ASIC rent deals for training clusters.",
                    "source": "WIRED",
                    "urlSource": "direct",
                    "paywalled": True,
                    "imageUrl": "",
                },
            ],
            "TechCrunch AI": [
                {
                    "title": "Anthropic signs massive Broadcom custom ASIC agreement",
                    "url": "https://techcrunch.com/2026/12/29/anthropic-broadcom-asic/",
                    "date": "2026-12-29",
                    "snippet": "TSMC will fabricate custom ASIC chips under a 160 billion deal covering Anthropic training clusters.",
                    "source": "TechCrunch AI",
                    "urlSource": "direct",
                    "paywalled": False,
                    "imageUrl": "https://techcrunch.com/wp-content/uploads/2026/12/asic.jpg",
                }
            ],
        }
        selected, notes = generate_daily.filter_and_select_candidates(
            raw_by_source, {}, dt.date(2026, 12, 29), set(), [], max_items=10
        )
        wired = next(c for c in selected if c["source"] == "WIRED")
        self.assertEqual(wired["imageUrl"], "https://techcrunch.com/wp-content/uploads/2026/12/asic.jpg")
        self.assertEqual(wired["imageSource"], "TechCrunch AI")

        curated = {
            wired["candidate_id"]: {
                "candidate_id": wired["candidate_id"],
                "title": "Anthropic firma un acuerdo masivo de chips ASIC con Broadcom",
                "category": "Hardware y Negocio",
                "impact": "Alto",
                "summary": "Anthropic, Broadcom y TSMC negocian un despliegue masivo de chips ASIC personalizados para entrenamiento de modelos.",
                "whyItMatters": "Reduce la dependencia exclusiva de GPUs comerciales para grandes clústeres de IA.",
                "tags": ["Anthropic", "Broadcom", "ASIC"],
                "imageUrl": "https://evil.example/spoof.jpg",
                "imageSource": "Evil Source",
            }
        }
        digest = generate_daily.assemble_digest(
            selected, notes, curated, "Subtítulo de prueba.", [wired["candidate_id"]], dt.date(2026, 12, 29), []
        )
        wired_item = next(it for it in digest["items"] if it["source"] == "WIRED")
        self.assertEqual(wired_item["imageUrl"], "https://techcrunch.com/wp-content/uploads/2026/12/asic.jpg")
        self.assertEqual(wired_item["imageSource"], "TechCrunch AI")
        self.assertNotIn("evil.example", json.dumps(digest))

        verified = {validate_digest.normalize_url(u) for u in generate_daily.collect_verified_urls(digest)}
        self.assertEqual(validate_digest.validate_digest(digest, verified_urls=verified), [])

        bad_digest = json.loads(json.dumps(digest))
        bad_digest["items"][0]["imageUrl"] = "http://insecure.example/img.jpg"
        errs = validate_digest.validate_digest(bad_digest, verified_urls=verified)
        self.assertTrue(any("imageUrl" in e for e in errs), errs)

        js_digest = json.loads(json.dumps(digest))
        js_digest["items"][0]["imageUrl"] = "javascript:alert(1)"
        errs_js = validate_digest.validate_digest(js_digest, verified_urls=verified)
        self.assertTrue(any("imageUrl" in e for e in errs_js), errs_js)


if __name__ == "__main__":
    unittest.main()

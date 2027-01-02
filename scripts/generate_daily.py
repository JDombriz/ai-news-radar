#!/usr/bin/env python3
"""Generador diario automatizado para AI & WIRED News Radar (stdlib only).

Descarga feeds RSS/Atom reales y Hugging Face Daily Papers, aplica filtrado
estricto (fechas, URLs prohibidas, deduplicación histórica y regla de paywall),
cura y traduce con Gemini API (Free Tier / Paid Tier vía GEMINI_API_KEY),
blinda los campos verificados post-LLM y valida con validate_digest.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from build_site import MONTHS_ES  # noqa: E402
from validate_digest import (  # noqa: E402
    BLOCKED_HOME_URLS,
    PAYWALLED_DOMAINS,
    VALID_CATEGORIES,
    VALID_IMPACTS,
    WEEKLY_SOURCES,
    bare_domain,
    is_valid_http_url,
    jaccard,
    normalize_url,
    normalize_url_base,
    parse_iso_date,
    title_tokens,
    validate_digest,
)

EDITION_TITLE = "AI & WIRED News Radar"
USER_AGENT = "AI-News-Radar/1.0 (+https://github.com/JDombriz/ai-news-radar)"
FETCH_TIMEOUT_SEC = 15
LLM_TIMEOUT_SEC = 45
LLM_BATCH_SIZE = 7
LLM_BATCH_DELAY_SEC = 1.5
LLM_RETRY_DELAY_SEC = 4.0
MAX_INPUT_SNIPPET = 500
MAX_PER_SOURCE_INITIAL = 4

DEFAULT_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
    "gemini-helium",
)
DEFAULT_GEMINI_MODEL = DEFAULT_GEMINI_MODELS[0]

CONFIGURED_SOURCES: list[dict[str, Any]] = [
    {
        "name": "WIRED",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://www.wired.com/feed/tag/ai/latest/rss"],
        "paywalled": True,
    },
    {
        "name": "Google DeepMind (Blog Oficial)",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://deepmind.google/blog/rss.xml"],
        "paywalled": False,
    },
    {
        "name": "VentureBeat AI",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://feeds.feedburner.com/venturebeat/SZYF"],
        "fallback_urls": ["https://venturebeat.com/feed/"],
        "filter_ai_keywords": True,
        "paywalled": False,
    },
    {
        "name": "Ars Technica AI",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://arstechnica.com/ai/feed/"],
        "fallback_urls": ["https://feeds.arstechnica.com/arstechnica/technology-lab"],
        "filter_ai_keywords": True,
        "paywalled": False,
    },
    {
        "name": "The Verge AI",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"],
        "paywalled": False,
    },
    {
        "name": "MIT Technology Review AI",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://www.technologyreview.com/topic/artificial-intelligence/feed"],
        "paywalled": True,
    },
    {
        "name": "Simon Willison’s Weblog",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://simonwillison.net/atom/everything/"],
        "paywalled": False,
    },
    {
        "name": "Ahead of AI (Sebastian Raschka)",
        "cadence": "weekly",
        "kind": "rss",
        "urls": ["https://magazine.sebastianraschka.com/feed"],
        "paywalled": False,
    },
    {
        "name": "Import AI (Jack Clark)",
        "cadence": "weekly",
        "kind": "rss",
        "urls": ["https://jack-clark.net/feed/"],
        "fallback_urls": ["https://importai.substack.com/feed"],
        "paywalled": False,
    },
    {
        "name": "Hugging Face Blog y Daily Papers",
        "cadence": "daily",
        "kind": "hf",
        "urls": ["https://huggingface.co/blog/feed.xml"],
        "papers_url": "https://huggingface.co/api/daily_papers",
        "paywalled": False,
    },
]

SUPPLEMENTAL_SOURCES: list[dict[str, Any]] = [
    {
        "name": "OpenAI News",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://openai.com/news/rss.xml"],
        "paywalled": False,
    },
    {
        "name": "TechCrunch AI",
        "cadence": "daily",
        "kind": "rss",
        "urls": ["https://techcrunch.com/category/artificial-intelligence/feed/"],
        "paywalled": False,
    },
]

AI_KEYWORD_RE = re.compile(
    r"\b(ai|artificial intelligence|llm|llms|gpt|claude|gemini|openai|anthropic|"
    r"deepmind|meta ai|mistral|llama|qwen|deepseek|nvidia|gpu|hbm|transformer|"
    r"diffusion|neural|agent|agentic|copilot|chatbot|model|inference|training|"
    r"hugging\s*face|benchmark|alignment|safety|cuda|tpu)\b",
    re.IGNORECASE,
)

HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
IMG_TAG_RE = re.compile(r"<img\b([^>]*)>", re.IGNORECASE)
IMG_SRC_RE = re.compile(r"""<img\b[^>]*?\bsrc=["']([^"']+)["']""", re.IGNORECASE)
META_TAG_RE = re.compile(r"<meta\b([^>]*)>", re.IGNORECASE)
ATTR_RE = re.compile(r"""([a-zA-Z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""")
IMAGE_EXT_RE = re.compile(r"\.(?:jpe?g|png|webp|avif)(?:$|\?)", re.IGNORECASE)
BAD_IMAGE_PATTERNS = re.compile(
    r"(?:1x1|pixel|spacer|blank\.|tracker|beacon|doubleclick|gravatar\.com|"
    r"favicon|apple-touch-icon|sprite|feedburner|feedsportal|wordpress\.com/b\.gif|"
    r"s0\.wp\.com/i/|\.ico(?:$|\?)|logo-default|placeholder|^data:)",
    re.IGNORECASE,
)
SVG_EXT_RE = re.compile(r"\.svg(?:$|\?)", re.IGNORECASE)
SVG_ICON_NAME_RE = re.compile(r"(?:logo|icon|badge)", re.IGNORECASE)
OG_FETCH_MAX_BYTES = 65536
OG_FETCH_TIMEOUT_SEC = 8

CATEGORY_LIST = sorted(VALID_CATEGORIES)
IMPACT_LIST = ["Alto", "Medio", "Contexto"]


def format_date_display_es(d: dt.date) -> str:
    return f"{d.day} de {MONTHS_ES[d.month]} de {d.year}"


def strip_html(text: str) -> str:
    if not text:
        return ""
    unescaped = html.unescape(str(text))
    cleaned = HTML_TAG_RE.sub(" ", unescaped)
    return WHITESPACE_RE.sub(" ", cleaned).strip()


def truncate_text(text: str, max_len: int) -> str:
    cleaned = WHITESPACE_RE.sub(" ", str(text or "")).strip()
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 1]
    last_space = cut.rfind(" ")
    if last_space >= max_len // 2:
        cut = cut[:last_space]
    return cut.rstrip(" ,;:.…-—") + "…"


def slugify(text: str, max_len: int = 48) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = SLUG_NON_ALNUM_RE.sub("-", norm.lower()).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "noticia"


def local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def parse_any_date(value: str | None) -> dt.date | None:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    # Try ISO 8601 first (handles 2026-12-29, 2026-12-29T08:00:00Z, +01:00)
    iso_candidate = raw.replace("Z", "+00:00")
    try:
        parsed_dt = dt.datetime.fromisoformat(iso_candidate)
        if parsed_dt.tzinfo is not None:
            parsed_dt = parsed_dt.astimezone(dt.timezone.utc)
        return parsed_dt.date()
    except ValueError:
        pass
    # Try bare YYYY-MM-DD prefix
    if len(raw) >= 10:
        d = parse_iso_date(raw[:10])
        if d is not None:
            return d
    # Try RFC 2822 (RSS pubDate)
    try:
        parsed_dt = parsedate_to_datetime(raw)
        if parsed_dt.tzinfo is not None:
            parsed_dt = parsed_dt.astimezone(dt.timezone.utc)
        return parsed_dt.date()
    except (TypeError, ValueError, IndexError):
        return None


def fetch_url_bytes(url: str, timeout: int = FETCH_TIMEOUT_SEC) -> bytes:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, application/json, text/xml;q=0.9, */*;q=0.5",
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code != 403:
            raise
        retry_req = urllib.request.Request(
            url,
            headers={**headers, "Accept-Language": "en-US,en;q=0.9"},
        )
        with urllib.request.urlopen(retry_req, timeout=timeout) as resp:
            return resp.read()


def _parse_int_attr(value: str | None) -> int | None:
    if not value:
        return None
    m = re.search(r"\d+", str(value))
    if not m:
        return None
    try:
        return int(m.group(0))
    except ValueError:
        return None


def _parse_tag_attrs(attr_str: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for match in ATTR_RE.finditer(attr_str or ""):
        key = match.group(1).lower()
        val = match.group(2) if match.group(2) is not None else (
            match.group(3) if match.group(3) is not None else (match.group(4) or "")
        )
        attrs[key] = html.unescape(val).strip()
    return attrs


def clean_image_url(raw_url: str | None, base_url: str = "") -> str:
    """Valida y normaliza URLs https:// de imágenes, descartando trackers e iconos."""
    if not raw_url or not isinstance(raw_url, str):
        return ""
    candidate = html.unescape(raw_url).strip()
    if not candidate or any(ch.isspace() for ch in candidate):
        return ""
    if candidate.lower().startswith("data:"):
        return ""
    if candidate.startswith("//"):
        candidate = f"https:{candidate}"
    elif base_url and urlparse(candidate).scheme == "":
        candidate = urljoin(base_url, candidate)
    if len(candidate) > 1000:
        return ""
    if not is_valid_http_url(candidate):
        return ""
    if urlparse(candidate).scheme.lower() != "https":
        return ""
    if BAD_IMAGE_PATTERNS.search(candidate):
        return ""
    if SVG_EXT_RE.search(candidate) and SVG_ICON_NAME_RE.search(candidate):
        return ""
    return candidate


def _extract_feed_image(entry: ET.Element, is_atom: bool, raw_html_parts: list[str], entry_url: str) -> str:
    media_content: list[tuple[int, str]] = []
    media_thumbs: list[tuple[int, str]] = []
    enclosures: list[str] = []

    for elem in entry.iter():
        ename = local_name(elem.tag)
        attrib = elem.attrib or {}
        if ename == "content" and attrib.get("url"):
            medium = (attrib.get("medium") or "").lower()
            ctype = (attrib.get("type") or "").lower()
            raw_u = attrib.get("url") or ""
            is_img = medium == "image" or ctype.startswith("image/") or bool(IMAGE_EXT_RE.search(raw_u))
            if not is_img:
                continue
            width = _parse_int_attr(attrib.get("width"))
            if width is not None and width < 200:
                continue
            cleaned = clean_image_url(raw_u, entry_url)
            if cleaned:
                media_content.append((width or 0, cleaned))
        elif ename == "thumbnail" and attrib.get("url"):
            width = _parse_int_attr(attrib.get("width"))
            if width is not None and width < 160:
                continue
            cleaned = clean_image_url(attrib.get("url"), entry_url)
            if cleaned:
                media_thumbs.append((width or 0, cleaned))
        elif not is_atom and ename == "enclosure":
            ctype = (attrib.get("type") or "").lower()
            if ctype.startswith("image/"):
                cleaned = clean_image_url(attrib.get("url"), entry_url)
                if cleaned:
                    enclosures.append(cleaned)
        elif is_atom and ename == "link":
            rel = (attrib.get("rel") or "").lower()
            ctype = (attrib.get("type") or "").lower()
            if rel == "enclosure" and ctype.startswith("image/"):
                cleaned = clean_image_url(attrib.get("href"), entry_url)
                if cleaned:
                    enclosures.append(cleaned)

    if media_content:
        media_content.sort(key=lambda pair: pair[0], reverse=True)
        return media_content[0][1]
    if media_thumbs:
        media_thumbs.sort(key=lambda pair: pair[0], reverse=True)
        return media_thumbs[0][1]
    if enclosures:
        return enclosures[0]

    for raw_html in raw_html_parts:
        if not raw_html:
            continue
        decoded = html.unescape(raw_html)
        for img_match in IMG_TAG_RE.finditer(decoded):
            attrs = _parse_tag_attrs(img_match.group(1))
            w = _parse_int_attr(attrs.get("width"))
            h = _parse_int_attr(attrs.get("height"))
            if (w is not None and w < 120) or (h is not None and h < 80):
                continue
            cleaned = clean_image_url(attrs.get("src"), entry_url)
            if cleaned:
                return cleaned
    return ""


def extract_og_image_from_html(html_text: str, page_url: str) -> str:
    """Extrae og:image / twitter:image desde el <head> HTML público."""
    if not html_text:
        return ""
    head_end = html_text.lower().find("</head>")
    head_slice = html_text[:head_end] if head_end != -1 else html_text[:OG_FETCH_MAX_BYTES]
    by_key: dict[str, list[str]] = {}
    for match in META_TAG_RE.finditer(head_slice):
        attrs = _parse_tag_attrs(match.group(1))
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        content = attrs.get("content") or ""
        if key in {"og:image:secure_url", "og:image", "twitter:image", "twitter:image:src"} and content:
            by_key.setdefault(key, []).append(content)
    for pref in ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src"):
        for raw_val in by_key.get(pref, []):
            cleaned = clean_image_url(raw_val, page_url)
            if cleaned:
                return cleaned
    return ""


def fetch_og_image(article_url: str, timeout: int = OG_FETCH_TIMEOUT_SEC) -> str:
    """Lee hasta 64 KB de un artículo abierto para extraer su og:image público."""
    if not is_valid_http_url(article_url):
        return ""
    if bare_domain(article_url) in PAYWALLED_DOMAINS:
        return ""
    req = urllib.request.Request(
        article_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if ctype and "html" not in ctype:
            return ""
        raw_bytes = resp.read(OG_FETCH_MAX_BYTES)
        final_url = resp.geturl() or article_url
    return extract_og_image_from_html(raw_bytes.decode("utf-8", errors="ignore"), final_url)


def enrich_candidate_images(candidates: list[dict[str, Any]]) -> int:
    """Completa imageUrl leyendo og:image solo en candidatos abiertos sin miniatura RSS."""
    total_with_img = 0
    for cand in candidates:
        existing = clean_image_url(cand.get("imageUrl"))
        if existing:
            cand["imageUrl"] = existing
            cand.setdefault("imageSource", cand["source"])
            total_with_img += 1
            continue
        target_url = ""
        target_source = cand["source"]
        if cand.get("paywalled") or bare_domain(cand["url"]) in PAYWALLED_DOMAINS:
            target_url = str(cand.get("_open_image_fallback_url") or "")
            target_source = str(cand.get("_open_image_fallback_source") or cand["source"])
        else:
            target_url = str(cand.get("url") or "")
        if not target_url or bare_domain(target_url) in PAYWALLED_DOMAINS:
            continue
        try:
            og_url = fetch_og_image(target_url)
        except Exception:  # noqa: BLE001
            og_url = ""
        if og_url:
            cand["imageUrl"] = og_url
            cand["imageSource"] = target_source
            total_with_img += 1
    return total_with_img


def parse_feed_xml(xml_bytes: bytes, source_name: str, default_paywalled: bool = False) -> list[dict[str, Any]]:
    """Parsea un feed RSS 2.0 o Atom y devuelve candidatos normalizados."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"XML inválido: {exc}") from exc

    root_name = local_name(root.tag)
    entries: list[dict[str, Any]] = []

    if root_name == "feed":
        # Atom
        for entry in root.iter():
            if local_name(entry.tag) != "entry":
                continue
            title = ""
            link = ""
            date_str = ""
            summary = ""
            raw_html_parts: list[str] = []
            for child in entry:
                cname = local_name(child.tag)
                if cname == "title" and not title:
                    title = strip_html("".join(child.itertext()))
                elif cname == "link":
                    rel = (child.attrib.get("rel") or "alternate").lower()
                    href = (child.attrib.get("href") or "").strip()
                    if href and (rel == "alternate" or not link) and rel != "enclosure":
                        link = href
                elif cname in {"published", "updated"}:
                    val = "".join(child.itertext()).strip()
                    if val and (cname == "published" or not date_str):
                        date_str = val
                elif cname in {"summary", "content"} and not child.attrib.get("url"):
                    raw_text = "".join(child.itertext())
                    if raw_text:
                        raw_html_parts.append(raw_text)
                    if not summary:
                        summary = strip_html(raw_text)
            parsed_date = parse_any_date(date_str)
            if title and link and parsed_date:
                img_url = _extract_feed_image(entry, True, raw_html_parts, link)
                entries.append({
                    "title": title,
                    "url": link,
                    "date": parsed_date.isoformat(),
                    "snippet": truncate_text(summary, MAX_INPUT_SNIPPET),
                    "source": source_name,
                    "urlSource": "direct",
                    "paywalled": default_paywalled or bare_domain(link) in PAYWALLED_DOMAINS,
                    "priority": 1,
                    "imageUrl": img_url,
                })
    else:
        # RSS 2.0 / RDF
        for item in root.iter():
            if local_name(item.tag) != "item":
                continue
            title = ""
            link = ""
            date_str = ""
            summary = ""
            raw_html_parts = []
            for child in item:
                cname = local_name(child.tag)
                if cname == "title" and not title:
                    title = strip_html("".join(child.itertext()))
                elif cname == "link" and not link:
                    link = "".join(child.itertext()).strip()
                elif cname in {"pubdate", "date", "published", "updated"} and not date_str:
                    date_str = "".join(child.itertext()).strip()
                elif cname in {"description", "encoded", "summary"}:
                    raw_text = "".join(child.itertext())
                    if raw_text:
                        raw_html_parts.append(raw_text)
                    if not summary:
                        summary = strip_html(raw_text)
            parsed_date = parse_any_date(date_str)
            if title and link and parsed_date:
                img_url = _extract_feed_image(item, False, raw_html_parts, link)
                entries.append({
                    "title": title,
                    "url": link,
                    "date": parsed_date.isoformat(),
                    "snippet": truncate_text(summary, MAX_INPUT_SNIPPET),
                    "source": source_name,
                    "urlSource": "direct",
                    "paywalled": default_paywalled or bare_domain(link) in PAYWALLED_DOMAINS,
                    "priority": 1,
                    "imageUrl": img_url,
                })

    return entries


def parse_hf_daily_papers(payload_bytes: bytes, source_name: str, limit: int = 8) -> list[dict[str, Any]]:
    """Parsea la respuesta JSON de Hugging Face Daily Papers."""
    data = json.loads(payload_bytes.decode("utf-8"))
    if not isinstance(data, list):
        return []

    parsed: list[dict[str, Any]] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        paper = row.get("paper") if isinstance(row.get("paper"), dict) else row
        paper_id = str(paper.get("id") or "").strip()
        title = strip_html(str(row.get("title") or paper.get("title") or ""))
        if not paper_id or not title:
            continue
        published_raw = str(row.get("publishedAt") or paper.get("publishedAt") or "")
        parsed_date = parse_any_date(published_raw)
        if not parsed_date:
            continue
        summary = strip_html(str(row.get("summary") or paper.get("summary") or ""))
        upvotes = int(paper.get("upvotes") or row.get("upvotes") or 0)
        raw_thumb = row.get("thumbnail") or paper.get("thumbnail") or ""
        img_url = clean_image_url(str(raw_thumb), "https://huggingface.co/") if raw_thumb else ""
        parsed.append({
            "title": title,
            "url": f"https://huggingface.co/papers/{paper_id}",
            "date": parsed_date.isoformat(),
            "snippet": truncate_text(summary, MAX_INPUT_SNIPPET),
            "source": source_name,
            "urlSource": "direct",
            "paywalled": False,
            "priority": 2,
            "upvotes": upvotes,
            "imageUrl": img_url,
        })

    parsed.sort(key=lambda item: (item.get("upvotes", 0), item["date"]), reverse=True)
    return parsed[:limit]


def fetch_source(source_cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None]:
    """Descarga una fuente tolerando errores individuales."""
    name = source_cfg["name"]
    entries: list[dict[str, Any]] = []
    errors: list[str] = []

    url_groups = [source_cfg.get("urls", [])]
    if source_cfg.get("fallback_urls"):
        url_groups.append(source_cfg["fallback_urls"])

    rss_fetched = False
    for group_idx, urls in enumerate(url_groups):
        if group_idx > 0 and rss_fetched:
            break
        for feed_url in urls:
            try:
                raw = fetch_url_bytes(feed_url)
                raw_parsed = parse_feed_xml(raw, name, default_paywalled=bool(source_cfg.get("paywalled")))
                if raw_parsed:
                    rss_fetched = True
                    parsed = raw_parsed
                    if source_cfg.get("filter_ai_keywords"):
                        parsed = [
                            e for e in raw_parsed
                            if AI_KEYWORD_RE.search(e["title"]) or AI_KEYWORD_RE.search(e.get("snippet", ""))
                        ]
                    if parsed:
                        entries.extend(parsed)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{feed_url}: {exc}")

    if source_cfg.get("kind") == "hf" and source_cfg.get("papers_url"):
        try:
            raw_papers = fetch_url_bytes(source_cfg["papers_url"])
            entries.extend(parse_hf_daily_papers(raw_papers, name, limit=6))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{source_cfg['papers_url']}: {exc}")

    if not rss_fetched and not entries and errors:
        return [], "; ".join(errors)
    return entries, None


def load_recent_history(daily_dir: Path, meta_date: dt.date, editions_count: int = 3) -> tuple[set[str], list[tuple[set[str], str]]]:
    prev_urls: set[str] = set()
    prev_titles: list[tuple[set[str], str]] = []
    if not daily_dir.is_dir():
        return prev_urls, prev_titles

    candidates: list[tuple[dt.date, Path]] = []
    for path in daily_dir.glob("*.json"):
        pdate = parse_iso_date(path.stem)
        if pdate is not None and pdate < meta_date:
            candidates.append((pdate, path))
    candidates.sort(key=lambda pair: pair[0], reverse=True)

    for _, prev_path in candidates[:editions_count]:
        try:
            prev_data = json.loads(prev_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for item in prev_data.get("items") or []:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if is_valid_http_url(url):
                prev_urls.add(normalize_url(url))
            title = item.get("title")
            if isinstance(title, str) and title.strip():
                prev_titles.append((title_tokens(title), title))
    return prev_urls, prev_titles


_GENERIC_MATCH_TOKENS = {
    "ai", "ia", "artificial", "intelligence", "model", "models", "llm", "llms",
    "new", "says", "said", "company", "companies", "tech", "technology", "data",
    "users", "using", "based", "system", "systems", "tool", "tools", "report",
    "reports", "first", "more", "most", "make", "makes", "year", "years", "time",
    "work", "world", "people", "like", "just", "over", "into", "after", "about",
    "will", "with", "from", "that", "this", "have", "been", "they", "their",
    "what", "when", "where", "which",
}


def _salient_tokens(text: str) -> set[str]:
    return {t for t in title_tokens(text) if len(t) >= 3 and t not in _GENERIC_MATCH_TOKENS}


def filter_and_select_candidates(
    raw_by_source: dict[str, list[dict[str, Any]]],
    source_errors: dict[str, str],
    meta_date: dt.date,
    history_urls: set[str],
    history_titles: list[tuple[set[str], str]],
    max_items: int = 14,
    max_age_days: int = 3,
    max_age_weekly_days: int = 7,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Filtra por fecha, URLs prohibidas, duplicados y paywall; devuelve seleccionados y metadatos por fuente."""
    fresh_pool: list[dict[str, Any]] = []
    latest_seen: dict[str, str] = {}
    source_notes: dict[str, str] = {}
    omitted_paywall_count: Counter[str] = Counter()

    all_source_names = [s["name"] for s in CONFIGURED_SOURCES] + [s["name"] for s in SUPPLEMENTAL_SOURCES]
    seen_urls: set[str] = set()

    for source_name in all_source_names:
        items = raw_by_source.get(source_name, [])
        age_limit = max_age_weekly_days if source_name in WEEKLY_SOURCES else max_age_days
        for entry in items:
            url = str(entry.get("url") or "").strip()
            if not is_valid_http_url(url):
                continue
            if normalize_url_base(url) in BLOCKED_HOME_URLS:
                continue
            item_date = parse_iso_date(entry.get("date"))
            if item_date is None:
                continue
            # Registrar última fecha real vista aunque sea anterior a la ventana
            prev_last = latest_seen.get(source_name)
            if not prev_last or item_date.isoformat() > prev_last:
                latest_seen[source_name] = item_date.isoformat()

            age_days = (meta_date - item_date).days
            if age_days < -1 or age_days > age_limit:
                continue

            norm_u = normalize_url(url)
            if norm_u in history_urls or norm_u in seen_urls:
                continue

            toks = title_tokens(entry["title"])
            if any(jaccard(toks, htoks) >= 0.70 for htoks, _ in history_titles):
                continue

            seen_urls.add(norm_u)
            fresh_pool.append({
                **entry,
                "_tokens": toks,
                "_title_salient": _salient_tokens(entry["title"]),
                "_rich_tokens": _salient_tokens(f"{entry['title']} {entry.get('snippet', '')}"),
                "openSources": [],
            })

    # Regla estricta de paywall: emparejar con fuente abierta de dominio distinto verificada
    open_candidates = [
        c for c in fresh_pool
        if not c["paywalled"] and bare_domain(c["url"]) not in PAYWALLED_DOMAINS
    ]

    valid_pool: list[dict[str, Any]] = []
    accepted_titles: list[tuple[set[str], str]] = []
    for cand in fresh_pool:
        if cand["paywalled"] or bare_domain(cand["url"]) in PAYWALLED_DOMAINS:
            cand_domain = bare_domain(cand["url"])
            matches = []
            for oc in open_candidates:
                oc_domain = bare_domain(oc["url"])
                if oc_domain == cand_domain or oc_domain in PAYWALLED_DOMAINS:
                    continue
                t_sim = jaccard(cand["_tokens"], oc["_tokens"])
                t_shared = len(cand["_title_salient"] & oc["_title_salient"])
                r_sim = jaccard(cand["_rich_tokens"], oc["_rich_tokens"])
                r_shared = len(cand["_rich_tokens"] & oc["_rich_tokens"])
                if (t_sim >= 0.25 and t_shared >= 2) or (r_sim >= 0.22 and r_shared >= 4):
                    matches.append((max(t_sim, r_sim), oc))
            if not matches:
                omitted_paywall_count[cand["source"]] += 1
                continue
            matches.sort(key=lambda pair: pair[0], reverse=True)
            best_open = matches[0][1]
            cand["openSources"] = [{"name": best_open["source"], "url": best_open["url"]}]
            cand["coveredBy"] = [cand["source"], best_open["source"]] if best_open["source"] != cand["source"] else [cand["source"]]
            if not clean_image_url(cand.get("imageUrl")) and clean_image_url(best_open.get("imageUrl")):
                cand["imageUrl"] = clean_image_url(best_open["imageUrl"])
                cand["imageSource"] = best_open["source"]
            cand["_open_image_fallback_url"] = best_open["url"]
            cand["_open_image_fallback_source"] = best_open["source"]
        else:
            cand["coveredBy"] = [cand["source"]]

        # Deduplicación interna en el lote
        if any(jaccard(cand["_tokens"], atoks) >= 0.70 for atoks, _ in accepted_titles):
            continue
        accepted_titles.append((cand["_tokens"], cand["title"]))
        valid_pool.append(cand)

    # Priorizar: primero fuentes configuradas, luego suplementarias; fecha reciente; upvotes si aplica
    configured_names = {s["name"] for s in CONFIGURED_SOURCES}
    valid_pool.sort(
        key=lambda c: (
            0 if c["source"] in configured_names else 1,
            -parse_iso_date(c["date"]).toordinal(),
            -int(c.get("upvotes") or 0),
        )
    )

    selected: list[dict[str, Any]] = []
    per_source_count: Counter[str] = Counter()
    deferred: list[dict[str, Any]] = []

    for cand in valid_pool:
        if len(selected) >= max_items:
            break
        if per_source_count[cand["source"]] < MAX_PER_SOURCE_INITIAL:
            selected.append(cand)
            per_source_count[cand["source"]] += 1
        else:
            deferred.append(cand)

    for cand in deferred:
        if len(selected) >= max_items:
            break
        selected.append(cand)
        per_source_count[cand["source"]] += 1

    for idx, cand in enumerate(selected, start=1):
        cand["candidate_id"] = f"c{idx}"
        cand.pop("_tokens", None)
        cand.pop("_title_salient", None)
        cand.pop("_rich_tokens", None)

    for s_cfg in CONFIGURED_SOURCES + SUPPLEMENTAL_SOURCES:
        sname = s_cfg["name"]
        info: dict[str, Any] = {
            "cadence": s_cfg["cadence"],
            "error": source_errors.get(sname),
            "lastSeenDate": latest_seen.get(sname),
            "omittedPaywall": omitted_paywall_count.get(sname, 0),
        }
        source_notes[sname] = info  # type: ignore[assignment]

    return selected, source_notes  # type: ignore[return-value]


def _post_json(url: str, headers: dict[str, str], body: dict[str, Any], timeout: int = LLM_TIMEOUT_SEC) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT, **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw.strip():
                raise RuntimeError(
                    f"Respuesta vacía HTTP {resp.status} "
                    f"(Content-Type: {resp.headers.get('Content-Type', '?')}, url: {resp.geturl()})"
                )
            try:
                return json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError(
                    f"JSON inválido HTTP {resp.status} "
                    f"(Content-Type: {resp.headers.get('Content-Type', '?')}): {raw[:200]!r}"
                ) from exc
    except urllib.error.HTTPError as exc:
        body_snippet = ""
        try:
            body_snippet = exc.read().decode("utf-8", errors="replace")[:250]
        except Exception:  # noqa: BLE001
            body_snippet = ""
        raise RuntimeError(f"HTTP {exc.code}: {body_snippet or exc.reason}") from exc


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("La respuesta del LLM no contiene un objeto JSON válido.")
    return json.loads(cleaned[start : end + 1])


def call_llm_json(prompt: str, system_prompt: str) -> tuple[dict[str, Any], str]:
    """Llama a Gemini API (Free Tier / Paid Tier) con cadena de fallback."""
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        raise RuntimeError("No hay GEMINI_API_KEY configurado.")

    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    models: list[str] = []
    for candidate in ([env_model] if env_model else []) + list(DEFAULT_GEMINI_MODELS):
        if candidate and candidate not in models:
            models.append(candidate)

    errors: list[str] = []
    for model_name in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
            },
        }
        for attempt in range(2):
            try:
                data = _post_json(url, {"x-goog-api-key": gemini_key}, payload)
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return _extract_json_object(text), f"gemini:{model_name}"
            except Exception as exc:  # noqa: BLE001
                msg = str(exc)
                errors.append(f"{model_name}[{attempt + 1}]: {msg}")
                if attempt == 0 and any(code in msg for code in ("HTTP 429", "HTTP 503")):
                    if LLM_RETRY_DELAY_SEC > 0:
                        time.sleep(LLM_RETRY_DELAY_SEC)
                    continue
                break

    raise RuntimeError(" | ".join(errors))


def curate_with_llm(candidates: list[dict[str, Any]], meta_date: dt.date) -> tuple[dict[str, dict[str, Any]], str, list[str], str]:
    """Cura lotes de candidatos y genera subtítulo/topStoryIds. Devuelve (curated_map, subtitle, top_cids, provider)."""
    if not candidates:
        return {}, "", [], "none"

    system_prompt = (
        "Eres el editor jefe de AI & WIRED News Radar. Redactas TODOS los campos editoriales "
        "(title, summary, whyItMatters, tags y subtitle) en español (España) con rigor periodístico, "
        "sin inventar datos, cifras ni hechos que no estén en el texto de entrada. "
        "Respondes SIEMPRE con un único objeto JSON válido."
    )

    curated_by_cid: dict[str, dict[str, Any]] = {}
    used_providers: list[str] = []

    for start in range(0, len(candidates), LLM_BATCH_SIZE):
        if start > 0 and LLM_BATCH_DELAY_SEC > 0:
            time.sleep(LLM_BATCH_DELAY_SEC)
        batch = candidates[start : start + LLM_BATCH_SIZE]
        compact_batch = [
            {
                "candidate_id": c["candidate_id"],
                "source": c["source"],
                "date": c["date"],
                "title": c["title"],
                "snippet": truncate_text(c.get("snippet", ""), MAX_INPUT_SNIPPET),
            }
            for c in batch
        ]
        user_prompt = (
            f"Fecha de edición: {meta_date.isoformat()}.\n"
            "Para cada noticia del array, genera una ficha editorial en español (España).\n"
            f"Categorías válidas (elige EXACTAMENTE una): {json.dumps(CATEGORY_LIST, ensure_ascii=False)}.\n"
            f"Impactos válidos (elige EXACTAMENTE uno): {json.dumps(IMPACT_LIST, ensure_ascii=False)}.\n"
            "Devuelve JSON con la estructura:\n"
            '{"items": [{"candidate_id": "c1", '
            '"title": "Titular periodístico traducido al español (España), claro y descriptivo (25-110 caracteres)", '
            '"category": "...", "impact": "...", '
            '"summary": "2-3 frases informativas (120-380 caracteres)", '
            '"whyItMatters": "1 frase concisa de implicación práctica (mínimo 35 caracteres)", '
            '"tags": ["Tag1", "Tag2", "Tag3"]}]}\n'
            "Reglas estrictas:\n"
            "- TRADUCE SIEMPRE el campo 'title' al español (España); nunca copies el titular original en inglés. "
            "Si el título de entrada es demasiado corto o genérico (p. ej. \"Quoting X\" o un nombre suelto), "
            "redacta un titular informativo en español usando el snippet y conservando nombres propios de modelos, empresas o herramientas.\n"
            "- No incluyas URLs ni inventes detalles ausentes en el snippet.\n"
            "- Entre 3 y 5 tags concretos y cortos.\n"
            "- Mantén exactamente el mismo candidate_id de entrada.\n\n"
            f"Noticias:\n{json.dumps(compact_batch, ensure_ascii=False)}"
        )
        try:
            resp, provider = call_llm_json(user_prompt, system_prompt)
            used_providers.append(provider)
            for row in resp.get("items") or []:
                if isinstance(row, dict) and isinstance(row.get("candidate_id"), str):
                    curated_by_cid[row["candidate_id"]] = row
        except Exception as exc:  # noqa: BLE001
            print(f"WARN: fallo curando lote {start // LLM_BATCH_SIZE + 1}: {exc}", file=sys.stderr)

    # Si no hubo ninguna respuesta LLM, usar fallback determinista
    if not curated_by_cid:
        return {}, "", [], "deterministic-fallback"

    # Llamada corta final para subtitle y topStoryIds
    if LLM_BATCH_DELAY_SEC > 0:
        time.sleep(LLM_BATCH_DELAY_SEC)
    summary_input = [
        {
            "candidate_id": c["candidate_id"],
            "title": str(curated_by_cid.get(c["candidate_id"], {}).get("title") or c["title"]),
            "impact": str(curated_by_cid.get(c["candidate_id"], {}).get("impact") or "Medio"),
            "category": str(curated_by_cid.get(c["candidate_id"], {}).get("category") or "Agentes y Producto"),
        }
        for c in candidates
    ]
    subtitle = ""
    top_cids: list[str] = []
    meta_prompt = (
        f"Fecha de edición: {meta_date.isoformat()}.\n"
        "A partir de esta lista de titulares del día, genera:\n"
        "1. 'subtitle': una única frase editorial en español (España) que resuma los 2-3 temas más relevantes (máx. 180 caracteres).\n"
        "2. 'topStoryIds': lista con los 3 candidate_id de mayor impacto (2 si solo hay 2 noticias).\n"
        'Devuelve SOLO JSON: {"subtitle": "...", "topStoryIds": ["c1", "c2", "c3"]}\n\n'
        f"Titulares:\n{json.dumps(summary_input, ensure_ascii=False)}"
    )
    try:
        meta_resp, provider = call_llm_json(meta_prompt, system_prompt)
        used_providers.append(provider)
        if isinstance(meta_resp.get("subtitle"), str):
            subtitle = meta_resp["subtitle"].strip()
        if isinstance(meta_resp.get("topStoryIds"), list):
            top_cids = [str(x) for x in meta_resp["topStoryIds"] if isinstance(x, str)]
    except Exception as exc:  # noqa: BLE001
        print(f"WARN: fallo generando subtitle/topStoryIds: {exc}", file=sys.stderr)

    provider_label = used_providers[0] if used_providers else "deterministic-fallback"
    return curated_by_cid, subtitle, top_cids, provider_label


def _infer_category_fallback(title: str, snippet: str, source: str) -> str:
    text = f"{title} {snippet}".lower()
    if "paper" in text or "arxiv" in text or source == "Hugging Face Blog y Daily Papers" and "papers/" in text:
        return "Investigación y Papers"
    if any(k in text for k in ("security", "breach", "policy", "regulation", "safety", "law", "ban", "hack")):
        return "Seguridad y Regulación"
    if any(k in text for k in ("open-source", "open source", "github", "mit license", "apache", "weights", "datasette")):
        return "Open-Source y Herramientas"
    if any(k in text for k in ("chip", "nvidia", "hbm", "funding", "billion", "revenue", "ipo", "acquisition", "hardware")):
        return "Hardware y Negocio"
    if any(k in text for k in ("agent", "copilot", "app", "product", "feature", "browser", "assistant")):
        return "Agentes y Producto"
    return "Modelos y Lanzamientos"


def _normalize_tags(raw_tags: Any, source: str, category: str) -> list[str]:
    tags: list[str] = []
    if isinstance(raw_tags, list):
        for t in raw_tags:
            if isinstance(t, str):
                cleaned = t.strip()
                if cleaned and cleaned.lower() not in {x.lower() for x in tags}:
                    tags.append(cleaned)
    if len(tags) < 2:
        for fallback in (source.split(" (")[0], category.split(" y ")[0], "IA"):
            if fallback not in tags:
                tags.append(fallback)
            if len(tags) >= 3:
                break
    return tags[:6]


def assemble_digest(
    candidates: list[dict[str, Any]],
    source_notes: dict[str, dict[str, Any]],
    curated_by_cid: dict[str, dict[str, Any]],
    llm_subtitle: str,
    llm_top_cids: list[str],
    meta_date: dt.date,
    history_titles: list[tuple[set[str], str]],
) -> dict[str, Any]:
    """Ensambla el JSON v2.0 blindando URLs, fechas, paywall y consistencia de sourcesStatus."""
    items: list[dict[str, Any]] = []
    cid_to_item_id: dict[str, str] = {}
    used_ids: set[str] = set()
    date_str = meta_date.isoformat()

    for cand in candidates:
        cid = cand["candidate_id"]
        cur = curated_by_cid.get(cid) or {}

        title = WHITESPACE_RE.sub(" ", str(cur.get("title") or cand["title"])).strip()
        if len(title) < 10:
            title = cand["title"].strip()
        if len(title) < 10:
            title = f"{title} ({cand['source']})"

        # Re-comprobar deduplicación histórica con el título traducido
        itoks = title_tokens(title)
        if any(jaccard(itoks, htoks) >= 0.75 for htoks, _ in history_titles):
            continue

        category = str(cur.get("category") or "").strip()
        if category not in VALID_CATEGORIES:
            category = _infer_category_fallback(cand["title"], cand.get("snippet", ""), cand["source"])

        impact = str(cur.get("impact") or "").strip()
        if impact not in VALID_IMPACTS:
            impact = "Medio"

        summary = WHITESPACE_RE.sub(" ", str(cur.get("summary") or "")).strip()
        if len(summary) < 60:
            base_snippet = cand.get("snippet") or cand["title"]
            summary = f"{base_snippet} Información publicada por {cand['source']} el {cand['date']}."
            if len(summary) < 60:
                summary = f"{summary} Fuente verificada en la edición diaria de AI & WIRED News Radar."

        why = WHITESPACE_RE.sub(" ", str(cur.get("whyItMatters") or "")).strip()
        if len(why) < 20:
            why = f"Novedad relevante en {category.lower()} reportada por {cand['source']}."

        tags = _normalize_tags(cur.get("tags"), cand["source"], category)

        slug = slugify(cand["title"])
        item_id = f"{date_str}-{slug}"
        suffix = 2
        while item_id in used_ids:
            item_id = f"{date_str}-{slug}-{suffix}"
            suffix += 1
        used_ids.add(item_id)
        cid_to_item_id[cid] = item_id

        # Blindaje estricto: URL, fecha, fuente, paywall, openSources e imagen salen SIEMPRE del candidato verificado
        item_entry: dict[str, Any] = {
            "id": item_id,
            "title": title,
            "source": cand["source"],
            "coveredBy": list(cand["coveredBy"]),
            "url": cand["url"],
            "urlSource": cand["urlSource"],
            "urlVerified": True,
            "category": category,
            "date": cand["date"],
            "impact": impact,
            "isUpdate": False,
            "updateNote": "",
            "paywalled": bool(cand["paywalled"]),
            "summary": summary,
            "whyItMatters": why,
            "tags": tags,
            "openSources": list(cand["openSources"]),
        }
        verified_img = clean_image_url(cand.get("imageUrl"))
        if verified_img:
            item_entry["imageUrl"] = verified_img
            item_entry["imageSource"] = str(cand.get("imageSource") or cand["source"])
        cand.pop("_open_image_fallback_url", None)
        cand.pop("_open_image_fallback_source", None)
        items.append(item_entry)

    if not items:
        raise RuntimeError("Tras el ensamblado no quedó ningún artículo válido para la edición diaria.")

    # topStoryIds válidos (2..3 en daily, o menos si solo hay 1 ítem)
    max_top = min(3, len(items))
    min_top = min(2, len(items))
    top_ids: list[str] = []
    for cid in llm_top_cids:
        mapped = cid_to_item_id.get(cid)
        if mapped and mapped not in top_ids:
            top_ids.append(mapped)
        if len(top_ids) >= max_top:
            break
    if len(top_ids) < min_top:
        impact_rank = {"Alto": 0, "Medio": 1, "Contexto": 2}
        ranked = sorted(items, key=lambda x: impact_rank.get(x["impact"], 9))
        for it in ranked:
            if it["id"] not in top_ids:
                top_ids.append(it["id"])
            if len(top_ids) >= max_top:
                break

    subtitle = WHITESPACE_RE.sub(" ", llm_subtitle).strip()
    if not subtitle:
        top_titles = [
            it["title"] for it in items if it["id"] in top_ids[:2]
        ] or [items[0]["title"]]
        subtitle = truncate_text(" · ".join(top_titles) + ".", 200)

    # Construir sourcesStatus exacto
    counts = Counter(it["source"] for it in items)
    sources_configured = [s["name"] for s in CONFIGURED_SOURCES]
    sources_status: list[dict[str, Any]] = []

    for s_cfg in CONFIGURED_SOURCES:
        sname = s_cfg["name"]
        info = source_notes.get(sname) or {}
        cnt = counts.get(sname, 0)
        if cnt > 0:
            status = "active"
            note = f"{cnt} artículo(s) verificados seleccionados para la edición del {date_str}."
        elif info.get("error"):
            status = "error"
            note = truncate_text(f"No se pudo leer el feed: {info['error']}", 180)
        elif info.get("omittedPaywall"):
            status = "no_new_edition"
            note = "Artículos recientes omitidos por muro de pago sin fuente abierta coincidente verificada."
        else:
            status = "no_new_edition"
            note = "Sin nuevas publicaciones verificadas dentro de la ventana de frescura."
        entry: dict[str, Any] = {
            "name": sname,
            "cadence": s_cfg["cadence"],
            "status": status,
            "itemCount": cnt,
            "note": note,
        }
        if info.get("lastSeenDate"):
            entry["lastSeenDate"] = info["lastSeenDate"]
        sources_status.append(entry)

    # Añadir fuentes de refuerzo solo si están activas en items
    for s_cfg in SUPPLEMENTAL_SOURCES:
        sname = s_cfg["name"]
        cnt = counts.get(sname, 0)
        if cnt == 0:
            continue
        info = source_notes.get(sname) or {}
        entry = {
            "name": sname,
            "cadence": s_cfg["cadence"],
            "status": "active",
            "itemCount": cnt,
            "note": f"{cnt} artículo(s) de refuerzo en abierto verificados.",
        }
        if info.get("lastSeenDate"):
            entry["lastSeenDate"] = info["lastSeenDate"]
        sources_status.append(entry)

    return {
        "schemaVersion": "2.0",
        "editionType": "daily",
        "meta": {
            "id": date_str,
            "title": EDITION_TITLE,
            "subtitle": subtitle,
            "date": date_str,
            "dateDisplay": format_date_display_es(meta_date),
            "sourcesConfigured": sources_configured,
            "sourcesStatus": sources_status,
            "topStoryIds": top_ids,
        },
        "items": items,
    }


def collect_verified_urls(digest: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for item in digest.get("items") or []:
        url = str(item.get("url") or "").strip()
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
        for os_entry in item.get("openSources") or []:
            os_url = str(os_entry.get("url") or "").strip()
            if os_url and os_url not in seen:
                seen.add(os_url)
                urls.append(os_url)
    return urls


def main() -> int:
    parser = argparse.ArgumentParser(description="Genera la edición diaria de AI & WIRED News Radar.")
    parser.add_argument("--repo-dir", type=Path, default=Path("."), help="Raíz del repositorio.")
    parser.add_argument("--date", default=None, help="Fecha de edición YYYY-MM-DD (default: hoy UTC).")
    parser.add_argument("--force", action="store_true", help="Regenera la edición aunque ya exista.")
    parser.add_argument("--dry-run", action="store_true", help="Valida en memoria sin escribir el archivo.")
    parser.add_argument("--verified-urls-out", type=Path, default=None, help="Ruta donde escribir URLs verificadas.")
    parser.add_argument("--max-items", type=int, default=14, help="Máximo de noticias seleccionadas.")
    parser.add_argument(
        "--require-llm",
        action="store_true",
        help="Falla sin escribir la edición si el LLM no pudo curar/traducir los artículos.",
    )
    parser.add_argument(
        "--no-og-fetch",
        action="store_true",
        help="Omite la lectura remota de meta og:image en artículos abiertos sin miniatura RSS.",
    )
    args = parser.parse_args()

    if args.date:
        meta_date = parse_iso_date(args.date)
        if meta_date is None:
            print(f"ERROR: --date inválida: {args.date!r} (use YYYY-MM-DD).", file=sys.stderr)
            return 1
    else:
        meta_date = dt.datetime.now(dt.timezone.utc).date()

    daily_dir = args.repo_dir / "docs" / "data" / "daily"
    out_path = daily_dir / f"{meta_date.isoformat()}.json"

    if out_path.exists() and not args.force and not args.dry_run:
        print(f"SKIP: ya existe la edición diaria {out_path} (usa --force para regenerar).")
        return 0

    raw_by_source: dict[str, list[dict[str, Any]]] = {}
    source_errors: dict[str, str] = {}
    for s_cfg in CONFIGURED_SOURCES + SUPPLEMENTAL_SOURCES:
        sname = s_cfg["name"]
        entries, err = fetch_source(s_cfg)
        raw_by_source[sname] = entries
        if err:
            source_errors[sname] = err
            print(f"WARN: [{sname}] {err}", file=sys.stderr)
        else:
            print(f"FETCH: [{sname}] {len(entries)} entradas leídas.")

    history_urls, history_titles = load_recent_history(daily_dir, meta_date, editions_count=3)
    selected, source_notes = filter_and_select_candidates(
        raw_by_source,
        source_errors,
        meta_date,
        history_urls,
        history_titles,
        max_items=args.max_items,
    )
    print(f"FILTER: {len(selected)} candidatos frescos seleccionados para {meta_date.isoformat()}.")

    if not selected:
        print(
            f"SKIP: no se encontraron noticias nuevas verificadas para {meta_date.isoformat()}.",
            file=sys.stderr,
        )
        return 0

    if not args.no_og_fetch:
        with_img = enrich_candidate_images(selected)
    else:
        with_img = sum(1 for c in selected if clean_image_url(c.get("imageUrl")))
    print(f"IMAGES: {with_img}/{len(selected)} candidatos con imagen de origen verificada.")

    curated_by_cid, llm_subtitle, llm_top_cids, provider = curate_with_llm(selected, meta_date)
    print(f"LLM provider: {provider}")
    if args.require_llm:
        def _is_curated_ok(cid: str) -> bool:
            cur = curated_by_cid.get(cid)
            if not isinstance(cur, dict):
                return False
            return (
                len(str(cur.get("title") or "").strip()) >= 10
                and len(str(cur.get("summary") or "").strip()) >= 60
            )

        curated_selected = [c for c in selected if _is_curated_ok(c["candidate_id"])]
        if (
            provider == "deterministic-fallback"
            or not curated_selected
            or len(curated_selected) * 2 < len(selected)
        ):
            print(
                f"ERROR: --require-llm activo pero la curación LLM falló o dejó demasiados artículos sin traducir "
                f"({len(curated_selected)}/{len(selected)} curados); se aborta para no publicar noticias sin traducir.",
                file=sys.stderr,
            )
            return 1
        if len(curated_selected) < len(selected):
            dropped = len(selected) - len(curated_selected)
            print(
                f"WARN: --require-llm descartó {dropped} artículo(s) sin curación completa "
                f"({len(curated_selected)}/{len(selected)} conservados).",
                file=sys.stderr,
            )
            selected = curated_selected

    digest = assemble_digest(
        selected,
        source_notes,
        curated_by_cid,
        llm_subtitle,
        llm_top_cids,
        meta_date,
        history_titles,
    )

    verified_list = collect_verified_urls(digest)
    verified_set = {normalize_url(u) for u in verified_list}

    errors = validate_digest(
        digest,
        history_dir=daily_dir,
        verified_urls=verified_set,
    )
    if errors:
        print(f"ERROR: la edición generada no pasó la validación ({len(errors)} error(es)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if args.verified_urls_out is not None:
        args.verified_urls_out.parent.mkdir(parents=True, exist_ok=True)
        args.verified_urls_out.write_text("\n".join(verified_list) + "\n", encoding="utf-8")

    if args.dry_run:
        print(
            f"DRY-RUN OK: {len(digest['items'])} noticias válidas para {meta_date.isoformat()} "
            f"(subtitle={digest['meta']['subtitle']!r})."
        )
        return 0

    daily_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(digest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"OK: escrito {out_path} ({len(digest['items'])} noticias, {len(verified_list)} URLs verificadas).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

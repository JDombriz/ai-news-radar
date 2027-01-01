#!/usr/bin/env python3
"""Utilidades de construcción para AI & WIRED News Radar (índice, RSS, búsqueda, tendencias, semanal y artefactos)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from validate_digest import WEEKLY_SOURCES  # noqa: E402

REPO_URL = "https://github.com/JDombriz/ai-news-radar"
PAGES_URL = "https://jdombriz.github.io/ai-news-radar/"

DIGEST_SCRIPT_RE = re.compile(
    r'(<script\s+id="digest-data"\s+type="application/json">)(.*?)(</script>)',
    re.DOTALL | re.IGNORECASE,
)

MONTHS_ES = {
    1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio",
    7: "julio", 8: "agosto", 9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre",
}


def _normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{scheme}://{netloc}{path}{query}"


def _truncate(text: str, max_len: int) -> str:
    cleaned = " ".join(str(text or "").split())
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 1]
    if max_len - 1 < len(cleaned) and not cleaned[max_len - 1].isspace():
        last_space = cut.rfind(" ")
        if last_space >= max_len // 2:
            cut = cut[:last_space]
    return cut.rstrip(" ,;:.…-—") + "…"


def _format_spanish_range(start_d: dt.date, end_d: dt.date, week_num: int) -> str:
    if start_d.year == end_d.year and start_d.month == end_d.month:
        return f"Semana {week_num} · {start_d.day}–{end_d.day} de {MONTHS_ES[end_d.month]} de {end_d.year}"
    if start_d.year == end_d.year:
        return (
            f"Semana {week_num} · {start_d.day} de {MONTHS_ES[start_d.month]} – "
            f"{end_d.day} de {MONTHS_ES[end_d.month]} de {end_d.year}"
        )
    return (
        f"Semana {week_num} · {start_d.day} de {MONTHS_ES[start_d.month]} de {start_d.year} – "
        f"{end_d.day} de {MONTHS_ES[end_d.month]} de {end_d.year}"
    )


def summarize_edition(path: Path, rel_prefix: str) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"WARN: omitiendo {path}: {exc}", file=sys.stderr)
        return None
    meta = data.get("meta")
    items = data.get("items")
    if not isinstance(meta, dict) or not isinstance(items, list):
        return None
    top_ids = meta.get("topStoryIds") or []
    top_title = ""
    if top_ids:
        for item in items:
            if isinstance(item, dict) and item.get("id") == top_ids[0]:
                top_title = item.get("title", "")
                break
    if not top_title and items and isinstance(items[0], dict):
        top_title = items[0].get("title", "")
    return {
        "id": meta.get("id", path.stem),
        "date": meta.get("date", path.stem),
        "dateDisplay": meta.get("dateDisplay", meta.get("date", path.stem)),
        "title": meta.get("title", path.stem),
        "path": f"{rel_prefix}/{path.name}",
        "itemCount": len(items),
        "topTitle": top_title,
    }


def build_rss_feed(daily_dir: Path, out_path: Path, limit: int = 25) -> int:
    """Genera un feed RSS 2.0 válido a partir de las ediciones diarias más recientes."""
    editions = sorted(daily_dir.glob("*.json"), key=lambda p: p.stem, reverse=True)
    seen_urls: set[str] = set()
    entries: list[dict] = []

    for path in editions:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta = data.get("meta") or {}
        fallback_date = meta.get("date") or path.stem
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            entries.append({
                "id": str(item.get("id") or url),
                "title": str(item.get("title") or "Sin titular"),
                "url": url,
                "source": str(item.get("source") or "AI News Radar"),
                "category": str(item.get("category") or "AI"),
                "date": str(item.get("date") or fallback_date),
                "summary": str(item.get("summary") or ""),
                "whyItMatters": str(item.get("whyItMatters") or ""),
                "editionId": str(meta.get("id") or path.stem),
            })
            if len(entries) >= limit:
                break
        if len(entries) >= limit:
            break

    now_rfc = format_datetime(dt.datetime.now(dt.timezone.utc))
    items_xml: list[str] = []
    for e in entries:
        try:
            d = dt.date.fromisoformat(e["date"][:10])
            pub_dt = dt.datetime(d.year, d.month, d.day, 8, 0, 0, tzinfo=dt.timezone.utc)
        except ValueError:
            pub_dt = dt.datetime.now(dt.timezone.utc)
        desc = e["summary"]
        if e["whyItMatters"]:
            desc = f"{desc}\n\nPor qué importa: {e['whyItMatters']}"
        desc = f"{desc}\n\nFuente: {e['source']} · Edición: {e['editionId']}"
        items_xml.append(
            "    <item>\n"
            f"      <title>{xml_escape(e['title'])}</title>\n"
            f"      <link>{xml_escape(e['url'])}</link>\n"
            f'      <guid isPermaLink="false">{xml_escape(e["id"])}</guid>\n'
            f"      <pubDate>{format_datetime(pub_dt)}</pubDate>\n"
            f"      <category>{xml_escape(e['category'])}</category>\n"
            f"      <description>{xml_escape(desc)}</description>\n"
            "    </item>"
        )

    rss_url = f"{PAGES_URL}data/feed.xml"
    xml_doc = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        "    <title>AI &amp; WIRED News Radar</title>\n"
        f"    <link>{xml_escape(PAGES_URL)}</link>\n"
        "    <description>Boletín diario y síntesis semanal curada de actualidad en Inteligencia Artificial y WIRED.</description>\n"
        "    <language>es</language>\n"
        f"    <lastBuildDate>{now_rfc}</lastBuildDate>\n"
        f'    <atom:link href="{xml_escape(rss_url)}" rel="self" type="application/rss+xml" />\n'
        + "\n".join(items_xml)
        + "\n  </channel>\n</rss>\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(xml_doc, encoding="utf-8")
    print(f"OK: {out_path} generado ({len(entries)} entradas RSS).")
    return len(entries)


def build_search_index(daily_dir: Path, out_path: Path) -> int:
    """Genera un índice ligero docs/data/search-index.json para búsqueda global en el archivo."""
    editions = sorted(daily_dir.glob("*.json"), key=lambda p: p.stem, reverse=True)
    items_out: list[dict] = []
    editions_count = 0

    for path in editions:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta = data.get("meta") or {}
        raw_items = data.get("items") or []
        if not isinstance(raw_items, list):
            continue
        editions_count += 1
        edition_id = str(meta.get("id") or path.stem)
        edition_date = str(meta.get("date") or path.stem)
        date_display = str(meta.get("dateDisplay") or edition_date)
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            items_out.append({
                "id": str(item.get("id") or ""),
                "editionId": edition_id,
                "editionDate": edition_date,
                "dateDisplay": date_display,
                "date": str(item.get("date") or edition_date),
                "title": str(item.get("title") or ""),
                "source": str(item.get("source") or ""),
                "coveredBy": [str(s) for s in (item.get("coveredBy") or [item.get("source") or ""]) if s],
                "category": str(item.get("category") or ""),
                "impact": str(item.get("impact") or "Medio"),
                "paywalled": bool(item.get("paywalled")),
                "url": str(item.get("url") or ""),
                "summary": _truncate(item.get("summary") or "", 220),
                "whyItMatters": _truncate(item.get("whyItMatters") or "", 140),
                "tags": [str(t) for t in (item.get("tags") or []) if t],
            })

    payload = {
        "updatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "editionsCount": editions_count,
        "totalItems": len(items_out),
        "items": items_out,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"OK: {out_path} generado ({len(items_out)} noticias en {editions_count} ediciones).")
    return len(items_out)


def build_trends(daily_dir: Path, out_path: Path) -> int:
    """Genera docs/data/trends.json con evolución temporal, categorías y temas emergentes."""
    editions = sorted(daily_dir.glob("*.json"), key=lambda p: p.stem)
    daily_volume: list[dict] = []
    category_totals: Counter[str] = Counter()
    source_totals: Counter[str] = Counter()
    tag_totals: Counter[str] = Counter()
    tag_editions: dict[str, set[str]] = defaultdict(set)
    latest_tags: set[str] = set()
    prev_tags: set[str] = set()

    for idx, path in enumerate(editions):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        meta = data.get("meta") or {}
        raw_items = data.get("items") or []
        if not isinstance(raw_items, list):
            continue
        ed_id = str(meta.get("id") or path.stem)
        ed_date = str(meta.get("date") or path.stem)
        cat_day: Counter[str] = Counter()
        ed_tags: set[str] = set()
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            cat = str(item.get("category") or "Sin categoría")
            cat_day[cat] += 1
            category_totals[cat] += 1
            for src in item.get("coveredBy") or [item.get("source") or ""]:
                if src:
                    source_totals[str(src)] += 1
            for tg in item.get("tags") or []:
                if tg:
                    t_str = str(tg)
                    tag_totals[t_str] += 1
                    tag_editions[t_str].add(ed_id)
                    ed_tags.add(t_str)
        daily_volume.append({
            "id": ed_id,
            "date": ed_date,
            "dateDisplay": str(meta.get("dateDisplay") or ed_date),
            "total": len(raw_items),
            "categories": dict(cat_day),
        })
        if idx == len(editions) - 1:
            latest_tags = ed_tags
        else:
            prev_tags.update(ed_tags)

    top_tags = [
        {
            "tag": tag,
            "count": count,
            "editionsCount": len(tag_editions[tag]),
            "inLatest": tag in latest_tags,
            "isNewInLatest": (tag in latest_tags) and (tag not in prev_tags) and bool(prev_tags),
        }
        for tag, count in tag_totals.most_common(12)
    ]

    emerging_tags = [
        {
            "tag": tag,
            "count": tag_totals[tag],
            "editionsCount": 1,
            "inLatest": True,
            "isNewInLatest": True,
        }
        for tag in sorted(
            (tg for tg in latest_tags if tg not in prev_tags and bool(prev_tags)),
            key=lambda tg: (-tag_totals[tg], tg.lower()),
        )[:8]
    ]

    payload = {
        "updatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "editionsCount": len(daily_volume),
        "totalItems": sum(d["total"] for d in daily_volume),
        "dailyVolume": daily_volume,
        "categoryTotals": dict(category_totals.most_common()),
        "sourceTotals": dict(source_totals.most_common()),
        "topTags": top_tags,
        "emergingTags": emerging_tags,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"OK: {out_path} generado ({len(daily_volume)} ediciones analizadas).")
    return len(daily_volume)


def cmd_rebuild_index(repo_dir: Path) -> int:
    daily_dir = repo_dir / "docs" / "data" / "daily"
    weekly_dir = repo_dir / "docs" / "data" / "weekly"
    daily_dir.mkdir(parents=True, exist_ok=True)
    weekly_dir.mkdir(parents=True, exist_ok=True)

    daily_entries = [
        entry
        for p in daily_dir.glob("*.json")
        if (entry := summarize_edition(p, "data/daily")) is not None
    ]
    daily_entries.sort(key=lambda e: (e["date"], e["id"]), reverse=True)

    weekly_entries = [
        entry
        for p in weekly_dir.glob("*.json")
        if (entry := summarize_edition(p, "data/weekly")) is not None
    ]
    weekly_entries.sort(key=lambda e: (e["date"], e["id"]), reverse=True)

    index_payload = {
        "updatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repoUrl": REPO_URL,
        "pagesUrl": PAGES_URL,
        "latestDaily": daily_entries[0]["id"] if daily_entries else None,
        "latestWeekly": weekly_entries[0]["id"] if weekly_entries else None,
        "daily": daily_entries,
        "weekly": weekly_entries,
    }

    out_path = repo_dir / "docs" / "data" / "index.json"
    out_path.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"OK: {out_path} generado ({len(daily_entries)} diarias, {len(weekly_entries)} semanales).")
    build_rss_feed(daily_dir, repo_dir / "docs" / "data" / "feed.xml")
    build_search_index(daily_dir, repo_dir / "docs" / "data" / "search-index.json")
    build_trends(daily_dir, repo_dir / "docs" / "data" / "trends.json")
    return 0


def cmd_build_artifact(data_path: Path, template_path: Path, output_path: Path) -> int:
    data = json.loads(data_path.read_text(encoding="utf-8"))
    template_html = template_path.read_text(encoding="utf-8")

    safe_json = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")

    def replacer(match: re.Match[str]) -> str:
        return f"{match.group(1)}\n{safe_json}\n  {match.group(3)}"

    rendered, count = DIGEST_SCRIPT_RE.subn(replacer, template_html, count=1)
    if count != 1:
        print("ERROR: no se encontró el bloque <script id=\"digest-data\" type=\"application/json\"> en la plantilla.", file=sys.stderr)
        return 1

    meta = data.get("meta", {})
    page_title = meta.get("title")
    page_date = meta.get("dateDisplay") or meta.get("date")
    if page_title and page_date:
        rendered = re.sub(
            r"<title>.*?</title>",
            f"<title>{page_title} | {page_date}</title>",
            rendered,
            count=1,
            flags=re.DOTALL | re.IGNORECASE,
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered, encoding="utf-8")
    print(f"OK: artefacto autocontenido escrito en {output_path}.")
    return 0


def cmd_build_weekly(
    daily_dir: Path,
    start_str: str,
    end_str: str,
    edition_id: str,
    output_path: Path,
    max_items: int = 14,
) -> int:
    """Construye una edición semanal válida (esquema v2.0) a partir del histórico diario."""
    start_date = dt.date.fromisoformat(start_str)
    end_date = dt.date.fromisoformat(end_str)
    if start_date > end_date:
        print("ERROR: --start debe ser <= --end.", file=sys.stderr)
        return 1

    included_editions: list[str] = []
    sources_configured: list[str] = []
    cadence_map: dict[str, str] = {}
    by_day: dict[str, Counter[str]] = defaultdict(Counter)
    cat_all: Counter[str] = Counter()
    tag_all: Counter[str] = Counter()
    source_all: Counter[str] = Counter()
    dedup_items: dict[str, dict] = {}
    total_raw = 0

    for path in sorted(daily_dir.glob("*.json")):
        try:
            d = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if not (start_date <= d <= end_date):
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        meta = payload.get("meta") or {}
        included_editions.append(str(meta.get("id") or path.stem))
        for sname in meta.get("sourcesConfigured") or []:
            if sname not in sources_configured:
                sources_configured.append(sname)
        for st in meta.get("sourcesStatus") or []:
            if isinstance(st, dict) and st.get("name") and st.get("cadence"):
                cadence_map[st["name"]] = st["cadence"]

        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                continue
            total_raw += 1
            cat = str(item.get("category") or "")
            cat_all[cat] += 1
            by_day[d.isoformat()][cat] += 1
            for tg in item.get("tags") or []:
                tag_all[str(tg)] += 1
            for src in item.get("coveredBy") or [item.get("source") or ""]:
                if src:
                    source_all[str(src)] += 1

            url = str(item.get("url") or "").strip()
            key = _normalize_url(url) if url else str(item.get("id") or "")
            impact = item.get("impact", "Medio")
            cov = item.get("coveredBy") or [item.get("source", "")]
            score = len(cov) + (3 if impact == "Alto" else 1 if impact == "Medio" else 0) + (1 if item.get("isUpdate") else 0)
            existing = dedup_items.get(key)
            if existing is None or score > existing["_score"] or (score == existing["_score"] and str(item.get("date", "")) > str(existing["item"].get("date", ""))):
                dedup_items[key] = {"item": dict(item), "_score": score}

    if not included_editions:
        print(f"ERROR: no se encontraron ediciones diarias entre {start_str} y {end_str}.", file=sys.stderr)
        return 1

    # Ordenar candidatos por puntuación editorial y fecha
    ranked = sorted(
        dedup_items.values(),
        key=lambda r: (r["_score"], str(r["item"].get("date", ""))),
        reverse=True,
    )

    # Garantizar diversidad de categorías (al menos 1 por categoría presente)
    selected: list[dict] = []
    used_ids: set[str] = set()
    seen_cats: set[str] = set()
    for r in ranked:
        it = r["item"]
        cat = str(it.get("category") or "")
        if cat not in seen_cats and len(selected) < max_items:
            selected.append(it)
            used_ids.add(str(it.get("id") or ""))
            seen_cats.add(cat)
    for r in ranked:
        if len(selected) >= max_items:
            break
        it = r["item"]
        iid = str(it.get("id") or "")
        if iid not in used_ids:
            selected.append(it)
            used_ids.add(iid)

    # Reordenar selección final por puntuación para topStoryIds
    score_by_id = {str(r["item"].get("id") or ""): r["_score"] for r in ranked}
    selected.sort(key=lambda it: (score_by_id.get(str(it.get("id") or ""), 0), str(it.get("date", ""))), reverse=True)

    # Normalizar fechas de ítem dentro del rango semanal (el validador exige +-1 día sobre weekRange)
    for it in selected:
        item_dt = dt.date.fromisoformat(str(it["date"]))
        if item_dt < start_date:
            it["date"] = start_str
        elif item_dt > end_date:
            it["date"] = end_str

    selected_counts = Counter(str(it.get("source") or "") for it in selected)
    if not sources_configured:
        sources_configured = sorted(selected_counts.keys())
    sources_status = []
    for sname in sources_configured:
        cnt = selected_counts.get(sname, 0)
        cad = cadence_map.get(sname, "weekly" if sname in WEEKLY_SOURCES else "daily")
        sources_status.append({
            "name": sname,
            "cadence": cad,
            "status": "active" if cnt > 0 else "no_new_edition",
            "itemCount": cnt,
            "note": (
                f"{cnt} {'historia destacada' if cnt == 1 else 'historias destacadas'} en la selección semanal."
                if cnt > 0
                else "Sin piezas seleccionadas en el corte semanal."
            ),
        })

    configured_set = set(sources_configured)
    for sname in sorted(selected_counts.keys()):
        if sname in configured_set:
            continue
        cnt = selected_counts[sname]
        if cnt <= 0:
            continue
        sources_status.append({
            "name": sname,
            "cadence": cadence_map.get(sname, "weekly" if sname in WEEKLY_SOURCES else "daily"),
            "status": "active",
            "itemCount": cnt,
            "note": f"{cnt} {'historia destacada' if cnt == 1 else 'historias destacadas'} de refuerzo en la selección semanal.",
        })

    top_story_ids = [str(it["id"]) for it in selected[: min(4, len(selected))]]
    top_cats = cat_all.most_common(3)
    top_tags_list = [t for t, _ in tag_all.most_common(6)]

    # Construir 3 tendencias dominantes basadas en datos reales de la semana
    dominant_trends = []
    for cat_name, cat_cnt in top_cats:
        cat_items = [it for it in selected if it.get("category") == cat_name]
        sample_titles = "; ".join(_truncate(it.get("title", ""), 68) for it in cat_items[:2])
        cat_tags = Counter(tg for it in cat_items for tg in (it.get("tags") or []))
        top_t = ", ".join(t for t, _ in cat_tags.most_common(3))
        lead_clause = f", liderado por: {sample_titles}" if sample_titles else ""
        if lead_clause and not lead_clause.endswith(("…", ".")):
            lead_clause += "."
        elif not lead_clause:
            lead_clause = "."
        dominant_trends.append({
            "title": f"{cat_name} ({cat_cnt} noticias)",
            "summary": (
                f"Concentró el eje de la semana alrededor de {top_t or 'múltiples frentes'}"
                f"{lead_clause}"
            ),
        })
    while len(dominant_trends) < 3:
        dominant_trends.append({
            "title": "Cobertura transversal de la semana",
            "summary": f"Etiquetas recurrentes en la ventana analizada: {', '.join(top_tags_list[:4]) or 'IA generativa'}.",
        })

    lead_titles = [_truncate(it.get("title", ""), 72) for it in selected[:3]]
    subtitle = _truncate(" · ".join(lead_titles), 210)
    top_cat_summary = ", ".join(f"{c} ({n})" for c, n in top_cats)
    exec_summary = (
        f"Síntesis automática de {len(included_editions)} ediciones diarias ({start_str} a {end_str}) "
        f"con {total_raw} noticias analizadas y {len(selected)} hitos seleccionados por impacto y cobertura multi-fuente. "
        f"Las categorías con mayor volumen fueron {top_cat_summary}, con foco recurrente en "
        f"{', '.join(top_tags_list[:5]) or 'modelos frontera e infraestructura'}."
    )

    category_evolution = [
        {"date": day, "categories": dict(counts)}
        for day, counts in sorted(by_day.items())
    ]

    week_num = end_date.isocalendar().week
    weekly_payload = {
        "schemaVersion": "2.0",
        "editionType": "weekly",
        "meta": {
            "id": edition_id,
            "title": "AI & WIRED News Radar",
            "subtitle": subtitle,
            "date": end_str,
            "dateDisplay": _format_spanish_range(start_date, end_date, week_num),
            "sourcesConfigured": sources_configured,
            "sourcesStatus": sources_status,
            "topStoryIds": top_story_ids,
            "weekRange": {"start": start_str, "end": end_str},
            "dailyEditionsIncluded": included_editions,
            "weeklyHighlights": {
                "executiveSummary": exec_summary,
                "dominantTrends": dominant_trends[:3],
                "categoryEvolution": category_evolution,
            },
        },
        "items": selected,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(weekly_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"OK: {output_path} generado ({len(selected)} noticias de {len(included_editions)} ediciones diarias).")
    return 0


def cmd_weekly_stats(daily_dir: Path, start_str: str, end_str: str) -> int:
    start_date = dt.date.fromisoformat(start_str)
    end_date = dt.date.fromisoformat(end_str)
    if start_date > end_date:
        print("ERROR: --start debe ser <= --end.", file=sys.stderr)
        return 1

    daily_editions: list[str] = []
    category_totals: Counter[str] = Counter()
    source_totals: Counter[str] = Counter()
    tag_totals: Counter[str] = Counter()
    by_day: dict[str, Counter[str]] = defaultdict(Counter)
    high_impact_or_multi: list[dict] = []
    total_items = 0
    paywalled_total = 0

    for path in sorted(daily_dir.glob("*.json")):
        try:
            d = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if not (start_date <= d <= end_date):
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        daily_editions.append(payload.get("meta", {}).get("id", path.stem))
        for item in payload.get("items", []):
            total_items += 1
            cat = item.get("category", "Sin categoría")
            category_totals[cat] += 1
            by_day[d.isoformat()][cat] += 1
            if item.get("paywalled"):
                paywalled_total += 1
            for src in item.get("coveredBy") or [item.get("source", "")]:
                if src:
                    source_totals[src] += 1
            for tag in item.get("tags") or []:
                tag_totals[tag] += 1
            covered_count = len(item.get("coveredBy") or [])
            if item.get("impact") == "Alto" or covered_count >= 2:
                high_impact_or_multi.append({
                    "edition": path.stem,
                    "id": item.get("id"),
                    "title": item.get("title"),
                    "source": item.get("source"),
                    "coveredBy": item.get("coveredBy"),
                    "url": item.get("url"),
                    "category": cat,
                    "date": item.get("date"),
                    "impact": item.get("impact"),
                    "summary": item.get("summary"),
                    "whyItMatters": item.get("whyItMatters"),
                    "tags": item.get("tags"),
                    "paywalled": item.get("paywalled"),
                    "openSources": item.get("openSources"),
                    "coverageScore": covered_count + (2 if item.get("impact") == "Alto" else 0),
                })

    category_evolution = [
        {"date": day, "categories": dict(counts)}
        for day, counts in sorted(by_day.items())
    ]
    high_impact_or_multi.sort(key=lambda x: (x["coverageScore"], x["date"]), reverse=True)

    result = {
        "weekRange": {"start": start_str, "end": end_str},
        "dailyEditionsIncluded": daily_editions,
        "daysCount": len(daily_editions),
        "totalItems": total_items,
        "paywalledItems": paywalled_total,
        "categoryTotals": dict(category_totals.most_common()),
        "sourceCoverageTotals": dict(source_totals.most_common()),
        "topTags": [{"tag": t, "count": c} for t, c in tag_totals.most_common(20)],
        "categoryEvolution": category_evolution,
        "topCandidates": high_impact_or_multi[:25],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generador del sitio AI & WIRED News Radar.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_idx = sub.add_parser("rebuild-index", help="Regenera index.json, feed.xml, search-index.json y trends.json.")
    p_idx.add_argument("--repo-dir", type=Path, default=Path("."), help="Raíz del repositorio.")

    p_art = sub.add_parser("build-artifact", help="Genera un HTML autocontenido con JSON embebido.")
    p_art.add_argument("--data", type=Path, required=True, help="JSON validado.")
    p_art.add_argument("--template", type=Path, required=True, help="Plantilla HTML.")
    p_art.add_argument("--output", type=Path, required=True, help="HTML de salida.")

    p_wk = sub.add_parser("weekly-stats", help="Calcula estadísticas deterministas de una semana.")
    p_wk.add_argument("--daily-dir", type=Path, default=Path("docs/data/daily"))
    p_wk.add_argument("--start", required=True, help="Fecha inicial YYYY-MM-DD.")
    p_wk.add_argument("--end", required=True, help="Fecha final YYYY-MM-DD.")

    p_bw = sub.add_parser("build-weekly", help="Genera una edición semanal válida (esquema v2.0).")
    p_bw.add_argument("--daily-dir", type=Path, default=Path("docs/data/daily"))
    p_bw.add_argument("--start", required=True, help="Fecha inicial YYYY-MM-DD.")
    p_bw.add_argument("--end", required=True, help="Fecha final YYYY-MM-DD.")
    p_bw.add_argument("--id", required=True, help="Identificador semanal, p.ej. 2026-W52.")
    p_bw.add_argument("--output", type=Path, required=True, help="Archivo JSON semanal de salida.")
    p_bw.add_argument("--max-items", type=int, default=14, help="Máximo de noticias en la selección.")

    args = parser.parse_args()
    if args.command == "rebuild-index":
        return cmd_rebuild_index(args.repo_dir)
    if args.command == "build-artifact":
        return cmd_build_artifact(args.data, args.template, args.output)
    if args.command == "weekly-stats":
        return cmd_weekly_stats(args.daily_dir, args.start, args.end)
    if args.command == "build-weekly":
        return cmd_build_weekly(args.daily_dir, args.start, args.end, args.id, args.output, args.max_items)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Utilidades de construcción para AI & WIRED News Radar (índice, artefacto y stats semanales)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO_URL = "https://github.com/JDombriz/ai-news-radar"
PAGES_URL = "https://jdombriz.github.io/ai-news-radar/"

DIGEST_SCRIPT_RE = re.compile(
    r'(<script\s+id="digest-data"\s+type="application/json">)(.*?)(</script>)',
    re.DOTALL | re.IGNORECASE,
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
    return 0


def cmd_build_artifact(data_path: Path, template_path: Path, output_path: Path) -> int:
    data = json.loads(data_path.read_text(encoding="utf-8"))
    template_html = template_path.read_text(encoding="utf-8")

    # Escapar "</" para impedir cierre accidental de la etiqueta <script>
    safe_json = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")

    def replacer(match: re.Match[str]) -> str:
        return f"{match.group(1)}\n{safe_json}\n  {match.group(3)}"

    rendered, count = DIGEST_SCRIPT_RE.subn(replacer, template_html, count=1)
    if count != 1:
        print("ERROR: no se encontró el bloque <script id=\"digest-data\" type=\"application/json\"> en la plantilla.", file=sys.stderr)
        return 1

    # Actualizar <title> si el JSON define meta.title y meta.dateDisplay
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

    p_idx = sub.add_parser("rebuild-index", help="Regenera docs/data/index.json.")
    p_idx.add_argument("--repo-dir", type=Path, default=Path("."), help="Raíz del repositorio.")

    p_art = sub.add_parser("build-artifact", help="Genera un HTML autocontenido con JSON embebido.")
    p_art.add_argument("--data", type=Path, required=True, help="JSON validado.")
    p_art.add_argument("--template", type=Path, required=True, help="Plantilla HTML.")
    p_art.add_argument("--output", type=Path, required=True, help="HTML de salida.")

    p_wk = sub.add_parser("weekly-stats", help="Calcula estadísticas deterministas de una semana.")
    p_wk.add_argument("--daily-dir", type=Path, default=Path("docs/data/daily"))
    p_wk.add_argument("--start", required=True, help="Fecha inicial YYYY-MM-DD.")
    p_wk.add_argument("--end", required=True, help="Fecha final YYYY-MM-DD.")

    args = parser.parse_args()
    if args.command == "rebuild-index":
        return cmd_rebuild_index(args.repo_dir)
    if args.command == "build-artifact":
        return cmd_build_artifact(args.data, args.template, args.output)
    if args.command == "weekly-stats":
        return cmd_weekly_stats(args.daily_dir, args.start, args.end)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

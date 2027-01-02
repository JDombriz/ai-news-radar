#!/usr/bin/env python3
"""Validador estricto para ediciones diarias y semanales (esquema v2.0)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

VALID_CATEGORIES = {
    "Modelos y Lanzamientos",
    "Agentes y Producto",
    "Investigación y Papers",
    "Open-Source y Herramientas",
    "Seguridad y Regulación",
    "Hardware y Negocio",
}

VALID_IMPACTS = {"Alto", "Medio", "Contexto"}
VALID_CADENCES = {"daily", "weekly"}
VALID_STATUSES = {"active", "no_new_edition", "error"}
WEEKLY_SOURCES = {
    "DeepLearning.AI (The Batch)",
    "Ahead of AI (Sebastian Raschka)",
    "Import AI (Jack Clark)",
}
PAYWALLED_DOMAINS = {"wired.com", "technologyreview.com"}

BLOCKED_HOME_URLS = {
    "https://www.wired.com",
    "https://wired.com",
    "https://www.theverge.com",
    "https://www.theverge.com/ai-artificial-intelligence",
    "https://arstechnica.com",
    "https://arstechnica.com/ai",
    "https://venturebeat.com",
    "https://venturebeat.com/category/ai",
    "https://www.technologyreview.com",
    "https://www.technologyreview.com/topic/artificial-intelligence",
    "https://www.deeplearning.ai/the-batch",
    "https://simonwillison.net",
    "https://magazine.sebastianraschka.com",
    "https://sebastianraschka.com",
    "https://importai.substack.com",
    "https://jack-clark.net",
    "https://huggingface.co/blog",
    "https://huggingface.co/papers",
    "https://deepmind.google",
    "https://deepmind.google/blog",
    "https://openai.com/news",
    "https://techcrunch.com/category/artificial-intelligence",
}

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TOKEN_RE = re.compile(r"[\wáéíóúüñ]+", re.IGNORECASE)
STOPWORDS = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al",
    "a", "en", "por", "para", "con", "sin", "sobre", "y", "o", "que", "su",
    "sus", "se", "es", "son", "como", "más", "mas", "tras", "ante", "the",
    "and", "for", "with", "from", "into", "that", "this", "its", "of", "in",
    "on", "to", "at", "by", "an", "as",
}


def is_valid_http_url(url: object) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc) and "." in parsed.netloc


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{scheme}://{netloc}{path}{query}"


def normalize_url_base(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return f"{scheme}://{netloc}{path}"


def bare_domain(url: str) -> str:
    host = urlparse(url.strip()).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def parse_iso_date(value: object) -> dt.date | None:
    if not isinstance(value, str) or not ISO_DATE_RE.match(value.strip()):
        return None
    try:
        return dt.date.fromisoformat(value.strip())
    except ValueError:
        return None


def title_tokens(title: str) -> set[str]:
    return {
        tok.lower()
        for tok in TOKEN_RE.findall(title)
        if len(tok) > 2 and tok.lower() not in STOPWORDS
    }


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def load_verified_urls(path: Path) -> set[str]:
    urls: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        urls.add(normalize_url(stripped))
    return urls


def validate_digest(
    data: dict,
    history_dir: Path | None = None,
    verified_urls: set[str] | None = None,
    max_age_days: int = 3,
    max_age_weekly_days: int = 7,
) -> list[str]:
    errors: list[str] = []

    if not isinstance(data, dict):
        return ["La raíz del JSON debe ser un objeto."]

    if data.get("schemaVersion") != "2.0":
        errors.append(f"schemaVersion debe ser '2.0', recibido: {data.get('schemaVersion')!r}")

    edition_type = data.get("editionType")
    if edition_type not in {"daily", "weekly"}:
        errors.append(f"editionType debe ser 'daily' o 'weekly', recibido: {edition_type!r}")

    meta = data.get("meta")
    items = data.get("items")
    if not isinstance(meta, dict):
        errors.append("meta debe ser un objeto.")
        return errors
    if not isinstance(items, list) or len(items) == 0:
        errors.append("items debe ser una lista no vacía.")
        return errors

    for key in ("id", "title", "subtitle", "date", "dateDisplay"):
        if not isinstance(meta.get(key), str) or not meta[key].strip():
            errors.append(f"meta.{key} debe ser un string no vacío.")

    meta_date = parse_iso_date(meta.get("date"))
    if meta_date is None:
        errors.append(f"meta.date debe tener formato YYYY-MM-DD, recibido: {meta.get('date')!r}")

    sources_configured = meta.get("sourcesConfigured")
    if not isinstance(sources_configured, list) or len(sources_configured) == 0 or not all(
        isinstance(s, str) and s.strip() for s in sources_configured
    ):
        errors.append("meta.sourcesConfigured debe ser una lista no vacía de strings.")

    sources_status = meta.get("sourcesStatus")
    if not isinstance(sources_status, list) or len(sources_status) == 0:
        errors.append("meta.sourcesStatus debe ser una lista no vacía.")

    if edition_type == "weekly":
        week_range = meta.get("weekRange")
        if not isinstance(week_range, dict):
            errors.append("meta.weekRange es obligatorio en editionType='weekly'.")
        else:
            wr_start = parse_iso_date(week_range.get("start"))
            wr_end = parse_iso_date(week_range.get("end"))
            if wr_start is None or wr_end is None or wr_start > wr_end:
                errors.append("meta.weekRange debe tener fechas start <= end en formato YYYY-MM-DD.")
        if not isinstance(meta.get("dailyEditionsIncluded"), list):
            errors.append("meta.dailyEditionsIncluded debe ser una lista en editionType='weekly'.")
        highlights = meta.get("weeklyHighlights")
        if not isinstance(highlights, dict):
            errors.append("meta.weeklyHighlights es obligatorio en editionType='weekly'.")
        else:
            if not isinstance(highlights.get("executiveSummary"), str) or not highlights["executiveSummary"].strip():
                errors.append("meta.weeklyHighlights.executiveSummary debe ser un string no vacío.")
            if not isinstance(highlights.get("dominantTrends"), list) or len(highlights["dominantTrends"]) == 0:
                errors.append("meta.weeklyHighlights.dominantTrends debe ser una lista no vacía.")
            if not isinstance(highlights.get("categoryEvolution"), list):
                errors.append("meta.weeklyHighlights.categoryEvolution debe ser una lista.")

    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    source_counter: Counter[str] = Counter()

    required_item_fields = (
        "id", "title", "source", "coveredBy", "url", "urlSource", "urlVerified",
        "category", "date", "impact", "isUpdate", "updateNote", "paywalled",
        "summary", "whyItMatters", "tags", "openSources",
    )

    wr_start_dt = parse_iso_date(meta.get("weekRange", {}).get("start")) if edition_type == "weekly" and isinstance(meta.get("weekRange"), dict) else None
    wr_end_dt = parse_iso_date(meta.get("weekRange", {}).get("end")) if edition_type == "weekly" and isinstance(meta.get("weekRange"), dict) else None

    for idx, item in enumerate(items):
        label = f"items[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{label} debe ser un objeto.")
            continue

        item_id = item.get("id")
        if isinstance(item_id, str) and item_id.strip():
            label = f"items[{idx}] ({item_id})"

        for field in required_item_fields:
            if field not in item:
                errors.append(f"{label}: falta campo obligatorio '{field}'.")

        if not isinstance(item_id, str) or not item_id.strip():
            errors.append(f"{label}: id inválido.")
        elif item_id in seen_ids:
            errors.append(f"{label}: id duplicado '{item_id}'.")
        else:
            seen_ids.add(item_id)

        title = item.get("title")
        if not isinstance(title, str) or len(title.strip()) < 10:
            errors.append(f"{label}: title debe tener al menos 10 caracteres.")

        source = item.get("source")
        if not isinstance(source, str) or not source.strip():
            errors.append(f"{label}: source inválido.")
        else:
            source_counter[source] += 1

        covered_by = item.get("coveredBy")
        if not isinstance(covered_by, list) or len(covered_by) == 0 or not all(
            isinstance(c, str) and c.strip() for c in covered_by
        ):
            errors.append(f"{label}: coveredBy debe ser una lista no vacía de strings.")
        elif isinstance(source, str) and source not in covered_by:
            errors.append(f"{label}: coveredBy debe incluir la fuente principal '{source}'.")

        url = item.get("url")
        if not is_valid_http_url(url):
            errors.append(f"{label}: url inválida ({url!r}).")
        else:
            norm_url = normalize_url(url)
            base_url = normalize_url_base(url)
            if base_url in BLOCKED_HOME_URLS:
                errors.append(f"{label}: url apunta a una portada o índice genérico prohibido ({url}).")
            if norm_url in seen_urls:
                errors.append(f"{label}: url duplicada ({url}).")
            else:
                seen_urls.add(norm_url)
            if verified_urls is not None and norm_url not in verified_urls:
                errors.append(f"{label}: url no encontrada en --verified-urls-file ({url}).")

        if not isinstance(item.get("urlSource"), str) or not item["urlSource"].strip():
            errors.append(f"{label}: urlSource debe ser un string no vacío.")

        if item.get("urlVerified") is not True:
            errors.append(f"{label}: urlVerified debe ser true.")

        if item.get("category") not in VALID_CATEGORIES:
            errors.append(f"{label}: category inválida ({item.get('category')!r}).")

        if item.get("impact") not in VALID_IMPACTS:
            errors.append(f"{label}: impact inválido ({item.get('impact')!r}).")

        is_update = item.get("isUpdate")
        if not isinstance(is_update, bool):
            errors.append(f"{label}: isUpdate debe ser booleano.")
        elif is_update and (not isinstance(item.get("updateNote"), str) or not item["updateNote"].strip()):
            errors.append(f"{label}: updateNote es obligatorio cuando isUpdate es true.")
        elif not isinstance(item.get("updateNote"), str):
            errors.append(f"{label}: updateNote debe ser string.")

        item_date = parse_iso_date(item.get("date"))
        if item_date is None:
            errors.append(f"{label}: date inválida ({item.get('date')!r}), use YYYY-MM-DD.")
        elif edition_type == "daily" and meta_date is not None:
            age_days = (meta_date - item_date).days
            if age_days < -1:
                errors.append(f"{label}: fecha futura respecto a meta.date ({item['date']} > {meta['date']}).")
            limit = max_age_weekly_days if source in WEEKLY_SOURCES else max_age_days
            if age_days > limit:
                kind = "semanal" if source in WEEKLY_SOURCES else "diaria"
                errors.append(
                    f"{label}: artículo de fuente {kind} demasiado antiguo ({age_days} días > máximo {limit}, fecha {item['date']})."
                )
        elif edition_type == "weekly" and wr_start_dt and wr_end_dt:
            if item_date < (wr_start_dt - dt.timedelta(days=1)) or item_date > (wr_end_dt + dt.timedelta(days=1)):
                errors.append(
                    f"{label}: date ({item['date']}) fuera de weekRange ({wr_start_dt}..{wr_end_dt})."
                )

        summary = item.get("summary")
        if not isinstance(summary, str) or len(summary.strip()) < 60:
            errors.append(f"{label}: summary debe tener al menos 60 caracteres.")

        why = item.get("whyItMatters")
        if not isinstance(why, str) or len(why.strip()) < 20:
            errors.append(f"{label}: whyItMatters debe tener al menos 20 caracteres.")

        tags = item.get("tags")
        if not isinstance(tags, list) or not (2 <= len(tags) <= 6) or not all(
            isinstance(t, str) and t.strip() for t in tags
        ):
            errors.append(f"{label}: tags debe contener entre 2 y 6 strings no vacíos.")

        paywalled = item.get("paywalled")
        if not isinstance(paywalled, bool):
            errors.append(f"{label}: paywalled debe ser booleano.")

        open_sources = item.get("openSources")
        if not isinstance(open_sources, list):
            errors.append(f"{label}: openSources debe ser una lista.")
        else:
            item_domain = bare_domain(url) if is_valid_http_url(url) else ""
            has_distinct_open = False
            for oidx, os_entry in enumerate(open_sources):
                if not isinstance(os_entry, dict):
                    errors.append(f"{label}: openSources[{oidx}] debe ser un objeto.")
                    continue
                os_name = os_entry.get("name")
                os_url = os_entry.get("url")
                if not isinstance(os_name, str) or not os_name.strip():
                    errors.append(f"{label}: openSources[{oidx}].name inválido.")
                if not is_valid_http_url(os_url):
                    errors.append(f"{label}: openSources[{oidx}].url inválida ({os_url!r}).")
                else:
                    norm_os = normalize_url(os_url)
                    if verified_urls is not None and norm_os not in verified_urls:
                        errors.append(f"{label}: openSources[{oidx}].url no está en --verified-urls-file ({os_url}).")
                    os_domain = bare_domain(os_url)
                    if os_domain not in PAYWALLED_DOMAINS and os_domain != item_domain:
                        has_distinct_open = True
            if paywalled is True and not has_distinct_open:
                errors.append(
                    f"{label}: artículo paywalled debe incluir al menos una fuente abierta de dominio distinto en openSources."
                )

        if "imageUrl" in item and item["imageUrl"] is not None and item["imageUrl"] != "":
            img_url = item["imageUrl"]
            if (
                not isinstance(img_url, str)
                or any(ch.isspace() for ch in img_url.strip())
                or not is_valid_http_url(img_url)
                or urlparse(img_url.strip()).scheme.lower() != "https"
            ):
                errors.append(f"{label}: imageUrl inválida ({img_url!r}); debe ser una URL https:// válida.")

        if "imageSource" in item and item["imageSource"] is not None and not isinstance(item["imageSource"], str):
            errors.append(f"{label}: imageSource debe ser un string.")

    # Validar topStoryIds
    top_ids = meta.get("topStoryIds")
    if not isinstance(top_ids, list):
        errors.append("meta.topStoryIds debe ser una lista de IDs.")
    else:
        if edition_type == "daily":
            min_top = min(2, len(items))
            max_top = 3
        else:
            min_top = min(3, len(items))
            max_top = 5
        if not (min_top <= len(top_ids) <= max_top):
            errors.append(f"meta.topStoryIds debe tener entre {min_top} y {max_top} IDs, tiene {len(top_ids)}.")
        if len(set(top_ids)) != len(top_ids):
            errors.append("meta.topStoryIds contiene IDs duplicados.")
        for tid in top_ids:
            if tid not in seen_ids:
                errors.append(f"meta.topStoryIds referencia un id inexistente: '{tid}'.")

    # Consistencia de sourcesStatus
    if isinstance(sources_status, list):
        seen_status_names: set[str] = set()
        for sidx, entry in enumerate(sources_status):
            if not isinstance(entry, dict):
                errors.append(f"meta.sourcesStatus[{sidx}] debe ser un objeto.")
                continue
            name = entry.get("name")
            cadence = entry.get("cadence")
            status = entry.get("status")
            count = entry.get("itemCount")
            if not isinstance(name, str) or not name.strip():
                errors.append(f"meta.sourcesStatus[{sidx}].name inválido.")
                continue
            if name in seen_status_names:
                errors.append(f"meta.sourcesStatus tiene entrada duplicada para '{name}'.")
            seen_status_names.add(name)
            if cadence not in VALID_CADENCES:
                errors.append(f"meta.sourcesStatus[{name}].cadence inválida: {cadence!r}.")
            if status not in VALID_STATUSES:
                errors.append(f"meta.sourcesStatus[{name}].status inválido: {status!r}.")
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                errors.append(f"meta.sourcesStatus[{name}].itemCount debe ser entero >= 0.")
                continue
            actual = source_counter.get(name, 0)
            if status == "no_new_edition" and count != 0:
                errors.append(f"meta.sourcesStatus[{name}]: status='no_new_edition' exige itemCount=0 (tiene {count}).")
            if status == "active" and count != actual:
                errors.append(
                    f"meta.sourcesStatus[{name}]: itemCount={count} no coincide con ítems cuya source=='{name}' ({actual})."
                )
            if status != "active" and actual > 0:
                errors.append(
                    f"meta.sourcesStatus[{name}]: status='{status}' pero existen {actual} ítems con source=='{name}'."
                )

    # Deduplicación histórica (solo daily)
    if edition_type == "daily" and history_dir is not None and history_dir.is_dir() and meta_date is not None:
        candidates: list[tuple[dt.date, Path]] = []
        for path in history_dir.glob("*.json"):
            pdate = parse_iso_date(path.stem)
            if pdate is not None and pdate < meta_date:
                candidates.append((pdate, path))
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        for _, prev_path in candidates[:3]:
            try:
                prev_data = json.loads(prev_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"No se pudo leer histórico previo {prev_path.name}: {exc}")
                continue
            prev_items = prev_data.get("items", [])
            prev_urls = {
                normalize_url(pi["url"]): pi.get("id", "?")
                for pi in prev_items
                if isinstance(pi, dict) and is_valid_http_url(pi.get("url"))
            }
            prev_titles = [
                (title_tokens(pi["title"]), pi.get("title", ""), pi.get("id", "?"))
                for pi in prev_items
                if isinstance(pi, dict) and isinstance(pi.get("title"), str)
            ]
            for item in items:
                if not isinstance(item, dict) or item.get("isUpdate") is True:
                    continue
                item_url = item.get("url")
                if is_valid_http_url(item_url):
                    nurl = normalize_url(item_url)
                    if nurl in prev_urls:
                        errors.append(
                            f"Duplicado histórico: '{item.get('id')}' repite URL de {prev_path.name} ({prev_urls[nurl]}). Marca isUpdate=true si hay novedad."
                        )
                        continue
                if isinstance(item.get("title"), str):
                    itoks = title_tokens(item["title"])
                    for ptoks, ptitle, pid in prev_titles:
                        sim = jaccard(itoks, ptoks)
                        if sim >= 0.75:
                            errors.append(
                                f"Duplicado histórico por título (Jaccard {sim:.2f}): '{item.get('id')}' es similar a '{ptitle}' ({prev_path.name}:{pid})."
                            )
                            break

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida un JSON de AI & WIRED News Radar v2.0.")
    parser.add_argument("json_path", type=Path, help="Ruta del archivo JSON a validar.")
    parser.add_argument("--history-dir", type=Path, default=None, help="Directorio de ediciones diarias previas.")
    parser.add_argument("--verified-urls-file", type=Path, default=None, help="Archivo con URLs verificadas (una por línea).")
    parser.add_argument("--max-age-days", type=int, default=3, help="Antigüedad máxima en días para fuentes diarias.")
    parser.add_argument("--max-age-weekly-days", type=int, default=7, help="Antigüedad máxima en días para fuentes semanales.")
    args = parser.parse_args()

    try:
        data = json.loads(args.json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR al leer {args.json_path}: {exc}", file=sys.stderr)
        return 1

    verified_urls = None
    if args.verified_urls_file is not None:
        if not args.verified_urls_file.is_file():
            print(f"ERROR: no existe --verified-urls-file: {args.verified_urls_file}", file=sys.stderr)
            return 1
        verified_urls = load_verified_urls(args.verified_urls_file)

    errs = validate_digest(
        data,
        history_dir=args.history_dir,
        verified_urls=verified_urls,
        max_age_days=args.max_age_days,
        max_age_weekly_days=args.max_age_weekly_days,
    )

    if errs:
        print(f"VALIDACIÓN FALLIDA ({len(errs)} error(es)) en {args.json_path}:", file=sys.stderr)
        for err in errs:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"OK: {args.json_path} válido "
        f"({data['editionType']}, {len(data['items'])} noticias, "
        f"{sum(1 for i in data['items'] if i.get('paywalled'))} de pago ampliadas)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

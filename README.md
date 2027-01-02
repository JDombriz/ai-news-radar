# AI & WIRED News Radar

[![Live Dashboard](https://img.shields.io/badge/Live%20Dashboard-GitHub%20Pages-DDFF55?style=for-the-badge&logo=githubpages&logoColor=002233&labelColor=002233)](https://jdombriz.github.io/ai-news-radar/)
[![Validate & Deploy](https://github.com/JDombriz/ai-news-radar/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/JDombriz/ai-news-radar/actions/workflows/deploy-pages.yml)
[![Python 3.10+ stdlib](https://img.shields.io/badge/Python-3.10%2B%20(stdlib%20only)-11425D?style=flat-square&logo=python&logoColor=F6F2E8)](scripts/build_site.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-C0D6EA?style=flat-square)](LICENSE)

Boletín diario y síntesis semanal de actualidad en **Inteligencia Artificial y WIRED**, con validación estricta de enlaces y fechas, memoria histórica entre días y visor interactivo publicado en **GitHub Pages**.

- **Web pública (GitHub Pages):** <https://jdombriz.github.io/ai-news-radar/>
- **Repositorio:** <https://github.com/JDombriz/ai-news-radar>
- **Interfaz (v5 “Signal”):** portada Bento asimétrica, feed *storystream*, grid de 3 columnas de análisis, vista de artículo (`72ch`) con TOC *sticky*, barra de progreso y `signal.json` copiable, búsqueda `⌘K`/`/`, tema oscuro/claro, ediciones diarias y semanales, pulsos en vivo de la suite, exportación/carga de JSON y modo artefacto autocontenido offline.

## Ecosistema AI Radar

Este proyecto forma parte del ecosistema abierto de radares y documentación de IA mantenido por JDombriz:

| Proyecto | Propósito | Web pública (GitHub Pages) | Repositorio |
|:--|:--|:--|:--|
| **AI Radar Suite (Hub)** | Hub ejecutivo unificado con KPIs y señales en vivo de toda la suite | [jdombriz.github.io](https://jdombriz.github.io/) | [JDombriz/JDombriz.github.io](https://github.com/JDombriz/JDombriz.github.io) |
| **AI & WIRED News Radar** | Boletín diario y semanal curado de actualidad en IA y WIRED | [jdombriz.github.io/ai-news-radar](https://jdombriz.github.io/ai-news-radar/) | [JDombriz/ai-news-radar](https://github.com/JDombriz/ai-news-radar) |
| **LLM Pricing Radar** | Seguimiento diario de precios de APIs LLM, simulador de costes e índice open-data | [jdombriz.github.io/llm-pricing-radar](https://jdombriz.github.io/llm-pricing-radar/) | [JDombriz/llm-pricing-radar](https://github.com/JDombriz/llm-pricing-radar) |
| **AI Deprecation Radar** | Calendario diario de deprecaciones, retiradas y rutas de migración de modelos IA | [jdombriz.github.io/ai-deprecation-radar](https://jdombriz.github.io/ai-deprecation-radar/) | [JDombriz/ai-deprecation-radar](https://github.com/JDombriz/ai-deprecation-radar) |
| **AI Cloud Status & Uptime Radar** | Estado en vivo, uptime 30d y planificador de fallback multi-proveedor | [jdombriz.github.io/ai-status-radar](https://jdombriz.github.io/ai-status-radar/) | [JDombriz/ai-status-radar](https://github.com/JDombriz/ai-status-radar) |
| **AI Atlas** | Repositorio de consulta documental sobre IA de cero a nivel profesional | [jdombriz.github.io/ai-atlas](https://jdombriz.github.io/ai-atlas/) | [JDombriz/ai-atlas](https://github.com/JDombriz/ai-atlas) |

## Estructura del repositorio

```text
ai-news-radar/
├── .github/workflows/
│   └── deploy-pages.yml      # Cron diario/semanal, tests, validación y despliegue en Pages
├── assets/
│   └── template.html         # Espejo exacto de docs/index.html para artefactos autocontenidos
├── docs/
│   ├── .nojekyll
│   ├── manifest.webmanifest  # PWA instalable
│   ├── index.html            # Interfaz editorial unificada v5 "Signal" (Pages + artefacto)
│   ├── v5/                   # Redirección a la portada principal (/)
│   ├── assets/               # logo.svg, icon-192.png, icon-512.png, og-card.png, pepe.jpg
│   └── data/
│       ├── index.json        # Catálogo dinámico de ediciones diarias y semanales
│       ├── feed.xml          # Feed RSS 2.0 (25 entradas más recientes)
│       ├── search-index.json # Índice ligero para búsqueda global en el archivo
│       ├── trends.json       # Pulso histórico entre ediciones y entidades emergentes
│       ├── daily/            # Ediciones diarias: YYYY-MM-DD.json
│       └── weekly/           # Síntesis semanales: YYYY-Www.json
├── scripts/
│   ├── generate_daily.py     # Descarga RSS/HF, filtrado estricto y curación con Gemini API
│   ├── validate_digest.py    # Validador estricto de esquema, URLs, frescura y deduplicación
│   └── build_site.py         # index.json, feed.xml, search-index, trends, build-weekly y artefactos
├── tests/
│   ├── test_generate_daily.py # Suite unittest de parsers, filtros, fuentes y proveedor Gemini
│   └── test_pipeline.py       # Suite unittest de validación, generación e invariantes de plantilla
├── LICENSE
└── README.md
```

## Esquema JSON v2.0

Cada edición diaria (`docs/data/daily/YYYY-MM-DD.json`) y semanal (`docs/data/weekly/YYYY-Www.json`) sigue el contrato `schemaVersion: "2.0"`:

- `editionType`: `"daily"` o `"weekly"`.
- `meta`: `id`, `title`, `subtitle`, `date` (`YYYY-MM-DD`), `dateDisplay`, `sourcesConfigured`, `sourcesStatus` (`name`, `cadence`, `status`, `itemCount`, opcional `lastSeenDate` / `note`), `topStoryIds`. En ediciones semanales se añaden `weekRange`, `dailyEditionsIncluded` y `weeklyHighlights` (`executiveSummary`, `dominantTrends`, `categoryEvolution`).
- `items[]`: `id`, `title`, `source`, `coveredBy`, `url`, `urlSource`, `urlVerified`, `category`, `date`, `impact` (`"Alto" | "Medio" | "Contexto"`), `isUpdate`, `updateNote`, `paywalled`, `summary`, `whyItMatters`, `tags`, `openSources`, y opcionalmente `imageUrl` (`https://` verificado en el feed RSS/Atom, API de Hugging Face o `og:image` público en abierto) + `imageSource` (fuente atribuida). En ausencia de imagen remota o en modo artefacto offline, la interfaz renderiza una portada SVG geométrica editorial MP206 por categoría.

### Categorías válidas

1. `Modelos y Lanzamientos`
2. `Agentes y Producto`
3. `Investigación y Papers`
4. `Open-Source y Herramientas`
5. `Seguridad y Regulación`
6. `Hardware y Negocio`

### Política de fuentes y muros de pago

- **Fuentes principales configuradas (10):**
  - *Diarias (8):* WIRED (`wired.com/feed/tag/ai/latest/rss`), Google DeepMind (Blog Oficial), VentureBeat AI (`feeds.feedburner.com/venturebeat/SZYF`, fallback `venturebeat.com/feed/` con filtro de palabras clave IA), Ars Technica AI (fallback `feeds.arstechnica.com/arstechnica/technology-lab` con filtro IA), The Verge AI, MIT Technology Review AI, Simon Willison’s Weblog, y Hugging Face Blog y Daily Papers.
  - *Semanales (2):* Ahead of AI (Sebastian Raschka) e Import AI (Jack Clark, vía `jack-clark.net/feed/`, con fallback `importai.substack.com/feed`). Si no hay edición reciente, se registran honestamente como `status: "no_new_edition"` con `itemCount: 0`.
  - *(Nota histórica: ediciones anteriores al 2027-01-01 conservan registros de `DeepLearning.AI (The Batch)`, sustituida en la generación autónoma por `Google DeepMind (Blog Oficial)` al no existir un feed RSS oficial.)*
- **Fuentes de refuerzo en abierto (2):** OpenAI News (`openai.com/news/rss.xml`) y TechCrunch AI (`techcrunch.com/category/artificial-intelligence/feed/`), que se incluyen en `sourcesStatus` cuando aportan artículos verificados.
- **Muros de pago:** Nunca se intenta eludir un paywall; toda noticia con `paywalled: true` incluye al menos una fuente abierta de dominio distinto en `openSources`.
- **Integridad de enlaces:** Ninguna URL se infiere ni apunta a portadas o índices genéricos.

## Automatización autónoma (GitHub Actions + Gemini Free Tier)

El flujo [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml) ejecuta de forma autónoma todo el ciclo de publicación y despliegue en GitHub Pages:

- **Cron diario:** `30 6 * * *` (`06:30 UTC`). Descarga los feeds RSS/Atom y Hugging Face Daily Papers, filtra duplicados/frescura/muros de pago y cura/traduce al español con **Gemini API** (cadena de respaldo Free Tier: `gemini-3.5-flash-lite` → `gemini-3.8-flash` → `gemini-4-hydrogen` → `gemini-helium`).
- **Secreto `GEMINI_API_KEY` y salvaguarda `--require-llm`:** Si falta el secreto o falla el LLM, la generación se omite/aborta para no publicar noticias sin traducir al español ni alterar el histórico válido.
- **Síntesis semanal automática (domingos):** Cada domingo (o cuando se indica `weekly=true`), ejecuta `scripts/build_site.py build-weekly` sobre los últimos 7 días de ediciones diarias (determinista, coste LLM 0).
- **Disparo manual (`workflow_dispatch`):** Permite indicar `date` (`YYYY-MM-DD`, vacío = hoy UTC), `force` (regenerar aunque exista) y `weekly` (generar la síntesis semanal ISO actual).
- **Publicación y QA automático:** Reconstruye `index.json`, `feed.xml`, `search-index.json` y `trends.json`, valida todas las ediciones y la sintaxis JS de `docs/index.html`, hace commit en `docs/data` y despliega en GitHub Pages.

### Retrasos conocidos del planificador `schedule` de GitHub Actions

El workflow está activo y sano, pero la cola pública de `schedule` de GitHub Actions **no garantiza puntualidad** (especialmente en franjas concurridas como `06:00–06:30 UTC`). En operación real (30 dic – 1 ene), los crons diarios se han llegado a ejecutar con **~8–9 horas de retraso** (`14:36–15:12 UTC` / `15:36–16:12 CET`), y el mismo desfase afecta a los radares hermanos.

- **Ejecución inmediata:** si necesitas la edición a primera hora sin esperar la cola, lánzala desde *Actions → Run workflow* o con:
  ```bash
  gh workflow run deploy-pages.yml --repo JDombriz/ai-news-radar --ref main -f date=$(date -u +%Y-%m-%d)
  ```
- **Sin duplicados ni gasto extra de cuota:** cuando GitHub Actions dispara más tarde el `schedule` del mismo día, `scripts/generate_daily.py` detecta que `docs/data/daily/YYYY-MM-DD.json` ya existe y omite la regeneración salvo que se pase `force=true`.

## Uso de los scripts

```bash
# Ejecutar la suite completa de tests unitarios (offline)
python3 -m unittest discover -s tests -v

# Generar o probar en seco la edición diaria (requiere GEMINI_API_KEY para curar en español)
GEMINI_API_KEY=... python3 scripts/generate_daily.py \
  --repo-dir . \
  --date 2027-01-01 \
  --verified-urls-out /tmp/verified_urls.txt \
  --require-llm \
  --dry-run

# Validar una edición diaria con histórico y lista blanca de URLs verificadas
python3 scripts/validate_digest.py docs/data/daily/2027-01-01.json \
  --history-dir docs/data/daily \
  --verified-urls-file /tmp/verified_urls.txt

# Generar una edición semanal determinista a partir de los JSON diarios
python3 scripts/build_site.py build-weekly \
  --daily-dir docs/data/daily \
  --start 2026-12-26 \
  --end 2027-01-01 \
  --id 2027-W01 \
  --output docs/data/weekly/2027-W01.json

# Reconstruir docs/data/index.json, feed.xml, search-index.json y trends.json
python3 scripts/build_site.py rebuild-index --repo-dir .

# Generar un artefacto HTML autocontenido con datos embebidos
python3 scripts/build_site.py build-artifact \
  --data docs/data/daily/2027-01-01.json \
  --template docs/index.html \
  --output /ruta/salida/boletin_2027_01_01.html

# Calcular estadísticas semanales deterministas a partir de los JSON diarios
python3 scripts/build_site.py weekly-stats \
  --daily-dir docs/data/daily \
  --start 2026-12-26 \
  --end 2027-01-01
```

## Publicación en GitHub + GitHub Pages

1. Crea el repositorio público `JDombriz/ai-news-radar` y sube la rama `main`:
   ```bash
   git remote add origin https://github.com/JDombriz/ai-news-radar.git
   git push -u origin main
   ```
2. Añade el secreto `GEMINI_API_KEY` en *Settings → Secrets and variables → Actions* (una clave de Google AI Studio Free Tier es suficiente).
3. Activa GitHub Pages con **GitHub Actions** (workflow `.github/workflows/deploy-pages.yml`).
4. El sitio quedará disponible en <https://jdombriz.github.io/ai-news-radar/>.

---

## Autor

**Pepe (José Domingo Dombriz)**  
*Preventa Tecnológica · Desarrollo de Negocio · Transformación con IA*

Más de 15 años trabajando en la intersección entre tecnología y negocio: desde el desarrollo full-stack y la dirección de proyectos hasta la gerencia de desarrollo de software y automatización, y hoy en preventa tecnológica, desarrollo de negocio y transformación digital con IA, uniendo arquitectura, viabilidad económica y gobernanza operativa.

[LinkedIn](https://www.linkedin.com/in/jos%C3%A9-domingo-dombriz-rodr%C3%ADguez-04b85a170/) · [AI Atlas](https://jdombriz.github.io/ai-atlas/) · [GitHub (@JDombriz)](https://github.com/JDombriz)

## Licencia

MIT — ver [LICENSE](LICENSE).

# AI & WIRED News Radar

[![Live Dashboard](https://img.shields.io/badge/Live%20Dashboard-GitHub%20Pages-DDFF55?style=for-the-badge&logo=githubpages&logoColor=002233&labelColor=002233)](https://jdombriz.github.io/ai-news-radar/)
[![Validate & Deploy](https://github.com/JDombriz/ai-news-radar/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/JDombriz/ai-news-radar/actions/workflows/deploy-pages.yml)
[![Python 3.10+ stdlib](https://img.shields.io/badge/Python-3.10%2B%20(stdlib%20only)-11425D?style=flat-square&logo=python&logoColor=F6F2E8)](scripts/build_site.py)
[![License: MIT](https://img.shields.io/badge/License-MIT-C0D6EA?style=flat-square)](LICENSE)

Boletín diario y síntesis semanal de actualidad en **Inteligencia Artificial y WIRED**, con validación estricta de enlaces y fechas, memoria histórica entre días y visor interactivo publicado en **GitHub Pages**.

- **Web pública (GitHub Pages):** <https://jdombriz.github.io/ai-news-radar/>
- **Repositorio:** <https://github.com/JDombriz/ai-news-radar>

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
│   └── deploy-pages.yml      # Tests + validación + despliegue en GitHub Pages
├── docs/
│   ├── .nojekyll
│   ├── manifest.webmanifest  # PWA instalable
│   ├── index.html            # Plantilla HTML unificada (Pages + artefacto)
│   ├── assets/               # logo.svg, icon-192.png, icon-512.png, og-card.png, pepe.jpg
│   └── data/
│       ├── index.json        # Catálogo dinámico de ediciones diarias y semanales
│       ├── feed.xml          # Feed RSS 2.0 (25 entradas más recientes)
│       ├── search-index.json # Índice ligero para búsqueda global en el archivo
│       ├── trends.json       # Pulso histórico entre ediciones y entidades emergentes
│       ├── daily/            # Ediciones diarias: YYYY-MM-DD.json
│       └── weekly/           # Síntesis semanales: YYYY-Www.json
├── scripts/
│   ├── validate_digest.py    # Validador estricto de esquema, URLs, frescura y deduplicación
│   └── build_site.py         # index.json, feed.xml, search-index, trends, build-weekly y artefactos
├── tests/
│   └── test_pipeline.py      # Suite unittest de validación, generación e invariantes de plantilla
├── LICENSE
└── README.md
```

## Esquema JSON v2.0

Cada edición diaria (`docs/data/daily/YYYY-MM-DD.json`) y semanal (`docs/data/weekly/YYYY-Www.json`) sigue el contrato `schemaVersion: "2.0"`:

- `editionType`: `"daily"` o `"weekly"`.
- `meta`: `id`, `title`, `subtitle`, `date` (`YYYY-MM-DD`), `dateDisplay`, `sourcesConfigured`, `sourcesStatus` (`name`, `cadence`, `status`, `itemCount`, opcional `lastSeenDate` / `note`), `topStoryIds`. En ediciones semanales se añaden `weekRange`, `dailyEditionsIncluded` y `weeklyHighlights` (`executiveSummary`, `dominantTrends`, `categoryEvolution`).
- `items[]`: `id`, `title`, `source`, `coveredBy`, `url`, `urlSource`, `urlVerified`, `category`, `date`, `impact` (`"Alto" | "Medio" | "Contexto"`), `isUpdate`, `updateNote`, `paywalled`, `summary`, `whyItMatters`, `tags`, `openSources`.

### Categorías válidas

1. `Modelos y Lanzamientos`
2. `Agentes y Producto`
3. `Investigación y Papers`
4. `Open-Source y Herramientas`
5. `Seguridad y Regulación`
6. `Hardware y Negocio`

### Política de fuentes y muros de pago

- **Fuentes diarias:** WIRED, VentureBeat AI, Ars Technica AI, The Verge AI, MIT Technology Review AI, Simon Willison’s Weblog, Hugging Face Blog y Daily Papers.
- **Fuentes semanales:** DeepLearning.AI (The Batch), Ahead of AI (Sebastian Raschka), Import AI (Jack Clark). Si no hay edición reciente, se registran honestamente como `status: "no_new_edition"` con `itemCount: 0`.
- **Muros de pago:** Nunca se intenta eludir un paywall; toda noticia con `paywalled: true` incluye al menos una fuente abierta de dominio distinto en `openSources`.
- **Integridad de enlaces:** Ninguna URL se infiere ni apunta a portadas o índices genéricos.

## Uso de los scripts

```bash
# Validar una edición diaria con histórico y lista blanca de URLs verificadas
python3 scripts/validate_digest.py docs/data/daily/2026-12-22.json \
  --history-dir docs/data/daily \
  --verified-urls-file .verified_urls_2026-12-22.txt

# Reconstruir docs/data/index.json
python3 scripts/build_site.py rebuild-index --repo-dir .

# Generar un artefacto HTML autocontenido con datos embebidos
python3 scripts/build_site.py build-artifact \
  --data docs/data/daily/2026-12-22.json \
  --template docs/index.html \
  --output /ruta/salida/boletin_2026_12_22.html

# Calcular estadísticas semanales deterministas a partir de los JSON diarios
python3 scripts/build_site.py weekly-stats \
  --daily-dir docs/data/daily \
  --start 2026-12-16 \
  --end 2026-12-22
```

## Publicación en GitHub + GitHub Pages

1. Crea el repositorio público `JDombriz/ai-news-radar` (o usa la skill `ai-news-radar` en modo *bootstrap* dentro de un Proyecto de Antigravity).
2. Sube la rama `main`:
   ```bash
   git remote add origin https://github.com/JDombriz/ai-news-radar.git
   git push -u origin main
   ```
3. Activa GitHub Pages con **GitHub Actions** (workflow `.github/workflows/deploy-pages.yml`) o, como alternativa clásica, desde la rama `main` y carpeta `/docs`.
4. El sitio quedará disponible en <https://jdombriz.github.io/ai-news-radar/>.

---

## Autor

**Pepe (José Domingo Dombriz)**  
*Preventa Tecnológica · Desarrollo de Negocio · Transformación con IA*

Más de 15 años trabajando en la intersección entre tecnología y negocio: desde el desarrollo full-stack y la dirección de proyectos hasta la gerencia de desarrollo de software y automatización, y hoy en preventa tecnológica, desarrollo de negocio y transformación digital con IA, uniendo arquitectura, viabilidad económica y gobernanza operativa.

[LinkedIn](https://www.linkedin.com/in/jos%C3%A9-domingo-dombriz-rodr%C3%ADguez-04b85a170/) · [AI Atlas](https://jdombriz.github.io/ai-atlas/) · [GitHub (@JDombriz)](https://github.com/JDombriz)

## Licencia

MIT — ver [LICENSE](LICENSE).

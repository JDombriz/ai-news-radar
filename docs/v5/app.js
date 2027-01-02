/* AI News Radar · v5 "Signal" — vanilla JS, no build step.
   Reads the same static JSON produced by the pipeline (../data/*). */
(function () {
  "use strict";

  const DATA = "../data/";
  const CATEGORIES = [
    { slug: "modelos", name: "Modelos y Lanzamientos", label: "Modelos", motif: "orbit" },
    { slug: "agentes", name: "Agentes y Producto", label: "Agentes", motif: "nodes" },
    { slug: "investigacion", name: "Investigación y Papers", label: "Investigación", motif: "grid" },
    { slug: "open-source", name: "Open-Source y Herramientas", label: "Open Source", motif: "brackets" },
    { slug: "seguridad", name: "Seguridad y Regulación", label: "Seguridad", motif: "shield" },
    { slug: "negocio", name: "Hardware y Negocio", label: "Negocio", motif: "chip" }
  ];
  const CAT_BY_NAME = Object.fromEntries(CATEGORIES.map((c) => [c.name, c]));
  const CAT_BY_SLUG = Object.fromEntries(CATEGORIES.map((c) => [c.slug, c]));
  const IMPACT = { Alto: 3, Medio: 2, Contexto: 1 };
  const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

  const state = { index: null, editions: new Map(), search: null, streamLimit: 12 };
  const $ = (sel, root) => (root || document).querySelector(sel);
  const view = $("#view");

  /* ---------------- utils ---------------- */
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function safeUrl(u) {
    try { const x = new URL(String(u || "")); return x.protocol === "https:" || x.protocol === "http:" ? x.href : ""; } catch (_) { return ""; }
  }
  function safeImg(u) {
    const s = String(u || "");
    return /^https:\/\/[^\s"'<>]+$/i.test(s) ? s : "";
  }
  function host(u) { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (_) { return ""; } }
  function richText(s) { return esc(s).replace(/`([^`]{1,80})`/g, "<code>$1</code>"); }
  function norm(s) { return String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  function hash(s) { let h = 2166136261; for (const ch of String(s)) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
  function parseDate(d) { const [y, m, dd] = String(d || "").split("-").map(Number); return new Date(Date.UTC(y || 1970, (m || 1) - 1, dd || 1)); }
  function shortDate(d) { const x = parseDate(d); return `${x.getUTCDate()} ${MONTHS[x.getUTCMonth()]}`; }
  function relDay(d, ref) {
    const diff = Math.round((parseDate(ref) - parseDate(d)) / 86400000);
    if (diff === 0) return "Hoy";
    if (diff === 1) return "Ayer";
    return shortDate(d);
  }
  function readMins(item) {
    const words = `${item.summary || ""} ${item.whyItMatters || ""} ${item.updateNote || ""}`.trim().split(/\s+/).length;
    return Math.max(1, Math.ceil(words / 200));
  }
  function shortSource(s) { return String(s || "").replace(/\s*\([^)]*\)\s*/g, "").replace(/\s+Blog y Daily Papers$/i, "").trim(); }
  function catOf(item) { return CAT_BY_NAME[item.category] || CATEGORIES[0]; }
  function signal(item) {
    const lvl = IMPACT[item.impact] || 1;
    return `<span class="signal" data-level="${lvl}" title="Señal: ${esc(item.impact || "Contexto")}" aria-label="Señal ${esc(item.impact || "Contexto")}"><i></i><i></i><i></i></span>`;
  }
  function articleHref(item) { return `#/n/${encodeURIComponent(item.id)}`; }

  async function getJSON(path) {
    const r = await fetch(DATA + path, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return r.json();
  }
  async function loadIndex() {
    if (!state.index) state.index = await getJSON("index.json");
    return state.index;
  }
  async function loadEdition(date) {
    if (state.editions.has(date)) return state.editions.get(date);
    const d = await getJSON(`daily/${date}.json`);
    (d.items || []).forEach((it) => { it._edition = date; });
    state.editions.set(date, d);
    return d;
  }
  async function loadRecent(fromDate, n) {
    const idx = await loadIndex();
    const list = (idx.daily || []).map((e) => e.date);
    const start = Math.max(0, list.indexOf(fromDate));
    const dates = list.slice(start, start + n);
    const eds = await Promise.all(dates.map((d) => loadEdition(d).catch(() => null)));
    return eds.filter(Boolean);
  }
  async function loadSearch() {
    if (!state.search) {
      const s = await getJSON("search-index.json");
      state.search = (s.items || []).map((it) => ({ ...it, _hay: norm([it.title, it.summary, it.source, it.category, (it.tags || []).join(" ")].join(" ")) }));
    }
    return state.search;
  }

  /* ---------------- media: origin photo + radar SVG fallback ---------------- */
  function coverSvg(item) {
    const cat = catOf(item);
    const h = hash(item.id || item.title);
    const dx = (h % 120) - 60, dy = ((h >> 8) % 60) - 30;
    const cx = 470 + dx, cy = 250 + dy;
    const monoWords = shortSource(item.source).split(/\s+/).filter((w) => w && !/^(of|de|del|y|and|for|in|en|la|el)$/i.test(w));
    const mono = esc((monoWords.length ? monoWords : ["AI"]).map((w) => w[0]).join("").slice(0, 2).toUpperCase());
    const gid = `g${h.toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    const motifs = {
      orbit: `<ellipse cx="${cx - 60}" cy="${cy - 40}" rx="120" ry="42" transform="rotate(-18 ${cx - 60} ${cy - 40})" stroke="#F3EFE6" stroke-opacity=".35" stroke-width="2"/><circle cx="${cx - 60}" cy="${cy - 40}" r="16" fill="#E86A58"/>`,
      nodes: `<g stroke="#F3EFE6" stroke-opacity=".35" stroke-width="2"><path d="M${cx - 190} ${cy - 90} L${cx - 90} ${cy - 30} L${cx - 150} ${cy + 40} M${cx - 90} ${cy - 30} L${cx} ${cy - 80}"/></g><g fill="#F3EFE6" fill-opacity=".85"><circle cx="${cx - 190}" cy="${cy - 90}" r="7"/><circle cx="${cx - 150}" cy="${cy + 40}" r="7"/><circle cx="${cx}" cy="${cy - 80}" r="7"/></g><circle cx="${cx - 90}" cy="${cy - 30}" r="11" fill="#E86A58"/>`,
      grid: `<g stroke="#F3EFE6" stroke-opacity=".22" stroke-width="1.5">${[0, 1, 2, 3, 4].map((i) => `<path d="M${120 + i * 50} 70 V290"/>`).join("")}${[0, 1, 2, 3].map((i) => `<path d="M120 ${90 + i * 60} H320"/>`).join("")}</g><path d="M120 260 C170 240 200 150 250 140 S300 110 320 96" stroke="#E86A58" stroke-width="3" fill="none"/>`,
      brackets: `<text x="150" y="215" font-family="ui-monospace,monospace" font-size="120" font-weight="700" fill="#F3EFE6" fill-opacity=".3">{ }</text><rect x="212" y="170" width="44" height="8" rx="4" fill="#E86A58"/>`,
      shield: `<path d="M220 80 L300 110 V180 C300 230 262 262 220 280 C178 262 140 230 140 180 V110 Z" stroke="#F3EFE6" stroke-opacity=".38" stroke-width="2.5" fill="#F3EFE6" fill-opacity=".04"/><circle cx="220" cy="178" r="12" fill="#E86A58"/>`,
      chip: `<rect x="160" y="110" width="130" height="130" rx="14" stroke="#F3EFE6" stroke-opacity=".4" stroke-width="2.5"/><rect x="195" y="145" width="60" height="60" rx="6" fill="#E86A58" fill-opacity=".9"/><g stroke="#F3EFE6" stroke-opacity=".3" stroke-width="2">${[0, 1, 2].map((i) => `<path d="M${185 + i * 40} 110 V88 M${185 + i * 40} 240 V262 M160 ${135 + i * 40} H138 M290 ${135 + i * 40} H312"/>`).join("")}</g>`
    };
    return `<svg viewBox="0 0 640 360" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
      <defs><linearGradient id="${gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0A2636"/><stop offset=".6" stop-color="#06202E"/><stop offset="1" stop-color="#031420"/></linearGradient></defs>
      <rect width="640" height="360" fill="url(#${gid})"/>
      <g fill="none" stroke="#E86A58" stroke-linecap="round">
        <path d="M${cx} ${cy - 70} A70 70 0 0 1 ${cx + 70} ${cy}" stroke-opacity=".75" stroke-width="5"/>
        <path d="M${cx} ${cy - 130} A130 130 0 0 1 ${cx + 130} ${cy}" stroke-opacity=".45" stroke-width="4"/>
        <path d="M${cx} ${cy - 190} A190 190 0 0 1 ${cx + 190} ${cy}" stroke-opacity=".22" stroke-width="3"/>
      </g>
      <circle cx="${cx}" cy="${cy}" r="9" fill="#F3EFE6"/>
      <g fill="none">${motifs[cat.motif] || ""}</g>
      <rect x="20" y="20" width="52" height="30" rx="8" fill="#031420" fill-opacity=".75" stroke="#F3EFE6" stroke-opacity=".18"/>
      <text x="46" y="40" text-anchor="middle" font-family="ui-monospace,Menlo,monospace" font-size="13" font-weight="700" letter-spacing=".08em" fill="#F3EFE6">${mono}</text>
    </svg>`;
  }
  function media(item, opts) {
    const img = safeImg(item.imageUrl);
    const credit = `Foto · ${esc(shortSource(item.imageSource || item.source))}`;
    const eager = opts && opts.eager;
    return `<div class="media">${coverSvg(item)}${img ? `<img src="${esc(img)}" alt="" ${eager ? 'fetchpriority="high"' : 'loading="lazy"'} decoding="async" referrerpolicy="no-referrer"><span class="credit">${credit}</span>` : ""}</div>`;
  }
  document.addEventListener("load", (e) => {
    const t = e.target;
    if (t && t.tagName === "IMG" && t.parentElement && t.parentElement.classList.contains("media")) {
      if (t.naturalWidth >= 120 && t.naturalHeight >= 80) {
        const done = () => { if (!t.isConnected || !t.parentElement) return; t.classList.add("ok"); t.parentElement.classList.add("has-photo"); };
        if (t.decode) t.decode().then(done, done); else done();
      } else {
        t.nextElementSibling && t.nextElementSibling.remove();
        t.remove();
      }
    }
  }, true);
  document.addEventListener("error", (e) => {
    const t = e.target;
    if (t && t.tagName === "IMG" && t.parentElement && t.parentElement.classList.contains("media")) {
      const c = t.nextElementSibling; if (c && c.classList.contains("credit")) c.remove(); t.remove();
    }
  }, true);

  /* ---------------- shared bits ---------------- */
  const RADAR_GLYPH = `<svg class="radar-glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M5 12a7 7 0 0 1 7 7"/><path d="M5 5a14 14 0 0 1 14 14"/><circle cx="5" cy="19" r="2.2" fill="currentColor" stroke="none"/></svg>`;

  function renderNav(activeSlug) {
    const html = CATEGORIES.map((c) => `<a class="cat-link${c.slug === activeSlug ? " active" : ""}" href="#/c/${c.slug}"${c.slug === activeSlug ? ' aria-current="page"' : ""}>${esc(c.label)}</a>`).join("");
    $("#cat-nav").innerHTML = html;
    $("#cat-nav-mobile").innerHTML = html;
  }
  function metaLine(item, readSuffix) {
    const mins = `${readMins(item)} min${readSuffix ? " " + esc(readSuffix) : ""}`;
    const parts = [`<span>${esc(shortSource(item.source))}</span>`, `<span>${esc(shortDate(item.date || item._edition))}</span>`, `<span>${mins}</span>`];
    return `<span class="meta">${parts.join('<span class="sep">·</span>')}</span>`;
  }
  function card(item) {
    const cat = catOf(item);
    return `<article class="card">
      <a href="${articleHref(item)}">${media(item)}</a>
      <span class="kicker">${esc(cat.label)}</span>
      <a href="${articleHref(item)}"><h3 class="card-title">${esc(item.title)}</h3></a>
      <p class="card-excerpt">${richText(item.summary)}</p>
      <div class="card-foot">${signal(item)}${metaLine(item)}${item.paywalled ? '<span class="paywall">Pago · ampliado</span>' : ""}</div>
    </article>`;
  }

  /* ---------------- HOME ---------------- */
  function pickHero(items) {
    const ranked = items.map((it, i) => ({ it, i })).sort((a, b) => (IMPACT[b.it.impact] || 0) - (IMPACT[a.it.impact] || 0) || a.i - b.i).map((x) => x.it);
    const top = IMPACT[(ranked[0] || {}).impact] || 0;
    const lead = ranked.find((x) => (IMPACT[x.impact] || 0) === top && safeImg(x.imageUrl)) || ranked[0];
    const rest = ranked.filter((x) => x !== lead);
    const second = rest.find((x) => safeImg(x.imageUrl)) || rest[0];
    const pair = rest.filter((x) => x !== second).slice(0, 2);
    return { lead, second, pair };
  }

  async function renderHome(date) {
    renderNav(null);
    const idx = await loadIndex();
    const current = date && (idx.daily || []).some((e) => e.date === date) ? date : idx.latestDaily;
    const eds = await loadRecent(current, 4);
    const ed = eds[0];
    if (!ed) { view.innerHTML = `<p class="empty">No se pudo cargar la edición.</p>`; return; }
    const items = ed.items || [];
    const meta = ed.meta || {};
    const active = (meta.sourcesStatus || []).filter((s) => s.status === "active");
    const { lead, second, pair } = pickHero(items);
    const heroIds = new Set([lead, second, ...pair].filter(Boolean).map((x) => x.id));
    document.title = `AI News Radar · ${meta.dateDisplay || current}`;

    const options = (idx.daily || []).map((e) => `<option value="${esc(e.date)}"${e.date === current ? " selected" : ""}>${esc(e.dateDisplay || e.date)} · ${e.itemCount}</option>`).join("");

    const heroHtml = `
      ${lead ? heroCard(lead, "hero-lead", true) : ""}
      ${second ? heroCard(second, "hero-second") : ""}
      ${pair.length ? `<div class="hero-pair">${pair.map((p) => heroCard(p, "hero-text")).join("")}</div>` : ""}`;

    // Storystream: every item from recent editions except today's hero, newest first.
    const streamAll = [];
    eds.forEach((e) => (e.items || []).forEach((it) => { if (!(e === ed && heroIds.has(it.id))) streamAll.push(it); }));
    const streamHtml = renderStream(streamAll, current);

    // Analysis & guides: research / open-source / context pieces, fill with the rest.
    const pool = [];
    const seen = new Set(heroIds);
    eds.forEach((e) => (e.items || []).forEach((it) => { if (!seen.has(it.id)) { seen.add(it.id); pool.push(it); } }));
    const deep = pool.filter((it) => ["investigacion", "open-source"].includes(catOf(it).slug) || it.impact === "Contexto");
    const analysis = deep.concat(pool.filter((it) => !deep.includes(it))).slice(0, 6);

    const counts = CATEGORIES.map((c) => ({ c, n: items.filter((it) => it.category === c.name).length }));
    const maxN = Math.max(1, ...counts.map((x) => x.n));

    view.innerHTML = `
      <section class="edition" aria-labelledby="edition-title">
        <div class="edition-top">
          <h1 class="edition-title" id="edition-title">${RADAR_GLYPH}<span>Edición · ${esc(meta.dateDisplay || current)}</span></h1>
          <div class="edition-signal meta">
            <span><b>${items.length}</b> señales</span>
            <span><b>${active.length}</b>/${(meta.sourcesStatus || []).length || "—"} fuentes activas</span>
            <span><b>${items.filter((i) => i.impact === "Alto").length}</b> de impacto alto</span>
          </div>
          <label class="sr-only" for="edition-select">Cambiar edición</label>
          <select class="edition-select" id="edition-select">${options}</select>
        </div>
        ${meta.subtitle ? `<p class="edition-dek">${esc(meta.subtitle)}</p>` : ""}
      </section>

      <section aria-label="Destacados" class="hero" id="hero">${heroHtml}</section>

      <section class="section" aria-labelledby="stream-title" style="margin-top:var(--s-6)">
        <div class="stream-layout">
          <div>
            <div class="section-head"><h2 class="section-title" id="stream-title">${RADAR_GLYPH}Última hora</h2><span class="section-sub">Feed de las últimas ${eds.length} ediciones</span></div>
            <div id="stream">${streamHtml}</div>
          </div>
          <aside class="rail" aria-label="Pulso del radar">
            <div class="rail-block">
              <h3 class="rail-title">Pulso por categoría · hoy</h3>
              <ul class="cat-bars">${counts.map(({ c, n }) => `<li class="cat-bar"><a href="#/c/${c.slug}"><span>${esc(c.label)}</span><span class="count">${n}</span><span class="track"><span class="fill" style="width:${Math.round((n / maxN) * 100)}%"></span></span></a></li>`).join("")}</ul>
            </div>
            <div class="rail-block">
              <h3 class="rail-title">Fuentes vigiladas</h3>
              <ul class="source-list">${(meta.sourcesStatus || []).map((s) => `<li><span class="st${s.status === "active" ? " on" : ""}"></span><span>${esc(shortSource(s.name))}</span><span class="n">${s.status === "active" ? s.itemCount : s.status === "error" ? "error" : "—"}</span></li>`).join("")}</ul>
              <p class="rail-note">Noticias de pago (WIRED, MIT TR) solo se publican si existe una fuente abierta que las amplíe.</p>
            </div>
          </aside>
        </div>
      </section>

      <section class="section" aria-labelledby="analysis-title">
        <div class="section-head"><h2 class="section-title" id="analysis-title">${RADAR_GLYPH}Análisis y guías</h2><span class="section-sub">Investigación, herramientas y contexto</span><a class="section-link" href="#/c/investigacion">Investigación →</a></div>
        <div class="card-grid">${analysis.map(card).join("") || `<p class="empty">Sin piezas de análisis en estas ediciones.</p>`}</div>
      </section>`;

    $("#edition-select").addEventListener("change", (e) => { location.hash = `#/e/${e.target.value}`; });
    const more = $("#btn-stream-more");
    if (more) more.addEventListener("click", () => { state.streamLimit += 12; $("#stream").innerHTML = renderStream(streamAll, current); bindMore(streamAll, current); });
    function bindMore(all, ref) {
      const b = $("#btn-stream-more");
      if (b) b.addEventListener("click", () => { state.streamLimit += 12; $("#stream").innerHTML = renderStream(all, ref); bindMore(all, ref); });
    }
  }

  function heroCard(item, cls, eager) {
    const cat = catOf(item);
    const isLead = cls === "hero-lead";
    const showMedia = cls !== "hero-text";
    return `<article class="hero-card ${cls}">
      ${showMedia ? `<a href="${articleHref(item)}" tabindex="-1" aria-hidden="true">${media(item, { eager })}</a>` : ""}
      <div class="hero-body">
        <span class="kicker">${esc(cat.label)}${isLead ? " · Portada" : ""}</span>
        <a href="${articleHref(item)}"><h2 class="hero-title">${esc(item.title)}</h2></a>
        ${isLead ? `<p class="hero-excerpt">${richText(item.summary)}</p>` : `<p class="hero-clamp">${richText(item.summary)}</p>`}
        ${isLead && item.whyItMatters ? `<p class="hero-why"><strong>Por qué importa:</strong> ${richText(item.whyItMatters)}</p>` : ""}
        <div class="hero-foot">${signal(item)}${metaLine(item)}${item.paywalled ? '<span class="paywall">Pago · ampliado</span>' : ""}</div>
      </div>
    </article>`;
  }

  function renderStream(all, ref) {
    const shown = all.slice(0, state.streamLimit);
    let lastDay = "";
    const rows = shown.map((it) => {
      const day = it._edition || it.date;
      const label = day !== lastDay ? relDay(day, ref) : "";
      lastDay = day;
      const time = it.publishedAt && /T\d{2}:\d{2}/.test(it.publishedAt) ? it.publishedAt.slice(11, 16) : label;
      return `<li class="stream-item${it.impact === "Alto" ? " hot" : ""}">
        <span class="stream-time">${esc(time)}</span><span class="stream-dot" aria-hidden="true"></span>
        <a class="stream-link" href="${articleHref(it)}">
          <span class="stream-meta"><span class="kicker">${esc(catOf(it).label)}</span>${signal(it)}<span class="meta">${esc(shortSource(it.source))}</span></span>
          <h3 class="stream-title">${esc(it.title)}</h3>
        </a>
      </li>`;
    }).join("");
    const more = all.length > shown.length ? `<div class="stream-more"><button class="btn" id="btn-stream-more" type="button">Ver más (${all.length - shown.length})</button></div>` : "";
    return `<ul class="stream">${rows}</ul>${more}`;
  }

  /* ---------------- CATEGORY ---------------- */
  async function renderCategory(slug) {
    const cat = CAT_BY_SLUG[slug];
    if (!cat) return renderHome();
    renderNav(slug);
    const idx = await loadIndex();
    const eds = await loadRecent(idx.latestDaily, 6);
    const items = [];
    eds.forEach((e) => (e.items || []).forEach((it) => { if (it.category === cat.name) items.push(it); }));
    document.title = `${cat.label} · AI News Radar`;
    view.innerHTML = `
      <header class="page-head">
        <span class="kicker">Categoría · últimas ${eds.length} ediciones</span>
        <h1>${esc(cat.name)}</h1>
        <p>${items.length} señales detectadas. Ordenadas de la más reciente a la más antigua.</p>
      </header>
      <div class="card-grid">${items.map(card).join("") || `<p class="empty">Sin noticias recientes en esta categoría.</p>`}</div>`;
  }

  /* ---------------- ARTICLE ---------------- */
  async function findItem(id) {
    for (const ed of state.editions.values()) { const f = (ed.items || []).find((x) => x.id === id); if (f) return f; }
    const idx = await loadIndex();
    const guess = (id.match(/^(\d{4}-\d{2}-\d{2})/) || [])[1];
    if (guess && (idx.daily || []).some((e) => e.date === guess)) {
      const ed = await loadEdition(guess); const f = (ed.items || []).find((x) => x.id === id); if (f) return f;
    }
    const s = await loadSearch();
    const hit = s.find((x) => x.id === id);
    if (hit && hit.editionId) { const ed = await loadEdition(hit.editionDate || hit.editionId).catch(() => null); const f = ed && (ed.items || []).find((x) => x.id === id); if (f) return f; }
    return hit || null;
  }

  async function renderArticle(id) {
    const item = await findItem(id);
    if (!item) { renderNav(null); view.innerHTML = `<p class="empty">No encontramos esta noticia. <a href="#/" style="color:var(--accent)">Volver a la portada</a></p>`; return; }
    const cat = catOf(item);
    renderNav(cat.slug);
    document.title = `${item.title} · AI News Radar`;
    const url = safeUrl(item.url);
    const opens = (item.openSources || []).filter((o) => safeUrl(o.url));
    const sentences = String(item.summary || "").split(/(?<=[.!?])\s+/);
    const half = Math.ceil(sentences.length / 2);
    const paras = sentences.length > 2 ? [sentences.slice(0, half).join(" "), sentences.slice(half).join(" ")] : [item.summary || ""];
    const facts = {
      id: item.id, source: item.source, url: item.url, category: item.category,
      date: item.date || item._edition, impact: item.impact, paywalled: !!item.paywalled, tags: item.tags || []
    };
    const json = JSON.stringify(facts, null, 2);
    const jsonHtml = esc(json).replace(/^(\s*)(&quot;[^&]+&quot;)(:)/gm, '$1<span class="k">$2</span>$3');
    const sections = [
      { id: "resumen", t: "Resumen" },
      { id: "contexto", t: "Contexto y cobertura" },
      { id: "fuentes", t: "Fuentes verificadas" },
      { id: "ficha", t: "Ficha técnica" }
    ];

    // related: same category in loaded editions
    const rel = [];
    for (const ed of state.editions.values()) (ed.items || []).forEach((x) => { if (x.id !== item.id && x.category === item.category) rel.push(x); });
    if (rel.length < 3) for (const ed of state.editions.values()) (ed.items || []).forEach((x) => { if (x.id !== item.id && !rel.includes(x)) rel.push(x); });

    view.innerHTML = `
      <div class="article-wrap">
        <nav class="toc" aria-label="Tabla de contenidos">
          <p class="toc-title">En esta nota</p>
          <ol>${sections.map((s) => `<li><a href="#${s.id}" data-toc="${s.id}">${esc(s.t)}</a></li>`).join("")}</ol>
          <a class="toc-back" href="#/">← Portada</a>
        </nav>
        <article class="article" id="article">
          <div class="crumbs"><a href="#/">Radar</a><span>/</span><a href="#/c/${cat.slug}">${esc(cat.label)}</a><span>/</span><span>${esc(shortDate(item.date || item._edition))}</span></div>
          <h1>${esc(item.title)}</h1>
          ${item.whyItMatters ? `<p class="dek">${richText(item.whyItMatters)}</p>` : ""}
          <div class="byline">${signal(item)}<span class="tag accent">${esc(item.impact || "Contexto")}</span>${metaLine(item, "de lectura")}${item.paywalled ? '<span class="paywall">Original de pago · ampliado con fuentes abiertas</span>' : ""}</div>
          ${media(item, { eager: true })}
          <div class="prose">
            <h2 id="resumen"><span class="num">01</span>Resumen</h2>
            ${paras.map((p) => `<p>${richText(p)}</p>`).join("")}
            ${item.isUpdate && item.updateNote ? `<p><strong>Actualización:</strong> ${richText(item.updateNote)}</p>` : ""}

            <h2 id="contexto"><span class="num">02</span>Contexto y cobertura</h2>
            <dl class="facts">
              <dt>Categoría</dt><dd><a href="#/c/${cat.slug}">${esc(item.category)}</a></dd>
              <dt>Señal</dt><dd>${esc(item.impact || "Contexto")}</dd>
              <dt>Cubierto por</dt><dd>${esc((item.coveredBy && item.coveredBy.length ? item.coveredBy : [item.source]).join(", "))}</dd>
              <dt>Temas</dt><dd><div class="tag-row">${(item.tags || []).map((t) => `<span class="tag">${esc(t)}</span>`).join("") || "—"}</div></dd>
            </dl>

            <h2 id="fuentes"><span class="num">03</span>Fuentes verificadas</h2>
            <ul class="src-list">
              ${url ? `<li><span class="kicker">Original</span><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(item.source)} ↗</a><span class="host">${esc(host(url))}</span></li>` : ""}
              ${opens.map((o) => `<li><span class="kicker">Abierta</span><a href="${esc(safeUrl(o.url))}" target="_blank" rel="noopener noreferrer">${esc(o.name)} ↗</a><span class="host">${esc(host(o.url))}</span></li>`).join("")}
            </ul>

            <h2 id="ficha"><span class="num">04</span>Ficha técnica</h2>
            <p>Metadatos verificados de esta señal, útiles para citarla o reutilizarla en tus propios flujos.</p>
            <div class="code-block">
              <div class="code-head"><span>signal.json</span><button class="copy-btn" type="button" data-copy="signal">Copiar</button></div>
              <pre><code id="code-signal">${jsonHtml}</code></pre>
            </div>
          </div>
          <div class="article-cta">
            ${url ? `<a class="btn btn-primary" href="${esc(url)}" target="_blank" rel="noopener noreferrer">Leer en ${esc(shortSource(item.source))} ↗</a>` : ""}
            <a class="btn" href="#/c/${cat.slug}">Más de ${esc(cat.label)}</a>
          </div>
        </article>
      </div>
      ${rel.length ? `<section class="related"><div class="section-head"><h2 class="section-title">${RADAR_GLYPH}Sigue leyendo</h2></div><div class="card-grid">${rel.slice(0, 3).map(card).join("")}</div></section>` : ""}`;

    const btn = view.querySelector('[data-copy="signal"]');
    btn.addEventListener("click", () => copyText(json, btn));
    setupToc();
  }

  function copyText(text, btn) {
    const done = () => { btn.textContent = "Copiado ✓"; btn.classList.add("done"); setTimeout(() => { btn.textContent = "Copiar"; btn.classList.remove("done"); }, 1600); };
    const fallback = () => { const ta = document.createElement("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); done(); } catch (_) {} ta.remove(); };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
  }

  let tocObserver = null;
  function setupToc() {
    if (tocObserver) tocObserver.disconnect();
    const links = [...document.querySelectorAll("[data-toc]")];
    links.forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); const t = document.getElementById(a.dataset.toc); if (t) t.scrollIntoView({ behavior: "smooth", block: "start" }); }));
    if (!("IntersectionObserver" in window)) return;
    tocObserver = new IntersectionObserver((entries) => {
      entries.forEach((en) => { if (en.isIntersecting) links.forEach((a) => a.classList.toggle("active", a.dataset.toc === en.target.id)); });
    }, { rootMargin: "-20% 0px -70% 0px" });
    links.forEach((a) => { const t = document.getElementById(a.dataset.toc); if (t) tocObserver.observe(t); });
    if (links[0]) links[0].classList.add("active");
  }

  /* ---------------- reading progress + back to top ---------------- */
  function onScroll() {
    const art = document.getElementById("article");
    const fill = $("#read-progress-fill");
    if (art) {
      const r = art.getBoundingClientRect();
      const total = r.height - window.innerHeight * 0.6;
      const p = Math.min(1, Math.max(0, (-r.top + 80) / Math.max(1, total)));
      fill.style.width = `${(p * 100).toFixed(1)}%`;
    } else fill.style.width = "0";
    $("#btn-back-to-top").classList.toggle("show", window.scrollY > 480);
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  $("#btn-back-to-top").addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));

  /* ---------------- theme ---------------- */
  function syncThemeBtn() {
    const dark = document.documentElement.getAttribute("data-theme") !== "light";
    const b = $("#btn-theme-toggle");
    b.textContent = dark ? "☀" : "☾";
    b.setAttribute("aria-label", dark ? "Cambiar a modo claro" : "Cambiar a modo oscuro");
    document.querySelector('meta[name="theme-color"]').setAttribute("content", dark ? "#04141F" : "#F6F2E8");
  }
  function toggleTheme() {
    const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("ai-radar-suite-theme", next); } catch (_) {}
    syncThemeBtn();
  }
  $("#btn-theme-toggle").addEventListener("click", toggleTheme);
  syncThemeBtn();

  /* ---------------- command palette ---------------- */
  const pal = $("#palette"), palInput = $("#palette-input"), palList = $("#palette-results");
  let palSel = 0, palItems = [], lastFocus = null;
  if (!/Mac|iPhone|iPad/.test(navigator.platform || "")) $("#kbd-hint").textContent = "Ctrl K";

  async function openPalette() {
    lastFocus = document.activeElement;
    pal.classList.add("open");
    palInput.value = "";
    palInput.focus();
    palList.innerHTML = `<li class="meta" style="padding:12px">Cargando índice…</li>`;
    try { await loadSearch(); runSearch(); } catch (_) { palList.innerHTML = `<li class="meta" style="padding:12px">No se pudo cargar el índice de búsqueda.</li>`; }
  }
  function closePalette() { pal.classList.remove("open"); if (lastFocus && lastFocus.focus) lastFocus.focus(); }
  function highlight(text, terms) {
    let out = esc(text);
    terms.forEach((t) => {
      if (t.length < 2) return;
      const re = new RegExp(`(${t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "gi");
      out = out.replace(re, "<mark>$1</mark>");
    });
    return out;
  }
  function runSearch() {
    const q = palInput.value.trim();
    const terms = norm(q).split(/\s+/).filter(Boolean);
    const all = state.search || [];
    let res;
    if (!terms.length) res = all.slice(0, 8);
    else {
      res = all.map((it) => {
        if (!terms.every((t) => it._hay.includes(t))) return null;
        const tt = norm(it.title);
        const score = terms.reduce((s, t) => s + (tt.includes(t) ? 3 : 1), 0) + (IMPACT[it.impact] || 0) * 0.1;
        return { it, score };
      }).filter(Boolean).sort((a, b) => b.score - a.score || String(b.it.date).localeCompare(String(a.it.date))).slice(0, 20).map((x) => x.it);
    }
    palItems = res; palSel = 0;
    const rawTerms = q.split(/\s+/).filter(Boolean);
    palList.innerHTML = res.length ? res.map((it, i) => `<li role="option" class="${i === 0 ? "sel" : ""}" aria-selected="${i === 0}"><a href="${articleHref(it)}"><span class="t">${highlight(it.title, rawTerms)}</span><span class="meta">${esc(catOf(it).label)}<span class="sep">·</span>${esc(shortSource(it.source))}<span class="sep">·</span>${esc(shortDate(it.date || it.editionDate))}</span></a></li>`).join("") : `<li class="meta" style="padding:12px">Sin resultados para “${esc(q)}”.</li>`;
    $("#palette-count").textContent = terms.length ? `${res.length} resultados` : `${all.length} noticias indexadas`;
  }
  function movePal(d) {
    if (!palItems.length) return;
    palSel = (palSel + d + palItems.length) % palItems.length;
    [...palList.children].forEach((li, i) => { li.classList.toggle("sel", i === palSel); li.setAttribute("aria-selected", String(i === palSel)); });
    palList.children[palSel].scrollIntoView({ block: "nearest" });
  }
  palInput.addEventListener("input", runSearch);
  palInput.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); movePal(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); movePal(-1); }
    else if (e.key === "Enter" && palItems[palSel]) { e.preventDefault(); location.hash = articleHref(palItems[palSel]); closePalette(); }
  });
  palList.addEventListener("click", (e) => { if (e.target.closest("a")) closePalette(); });
  pal.addEventListener("click", (e) => { if (e.target === pal) closePalette(); });
  $("#btn-search").addEventListener("click", openPalette);

  document.addEventListener("keydown", (e) => {
    const typing = /INPUT|TEXTAREA|SELECT/.test((e.target && e.target.tagName) || "") || (e.target && e.target.isContentEditable);
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.classList.contains("open") ? closePalette() : openPalette(); return; }
    if (e.key === "Escape" && pal.classList.contains("open")) { e.preventDefault(); closePalette(); return; }
    if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "/") { e.preventDefault(); openPalette(); }
    else if (e.key.toLowerCase() === "t") toggleTheme();
  });

  /* ---------------- suite live pulse ---------------- */
  function applySuitePulse(pulse) {
    if (!pulse) return;
    const stTab = document.querySelector('.suite-tab[href*="ai-status-radar"]');
    if (stTab && pulse.status && !stTab.querySelector(".pulse-dot")) {
      const st = pulse.status;
      const dot = document.createElement("span");
      dot.className = `pulse-dot${st.outage > 0 ? " err" : (st.degraded > 0 ? " warn" : "")}`;
      const lbl = st.outage > 0 ? `${st.outage} outage(s)` : (st.degraded > 0 ? `${st.degraded} degraded` : `All operational (${st.uptime}% 30d)`);
      dot.title = stTab.title = `Status Radar: ${lbl}`;
      stTab.appendChild(dot);
    }
    const dpTab = document.querySelector('.suite-tab[href*="ai-deprecation-radar"]');
    if (dpTab && pulse.depr && pulse.depr.critical > 0 && !dpTab.querySelector(".pulse-pill")) {
      const pill = document.createElement("span");
      pill.className = "pulse-pill";
      pill.textContent = String(pulse.depr.critical);
      pill.title = dpTab.title = `${pulse.depr.critical} critical deprecations (≤30d)`;
      dpTab.appendChild(pill);
    }
  }
  async function initSuitePulse() {
    const KEY = "ai-radar-suite-pulse-v1";
    const TTL = 15 * 60 * 1000;
    try {
      const cached = JSON.parse(sessionStorage.getItem(KEY) || "null");
      if (cached && Date.now() - cached.ts < TTL && cached.data) {
        applySuitePulse(cached.data);
        return;
      }
    } catch (_) {}
    if (location.protocol !== "https:" && location.protocol !== "http:") return;
    const fetchJson = async (url) => {
      const ctrl = new AbortController();
      const tm = setTimeout(() => ctrl.abort(), 4500);
      try {
        const r = await fetch(url, { signal: ctrl.signal });
        return r.ok ? await r.json() : null;
      } catch (_) {
        return null;
      } finally {
        clearTimeout(tm);
      }
    };
    const [stD, dpD] = await Promise.all([
      fetchJson("https://jdombriz.github.io/ai-status-radar/data/latest.json"),
      fetchJson("https://jdombriz.github.io/ai-deprecation-radar/data/latest.json")
    ]);
    const pulse = {};
    if (stD && stD.summary) {
      pulse.status = {
        degraded: Number(stD.summary.degraded_count || 0),
        outage: Number(stD.summary.outage_count || 0),
        uptime: stD.summary.avg_uptime_30d_pct || "—"
      };
    }
    if (dpD && dpD.summary && dpD.summary.urgency_counts) {
      pulse.depr = { critical: Number(dpD.summary.urgency_counts.critical || 0) };
    }
    if (Object.keys(pulse).length) {
      try { sessionStorage.setItem(KEY, JSON.stringify({ ts: Date.now(), data: pulse })); } catch (_) {}
      applySuitePulse(pulse);
    }
  }

  /* ---------------- router ---------------- */
  async function route() {
    const h = location.hash || "#/";
    const m = h.match(/^#\/(n|c|e)\/(.+)$/);
    const isSectionAnchor = /^#[a-z-]+$/.test(h) && h !== "#/";
    if (isSectionAnchor) return; // in-article anchors
    try {
      if (m && m[1] === "n") await renderArticle(decodeURIComponent(m[2]));
      else if (m && m[1] === "c") await renderCategory(m[2]);
      else if (m && m[1] === "e") { state.streamLimit = 12; await renderHome(m[2]); }
      else { state.streamLimit = 12; await renderHome(); }
    } catch (err) {
      view.innerHTML = `<p class="empty">Error cargando datos: ${esc(err.message)}</p>`;
    }
    window.scrollTo(0, 0);
    onScroll();
    const idx = state.index;
    if (idx && idx.updatedAt) $("#footer-updated").textContent = `Actualizado ${idx.updatedAt.replace("T", " ").replace("Z", " UTC")}`;
  }
  window.addEventListener("hashchange", route);
  initSuitePulse();
  route();
})();

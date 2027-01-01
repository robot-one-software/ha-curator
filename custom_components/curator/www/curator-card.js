/*
 * Curator card: a dashboard card for Curator feed sensors.
 *
 * Served by the Curator integration and loaded on every dashboard, so it needs
 * no resource entry. Plain web components, no build step, no dependencies.
 *
 * Layouts: list, grid, feature, rotate, headlines. Every text block, the image
 * placement, typography, timing and tap behaviour are options; see README.
 */

const CARD_TYPE = "curator-card";
const EDITOR_TYPE = "curator-card-editor";

const DEFAULTS = Object.freeze({
  entity: "",
  layout: "list", // list | grid | feature | rotate | headlines
  title: "",
  show_header: true,
  show_updated: true,
  show_status: true,
  max_stories: 6,
  columns: 2,
  sort: "importance", // importance | newest
  categories: [],
  show_images: true,
  image_position: "left", // left | right | top | background | none
  image_aspect: "16:9", // 16:9 | 4:3 | 3:2 | 1:1 | auto
  image_fit: "cover", // cover | contain
  image_width: 120, // px, list layout side images
  image_radius: 8,
  show_headline: true,
  show_summary: true,
  show_source: true,
  show_category: true,
  show_published: true,
  show_breaking: true,
  show_rank: false,
  time_format: "relative", // relative | time | date | datetime
  headline_size: "medium", // small | medium | large | xlarge
  headline_lines: 2,
  summary_lines: 3,
  headline_font: "",
  dense: false,
  divider: true,
  rotate_interval: 10,
  rotate_transition: "fade", // fade | slide | none
  pause_on_hover: true,
  show_dots: true,
  tap_action: "url", // url | more-info | none
  accent_color: "",
  background: "",
  text_color: "",
  empty_text: "No stories yet",
});

const LAYOUTS = ["list", "grid", "feature", "rotate", "headlines"];
const TRANSITIONS = ["fade", "slide", "none"];
const ASPECTS = { "16:9": "16 / 9", "4:3": "4 / 3", "3:2": "3 / 2", "1:1": "1 / 1", auto: "auto" };
const HEADLINE_SIZES = { small: "0.95rem", medium: "1.1rem", large: "1.35rem", xlarge: "1.7rem" };

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const clampInt = (v, lo, hi, fallback) => {
  const n = Number.parseInt(v, 10);
  return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : fallback;
};

const safeUrl = (u) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : null);
const localUrl = (u) => (typeof u === "string" && (/^https?:\/\//i.test(u) || u.startsWith("/")) ? u : null);

function language(hass) {
  return hass?.locale?.language || hass?.language || navigator.language || "en";
}

function hour12(hass) {
  const fmt = hass?.locale?.time_format;
  if (fmt === "12") return true;
  if (fmt === "24") return false;
  return undefined; // language default
}

function formatWhen(iso, mode, hass, now = Date.now()) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const lang = language(hass);
  if (mode === "time") return d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit", hour12: hour12(hass) });
  if (mode === "date") return d.toLocaleDateString(lang, { month: "short", day: "numeric" });
  if (mode === "datetime") {
    return d.toLocaleString(lang, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: hour12(hass) });
  }
  const diff = (d.getTime() - now) / 1000;
  const abs = Math.abs(diff);
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
  if (abs < 60) return "just now";
  if (abs < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  if (abs < 86400 * 14) return rtf.format(Math.round(diff / 86400), "day");
  return d.toLocaleDateString(lang, { month: "short", day: "numeric" });
}

function normalizeConfig(raw) {
  const c = { ...DEFAULTS, ...(raw || {}) };
  if (!LAYOUTS.includes(c.layout)) c.layout = DEFAULTS.layout;
  if (!TRANSITIONS.includes(c.rotate_transition)) c.rotate_transition = DEFAULTS.rotate_transition;
  c.max_stories = clampInt(c.max_stories, 1, 50, DEFAULTS.max_stories);
  c.columns = clampInt(c.columns, 1, 6, DEFAULTS.columns);
  c.image_width = clampInt(c.image_width, 40, 600, DEFAULTS.image_width);
  c.image_radius = clampInt(c.image_radius, 0, 48, DEFAULTS.image_radius);
  c.headline_lines = clampInt(c.headline_lines, 1, 6, DEFAULTS.headline_lines);
  c.summary_lines = clampInt(c.summary_lines, 1, 12, DEFAULTS.summary_lines);
  c.rotate_interval = clampInt(c.rotate_interval, 2, 600, DEFAULTS.rotate_interval);
  if (!(c.image_position in { left: 1, right: 1, top: 1, background: 1, none: 1 })) c.image_position = DEFAULTS.image_position;
  if (!(c.image_aspect in ASPECTS)) c.image_aspect = DEFAULTS.image_aspect;
  if (!(c.headline_size in HEADLINE_SIZES)) c.headline_size = DEFAULTS.headline_size;
  if (!Array.isArray(c.categories)) c.categories = typeof c.categories === "string" && c.categories ? [c.categories] : [];
  return c;
}

const STYLE = `
  :host { display: block; }
  ha-card {
    overflow: hidden;
    height: 100%;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    background: var(--curator-background, var(--ha-card-background, var(--card-background-color, #fff)));
    color: var(--curator-text-color, var(--primary-text-color));
  }
  .header {
    display: flex; align-items: baseline; justify-content: space-between; gap: 12px;
    padding: var(--curator-pad, 16px) var(--curator-pad, 16px) 0;
  }
  .header .title { font-size: 1.25rem; font-weight: 500; line-height: 1.3; margin: 0; }
  .header .meta { font-size: 0.8rem; color: var(--secondary-text-color); white-space: nowrap; }
  .banner {
    margin: 8px var(--curator-pad, 16px) 0; padding: 6px 10px; border-radius: 6px; font-size: 0.8rem;
    background: var(--warning-color, #ffa600); color: var(--text-primary-color, #fff);
  }
  .banner.error { background: var(--error-color, #db4437); }
  .banner.info { background: var(--info-color, #4a90d9); }
  .body { padding: var(--curator-pad, 16px); display: flex; flex-direction: column; gap: var(--curator-gap, 12px); flex: 1; min-height: 0; }
  .empty { color: var(--secondary-text-color); font-style: italic; }

  .story { display: flex; gap: 12px; min-width: 0; position: relative; align-items: flex-start; }
  .story.tappable { cursor: pointer; }
  .story.tappable:hover .headline { text-decoration: underline; }
  .story.img-right { flex-direction: row-reverse; }
  .story.img-top { flex-direction: column; }
  .story.divided + .story.divided { border-top: 1px solid var(--divider-color); padding-top: var(--curator-gap, 12px); }

  .thumb {
    flex: 0 0 auto; overflow: hidden; border-radius: var(--curator-image-radius, 8px);
    background: var(--secondary-background-color, rgba(127,127,127,0.15));
    width: var(--curator-image-width, 120px); aspect-ratio: var(--curator-image-aspect, 16 / 9);
    display: flex; align-items: center; justify-content: center; position: relative;
  }
  .story.img-top .thumb, .grid .thumb, .feature-main .thumb, .rotate-stage .thumb { width: 100%; }
  .thumb img { width: 100%; height: 100%; object-fit: var(--curator-image-fit, cover); display: block; }
  .thumb .ph { color: var(--secondary-text-color); opacity: 0.6; font-size: 2rem; }
  .text { min-width: 0; display: flex; flex-direction: column; gap: 4px; flex: 1; }
  .headline {
    font-family: var(--curator-headline-font, inherit);
    font-size: var(--curator-headline-size, 1.1rem); font-weight: 600; line-height: 1.25; margin: 0;
    display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: var(--curator-headline-lines, 2); overflow: hidden;
  }
  .byline { font-size: 0.8rem; color: var(--secondary-text-color); display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; }
  .byline .source { font-weight: 500; color: var(--curator-text-color, var(--primary-text-color)); }
  .chip {
    display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 0.7rem; font-weight: 600; letter-spacing: 0.02em;
    background: color-mix(in srgb, var(--curator-accent, var(--primary-color)) 18%, transparent);
    color: var(--curator-accent, var(--primary-color)); text-transform: uppercase;
  }
  .chip.breaking { background: var(--error-color, #db4437); color: #fff; }
  .rank { font-size: 0.75rem; font-weight: 700; color: var(--curator-accent, var(--primary-color)); min-width: 1.3em; }
  .summary {
    font-size: var(--curator-summary-size, 0.9rem); line-height: 1.4; color: var(--curator-text-color, var(--primary-text-color)); opacity: 0.9; margin: 0;
    display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: var(--curator-summary-lines, 3); overflow: hidden;
  }

  /* Image behind the text, headline overlaid */
  .story.img-bg { display: block; }
  /* The tile is at least the chosen aspect (the ::before spacer) and grows with its text. */
  .story.img-bg .thumb { width: 100%; display: grid; align-items: end; aspect-ratio: auto; }
  .story.img-bg .thumb::before { content: ""; grid-area: 1 / 1; width: 100%; aspect-ratio: var(--curator-image-aspect, 16 / 9); }
  .story.img-bg .thumb > img { position: absolute; inset: 0; width: 100%; height: 100%; }
  .story.img-bg .thumb > .ph { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; }
  .story.img-bg .thumb > .overlay { grid-area: 1 / 1; }
  .story.img-bg .overlay {
    position: relative; box-sizing: border-box; width: 100%; padding: 40px 12px 12px;
    background: linear-gradient(to top, rgba(0,0,0,0.85), rgba(0,0,0,0.0));
    color: #fff; border-radius: 0 0 var(--curator-image-radius, 8px) var(--curator-image-radius, 8px);
  }
  .story.img-bg .overlay .headline, .story.img-bg .overlay .byline, .story.img-bg .overlay .byline .source { color: #fff; }
  .story.img-bg .overlay .byline { opacity: 0.85; }
  .story.img-bg .below { padding-top: 8px; }

  .grid { display: grid; grid-template-columns: repeat(var(--curator-columns, 2), minmax(0, 1fr)); gap: var(--curator-gap, 12px); }
  .grid .story { flex-direction: column; }

  .feature { display: flex; flex-direction: column; gap: var(--curator-gap, 12px); }
  .feature-rest .story .thumb { width: calc(var(--curator-image-width, 120px) * 0.6); }

  .rotate { position: relative; min-height: 0; }
  .rotate-stage { position: relative; }
  .rotate-stage .story { width: 100%; }
  .rotate-stage .story.leaving { position: absolute; inset: 0; pointer-events: none; }
  .rotate.fade .story { transition: opacity 500ms ease; }
  .rotate.fade .story.enter { opacity: 0; }
  .rotate.fade .story.leaving { opacity: 0; }
  .rotate.slide .story { transition: transform 450ms ease, opacity 450ms ease; }
  .rotate.slide .story.enter { transform: translateX(40px); opacity: 0; }
  .rotate.slide .story.leaving { transform: translateX(-40px); opacity: 0; }
  .dots { display: flex; justify-content: center; gap: 6px; margin-top: 10px; }
  .dots button {
    all: unset; width: 7px; height: 7px; border-radius: 50%; cursor: pointer;
    background: var(--secondary-text-color); opacity: 0.35;
  }
  .dots button.active { opacity: 1; background: var(--curator-accent, var(--primary-color)); }

  .headlines { display: flex; flex-direction: column; gap: 6px; }
  .headlines .story { gap: 8px; align-items: baseline; }
  .headlines .byline { flex: 0 0 auto; white-space: nowrap; max-width: 40%; overflow: hidden; text-overflow: ellipsis; display: block; }
  .headlines .headline { font-size: calc(var(--curator-headline-size, 1.1rem) * 0.85); font-weight: 500; -webkit-line-clamp: 1; }
  .headlines .when { font-size: 0.75rem; color: var(--secondary-text-color); white-space: nowrap; margin-left: auto; }

  .footer { padding: 0 var(--curator-pad, 16px) var(--curator-pad, 16px); font-size: 0.75rem; color: var(--secondary-text-color); display: flex; justify-content: space-between; gap: 8px; }
  :host([dense]) ha-card { --curator-pad: 10px; --curator-gap: 8px; }
`;

class CuratorCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement(EDITOR_TYPE);
  }

  static getStubConfig(hass, entities) {
    const all = entities || Object.keys(hass?.states || {});
    const entity =
      all.find((id) => id.startsWith("sensor.") && hass?.states?.[id]?.attributes?.feed_id) ||
      all.find((id) => id.startsWith("sensor.curator_")) ||
      "";
    return { entity, layout: "list", max_stories: 5 };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = normalizeConfig({});
    this._hass = null;
    this._stateObj = null;
    this._index = 0;
    this._timer = null;
    this._clock = null;
    this._paused = false;
    this._onClick = this._onClick.bind(this);
    this._onError = this._onError.bind(this);
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    if (!config.entity) throw new Error("Pick a Curator feed sensor (entity)");
    this._config = normalizeConfig(config);
    this._index = 0;
    this.toggleAttribute("dense", !!this._config.dense);
    this._render(true);
    this._armTimers();
  }

  set hass(hass) {
    this._hass = hass;
    const st = hass?.states?.[this._config.entity] || null;
    if (st !== this._stateObj) {
      const before = this._stateObj;
      this._stateObj = st;
      if (!before || !st || before.attributes?.batch_id !== st.attributes?.batch_id) this._index = 0;
      this._render(false);
    }
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this.shadowRoot.addEventListener("click", this._onClick);
    this.shadowRoot.addEventListener("error", this._onError, true);
    this.addEventListener("mouseenter", () => (this._paused = true));
    this.addEventListener("mouseleave", () => (this._paused = false));
    this._armTimers();
  }

  disconnectedCallback() {
    this.shadowRoot.removeEventListener("click", this._onClick);
    this.shadowRoot.removeEventListener("error", this._onError, true);
    this._clearTimers();
  }

  getCardSize() {
    const c = this._config;
    const n = Math.min(c.max_stories, this._stories().length || c.max_stories);
    if (c.layout === "rotate") return c.image_position === "none" ? 3 : 5;
    if (c.layout === "headlines") return 1 + Math.ceil(n / 2);
    if (c.layout === "grid") return 2 + Math.ceil(n / c.columns) * 3;
    if (c.layout === "feature") return 5 + Math.max(0, n - 1) * 2;
    return 1 + n * (c.image_position === "top" ? 4 : 2);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  // ---- data -------------------------------------------------------------

  _stories() {
    const attrs = this._stateObj?.attributes || {};
    let list = Array.isArray(attrs.stories) ? attrs.stories.filter((s) => s && typeof s === "object") : [];
    const c = this._config;
    if (c.categories.length) {
      const wanted = new Set(c.categories.map((x) => String(x).toLowerCase()));
      list = list.filter((s) => wanted.has(String(s.category || "").toLowerCase()));
    }
    if (c.sort === "newest") {
      list = [...list].sort((a, b) => new Date(b.published || 0) - new Date(a.published || 0));
    }
    return list.slice(0, c.max_stories);
  }

  _imageFor(story) {
    if (!this._config.show_images || this._config.image_position === "none") return null;
    const main = localUrl(story.image_url);
    const fallback = localUrl(story.image_fallback_url);
    return { src: main || fallback, fallback: main ? fallback : null, alt: story.image_alt || "" };
  }

  // ---- rendering --------------------------------------------------------

  _vars() {
    const c = this._config;
    const v = [
      `--curator-image-width:${c.image_width}px`,
      `--curator-image-radius:${c.image_radius}px`,
      `--curator-image-aspect:${ASPECTS[c.image_aspect]}`,
      `--curator-image-fit:${c.image_fit === "contain" ? "contain" : "cover"}`,
      `--curator-headline-size:${HEADLINE_SIZES[c.headline_size]}`,
      `--curator-headline-lines:${c.headline_lines}`,
      `--curator-summary-lines:${c.summary_lines}`,
      `--curator-columns:${c.columns}`,
    ];
    if (c.headline_font) v.push(`--curator-headline-font:${c.headline_font.replace(/[;{}]/g, "")}`);
    if (c.accent_color) v.push(`--curator-accent:${c.accent_color.replace(/[;{}]/g, "")}`);
    if (c.background) v.push(`--curator-background:${c.background.replace(/[;{}]/g, "")}`);
    if (c.text_color) v.push(`--curator-text-color:${c.text_color.replace(/[;{}]/g, "")}`);
    return v.join(";");
  }

  _render(full) {
    const root = this.shadowRoot;
    if (full || !root.querySelector("ha-card")) {
      root.innerHTML = `<style>${STYLE}</style><ha-card style="${esc(this._vars())}"></ha-card>`;
    }
    const card = root.querySelector("ha-card");
    card.setAttribute("style", this._vars());
    card.innerHTML = this._renderHeader() + this._renderBanner() + `<div class="body">${this._renderBody()}</div>` + this._renderFooter();
  }

  _renderHeader() {
    const c = this._config;
    if (!c.show_header) return "";
    const attrs = this._stateObj?.attributes || {};
    const title = c.title || attrs.friendly_name || attrs.feed_name || "Curator";
    let meta = "";
    if (c.show_updated && attrs.last_updated) meta = `Updated ${esc(formatWhen(attrs.last_updated, "relative", this._hass))}`;
    return `<div class="header"><h2 class="title">${esc(title)}</h2>${meta ? `<span class="meta">${meta}</span>` : ""}</div>`;
  }

  _renderBanner() {
    if (!this._config.show_status) return "";
    if (!this._stateObj) return `<div class="banner error">Entity not found: ${esc(this._config.entity)}</div>`;
    const a = this._stateObj.attributes || {};
    const status = a.status;
    if (status === "error") return `<div class="banner error">Refresh failed${a.last_error ? `: ${esc(a.last_error)}` : ""}</div>`;
    if (status === "stale") return `<div class="banner">Showing older stories${a.last_error ? `: ${esc(a.last_error)}` : ""}</div>`;
    if (status === "not_ready") return `<div class="banner info">Waiting for the first refresh</div>`;
    if (status === "paused") return `<div class="banner info">Feed paused</div>`;
    return "";
  }

  _renderFooter() {
    const c = this._config;
    const a = this._stateObj?.attributes;
    if (!a || c.show_header || !c.show_updated || !a.last_updated) return "";
    return `<div class="footer"><span>Updated ${esc(formatWhen(a.last_updated, "relative", this._hass))}</span><span>${esc(a.feed_name || "")}</span></div>`;
  }

  _renderBody() {
    const stories = this._stories();
    if (!stories.length) return `<div class="empty">${esc(this._config.empty_text)}</div>`;
    const c = this._config;
    switch (c.layout) {
      case "grid":
        return `<div class="grid">${stories.map((s, i) => this._story(s, i, { position: c.image_position === "left" || c.image_position === "right" ? "top" : c.image_position })).join("")}</div>`;
      case "feature": {
        const [first, ...rest] = stories;
        const mainPos = c.image_position === "none" ? "none" : c.image_position === "top" ? "top" : "background";
        return (
          `<div class="feature"><div class="feature-main">${this._story(first, 0, { position: mainPos, summary: true })}</div>` +
          `<div class="feature-rest">${rest.map((s, i) => this._story(s, i + 1, { position: c.image_position === "none" || c.image_position === "top" ? "none" : "left", summary: false, divided: true })).join("")}</div></div>`
        );
      }
      case "rotate": {
        const i = Math.min(this._index, stories.length - 1);
        const pos = c.image_position;
        const dots = c.show_dots && stories.length > 1
          ? `<div class="dots">${stories.map((_, k) => `<button data-goto="${k}" class="${k === i ? "active" : ""}" aria-label="Story ${k + 1}"></button>`).join("")}</div>`
          : "";
        return `<div class="rotate ${c.rotate_transition}"><div class="rotate-stage">${this._story(stories[i], i, { position: pos })}</div>${dots}</div>`;
      }
      case "headlines":
        return `<div class="headlines">${stories.map((s, i) => this._headline(s, i)).join("")}</div>`;
      default:
        return stories.map((s, i) => this._story(s, i, { position: c.image_position, divided: c.divider })).join("");
    }
  }

  _headline(story, i) {
    const c = this._config;
    const tappable = c.tap_action !== "none" ? " tappable" : "";
    return (
      `<div class="story${tappable}" data-index="${i}">` +
      (c.show_rank ? `<span class="rank">${i + 1}</span>` : "") +
      (c.show_source && story.source ? `<span class="byline"><span class="source">${esc(story.source)}</span></span>` : "") +
      `<h3 class="headline">${esc(story.headline)}</h3>` +
      (c.show_published && story.published ? `<span class="when">${esc(formatWhen(story.published, c.time_format, this._hass))}</span>` : "") +
      `</div>`
    );
  }

  _byline(story, i, light) {
    const c = this._config;
    const parts = [];
    if (c.show_rank) parts.push(`<span class="rank">${i + 1}</span>`);
    if (c.show_breaking && story.breaking) parts.push(`<span class="chip breaking">Breaking</span>`);
    if (c.show_source && story.source) parts.push(`<span class="source">${esc(story.source)}</span>`);
    if (c.show_category && story.category) parts.push(`<span class="chip">${esc(story.category)}</span>`);
    if (c.show_published && story.published) parts.push(`<span class="when">${esc(formatWhen(story.published, c.time_format, this._hass))}</span>`);
    if (!parts.length) return "";
    return `<div class="byline${light ? " light" : ""}">${parts.join("")}</div>`;
  }

  _thumbInner(story) {
    const img = this._imageFor(story);
    if (!img) return "";
    return img.src
      ? `<img src="${esc(img.src)}" alt="${esc(img.alt)}" loading="lazy" data-fallback="${esc(img.fallback || "")}">`
      : `<span class="ph"><ha-icon icon="mdi:newspaper-variant-outline"></ha-icon></span>`;
  }

  _thumb(story) {
    const inner = this._thumbInner(story);
    return inner ? `<div class="thumb">${inner}</div>` : "";
  }

  _story(story, i, opts = {}) {
    const c = this._config;
    const position = opts.position ?? c.image_position;
    const showSummary = (opts.summary ?? c.show_summary) && story.summary;
    const tappable = c.tap_action !== "none" ? " tappable" : "";
    const divided = opts.divided ? " divided" : "";
    const headline = c.show_headline ? `<h3 class="headline">${esc(story.headline)}</h3>` : "";
    const summary = showSummary ? `<p class="summary">${esc(story.summary)}</p>` : "";
    if (position === "background" && this._imageFor(story)) {
      return (
        `<div class="story img-bg${tappable}${divided}" data-index="${i}">` +
        `<div class="thumb">${this._thumbInner(story)}` +
        `<div class="overlay">${headline}${this._byline(story, i, true)}</div></div>` +
        (summary ? `<div class="below">${summary}</div>` : "") +
        `</div>`
      );
    }
    const cls = position === "right" ? " img-right" : position === "top" || position === "background" ? " img-top" : "";
    const thumb = position === "none" ? "" : this._thumb(story);
    return `<div class="story${cls}${tappable}${divided}" data-index="${i}">${thumb}<div class="text">${headline}${this._byline(story, i)}${summary}</div></div>`;
  }

  // ---- behaviour --------------------------------------------------------

  _onClick(ev) {
    const dot = ev.composedPath().find((n) => n?.dataset?.goto !== undefined);
    if (dot) {
      this._index = Number(dot.dataset.goto);
      this._render(false);
      this._armTimers();
      return;
    }
    const el = ev.composedPath().find((n) => n?.classList?.contains?.("story"));
    if (!el) return;
    const story = this._stories()[Number(el.dataset.index)];
    if (!story) return;
    const action = this._config.tap_action;
    if (action === "more-info") {
      this.dispatchEvent(new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId: this._config.entity } }));
    } else if (action === "url") {
      const url = safeUrl(story.url);
      if (url) window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  _onError(ev) {
    const img = ev.target;
    if (!(img instanceof HTMLImageElement)) return;
    const fallback = img.dataset.fallback;
    if (fallback) {
      img.dataset.fallback = "";
      img.src = fallback;
    } else {
      img.replaceWith(Object.assign(document.createElement("span"), { className: "ph", innerHTML: '<ha-icon icon="mdi:newspaper-variant-outline"></ha-icon>' }));
    }
  }

  _armTimers() {
    this._clearTimers();
    if (!this.isConnected) return;
    const c = this._config;
    if (c.layout === "rotate") {
      this._timer = setInterval(() => this._advance(), c.rotate_interval * 1000);
    }
    if ((c.show_published && c.time_format === "relative") || c.show_updated) {
      this._clock = setInterval(() => this._render(false), 60000);
    }
  }

  _clearTimers() {
    if (this._timer) clearInterval(this._timer);
    if (this._clock) clearInterval(this._clock);
    this._timer = this._clock = null;
  }

  _advance() {
    if (this._paused && this._config.pause_on_hover) return;
    const stories = this._stories();
    if (stories.length < 2) return;
    const next = (this._index + 1) % stories.length;
    const stage = this.shadowRoot.querySelector(".rotate-stage");
    const old = stage?.querySelector(".story:not(.leaving)");
    this._index = next;
    if (!stage || !old || this._config.rotate_transition === "none") {
      this._render(false);
      return;
    }
    const tmp = document.createElement("div");
    tmp.innerHTML = this._story(stories[next], next, { position: this._config.image_position });
    const fresh = tmp.firstElementChild;
    fresh.classList.add("enter");
    old.classList.add("leaving");
    stage.appendChild(fresh);
    requestAnimationFrame(() => requestAnimationFrame(() => fresh.classList.remove("enter")));
    setTimeout(() => {
      old.remove();
      const dots = this.shadowRoot.querySelectorAll(".dots button");
      dots.forEach((b, k) => b.classList.toggle("active", k === next));
    }, 520);
  }
}

// ---- editor ---------------------------------------------------------------

async function ensureHaForm() {
  if (customElements.get("ha-form")) return;
  try {
    const helpers = await window.loadCardHelpers?.();
    const el = await helpers?.createCardElement?.({ type: "entities", entities: [] });
    await el?.constructor?.getConfigElement?.();
  } catch (_) {
    /* the form element may still be registered by the frontend later */
  }
  // Never hang the editor: the element upgrades on its own once the frontend defines it.
  await Promise.race([customElements.whenDefined("ha-form"), new Promise((r) => setTimeout(r, 3000))]).catch(() => {});
}

const sel = (options) => ({ select: { mode: "dropdown", options: options.map(([value, label]) => ({ value, label })) } });
const num = (min, max, step = 1, mode = "box") => ({ number: { min, max, step, mode } });
const bool = { boolean: {} };
const text = { text: {} };

function editorSchema(layout) {
  const imagePositions =
    layout === "grid"
      ? [["top", "Above the text"], ["background", "Behind the headline"], ["none", "No image"]]
      : layout === "feature"
        ? [["background", "Lead story: image behind headline"], ["top", "Lead story: image above"], ["none", "No images"]]
        : [["left", "Left"], ["right", "Right"], ["top", "Above the text"], ["background", "Behind the headline"], ["none", "No image"]];
  const schema = [
    { name: "entity", required: true, selector: { entity: { filter: [{ integration: "curator", domain: "sensor" }] } } },
    {
      type: "grid",
      name: "",
      schema: [
        { name: "layout", selector: sel([["list", "List"], ["grid", "Grid"], ["feature", "Feature + list"], ["rotate", "Rotating story"], ["headlines", "Headlines only"]]) },
        { name: "max_stories", selector: num(1, 50) },
        ...(layout === "grid" ? [{ name: "columns", selector: num(1, 6) }] : []),
        { name: "sort", selector: sel([["importance", "Importance (feed order)"], ["newest", "Newest first"]]) },
      ],
    },
    { name: "title", selector: text },
    {
      type: "grid",
      name: "",
      schema: [
        { name: "show_header", selector: bool },
        { name: "show_updated", selector: bool },
        { name: "show_status", selector: bool },
        { name: "dense", selector: bool },
      ],
    },
  ];
  if (layout !== "headlines") {
    schema.push({
      type: "expandable",
      name: "",
      title: "Images",
      schema: [
        {
          type: "grid",
          name: "",
          schema: [
            { name: "show_images", selector: bool },
            { name: "image_position", selector: sel(imagePositions) },
            { name: "image_aspect", selector: sel([["16:9", "16:9"], ["4:3", "4:3"], ["3:2", "3:2"], ["1:1", "Square"], ["auto", "Natural"]]) },
            { name: "image_fit", selector: sel([["cover", "Fill (crop)"], ["contain", "Fit (letterbox)"]]) },
            { name: "image_width", selector: num(40, 600, 10) },
            { name: "image_radius", selector: num(0, 48) },
          ],
        },
      ],
    });
  }
  schema.push({
    type: "expandable",
    name: "",
    title: "Text",
    schema: [
      {
        type: "grid",
        name: "",
        schema: [
          { name: "show_headline", selector: bool },
          { name: "show_summary", selector: bool },
          { name: "show_source", selector: bool },
          { name: "show_category", selector: bool },
          { name: "show_published", selector: bool },
          { name: "show_breaking", selector: bool },
          { name: "show_rank", selector: bool },
          { name: "divider", selector: bool },
        ],
      },
      {
        type: "grid",
        name: "",
        schema: [
          { name: "time_format", selector: sel([["relative", "Relative (2 hours ago)"], ["time", "Time"], ["date", "Date"], ["datetime", "Date and time"]]) },
          { name: "headline_size", selector: sel([["small", "Small"], ["medium", "Medium"], ["large", "Large"], ["xlarge", "Extra large"]]) },
          { name: "headline_lines", selector: num(1, 6) },
          { name: "summary_lines", selector: num(1, 12) },
        ],
      },
      { name: "headline_font", selector: text },
      { name: "empty_text", selector: text },
    ],
  });
  if (layout === "rotate") {
    schema.push({
      type: "expandable",
      name: "",
      title: "Rotation",
      schema: [
        {
          type: "grid",
          name: "",
          schema: [
            { name: "rotate_interval", selector: num(2, 600) },
            { name: "rotate_transition", selector: sel([["fade", "Fade"], ["slide", "Slide"], ["none", "None"]]) },
            { name: "pause_on_hover", selector: bool },
            { name: "show_dots", selector: bool },
          ],
        },
      ],
    });
  }
  schema.push({
    type: "expandable",
    name: "",
    title: "Behaviour and colours",
    schema: [
      { name: "tap_action", selector: sel([["url", "Open the article"], ["more-info", "Show the sensor"], ["none", "Nothing"]]) },
      { name: "categories", selector: { select: { multiple: true, custom_value: true, options: [] } } },
      {
        type: "grid",
        name: "",
        schema: [
          { name: "accent_color", selector: text },
          { name: "background", selector: text },
          { name: "text_color", selector: text },
        ],
      },
    ],
  });
  return schema;
}

const LABELS = {
  entity: "Feed sensor",
  layout: "Layout",
  max_stories: "Stories to show",
  columns: "Columns",
  sort: "Order",
  title: "Title (blank = feed name)",
  show_header: "Show header",
  show_updated: "Show updated time",
  show_status: "Show feed status",
  dense: "Compact spacing",
  show_images: "Show images",
  image_position: "Image position",
  image_aspect: "Image shape",
  image_fit: "Image scaling",
  image_width: "Side image width (px)",
  image_radius: "Image corner radius (px)",
  show_headline: "Headline",
  show_summary: "Summary",
  show_source: "Source",
  show_category: "Category chip",
  show_published: "Published time",
  show_breaking: "Breaking badge",
  show_rank: "Rank number",
  divider: "Divider between stories",
  time_format: "Time format",
  headline_size: "Headline size",
  headline_lines: "Headline lines",
  summary_lines: "Summary lines",
  headline_font: "Headline font (CSS font-family)",
  empty_text: "Text when empty",
  rotate_interval: "Seconds per story",
  rotate_transition: "Transition",
  pause_on_hover: "Pause on hover",
  show_dots: "Show position dots",
  tap_action: "Tap on a story",
  categories: "Only these categories",
  accent_color: "Accent colour (CSS)",
  background: "Card background (CSS)",
  text_color: "Text colour (CSS)",
};

class CuratorCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._form = null;
  }

  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) this._form.hass = hass;
    this._fillCategories();
  }

  async _render() {
    await ensureHaForm();
    if (!this._form) {
      this.shadowRoot.innerHTML = "";
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => LABELS[s.name] || s.name;
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        const value = { ...ev.detail.value };
        // Drop values equal to the defaults so stored YAML stays short.
        for (const [k, v] of Object.entries(value)) {
          if (k !== "entity" && k !== "type" && JSON.stringify(v) === JSON.stringify(DEFAULTS[k])) delete value[k];
          if (v === "" || v === null || (Array.isArray(v) && !v.length)) delete value[k];
        }
        this._config = { type: `custom:${CARD_TYPE}`, ...value };
        this.dispatchEvent(new CustomEvent("config-changed", { bubbles: true, composed: true, detail: { config: this._config } }));
        this._render();
      });
      this.shadowRoot.appendChild(this._form);
    }
    const layout = LAYOUTS.includes(this._config.layout) ? this._config.layout : "list";
    this._form.hass = this._hass;
    this._form.schema = editorSchema(layout);
    this._form.data = { ...DEFAULTS, ...this._config };
    this._fillCategories();
  }

  _fillCategories() {
    if (!this._form || !this._hass || !this._config.entity) return;
    const stories = this._hass.states?.[this._config.entity]?.attributes?.stories || [];
    const cats = [...new Set(stories.map((s) => s?.category).filter(Boolean))];
    const key = `${this._config.entity}|${cats.join("|")}`;
    if (key === this._catsKey) return; // avoid re-rendering the form on every state change
    this._catsKey = key;
    const walk = (schema) =>
      schema.forEach((s) => {
        if (s.name === "categories") s.selector.select.options = cats.map((c) => ({ value: c, label: c }));
        if (s.schema) walk(s.schema);
      });
    walk(this._form.schema || []);
    this._form.schema = [...(this._form.schema || [])];
  }
}

if (!customElements.get(CARD_TYPE)) customElements.define(CARD_TYPE, CuratorCard);
if (!customElements.get(EDITOR_TYPE)) customElements.define(EDITOR_TYPE, CuratorCardEditor);

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: "Curator",
    description: "Stories from a Curator feed: list, grid, feature, rotating or headlines, with images.",
    preview: true,
    documentationURL: "https://github.com/robot-one-software/ha-curator#dashboard-card",
  });
}

console.info("%cCURATOR CARD%c loaded", "background:#1c4e80;color:#fff;padding:2px 6px;border-radius:3px", "");

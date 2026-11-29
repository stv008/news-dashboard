"""
Dashboard Builder
Generates a beautiful HTML dashboard from stored articles.
"""

import os
import sqlite3
import re
import json
import html as html_mod
from html.parser import HTMLParser
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

DISPLAY_TZ = ZoneInfo("Europe/Bucharest")
from config import (
    DB_PATH, OUTPUT_HTML, MAX_ARTICLES_PER_PUB, LOOKBACK_HOURS, LOOKBACK_OVERRIDES,
    PUB_COLORS, PUB_TIERS, TIER_ORDER, TIER_LABELS, PUB_LANGUAGES,
)


def esc(text):
    """Escape a string for safe HTML attribute and content insertion."""
    if not text:
        return ""
    return html_mod.escape(str(text), quote=True)


def safe_url(url):
    """Return url only if it is http(s); anything else (javascript:, data:) becomes ''."""
    url = (url or "").strip()
    return url if re.match(r"^https?://", url, re.IGNORECASE) else ""


class _AllowlistSanitizer(HTMLParser):
    """Rebuild HTML keeping only the tags/attributes the briefing uses.

    Allowlist, not blocklist: unknown tags are dropped (their text kept and
    escaped), unknown attributes are dropped, links must be http(s), and the
    contents of script/style-like elements are discarded entirely.
    """
    ALLOWED = {
        "p": {"class"}, "div": {"class", "data-priority"}, "span": {"class"},
        "a": {"href", "target", "rel"}, "strong": set(), "em": set(),
    }
    DROP_CONTENT = {"script", "style", "iframe", "object", "embed", "template", "noscript", "svg", "math"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in self.ALLOWED:
            return
        kept = []
        for name, value in attrs:
            if name not in self.ALLOWED[tag] or value is None:
                continue
            if name == "href":
                value = safe_url(value)
                if not value:
                    continue
            if name == "target":
                value = "_blank"
            if name == "rel":
                value = "noopener"
            kept.append(f' {name}="{html_mod.escape(value, quote=True)}"')
        self.out.append(f"<{tag}{''.join(kept)}>")
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.stack:
            return
        while self.stack:                      # close any unclosed children too
            t = self.stack.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html_mod.escape(data, quote=False))

    def result(self):
        self.close()
        return "".join(self.out) + "".join(f"</{t}>" for t in reversed(self.stack))


def sanitize_ai_html(raw_html):
    """Allowlist-sanitize the AI briefing HTML (defence in depth; the summarizer
    already renders escaped HTML itself)."""
    if not raw_html:
        return raw_html
    parser = _AllowlistSanitizer()
    parser.feed(raw_html)
    return parser.result()


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>News Dashboard - {{ date }}</title>
    <meta name="theme-color" content="#0f1117">
    <meta name="apple-mobile-web-app-title" content="News">
    <link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">
    <link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png">
    <link rel="manifest" href="manifest.webmanifest">
    <style>
        :root {
            --bg: #0f1117;
            --surface: #1a1d27;
            --surface2: #242836;
            --border: #2e3345;
            --text: #e4e6ef;
            --text-muted: #8b8fa3;
            --accent: #6c7aff;
        }
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.6;
        }
        .header {
            background: var(--surface);
            border-bottom: 1px solid var(--border);
            padding: 24px 40px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .header h1 {
            font-size: 22px;
            font-weight: 600;
            letter-spacing: -0.5px;
        }
        .header .date {
            color: var(--text-muted);
            font-size: 14px;
        }
        .header .right-section {
            display: flex;
            align-items: center;
            gap: 24px;
        }
        .header .stats {
            display: flex;
            gap: 20px;
            font-size: 13px;
            color: var(--text-muted);
        }
        .stats span { font-weight: 600; color: var(--accent); }
        .refresh-btn {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 8px 18px;
            background: var(--accent);
            color: #fff;
            border: none;
            border-radius: 8px;
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: opacity 0.2s, transform 0.2s;
        }
        .refresh-btn:hover { opacity: 0.85; }
        .refresh-btn:active { transform: scale(0.97); }
        .refresh-btn.loading { opacity: 0.6; pointer-events: none; }
        .refresh-btn .icon { font-size: 15px; transition: transform 0.6s; }
        .refresh-btn.loading .icon { animation: spin 1s linear infinite; }
        @keyframes spin { to { transform: rotate(360deg); } }
        .header-actions {
            display: flex;
            flex-direction: column;
            align-items: stretch;
            gap: 8px;
        }
        .translate-btn {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            padding: 6px 14px;
            background: var(--surface2);
            color: var(--text);
            border: 1px solid var(--border);
            border-radius: 8px;
            font-size: 12px;
            font-weight: 500;
            cursor: pointer;
            transition: border-color 0.2s;
        }
        .translate-btn:hover { border-color: var(--accent); }
        .translate-btn[aria-pressed="true"] { border-color: var(--accent); background: rgba(108, 122, 255, 0.12); }
        .translate-btn[hidden] { display: none; }

        /* Search */
        .search-bar {
            padding: 20px 40px;
            background: var(--surface);
            border-bottom: 1px solid var(--border);
        }
        .search-bar input {
            width: 100%;
            max-width: 600px;
            padding: 12px 18px;
            border-radius: 8px;
            border: 1px solid var(--border);
            background: var(--surface2);
            color: var(--text);
            font-size: 15px;
            outline: none;
            transition: border-color 0.2s;
        }
        .search-bar input:focus { border-color: var(--accent); }
        .search-bar input::placeholder { color: var(--text-muted); }
        .search-row {
            display: flex;
            align-items: center;
            gap: 16px;
        }
        .time-toggle {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 10px 18px;
            background: var(--surface2);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text-muted);
            font-size: 13px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.2s;
            white-space: nowrap;
            flex-shrink: 0;
        }
        .time-toggle:hover { border-color: var(--accent); }
        .time-toggle .toggle-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: var(--text-muted);
            transition: background 0.2s;
        }
        .time-toggle.active {
            border-color: var(--accent);
            color: var(--text);
        }
        .time-toggle.active .toggle-dot {
            background: #48bb78;
            box-shadow: 0 0 6px rgba(72, 187, 120, 0.4);
        }

        /* Tier filter pills */
        .tier-row {
            display: flex;
            gap: 8px;
            flex-wrap: wrap;
            margin-top: 14px;
        }
        .tier-pill {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            padding: 7px 14px;
            background: var(--surface2);
            border: 1px solid var(--border);
            border-radius: 999px;
            color: var(--text-muted);
            font-size: 12px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.15s;
            white-space: nowrap;
        }
        .tier-pill:hover { border-color: var(--accent); color: var(--text); }
        .tier-pill .tier-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: currentColor;
            opacity: 0.55;
        }
        .tier-pill .tier-count {
            font-size: 10px;
            font-weight: 400;
            opacity: 0.7;
        }
        .tier-pill.active {
            color: var(--text);
            border-color: var(--accent);
            background: rgba(108, 122, 255, 0.08);
        }
        .tier-pill.active .tier-dot { opacity: 1; }
        .tier-pill[data-tier="all"] { font-weight: 600; }
        .tier-pill[data-tier="all"] .tier-dot { display: none; }
        .tier-pill[data-tier="macro"]      { --tier-color: #6c7aff; color: var(--tier-color); }
        .tier-pill[data-tier="frontier"]   { --tier-color: #4ade80; color: var(--tier-color); }
        .tier-pill[data-tier="analysis"]   { --tier-color: #c084fc; color: var(--tier-color); }
        .tier-pill[data-tier="techpress"]  { --tier-color: #fb923c; color: var(--tier-color); }
        .tier-pill[data-tier="eu_ro"]      { --tier-color: #fbbf24; color: var(--tier-color); }
        .tier-pill[data-tier="aggregators"]{ --tier-color: #f87171; color: var(--tier-color); }
        .tier-pill:not(.active) { color: var(--text-muted); }

        /* AI Summary section */
        .ai-summary {
            margin: 24px 40px;
            padding: 28px 32px;
            background: linear-gradient(135deg, #1e2235 0%, #1a1d27 100%);
            border: 1px solid var(--border);
            border-radius: 12px;
        }
        .ai-summary h2 {
            font-size: 14px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 1px;
            margin-bottom: 16px;
            color: var(--accent);
        }
        .ai-summary .summary-text {
            font-size: 14px;
            line-height: 1.7;
            color: var(--text);
        }
        .ai-summary .lead {
            font-size: 16px;
            font-weight: 500;
            line-height: 1.6;
            color: var(--text);
            margin-bottom: 20px;
            padding-bottom: 16px;
            border-bottom: 1px solid var(--border);
        }
        .briefing-item {
            margin-bottom: 18px;
            display: flex;
            align-items: flex-start;
            gap: 14px;
        }
        .priority-badge {
            flex-shrink: 0;
            width: 28px;
            height: 28px;
            border-radius: 50%;
            background: var(--accent);
            color: #fff;
            font-size: 13px;
            font-weight: 700;
            display: flex;
            align-items: center;
            justify-content: center;
            margin-top: 2px;
        }
        .briefing-item[data-priority="1"] .priority-badge { background: #e53e3e; }
        .briefing-item[data-priority="2"] .priority-badge { background: #dd6b20; }
        .briefing-item[data-priority="3"] .priority-badge { background: var(--accent); }
        .briefing-content {
            flex: 1;
            padding-bottom: 16px;
            border-bottom: 1px solid var(--border);
        }
        .briefing-item:last-of-type .briefing-content { border-bottom: none; }
        .briefing-label {
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 1.2px;
            color: var(--accent);
            margin-bottom: 2px;
        }
        .briefing-item[data-priority="1"] .briefing-label { color: #e53e3e; }
        .briefing-item[data-priority="2"] .briefing-label { color: #dd6b20; }
        .briefing-headline {
            font-size: 15px;
            font-weight: 600;
            color: var(--text);
            margin-bottom: 4px;
        }
        .briefing-detail {
            font-size: 13px;
            line-height: 1.6;
            color: var(--text-muted);
        }
        .briefing-sources {
            margin: -6px 0 20px 42px;  /* align under briefing-content: badge 28px + gap 14px */
            display: flex;
            flex-wrap: wrap;
            gap: 6px 14px;
            font-size: 12px;
        }
        .briefing-sources a {
            color: var(--text-muted);
            text-decoration: none;
            border-bottom: 1px dashed transparent;
            transition: color 0.15s, border-color 0.15s;
        }
        .briefing-sources a::before {
            content: "↗ ";
            opacity: 0.55;
            margin-right: 2px;
        }
        .briefing-sources a:hover {
            color: var(--accent);
            border-bottom-color: var(--accent);
        }

        /* Main grid */
        .main { padding: 24px 40px; }
        .pub-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(380px, 1fr));
            gap: 24px;
        }
        .pub-card {
            background: var(--surface);
            border: 1px solid var(--border);
            border-radius: 12px;
            overflow: hidden;
        }
        .pub-header {
            padding: 14px 18px;
            font-weight: 600;
            font-size: 14px;
            letter-spacing: 0.5px;
            text-transform: uppercase;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .pub-header .count {
            font-size: 11px;
            font-weight: 400;
            opacity: 0.8;
            background: rgba(255,255,255,0.15);
            padding: 2px 8px;
            border-radius: 10px;
        }
        .article-list { padding: 8px 0; }
        .article {
            padding: 12px 18px;
            border-bottom: 1px solid var(--border);
            transition: background 0.15s;
            cursor: pointer;
        }
        .article:last-child { border-bottom: none; }
        @media (hover: hover) { .article:hover { background: var(--surface2); } }
        .article a {
            text-decoration: none;
            color: var(--text);
            font-size: 14px;
            font-weight: 500;
            display: block;
            line-height: 1.4;
        }
        .article a:hover { color: var(--accent); }
        .article .meta {
            display: flex;
            gap: 12px;
            margin-top: 4px;
            font-size: 11px;
            color: var(--text-muted);
        }
        .article .summary-preview {
            margin-top: 6px;
            font-size: 12px;
            color: var(--text-muted);
            line-height: 1.5;
            display: none;
        }
        .article.expanded .summary-preview { display: block; }
        .section-tag {
            font-size: 10px;
            padding: 1px 6px;
            border-radius: 4px;
            background: var(--surface2);
            color: var(--text-muted);
        }
        .translated-tag {
            font-size: 10px;
            padding: 1px 6px;
            border-radius: 4px;
            background: var(--surface2);
            color: var(--text-muted);
            opacity: 0.75;
            cursor: help;
        }

        /* Empty state */
        .empty-state {
            text-align: center;
            padding: 60px 40px;
            font-size: 15px;
            color: var(--text-muted);
        }
        .empty-state strong {
            color: var(--accent);
            cursor: pointer;
        }

        /* Footer */
        .footer {
            text-align: center;
            padding: 30px;
            font-size: 12px;
            color: var(--text-muted);
        }

        /* Responsive */
        html { -webkit-text-size-adjust: 100%; }
        .briefing-headline, .briefing-detail, .briefing-sources a, .article a { overflow-wrap: anywhere; }
        .briefing-content, .pub-grid > * { min-width: 0; }
        :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
        .search-bar input:focus-visible { outline: none; }  /* border-color already marks focus */
        @media (max-width: 768px) {
            .header, .main, .search-bar { padding-left: 16px; padding-right: 16px; }
            .header {
                flex-direction: column;
                align-items: stretch;
                gap: 12px;
                padding-top: 16px;
                padding-bottom: 16px;
            }
            .header h1 { font-size: 20px; }
            .header .date { font-size: 13px; }
            .header .right-section { justify-content: space-between; gap: 12px; }
            .header .stats { gap: 14px; }
            .refresh-btn { min-height: 44px; }
            .translate-btn { min-height: 40px; }
            .search-bar { padding-top: 12px; padding-bottom: 12px; }
            .search-row { gap: 8px; }
            .search-bar input { font-size: 16px; padding: 10px 14px; min-width: 0; flex: 1 1 auto; }  /* 16px stops iOS zoom-on-focus */
            .time-toggle { padding: 10px 12px; min-height: 44px; }
            .tier-row {
                flex-wrap: nowrap;
                overflow-x: auto;
                -webkit-overflow-scrolling: touch;
                scrollbar-width: none;
                margin: 8px -16px 0;
                padding: 4px 16px 6px;               /* room for focus rings */
                /* fade the right edge so it's visible that more pills scroll in */
                -webkit-mask-image: linear-gradient(to right, #000 85%, transparent);
                mask-image: linear-gradient(to right, #000 85%, transparent);
                scroll-padding-inline: 16px;
            }
            .tier-row::-webkit-scrollbar { display: none; }
            .tier-row.at-end { -webkit-mask-image: none; mask-image: none; }
            .tier-pill { padding: 9px 14px; min-height: 40px; flex-shrink: 0; }
            .ai-summary { margin: 16px; padding: 20px 16px; }
            .ai-summary .lead { font-size: 15px; }
            .briefing-item { gap: 10px; }
            .priority-badge { width: 24px; height: 24px; font-size: 12px; }
            .briefing-sources { gap: 4px 14px; font-size: 13px; margin-left: 34px; }
            .briefing-sources a { padding: 4px 0; }
            .main { padding-top: 8px; padding-bottom: 16px; }
            .pub-grid { grid-template-columns: minmax(0, 1fr); gap: 16px; }
            .article { padding: 12px 14px; }
            .article .meta { flex-wrap: wrap; gap: 4px 10px; }
            .empty-state { padding: 40px 16px; }
        }
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>Daily News Dashboard</h1>
            <div class="date">{{ date }} | Last updated: {{ updated_at }}</div>
        </div>
        <div class="right-section">
            <div class="stats">
                <div><span>{{ total_articles }}</span> articles</div>
                <div><span>{{ pub_count }}</span> publications</div>
            </div>
            <div class="header-actions">
                <button class="refresh-btn" id="refreshBtn" onclick="refreshDashboard()">
                    <span class="icon">&#x21bb;</span> Refresh
                </button>
                <button type="button" class="translate-btn" id="translateBtn" aria-pressed="false" hidden>
                    <span aria-hidden="true">🌐</span> <span class="translate-label">Translate</span>
                </button>
            </div>
        </div>
    </div>

    <div class="search-bar">
        <div class="search-row">
            <input type="text" id="search" placeholder="Search articles by title, summary, or publication..." autocomplete="off">
            <button class="time-toggle active" id="timeToggle" onclick="toggleTimeFilter()">
                <span class="toggle-dot"></span>
                <span class="toggle-label">Last {{ lookback_hours }}h</span>
            </button>
        </div>
        <div class="tier-row" id="tierRow">
            {{ tier_pills }}
        </div>
    </div>

    {{ ai_summary_section }}

    <div class="main">
        <div class="pub-grid" id="pubGrid">
            {{ publication_cards }}
        </div>
        <div id="emptyState" class="empty-state" style="display:none;">
            No articles match the current filter. Click <strong onclick="toggleTimeFilter()">All articles</strong> to see older stories.
        </div>
    </div>

    <div class="footer">
        Generated {{ updated_at }} | Personal News Dashboard
    </div>

    <script>
    // State
    let timeFilterActive = true;

    const LOOKBACK_DEFAULT = {{ lookback_hours }};
    const LOOKBACK_OVERRIDES = {{ lookback_overrides_json }};

    // Tier filter state — start with all tiers active
    const ALL_TIERS = {{ all_tiers_json }};
    let activeTiers = new Set(ALL_TIERS);

    function getCutoffFor(pub) {
        const hours = LOOKBACK_OVERRIDES[pub] || LOOKBACK_DEFAULT;
        return Date.now() - (hours * 60 * 60 * 1000);
    }

    // Master filter: applies both search and time filter together
    function applyFilters() {
        const query = document.getElementById('search').value.toLowerCase().trim();
        let visibleCount = 0;

        document.querySelectorAll('.article').forEach(el => {
            let show = true;

            if (timeFilterActive) {
                const published = el.dataset.published || '';
                if (published) {
                    const pubTime = new Date(published).getTime();
                    const cutoff = getCutoffFor(el.dataset.pub || '');
                    if (!isNaN(pubTime) && pubTime < cutoff) show = false;
                }
            }

            if (show && query) {
                // Match either language, whichever is currently shown
                const title = [el.dataset.title, el.dataset.titleEn, el.dataset.titleOrig].join(' ').toLowerCase();
                const summary = [el.dataset.summary, el.dataset.summaryEn, el.dataset.summaryOrig].join(' ').toLowerCase();
                const pub = (el.dataset.pub || '').toLowerCase();
                if (!title.includes(query) && !summary.includes(query) && !pub.includes(query)) {
                    show = false;
                }
            }

            el.style.display = show ? '' : 'none';
            if (show) visibleCount++;
        });

        // Hide publication cards if their tier is filtered out OR they have zero visible articles
        document.querySelectorAll('.pub-card').forEach(card => {
            const tier = card.dataset.tier || 'other';
            const visible = card.querySelectorAll('.article:not([style*="display: none"])');
            const tierVisible = activeTiers.has(tier);
            card.style.display = (tierVisible && visible.length > 0) ? '' : 'none';
            const countEl = card.querySelector('.count');
            if (countEl) countEl.textContent = visible.length + ' articles';
        });

        // Recompute visibleCount AFTER tier filter so header stat is accurate
        let actualVisible = 0;
        document.querySelectorAll('.pub-card').forEach(card => {
            if (card.style.display === 'none') return;
            actualVisible += card.querySelectorAll('.article:not([style*="display: none"])').length;
        });
        visibleCount = actualVisible;

        // Update total count in header
        const statsSpans = document.querySelectorAll('.stats span');
        if (statsSpans.length > 0) statsSpans[0].textContent = visibleCount;

        // Empty state (#26)
        const emptyEl = document.getElementById('emptyState');
        if (emptyEl) emptyEl.style.display = visibleCount === 0 ? 'block' : 'none';
    }

    function toggleTimeFilter() {
        const btn = document.getElementById('timeToggle');
        timeFilterActive = !timeFilterActive;
        btn.classList.toggle('active', timeFilterActive);
        btn.querySelector('.toggle-label').textContent = timeFilterActive ? 'Last {{ lookback_hours }}h' : 'All articles';
        applyFilters();
    }

    function toggleTier(tier) {
        if (tier === 'all') {
            // Reset to all tiers active
            activeTiers = new Set(ALL_TIERS);
        } else {
            if (activeTiers.has(tier)) {
                activeTiers.delete(tier);
            } else {
                activeTiers.add(tier);
            }
            // If user toggled everything off, reset to all (avoid empty dashboard)
            if (activeTiers.size === 0) activeTiers = new Set(ALL_TIERS);
        }
        // Update pill visual state
        const allActive = activeTiers.size === ALL_TIERS.length;
        document.querySelectorAll('.tier-pill').forEach(pill => {
            const t = pill.dataset.tier;
            const on = t === 'all' ? allActive : activeTiers.has(t);
            pill.classList.toggle('active', on);
            pill.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        applyFilters();
    }

    // Translate toggle: originals by default; English versions are already in
    // the page (translated at build time), so switching is instant.
    (function () {
        const btn = document.getElementById('translateBtn');
        const items = document.querySelectorAll('.article.has-translation');
        if (!btn || !items.length) return;
        btn.hidden = false;
        const KEY = 'news-dashboard-translate';
        function apply(english) {
            items.forEach(el => {
                const d = el.dataset;
                const title = english ? d.titleEn : d.titleOrig;
                const summary = english ? d.summaryEn : d.summaryOrig;
                const link = el.querySelector('a');
                if (link) link.textContent = title;
                const prev = el.querySelector('.summary-preview');
                if (prev) prev.textContent = summary;
                el.dataset.title = title;
                el.dataset.summary = summary;
                const tag = el.querySelector('.translated-tag');
                if (tag) {
                    tag.textContent = english
                        ? (d.lang ? '🌐 from ' + d.lang : '🌐 translated')
                        : '🌐 ' + (d.lang || 'original');
                    tag.title = english ? d.titleOrig : d.titleEn;
                }
            });
            btn.setAttribute('aria-pressed', english ? 'true' : 'false');
            btn.querySelector('.translate-label').textContent = english ? 'Original' : 'Translate';
            btn.title = english ? 'Show titles in their original language' : 'Translate foreign-language titles to English';
        }
        let english = false;
        try { english = localStorage.getItem(KEY) === 'en'; } catch (e) {}
        apply(english);
        btn.addEventListener('click', () => {
            english = !english;
            apply(english);
            try { localStorage.setItem(KEY, english ? 'en' : 'orig'); } catch (e) {}
            applyFilters();
        });
    })();

    // Drop the right-edge fade once the pill row is scrolled to its end
    (function () {
        const row = document.getElementById('tierRow');
        if (!row) return;
        const update = () => row.classList.toggle('at-end',
            row.scrollLeft + row.clientWidth >= row.scrollWidth - 4);
        row.addEventListener('scroll', update, { passive: true });
        window.addEventListener('resize', update);
        update();
    })();

    document.querySelectorAll('.tier-pill').forEach(pill => {
        pill.addEventListener('click', () => toggleTier(pill.dataset.tier));
    });

    document.getElementById('search').addEventListener('input', applyFilters);
    applyFilters();

    // Keyboard shortcut: "/" focuses search, Escape clears it
    document.addEventListener('keydown', function(e) {
        if (e.key === '/' && !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
            e.preventDefault();
            document.getElementById('search').focus();
        } else if (e.key === 'Escape' && document.activeElement.id === 'search') {
            document.getElementById('search').value = '';
            applyFilters();
            document.activeElement.blur();
        }
    });

    // Toggle article summary on click
    document.querySelectorAll('.article').forEach(el => {
        el.addEventListener('click', function(e) {
            if (e.target.tagName === 'A') return;
            this.classList.toggle('expanded');
        });
    });

    // Refresh button -- local: POST to /refresh; Pages: call Cloudflare Worker proxy
    const WORKER_URL = 'https://news-dashboard-refresh.marius-b8b.workers.dev';

    function refreshDashboard() {
        const isLocal = ['localhost', '127.0.0.1', ''].includes(window.location.hostname);
        if (!isLocal) {
            const btn = document.getElementById('refreshBtn');
            btn.classList.add('loading');
            btn.innerHTML = '<span class="icon">&#x21bb;</span> Starting...';
            fetch(WORKER_URL, { method: 'POST' })
                .then(r => r.json())
                .then(data => {
                    if (data.status !== 'started') {
                        throw new Error(data.error || 'Unknown error');
                    }
                    // Workflow takes ~40s to fetch + build + deploy, plus a few
                    // seconds for the GitHub Pages CDN to invalidate. Count down,
                    // then hard-reload bypassing the browser cache.
                    let secondsLeft = 75;
                    btn.innerHTML = '<span class="icon">&#x21bb;</span> Building... ' + secondsLeft + 's';
                    const tick = setInterval(() => {
                        secondsLeft -= 1;
                        if (secondsLeft <= 0) {
                            clearInterval(tick);
                            btn.innerHTML = '<span class="icon">&#x21bb;</span> Reloading...';
                            // Cache-bust the URL so we don't hit the local browser cache
                            const sep = window.location.search ? '&' : '?';
                            window.location.href = window.location.pathname + window.location.search + sep + '_=' + Date.now();
                        } else {
                            btn.innerHTML = '<span class="icon">&#x21bb;</span> Building... ' + secondsLeft + 's';
                        }
                    }, 1000);
                })
                .catch(err => {
                    btn.classList.remove('loading');
                    btn.innerHTML = '<span class="icon">&#x21bb;</span> Refresh';
                    alert('Could not trigger refresh: ' + err.message);
                });
            return;
        }
        const btn = document.getElementById('refreshBtn');
        btn.classList.add('loading');
        btn.innerHTML = '<span class="icon">&#x21bb;</span> Refreshing...';

        // Record the generation time before we start
        let startGenTime = 0;
        fetch('/status').then(r => r.json()).then(d => { startGenTime = d.last_generated || 0; });

        fetch('/refresh', { method: 'POST' })
            .then(r => r.json())
            .then(() => {
                // Poll /status until last_generated changes (real completion detection)
                let attempts = 0;
                const poll = setInterval(() => {
                    attempts++;
                    if (attempts > 60) { // 3 min max
                        clearInterval(poll);
                        btn.classList.remove('loading');
                        btn.innerHTML = '<span class="icon">&#x21bb;</span> Refresh';
                        alert('Refresh is taking longer than expected. Check the terminal.');
                        return;
                    }
                    fetch('/status')
                        .then(r => r.json())
                        .then(data => {
                            if (data.last_generated > startGenTime) {
                                clearInterval(poll);
                                location.reload();
                            }
                        })
                        .catch(() => {});
                }, 3000);
            })
            .catch(() => {
                btn.classList.remove('loading');
                btn.innerHTML = '<span class="icon">&#x21bb;</span> Refresh';
                alert('Could not connect. Make sure you are running server.py (python server.py)');
            });
    }
    </script>
</body>
</html>"""


def get_articles():
    """Fetch recent articles from the database."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute("""
            SELECT * FROM articles
            ORDER BY published DESC
        """)
        return [dict(row) for row in cursor.fetchall()]


def format_time(iso_str):
    """Format an ISO timestamp to a readable time string."""
    try:
        dt = datetime.fromisoformat(iso_str)
        now = datetime.now(timezone.utc)
        diff = now - dt
        # Some feeds (e.g. TheElec) emit local timestamps without a timezone,
        # which parse as several hours in the future. Show those as "just now"
        # instead of a nonsensical negative "-435m ago".
        if diff.total_seconds() < 0:
            return "just now"
        hours = diff.total_seconds() / 3600
        if hours < 1:
            return f"{int(diff.total_seconds() / 60)}m ago"
        elif hours < 24:
            return f"{int(hours)}h ago"
        else:
            return dt.astimezone(DISPLAY_TZ).strftime("%b %d, %H:%M")
    except Exception:
        return ""


def build_publication_card(pub_name, articles):
    """Build HTML for a single publication card."""
    colors = PUB_COLORS.get(pub_name, {"bg": "#555", "text": "#fff"})
    tier = PUB_TIERS.get(pub_name, "other")

    articles_html = ""
    for a in articles[:MAX_ARTICLES_PER_PUB]:
        time_str = format_time(a['published'])
        section = esc(a.get('section', ''))
        section_tag = f'<span class="section-tag">{section}</span>' if section else ''
        # Machine-translated articles carry both versions; the page shows the
        # original by default and the Translate toggle swaps in English (JS).
        translated_tag = ''
        lang_attrs = ''
        article_class = 'article'
        title_raw = a.get('title', '') or ''
        summary_raw = (a.get('summary', '') or '')[:200]
        if a.get('title_original'):
            title_en, summary_en = title_raw, summary_raw
            title_raw = a['title_original']
            summary_raw = (a.get('summary_original') or '')[:200]
            lang = esc(PUB_LANGUAGES.get(pub_name, ''))
            article_class = 'article has-translation'
            lang_attrs = (
                f' data-title-orig="{esc(title_raw)}" data-title-en="{esc(title_en)}"'
                f' data-summary-orig="{esc(summary_raw)}" data-summary-en="{esc(summary_en)}"'
                f' data-lang="{lang}"'
            )
            translated_tag = (
                f'<span class="translated-tag" title="{esc(title_en)}">🌐 {lang or "original"}</span>'
            )
        summary_text = esc(summary_raw)
        title = esc(title_raw)
        link = esc(safe_url(a.get('link', '')))
        author = esc(a.get('author', ''))
        published = esc(a.get('published', ''))

        articles_html += f"""
        <div class="{article_class}" data-title="{title}" data-summary="{summary_text}" data-pub="{esc(pub_name)}" data-published="{published}"{lang_attrs}>
            <a href="{link}" target="_blank" rel="noopener">{title}</a>
            <div class="meta">
                {section_tag}
                {translated_tag}
                <span>{time_str}</span>
                {'<span>' + author + '</span>' if author else ''}
            </div>
            <div class="summary-preview">{summary_text}</div>
        </div>"""

    return f"""
    <div class="pub-card" data-tier="{esc(tier)}">
        <div class="pub-header" style="background:{colors['bg']};color:{colors['text']}">
            {pub_name}
            <span class="count">{len(articles)} articles</span>
        </div>
        <div class="article-list">
            {articles_html}
        </div>
    </div>"""


def build_tier_pills(pubs):
    """Render the tier filter pills. Counts reflect publications with articles in this run."""
    tier_counts = {t: 0 for t in TIER_ORDER}
    for pub_name in pubs.keys():
        tier = PUB_TIERS.get(pub_name, "other")
        if tier in tier_counts:
            tier_counts[tier] += 1

    total = sum(tier_counts.values())
    pills_html = (
        f'<button type="button" class="tier-pill active" aria-pressed="true" data-tier="all">'
        f'All <span class="tier-count">{total}</span>'
        f'</button>'
    )
    for tier in TIER_ORDER:
        count = tier_counts[tier]
        if count == 0:
            continue
        label = TIER_LABELS.get(tier, tier)
        pills_html += (
            f'<button type="button" class="tier-pill active" aria-pressed="true" data-tier="{esc(tier)}">'
            f'<span class="tier-dot"></span>{esc(label)}'
            f'<span class="tier-count">{count}</span>'
            f'</button>'
        )
    return pills_html


def dedupe_articles(articles):
    """Drop repeat copies of the same story within a publication.

    Publishers list one article in several section feeds with different
    tracking parameters or section paths (WSJ ?mod=..., profit.ro /stiri/...),
    which gives each copy its own ID. Same publication + same title = same
    story; keep the first (newest, since input is newest-first).
    """
    seen = set()
    unique = []
    for a in articles:
        key = (a.get('publication'), " ".join((a.get('title') or '').split()).casefold())
        if key in seen:
            continue
        seen.add(key)
        unique.append(a)
    return unique


def build_dashboard(ai_summary=None):
    """Generate the full HTML dashboard."""
    articles = dedupe_articles(get_articles())

    # Group by publication
    pubs = {}
    for a in articles:
        pub = a['publication']
        if pub not in pubs:
            pubs[pub] = []
        pubs[pub].append(a)

    # Build publication cards (ordered by PUB_COLORS keys for consistency)
    pub_order = list(PUB_COLORS.keys())
    cards_html = ""
    for pub in pub_order:
        if pub in pubs:
            cards_html += build_publication_card(pub, pubs[pub])

    # AI summary section
    ai_html = ""
    if ai_summary:
        ai_html = f"""
    <div class="ai-summary">
        <h2>AI Daily Briefing</h2>
        <div class="summary-text">{sanitize_ai_html(ai_summary)}</div>
    </div>"""

    now = datetime.now(DISPLAY_TZ)
    html_output = TEMPLATE
    html_output = html_output.replace("{{ date }}", now.strftime("%A, %B %d, %Y"))
    html_output = html_output.replace("{{ updated_at }}", now.strftime("%H:%M Bucharest"))
    html_output = html_output.replace("{{ total_articles }}", str(len(articles)))
    html_output = html_output.replace("{{ pub_count }}", str(len(pubs)))
    html_output = html_output.replace("{{ publication_cards }}", cards_html)
    html_output = html_output.replace("{{ ai_summary_section }}", ai_html)
    html_output = html_output.replace("{{ lookback_hours }}", str(LOOKBACK_HOURS))
    html_output = html_output.replace("{{ lookback_overrides_json }}", json.dumps(LOOKBACK_OVERRIDES))
    html_output = html_output.replace("{{ tier_pills }}", build_tier_pills(pubs))
    html_output = html_output.replace("{{ all_tiers_json }}", json.dumps(TIER_ORDER + ["other"]))

    os.makedirs(os.path.dirname(OUTPUT_HTML), exist_ok=True)
    with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
        f.write(html_output)

    print(f"Dashboard saved to {OUTPUT_HTML}")
    print(f"  {len(articles)} articles from {len(pubs)} publications")
    return OUTPUT_HTML


if __name__ == "__main__":
    build_dashboard()

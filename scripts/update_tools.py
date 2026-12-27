#!/usr/bin/env python3
"""Aktualisiert das KI-Tool-Verzeichnis aus den gespeicherten Kanalbeitraegen.

Liest nur lokale Dateien (data/posts.json, data/tools.json). Keine Tokens,
keine Extra-KI, CHF 0. Bestehende Eintraege werden nie geloescht oder
ueberschrieben. Neue Eintraege entstehen nur aus dem geprueften Katalog
data/tool_catalog.json, und nur wenn ein echter Beitrag das Tool nennt.
partner_url bleibt immer leer (keine Monetarisierung vor Abschluss des
IV-Verfahrens).
"""

from __future__ import annotations

import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
POSTS = ROOT / "data" / "posts.json"
TOOLS = ROOT / "data" / "tools.json"
CATALOG = ROOT / "data" / "tool_catalog.json"
INDEX = ROOT / "index.html"
TOOLS_PAGE = ROOT / "tools" / "index.html"
SITEMAP = ROOT / "sitemap.xml"
TZ = ZoneInfo("Europe/Berlin")
SITE_URL = "https://vidaalegria369-oss.github.io/ai-superintelligence-archive"
TOOLS_URL = SITE_URL + "/tools/"

REQUIRED = [
    "id", "name", "category", "pricing", "summary_de", "summary_en",
    "url", "partner_url", "post_url", "added_date",
]
CATEGORIES = [
    "Chat & Assistenz",
    "Coding & Agenten",
    "Bild & Video",
    "Wissenschaft & Medizin",
    "Robotik & Hardware",
    "Produktivitaet & Suche",
    "Produktivität & Suche",
]
PRICING = ["Gratis", "Freemium", "Bezahlt", "Open Source", "Offen"]
POST_RE = re.compile(r"^https://t\.me/(KI_Superintelligenz|AI_Superintelligence)/\d+$")

NAV_MARK = "<!-- tool-verzeichnis -->"
NAV_HTML = (
    NAV_MARK + '\n  <p class="quiet"><a href="tools/">'
    "KI-Tool-Verzeichnis · AI Tool Directory</a></p>"
)


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def compile_alias(alias: str) -> re.Pattern:
    return re.compile(r"(?<![\w])" + re.escape(alias) + r"(?![\w])", re.IGNORECASE)


def find_mention(posts: list[dict], aliases: list[str]) -> dict | None:
    pats = [compile_alias(a) for a in aliases if a]
    hits = []
    for post in posts:
        text = post.get("text") or ""
        if any(p.search(text) for p in pats):
            hits.append(post)
    if not hits:
        return None
    hits.sort(key=lambda p: (p.get("date") or "", int(p.get("id") or 0)))
    return hits[0]


def validate(tools: list[dict], post_urls: set[str]) -> list[str]:
    errors = []
    seen = set()
    for i, tool in enumerate(tools):
        label = tool.get("id") or f"#{i}"
        for key in REQUIRED:
            if key not in tool:
                errors.append(f"{label}: Feld {key} fehlt")
        if tool.get("id") in seen:
            errors.append(f"{label}: doppelte id")
        seen.add(tool.get("id"))
        if tool.get("partner_url", "") != "":
            errors.append(f"{label}: partner_url muss leer bleiben")
        if tool.get("pricing") not in PRICING:
            errors.append(f"{label}: unbekanntes Preismodell {tool.get('pricing')!r}")
        if tool.get("category") not in CATEGORIES:
            errors.append(f"{label}: unbekannte Kategorie {tool.get('category')!r}")
        if not str(tool.get("url", "")).startswith("https://"):
            errors.append(f"{label}: url muss mit https:// beginnen")
        post_url = tool.get("post_url", "")
        if not POST_RE.match(post_url or ""):
            errors.append(f"{label}: post_url ist kein Kanal-Link")
        elif post_url not in post_urls:
            errors.append(f"{label}: post_url {post_url} fehlt in posts.json")
        blob = json.dumps(tool, ensure_ascii=False)
        if "\u00df" in blob:
            errors.append(f"{label}: enthaelt ein Eszett")
    return errors


def ensure_index_link() -> bool:
    if not INDEX.exists():
        return False
    text = INDEX.read_text(encoding="utf-8")
    if NAV_MARK in text or 'href="tools/"' in text:
        return False
    needle = '  </div>\n</header>'
    if needle not in text:
        print("Hinweis: Navigationsstelle in index.html nicht gefunden, Link nicht eingefuegt.")
        return False
    text = text.replace(needle, "  </div>\n  " + NAV_HTML + "\n</header>", 1)
    INDEX.write_text(text, encoding="utf-8")
    return True


def ensure_sitemap() -> bool:
    if not SITEMAP.exists():
        return False
    text = SITEMAP.read_text(encoding="utf-8")
    if TOOLS_URL in text:
        return False
    entry = f"  <url><loc>{TOOLS_URL}</loc></url>\n"
    home = f"  <url><loc>{SITE_URL}/</loc></url>\n"
    if home in text:
        text = text.replace(home, home + entry, 1)
    elif "</urlset>" in text:
        text = text.replace("</urlset>", entry + "</urlset>", 1)
    else:
        return False
    SITEMAP.write_text(text, encoding="utf-8")
    return True


CAT_EN = {
    "Chat & Assistenz": "Chat & assistants",
    "Coding & Agenten": "Coding & agents",
    "Bild & Video": "Image & video",
    "Wissenschaft & Medizin": "Science & medicine",
    "Robotik & Hardware": "Robotics & hardware",
    "Produktivität & Suche": "Productivity & search",
    "Produktivitaet & Suche": "Productivity & search",
}
PRICE_EN = {
    "Gratis": "Free",
    "Freemium": "Freemium",
    "Bezahlt": "Paid",
    "Open Source": "Open source",
    "Offen": "Open / unclear",
}


def render_page(tools: list[dict]) -> str:
    payload = json.dumps(tools, ensure_ascii=False).replace("<", "\\u003c")
    cards = []
    for tool in tools:
        search = " ".join(
            str(tool.get(k, ""))
            for k in ("name", "category", "pricing", "summary_de", "summary_en")
        ).lower()
        cards.append(
            f'''<article class="card tool" data-category="{esc(tool["category"])}" data-pricing="{esc(tool["pricing"])}" data-search="{esc(search)}">
  <p class="meta"><span data-cat-de>{esc(tool["category"])}</span><span data-cat-en hidden>{esc(CAT_EN.get(tool["category"], tool["category"]))}</span> · <span data-price-de>{esc(tool["pricing"])}</span><span data-price-en hidden>{esc(PRICE_EN.get(tool["pricing"], tool["pricing"]))}</span></p>
  <h2>{esc(tool["name"])}</h2>
  <p data-sum-de>{esc(tool["summary_de"])}</p>
  <p data-sum-en hidden>{esc(tool["summary_en"])}</p>
  <p class="quiet"><a href="{esc(tool["url"])}" rel="noopener noreferrer" data-de>Zum Tool</a><a href="{esc(tool["url"])}" rel="noopener noreferrer" data-en hidden>Open the tool</a> · <a href="{esc(tool["post_url"])}" data-de>Meldung im Kanal</a><a href="{esc(tool["post_url"])}" data-en hidden>Channel post</a></p>
</article>'''
        )
    categories = []
    for tool in tools:
        if tool["category"] not in categories:
            categories.append(tool["category"])
    prices = []
    for tool in tools:
        if tool["pricing"] not in prices:
            prices.append(tool["pricing"])

    def chips(values, attr, labels_en):
        out = [f'<button type="button" {attr}="all" aria-pressed="true"><span data-de>Alle</span><span data-en hidden>All</span></button>']
        for value in values:
            out.append(
                f'<button type="button" {attr}="{esc(value)}" aria-pressed="false">'
                f'<span data-de>{esc(value)}</span><span data-en hidden>{esc(labels_en.get(value, value))}</span></button>'
            )
        return "\n    ".join(out)

    body_cards = "\n".join(cards)
    return f'''<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>KI-Tool-Verzeichnis · AI Tool Directory</title>
  <meta name="description" content="Durchsuchbares Verzeichnis der KI-Tools, Plattformen und Modelle aus den echten Beitraegen von @KI_Superintelligenz und @AI_Superintelligence.">
  <link rel="canonical" href="{TOOLS_URL}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="KI-Tool-Verzeichnis · AI Tool Directory">
  <meta property="og:description" content="Durchsuchbares Verzeichnis der KI-Tools aus den echten Kanalbeitraegen.">
  <meta property="og:url" content="{TOOLS_URL}">
  <meta name="robots" content="index,follow">
  <style>
:root {{ color-scheme: light; --ink:#1c1c1c; --muted:#5c5c5c; --line:#e6e2da; --paper:#f7f5f1; --card:#fff; --accent:#1f4d3a; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; font-family: Georgia, "Iowan Old Style", "Times New Roman", serif; background:var(--paper); color:var(--ink); line-height:1.55; }}
a {{ color: var(--accent); }}
header, main, footer {{ width:min(760px, calc(100% - 32px)); margin:0 auto; }}
header {{ padding: 28px 0 8px; }}
h1 {{ font-size: 1.8rem; line-height:1.2; margin: 0 0 8px; font-weight: 600; }}
.lead {{ color: var(--muted); margin: 0 0 18px; }}
.toolbar {{ display:flex; flex-wrap:wrap; gap:8px; margin: 0 0 12px; }}
.toolbar input {{ flex: 1 1 220px; min-width: 0; padding: 10px 12px; border:1px solid var(--line); border-radius: 8px; font: inherit; background:#fff; }}
.toolbar button, .chips button {{ border:1px solid var(--line); background:#fff; border-radius: 999px; padding: 8px 12px; font: inherit; cursor:pointer; }}
.toolbar button[aria-pressed="true"], .chips button[aria-pressed="true"] {{ background: var(--accent); color:#fff; border-color: var(--accent); }}
.chips {{ display:flex; flex-wrap:wrap; gap:8px; margin: 0 0 12px; }}
.label {{ font-family: system-ui, sans-serif; font-size: 0.86rem; color: var(--muted); margin: 0 0 6px; }}
.count {{ font-family: system-ui, sans-serif; color: var(--muted); margin: 0 0 14px; }}
.card {{ background: var(--card); border:1px solid var(--line); border-radius: 12px; padding: 16px 16px 14px; margin: 0 0 12px; }}
.meta {{ color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.86rem; margin: 0 0 6px; }}
.card h2 {{ font-size: 1.15rem; margin: 0 0 8px; line-height: 1.3; }}
.card p {{ margin: 0 0 10px; }}
.quiet {{ font-family: system-ui, sans-serif; font-size: 0.95rem; }}
footer {{ padding: 18px 0 36px; color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.92rem; }}
  </style>
</head>
<body>
<header>
  <p class="meta"><a href="../index.html" data-de>Zurück zum Archiv</a><a href="../index.html" data-en hidden>Back to the archive</a></p>
  <h1 data-de>KI-Tool-Verzeichnis</h1>
  <h1 data-en hidden>AI Tool Directory</h1>
  <p class="lead" data-de>KI-Tools, Plattformen und Modelle aus den echten Beiträgen von @KI_Superintelligenz und @AI_Superintelligence. Suche, filtere und öffne die passende Meldung.</p>
  <p class="lead" data-en hidden>AI tools, platforms and models from the real posts of @KI_Superintelligenz and @AI_Superintelligence. Search, filter and open the matching post.</p>
  <div class="toolbar">
    <input id="q" type="search" placeholder="Tool suchen" aria-label="Tool suchen" data-placeholder-de="Tool suchen" data-placeholder-en="Search tools">
    <button type="button" data-lang="de" aria-pressed="true">Deutsch</button>
    <button type="button" data-lang="en" aria-pressed="false">English</button>
  </div>
  <p class="label" data-de>Kategorie</p>
  <p class="label" data-en hidden>Category</p>
  <div class="chips" id="cats">
    {chips(categories, "data-cat", CAT_EN)}
  </div>
  <p class="label" data-de>Preismodell</p>
  <p class="label" data-en hidden>Pricing</p>
  <div class="chips" id="prices">
    {chips(prices, "data-price", PRICE_EN)}
  </div>
  <p class="count" id="count"></p>
</header>
<main id="list">
{body_cards}
<p id="empty" hidden data-de>Keine Treffer.</p>
<p id="empty-en" hidden data-en>No matches.</p>
</main>
<footer>
  <p><a href="https://t.me/KI_Superintelligenz">@KI_Superintelligenz</a> · <a href="https://t.me/KI_Superintelligenz_Hub">Hub Deutsch</a></p>
  <p><a href="https://t.me/AI_Superintelligence">@AI_Superintelligence</a> · <a href="https://t.me/AI_Superintelligence_Hub">Hub English</a></p>
  <p><a href="../index.html">Archiv · Archive</a></p>
  <!-- ki-glossar -->
  <p><a href="../glossar/">KI-Glossar · AI Glossary</a></p>
</footer>
<script type="application/json" id="tools-data">{payload}</script>
<script>
(function () {{
  var q = document.getElementById('q');
  var cards = Array.prototype.slice.call(document.querySelectorAll('.tool'));
  var count = document.getElementById('count');
  var empty = document.getElementById('empty');
  var emptyEn = document.getElementById('empty-en');
  var cat = 'all';
  var price = 'all';
  var lang = 'de';
  function setLang(next) {{
    lang = next;
    document.documentElement.lang = next;
    document.querySelectorAll('[data-de]').forEach(function (el) {{ el.hidden = next !== 'de'; }});
    document.querySelectorAll('[data-en]').forEach(function (el) {{ el.hidden = next !== 'en'; }});
    document.querySelectorAll('[data-cat-de], [data-price-de], [data-sum-de]').forEach(function (el) {{ el.hidden = next !== 'de'; }});
    document.querySelectorAll('[data-cat-en], [data-price-en], [data-sum-en]').forEach(function (el) {{ el.hidden = next !== 'en'; }});
    document.querySelectorAll('[data-lang]').forEach(function (btn) {{
      btn.setAttribute('aria-pressed', btn.getAttribute('data-lang') === next ? 'true' : 'false');
    }});
    q.placeholder = next === 'de' ? q.getAttribute('data-placeholder-de') : q.getAttribute('data-placeholder-en');
    q.setAttribute('aria-label', q.placeholder);
    apply();
  }}
  function apply() {{
    var needle = (q.value || '').trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (card) {{
      var okCat = cat === 'all' || card.getAttribute('data-category') === cat;
      var okPrice = price === 'all' || card.getAttribute('data-pricing') === price;
      var hay = card.getAttribute('data-search') || '';
      var okText = !needle || hay.indexOf(needle) !== -1;
      var show = okCat && okPrice && okText;
      card.hidden = !show;
      if (show) shown += 1;
    }});
    count.textContent = lang === 'de'
      ? shown + ' von ' + cards.length + ' Tools'
      : shown + ' of ' + cards.length + ' tools';
    empty.hidden = !(shown === 0 && lang === 'de');
    emptyEn.hidden = !(shown === 0 && lang === 'en');
  }}
  function bind(selector, attr, setter) {{
    var buttons = Array.prototype.slice.call(document.querySelectorAll(selector));
    buttons.forEach(function (btn) {{
      btn.addEventListener('click', function () {{
        setter(btn.getAttribute(attr));
        buttons.forEach(function (b) {{ b.setAttribute('aria-pressed', b === btn ? 'true' : 'false'); }});
        apply();
      }});
    }});
  }}
  q.addEventListener('input', apply);
  bind('#cats [data-cat]', 'data-cat', function (v) {{ cat = v; }});
  bind('#prices [data-price]', 'data-price', function (v) {{ price = v; }});
  document.querySelectorAll('[data-lang]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{ setLang(btn.getAttribute('data-lang')); }});
  }});
  setLang('de');
}})();
</script>
</body>
</html>
'''


def main() -> int:
    posts_raw = load_json(POSTS)
    posts = posts_raw.get("posts", posts_raw) if isinstance(posts_raw, dict) else posts_raw
    post_urls = {p.get("url") for p in posts}

    if TOOLS.exists():
        tools_raw = load_json(TOOLS)
    else:
        tools_raw = {"generated_at": datetime.now(TZ).date().isoformat(), "tools": []}
    tools = tools_raw["tools"] if isinstance(tools_raw, dict) else tools_raw
    known = {t.get("id") for t in tools}

    added = []
    if CATALOG.exists():
        catalog = load_json(CATALOG)
        entries = catalog.get("tools", catalog) if isinstance(catalog, dict) else catalog
        for entry in entries:
            if entry.get("id") in known:
                continue
            aliases = entry.get("aliases") or [entry.get("name", "")]
            hit = find_mention(posts, aliases)
            if hit is None:
                continue
            item = {k: entry.get(k, "") for k in REQUIRED}
            item["partner_url"] = ""
            item["post_url"] = hit["url"]
            item["added_date"] = datetime.now(TZ).date().isoformat()
            tools.append(item)
            known.add(item["id"])
            added.append(item["id"])

    errors = validate(tools, post_urls)
    if errors:
        print("Validierung fehlgeschlagen:")
        for err in errors:
            print(" -", err)
        return 1

    if isinstance(tools_raw, dict):
        tools_raw["tools"] = tools
        if added:
            tools_raw["generated_at"] = datetime.now(TZ).date().isoformat()
        save_json(TOOLS, tools_raw)
    else:
        save_json(TOOLS, tools)

    TOOLS_PAGE.parent.mkdir(parents=True, exist_ok=True)
    page = render_page(tools)
    if "\u00df" in page:
        print("Seite enthaelt ein Eszett, nicht geschrieben.")
        return 1
    TOOLS_PAGE.write_text(page, encoding="utf-8")
    linked = ensure_index_link()
    mapped = ensure_sitemap()
    print(
        f"Tools: {len(tools)}, neu: {len(added)}"
        + (f" ({', '.join(added)})" if added else "")
        + f", Index-Link neu: {linked}, Sitemap neu: {mapped}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Aktualisiert das lebendige KI-Glossar aus den gespeicherten Kanalbeitraegen.

Liest nur lokale Dateien (data/posts.json, data/glossary.json,
data/glossary_catalog.json). Keine Tokens, keine Extra-KI, CHF 0.
Bestehende Begriffe werden nie geloescht oder ueberschrieben. Neue Begriffe
entstehen nur aus dem geprueften Katalog data/glossary_catalog.json, und nur
wenn ein echter Beitrag den Begriff nennt. Hashtag-Zeilen und Kanalnamen
(@KI_Superintelligenz) zaehlen nicht als Erwaehnung.
"""

from __future__ import annotations

import html
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
POSTS = ROOT / "data" / "posts.json"
GLOSSARY = ROOT / "data" / "glossary.json"
CATALOG = ROOT / "data" / "glossary_catalog.json"
INDEX = ROOT / "index.html"
TOOLS_PAGE = ROOT / "tools" / "index.html"
PAGE = ROOT / "glossar" / "index.html"
SITEMAP = ROOT / "sitemap.xml"
TZ = ZoneInfo("Europe/Berlin")
SITE_URL = "https://vidaalegria369-oss.github.io/ai-superintelligence-archive"
GLOSSAR_URL = SITE_URL + "/glossar/"

REQUIRED = ["id", "term_de", "term_en", "category", "explain_de", "explain_en", "example_post_url"]
CATEGORIES = ["Grundlagen", "Modelle & Training", "Agenten & Alltag", "Robotik & Hardware", "Sicherheit & Qualität"]
CAT_EN = {
    "Grundlagen": "Basics",
    "Modelle & Training": "Models & training",
    "Agenten & Alltag": "Agents & everyday use",
    "Robotik & Hardware": "Robotics & hardware",
    "Sicherheit & Qualität": "Safety & quality",
}
POST_RE = re.compile(r"^https://t\.me/(KI_Superintelligenz|AI_Superintelligence)/\d+$")

NAV_MARK = "<!-- ki-glossar -->"
NAV_HTML = NAV_MARK + '\n  <p class="quiet"><a href="glossar/">KI-Glossar · AI Glossary</a></p>'
TOOLS_NAV_HTML = NAV_MARK + '\n  <p><a href="../glossar/">KI-Glossar · AI Glossary</a></p>'


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def clean_text(post: dict) -> str:
    """Beitragstext ohne Hashtag-Zeilen, einzelne Hashtags und Kanalnamen."""
    raw = (post.get("title") or "") + "\n" + (post.get("text") or "")
    lines = []
    for line in raw.split("\n"):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        line = re.sub(r"#\w+", " ", line)
        line = re.sub(r"@\w+", " ", line)
        lines.append(line)
    return "\n".join(lines)


def compile_alias(alias: str) -> re.Pattern:
    return re.compile(r"(?<![\w@])" + re.escape(alias) + r"(?![\w])", re.IGNORECASE)


def patterns_for(entry: dict) -> list[re.Pattern]:
    if entry.get("alias_regex"):
        return [re.compile(p, re.IGNORECASE) for p in entry["alias_regex"]]
    return [compile_alias(a) for a in entry.get("aliases") or [] if a]


def find_mention(posts: list[dict], entry: dict) -> dict | None:
    pats = patterns_for(entry)
    hits = [p for p in posts if any(rx.search(clean_text(p)) for rx in pats)]
    if not hits:
        return None
    # Deutschsprachige Beitraege bevorzugen, sonst der aelteste Treffer.
    hits.sort(key=lambda p: (0 if p.get("lang") == "de" else 1, p.get("date") or "", int(p.get("id") or 0)))
    return hits[0]


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s])


def validate(terms: list[dict], post_urls: set[str]) -> list[str]:
    errors = []
    seen = set()
    for i, term in enumerate(terms):
        label = term.get("id") or f"#{i}"
        for key in REQUIRED:
            if not term.get(key):
                errors.append(f"{label}: Feld {key} fehlt")
        if term.get("id") in seen:
            errors.append(f"{label}: doppelte id")
        seen.add(term.get("id"))
        if term.get("category") not in CATEGORIES:
            errors.append(f"{label}: unbekannte Kategorie {term.get('category')!r}")
        for key in ("explain_de", "explain_en"):
            if sentences(term.get(key, "")) > 2:
                errors.append(f"{label}: {key} hat mehr als 2 Saetze")
        url = term.get("example_post_url", "")
        if not POST_RE.match(url or ""):
            errors.append(f"{label}: example_post_url ist kein Kanal-Link")
        elif url not in post_urls:
            errors.append(f"{label}: example_post_url {url} fehlt in posts.json")
        if "\u00df" in json.dumps(term, ensure_ascii=False):
            errors.append(f"{label}: enthaelt ein Eszett")
    return errors


def sort_key_de(term: dict) -> str:
    text = unicodedata.normalize("NFKD", term["term_de"].lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def ensure_index_link() -> bool:
    if not INDEX.exists():
        return False
    text = INDEX.read_text(encoding="utf-8")
    if NAV_MARK in text or 'href="glossar/"' in text:
        return False
    anchor = '<p class="quiet"><a href="tools/">KI-Tool-Verzeichnis · AI Tool Directory</a></p>'
    if anchor in text:
        text = text.replace(anchor, anchor + "\n  " + NAV_HTML, 1)
    elif "</header>" in text:
        text = text.replace("</header>", "  " + NAV_HTML + "\n</header>", 1)
    else:
        print("Hinweis: Navigationsstelle in index.html nicht gefunden, Glossar-Link nicht eingefuegt.")
        return False
    INDEX.write_text(text, encoding="utf-8")
    return True


def ensure_tools_link() -> bool:
    if not TOOLS_PAGE.exists():
        return False
    text = TOOLS_PAGE.read_text(encoding="utf-8")
    if NAV_MARK in text or 'href="../glossar/"' in text:
        return False
    anchor = '  <p><a href="../index.html">Archiv · Archive</a></p>'
    if anchor not in text:
        print("Hinweis: Fusszeile in tools/index.html nicht gefunden, Glossar-Link nicht eingefuegt.")
        return False
    text = text.replace(anchor, anchor + "\n  " + TOOLS_NAV_HTML, 1)
    TOOLS_PAGE.write_text(text, encoding="utf-8")
    return True


def ensure_sitemap() -> bool:
    if not SITEMAP.exists():
        return False
    text = SITEMAP.read_text(encoding="utf-8")
    if GLOSSAR_URL in text:
        return False
    entry = f"  <url><loc>{GLOSSAR_URL}</loc></url>\n"
    tools = f"  <url><loc>{SITE_URL}/tools/</loc></url>\n"
    home = f"  <url><loc>{SITE_URL}/</loc></url>\n"
    if tools in text:
        text = text.replace(tools, tools + entry, 1)
    elif home in text:
        text = text.replace(home, home + entry, 1)
    elif "</urlset>" in text:
        text = text.replace("</urlset>", entry + "</urlset>", 1)
    else:
        return False
    SITEMAP.write_text(text, encoding="utf-8")
    return True


def letter_of(term: str) -> str:
    base = unicodedata.normalize("NFKD", term.strip()[:1].upper())
    base = "".join(c for c in base if not unicodedata.combining(c))
    return base if base.isalpha() else "#"


def render_page(terms: list[dict]) -> str:
    terms = sorted(terms, key=sort_key_de)
    payload = json.dumps(terms, ensure_ascii=False).replace("<", "\\u003c")
    cards = []
    for t in terms:
        search = " ".join(str(t.get(k, "")) for k in ("term_de", "term_en", "category", "explain_de", "explain_en")).lower()
        cards.append(
            f'''<article class="card term" id="b-{esc(t["id"])}" data-category="{esc(t["category"])}" data-de-term="{esc(t["term_de"])}" data-en-term="{esc(t["term_en"])}" data-search="{esc(search)}">
  <p class="meta"><span data-cat-de>{esc(t["category"])}</span><span data-cat-en hidden>{esc(CAT_EN.get(t["category"], t["category"]))}</span></p>
  <h2><span data-term-de>{esc(t["term_de"])}</span><span data-term-en hidden>{esc(t["term_en"])}</span></h2>
  <p class="alt"><span data-term-en>{esc(t["term_en"])}</span><span data-term-de hidden>{esc(t["term_de"])}</span></p>
  <p data-sum-de>{esc(t["explain_de"])}</p>
  <p data-sum-en hidden>{esc(t["explain_en"])}</p>
  <p class="quiet"><a href="{esc(t["example_post_url"])}" data-de>Beispiel im Kanal</a><a href="{esc(t["example_post_url"])}" data-en hidden>Example post</a></p>
</article>'''
        )
    cats = [c for c in CATEGORIES if any(t["category"] == c for t in terms)]
    chips = ['<button type="button" data-cat="all" aria-pressed="true"><span data-de>Alle</span><span data-en hidden>All</span></button>']
    for c in cats:
        chips.append(
            f'<button type="button" data-cat="{esc(c)}" aria-pressed="false"><span data-de>{esc(c)}</span>'
            f'<span data-en hidden>{esc(CAT_EN.get(c, c))}</span></button>'
        )
    body_cards = "\n".join(cards)
    chip_html = "\n    ".join(chips)
    return f'''<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>KI-Glossar · AI Glossary</title>
  <meta name="description" content="KI- und Robotik-Fachbegriffe einfach erklaert, Deutsch und Englisch, mit Beispiel-Beitraegen aus @KI_Superintelligenz und @AI_Superintelligence.">
  <link rel="canonical" href="{GLOSSAR_URL}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="KI-Glossar · AI Glossary">
  <meta property="og:description" content="KI- und Robotik-Fachbegriffe einfach erklaert, Deutsch und Englisch.">
  <meta property="og:url" content="{GLOSSAR_URL}">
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
.toolbar button, .chips button, .az button {{ border:1px solid var(--line); background:#fff; border-radius: 999px; padding: 8px 12px; font: inherit; cursor:pointer; }}
.toolbar button[aria-pressed="true"], .chips button[aria-pressed="true"], .az button[aria-pressed="true"] {{ background: var(--accent); color:#fff; border-color: var(--accent); }}
.chips, .az {{ display:flex; flex-wrap:wrap; gap:8px; margin: 0 0 12px; }}
.az button {{ min-width: 40px; padding: 6px 10px; font-family: system-ui, sans-serif; }}
.label {{ font-family: system-ui, sans-serif; font-size: 0.86rem; color: var(--muted); margin: 0 0 6px; }}
.count {{ font-family: system-ui, sans-serif; color: var(--muted); margin: 0 0 14px; }}
.card {{ background: var(--card); border:1px solid var(--line); border-radius: 12px; padding: 16px 16px 14px; margin: 0 0 12px; }}
.meta {{ color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.86rem; margin: 0 0 6px; }}
.card h2 {{ font-size: 1.15rem; margin: 0 0 2px; line-height: 1.3; }}
.alt {{ color: var(--muted); font-style: italic; margin: 0 0 8px; }}
.card p {{ margin: 0 0 10px; }}
.quiet {{ font-family: system-ui, sans-serif; font-size: 0.95rem; }}
.letter {{ font-family: system-ui, sans-serif; font-size: 0.95rem; letter-spacing: 0.08em; color: var(--accent); margin: 18px 0 8px; font-weight: 600; }}
footer {{ padding: 18px 0 36px; color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.92rem; }}
  </style>
</head>
<body>
<header>
  <p class="meta"><a href="../index.html" data-de>Zurück zum Archiv</a><a href="../index.html" data-en hidden>Back to the archive</a></p>
  <h1 data-de>KI-Glossar</h1>
  <h1 data-en hidden>AI Glossary</h1>
  <p class="lead" data-de>KI- und Robotik-Fachbegriffe aus den echten Beiträgen von @KI_Superintelligenz und @AI_Superintelligence, einfach erklärt. Suche einen Begriff, filtere nach Kategorie oder springe über A–Z.</p>
  <p class="lead" data-en hidden>AI and robotics terms from the real posts of @KI_Superintelligenz and @AI_Superintelligence, explained in plain English. Search for a term, filter by category or jump via A–Z.</p>
  <div class="toolbar">
    <input id="q" type="search" placeholder="Begriff suchen" aria-label="Begriff suchen" data-placeholder-de="Begriff suchen" data-placeholder-en="Search terms">
    <button type="button" data-lang="de" aria-pressed="true">Deutsch</button>
    <button type="button" data-lang="en" aria-pressed="false">English</button>
  </div>
  <p class="label" data-de>Kategorie</p>
  <p class="label" data-en hidden>Category</p>
  <div class="chips" id="cats">
    {chip_html}
  </div>
  <p class="label" data-de>A–Z</p>
  <p class="label" data-en hidden>A–Z</p>
  <div class="az" id="az" aria-label="A–Z"></div>
  <p class="count" id="count"></p>
</header>
<main id="list">
{body_cards}
<p id="empty" hidden data-de>Keine Treffer.</p>
<p id="empty-en" hidden data-en>No matches.</p>
</main>
<footer>
  <p><a href="../index.html">Archiv · Archive</a> · <a href="../tools/">KI-Tool-Verzeichnis · AI Tool Directory</a></p>
  <p><a href="https://t.me/KI_Superintelligenz">@KI_Superintelligenz</a> · <a href="https://t.me/KI_Superintelligenz_Hub">Hub Deutsch</a></p>
  <p><a href="https://t.me/AI_Superintelligence">@AI_Superintelligence</a> · <a href="https://t.me/AI_Superintelligence_Hub">Hub English</a></p>
</footer>
<script type="application/json" id="glossary-data">{payload}</script>
<script>
(function () {{
  var q = document.getElementById('q');
  var list = document.getElementById('list');
  var cards = Array.prototype.slice.call(document.querySelectorAll('.term'));
  var count = document.getElementById('count');
  var empty = document.getElementById('empty');
  var emptyEn = document.getElementById('empty-en');
  var az = document.getElementById('az');
  var cat = 'all';
  var letter = 'all';
  var lang = 'de';
  function termOf(card) {{
    return lang === 'de' ? card.getAttribute('data-de-term') : card.getAttribute('data-en-term');
  }}
  function letterOf(card) {{
    var s = (termOf(card) || '').trim().charAt(0).toUpperCase();
    s = s.normalize ? s.normalize('NFD').replace(/[\u0300-\u036f]/g, '') : s;
    return /[A-Z]/.test(s) ? s : '#';
  }}
  function sortCards() {{
    cards.sort(function (a, b) {{
      return termOf(a).localeCompare(termOf(b), lang, {{ sensitivity: 'base' }});
    }});
  }}
  function buildAz() {{
    var letters = {{}};
    cards.forEach(function (c) {{ letters[letterOf(c)] = true; }});
    az.innerHTML = '';
    var all = document.createElement('button');
    all.type = 'button';
    all.setAttribute('data-letter', 'all');
    all.textContent = lang === 'de' ? 'Alle' : 'All';
    az.appendChild(all);
    Object.keys(letters).sort().forEach(function (l) {{
      var b = document.createElement('button');
      b.type = 'button';
      b.setAttribute('data-letter', l);
      b.textContent = l;
      az.appendChild(b);
    }});
    Array.prototype.forEach.call(az.querySelectorAll('button'), function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-letter') === letter ? 'true' : 'false');
      b.addEventListener('click', function () {{
        letter = b.getAttribute('data-letter');
        Array.prototype.forEach.call(az.querySelectorAll('button'), function (x) {{
          x.setAttribute('aria-pressed', x === b ? 'true' : 'false');
        }});
        apply();
      }});
    }});
  }}
  function setLang(next) {{
    lang = next;
    letter = 'all';
    document.documentElement.lang = next;
    document.querySelectorAll('[data-de]').forEach(function (el) {{ el.hidden = next !== 'de'; }});
    document.querySelectorAll('[data-en]').forEach(function (el) {{ el.hidden = next !== 'en'; }});
    document.querySelectorAll('[data-cat-de], [data-sum-de], [data-term-de]').forEach(function (el) {{ el.hidden = next !== 'de'; }});
    document.querySelectorAll('[data-cat-en], [data-sum-en], [data-term-en]').forEach(function (el) {{ el.hidden = next !== 'en'; }});
    document.querySelectorAll('[data-lang]').forEach(function (btn) {{
      btn.setAttribute('aria-pressed', btn.getAttribute('data-lang') === next ? 'true' : 'false');
    }});
    q.placeholder = next === 'de' ? q.getAttribute('data-placeholder-de') : q.getAttribute('data-placeholder-en');
    q.setAttribute('aria-label', q.placeholder);
    sortCards();
    buildAz();
    apply();
  }}
  function apply() {{
    var needle = (q.value || '').trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (card) {{
      var okCat = cat === 'all' || card.getAttribute('data-category') === cat;
      var okLetter = letter === 'all' || letterOf(card) === letter;
      var hay = card.getAttribute('data-search') || '';
      var okText = !needle || hay.indexOf(needle) !== -1;
      var show = okCat && okLetter && okText;
      card.hidden = !show;
      if (show) shown += 1;
    }});
    // Liste in der Reihenfolge der aktuellen Sprache neu aufbauen, mit Buchstaben-Ueberschriften.
    Array.prototype.slice.call(list.querySelectorAll('.letter')).forEach(function (h) {{ h.remove(); }});
    var current = '';
    cards.forEach(function (card) {{
      if (card.hidden) {{ list.appendChild(card); return; }}
      var l = letterOf(card);
      if (l !== current) {{
        current = l;
        var h = document.createElement('p');
        h.className = 'letter';
        h.textContent = l;
        list.appendChild(h);
      }}
      list.appendChild(card);
    }});
    list.appendChild(empty);
    list.appendChild(emptyEn);
    count.textContent = lang === 'de'
      ? shown + ' von ' + cards.length + ' Begriffen'
      : shown + ' of ' + cards.length + ' terms';
    empty.hidden = !(shown === 0 && lang === 'de');
    emptyEn.hidden = !(shown === 0 && lang === 'en');
  }}
  q.addEventListener('input', apply);
  var catButtons = Array.prototype.slice.call(document.querySelectorAll('#cats [data-cat]'));
  catButtons.forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      cat = btn.getAttribute('data-cat');
      catButtons.forEach(function (b) {{ b.setAttribute('aria-pressed', b === btn ? 'true' : 'false'); }});
      apply();
    }});
  }});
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
    if not POSTS.exists():
        print("data/posts.json fehlt.")
        return 1
    posts_raw = load_json(POSTS)
    posts = posts_raw["posts"] if isinstance(posts_raw, dict) else posts_raw
    post_urls = {p.get("url") for p in posts}

    if GLOSSARY.exists():
        raw = load_json(GLOSSARY)
    else:
        raw = {"generated_at": datetime.now(TZ).date().isoformat(), "terms": []}
    terms = raw["terms"] if isinstance(raw, dict) else raw
    known = {t.get("id") for t in terms}

    added = []
    waiting = []
    if CATALOG.exists():
        catalog = load_json(CATALOG)
        entries = catalog.get("terms", catalog) if isinstance(catalog, dict) else catalog
        for entry in entries:
            if entry.get("id") in known:
                continue
            if entry.get("status") == "zurueckgestellt":
                continue
            hit = find_mention(posts, entry)
            if hit is None:
                waiting.append(entry.get("id"))
                continue
            item = {k: entry.get(k, "") for k in REQUIRED}
            item["example_post_url"] = hit["url"]
            item["added_date"] = datetime.now(TZ).date().isoformat()
            terms.append(item)
            known.add(item["id"])
            added.append(item["id"])

    errors = validate(terms, post_urls)
    if errors:
        print("Validierung fehlgeschlagen:")
        for err in errors:
            print(" -", err)
        return 1

    terms.sort(key=sort_key_de)
    if isinstance(raw, dict):
        raw["terms"] = terms
        if added:
            raw["generated_at"] = datetime.now(TZ).date().isoformat()
        save_json(GLOSSARY, raw)
    else:
        save_json(GLOSSARY, terms)

    page = render_page(terms)
    if "\u00df" in page:
        print("Seite enthaelt ein Eszett, nicht geschrieben.")
        return 1
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(page, encoding="utf-8")
    linked = ensure_index_link()
    tools_linked = ensure_tools_link()
    mapped = ensure_sitemap()
    print(
        f"Begriffe: {len(terms)}, neu: {len(added)}"
        + (f" ({', '.join(added)})" if added else "")
        + f", noch ohne Beitrag: {len(waiting)}"
        + (f" ({', '.join(w for w in waiting if w)})" if waiting else "")
        + f", Index-Link neu: {linked}, Tools-Link neu: {tools_linked}, Sitemap neu: {mapped}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Kostenloses Google-Archiv fuer @KI_Superintelligenz und @AI_Superintelligence.

Liest nur die oeffentlichen Telegram-Vorschauen (https://t.me/s/...).
Braucht keine Tokens, keine API-Schluessel und kostet CHF 0.
Bereits gespeicherte Beitraege werden zusammengefuehrt und nie geloescht.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "posts.json"
POSTS_DIR = ROOT / "posts"
TZ = ZoneInfo("Europe/Berlin")

# Oeffentliche GitHub-Pages-Adresse des Archivs.
SITE_URL = os.environ.get(
    "SITE_URL", "https://vidaalegria369-oss.github.io/ai-superintelligence-archive"
).rstrip("/")

CHANNELS = {
    "de": {
        "username": "KI_Superintelligenz",
        "label": "Deutsch",
        "channel_url": "https://t.me/KI_Superintelligenz",
        "cta": "Täglich live auf Telegram lesen",
        "source": "Quelle",
        "original": "Original auf Telegram",
        "archive": "Zurück zum Archiv",
    },
    "en": {
        "username": "AI_Superintelligence",
        "label": "English",
        "channel_url": "https://t.me/AI_Superintelligence",
        "cta": "Read daily live on Telegram",
        "source": "Source",
        "original": "Original on Telegram",
        "archive": "Back to the archive",
    },
}

UA = "Mozilla/5.0 (compatible; VA-Archiv/1.0; +https://t.me/KI_Superintelligenz)"
MONTHS_DE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


MAX_RESPONSE_BYTES = 3 * 1024 * 1024
MAX_POST_TEXT = 20000

def valid_fetch_url(url: str) -> bool:
    p = urlsplit(url)
    return (p.scheme == "https" and p.netloc == "t.me" and
            p.path in {f"/s/{cfg['username']}" for cfg in CHANNELS.values()} and
            (not p.query or bool(re.fullmatch(r"before=[1-9][0-9]{0,15}", p.query))) and
            not p.fragment)

class TelegramRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not valid_fetch_url(newurl):
            raise ValueError("Unexpected Telegram redirect target")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def fetch(url: str) -> str:
    if not valid_fetch_url(url):
        raise ValueError("Unexpected Telegram request target")
    opener = urllib.request.build_opener(TelegramRedirect())
    last_err = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with opener.open(req, timeout=40) as resp:
                if not valid_fetch_url(resp.geturl()):
                    raise ValueError("Unexpected final Telegram URL")
                content_type = resp.headers.get_content_type()
                if content_type != "text/html":
                    raise ValueError("Unexpected Telegram content type")
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError("Telegram response exceeds size limit")
                return raw.decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as err:
            last_err = err
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Abruf fehlgeschlagen: {url}: {last_err}")


def clean_text(node) -> str:
    for br in node.find_all("br"):
        br.replace_with("\n")
    text = node.get_text()
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_links(node) -> list[str]:
    links = []
    for a in node.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("?q="):
            continue
        if href.startswith("//"):
            href = "https:" + href
        if not href.startswith(("https://", "http://")):
            continue
        if href not in links:
            links.append(href)
    return links


def source_links(links: list[str], username: str) -> list[str]:
    out = []
    own = {
        f"https://t.me/{username}",
        f"https://t.me/{username}/",
        f"https://t.me/s/{username}",
    }
    for href in links:
        if href.rstrip("/") in {u.rstrip("/") for u in own}:
            continue
        if "t.me/" in href and "?q=" in href:
            continue
        out.append(href)
    return out


def title_of(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def parse_page(page_html: str, lang: str) -> tuple[list[dict], list[int], int]:
    soup = BeautifulSoup(page_html, "html.parser")
    username = CHANNELS[lang]["username"]
    posts = []
    ids = []
    skipped_service = 0
    for wrap in soup.select("div.tgme_widget_message_wrap"):
        msg = wrap.select_one("div.tgme_widget_message[data-post]")
        if msg is None:
            continue
        data_post = msg.get("data-post", "")
        if not re.fullmatch(re.escape(username) + r"/[1-9][0-9]{0,15}", data_post, flags=re.IGNORECASE):
            # Telegram may embed another channel's forwarded message metadata.
            # Never attribute such content to the approved archive channels.
            continue
        post_id = int(data_post.rsplit("/", 1)[1])
        ids.append(post_id)
        classes = msg.get("class") or []
        if "service_message" in classes:
            skipped_service += 1
            continue
        text_node = msg.select_one("div.tgme_widget_message_text")
        if text_node is None:
            continue
        text = clean_text(text_node)
        if not text:
            continue
        if len(text) > MAX_POST_TEXT:
            raise ValueError("Telegram article text exceeds size limit")
        time_node = msg.select_one("time[datetime]")
        iso = time_node["datetime"] if time_node else ""
        if not iso or local_dt(iso) is None:
            raise ValueError("Telegram article lacks valid datetime")
        links = extract_links(text_node)
        posts.append(
            {
                "lang": lang,
                "id": post_id,
                "channel": username,
                "date": iso,
                "title": title_of(text),
                "text": text,
                "links": links,
                "sources": source_links(links, username),
                "url": f"https://t.me/{username}/{post_id}",
            }
        )
    return posts, ids, skipped_service


def crawl_channel(lang: str) -> tuple[list[dict], dict]:
    username = CHANNELS[lang]["username"]
    url = f"https://t.me/s/{username}"
    seen_pages = set()
    collected: dict[int, dict] = {}
    skipped_service = 0
    pages = 0
    max_pages = 3  # nur die neuesten rund 50-60 Posts pro Kanal
    while url and url not in seen_pages and pages < max_pages:
        seen_pages.add(url)
        page_html = fetch(url)
        pages += 1
        posts, ids, skipped = parse_page(page_html, lang)
        skipped_service += skipped
        for post in posts:
            collected[post["id"]] = post
        if not ids:
            break
        oldest = min(ids)
        if oldest <= 1:
            break
        next_url = f"https://t.me/s/{username}?before={oldest}"
        if next_url in seen_pages:
            break
        url = next_url
        time.sleep(0.25)
    stats = {
        "pages": pages,
        "text_posts": len(collected),
        "skipped_service": skipped_service,
    }
    return list(collected.values()), stats


def load_existing() -> list[dict]:
    if not DATA.exists():
        return []
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return raw.get("posts", [])
    return raw


def merge(existing: list[dict], fresh: list[dict]) -> list[dict]:
    merged: dict[tuple[str, int], dict] = {}
    for post in existing:
        merged[(post["lang"], int(post["id"]))] = post
    for post in fresh:
        merged[(post["lang"], int(post["id"]))] = post
    return sorted(merged.values(), key=lambda p: (p["lang"], int(p["id"])))


def local_dt(iso: str) -> datetime | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TZ)


def format_date(iso: str, lang: str) -> str:
    dt = local_dt(iso)
    if dt is None:
        return ""
    if lang == "de":
        return f"{dt.day}. {MONTHS_DE[dt.month - 1]} {dt.year}"
    return f"{MONTHS_EN[dt.month - 1]} {dt.day}, {dt.year}"


def esc(value: str) -> str:
    return html.escape(value or "", quote=True)


def paragraphs(text: str) -> str:
    blocks = re.split(r"\n\s*\n", text.strip())
    out = []
    for block in blocks:
        lines = [esc(line) for line in block.split("\n")]
        out.append("<p>" + "<br>\n".join(lines) + "</p>")
    return "\n".join(out)


def description_of(text: str) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= 160:
        return flat
    cut = flat[:157].rsplit(" ", 1)[0]
    return cut + "…"


CSS = """
:root { color-scheme: light; --ink:#1c1c1c; --muted:#5c5c5c; --line:#e6e2da; --paper:#f7f5f1; --card:#fff; --accent:#1f4d3a; }
* { box-sizing: border-box; }
body { margin:0; font-family: Georgia, "Iowan Old Style", "Times New Roman", serif; background:var(--paper); color:var(--ink); line-height:1.55; }
a { color: var(--accent); }
header, main, footer { width:min(760px, calc(100% - 32px)); margin:0 auto; }
header { padding: 28px 0 8px; }
h1 { font-size: 1.8rem; line-height:1.2; margin: 0 0 8px; font-weight: 600; }
.lead { color: var(--muted); margin: 0 0 18px; }
.toolbar { display:flex; flex-wrap:wrap; gap:8px; margin: 0 0 18px; }
.toolbar input { flex: 1 1 220px; min-width: 0; padding: 10px 12px; border:1px solid var(--line); border-radius: 8px; font: inherit; background:#fff; }
.toolbar button { border:1px solid var(--line); background:#fff; border-radius: 999px; padding: 8px 12px; font: inherit; cursor:pointer; }
.toolbar button[aria-pressed="true"] { background: var(--accent); color:#fff; border-color: var(--accent); }
.card { background: var(--card); border:1px solid var(--line); border-radius: 12px; padding: 16px 16px 14px; margin: 0 0 12px; }
.meta { color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.86rem; margin: 0 0 6px; }
.card h2 { font-size: 1.15rem; margin: 0 0 8px; line-height: 1.3; }
.card p { margin: 0 0 10px; }
.quiet { font-family: system-ui, sans-serif; font-size: 0.95rem; }
footer { padding: 18px 0 36px; color: var(--muted); font-family: system-ui, sans-serif; font-size: 0.92rem; }
article p { margin: 0 0 14px; }
.sources { padding-left: 18px; }
"""


ARTICLE_CSS = CSS + """
header, main, footer { overflow-wrap: anywhere; }
article a { overflow-wrap: anywhere; word-break: normal; }
a:focus-visible { outline:3px solid #27664e; outline-offset:3px; }
@media (max-width:540px) {
  header .meta a, article .quiet a { display:inline-block; max-width:100%; min-height:44px; padding:10px 0; }
  article li > a { display:block; max-width:100%; min-height:44px; padding:10px 0; }
}
"""


INDEX_CSS = """
.hero { border:1px solid var(--line); border-radius:18px; background:var(--card); padding:22px 22px 18px; margin-bottom:18px; }
.eyebrow { color:var(--accent); font:600 0.8rem/1.4 system-ui,sans-serif; letter-spacing:.07em; margin:0 0 10px; }
.hero h1 { font-size:clamp(1.8rem,4vw,2.6rem); letter-spacing:-.035em; line-height:1.12; margin-bottom:8px; }
.hero .subtitle { color:var(--muted); font-size:1.06rem; margin:0 0 12px; }
.hero .lead { margin:0 0 9px; }
.hero .english { color:var(--muted); font-size:0.95rem; margin:0 0 17px; }
.cta-grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:16px 0 14px; }
.cta-grid a { display:block; padding:12px 14px; border-radius:9px; text-decoration:none; background:var(--accent); color:white; font:600 .95rem/1.4 system-ui,sans-serif; }
.cta-grid a span { display:block; font-size:.79rem; font-weight:400; overflow-wrap:anywhere; opacity:.93; }
.nav-grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin:0 0 18px; }
.nav-grid a { background:var(--card); color:var(--accent); text-decoration:none; border:1px solid var(--line); border-radius:10px; padding:12px 14px; font:600 .98rem/1.4 system-ui,sans-serif; }
.nav-grid a span { display:block; color:var(--muted); font-size:.82rem; font-weight:400; margin-top:3px; }
.share-line { display:flex; align-items:center; justify-content:space-between; gap:9px; flex-wrap:wrap; }
.share-line .count { margin:0; color:var(--muted); font:.85rem/1.4 system-ui,sans-serif; }
.share-line button { font:600 .86rem/1.4 system-ui,sans-serif; border:1px solid var(--line); background:white; color:var(--accent); border-radius:8px; padding:9px 12px; cursor:pointer; }
.share-status { margin:5px 0 0; color:var(--accent); font:.86rem/1.4 system-ui,sans-serif; overflow-wrap:anywhere; }
.section-title { margin:8px 0; font-size:1.2rem; }
.toolbar { margin-bottom:7px; }
.toolbar input { border-color:#a9a49a; }
.results { margin:0 0 14px; color:var(--muted); font:.88rem/1.4 system-ui,sans-serif; }
:focus-visible { outline:3px solid #27664e; outline-offset:3px; }
@media (max-width:540px) { header { padding-top:18px; } .hero { padding:15px 14px 12px; margin-bottom:12px; } .cta-grid { grid-template-columns:1fr; gap:7px; margin:12px 0 10px; } .cta-grid a { padding:10px 12px; } .nav-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:7px; margin-bottom:12px; } .nav-grid a { padding:10px; font-size:.88rem; } .nav-grid a span { font-size:.77rem; } .hero h1 { font-size:1.8rem; } .hero .english { margin-bottom:9px; } .toolbar input { flex-basis:100%; } }
"""

def page_shell(title: str, description: str, canonical: str, body: str, lang: str, css: str = CSS, og_type: str = "article") -> str:
    return f"""<!DOCTYPE html>
<html lang="{esc(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical)}">
  <meta property="og:type" content="{esc(og_type)}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:url" content="{esc(canonical)}">
  <meta name="robots" content="index,follow">
  <style>{css}</style>
</head>
<body>
{body}
</body>
</html>
"""


def render_index(posts: list[dict]) -> str:
    cards = []
    ordered = sorted(posts, key=lambda p: (p.get("date") or "", int(p["id"])), reverse=True)
    for post in ordered:
        lang = post["lang"]
        href = f"posts/{lang}-{post['id']}.html"
        snippet = re.sub(r"\s+", " ", post["text"]).strip()
        if len(snippet) > 220:
            snippet = snippet[:217].rsplit(" ", 1)[0] + "…"
        label = "Deutsch" if lang == "de" else "English"
        cards.append(
            f"""<article class="card" data-lang="{esc(lang)}" data-search="{esc((post['title'] + ' ' + post['text']).lower())}">
  <p class="meta">{esc(label)} · {esc(format_date(post.get('date',''), lang))}</p>
  <h2><a href="{esc(href)}">{esc(post['title'])}</a></h2>
  <p>{esc(snippet)}</p>
  <p class="quiet"><a href="{esc(post['url'])}" lang="{esc(lang)}">{esc(CHANNELS[lang]["original"])}</a></p>
</article>"""
        )
    count_de = sum(1 for post in posts if post["lang"] == "de")
    count_en = sum(1 for post in posts if post["lang"] == "en")
    body = f"""<header>
  <div class="hero">
    <p class="eyebrow">VIDA ALEGRIA · TECH &amp; AI NEWSROOM</p>
    <h1>KI &amp; Superintelligenz</h1>
    <p class="subtitle" lang="en">AI &amp; Superintelligence</p>
    <p class="lead">Verstehen, was kommt: KI, Robotik und Forschung. Mit Quellen und Einordnung. Kostenlos.</p>
    <p class="english" lang="en">Understand what is coming: AI, robotics and research. With sources and context. Free to read.</p>
    <nav class="cta-grid" aria-label="Telegram-Kanäle / Telegram channels">
      <a href="https://t.me/KI_Superintelligenz" rel="noopener noreferrer">Auf Telegram folgen · DE<span>@KI_Superintelligenz</span></a>
      <a href="https://t.me/AI_Superintelligence" rel="noopener noreferrer" lang="en">Follow on Telegram · EN<span>@AI_Superintelligence</span></a>
    </nav>
    <div class="share-line">
      <p class="count">{len(posts)} Beiträge / posts · {count_de} DE · {count_en} EN</p>
      <button type="button" id="share">Link teilen / Share link</button>
    </div>
    <p id="share-status" class="share-status" role="status" aria-live="polite" hidden></p>
    <p id="share-fallback" class="share-status" hidden>Link manuell kopieren / Copy manually: <a href="{esc(SITE_URL + "/")}">{esc(SITE_URL + "/")}</a></p>
  </div>
  <nav class="nav-grid" aria-label="Wissen / Knowledge">
    <a href="tools/">KI-Tools / AI tools<span>Werkzeuge entdecken / Discover tools</span></a>
    <a href="glossar/">KI-Glossar / AI glossary<span>Begriffe verstehen / Learn key terms</span></a>
  </nav>
  <h2 class="section-title">Beiträge entdecken / Explore stories</h2>
  <div class="toolbar">
    <input id="q" type="search" placeholder="Suchen / Search" aria-label="Im Archiv suchen / Search the archive">
    <button type="button" data-filter="all" aria-pressed="true">Alle / All</button>
    <button type="button" data-filter="de" aria-pressed="false">Deutsch</button>
    <button type="button" data-filter="en" aria-pressed="false" lang="en">English</button>
  </div>
  <p class="results" id="results" role="status" aria-live="polite">{len(posts)} von {len(posts)} Beiträgen / posts</p>
  <!-- tool-verzeichnis -->
  <!-- ki-glossar -->
</header>
<main id="list">
{''.join(cards)}
<p id="empty" hidden>Keine Treffer / No results.</p>
</main>
<footer>
  <p><a href="https://t.me/KI_Superintelligenz">Täglich live auf Telegram: @KI_Superintelligenz</a></p>
  <p><a href="https://t.me/AI_Superintelligence">Read daily live on Telegram: @AI_Superintelligence</a></p>
</footer>
<script>
(function () {{
  var q = document.getElementById('q');
  var buttons = Array.prototype.slice.call(document.querySelectorAll('[data-filter]'));
  var cards = Array.prototype.slice.call(document.querySelectorAll('.card'));
  var empty = document.getElementById('empty');
  var results = document.getElementById('results');
  var share = document.getElementById('share');
  var shareStatus = document.getElementById('share-status');
  var shareFallback = document.getElementById('share-fallback');
  var canonical = document.querySelector('link[rel="canonical"]').href;
  share.addEventListener('click', async function () {{
    shareStatus.hidden = true;
    shareFallback.hidden = true;
    try {{
      if (typeof navigator.share === 'function') {{
        await navigator.share({{title: 'KI & Superintelligenz / AI & Superintelligence', url: canonical}});
        shareStatus.textContent = 'Teilen abgeschlossen / Shared';
        shareStatus.hidden = false;
        return;
      }}
    }} catch (err) {{
      if (err && err.name === 'AbortError') return;
    }}
    try {{
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {{
        await navigator.clipboard.writeText(canonical);
        shareStatus.textContent = 'Link kopiert / Link copied';
        shareStatus.hidden = false;
        return;
      }}
    }} catch (err) {{ /* user can copy manually */ }}
    shareFallback.hidden = false;
  }});
  var lang = 'all';
  function apply() {{
    var needle = (q.value || '').trim().toLowerCase();
    var shown = 0;
    cards.forEach(function (card) {{
      var okLang = lang === 'all' || card.getAttribute('data-lang') === lang;
      var hay = card.getAttribute('data-search') || '';
      var okText = !needle || hay.indexOf(needle) !== -1;
      var show = okLang && okText;
      card.hidden = !show;
      if (show) shown += 1;
    }});
    empty.hidden = shown !== 0;
    results.textContent = shown + " von " + cards.length + " Beiträgen / posts";
  }}
  q.addEventListener('input', apply);
  buttons.forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      lang = btn.getAttribute('data-filter');
      buttons.forEach(function (b) {{ b.setAttribute('aria-pressed', b === btn ? 'true' : 'false'); }});
      apply();
    }});
  }});
}})();
</script>
"""
    return page_shell(
        "KI & Superintelligenz | AI & Superintelligence – Archiv",
        "KI, Robotik und Forschung: kostenlose deutsch-englische Telegram-Meldungen mit Quellen und Einordnung. Search AI, robotics and research briefings.",
        SITE_URL + "/",
        body,
        "de",
        CSS + INDEX_CSS,
        "website",
    )


# Channel navigation is not a separate source. Keep the historical JSON and
# original post text untouched; classify only the links shown in the article.
CHANNEL_NAV_HANDLES = frozenset(
    {"va_technologie", *(cfg["username"].lower() for cfg in CHANNELS.values())}
)


def is_channel_navigation_url(href: str) -> bool:
    # Exact bare channel/preview URLs only. Never discard message permalinks,
    # other Telegram channels, or links merely containing a channel name.
    if not isinstance(href, str) or re.search(r"[\x00-\x20\x7f\\]", href):
        return False
    try:
        url = urlsplit(href)
    except ValueError:
        return False
    if url.scheme.lower() not in {"http", "https"} or url.netloc.lower() != "t.me":
        return False
    if url.query or url.fragment:
        return False
    match = re.fullmatch(r"/(?:s/)?([a-z0-9_]+)/?", url.path, re.IGNORECASE | re.ASCII)
    return bool(match and match.group(1).lower() in CHANNEL_NAV_HANDLES)


def render_post(post: dict) -> str:
    lang = post["lang"]
    cfg = CHANNELS[lang]
    canonical = f"{SITE_URL}/posts/{lang}-{post['id']}.html"
    sources = [href for href in (post.get("sources") or [])
               if not is_channel_navigation_url(href)]
    source_html = ""
    if sources:
        items = "\n".join(
            f'<li><a href="{esc(href)}" rel="noopener noreferrer">{esc(href)}</a></li>'
            for href in sources
        )
        source_html = f"<h2>{esc(cfg['source'])}</h2>\n<ul class=\"sources\">\n{items}\n</ul>"
    else:
        # Absence in this archive is not proof that the original had no source.
        notice = ("Keine separate Quellenverlinkung im Archiv belegt."
                  if lang == "de" else
                  "No separate source link is evidenced in the archive.")
        source_html = f"<h2>{esc(cfg['source'])}</h2>\n<p class=\"quiet\">{esc(notice)}</p>"
    body = f"""<header>
  <p class="meta"><a href="../index.html">{esc(cfg['archive'])}</a></p>
  <p class="meta">{esc(cfg['label'])} · {esc(format_date(post.get('date',''), lang))}</p>
  <h1>{esc(post['title'])}</h1>
</header>
<main>
  <article>
    {paragraphs(post['text'])}
    {source_html}
    <p class="quiet"><a href="{esc(post['url'])}">{esc(cfg['original'])}</a></p>
    <p class="quiet"><a href="{esc(cfg['channel_url'])}">{esc(cfg['cta'])}</a></p>
  </article>
</main>
<footer>
  <p>📡 @{esc(cfg['username'])}</p>
</footer>
"""
    return page_shell(post["title"], description_of(post["text"]), canonical, body, lang, css=ARTICLE_CSS)


def write_sitemap(posts: list[dict]) -> int:
    urls = [SITE_URL + "/", SITE_URL + "/tools/", SITE_URL + "/glossar/"]
    for post in sorted(posts, key=lambda p: (p["lang"], int(p["id"]))):
        urls.append(f"{SITE_URL}/posts/{post['lang']}-{post['id']}.html")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for url in urls:
        lines.append("  <url><loc>" + esc(url) + "</loc></url>")
    lines.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ROOT / "robots.txt").write_text(
        "User-agent: *\nAllow: /\nSitemap: " + SITE_URL + "/sitemap.xml\n",
        encoding="utf-8",
    )
    return len(urls)


# Seven original Telegram source buttons, native readback stored privately.
# Activate this exact map only with release approval; no native scraping here.
VERIFIED_SOURCE_BUTTONS = {
    ("de", 14848): ("9be450bc0815d9175d086d5781dcce087e460e8f3a1de591ea8654a90eba9f31", "https://www.space.com/technology/ai-agents-helped-researchers-beat-human-competitors-in-top-cosmology-contest"),
    ("de", 14855): ("e27f8572bd612311e6b42e848704a86b80dc5a72680f0968b82a00b97de3be47", "https://wccftech.com/nvidia-2t-parameter-nemotron-model-2027-launch/"),
    ("de", 14856): ("8e8e7dbea92a0323025e471cd4afbd030ce418c858558027a4aef6869f5661c1", "https://blogs.nvidia.com/blog/nvidia-to-acquire-hugging-face/"),
    ("de", 14857): ("90d5d78f26158f1fc07a667c08f84050a0041a59483b9213849bf2471db87a55", "https://dealroom.co/news/185343-nvidia-aims-to-be-a-frontier-ai-model-company-but-trails-in-language/"),
    ("en", 61): ("4969097fb100e6e279b4b6d65946e36718bcf0e73b6d2ce819ef35fe28a1478b", "https://wccftech.com/nvidia-2t-parameter-nemotron-model-2027-launch/"),
    ("en", 62): ("0e5a388264eae21949b601fa87df2d7f78ec6516b34e923f5ae2e0138d6fe590", "https://blogs.nvidia.com/blog/nvidia-to-acquire-hugging-face/"),
    ("en", 63): ("11b21d58bc8d879c5635e727c2bc89c1c96941d1c322f3fd316751e31724073c", "https://dealroom.co/news/185343-nvidia-aims-to-be-a-frontier-ai-model-company-but-trails-in-language/"),
}
_SOURCE_IMMUTABLE_FIELDS = ("lang", "id", "channel", "date", "title", "text", "url")


def _source_button_hash(post: dict) -> str:
    raw = json.dumps({k: post[k] for k in _SOURCE_IMMUTABLE_FIELDS},
                     ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _source_button_checked(post: dict, key: tuple[str, int], spec: tuple[str, str]) -> bool:
    """Exact known text identity and one of the two allowed source metadata states."""
    lang, post_id = key
    prior_hash, source = spec
    channel = CHANNELS[lang]["username"]
    bare = f"https://t.me/{channel}"
    return (
        type(post.get("id")) is int and post.get("id") == post_id and
        post.get("lang") == lang and post.get("channel") == channel and
        post.get("url") == f"{bare}/{post_id}" and
        _source_button_hash(post) == prior_hash and
        ((post.get("links") == [bare] and post.get("sources") == []) or
         (post.get("links") == [bare, source] and post.get("sources") == [source]))
    )


def apply_verified_source_buttons(merged: list[dict], previous: list[dict]) -> tuple[list[dict], tuple[str, ...]]:
    """Add only seven exact public source URLs; retain prior row on recrawl drift."""
    wanted = set(VERIFIED_SOURCE_BUTTONS)
    current = {}
    prior = {}
    for rows, found in ((merged, current), (previous, prior)):
        for p in rows:
            key = (p["lang"], p["id"])
            if key not in wanted:
                continue
            if key in found:
                raise ValueError("SOURCE_BUTTON_DUPLICATE_POST")
            found[key] = p
    if set(current) != wanted or set(prior) != wanted:
        raise ValueError("SOURCE_BUTTON_REQUIRED_ID_MISSING")
    candidates = {}
    holds = []
    for key, spec in VERIFIED_SOURCE_BUTTONS.items():
        old = prior[key]
        new = current[key]
        # The approved previous canonical text and source state must match.
        # Do not attach stored source evidence to changed text.
        if not _source_button_checked(old, key, spec):
            raise ValueError("SOURCE_BUTTON_PRIOR_SHA_OR_METADATA_MISMATCH")
        if not _source_button_checked(new, key, spec):
            new = old
            holds.append(f"{key[0]}:{key[1]}")
        bare = f"https://t.me/{CHANNELS[key[0]]['username']}"
        candidates[key] = dict(new, links=[bare, spec[1]], sources=[spec[1]])
    # Never mutate inputs; unrelated rows unchanged.
    return [candidates.get((p["lang"], p["id"]), p) for p in merged], tuple(holds)


def main() -> int:
    fresh = []
    stats = {}
    for lang in ("de", "en"):
        posts, st = crawl_channel(lang)
        fresh.extend(posts)
        stats[lang] = st
        print(f"{lang}: {st['text_posts']} Textbeiträge aus {st['pages']} Seiten, {st['skipped_service']} Service-Hinweise übersprungen")
    previous = load_existing()
    merged = merge(previous, fresh)
    merged, source_button_holds = apply_verified_source_buttons(merged, previous)
    if source_button_holds:
        print("SOURCE_BUTTON_RECRAWL_DRIFT_HOLD: " + ",".join(source_button_holds))
    DATA.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(TZ).isoformat(timespec="seconds"),
        "site_url": SITE_URL,
        "posts": merged,
    }
    DATA.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    POSTS_DIR.mkdir(parents=True, exist_ok=True)
    for post in merged:
        (POSTS_DIR / f"{post['lang']}-{post['id']}.html").write_text(render_post(post), encoding="utf-8")
    (ROOT / "index.html").write_text(render_index(merged), encoding="utf-8")
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")
    sitemap_urls = write_sitemap(merged)
    de_n = sum(1 for p in merged if p["lang"] == "de")
    en_n = sum(1 for p in merged if p["lang"] == "en")
    print(f"gespeichert: DE {de_n}, EN {en_n}, Seiten {de_n + en_n}, Sitemap-URLs {sitemap_urls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

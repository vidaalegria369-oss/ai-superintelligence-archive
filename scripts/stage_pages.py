#!/usr/bin/env python3
"""Build a GitHub Pages artifact from the archive's strict public allowlist.

No network calls, no credentials, no deletion. Fail before commit/deploy on
unexpected manifest, broken internal link, missing generated file or secret pattern.
"""
from __future__ import annotations

import argparse
import json
import re
import stat
import subprocess
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree import ElementTree

SITE = "https://vidaalegria369-oss.github.io/ai-superintelligence-archive"
CHANNELS = {"de": "KI_Superintelligenz", "en": "AI_Superintelligence"}
STATIC = {
    "index.html", "sitemap.xml", "robots.txt", ".nojekyll",
    "data/posts.json", "data/tools.json", "data/tool_catalog.json",
    "data/glossary.json", "data/glossary_catalog.json",
    "tools/index.html", "glossar/index.html",
}
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    re.compile(r"\b[0-9]{6,12}:[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
)
MAX_BYTES = 10 * 1024 * 1024


class GateError(ValueError):
    pass


def need(condition: bool, message: str) -> None:
    if not condition:
        raise GateError(message)


def get_file(root: Path, relative: str) -> bytes:
    parts = PurePosixPath(relative).parts
    need(bool(parts) and not relative.startswith("/") and ".." not in parts,
         "invalid relative path")
    here = root
    for segment in parts:
        here = here / segment
        info = here.lstat()
        need(not stat.S_ISLNK(info.st_mode), f"symlink refused: {relative}")
    need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
         f"not a single regular file: {relative}")
    need(info.st_size <= MAX_BYTES, f"file too large: {relative}")
    raw = here.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GateError(f"non-UTF8 public file: {relative}") from exc
    need(not any(pattern.search(text) for pattern in SECRET_PATTERNS),
         f"credential-like pattern refused: {relative}")
    return raw


def parse_json(raw: bytes, path: str) -> dict:
    def unique(pairs):
        obj = {}
        for key, val in pairs:
            need(key not in obj, f"duplicate JSON key in {path}")
            obj[key] = val
        return obj
    obj = json.loads(raw, object_pairs_hook=unique)
    need(isinstance(obj, dict), f"expected JSON object: {path}")
    return obj


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {"href", "src"} and value:
                self.urls.append(value)


def assert_internal_links(files: dict[str, bytes]) -> None:
    home = urlsplit(SITE)
    prefix = home.path.rstrip("/") + "/"
    for relative, raw in files.items():
        if not relative.endswith(".html"):
            continue
        parser = Links()
        parser.feed(raw.decode("utf-8"))
        for link in parser.urls:
            if not link or link.startswith(("#", "mailto:")):
                continue
            url = urlsplit(urljoin(SITE + "/" + relative, link))
            need(url.scheme in {"http", "https"},
                 f"unexpected link scheme in {relative}")
            if url.netloc != home.netloc:
                continue  # no network test of external links
            clean = unquote(url.path)
            need(clean == home.path or clean.startswith(prefix),
                 f"internal link escapes site: {relative}")
            path = clean[len(prefix):] if clean.startswith(prefix) else ""
            target = path + "index.html" if not path or path.endswith("/") else path
            need(target in files, f"broken internal link from {relative}: {target}")


def validated_files(root: Path) -> dict[str, bytes]:
    root = root.resolve(strict=True)
    files = {name: get_file(root, name) for name in sorted(STATIC)}
    data = parse_json(files["data/posts.json"], "data/posts.json")
    need(data.get("site_url") == SITE, "archive site_url changed")
    posts = data.get("posts")
    need(isinstance(posts, list) and bool(posts), "missing/nonempty posts list")
    ids = set()
    for post in posts:
        need(isinstance(post, dict), "invalid post")
        lang = post.get("lang")
        post_id = post.get("id")
        need(lang in CHANNELS and type(post_id) is int and post_id > 0,
             "invalid channel or message ID")
        need(post.get("channel") == CHANNELS[lang] and
             post.get("url") == f"https://t.me/{CHANNELS[lang]}/{post_id}",
             "unexpected Telegram source")
        name = f"posts/{lang}-{post_id}.html"
        need(name not in ids, "duplicate language/message ID")
        ids.add(name)
        files[name] = get_file(root, name)
    for name, key in (("data/tools.json", "tools"), ("data/tool_catalog.json", "tools"),
                      ("data/glossary.json", "terms"), ("data/glossary_catalog.json", "terms")):
        obj = parse_json(files[name], name)
        need(isinstance(obj.get(key), list) and bool(obj[key]), f"missing list: {name}")
    sitemap = files["sitemap.xml"].decode("utf-8")
    need("<!DOCTYPE" not in sitemap.upper() and "<!ENTITY" not in sitemap.upper(),
         "sitemap must contain no DTD or external entities")
    locs = [element.text for element in ElementTree.fromstring(sitemap).iter()
            if element.tag.rsplit("}", 1)[-1] == "loc"]
    expected = {SITE + "/", SITE + "/tools/", SITE + "/glossar/"}
    expected.update(SITE + "/" + name for name in ids)
    need(len(locs) == len(set(locs)) and set(locs) == expected,
         "sitemap does not exactly match the public manifest")
    need("Sitemap: " + SITE + "/sitemap.xml" in files["robots.txt"].decode("utf-8"),
         "robots.txt sitemap URL mismatch")
    index = Links()
    index.feed(files["index.html"].decode("utf-8"))
    home_targets = {urljoin(SITE + "/", ref).rstrip("/") for ref in index.urls}
    need(SITE + "/tools" in home_targets and SITE + "/glossar" in home_targets,
         "homepage lost the tool or glossary link")
    assert_internal_links(files)
    return files


def stage(root: Path, out: Path, manifest: Path | None = None) -> int:
    root = root.resolve(strict=True)
    out = out.resolve()
    need(not out.is_relative_to(root), "output must be outside repository")
    need(not out.exists(), "output directory already exists; use a fresh path")
    if manifest:
        manifest = manifest.resolve()
        need(not manifest.is_relative_to(root) and not manifest.exists(),
             "manifest must be a fresh path outside repository")
    files = validated_files(root)  # validate all bytes before writing any output
    out.mkdir(parents=True)
    for name, raw in sorted(files.items()):
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    if manifest:
        manifest.write_bytes(b"".join(name.encode("utf-8") + b"\0" for name in sorted(files)))
    return len(files)


def check_staged(root: Path, manifest: Path) -> None:
    expected = set(manifest.read_bytes().split(b"\0")) - {b""}
    names = subprocess.check_output(["git", "diff", "--cached", "--name-only",
                                     "--no-renames", "-z"], cwd=root)
    actual = set(names.split(b"\0")) - {b""}
    need(actual <= expected, "staged paths exceed public allowlist")
    deleted = subprocess.check_output(["git", "diff", "--cached", "--name-only",
                                       "--diff-filter=D", "-z"], cwd=root)
    need(not deleted, "archive deletion is not approved")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--check-staged", type=Path)
    args = parser.parse_args()
    try:
        if args.check_staged:
            need(not args.out and not args.manifest, "choose one operation")
            check_staged(args.root, args.check_staged)
            print("PASS: staged content is a subset of the validated allowlist; no deletions")
        else:
            need(args.out is not None, "--out required")
            print(f"PASS: {stage(args.root, args.out, args.manifest)} public files staged")
    except (GateError, OSError, ValueError, TypeError, ElementTree.ParseError,
            subprocess.CalledProcessError) as exc:
        # No raw file contents or matched credential emitted.
        print(f"STOP: {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Leecher de recherche BIGONE : uniquement des sources libres, gratuites,
illimitées, sans inscription (mécanismes adaptés de gpt-researcher et du
sources.py de SOCIOV1). Plusieurs AGENTS DE RECHERCHE travaillent par angle
(factuel, histoire, chiffres, contrepoids) et chaque moteur est noté dans une
BDD locale : ceux qui tombent trop souvent sont écartés automatiquement."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from html import unescape

import httpx

from . import config
from .db import db, log_event

RESULTS_RE = re.compile(
    r'<a[^>]+class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
SNIPPET_RE = re.compile(
    r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', re.S)
TAG_RE = re.compile(r"<[^>]+>")
ATOM_ENTRY_RE = re.compile(r"<entry>(.*?)</entry>", re.S)
SEARX_INSTANCES = ["https://searx.be", "https://searx.tiekoetter.com",
                   "https://paulgo.io"]

STOP = {"le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "en",
        "dans", "pour", "qui", "que", "quoi", "comment", "pourquoi", "sur",
        "au", "aux", "à", "a", "the", "of", "and", "est", "sont", "être",
        "avec", "par", "plus", "tout", "tous", "cette", "ce", "cet", "son",
        "sa", "ses", "leur", "leurs", "nous", "vous", "il", "elle", "ils"}


def _clean(text: str) -> str:
    return unescape(TAG_RE.sub("", text or "")).strip()


def _keywords(text: str) -> str:
    words = [w for w in re.findall(r"[a-zà-ÿ0-9-]{3,}", text.lower())
             if w not in STOP]
    return " ".join(words[:8])


def _domain_words(*texts: str) -> set[str]:
    out: set[str] = set()
    for t in texts:
        out |= {w for w in re.findall(r"[a-zà-ÿ0-9]{4,}", (t or "").lower())
                if w not in STOP}
    return out


def _relevant(doc: dict, domain: set[str]) -> bool:
    if not domain:
        return True
    doc_words = _domain_words(doc.get("title", ""), doc.get("body", ""))
    return len(doc_words & domain) >= 1


async def _get(http: httpx.AsyncClient, url: str, **kwargs) -> str | None:
    try:
        resp = await http.get(url, timeout=config.RESEARCH_TIMEOUT,
                              headers={"User-Agent": config.SOURCES_USER_AGENT},
                              follow_redirects=True, **kwargs)
        if resp.status_code == 200:
            return resp.text
    except Exception:  # noqa: BLE001 — la source suivante prend le relais
        pass
    return None


async def duckduckgo(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    html = await _get(http, "https://html.duckduckgo.com/html/", params={"q": query})
    if not html:
        return []
    out = []
    for match, snippet in zip(RESULTS_RE.finditer(html), SNIPPET_RE.finditer(html)):
        href, title = match.group(1), _clean(match.group(2))
        if href.startswith("//"):
            href = "https:" + href
        if "duckduckgo.com" in href or not title:
            continue
        out.append({"kind": "duckduckgo", "title": title[:200], "href": href[:400],
                    "body": _clean(snippet.group(1))[:600]})
        if len(out) >= max_results:
            break
    return out


async def wikipedia(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://fr.wikipedia.org/w/api.php",
        params={"action": "query", "list": "search", "srsearch": query,
                "srlimit": max_results, "format": "json"})
    if not data:
        return []
    out = []
    try:
        for hit in json.loads(data).get("query", {}).get("search", []):
            out.append({"kind": "wikipedia", "title": hit.get("title", "")[:200],
                        "href": f"https://fr.wikipedia.org/wiki/{hit.get('title', '').replace(' ', '_')}",
                        "body": _clean(hit.get("snippet", ""))[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def arxiv(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    xml = await _get(http, "https://export.arxiv.org/api/query",
                     params={"search_query": f"all:{query}",
                             "max_results": max_results, "sortBy": "relevance"})
    if not xml:
        return []
    out = []
    for entry in ATOM_ENTRY_RE.finditer(xml):
        block = entry.group(1)
        t = re.search(r"<title>(.*?)</title>", block, re.S)
        s = re.search(r"<summary>(.*?)</summary>", block, re.S)
        link = re.search(r'<link[^>]+href="([^"]+)"', block)
        if t and s:
            out.append({"kind": "arxiv", "title": _clean(t.group(1))[:200],
                        "href": (link.group(1) if link else "")[:400],
                        "body": _clean(s.group(1))[:600]})
    return out


async def crossref(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(http, "https://api.crossref.org/works",
                      params={"query": query, "rows": max_results})
    if not data:
        return []
    out = []
    try:
        for item in json.loads(data).get("message", {}).get("items", []):
            title = (item.get("title") or [""])[0]
            if title:
                out.append({"kind": "crossref", "title": title[:200],
                            "href": item.get("URL", "")[:400],
                            "body": ((item.get("container-title") or [""])[0])[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def searx(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    for base in SEARX_INSTANCES:
        data = await _get(http, f"{base}/search",
                          params={"q": query, "format": "json"})
        if not data:
            continue
        try:
            out = []
            for hit in json.loads(data).get("results", [])[:max_results]:
                out.append({"kind": "searx", "title": hit.get("title", "")[:200],
                            "href": hit.get("url", "")[:400],
                            "body": hit.get("content", "")[:600]})
            if out:
                return out
        except Exception:  # noqa: BLE001
            continue
    return []


FETCHERS = {"duckduckgo": duckduckgo, "wikipedia": wikipedia, "arxiv": arxiv,
            "crossref": crossref, "searx": searx}


def _engine_record(name: str, ok: bool) -> None:
    conn = db()
    col = "ok" if ok else "fail"
    stamp = "last_ok" if ok else "last_fail"
    conn.execute(
        f"INSERT INTO engines(name, {col}, {stamp}) VALUES (?, 1, ?)"
        f" ON CONFLICT(name) DO UPDATE SET {col} = {col} + 1, {stamp} = ?",
        (name, datetime.now().isoformat(timespec="seconds"),
         datetime.now().isoformat(timespec="seconds")))
    conn.commit()


def engines_actifs() -> list[str]:
    """Les moteurs qui marchent : un moteur tombé trop souvent est écarté."""
    conn = db()
    actifs = []
    for name in config.ENGINES:
        if name not in FETCHERS:
            continue
        row = conn.execute("SELECT ok, fail FROM engines WHERE name = ?",
                           (name,)).fetchone()
        if row:
            total = row["ok"] + row["fail"]
            if total >= config.ENGINE_MIN_TRIES and \
                    row["fail"] / total > config.ENGINE_FAIL_RATE:
                continue
        actifs.append(name)
    return actifs or ["duckduckgo", "wikipedia"]


def engines_view() -> list[dict]:
    rows = db().execute("SELECT * FROM engines ORDER BY name").fetchall()
    return [dict(r) for r in rows]


async def _run_engine(http: httpx.AsyncClient, name: str, query: str,
                      max_results: int) -> list[dict]:
    try:
        docs = await FETCHERS[name](http, query, max_results)
        _engine_record(name, True)
        return docs
    except Exception:  # noqa: BLE001
        _engine_record(name, False)
        return []


async def gather(mission_id: int, question: str,
                 sous_questions: list[str] | None = None) -> int:
    """Les agents de recherche par angle moissonnent tous les moteurs actifs."""
    conn = db()
    base = _keywords(question)
    sous = [q for q in (sous_questions or []) if isinstance(q, str) and q.strip()]
    queries: list[tuple[str, str]] = [(f"AGENT FACTUEL", base)]
    for label, _desc in config.RESEARCH_ANGLES:
        queries.append((f"AGENT {label.upper()}",
                        f"{base} {label}" if label != "factuel" else base))
    for i, sq in enumerate(sous[:4]):
        queries.append((f"AGENT SOUS-QUESTION {i + 1}", _keywords(sq)))
    actifs = engines_actifs()
    domain = _domain_words(question, *sous)
    async with httpx.AsyncClient() as http:
        tasks = []
        for agent, q in queries:
            if not q:
                continue
            for engine in actifs:
                tasks.append(_run_engine(http, engine, q,
                                         config.RESEARCH_MAX_PER_ENGINE))
        results = await asyncio.gather(*tasks, return_exceptions=True)
    n, dropped = 0, 0
    seen: set[str] = set()
    for res in results:
        if isinstance(res, Exception) or not res:
            continue
        for doc in res:
            url = doc.get("href", "")
            if url and url in seen:
                continue
            if not _relevant(doc, domain):
                dropped += 1
                continue
            if url:
                seen.add(url)
            conn.execute(
                "INSERT INTO sources(mission_id, kind, title, url, body)"
                " VALUES (?, ?, ?, ?, ?)",
                (mission_id, doc["kind"], doc["title"], doc["href"], doc["body"]))
            n += 1
    conn.commit()
    log_event(mission_id, "LEECHER",
              f"{n} documents pertinents ({dropped} écartés) via "
              f"{', '.join(actifs)} — {len(queries)} agents de recherche", "ok")
    return n


def retrieve(mission_id: int, title: str, limit: int = 3) -> list[dict]:
    """Retrieve-before-write : les documents les plus proches du titre."""
    words = set(re.findall(r"[a-zà-ÿ0-9]{4,}", title.lower()))
    rows = db().execute("SELECT kind, title, url, body FROM sources"
                        " WHERE mission_id = ?", (mission_id,)).fetchall()
    scored = []
    for r in rows:
        doc_words = set(re.findall(r"[a-zà-ÿ0-9]{4,}",
                                   (r["title"] + " " + r["body"]).lower()))
        overlap = len(words & doc_words)
        if overlap:
            scored.append((overlap, r))
    scored.sort(key=lambda t: -t[0])
    return [dict(r) for _, r in scored[:limit]]


def sources_for(mission_id: int, limit: int = 40) -> list[dict]:
    rows = db().execute(
        "SELECT kind, title, url FROM sources WHERE mission_id = ?"
        " AND title != '' ORDER BY kind, id", (mission_id,)).fetchall()
    out, seen = [], set()
    for r in rows:
        key = (r["url"] or r["title"]).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"kind": r["kind"], "title": r["title"][:160], "url": r["url"]})
        if len(out) >= limit:
            break
    return out

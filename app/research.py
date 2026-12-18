"""Leecher de recherche BIGONE : uniquement des sources libres, gratuites,
illimitées, sans inscription (mécanismes adaptés de gpt-researcher et du
sources.py de SOCIOV1). Plusieurs AGENTS DE RECHERCHE travaillent par angle
(factuel, histoire, chiffres, contrepoids) et chaque moteur est noté dans une
BDD locale : ceux qui tombent trop souvent sont écartés automatiquement."""
from __future__ import annotations

import asyncio
import json
import re
import time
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
    words = [w for w in re.findall(r"[a-zà-ÿ0-9-]{2,}", text.lower())
             if w not in STOP]
    return " ".join(words[:7])


def _domain_words(*texts: str) -> set[str]:
    out: set[str] = set()
    for t in texts:
        out |= {w for w in re.findall(r"[a-zà-ÿ0-9]{4,}", (t or "").lower())
                if w not in STOP}
    return out


def _relevant(doc: dict, domain: set[str], base_words: set[str]) -> bool:
    if not domain:
        return True
    title_words = _domain_words(doc.get("title", ""))
    doc_words = title_words | _domain_words(doc.get("body", ""))
    if len(doc_words & domain) >= 1:
        return True
    return len(title_words & base_words) >= 1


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
    out = []
    if html:
        for match, snippet in zip(RESULTS_RE.finditer(html),
                                  SNIPPET_RE.finditer(html)):
            href, title = match.group(1), _clean(match.group(2))
            if href.startswith("//"):
                href = "https:" + href
            if "duckduckgo.com" in href or not title:
                continue
            out.append({"kind": "duckduckgo", "title": title[:200],
                        "href": href[:400],
                        "body": _clean(snippet.group(1))[:600]})
            if len(out) >= max_results:
                break
    if out:
        return out
    lite = await _get(http, "https://lite.duckduckgo.com/lite/",
                      params={"q": query})
    if not lite:
        return []
    links = re.findall(
        r"<a[^>]+href=\"([^\"]+)\"[^>]*class=['\"]result-link['\"][^>]*>"
        r"(.*?)</a>", lite, re.S)
    snippets = re.findall(
        r"<td[^>]+class=['\"]result-snippet['\"][^>]*>(.*?)</td>", lite, re.S)
    for i, (href, title) in enumerate(links):
        if href.startswith("//"):
            href = "https:" + href
        if "uddg=" in href:
            from urllib.parse import parse_qs, urlparse
            real = parse_qs(urlparse(href).query).get("uddg")
            href = real[0] if real else href
        title = _clean(title)
        if "duckduckgo.com" in href or not title:
            continue
        out.append({"kind": "duckduckgo", "title": title[:200], "href": href[:400],
                    "body": _clean(snippets[i])[:600] if i < len(snippets) else ""})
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


async def wikipedia_en(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://en.wikipedia.org/w/api.php",
        params={"action": "query", "list": "search", "srsearch": query,
                "srlimit": max_results, "format": "json"})
    if not data:
        return []
    out = []
    try:
        for hit in json.loads(data).get("query", {}).get("search", []):
            out.append({"kind": "wikipedia_en", "title": hit.get("title", "")[:200],
                        "href": f"https://en.wikipedia.org/wiki/{hit.get('title', '').replace(' ', '_')}",
                        "body": _clean(hit.get("snippet", ""))[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


def _openalex_abstract(inv: dict) -> str:
    """Reconstruit le résumé depuis l'abstract_inverted_index d'OpenAlex."""
    if not isinstance(inv, dict):
        return ""
    pos: list[tuple[int, str]] = []
    for word, idxs in inv.items():
        pos.extend((i, word) for i in (idxs or []))
    pos.sort()
    return " ".join(w for _, w in pos)[:600]


async def openalex(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://api.openalex.org/works",
        params={"search": query, "per-page": max_results})
    if not data:
        return []
    out = []
    try:
        for w in json.loads(data).get("results", [])[:max_results]:
            title = w.get("display_name") or ""
            landing = (w.get("primary_location") or {}).get("landing_page_url") \
                or w.get("doi") or w.get("id") or ""
            year = w.get("publication_year") or ""
            cited = w.get("cited_by_count") or 0
            out.append({"kind": "openalex", "title": title[:200], "href": landing[:400],
                        "body": f"({year}, cité {cited} fois) "
                                f"{_openalex_abstract(w.get('abstract_inverted_index'))}"[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def pubmed(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
        params={"db": "pubmed", "term": query, "retmax": max_results,
                "retmode": "json"})
    if not data:
        return []
    try:
        ids = json.loads(data).get("esearchresult", {}).get("idlist", [])
    except Exception:  # noqa: BLE001
        return []
    if not ids:
        return []
    data = await _get(
        http, "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi",
        params={"db": "pubmed", "id": ",".join(ids[:max_results]),
                "retmode": "json"})
    if not data:
        return []
    out = []
    try:
        result = json.loads(data).get("result", {})
        for pid in result.get("uids", [])[:max_results]:
            item = result.get(pid, {})
            out.append({"kind": "pubmed", "title": (item.get("title") or "")[:200],
                        "href": f"https://pubmed.ncbi.nlm.nih.gov/{pid}/",
                        "body": f"{item.get('fulljournalname') or item.get('source') or ''} "
                                f"({item.get('pubdate', '')})"[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def stackexchange(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://api.stackexchange.com/2.3/search/advanced",
        params={"order": "desc", "sort": "relevance", "q": query,
                "site": "stackoverflow", "pagesize": max_results})
    if not data:
        return []
    out = []
    try:
        for item in json.loads(data).get("items", [])[:max_results]:
            out.append({"kind": "stackexchange", "title": (item.get("title") or "")[:200],
                        "href": (item.get("link") or "")[:400],
                        "body": f"score {item.get('score', 0)}, "
                                f"{item.get('answer_count', 0)} réponse(s), "
                                f"tags : {', '.join((item.get('tags') or [])[:5])}"[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def hackernews(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://hn.algolia.com/api/v1/search",
        params={"query": query, "hitsPerPage": max_results})
    if not data:
        return []
    out = []
    try:
        for h in json.loads(data).get("hits", [])[:max_results]:
            title = h.get("title") or h.get("story_title") or ""
            if not title:
                continue
            href = h.get("url") or h.get("story_url") \
                or f"https://news.ycombinator.com/item?id={h.get('objectID', '')}"
            out.append({"kind": "hackernews", "title": title[:200], "href": href[:400],
                        "body": f"{h.get('points', 0)} points, "
                                f"{h.get('num_comments', 0)} commentaires"[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def archive_org(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    data = await _get(
        http, "https://archive.org/advancedsearch.php",
        params={"q": query, "fl[]": "identifier,title,description", "rows": max_results,
                "output": "json"})
    if not data:
        return []
    out = []
    try:
        for doc in json.loads(data).get("response", {}).get("docs", [])[:max_results]:
            ident = doc.get("identifier") or ""
            if not ident:
                continue
            desc = doc.get("description") or ""
            if isinstance(desc, list):
                desc = " ".join(desc)
            out.append({"kind": "archive", "title": (doc.get("title") or ident)[:200],
                        "href": f"https://archive.org/details/{ident}"[:400],
                        "body": _clean(str(desc))[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


_GITHUB_SEM = asyncio.Semaphore(2)


async def github_search(http: httpx.AsyncClient, query: str,
                        max_results: int) -> list[dict]:
    """Recherche GitHub (dépôts et profils) — API publique sans inscription,
    ~10 requêtes/min en anonyme : on limite la concurrence."""
    async with _GITHUB_SEM:
        data = await _get(
            http, "https://api.github.com/search/repositories",
            params={"q": query, "per_page": max_results, "sort": "best-match"})
    if not data:
        return []
    out = []
    try:
        for item in json.loads(data).get("items", [])[:max_results]:
            out.append({"kind": "github", "title": (item.get("full_name") or "")[:200],
                        "href": (item.get("html_url") or "")[:400],
                        "body": f"{item.get('description') or ''} — "
                                f"langage : {item.get('language') or '?'}"
                                f" [{item.get('stargazers_count', 0)} étoiles]"
                                f" {item.get('owner', {}).get('html_url', '')}"[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def gnews(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    """Google News RSS (actualités) — libre, sans clé."""
    xml = await _get(
        http, "https://news.google.com/rss/search",
        params={"q": query, "hl": "fr", "gl": "FR", "ceid": "FR:fr"})
    if not xml:
        return []
    out = []
    for item in re.findall(r"<item>(.*?)</item>", xml, re.S)[:max_results]:
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", item, re.S)
        link = re.search(r"<link>(.*?)</link>", item, re.S)
        date = re.search(r"<pubDate>(.*?)</pubDate>", item, re.S)
        title = _clean(t.group(1)) if t else ""
        if not title:
            continue
        out.append({"kind": "gnews", "title": title[:200],
                    "href": _clean(link.group(1))[:400] if link else "",
                    "body": f"actualité publiée le {date.group(1)}" if date else ""})
    return out


async def reddit(http: httpx.AsyncClient, query: str, max_results: int) -> list[dict]:
    """Recherche Reddit (JSON public) — libre, sans inscription."""
    data = await _get(
        http, "https://www.reddit.com/search.json",
        params={"q": query, "limit": max_results, "sort": "relevance"})
    if not data:
        return []
    out = []
    try:
        for child in json.loads(data).get("data", {}).get("children", [])[:max_results]:
            d = child.get("data", {})
            out.append({"kind": "reddit",
                        "title": (d.get("title") or "")[:200],
                        "href": f"https://www.reddit.com{d.get('permalink', '')}"[:400],
                        "body": f"r/{d.get('subreddit', '?')} — {d.get('score', 0)} points :"
                                f" {_clean(str(d.get('selftext') or ''))[:400]}"[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


FETCHERS = {"duckduckgo": duckduckgo, "wikipedia": wikipedia,
            "wikipedia_en": wikipedia_en, "arxiv": arxiv, "crossref": crossref,
            "openalex": openalex, "pubmed": pubmed, "stackexchange": stackexchange,
            "hackernews": hackernews, "archive": archive_org, "searx": searx,
            "github": github_search, "gnews": gnews, "reddit": reddit}

_SEARCH_WINDOWS: dict[int, list[float]] = {}


def _clean_key_value(raw: str) -> tuple[str, str]:
    """Google CSE : « clé|cx » ; sinon (clé, '')."""
    raw = (raw or "").strip()
    if "|" in raw:
        key, cx = raw.split("|", 1)
        return key.strip(), cx.strip()
    return raw, ""


async def bing(http: httpx.AsyncClient, key_row, query: str,
               max_results: int) -> list[dict]:
    api_key, _ = _clean_key_value(key_row["api_key"])
    data = await _get(
        http, "https://api.bing.microsoft.com/v7.0/search",
        params={"q": query, "count": max_results, "mkt": "fr-FR"},
        headers={"Ocp-Apim-Subscription-Key": api_key})
    if not data:
        return []
    out = []
    try:
        for hit in json.loads(data).get("webPages", {}).get("value", [])[:max_results]:
            out.append({"kind": "bing", "title": hit.get("name", "")[:200],
                        "href": hit.get("url", "")[:400],
                        "body": hit.get("snippet", "")[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def google_cse(http: httpx.AsyncClient, key_row, query: str,
                     max_results: int) -> list[dict]:
    api_key, cx = _clean_key_value(key_row["api_key"])
    if not cx:
        raise ValueError("clé Google : format cléAPI|CX")
    data = await _get(
        http, "https://www.googleapis.com/customsearch/v1",
        params={"key": api_key, "cx": cx, "q": query, "num": max_results})
    if not data:
        return []
    out = []
    try:
        for hit in json.loads(data).get("items", [])[:max_results]:
            out.append({"kind": "google", "title": hit.get("title", "")[:200],
                        "href": hit.get("link", "")[:400],
                        "body": hit.get("snippet", "")[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def brave(http: httpx.AsyncClient, key_row, query: str,
                max_results: int) -> list[dict]:
    data = await _get(
        http, "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": max_results},
        headers={"X-Subscription-Token": (key_row["api_key"] or "").strip(),
                 "Accept": "application/json"})
    if not data:
        return []
    out = []
    try:
        for hit in json.loads(data).get("web", {}).get("results", [])[:max_results]:
            out.append({"kind": "brave", "title": hit.get("title", "")[:200],
                        "href": hit.get("url", "")[:400],
                        "body": hit.get("description", "")[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def tavily(http: httpx.AsyncClient, key_row, query: str,
                 max_results: int) -> list[dict]:
    data = await http.post(
        "https://api.tavily.com/search",
        json={"api_key": (key_row["api_key"] or "").strip(), "query": query,
              "max_results": max_results, "search_depth": "basic"},
        headers={"Content-Type": "application/json"})
    if data.status_code != 200:
        return []
    out = []
    try:
        for hit in data.json().get("results", [])[:max_results]:
            out.append({"kind": "tavily", "title": (hit.get("title") or "")[:200],
                        "href": (hit.get("url") or "")[:400],
                        "body": (hit.get("content") or "")[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


async def serper(http: httpx.AsyncClient, key_row, query: str,
                 max_results: int) -> list[dict]:
    data = await http.post(
        "https://google.serper.dev/search",
        json={"q": query, "num": max_results},
        headers={"X-API-KEY": (key_row["api_key"] or "").strip(),
                 "Content-Type": "application/json"})
    if data.status_code != 200:
        return []
    out = []
    try:
        for hit in data.json().get("organic", [])[:max_results]:
            out.append({"kind": "serper", "title": (hit.get("title") or "")[:200],
                        "href": (hit.get("link") or "")[:400],
                        "body": (hit.get("snippet") or "")[:600]})
    except Exception:  # noqa: BLE001
        pass
    return out


PROVIDER_FETCHERS = {"bing": bing, "google": google_cse, "brave": brave,
                     "tavily": tavily, "serper": serper}


def search_keys_actifs() -> list:
    return [dict(r) for r in db().execute(
        "SELECT * FROM search_keys WHERE active = 1 ORDER BY id").fetchall()]


def _search_key_available(key: dict, now: float) -> bool:
    win = _SEARCH_WINDOWS.setdefault(key["id"], [])
    key["window"] = [t for t in win if now - t < config.RPM_WINDOW_SECONDS]
    return len(key["window"]) < key["rpm_limit"]


def _search_key_stamp(key: dict, now: float) -> None:
    _SEARCH_WINDOWS.setdefault(key["id"], []).append(now)


def _record_search(mission_id: int, agent: str, query: str,
                   engine: str, n: int) -> None:
    db().execute(
        "INSERT INTO searches(mission_id, agent, query, engine, n_results)"
        " VALUES (?, ?, ?, ?, ?)",
        (mission_id, agent[:60], query[:300], engine[:40], n))
    db().commit()


async def _run_provider(http: httpx.AsyncClient, key: dict, agent: str,
                        query: str, mission_id: int) -> list[dict]:
    """Un grand moteur (Bing/Google/Brave) : RPM respecté, bascule sinon."""
    now = time.time()
    if not _search_key_available(key, now):
        _record_search(mission_id, agent, query,
                       f"{key['provider']}(rpm)", 0)
        return []
    try:
        fetch = PROVIDER_FETCHERS[key["provider"]]
        docs = await fetch(http, key, query, config.SEARCH_RESULTS_MAX)
        _search_key_stamp(key, now)
        _engine_record(key["provider"], bool(docs))
        _record_search(mission_id, agent, query, key["provider"], len(docs))
        return docs
    except Exception:  # noqa: BLE001
        _engine_record(key["provider"], False)
        _record_search(mission_id, agent, query, key["provider"], 0)
        return []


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
        _engine_record(name, bool(docs))
        return docs
    except Exception:  # noqa: BLE001
        _engine_record(name, False)
        return []


async def gather(mission_id: int, question: str,
                 sous_questions: list[str] | None = None) -> int:
    """Les agents de recherche par angle moissonnent les GRANDS moteurs
    (Bing/Google/Brave, clés admin, RPM respecté) PUIS les moteurs libres
    sans inscription ; tout est journalisé dans la table searches."""
    conn = db()
    base = _keywords(question)
    meta = ("je veux", "je voudrais", "pas un roman", "pas de roman",
            "réécrit", "reecrit", "refais", "refaire", "consigne",
            "formulation", "le nom référençant", "que voulait dire",
            "l'utilisateur")
    sous = [q for q in (sous_questions or [])
            if isinstance(q, str) and q.strip()
            and not any(m in q.lower() for m in meta)]
    queries: list[tuple[str, str]] = [(f"AGENT FACTUEL", base)]
    for label, _desc in config.RESEARCH_ANGLES:
        queries.append((f"AGENT {label.upper()}",
                        f"{base} {label}" if label != "factuel" else base))
    for i, sq in enumerate(sous[:4]):
        queries.append((f"AGENT SOUS-QUESTION {i + 1}", _keywords(sq)))
    for phrase in re.findall(r"[A-ZÀ-Þ][\wà-ÿ'’-]*(?:\s+[A-ZÀ-Þ][\wà-ÿ'’-]*)*",
                             question or ""):
        phrase = re.sub(r"[\s\"'’«»()\[\],.;:!?…]+$|^[^\wÀ-ÿ]+", "",
                        " ".join(phrase.split())).strip()
        if len(phrase.split()) >= 2 and phrase.lower() not in \
                {q.lower() for _, q in queries}:
            queries.append(("AGENT NOM EXACT", f'"{phrase.lower()}"'))
    vus: set[str] = set()
    uniques: list[tuple[str, str]] = []
    for agent, q in queries:
        cle = (agent, q.lower())
        if not q or cle in vus:
            continue
        vus.add(cle)
        uniques.append((agent, q))
    queries = uniques
    actifs = [e for e in engines_actifs()
              if e in set(config.moteurs_pour(question))]
    domain = _domain_words(question, *sous)
    base_words = set(_keywords(question).lower().split())
    providers = [k for k in search_keys_actifs()
                 if k["provider"] in PROVIDER_FETCHERS]
    log_event(mission_id, "LEECHER",
              f"Requêtes : {', '.join(q for _, q in queries)} | moteurs libres :"
              f" {', '.join(actifs)} | grands moteurs : "
              f"{', '.join(k['provider'] for k in providers) or 'aucun (clés admin)'}",
              "info")
    async with httpx.AsyncClient() as http:
        tasks = []
        for agent, q in queries:
            for i, key in enumerate(providers):
                tasks.append(_run_provider(http, dict(key, window=[]),
                                           agent, q, mission_id))
            for engine in actifs:
                tasks.append(_run_engine_logged(http, engine, agent, q,
                                                mission_id,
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
                if not _relevant(doc, domain, base_words):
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
        lus, raisons = await _enrich_bodies(http, mission_id, base)
    log_event(mission_id, "LEECHER",
              f"{n} documents pertinents ({dropped} écartés) via "
              f"{', '.join(actifs + [k['provider'] for k in providers])}"
              f" — {len(queries)} agents de recherche"
              + (f" — {lus} page(s) ouverte(s) et lue(s)", "")[not lus],
              "ok")
    if raisons:
        log_event(mission_id, "LEECHER",
                  "Pages non lues : " + " ; ".join(raisons), "warn")
    return n


async def _enrich_bodies(http: httpx.AsyncClient, mission_id: int,
                         base: str, max_pages: int = 20) -> int:
    """Ouvre les pages les plus prometteuses et remplace le snippet par le
    vrai texte : un titre + 150 caractères ne suffisent pas à un expert."""
    raisons: list[str] = []
    conn = db()
    rows = conn.execute(
        "SELECT id, url, body, title FROM sources WHERE mission_id = ?"
        " ORDER BY id", (mission_id,)).fetchall()
    mots_base = set(base.lower().split())
    cibles = [r for r in rows
              if (r["url"] or "").startswith("http")
              and len(r["body"] or "") < 500]
    cibles.sort(key=lambda r: 0 if mots_base
                & set((r["title"] or "").lower().split()) else 1)
    cibles = cibles[:max_pages]

    async def lire(r) -> int:
        raison = ""
        try:
            resp = await http.get(r["url"], timeout=config.RESEARCH_TIMEOUT,
                                  headers={"User-Agent": config.SOURCES_USER_AGENT},
                                  follow_redirects=True)
            if resp.status_code != 200:
                raison = f"HTTP {resp.status_code}"
            elif "text/html" not in resp.headers.get("content-type", ""):
                raison = f"type {resp.headers.get('content-type', '?')[:30]}"
            else:
                txt = re.sub(r"\s+", " ", _clean(resp.text))[:4000]
                if len(txt) > len(r["body"] or ""):
                    conn.execute("UPDATE sources SET body = ? WHERE id = ?",
                                 (txt, r["id"]))
                    return 1
                raison = "texte non plus long que le snippet"
        except Exception as exc:  # noqa: BLE001 — une page muette n'arrête pas les autres
            raison = f"{type(exc).__name__} {str(exc)[:80]}"
        if len(raisons) < 6:
            raisons.append(f"{r['url'][:60]} → {raison}")
        return 0

    lus = sum(await asyncio.gather(*(lire(r) for r in cibles)))
    if lus < len(cibles):
        ids = [dict(r)["id"] for r in cibles]
        marks = ",".join("?" * len(ids))
        restants = [r for r in db().execute(
            f"SELECT id, url, body, title FROM sources WHERE id IN ({marks})",
            ids).fetchall() if len(r["body"] or "") < 500]
        if restants:
            await asyncio.sleep(3)
            lus += sum(await asyncio.gather(
                *(lire(r) for r in restants[:max_pages])))
    conn.commit()
    return lus, raisons


async def _run_engine_logged(http: httpx.AsyncClient, name: str, agent: str,
                             query: str, mission_id: int,
                             max_results: int) -> list[dict]:
    docs = await _run_engine(http, name, query, max_results)
    _record_search(mission_id, agent, query, name, len(docs))
    return docs


def report_data(mission_id: int) -> dict:
    """Tout ce que la recherche a fait : requêtes, moteurs, résultats."""
    searches = [dict(r) for r in db().execute(
        "SELECT agent, query, engine, n_results FROM searches"
        " WHERE mission_id = ? ORDER BY id", (mission_id,)).fetchall()]
    sources = [dict(r) for r in db().execute(
        "SELECT kind, title, url, body FROM sources WHERE mission_id = ?"
        " ORDER BY kind, id", (mission_id,)).fetchall()]
    images = [dict(r) for r in db().execute(
        "SELECT section, prompt, artiste FROM images WHERE mission_id = ?"
        " ORDER BY id", (mission_id,)).fetchall()]
    return {"searches": searches, "sources": sources, "images": images}


def retrieve(mission_id: int, title: str, limit: int = 5,
             question: str = "") -> list[dict]:
    """Retrieve-before-write : les documents les plus proches du titre.
    Si le titre ne matche rien (titres génériques type « constat »), on
    retente avec les mots de la question : les sources trouvées par les
    agents de recherche doivent arriver jusqu'aux experts. Les documents
    dont le TITRE concentre les mots de la question (les pages exactes sur
    le sujet : profil, registre, article) sont poussés en tête."""
    for cle in (title, question):
        words = set(re.findall(r"[a-zà-ÿ0-9]{4,}", (cle or "").lower()))
        if not words:
            continue
        rows = db().execute("SELECT kind, title, url, body FROM sources"
                            " WHERE mission_id = ?", (mission_id,)).fetchall()
        scored = []
        for r in rows:
            title_words = set(re.findall(r"[a-zà-ÿ0-9]{4,}",
                                         (r["title"] or "").lower()))
            doc_words = title_words | set(re.findall(
                r"[a-zà-ÿ0-9]{4,}", (r["body"] or "").lower()))
            overlap = len(words & doc_words)
            overlap += 2 * len(words & title_words)
            if len(r["body"] or "") > 900:
                overlap += 2
            if overlap:
                scored.append((overlap, r))
        scored.sort(key=lambda t: -t[0])
        if scored:
            return [dict(r) for _, r in scored[:limit]]
    return []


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

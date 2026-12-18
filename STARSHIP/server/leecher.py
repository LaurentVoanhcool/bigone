"""STARTRECK — leecher de recherche : moteurs libres, sans clé, en parallèle
purement asynchrone. Chaque moteur publie ses compteurs en direct sur le bus
d'événements : le tableau de bord montre la flotte de recherche en action."""
from __future__ import annotations

import asyncio
import re
from html import unescape

import httpx

TAG_RE = re.compile(r"<[^>]+>")
STOP = {"le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "en",
        "dans", "pour", "qui", "que", "quoi", "comment", "pourquoi", "sur",
        "au", "aux", "à", "a", "the", "of", "and", "est", "sont", "avec",
        "par", "plus", "tout", "tous", "cette", "ce", "cet", "son", "sa",
        "ses", "leur", "leurs", "nous", "vous", "il", "elle", "ils", "je",
        "veux", "fais", "fait"}


def _net(text: str) -> str:
    return unescape(TAG_RE.sub("", text or "")).strip()


def _mots(text: str, limite: int = 7) -> str:
    mots = [m for m in re.findall(r"[a-zà-ÿ0-9-]{2,}", (text or "").lower())
            if m not in STOP]
    return " ".join(mots[:limite])


async def _get(http: httpx.AsyncClient, url: str, **kw) -> str | None:
    try:
        r = await http.get(url, timeout=12.0, follow_redirects=True,
                           headers={"User-Agent":
                                    "Mozilla/5.0 STARTRECK/1.0 recherche"},
                           **kw)
        return r.text if r.status_code == 200 else None
    except Exception:
        return None


async def duckduckgo(http, requete, max_r):
    html = await _get(http, "https://html.duckduckgo.com/html/",
                      params={"q": requete})
    out = []
    for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                         html or "", re.S):
        href, titre = m.group(1), _net(m.group(2))[:160]
        if href.startswith("//"):
            href = "https:" + href
        if "uddg=" in href:
            from urllib.parse import urlparse, parse_qs, unquote
            cible = parse_qs(urlparse(href).query).get("uddg", [""])[0]
            if cible:
                href = unquote(cible)
        if titre and href.startswith("http"):
            out.append({"moteur": "duckduckgo", "titre": titre,
                        "url": href, "texte": ""})
        if len(out) >= max_r:
            break
    return out


async def wikipedia(http, requete, max_r, langue="fr"):
    data = await _get(http, f"https://{langue}.wikipedia.org/w/api.php",
                      params={"action": "query", "list": "search",
                              "srsearch": requete, "format": "json",
                              "srlimit": max_r})
    out = []
    try:
        import json
        for r in (json.loads(data or "{}").get("query", {})
                  .get("search", [])):
            out.append({"moteur": f"wikipedia_{langue}",
                        "titre": r.get("title", ""),
                        "url": f"https://{langue}.wikipedia.org/wiki/"
                               + r.get("title", "").replace(" ", "_"),
                        "texte": _net(r.get("snippet", ""))})
    except Exception:
        pass
    return out


async def gnews(http, requete, max_r):
    xml = await _get(http, "https://news.google.com/rss/search",
                     params={"q": requete, "hl": "fr", "gl": "FR",
                             "ceid": "FR:fr"})
    out = []
    for m in re.finditer(r"<item>(.*?)</item>", xml or "", re.S):
        bloc = m.group(1)
        titre = _net(re.search(r"<title>(.*?)</title>", bloc, re.S).group(1)) \
            if re.search(r"<title>(.*?)</title>", bloc, re.S) else ""
        lien = re.search(r"<link>(.*?)</link>", bloc, re.S)
        if titre and lien:
            out.append({"moteur": "gnews", "titre": titre[:160],
                        "url": lien.group(1).strip(), "texte": ""})
        if len(out) >= max_r:
            break
    return out


async def openalex(http, requete, max_r):
    data = await _get(http, "https://api.openalex.org/works",
                      params={"search": requete, "per_page": max_r})
    out = []
    try:
        import json
        for w in (json.loads(data or "{}").get("results", [])):
            out.append({"moteur": "openalex",
                        "titre": (w.get("title") or "")[:160],
                        "url": w.get("doi") or w.get("id") or "",
                        "texte": f"({w.get('publication_year')}, cité "
                                 f"{w.get('cited_by_count', 0)} fois)"})
    except Exception:
        pass
    return out


async def archive(http, requete, max_r):
    data = await _get(http, "https://archive.org/advancedsearch.php",
                      params={"q": requete, "fl[]": ["identifier", "title"],
                              "rows": max_r, "output": "json"})
    out = []
    try:
        import json
        for d in (json.loads(data or "{}").get("response", {})
                  .get("docs", [])):
            out.append({"moteur": "archive",
                        "titre": (d.get("title") or "")[:160],
                        "url": "https://archive.org/details/"
                               + (d.get("identifier") or ""), "texte": ""})
    except Exception:
        pass
    return out


MOTEURS = {"duckduckgo": duckduckgo, "wikipedia_fr": lambda h, q, m:
           wikipedia(h, q, m, "fr"), "wikipedia_en": lambda h, q, m:
           wikipedia(h, q, m, "en"), "gnews": gnews, "openalex": openalex,
           "archive": archive}


async def moissonner(question: str, sous_questions: list[str],
                     publier) -> list[dict]:
    """La flotte de recherche : chaque moteur reçoit les requêtes du sujet
    (pas les mots de l'utilisateur), tout part en parallèle, chaque résultat
    est publié sur le bus en temps réel."""
    requetes = [_mots(question)]
    for sq in sous_questions[:3]:
        mots = _mots(sq)
        if mots and mots not in requetes:
            requetes.append(mots)
    docs: dict[str, dict] = {}
    async with httpx.AsyncClient() as http:
        taches = []
        for nom, moteur in MOTEURS.items():
            for i, requete in enumerate(requetes):
                taches.append((nom, i, moteur(http, requete, 5)))
        resultats = await asyncio.gather(
            *(t[2] for t in taches), return_exceptions=True)
        for (nom, i, _), res in zip(taches, resultats):
            n = len(res) if isinstance(res, list) else 0
            await publier({"type": "recherche", "moteur": nom,
                           "requete": requetes[i], "trouves": n})
            if isinstance(res, list):
                for d in res:
                    cle = d.get("url") or d.get("titre")
                    if cle and cle not in docs:
                        docs[cle] = d
    return list(docs.values())

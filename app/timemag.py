"""SUPER TIME MAGAZINE : l'IA se demande comment TIME aurait traité la
question et quel artiste sait la traiter, puis produit la couverture dans le
style de cet artiste avec les thèmes TIME. Images Agnes (images/generations),
masthead et lignes de couverture composés en SVG par-dessus l'image — le
texte de une est donc toujours net. Sans image générée (hors ligne), la
couverture reste livrée en SVG pur."""
from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid
from pathlib import Path

import httpx

from . import agents, config
from .db import db, log_event
from .dispatcher import dispatcher, extract_json

MAX_SECTIONS = 3
IMAGE_ROUNDS = 2
ARTISTES = {
    "science": "Katsushika Hokusai, estampe, vagues et précision",
    "guerre": "Otto Dix, gravureexpressionniste, traits durs",
    "climat": "Caspar David Friedrich, romantisme, immensité",
    "economie": "Ralph Steadman, encre nerveuse, satirique",
    "societe": "Norman Rockwell, peinture narrative américaine",
    "technologie": "Bauhaus, géométrie constructiviste",
}
DEFAULT_ARTISTE = ("Félix Vallotton, gravure bois, aplats noirs et blancs, "
                   "magazine prestige")


def _fallback(question: str) -> dict:
    cle = next((k for k in ARTISTES if k in question.lower()), "societe")
    return {
        "angle_time": f"TIME poserait la question « {question} » comme un enjeu "
                      "de société qui engage le temps long.",
        "artiste": ARTISTES[cle],
        "raison": "choix rule-based faute de réponse du directeur artistique",
        "titre_couverture": question.strip().rstrip("?")[:60] or "La question",
        "ligne_1": "L'analyse du comité UNIVERSAL",
        "ligne_2": "Enquête multi-agents",
        "prompt_couverture": (
            f"Editorial magazine cover illustration in the style of "
            f"{ARTISTES[cle]}, about: {question}. Dramatic composition, "
            "human figure facing the world, prestige magazine aesthetic, "
            "no text in the image"),
        "sections": [],
    }


async def _briefing(mission_id: int, llm) -> dict:
    camp = dict(db().execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    try:
        raw = await llm(mission_id, "DIRECTEUR ARTISTIQUE", [
            {"role": "system", "content": agents.DIRECTEUR_ARTISTIQUE.format(
                question=camp["question"],
                article=(camp["article"] or camp["question"])[:8000])}],
            max_tokens=1800, temperature=0.7)
        data = extract_json(raw)
        if isinstance(data, dict) and data.get("artiste") and data.get("prompt_couverture"):
            data.setdefault("titre_couverture", camp["question"][:60])
            data.setdefault("ligne_1", "L'analyse du comité UNIVERSAL")
            data.setdefault("ligne_2", "Enquête multi-agents")
            data.setdefault("sections", [])
            log_event(mission_id, "DIRECTEUR ARTISTIQUE",
                      f"Artiste choisi : {data['artiste']} — {data.get('angle_time', '')[:120]}",
                      "ok")
            return data
        raise ValueError("briefing inexploitable")
    except Exception as exc:  # noqa: BLE001
        log_event(mission_id, "DIRECTEUR ARTISTIQUE",
                  f"Repli rule-based : {str(exc)[:120]}", "warn")
        return _fallback(camp["question"])


async def _one_image(http: httpx.AsyncClient, key, prompt: str) -> bytes | None:
    resp = await http.post(
        f"{config.AGNES_BASE}/images/generations",
        json={"model": config.IMAGE_MODEL, "prompt": prompt[:1000],
              "n": 1, "size": "1024x1024", "response_format": "b64_json"},
        headers={"Authorization": f"Bearer {key.api_key}"})
    if resp.status_code == 429:
        await asyncio.sleep(5)
        return None
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code} : {(resp.text or '')[:150]}")
    b64 = (resp.json().get("data") or [{}])[0].get("b64_json", "")
    return base64.b64decode(b64) if b64 else None


async def _generate(mission_id: int, briefs: list[tuple[str, str]]) -> dict[str, str]:
    """briefs = [(section, prompt)] -> section -> chemin relatif."""
    keys = await dispatcher.refresh()
    if not keys:
        log_event(mission_id, "PHOTOGRAPHE",
                  "Aucune clé API : images ignorées, couverture SVG pur", "warn")
        return {}
    out_dir = Path(config.MEDIA_DIR) / "images" / f"mission{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = db()
    paths: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=120.0) as http:
        for i, (section, prompt) in enumerate(briefs):
            png = None
            for round_i in range(IMAGE_ROUNDS):
                if round_i:
                    await asyncio.sleep(config.CALL_ROUND_DELAY)
                for offset in range(len(keys)):
                    key = keys[(i + offset) % len(keys)]
                    try:
                        png = await _one_image(http, key, prompt)
                        break
                    except Exception as exc:  # noqa: BLE001 — clé suivante
                        log_event(mission_id, "PHOTOGRAPHE",
                                  f"Clé {key.label or key.key_id} échec"
                                  f" « {section} » : {str(exc)[:100]}", "warn")
                if png:
                    break
            if png:
                name = f"{section}_{int(time.time())}_{uuid.uuid4().hex[:6]}.png"
                (out_dir / name).write_bytes(png)
                rel = f"images/mission{mission_id}/{name}"
                conn.execute(
                    "INSERT INTO images(mission_id, section, path, prompt)"
                    " VALUES (?, ?, ?, ?)",
                    (mission_id, section, rel, prompt[:300]))
                conn.commit()
                paths[section] = rel
                log_event(mission_id, "PHOTOGRAPHE", f"Image « {section} » générée", "ok")
            else:
                log_event(mission_id, "PHOTOGRAPHE",
                          f"Image « {section} » indisponible", "warn")
    return paths


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _cover_svg(brief: dict, image_rel: str | None, mission_id: int) -> str:
    artiste = _esc(str(brief.get("artiste", DEFAULT_ARTISTE))[:90])
    titre = _esc(str(brief.get("titre_couverture", ""))[:70])
    l1 = _esc(str(brief.get("ligne_1", ""))[:90])
    l2 = _esc(str(brief.get("ligne_2", ""))[:90])
    if image_rel:
        image = (f'<image href="/media/{_esc(image_rel)}" x="60" y="240"'
                 f' width="1160" height="960" preserveAspectRatio="xMidYMid slice"/>'
                 f'<rect x="60" y="240" width="1160" height="960"'
                 f' fill="url(#voile)"/>')
    else:
        from . import animation
        motif = animation._motif_svg("abstrait", "#b5342a")
        image = (f'<g opacity="0.55" transform="translate(0,240)">{motif}</g>'
                 f'<rect x="60" y="240" width="1160" height="960" fill="#14171c"'
                 f' opacity="0.35"/>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="1600" viewBox="0 0 1280 1600">
<defs>
  <linearGradient id="voile" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0.5" stop-color="#14171c" stop-opacity="0"/>
    <stop offset="1" stop-color="#14171c" stop-opacity="0.75"/>
  </linearGradient>
</defs>
<rect width="1280" height="1600" fill="#f4efe4"/>
<rect x="18" y="18" width="1244" height="1564" fill="none" stroke="#b5342a" stroke-width="14"/>
<text x="640" y="165" text-anchor="middle" font-family="Georgia,serif" font-weight="bold"
  font-size="120" fill="#b5342a" letter-spacing="6">SUPER TIME</text>
<text x="640" y="215" text-anchor="middle" font-family="Georgia,serif" font-size="34"
  fill="#14171c" letter-spacing="18">M A G A Z I N E</text>
{image}
<g font-family="Georgia,serif">
  <text x="90" y="1330" font-size="74" font-weight="bold" fill="#f4efe4">{titre}</text>
  <text x="90" y="1395" font-size="36" fill="#f4efe4" opacity="0.95">{l1}</text>
  <text x="90" y="1445" font-size="36" fill="#f4efe4" opacity="0.95">{l2}</text>
  <text x="90" y="1530" font-size="26" fill="#f4efe4" opacity="0.8"
    font-style="italic">Couverture dans le style de {artiste} · Comité UNIVERSAL</text>
</g>
</svg>"""


async def build(mission_id: int, llm) -> dict:
    brief = await _briefing(mission_id, llm)
    conn = db()
    conn.execute(
        "INSERT INTO images(mission_id, section, path, prompt, artiste)"
        " VALUES (?, 'briefing', '', ?, ?)",
        (mission_id, str(brief.get("angle_time", ""))[:400],
         str(brief.get("artiste", ""))[:160]))
    conn.commit()
    briefs = [("couverture", str(brief.get("prompt_couverture", "")))]
    for s in (brief.get("sections") or [])[:MAX_SECTIONS]:
        if isinstance(s, dict) and s.get("prompt"):
            briefs.append((str(s.get("section", "section"))[:40], str(s["prompt"])))
    paths = await _generate(mission_id, briefs)
    out_dir = config.MEDIA_DIR / f"mission_{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    cover_rel = f"mission_{mission_id}/cover.svg"
    (config.MEDIA_DIR / cover_rel).write_text(
        _cover_svg(brief, paths.get("couverture"), mission_id), encoding="utf-8")
    conn.execute(
        "INSERT INTO images(mission_id, section, path, prompt, artiste)"
        " VALUES (?, 'couverture_svg', ?, '', ?)",
        (mission_id, cover_rel, str(brief.get("artiste", ""))[:160]))
    conn.commit()
    log_event(mission_id, "SUPER TIME MAGAZINE",
              f"Couverture prête ({'image IA + masthead SVG' if paths.get('couverture') else 'SVG pur, image indisponible'})",
              "ok")
    return {"brief": brief, "paths": paths, "cover_svg": cover_rel}


def for_mission(mission_id: int) -> dict[str, str]:
    rows = db().execute(
        "SELECT section, path FROM images WHERE mission_id = ? AND path != ''"
        " ORDER BY id", (mission_id,)).fetchall()
    out: dict[str, str] = {}
    for r in rows:
        out.setdefault(r["section"], r["path"])
    return out

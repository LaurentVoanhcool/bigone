"""Animation UNIVERSAL : la réponse de l'IA en diaporama SVG d'environ
10 minutes — dialogue homme/femme en français (style carnet de recherche :
question → réponse → approfondissement), voix françaises locales (edge-tts),
scènes SVG animées générées par le comité."""
from __future__ import annotations

import asyncio
import json
import re

from . import agents, config, tts
from .db import db, log_event
from .dispatcher import extract_json

SCENE_WORDS = 33
MIN_SCENES = 35
MAX_SCENES = 55
PALETTES = {
    "rouge": ("#7a1f1a", "#2a0d0b", "#f2e8dc", "#e0a458"),
    "teal": ("#0a5c5c", "#082424", "#eef6f2", "#8fd0c0"),
    "nuit": ("#1a2247", "#070a18", "#e8ecff", "#8f9bff"),
    "ocre": ("#8a5a12", "#241708", "#fbf3e4", "#e8c97a"),
}
MOTIFS = ["reseau", "ville", "nature", "science", "livre", "paix",
          "economie", "abstrait"]


def _scene_words(minutes: float = 10.0) -> int:
    return int(minutes * 150)


def _fallback_dialogue(question: str, article: str, titre: str) -> dict:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", article or question)
                 if len(s.strip()) > 30] or [question]
    scenes, i = [], 0
    while len(scenes) < MAX_SCENES and i < len(sentences):
        bloc = " ".join(sentences[i:i + 2])
        scenes.append({
            "n": len(scenes) + 1,
            "speaker": "F" if len(scenes) % 2 == 0 else "H",
            "texte": bloc[:600],
            "motif": MOTIFS[len(scenes) % len(MOTIFS)],
            "palette": list(PALETTES)[len(scenes) % len(PALETTES)],
        })
        i += 2
    if not scenes:
        scenes = [{"n": 1, "speaker": "F", "texte": question,
                   "motif": "abstrait", "palette": "rouge"}]
    return {"titre": titre or question[:120], "scenes": scenes}


def _validate(data: dict, question: str, article: str) -> dict | None:
    if not isinstance(data, dict):
        return None
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or len(scenes) < 5:
        return None
    clean = []
    for s in scenes:
        if not isinstance(s, dict):
            continue
        texte = str(s.get("texte", "")).strip()
        if not texte:
            continue
        clean.append({
            "n": len(clean) + 1,
            "speaker": "H" if str(s.get("speaker", "F")).upper().startswith("H") else "F",
            "texte": texte[:700],
            "motif": s.get("motif") if s.get("motif") in MOTIFS else "abstrait",
            "palette": s.get("palette") if s.get("palette") in PALETTES else "rouge",
        })
    if len(clean) < 5:
        return None
    return {"titre": str(data.get("titre") or question)[:160], "scenes": clean}


async def _dialogue(mission_id: int, llm) -> dict:
    camp = dict(db().execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    article = camp["article"] or camp["question"]
    words = _scene_words()
    n_scenes = max(MIN_SCENES, words // SCENE_WORDS)
    try:
        raw = await llm(mission_id, "SCÉNARISTE", [
            {"role": "system", "content": agents.DIALOGUE.format(
                question=camp["question"], article=article[:9000],
                words=words, n_scenes=n_scenes, motifs=", ".join(MOTIFS))}],
            max_tokens=3500, temperature=0.7)
        data = _validate(extract_json(raw), camp["question"], article)
        if data:
            log_event(mission_id, "SCÉNARISTE",
                      f"Dialogue : {len(data['scenes'])} scènes", "ok")
            return data
        raise ValueError("dialogue inexploitable")
    except Exception as exc:  # noqa: BLE001 — l'animation ne doit jamais bloquer
        log_event(mission_id, "SCÉNARISTE",
                  f"Repli rule-based : {str(exc)[:120]}", "warn")
        return _fallback_dialogue(camp["question"], article,
                                  camp["question"][:120])


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _wrap(text: str, width: int = 42, lines: int = 7) -> list[str]:
    mots, out, cur = text.split(), [], ""
    for m in mots:
        if len(cur) + len(m) + 1 > width:
            out.append(cur)
            cur = m
            if len(out) == lines:
                break
        else:
            cur = f"{cur} {m}".strip()
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and len(mots) > sum(len(l.split()) for l in out):
        out[-1] += "…"
    return out


def _motif_svg(motif: str, accent: str) -> str:
    a = accent
    if motif == "reseau":
        nodes = "".join(
            f'<circle cx="{60 + (i * 173) % 420}" cy="{90 + (i * 211) % 300}" r="5" fill="{a}">'
            f'<animate attributeName="opacity" values="0.3;1;0.3" dur="'
            f'{3 + i % 4}s" repeatCount="indefinite"/></circle>' for i in range(9))
        links = "".join(
            f'<line x1="{60 + (i * 173) % 420}" y1="{90 + (i * 211) % 300}"'
            f' x2="{60 + ((i + 1) * 173) % 420}" y2="{90 + ((i + 1) * 211) % 300}"'
            f' stroke="{a}" stroke-opacity="0.35"/>' for i in range(8))
        return links + nodes
    if motif == "ville":
        bars = "".join(
            f'<rect x="{120 + i * 60}" y="{520 - (i * 47) % 200}" width="34"'
            f' height="{(i * 47) % 200 + 60}" fill="{a}" opacity="0.7">'
            f'<animate attributeName="opacity" values="0.4;0.8;0.4" dur="'
            f'{4 + i % 3}s" repeatCount="indefinite"/></rect>'
            for i in range(10))
        return bars
    if motif == "nature":
        hills = (f'<path d="M0,640 Q320,520 640,600 T1280,580 V720 H0 Z" fill="{a}" opacity="0.5">'
                 f'<animate attributeName="opacity" values="0.4;0.6;0.4" dur="6s" repeatCount="indefinite"/></path>'
                 f'<circle cx="1040" cy="150" r="52" fill="{a}" opacity="0.8">'
                 f'<animate attributeName="r" values="48;56;48" dur="7s" repeatCount="indefinite"/></circle>')
        return hills
    if motif == "science":
        orbits = "".join(
            f'<ellipse cx="900" cy="300" rx="{120 + i * 45}" ry="{46 + i * 14}"'
            f' fill="none" stroke="{a}" stroke-opacity="0.5" transform="rotate({i * 32} 900 300)"/>'
            for i in range(4))
        return orbits + (f'<circle cx="900" cy="300" r="12" fill="{a}">'
                         f'<animate attributeName="r" values="10;14;10" dur="3s" repeatCount="indefinite"/></circle>')
    if motif == "livre":
        return (f'<rect x="760" y="220" width="300" height="380" fill="none" stroke="{a}"'
                f' stroke-width="4" opacity="0.7"/>'
                f'<line x1="910" y1="220" x2="910" y2="600" stroke="{a}" stroke-width="3" opacity="0.7"/>'
                f'<rect x="790" y="260" width="90" height="8" fill="{a}" opacity="0.6">'
                f'<animate attributeName="opacity" values="0.3;0.8;0.3" dur="4s" repeatCount="indefinite"/></rect>')
    if motif == "paix":
        doves = "".join(
            f'<circle cx="{200 + i * 160}" cy="{170 + (i % 3) * 60}" r="7" fill="{a}" opacity="0.8">'
            f'<animate attributeName="cy" values="{170 + (i % 3) * 60};{140 + (i % 3) * 60};'
            f'{170 + (i % 3) * 60}" dur="{5 + i}s" repeatCount="indefinite"/></circle>'
            for i in range(6))
        return (f'<path d="M0,660 Q640,560 1280,660" fill="none" stroke="{a}"'
                f' stroke-width="3" opacity="0.6"/>' + doves)
    if motif == "economie":
        pts = " ".join(f"{140 + i * 120},{520 - (i * 83) % 300}" for i in range(9))
        return (f'<polyline points="{pts}" fill="none" stroke="{a}" stroke-width="4" opacity="0.8">'
                f'<animate attributeName="stroke-opacity" values="0.5;1;0.5" dur="5s" repeatCount="indefinite"/></polyline>')
    dots = "".join(
        f'<circle cx="{(i * 197) % 1280}" cy="{(i * 131) % 720}" r="{3 + i % 5}"'
        f' fill="{a}" opacity="0.6"><animate attributeName="opacity" values="0.2;0.9;0.2"'
        f' dur="{2 + i % 5}s" repeatCount="indefinite"/></circle>' for i in range(16))
    return dots


def _scene_svg(scene: dict, total: int, question: str) -> str:
    c1, c2, ink, accent = PALETTES.get(scene["palette"], PALETTES["rouge"])
    name = "Léa" if scene["speaker"] == "F" else "Marc"
    lines = _wrap(scene["texte"])
    body = "".join(
        f'<tspan x="80" dy="{64 if i else 0}">{_esc(l)}</tspan>'
        for i, l in enumerate(lines))
    motif = _motif_svg(scene["motif"], accent)
    progress = 100.0 * (scene["n"] - 1) / max(1, total)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720">
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="{c2}"/><stop offset="1" stop-color="{c1}"/></linearGradient></defs>
<rect width="1280" height="720" fill="url(#bg)"/>
<g opacity="0.5">{motif}</g>
<rect x="0" y="0" width="1280" height="720" fill="{c2}" opacity="0.25"/>
<text x="80" y="64" fill="{accent}" font-family="Georgia,serif" font-size="22" letter-spacing="4">UNIVERSAL · ANIMATION</text>
<text x="80" y="96" fill="{ink}" opacity="0.75" font-family="Georgia,serif" font-size="20">{_esc(question[:90])}</text>
<g font-family="Georgia,serif" fill="{ink}">
  <rect x="80" y="150" width="56" height="56" rx="28" fill="{accent}"/>
  <text x="108" y="188" text-anchor="middle" font-size="26" fill="{c2}" font-weight="bold">{scene["speaker"]}</text>
  <text x="152" y="188" font-size="24" opacity="0.9">{name}</text>
  <g opacity="0">
    <animate attributeName="opacity" from="0" to="1" dur="0.8s" fill="freeze"/>
    <text x="80" y="300" font-size="38">{body}</text>
  </g>
</g>
<rect x="0" y="700" width="1280" height="20" fill="{c2}"/>
<rect x="0" y="700" width="{progress * 12.8:.0f}" height="20" fill="{accent}"/>
<text x="1200" y="688" fill="{ink}" opacity="0.6" font-family="Georgia,serif" font-size="18" text-anchor="end">{scene["n"]} / {total}</text>
</svg>"""


async def _audio(mission_id: int, scenes: list[dict], out_dir) -> int:
    sem = asyncio.Semaphore(2)
    done = 0

    async def one(scene: dict) -> None:
        nonlocal done
        async with sem:
            ok = await tts.synth(scene["texte"], scene["speaker"],
                                 out_dir / f"scene_{scene['n']:03d}.mp3")
            if ok:
                done += 1

    await asyncio.gather(*(one(s) for s in scenes))
    return done


async def build(mission_id: int, llm) -> dict | None:
    """Scénario → scènes SVG → voix → manifeste. Retourne le manifeste."""
    data = await _dialogue(mission_id, llm)
    camp = dict(db().execute("SELECT question FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    out_dir = config.MEDIA_DIR / f"mission_{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    total = len(data["scenes"])
    manifest_scenes = []
    for s in data["scenes"]:
        svg_path = out_dir / f"scene_{s['n']:03d}.svg"
        svg_path.write_text(_scene_svg(s, total, camp["question"]), encoding="utf-8")
        manifest_scenes.append({
            "n": s["n"], "speaker": s["speaker"],
            "name": "Léa" if s["speaker"] == "F" else "Marc",
            "texte": s["texte"], "motif": s["motif"], "palette": s["palette"],
            "svg": f"mission_{mission_id}/scene_{s['n']:03d}.svg",
            "audio": None,
        })
    _set_phase(mission_id, "voix française (TTS locale)")
    ok = await _audio(mission_id, data["scenes"], out_dir)
    if ok:
        for sc in manifest_scenes:
            sc["audio"] = f"mission_{mission_id}/scene_{sc['n']:03d}.mp3"
        log_event(mission_id, "TTS", f"{ok}/{total} scènes avec voix fr-FR", "ok")
    else:
        log_event(mission_id, "TTS",
                  "Aucune voix générée (hors ligne ?) : diaporama minuté sans audio",
                  "warn")
    manifest = {"titre": data["titre"], "question": camp["question"],
                "duree_cible_minutes": 10, "scenes": manifest_scenes}
    db().execute("UPDATE missions SET animation = ? WHERE id = ?",
                 (json.dumps(manifest, ensure_ascii=False), mission_id))
    db().commit()
    log_event(mission_id, "ANIMATION",
              f"Diaporama prêt : {total} scènes, {ok} avec audio", "ok")
    return manifest


def _set_phase(mission_id: int, phase: str) -> None:
    db().execute("UPDATE missions SET phase = ? WHERE id = ?",
                 (phase, mission_id))
    db().commit()


def manifest_for(mission_id: int) -> dict | None:
    row = db().execute("SELECT animation FROM missions WHERE id = ?",
                       (mission_id,)).fetchone()
    if not row or not row["animation"]:
        return None
    try:
        return json.loads(row["animation"])
    except Exception:  # noqa: BLE001
        return None

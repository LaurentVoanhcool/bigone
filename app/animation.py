"""Animation BIGONE : la réponse de l'IA en diaporama d'environ 10 minutes.
Débat Julian Assange × Éléa (esprit Steiner),, scènes SVG animées et lisibles (texte toujours
cadré sur panneau plein, taille adaptative), images IA liées au dialogue,
voix françaises locales (edge-tts), édition des textes à la demande et
export MP4 (ffmpeg) uniquement si l'utilisateur le demande."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess

from . import agents, config, imggen, tts
from .db import db, log_event
from .dispatcher import extract_json

SCENE_WORDS = 30
MIN_SCENES = 10
MAX_SCENES = 30
PALETTES = {
    "rouge": ("#7a1f1a", "#2a0d0b", "#f6efe2", "#e8a458"),
    "teal": ("#0a5c5c", "#082424", "#eef6f2", "#8fd0c0"),
    "nuit": ("#1a2247", "#070a18", "#e8ecff", "#8f9bff"),
    "ocre": ("#8a5a12", "#241708", "#fbf3e4", "#e8c97a"),
}
MOTIFS = ["reseau", "ville", "nature", "science", "livre", "paix",
          "economie", "abstrait"]
EMOJIS = {"reseau": "🕸️", "ville": "🏙️", "nature": "🌿", "science": "🔬",
          "livre": "📚", "paix": "🕊️", "economie": "📈", "abstrait": "✨"}
VOICE_STYLE = ("prestige editorial magazine illustration, dramatic lighting, "
               "rich texture, no text in the image")
DEFAULT_NAMES = {"H": "Julian", "F": "Éléa"}


def _cast(camp) -> dict | None:
    """Casting stocké pour la mission : JSON valide {H:{nom,esprit},F:{...}}."""
    try:
        raw = camp["cast"]
    except (KeyError, IndexError, TypeError):
        return None
    if not raw or raw == "IA":
        return None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    h, f = data.get("H"), data.get("F")
    if not (isinstance(h, dict) and isinstance(f, dict)):
        return None
    nom_h, nom_f = str(h.get("nom", "")).strip(), str(f.get("nom", "")).strip()
    if not nom_h or not nom_f:
        return None
    return {"H": {"nom": nom_h[:40], "esprit": str(h.get("esprit", ""))[:500]},
            "F": {"nom": nom_f[:40], "esprit": str(f.get("esprit", ""))[:500]}}


def _names(cast: dict | None) -> dict:
    return {k: (cast or {}).get(k, {}).get("nom", DEFAULT_NAMES[k])
            for k in ("H", "F")}


def _preambule(cast: dict | None, emission: str) -> str:
    blocs = []
    if emission:
        blocs.append("CONSIGNE PARTICULIÈRE DE L'UTILISATEUR SUR L'ÉMISSION "
                     "(à honorer en priorité, sauf si elle contredit les règles "
                     "de qualité) :\n" + emission.strip()[:1200])
    if cast:
        blocs.append(
            "CASTING SPÉCIAL DE CETTE ÉMISSION — il REMPLACE les deux voix par "
            "défaut JULIAN et ÉLÉA, y compris dans leur esprit :\n"
            f"- Voix H : {cast['H']['nom']} — {cast['H']['esprit']}\n"
            f"- Voix F : {cast['F']['nom']} — {cast['F']['esprit']}\n"
            "Utilise exactement ces deux noms et ces deux esprits dans tout "
            "le dialogue ; le marqueur H/F des scènes reste inchangé.")
    return "\n\n".join(blocs + [""]) if blocs else ""


async def _resolve_cast(mission_id: int, llm, question: str, article: str,
                        emission: str) -> dict | None:
    """L'IA propose le couple journaliste × experte adapté à la question."""
    try:
        raw = await llm(mission_id, "CASTING", [
            {"role": "system", "content": agents.get("CASTING").format(
                question=question, article=article[:5000],
                emission=emission.strip()[:1200] or "(aucune consigne)")}],
            max_tokens=900, temperature=0.7)
        data = extract_json(raw)
        if isinstance(data, dict) and isinstance(data.get("H"), dict) \
                and isinstance(data.get("F"), dict):
            cast = {"titre": str(data.get("titre", ""))[:160],
                    "H": {"nom": str(data["H"].get("nom", ""))[:40],
                          "esprit": str(data["H"].get("esprit", ""))[:500]},
                    "F": {"nom": str(data["F"].get("nom", ""))[:40],
                          "esprit": str(data["F"].get("esprit", ""))[:500]}}
            if cast["H"]["nom"] and cast["F"]["nom"]:
                db().execute("UPDATE missions SET \"cast\" = ? WHERE id = ?",
                             (json.dumps(cast, ensure_ascii=False), mission_id))
                db().commit()
                log_event(mission_id, "CASTING",
                          f"Couple choisi : {cast['H']['nom']} × {cast['F']['nom']}",
                          "ok")
                return cast
    except Exception as exc:  # noqa: BLE001 — repli sur le casting par défaut
        log_event(mission_id, "CASTING",
                  f"Casting IA impossible ({str(exc)[:90]}) → casting par défaut",
                  "warn")
    db().execute("UPDATE missions SET \"cast\" = NULL WHERE id = ?", (mission_id,))
    db().commit()
    return None


def _words(minutes: float = config.ANIM_MINUTES) -> int:
    return int(minutes * config.ANIM_WORDS_PER_MINUTE)


def _clean_scene(s, n: int) -> dict | None:
    if not isinstance(s, dict):
        return None
    texte = str(s.get("texte", "")).strip()
    if not texte:
        return None
    return {
        "n": n,
        "speaker": "H" if str(s.get("speaker", "F")).upper().startswith("H") else "F",
        "texte": texte[:700],
        "motif": s.get("motif") if s.get("motif") in MOTIFS else "abstrait",
        "palette": s.get("palette") if s.get("palette") in PALETTES else "rouge",
        "image": str(s.get("image", ""))[:300],
    }


def _sentences(article: str, question: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", article or question)
            if len(s.strip()) > 30] or [question]


def _fallback_dialogue(question: str, article: str, titre: str) -> dict:
    sentences = _sentences(article, question)
    scenes, i = [], 0
    while len(scenes) < MAX_SCENES and i < len(sentences):
        bloc = " ".join(sentences[i:i + 2])
        scenes.append({
            "n": len(scenes) + 1,
            "speaker": "F" if len(scenes) % 2 == 0 else "H",
            "texte": bloc[:600],
            "motif": MOTIFS[len(scenes) % len(MOTIFS)],
            "palette": list(PALETTES)[len(scenes) % len(PALETTES)],
            "image": "",
        })
        i += 2
    if not scenes:
        scenes = [{"n": 1, "speaker": "F", "texte": question,
                   "motif": "abstrait", "palette": "rouge", "image": ""}]
    return {"titre": titre or question[:120], "scenes": scenes}


def _validate(data, question: str, article: str) -> dict | None:
    if not isinstance(data, dict):
        return None
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or len(scenes) < 5:
        return None
    clean = [c for s in scenes if (c := _clean_scene(s, 0))]
    for i, c in enumerate(clean):
        c["n"] = i + 1
    if len(clean) < 5:
        return None
    return {"titre": str(data.get("titre") or question)[:160], "scenes": clean}


async def _dialogue(mission_id: int, llm) -> dict:
    """Dialogue écrit PAR LOTS de scènes : un lot qui déborde ou renvoie
    du JSON cassé ne détruit plus tout le dialogue — les lots suivants
    continuent, les manques sont complétés par l'article."""
    camp = dict(db().execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    article = camp["article_edited"] or camp["article"] or camp["question"]
    question = camp["question_claire"] or camp["question"]
    preambule = _preambule(_cast(camp), camp["emission_prompt"] or "")
    words = _words()
    n_scenes = max(MIN_SCENES, words // SCENE_WORDS)
    lot_size = config.DIALOGUE_LOT_SCENES
    scenes: list[dict] = []
    titre = ""
    echecs_consecutifs = 0
    sequenceur = agents.get("SEQUENCEUR")
    sequence = ""
    if sequenceur:
        try:
            raw = await llm(mission_id, "SÉQUENCEUR", [
                {"role": "system", "content": sequenceur.format(
                    question=question, article=article[:7000],
                    minutes=config.ANIM_MINUTES, n_scenes=n_scenes)}],
                max_tokens=2000, temperature=0.7)
            seq = extract_json(raw)
            if isinstance(seq, dict):
                sequence = json.dumps(seq, ensure_ascii=False)[:4000]
                titre = str(seq.get("titre") or "").strip()[:160]
                log_event(mission_id, "SÉQUENCEUR",
                          f"Séquencier prêt : "
                          f"{len(seq.get('mouvements') or [])} mouvement(s)",
                          "ok")
        except Exception as exc:  # noqa: BLE001 — le dialogue continue sans
            log_event(mission_id, "SÉQUENCEUR",
                      f"Séquencier indisponible ({str(exc)[:90]})"
                      " → dialogue sans partition", "warn")
    for debut in range(1, n_scenes + 1, lot_size):
        fin = min(debut + lot_size - 1, n_scenes)
        deja = "\n".join(f"{s['n']}. {s['speaker']} : {s['texte'][:110]}"
                         for s in scenes[-4:]) or "(aucune — premier lot)"
        speaker = "F" if debut % 2 == 1 else "H"
        try:
            raw = await llm(mission_id, "SCÉNARISTE", [
                {"role": "system", "content": preambule +
                 agents.get("DIALOGUE_LOT").format(
                    question=question, article=article[:7000],
                    sequence=sequence or "(aucun séquencier disponible : "
                    "avance dans un arc dramaturgique évident)",
                    minutes=config.ANIM_MINUTES, wpm=config.ANIM_WORDS_PER_MINUTE,
                    words=words, n_scenes=n_scenes, debut=debut, fin=fin,
                    lot=lot_size, deja=deja, speaker=speaker,
                    motifs=", ".join(MOTIFS))}],
                max_tokens=2600, temperature=0.85)
            data = extract_json(raw)
            lot_scenes = data.get("scenes") if isinstance(data, dict) else None
            if not isinstance(lot_scenes, list) or not lot_scenes:
                raise ValueError("lot sans scènes")
            avant = len(scenes)
            for s in lot_scenes:
                clean = _clean_scene(s, len(scenes) + 1)
                if clean:
                    scenes.append(clean)
            titre = titre or str(data.get("titre") or "").strip()[:160]
            echecs_consecutifs = 0
            log_event(mission_id, "SCÉNARISTE",
                      f"Lot scènes {debut}–{fin} : {len(scenes) - avant} scène(s)", "ok")
        except Exception as exc:  # noqa: BLE001 — le lot suivant prend le relais
            echecs_consecutifs += 1
            log_event(mission_id, "SCÉNARISTE",
                      f"Lot scènes {debut}–{fin} inexploitable"
                      f" ({str(exc)[:90]}) → le suivant continue", "warn")
            if echecs_consecutifs >= 3:
                break
    if len(scenes) < 8:
        log_event(mission_id, "SCÉNARISTE",
                  "Dialogue LLM trop maigre → repli rule-based", "warn")
        return _fallback_dialogue(question, article, titre or question[:120])
    if len(scenes) < n_scenes:
        sentences = _sentences(article, question)
        i = 0
        while len(scenes) < n_scenes and i < len(sentences):
            scenes.append({
                "n": len(scenes) + 1,
                "speaker": "F" if len(scenes) % 2 == 0 else "H",
                "texte": sentences[i][:600],
                "motif": MOTIFS[len(scenes) % len(MOTIFS)],
                "palette": list(PALETTES)[len(scenes) % len(PALETTES)],
                "image": "",
            })
            i += 1
    scenes = scenes[:MAX_SCENES]
    for i, s in enumerate(scenes):
        s["n"] = i + 1
    log_event(mission_id, "SCÉNARISTE",
              f"Dialogue complet : {len(scenes)} scènes", "ok")
    return {"titre": titre or question[:120], "scenes": scenes}


def _visuel_scene(sc: dict, question: str) -> str:
    """Le VISUEL d'une scène : la description d'image du scénariste s'il en
    a donné une, sinon une évocation symbolique de la question — JAMAIS le
    texte du dialogue (titre, intro, phrases brutes), qui produit des
    images incohérentes."""
    desc = (sc.get("image") or "").strip()
    if desc:
        return desc
    return (f"editorial illustration evoking the subject: {question[:180]}. "
            "One clear symbolic scene with a concrete subject in the "
            "foreground, full composition, no text")


async def _ai_images(mission_id: int, scenes: list[dict],
                     fmt: str = "paysage",
                     question: str = "") -> dict[int, str]:
    """Images IA liées au dialogue : de nombreuses scènes clés, en parallèle
    sur toutes les clés, style tournant parmi les presets d'artistes."""
    n = len(scenes)
    if n == 0:
        return {}
    n_images = min(n, max(config.ANIM_AI_IMAGES, n // 3))
    step = max(1, n // n_images)
    cibles = list(range(0, n, step))[:n_images]
    presets = [config.STYLE_PRESETS[k] for k in config.STYLE_PRESETS]
    hint = ("vertical 9:16 portrait composition, subject centered and tall in "
            "the frame" if fmt == "portrait" else
            "horizontal 16:9 composition")
    briefs = []
    for j, i in enumerate(cibles):
        sc = scenes[i]
        desc = _visuel_scene(sc, question)
        style = presets[j % len(presets)]
        briefs.append((f"scene{i}",
                       f"{desc}. {hint}. Composition: main subject in the UPPER HALF "
                       f"of the frame, lower third kept calm and uncluttered "
                       f"(caption text will be overlaid there). {style}. "
                       f"{config.STYLE_INSTRUCTION}"))
    if not briefs:
        return {}
    paths = await imggen.generate(mission_id, "ILLUSTRATEUR ANIMATION", briefs,
                                 subdir="anim")
    out: dict[int, str] = {}
    for key, rel in paths.items():
        try:
            out[int(key[5:])] = rel
        except ValueError:
            continue
    return out


def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _wrap(text: str, width: int, lines: int) -> list[str]:
    mots = text.split()
    out, cur = [], ""
    for m in mots:
        if len(m) > width:
            m = m[:width - 1] + "…"
        if not cur:
            cur = m
            continue
        if len(cur) + len(m) + 1 > width:
            out.append(cur)
            cur = m
            if len(out) == lines:
                break
        else:
            cur = f"{cur} {m}".strip()
    if cur and len(out) < lines:
        out.append(cur)
    if out and len(mots) > sum(len(l.split()) for l in out) \
            and not out[-1].endswith("…"):
        out[-1] = out[-1][:width - 1] + "…"
    return [l for l in out if l] or [text[:width]]


def _text_metrics(texte: str) -> tuple[int, int, int]:
    """Police, largeur de ligne et nombre de lignes adaptés à la longueur :
    jusqu'à ~660 caractères affichés sans troncature (textes ≤ 700)."""
    n = len(texte)
    if n <= 120:
        return 40, 34, 5
    if n <= 260:
        return 32, 44, 7
    if n <= 480:
        return 27, 52, 9
    return 22, 68, 11


def _motif_svg(motif: str, accent: str) -> str:
    a = accent
    drift = ('<animateTransform attributeName="transform" type="translate"'
             ' values="0 0; 8 -6; 0 0" dur="9s" repeatCount="indefinite"/>')
    if motif == "reseau":
        nodes = "".join(
            f'<circle cx="{60 + (i * 173) % 420}" cy="{90 + (i * 211) % 300}" r="5" fill="{a}">'
            f'<animate attributeName="opacity" values="0.3;1;0.3" dur="'
            f'{3 + i % 4}s" repeatCount="indefinite"/></circle>' for i in range(9))
        links = "".join(
            f'<line x1="{60 + (i * 173) % 420}" y1="{90 + (i * 211) % 300}"'
            f' x2="{60 + ((i + 1) * 173) % 420}" y2="{90 + ((i + 1) * 211) % 300}"'
            f' stroke="{a}" stroke-opacity="0.35"/>' for i in range(8))
        return f"<g>{drift}{links + nodes}</g>"
    if motif == "ville":
        bars = "".join(
            f'<rect x="{120 + i * 60}" y="{520 - (i * 47) % 200}" width="34"'
            f' height="{(i * 47) % 200 + 60}" fill="{a}" opacity="0.7">'
            f'<animate attributeName="opacity" values="0.4;0.8;0.4" dur="'
            f'{4 + i % 3}s" repeatCount="indefinite"/></rect>'
            for i in range(10))
        return f"<g>{drift}{bars}</g>"
    if motif == "nature":
        return (f'<g>{drift}'
                f'<path d="M0,640 Q320,520 640,600 T1280,580 V720 H0 Z" fill="{a}" opacity="0.5">'
                f'<animate attributeName="opacity" values="0.4;0.6;0.4" dur="6s" repeatCount="indefinite"/></path>'
                f'<circle cx="1040" cy="150" r="52" fill="{a}" opacity="0.8">'
                f'<animate attributeName="r" values="48;56;48" dur="7s" repeatCount="indefinite"/></circle></g>')
    if motif == "science":
        orbits = "".join(
            f'<ellipse cx="900" cy="300" rx="{120 + i * 45}" ry="{46 + i * 14}"'
            f' fill="none" stroke="{a}" stroke-opacity="0.5" transform="rotate({i * 32} 900 300)">'
            f'<animateTransform attributeName="transform" type="rotate"'
            f' from="{i * 32} 900 300" to="{i * 32 + 360} 900 300"'
            f' dur="{14 + i * 4}s" repeatCount="indefinite"/></ellipse>'
            for i in range(4))
        return (f'<g>{orbits}<circle cx="900" cy="300" r="12" fill="{a}">'
                f'<animate attributeName="r" values="10;14;10" dur="3s" repeatCount="indefinite"/></circle></g>')
    if motif == "livre":
        return (f'<g>{drift}'
                f'<rect x="760" y="220" width="300" height="380" fill="none" stroke="{a}"'
                f' stroke-width="4" opacity="0.7"/>'
                f'<line x1="910" y1="220" x2="910" y2="600" stroke="{a}" stroke-width="3" opacity="0.7"/>'
                f'<rect x="790" y="260" width="90" height="8" fill="{a}" opacity="0.6">'
                f'<animate attributeName="opacity" values="0.3;0.8;0.3" dur="4s" repeatCount="indefinite"/></rect></g>')
    if motif == "paix":
        doves = "".join(
            f'<circle cx="{200 + i * 160}" cy="{170 + (i % 3) * 60}" r="7" fill="{a}" opacity="0.8">'
            f'<animate attributeName="cy" values="{170 + (i % 3) * 60};{140 + (i % 3) * 60};'
            f'{170 + (i % 3) * 60}" dur="{5 + i}s" repeatCount="indefinite"/></circle>'
            for i in range(6))
        return (f'<g>{drift}<path d="M0,660 Q640,560 1280,660" fill="none" stroke="{a}"'
                f' stroke-width="3" opacity="0.6"/>{doves}</g>')
    if motif == "economie":
        pts = " ".join(f"{140 + i * 120},{520 - (i * 83) % 300}" for i in range(9))
        return (f'<g>{drift}<polyline points="{pts}" fill="none" stroke="{a}" stroke-width="4" opacity="0.8">'
                f'<animate attributeName="stroke-opacity" values="0.5;1;0.5" dur="5s" repeatCount="indefinite"/></polyline></g>')
    dots = "".join(
        f'<circle cx="{(i * 197) % 1280}" cy="{(i * 131) % 720}" r="{3 + i % 5}"'
        f' fill="{a}" opacity="0.6"><animate attributeName="opacity" values="0.2;0.9;0.2"'
        f' dur="{2 + i % 5}s" repeatCount="indefinite"/></circle>' for i in range(16))
    return f"<g>{drift}{dots}</g>"


def _scene_svg(scene: dict, total: int, question: str,
               image_rel: str | None = None, names: dict | None = None,
               fmt: str = "paysage") -> str:
    """Scène SANS texte du dialogue : l'image plein cadre + le bandeau
    question + le badge intervenant + la barre de progression. Le texte du
    dialogue s'affiche SOUS l'image, dans le lecteur HTML (il n'est plus
    incrusté dans le SVG, où il apparaissait en double avec le sous-titre)."""
    portrait = fmt == "portrait"
    w, h = (720, 1280) if portrait else (1280, 720)
    c1, c2, ink, accent = PALETTES.get(scene["palette"], PALETTES["rouge"])
    noms = names or DEFAULT_NAMES
    name = noms.get(scene["speaker"], DEFAULT_NAMES[scene["speaker"]])
    emoji = EMOJIS.get(scene["motif"], "✨")
    if image_rel:
        fond = (f'<g transform="translate({w // 2},{h // 2})">'
                f'<g><animateTransform attributeName="transform" type="scale"'
                f' from="1.03" to="1.11" dur="16s" repeatCount="indefinite"/>'
                f'<image x="{-w // 2}" y="{-h // 2}" width="{w}" height="{h}"'
                f' href="/media/{_esc(image_rel)}"'
                f' preserveAspectRatio="xMidYMid slice"/></g></g>')
        voile = (f'<defs><linearGradient id="voile-haut" x1="0" y1="0" x2="0" y2="1">'
                 f'<stop offset="0" stop-color="{c2}" stop-opacity="0.85"/>'
                 f'<stop offset="0.3" stop-color="{c2}" stop-opacity="0"/>'
                 f'</linearGradient></defs>'
                 f'<rect x="0" y="0" width="{w}" height="{h}" fill="url(#voile-haut)"/>')
    else:
        fond = f'<g opacity="0.5">{_motif_svg(scene["motif"], accent)}</g>'
        voile = ""
    halo = (f'<g opacity="0.16">'
            f'<circle cx="{int(w * 0.18)}" cy="{int(h * 0.72)}" r="{int(h * 0.09)}"'
            f' fill="{accent}">'
            f'<animate attributeName="cy" values="{int(h * 0.72)};{int(h * 0.68)};'
            f'{int(h * 0.72)}" dur="9s" repeatCount="indefinite"/></circle>'
            f'<circle cx="{int(w * 0.85)}" cy="{int(h * 0.30)}" r="{int(h * 0.06)}"'
            f' fill="{ink}">'
            f'<animate attributeName="cx" values="{int(w * 0.85)};{int(w * 0.88)};'
            f'{int(w * 0.85)}" dur="11s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0.16;0.05;0.16"'
            f' dur="11s" repeatCount="indefinite"/></circle></g>')
    progress = 100.0 * (scene["n"] - 1) / max(1, total)
    bar_w = f"{progress * w / 100:.0f}"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="{c2}"><animate attributeName="stop-color" values="{c2};{c1};{c2}" dur="12s" repeatCount="indefinite"/></stop>
<stop offset="1" stop-color="{c1}"/></linearGradient></defs>
<rect width="{w}" height="{h}" fill="url(#bg)"/>
{fond}
{halo}
{voile}
<g opacity="0">
  <animate attributeName="opacity" values="0;1" dur="0.8s" fill="freeze"/>
  <text x="{w // 2}" y="{int(h * 0.055)}" text-anchor="middle" fill="{accent}" font-family="Georgia,serif" font-size="22" letter-spacing="4">BIGONE · ANIMATION {emoji}</text>
  <text x="{w // 2}" y="{int(h * 0.085)}" text-anchor="middle" fill="{ink}" opacity="0.85" font-family="Georgia,serif" font-size="18">{_esc(question[:64] if portrait else question[:88])}</text>
</g>
<g font-family="Georgia,serif" opacity="0" transform="translate(0,14)">
  <animate attributeName="opacity" values="0;1" dur="0.6s" begin="0.2s" fill="freeze"/>
  <animateTransform attributeName="transform" type="translate" from="0,14" to="0,0" dur="0.6s" begin="0.2s" fill="freeze"/>
  <rect x="36" y="{int(h * 0.115)}" width="56" height="56" rx="28" fill="{accent}"/>
  <text x="{64}" y="{int(h * 0.115) + 38}" text-anchor="middle" font-size="26" fill="{c2}" font-weight="bold">{scene["speaker"]}</text>
  <text x="{108}" y="{int(h * 0.115) + 38}" font-size="24" fill="{ink}" opacity="0.9">{_esc(name)}</text>
</g>
<rect x="0" y="{h - 16}" width="{w}" height="16" fill="{c2}"/>
<rect x="0" y="{h - 16}" width="{bar_w}" height="16" fill="{accent}"/>
<text x="{w - 16}" y="{h - 24}" fill="{ink}" opacity="0.65" font-family="Georgia,serif" font-size="17" text-anchor="end">{scene["n"]} / {total}</text>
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


async def build(mission_id: int, llm, style_images: dict[str, str] | None = None
                ) -> dict | None:
    """Scénario → images IA des scènes clés → SVG lisibles → voix → manifeste.
    Les images de style (générées en avance pendant la production) habillent
    les scènes sans image dédiée."""
    camp = dict(db().execute("SELECT question, question_claire, article,"
                             ' article_edited, "cast", emission_prompt, options'
                             " FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    question = camp["question_claire"] or camp["question"]
    try:
        opts = json.loads(camp.get("options") or "{}")
    except Exception:  # noqa: BLE001
        opts = {}
    fmt = "portrait" if opts.get("format") == "portrait" else "paysage"
    if camp["cast"] == "IA":
        article = camp["article_edited"] or camp["article"] or question
        cast = await _resolve_cast(mission_id, llm, question, article,
                                   camp["emission_prompt"] or "")
    else:
        cast = _cast(camp)
    names = _names(cast)
    data = await _dialogue(mission_id, llm)
    out_dir = config.MEDIA_DIR / f"mission_{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    _set_export(mission_id, {"state": "none"})
    images = await _ai_images(mission_id, data["scenes"], fmt, question)
    style_pool = [p for p in (style_images or {}).values() if p]
    if style_pool:
        libres = [s["n"] for s in data["scenes"] if s["n"] not in images]
        for j, n_scene in enumerate(libres):
            images[n_scene] = style_pool[j % len(style_pool)]
        log_event(mission_id, "ANIMATION",
                  f"{len(libres)} scène(s) habillée(s) avec les images de style "
                  f"pré-générées", "ok")
    total = len(data["scenes"])
    manifest_scenes = []
    for s in data["scenes"]:
        svg_path = out_dir / f"scene_{s['n']:03d}.svg"
        svg_path.write_text(
            _scene_svg(s, total, question, images.get(s["n"]), names, fmt),
            encoding="utf-8")
        manifest_scenes.append({
            "n": s["n"], "speaker": s["speaker"],
            "name": names[s["speaker"]],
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
    manifest = {"titre": data["titre"], "question": question,
                "format": fmt,
                "duree_cible_minutes": config.ANIM_MINUTES,
                "cast": names, "scenes": manifest_scenes}
    db().execute("UPDATE missions SET animation = ? WHERE id = ?",
                 (json.dumps(manifest, ensure_ascii=False), mission_id))
    db().commit()
    log_event(mission_id, "ANIMATION",
              f"Diaporama prêt : {total} scènes, {ok} avec audio, "
              f"{len(images)} image(s) IA", "ok")
    return manifest


async def regen_scene(mission_id: int, n: int, texte: str) -> dict | None:
    """Édition d'un texte de scène : manifeste + SVG + voix regénérés."""
    manifest = manifest_for(mission_id)
    if not manifest:
        return None
    scene = next((s for s in manifest["scenes"] if s["n"] == n), None)
    if not scene or not texte.strip():
        return None
    scene["texte"] = texte.strip()[:700]
    camp = db().execute("SELECT question_claire FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    out_dir = config.MEDIA_DIR / f"mission_{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"scene_{n:03d}.svg").write_text(
        _scene_svg(scene, len(manifest["scenes"]),
                   camp["question_claire"] or "", None,
                   manifest.get("cast"), manifest.get("format", "paysage")),
        encoding="utf-8")
    audio = out_dir / f"scene_{n:03d}.mp3"
    if audio.exists():
        audio.unlink()
    if await tts.synth(scene["texte"], scene["speaker"], audio):
        scene["audio"] = f"mission_{mission_id}/scene_{n:03d}.mp3"
    db().execute("UPDATE missions SET animation = ? WHERE id = ?",
                 (json.dumps(manifest, ensure_ascii=False), mission_id))
    db().commit()
    log_event(mission_id, "ANIMATION", f"Scène {n} modifiée et re-synthétisée", "ok")
    return manifest


def _set_phase(mission_id: int, phase: str) -> None:
    db().execute("UPDATE missions SET phase = ? WHERE id = ?",
                 (phase, mission_id))
    db().commit()


def _set_export(mission_id: int, state: dict) -> None:
    db().execute("UPDATE missions SET animation_export = ? WHERE id = ?",
                 (json.dumps(state, ensure_ascii=False), mission_id))
    db().commit()


def export_state(mission_id: int) -> dict:
    row = db().execute("SELECT animation_export FROM missions WHERE id = ?",
                       (mission_id,)).fetchone()
    try:
        return json.loads(row["animation_export"] or '{"state": "none"}') if row else {"state": "none"}
    except Exception:  # noqa: BLE001
        return {"state": "none"}


def _ffmpeg() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    local = config.BASE_DIR / "ffmpeg" / "bin"
    for exe in ("ffmpeg.exe", "ffmpeg"):
        if (local / exe).exists():
            return str(local / exe)
    return None


def _ffprobe_duration(ffprobe: str, path) -> float | None:
    try:
        out = subprocess.run(
            [ffprobe, "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out) if out else None
    except Exception:  # noqa: BLE001
        return None


def _png_scene(scene: dict, total: int, question: str, out_path,
               name: str | None = None, fmt: str = "paysage") -> None:
    """Version PNG (statique) de la scène pour l'export vidéo, via Pillow.
    Contrairement au SVG du lecteur, le texte du dialogue reste incrusté
    dans le PNG : ffmpeg ne connaît pas le HTML."""
    from PIL import Image, ImageDraw, ImageFont
    portrait = fmt == "portrait"
    w, h = (720, 1280) if portrait else (1280, 720)
    c1, c2, ink, accent = PALETTES.get(scene["palette"], PALETTES["rouge"])
    img = Image.new("RGB", (w, h), c2)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        col = tuple(int(int(c2[i:i + 2], 16) * (1 - t) + int(c1[i:i + 2], 16) * t)
                    for i in (1, 3, 5))
        d.line([(0, y), (w, y)], fill=col)
    name = name or DEFAULT_NAMES[scene["speaker"]]
    texte = scene["texte"]
    size, width, lines = _text_metrics(texte)
    lignes = _wrap(texte, width, lines)
    try:
        font = ImageFont.truetype("georgia.ttf", size)
        small = ImageFont.truetype("georgia.ttf", 22)
    except Exception:  # noqa: BLE001
        font = ImageFont.load_default()
        small = font
    line_h = int(size * 1.45)
    pad = 44
    panel_h = line_h * len(lignes) + pad * 2
    panel_w = int(w * 0.875)
    panel_x = (w - panel_w) // 2
    panel_y = max(int(h * 0.30), h - panel_h - int(h * 0.08))
    d.rounded_rectangle([panel_x, panel_y, panel_x + panel_w,
                         panel_y + panel_h], radius=18, fill=c2,
                        outline=accent, width=2)
    y = panel_y + pad + int(size * 0.6)
    for l in lignes:
        tw = d.textlength(l, font=font)
        d.text((max(panel_x + 30, (w - tw) / 2), y), l, font=font, fill=ink)
        y += line_h
    badge = int(h * 0.195)
    d.ellipse([panel_x, badge, panel_x + 56, badge + 56], fill=accent)
    d.text((panel_x + 24, badge + 12), scene["speaker"], font=small, fill=c2)
    d.text((panel_x + 72, badge + 12), name, font=small, fill=ink)
    d.text((panel_x, int(h * 0.061)), "BIGONE · ANIMATION", font=small,
           fill=accent)
    d.text((panel_x, int(h * 0.106)), question[:60 if portrait else 88],
           font=small, fill=ink)
    d.rectangle([0, h - 18, w, h], fill=c2)
    d.rectangle([0, h - 18, int(w * (scene["n"] - 1) / max(1, total)), h],
                fill=accent)
    img.save(out_path)


async def export_mp4(mission_id: int) -> dict:
    """Conversion uniquement à la demande : PNG par scène + audio → MP4."""
    manifest = manifest_for(mission_id)
    if not manifest:
        return {"state": "error", "error": "aucune animation"}
    ffmpeg = _ffmpeg()
    if not ffmpeg:
        _set_export(mission_id, {"state": "error",
                                 "error": "ffmpeg absent : lance bigone.bat qui l'installe"})
        return export_state(mission_id)
    _set_export(mission_id, {"state": "pending", "done": 0,
                             "total": len(manifest["scenes"])})
    out_dir = config.MEDIA_DIR / f"mission_{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    camp = db().execute("SELECT question_claire FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    question = camp["question_claire"] or ""
    ffprobe = ffmpeg.replace("ffmpeg", "ffprobe") if "ffmpeg" in ffmpeg else None
    seg_dir = out_dir / "segments"
    seg_dir.mkdir(exist_ok=True)
    try:
        concat_lines = []
        for i, sc in enumerate(manifest["scenes"]):
            png = seg_dir / f"scene_{sc['n']:03d}.png"
            _png_scene(sc, len(manifest["scenes"]), question, png,
                       sc.get("name"), manifest.get("format", "paysage"))
            seg = seg_dir / f"seg_{sc['n']:03d}.mp4"
            cmd = [ffmpeg, "-y", "-loop", "1", "-i", str(png)]
            audio = out_dir / f"scene_{sc['n']:03d}.mp3"
            if sc.get("audio") and audio.exists():
                cmd += ["-i", str(audio)]
                dur = _ffprobe_duration(ffprobe, audio) if ffprobe else None
            else:
                cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
                dur = max(4.0, min(20.0, len(sc["texte"]) / 15.0))
            cmd += ["-c:v", "libx264", "-tune", "stillimage", "-pix_fmt",
                    "yuv420p", "-c:a", "aac", "-shortest", "-t", f"{dur:.2f}",
                    str(seg)]
            proc = await asyncio.to_thread(
                subprocess.run, cmd, capture_output=True, text=True, timeout=300)
            if proc.returncode != 0:
                raise RuntimeError(f"ffmpeg scène {sc['n']} : {proc.stderr[-200:]}")
            concat_lines.append(f"file '{seg}'")
            state = export_state(mission_id)
            state.update({"done": i + 1})
            _set_export(mission_id, state)
        lst = seg_dir / "list.txt"
        lst.write_text("\n".join(concat_lines), encoding="utf-8")
        final = out_dir / "animation.mp4"
        proc = await asyncio.to_thread(
            subprocess.run,
            [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
             "-c", "copy", str(final)],
            capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"concat : {proc.stderr[-200:]}")
        _set_export(mission_id, {"state": "done",
                                 "path": f"mission_{mission_id}/animation.mp4"})
        log_event(mission_id, "EXPORT", "MP4 exporté", "ok")
    except Exception as exc:  # noqa: BLE001
        _set_export(mission_id, {"state": "error", "error": str(exc)[:200]})
        log_event(mission_id, "EXPORT", f"Échec : {str(exc)[:150]}", "error")
    return export_state(mission_id)


def manifest_for(mission_id: int) -> dict | None:
    row = db().execute("SELECT animation FROM missions WHERE id = ?",
                       (mission_id,)).fetchone()
    if not row or not row["animation"]:
        return None
    try:
        return json.loads(row["animation"])
    except Exception:  # noqa: BLE001
        return None

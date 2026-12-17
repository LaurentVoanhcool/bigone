"""Presets de style d'images : l'admin choisit les artistes (Klimt, Schiele,
Moebius, Bilal, Wiesenfeld, Hopper, Ghibli) ; par défaut l'IA crée AU MOINS
une image dans le style de chacun d'eux pour peupler l'article et l'animation.
Les images de style ne dépendent que de la question : elles sont lancées TÔT,
en parallèle de la production des textes, pour être prêtes avant la fin."""
from __future__ import annotations

import asyncio

from . import config, imggen
from .db import db, log_event, setting, set_setting

SETTING_KEY = "style_presets"


def styles_actifs() -> list[str]:
    saved = setting(SETTING_KEY)
    if not saved:
        return list(config.STYLE_PRESETS)
    choisis = [s for s in saved.split(",") if s in config.STYLE_PRESETS]
    return choisis or list(config.STYLE_PRESETS)


def set_styles_actifs(noms: list[str]) -> None:
    valides = [n for n in config.STYLE_PRESETS if n in noms]
    set_setting(SETTING_KEY, ",".join(valides))


def view() -> list[dict]:
    actifs = styles_actifs()
    return [{"key": k, "label": config.STYLE_PRESETS[k].split(",")[0],
             "style": config.STYLE_PRESETS[k], "actif": k in actifs}
            for k in config.STYLE_PRESETS]


def _prompt_style(style: str, question: str, angle: str) -> str:
    sujet = (question or "").strip() or (angle or "").strip()
    return (f"{style}. Editorial magazine illustration that VISIBLY "
            f"ILLUSTRATES THIS EXACT SUBJECT: « {sujet} ». The scene must be "
            f"concrete and immediately recognizable as being about this "
            f"subject — its stakes, its actors, its places — never an "
            f"abstract or unrelated decoration. "
            f"{config.STYLE_INSTRUCTION}")


async def build_style_images(mission_id: int, question: str,
                             angles: list[str] | None = None) -> dict[str, str]:
    """Une image par preset actif (au moins), prompts dérivés de la question
    et des angles du plan ; tournent en parallèle sur toutes les clés."""
    actifs = styles_actifs()
    if not actifs:
        return {}
    existing = {r["section"] for r in db().execute(
        "SELECT section FROM images WHERE mission_id = ? AND section LIKE"
        " 'style_%'", (mission_id,)).fetchall()}
    angles = [a for a in (angles or []) if a and a.strip()]
    briefs = []
    for key in actifs:
        if f"style_{key}" in existing:
            continue
        briefs.append((f"style_{key}",
                       _prompt_style(config.STYLE_PRESETS[key], question, "")))
    if not briefs:
        return {}
    log_event(mission_id, "STYLE IMAGES",
              f"{len(briefs)} image(s) de style lancées en avance "
              f"({', '.join(k for k, _ in briefs)})", "ok")
    try:
        return await imggen.generate(mission_id, "STYLE IMAGES", briefs,
                                     subdir="styles")
    except Exception as exc:  # noqa: BLE001 — les images ne bloquent jamais
        log_event(mission_id, "STYLE IMAGES",
                  f"Échec (non bloquant) : {str(exc)[:150]}", "warn")
        return {}


def start_style_images(mission_id: int, question: str,
                       angles: list[str] | None = None) -> asyncio.Task:
    return asyncio.get_event_loop().create_task(
        build_style_images(mission_id, question, angles))


def style_images(mission_id: int) -> dict[str, str]:
    rows = db().execute(
        "SELECT section, path FROM images WHERE mission_id = ?"
        " AND section LIKE 'style_%' AND path != '' ORDER BY id",
        (mission_id,)).fetchall()
    return {r["section"]: r["path"] for r in rows}

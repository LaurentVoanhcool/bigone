"""Génération d'images IA partagée (Agnes images/generations, b64_json).
Génération PARALLÈLE : tous les briefs partent en même temps, chaque brief
tourne sur toutes les clés du pool (rotation, RPM individuel respecté),
échec final silencieux : une image manquante ne bloque jamais."""
from __future__ import annotations

import asyncio
import base64
import re
import time
import uuid
from pathlib import Path

import httpx

from . import config
from .db import db, log_event

IMAGE_ROUNDS = 2


def sanitize_image_prompt(prompt: str) -> str:
    """Garde-fou nudité/érotisme, gravé dans le code : appliqué à TOUT prompt
    d'image (styles, scènes, couverture), avant tout envoi au modèle. Les
    mots interdits sont retirés et l'interdiction explicite est ajoutée —
    aucune surcharge de prompt admin ne peut contourner ce filtre. Le
    prompt est tronqué AVANT l'ajout de l'interdiction : elle arrive
    toujours entière à la fin, jamais coupée par la limite de tokens."""
    texte = prompt or ""
    for mot in config.IMAGE_BANNED_WORDS:
        texte = re.sub(rf"\b{re.escape(mot)}\b", "figure habillée", texte,
                       flags=re.IGNORECASE)
    return f"{texte.strip()[:850]} — {config.IMAGE_NUDITY_BAN}"


async def one_image(http: httpx.AsyncClient, key, prompt: str) -> bytes | None:
    resp = await http.post(
        f"{config.AGNES_BASE}/images/generations",
        json={"model": config.IMAGE_MODEL,
              "prompt": sanitize_image_prompt(prompt),
              "n": 1, "size": "1024x1024", "response_format": "b64_json"},
        headers={"Authorization": f"Bearer {key.api_key}"})
    if resp.status_code == 429:
        await asyncio.sleep(5)
        return None
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code} : {(resp.text or '')[:150]}")
    b64 = (resp.json().get("data") or [{}])[0].get("b64_json", "")
    return base64.b64decode(b64) if b64 else None


async def _one_brief(mission_id: int, who: str, http: httpx.AsyncClient,
                     keys: list, idx: int, name: str, prompt: str,
                     out_dir: Path) -> tuple[str, str] | None:
    png = None
    for round_i in range(IMAGE_ROUNDS):
        if round_i:
            await asyncio.sleep(config.CALL_ROUND_DELAY)
        for offset in range(len(keys)):
            key = keys[(idx + offset) % len(keys)]
            now = time.time()
            if not hasattr(key, "img_window"):
                key.img_window = []
            key.img_window = [t for t in key.img_window
                              if now - t < config.RPM_WINDOW_SECONDS]
            if len(key.img_window) >= config.IMG_RPM_PER_KEY:
                continue
            key.img_window.append(now)
            try:
                png = await one_image(http, key, prompt)
                if png:
                    break
            except Exception as exc:  # noqa: BLE001 — clé suivante
                log_event(mission_id, who,
                          f"Clé {key.label or key.key_id} échec"
                          f" « {name} » : {str(exc)[:100]}", "warn")
        if png:
            break
    if not png:
        log_event(mission_id, who, f"Image « {name} » indisponible", "warn")
        return None
    fname = f"{idx}_{int(time.time())}_{uuid.uuid4().hex[:6]}.png"
    (out_dir / fname).write_bytes(png)
    rel = out_dir.relative_to(config.MEDIA_DIR).as_posix() + f"/{fname}"
    conn = db()
    conn.execute(
        "INSERT INTO images(mission_id, section, path, prompt)"
        " VALUES (?, ?, ?, ?)", (mission_id, name[:40], rel, prompt[:300]))
    conn.commit()
    log_event(mission_id, who, f"Image « {name} » générée", "ok")
    return name, rel


async def generate(mission_id: int, who: str, briefs: list[tuple[str, str]],
                   subdir: str = "images") -> dict[str, str]:
    """briefs = [(clé, prompt)] -> clé -> chemin relatif sous /media/.
    Tous les briefs sont générés EN PARALLÈLE, chacune des clés du pool
    peut servir simultanément (dans la limite de son RPM)."""
    keys = await dispatcher_keys()
    if not keys:
        log_event(mission_id, who,
                  "Aucune clé API : images ignorées (non bloquant)", "warn")
        return {}
    if not briefs:
        return {}
    out_dir = Path(config.MEDIA_DIR) / subdir / f"mission{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for key in keys:
        if not hasattr(key, "window"):
            key.window = []
    sem = asyncio.Semaphore(max(2, len(keys) * config.IMG_CONCURRENCY_FACTOR))
    async with httpx.AsyncClient(timeout=config.REQUEST_TIMEOUT) as http:

        async def bounded(i: int, name: str, prompt: str):
            async with sem:
                return await _one_brief(mission_id, who, http, keys, i, name,
                                        prompt, out_dir)

        results = await asyncio.gather(
            *(bounded(i, name, prompt) for i, (name, prompt) in enumerate(briefs)),
            return_exceptions=True)
    paths: dict[str, str] = {}
    for r in results:
        if isinstance(r, Exception):
            log_event(mission_id, who,
                      f"Image en échec (non bloquant) : {str(r)[:120]}", "warn")
        elif isinstance(r, tuple):
            paths[r[0]] = r[1]
    return paths


async def dispatcher_keys() -> list:
    from .dispatcher import dispatcher
    return await dispatcher.refresh()

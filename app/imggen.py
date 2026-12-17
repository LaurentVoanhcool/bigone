"""Génération d'images IA partagée (Agnes images/generations, b64_json).
Rotation des clés multi-key, rounds de retry, échec final silencieux :
une image manquante ne bloque jamais."""
from __future__ import annotations

import asyncio
import base64
import time
import uuid
from pathlib import Path

import httpx

from . import config
from .db import db, log_event

IMAGE_ROUNDS = 2


async def one_image(http: httpx.AsyncClient, key, prompt: str) -> bytes | None:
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


async def generate(mission_id: int, who: str, briefs: list[tuple[str, str]],
                   subdir: str = "images") -> dict[str, str]:
    """briefs = [(clé, prompt)] -> clé -> chemin relatif sous /media/."""
    keys = await dispatcher_keys()
    if not keys:
        log_event(mission_id, who,
                  "Aucune clé API : images ignorées (non bloquant)", "warn")
        return {}
    out_dir = Path(config.MEDIA_DIR) / subdir / f"mission{mission_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = db()
    paths: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=120.0) as http:
        for i, (name, prompt) in enumerate(briefs):
            png = None
            for round_i in range(IMAGE_ROUNDS):
                if round_i:
                    await asyncio.sleep(config.CALL_ROUND_DELAY)
                for offset in range(len(keys)):
                    key = keys[(i + offset) % len(keys)]
                    try:
                        png = await one_image(http, key, prompt)
                        break
                    except Exception as exc:  # noqa: BLE001 — clé suivante
                        log_event(mission_id, who,
                                  f"Clé {key.label or key.key_id} échec"
                                  f" « {name} » : {str(exc)[:100]}", "warn")
                if png:
                    break
            if png:
                fname = f"{i}_{int(time.time())}_{uuid.uuid4().hex[:6]}.png"
                (out_dir / fname).write_bytes(png)
                rel = f"{subdir}/mission{mission_id}/{fname}"
                conn.execute(
                    "INSERT INTO images(mission_id, section, path, prompt)"
                    " VALUES (?, ?, ?, ?)",
                    (mission_id, name[:40], rel, prompt[:300]))
                conn.commit()
                paths[name] = rel
                log_event(mission_id, who, f"Image « {name} » générée", "ok")
            else:
                log_event(mission_id, who, f"Image « {name} » indisponible", "warn")
    return paths


async def dispatcher_keys() -> list:
    from .dispatcher import dispatcher
    return await dispatcher.refresh()

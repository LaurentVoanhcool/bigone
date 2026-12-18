"""STARTRECK — serveur : HUD futuriste + SSE temps réel + API missions.
Lancement : uvicorn server.main:app (depuis le dossier STARTRECK)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from . import fleet, maitre

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="STARTRECK")

MISSIONS: dict[int, maitre.Mission] = {}
TACHES: dict[int, asyncio.Task] = {}
_COMPTEUR = 0


class Bus:
    """Bus d'événements : un flux SSE par client, un journal partagé."""

    def __init__(self) -> None:
        self.abonnes: set[asyncio.Queue] = set()
        self.journal: list[dict] = []

    async def publier(self, ev: dict) -> None:
        self.journal.append(ev)
        self.journal = self.journal[-600:]
        for q in list(self.abonnes):
            await q.put(ev)

    async def flux(self):
        q: asyncio.Queue = asyncio.Queue()
        self.abonnes.add(q)
        try:
            for ev in self.journal[-80:]:
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            while True:
                ev = await q.get()
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        finally:
            self.abonnes.discard(q)


BUS = Bus()
MAITRE = maitre.Maitre(BUS)


class DemandeMission(BaseModel):
    question: str


@app.on_event("startup")
async def demarrage() -> None:
    n = fleet.FLOTTE.charger()
    await BUS.publier({"type": "systeme",
                       "texte": f"STARTRECK en ligne — {n} clé(s) API "
                       + ("détectée(s), production réelle"
                          if n else "absente : MODE DÉMO"),
                       "cles": n})


@app.get("/", response_class=HTMLResponse)
async def hud() -> HTMLResponse:
    return (WEB / "index.html").read_text(encoding="utf-8")


@app.get("/hud.js")
async def hud_js() -> HTMLResponse:
    return HTMLResponse((WEB / "hud.js").read_text(encoding="utf-8"),
                        media_type="application/javascript")


@app.get("/hud.css")
async def hud_css() -> HTMLResponse:
    return HTMLResponse((WEB / "hud.css").read_text(encoding="utf-8"),
                        media_type="text/css")


@app.get("/api/events")
async def events() -> StreamingResponse:
    return StreamingResponse(BUS.flux(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@app.get("/api/journal")
async def journal() -> JSONResponse:
    return JSONResponse(BUS.journal[-200:])


@app.get("/api/flotte")
async def flotte() -> JSONResponse:
    return JSONResponse({"cles": fleet.FLOTTE.stats(),
                         "demo": not fleet.FLOTTE.cles})


@app.post("/api/mission")
async def creer_mission(d: DemandeMission) -> JSONResponse:
    global _COMPTEUR
    if not d.question.strip():
        return JSONResponse({"erreur": "question vide"}, status_code=400)
    _COMPTEUR += 1
    mid = _COMPTEUR
    mission = maitre.Mission(mid, d.question.strip(), demo=False)
    MISSIONS[mid] = mission
    await BUS.publier({"type": "mission", "mission": mid,
                       "question": mission.question,
                       "contrat": mission.contrat})
    TACHES[mid] = asyncio.create_task(MAITRE.lancer(mission))
    return JSONResponse({"mission": mid, "contrat": mission.contrat,
                         "demo": not fleet.FLOTTE.cles})


@app.get("/api/mission/{mid}")
async def etat_mission(mid: int) -> JSONResponse:
    mission = MISSIONS.get(mid)
    if not mission:
        return JSONResponse({"erreur": "mission inconnue"}, status_code=404)
    return JSONResponse({
        "id": mid, "question": mission.question, "statut": mission.statut,
        "phase": mission.phase, "contrat": mission.contrat,
        "plan": mission.plan, "sections": [
            {"n": s["n"], "titre": s["titre"], "agent": s["agent"],
             "mots": s["mots"], "score": s.get("score")}
            for s in mission.sections],
        "article": mission.article, "charts": mission.charts})

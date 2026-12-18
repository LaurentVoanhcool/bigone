"""STARTRECK — serveur (production réelle) : HUD futuriste + SSE temps réel
+ API missions + armement de la flotte à chaud (clés collées dans le HUD)
+ archive des missions (lister, voir, modifier, supprimer, relancer) +
manifest d'animation + service des images Agnes. Lancement :
uvicorn server.main:app (depuis le dossier STARTRECK)."""
from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import fleet, maitre, scenes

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
        self.journal = self.journal[-800:]
        for q in list(self.abonnes):
            await q.put(ev)

    async def flux(self):
        q: asyncio.Queue = asyncio.Queue()
        self.abonnes.add(q)
        try:
            for ev in self.journal[-120:]:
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


class ColleCles(BaseModel):
    texte: str


class ModifieQuestion(BaseModel):
    question: str


@app.on_event("startup")
async def demarrage() -> None:
    n = fleet.FLOTTE.charger()
    if n:
        origine = fleet.FLOTTE.origine or "cles.json ou environnement"
        await BUS.publier({"type": "systeme",
                           "texte": f"STARTRECK armé — {n} clé(s) API "
                           f"détectée(s) ({origine}). Production réelle.",
                           "cles": n})
    else:
        await BUS.publier({"type": "alerte",
                           "texte": "Aucune clé API : colle tes clés dans "
                           "le champ « Clés API » du HUD (à droite), ou "
                           "remplis cles.json."})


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


app.mount("/media", StaticFiles(directory=str(fleet.MEDIA), check_dir=False),
          name="media")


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
                         "armee": bool(fleet.FLOTTE.cles),
                         "origine": fleet.FLOTTE.origine,
                         "chemins": [str(p) for p in
                                     fleet.FLOTTE.chemins_cles()[:3]]})


@app.post("/api/cles")
async def coller_cles(d: ColleCles) -> JSONResponse:
    n = fleet.FLOTTE.armer_texte(d.texte)
    if not n:
        return JSONResponse({"erreur": "aucune clé valide trouvée (il faut "
                             "au moins une clé sk-…)"}, status_code=400)
    await BUS.publier({"type": "systeme",
                       "texte": f"Flotte armée à chaud — {n} clé(s) collée(s) "
                       "dans le HUD et sauvegardée(s).",
                       "cles": n})
    return JSONResponse({"cles": n, "stats": fleet.FLOTTE.stats(),
                         "armee": True})


# ————— archive des missions —————
@app.get("/api/historique")
async def historique() -> JSONResponse:
    entrees = maitre.charger_archive()
    return JSONResponse([{"id": e["id"], "question": e["question"],
                          "date": e.get("date"), "statut": e.get("statut"),
                          "titre": e.get("titre", "")}
                         for e in sorted(entrees,
                                         key=lambda x: x["id"],
                                         reverse=True)])


@app.get("/api/historique/{mid}")
async def historique_detail(mid: int) -> JSONResponse:
    for e in maitre.charger_archive():
        if e.get("id") == mid:
            return JSONResponse(e)
    return JSONResponse({"erreur": "mission inconnue dans l'archive"},
                        status_code=404)


@app.put("/api/historique/{mid}")
async def historique_modifier(mid: int, d: ModifieQuestion) -> JSONResponse:
    entrees = maitre.charger_archive()
    for e in entrees:
        if e.get("id") == mid:
            if d.question.strip():
                e["question"] = d.question.strip()
            maitre.sauver_archive(entrees)
            return JSONResponse({"ok": True, "question": e["question"]})
    return JSONResponse({"erreur": "mission inconnue"}, status_code=404)


@app.delete("/api/historique/{mid}")
async def historique_supprimer(mid: int) -> JSONResponse:
    entrees = maitre.charger_archive()
    reste = [e for e in entrees if e.get("id") != mid]
    if len(reste) == len(entrees):
        return JSONResponse({"erreur": "mission inconnue"}, status_code=404)
    maitre.sauver_archive(reste)
    MISSIONS.pop(mid, None)
    return JSONResponse({"ok": True, "restantes": len(reste)})


@app.post("/api/historique/{mid}/relancer")
async def historique_relancer(mid: int) -> JSONResponse:
    question = ""
    for e in maitre.charger_archive():
        if e.get("id") == mid:
            question = e.get("question", "")
    if not question.strip():
        return JSONResponse({"erreur": "mission inconnue ou question vide"},
                            status_code=404)
    return await creer_mission(DemandeMission(question=question))


# ————— missions —————
@app.get("/api/decor/{type_}/{palette}")
async def decor(type_: str, palette: str) -> HTMLResponse:
    """Le décor SVG cinématique animé d'une scène (mis en cache) — le fond
    vivant du film : cosmos, océan, montagne, ville, abstrait."""
    return HTMLResponse(scenes.decor_svg(type_, palette), media_type="image/svg+xml")


@app.post("/api/mission")
async def creer_mission(d: DemandeMission) -> JSONResponse:
    global _COMPTEUR
    if not d.question.strip():
        return JSONResponse({"erreur": "question vide"}, status_code=400)
    if not fleet.FLOTTE.cles:
        return JSONResponse({"erreur": "aucune clé API armée : colle tes "
                             "clés dans le champ « Clés API » du HUD, ou "
                             "remplis cles.json"}, status_code=503)
    _COMPTEUR += 1
    mid = _COMPTEUR
    mission = maitre.Mission(mid, d.question.strip())
    MISSIONS[mid] = mission
    await BUS.publier({"type": "mission", "mission": mid,
                       "question": mission.question,
                       "contrat": mission.contrat})
    TACHES[mid] = asyncio.create_task(MAITRE.lancer(mission))
    return JSONResponse({"mission": mid, "contrat": mission.contrat})


def _etat(mission: maitre.Mission) -> dict:
    return {
        "id": mission.id, "question": mission.question,
        "statut": mission.statut, "phase": mission.phase,
        "contrat": mission.contrat, "plan": mission.plan,
        "images": mission.images, "manifest": mission.manifest,
        "sections": [
            {"n": s["n"], "titre": s["titre"], "agent": s["agent"],
             "mots": s["mots"], "score": s.get("score")}
            for s in mission.sections],
        "article": mission.article, "charts": mission.charts}


@app.get("/api/mission/{mid}")
async def etat_mission(mid: int) -> JSONResponse:
    mission = MISSIONS.get(mid)
    if mission:
        return JSONResponse(_etat(mission))
    for e in maitre.charger_archive():
        if e.get("id") == mid:
            return JSONResponse({**e, "phase": "", "plan": {},
                                 "sections": []})
    return JSONResponse({"erreur": "mission inconnue"}, status_code=404)


@app.on_event("shutdown")
async def arret() -> None:
    if fleet.FLOTTE.client and not fleet.FLOTTE.client.is_closed:
        with contextlib.suppress(Exception):
            await fleet.FLOTTE.client.aclose()

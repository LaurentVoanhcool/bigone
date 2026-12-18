"""STARTRECK — le MAÎTRE (production réelle) : contrat de livrable, plan,
recherche parallèle, fan-out des experts synchronisé sur la flotte,
comité de lecture avec réécriture des sections faibles, illustration Agnes
(couverture + scènes), graphiques à vraies données. Chaque action publie
un événement et une réplique TTS."""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

from . import agents, fleet, leecher

MOTIFS = [
    ("oeuvre", "roman", ["roman", "polar", "thriller", "nouvelle", "conte",
                         "fiction", "récit", "scénario"]),
    ("oeuvre", "poème", ["poème", "poésie", "poesie", "haïku"]),
    ("oeuvre", "chanson", ["chanson", "paroles de", "texte de chanson"]),
    ("code", "code source", ["code source", "code ", "programme", "script",
                             "application", "app ", "site web", "site vitrine",
                             "landing page", "jeu ", "api "]),
    ("document", "manuel stratégique", ["manuel stratégique", "playbook",
                                        "texte stratégique", "document "
                                        "stratégique", "stratégie complète",
                                        "stratégie d"]),
    ("document", "agenda opérationnel", ["agenda", "planning", "rétroplanning",
                                         "calendrier de campagne"]),
    ("document", "étude", ["étude de marché", "etude de marche",
                           "business plan", "étude "]),
    ("document", "article de presse", ["article de presse", "article de "
                                       "journal"]),
    ("document", "manuel", ["manuel", "guide ", "mode d'emploi", "protocole"]),
    ("document", "article de fond", ["article", "essai", "analyse",
                                     "enquête", "enquete"]),
]
STYLES = [
    "editorial magazine illustration, dramatic lighting, rich texture",
    "Aron Wiesenfeld style, cinematic narrative painting, muted realism",
    "Edward Hopper style, stark light and shadow, quiet melancholy",
    "Moebius style, ligne claire, vast surreal composition",
    "Enki Bilal style, chalky gritty textures, steel-blue palette",
]


def contrat_de(question: str) -> dict:
    q = " " + (question or "").lower() + " "
    for kind, type_, mots in MOTIFS:
        for mot in mots:
            if mot in q:
                return {"kind": kind, "type": type_, "formulation": mot.strip()}
    return {"kind": "document", "type": "article de fond", "formulation": ""}


def contrat_texte(contrat: dict) -> str:
    if contrat.get("formulation"):
        return (f"un {contrat['type']} ({contrat['kind']}) — exigé par la "
                f"formulation « {contrat['formulation']} »")
    return f"un {contrat['type']} ({contrat['kind']})"


class Mission:
    def __init__(self, mid: int, question: str):
        self.id = mid
        self.question = question
        self.contrat = contrat_de(question)
        self.plan: dict = {}
        self.docs: list[dict] = []
        self.sections: list[dict] = []
        self.article: str = ""
        self.charts: list[dict] = []
        self.images: list[str] = []
        self.statut = "en attente"
        self.phase = ""
        self.t0 = time.monotonic()


class Maitre:
    def __init__(self, bus):
        self.bus = bus

    async def _publier(self, mission: Mission, ev: dict) -> None:
        ev.setdefault("mission", mission.id)
        ev.setdefault("t", round(time.monotonic() - mission.t0, 1))
        await self.bus.publier(ev)

    async def _dire(self, mission: Mission, phrase: str, agent: str,
                    type_: str = "info") -> None:
        await self._publier(mission, {"type": type_, "agent": agent,
                                      "texte": phrase})
        await self._publier(mission, {"type": "tts", "texte": phrase})

    async def _llm(self, mission: Mission, prompt: str, max_tokens: int = 2400,
                   temperature: float = 0.7):
        reponse = await fleet.FLOTTE.call(
            [{"role": "user", "content": prompt}], max_tokens, temperature)
        await self._publier(mission, {"type": "flotte",
                                      "cles": fleet.FLOTTE.stats()})
        return fleet.extraire_json(reponse), reponse

    # ————— phase 1 : plan —————
    async def planifier(self, mission: Mission) -> None:
        mission.phase = "plan"
        mission.statut = "plan"
        contrat = contrat_texte(mission.contrat)
        await self._dire(mission,
                         f"Livrable verrouillé : {contrat}. Je compose le "
                         "plan et j'arme la flotte.", "MAÎTRE")
        data, _ = await self._llm(mission, agents.MAITRE.format(
            question=mission.question, contrat=contrat))
        if not isinstance(data, dict) or not data.get("plan"):
            data, _ = await self._llm(mission, agents.MAITRE.format(
                question=mission.question, contrat=contrat) +
                "\nRAPPEL ABSOLU : JSON brut uniquement.", 2400, 0.3)
        if not isinstance(data, dict) or not data.get("plan"):
            data = self._plan_secours(mission)
        mission.plan = data
        await self._publier(mission, {"type": "plan", "plan": mission.plan,
                                      "contrat": mission.contrat})
        await self._dire(mission,
                         f"Plan prêt : {len(mission.plan['plan'])} sections, "
                         f"{len(mission.plan.get('agents', []))} experts. "
                         "La recherche démarre.", "MAÎTRE")

    def _plan_secours(self, mission: Mission) -> dict:
        titres = agents.PLAN_SECOURS
        return {"maitre": "MAÎTRE DE FLOTTE",
                "type_contenu": mission.contrat["type"],
                "public": "l'équipe qui exécute",
                "strategie": "plan produit de secours",
                "agents": [{"nom": n, "domaine": mission.question[:60],
                            "angle": t} for t, n in titres[:3]],
                "plan": [{"n": i + 1, "titre": t, "agent": n, "angle": t}
                         for i, (t, n) in enumerate(titres[:5])]}

    # ————— phase 2 : recherche —————
    async def rechercher(self, mission: Mission) -> None:
        mission.phase = "recherche"
        mission.statut = "recherche"
        await self._dire(mission,
                         "Flotte de recherche lancée sur tous les moteurs.",
                         "MAÎTRE")

        async def publier(ev: dict) -> None:
            await self._publier(mission, ev)
        mission.docs = await leecher.moissonner(mission.question, [], publier)
        await self._publier(mission, {"type": "recherche_finie",
                                      "total": len(mission.docs)})
        await self._dire(mission,
                         f"{len(mission.docs)} documents réunis. "
                         "Les experts écrivent en parallèle.", "MAÎTRE")

    # ————— phase 3 : production parallèle —————
    async def produire(self, mission: Mission) -> None:
        mission.phase = "production"
        mission.statut = "production"
        plan = mission.plan
        agent_par_nom = {a["nom"]: a for a in plan.get("agents", [])}
        contrat = contrat_texte(mission.contrat)
        resumes: list[str] = []
        sem = asyncio.Semaphore(max(2, min(8, len(fleet.FLOTTE.cles)
                                           * fleet.PARALLEL_PAR_CLE)))

        async def produire_un(part: dict) -> None:
            expert = agent_par_nom.get(part["agent"]) or {
                "nom": part["agent"], "domaine": mission.question[:60],
                "angle": part["titre"]}
            async with sem:
                await self._publier(mission, {
                    "type": "agent_debut", "agent": expert["nom"],
                    "section": part["n"], "titre": part["titre"]})
                await self._dire(mission,
                                 f"{expert['nom']} écrit « {part['titre']} ».",
                                 expert["nom"], "agent")
                docs = "\n".join(
                    f"- [{d['moteur']}] {d['titre']} ({d['url']}) "
                    f"{d['texte'][:280]}"
                    for d in mission.docs[:14]) or "(aucune)"
                brut = await fleet.FLOTTE.call([{
                    "role": "user",
                    "content": agents.EXPERT.format(
                        nom=expert["nom"], domaine=expert["domaine"],
                        angle=expert["angle"], question=mission.question,
                        contrat=contrat, docs=docs,
                        resume="\n".join(resumes)[-1200:] or "(première)",
                        n=part["n"], titre=part["titre"],
                        angle_section=part.get("angle") or part["titre"],
                        min_mots=350)}], 3000, 0.8)
                texte = brut.strip()
                resumes.append(f"§{part['n']} {part['titre']} : {texte[:300]}")
                mots = len(texte.split())
                mission.sections.append({
                    "n": part["n"], "titre": part["titre"],
                    "agent": expert["nom"], "texte": texte, "mots": mots})
                await self._publier(mission, {
                    "type": "agent_fin", "agent": expert["nom"],
                    "section": part["n"], "titre": part["titre"],
                    "mots": mots})
                await self._dire(mission,
                                 f"« {part['titre']} » terminée : {mots} mots.",
                                 expert["nom"], "agent")

        await asyncio.gather(*(produire_un(p) for p in plan["plan"]))
        mission.sections.sort(key=lambda s: s["n"])

    # ————— phase 4 : comité + réécriture des faibles —————
    async def valider(self, mission: Mission) -> None:
        mission.phase = "comité"
        mission.statut = "comité"
        contrat = contrat_texte(mission.contrat)
        for s in mission.sections:
            data, _ = await self._llm(mission, agents.CRITIQUE.format(
                contrat=contrat, titre=s["titre"], texte=s["texte"][:6000]),
                500, 0.2)
            s["score"] = float(data.get("score", 7)) if isinstance(data, dict) \
                else 7.0
            s["note"] = str(data.get("note", ""))[:300] if isinstance(data, dict) else ""
            await self._publier(mission, {"type": "note", "section": s["n"],
                                          "score": s["score"],
                                          "note": s["note"]})
        faibles = [s for s in mission.sections if s["score"] < 6.5]
        if faibles:
            await self._dire(mission,
                             f"{len(faibles)} section(s) faible(s) : "
                             "réécriture imposée par le comité.", "MAÎTRE")
        for s in faibles:
            brut = await fleet.FLOTTE.call([{
                "role": "user",
                "content": agents.REECRITURE.format(
                    titre=s["titre"], contrat=contrat, note=s["note"],
                    texte=s["texte"][:6000], min_mots=350)}], 3000, 0.8)
            s["texte"] = brut.strip()
            s["mots"] = len(s["texte"].split())
            s["score"] = None
            await self._publier(mission, {"type": "agent_fin",
                                          "agent": "Comité",
                                          "section": s["n"],
                                          "titre": s["titre"] + " (réécrite)",
                                          "mots": s["mots"]})
        await self._dire(mission,
                         "Comité de lecture terminé. J'assemble le livrable "
                         "et la couverture.", "MAÎTRE")

    # ————— phase 5 : images Agnes (parallèle) —————
    async def illustrer(self, mission: Mission) -> None:
        mission.phase = "images"
        mission.statut = "images"
        if not fleet.FLOTTE.cles:
            return
        dossier = fleet.MEDIA / f"mission_{mission.id}"
        sujets = [("couverture",
                   f"prestige magazine cover about: {mission.question[:200]}. "
                   "A concrete scene that visibly represents this exact "
                   "subject fills the frame, dramatic lighting, "
                   "no empty void")]
        for i, s in enumerate(mission.sections[:4]):
            sujets.append((f"section_{s['n']}",
                           f"editorial illustration for the chapter "
                           f"« {s['titre'][:90]} » about: "
                           f"{mission.question[:160]}. One clear symbolic "
                           f"scene, concrete subject in the foreground"))
        taches = []
        for j, (nom, prompt) in enumerate(sujets):
            style = STYLES[j % len(STYLES)]
            taches.append(fleet.FLOTTE.image(
                f"{prompt}. {style}.", dossier / f"{nom}.png"))
        resultats = await asyncio.gather(*taches, return_exceptions=True)
        for (nom, _), res in zip(sujets, resultats):
            if res and not isinstance(res, Exception):
                rel = f"mission_{mission.id}/{nom}.png"
                mission.images.append(rel)
                await self._publier(mission, {"type": "image", "nom": nom,
                                              "url": f"/media/{rel}"})
        await self._dire(mission,
                         f"{len(mission.images)} illustration(s) générée(s) "
                         "par Agnes.", "MAÎTRE")

    # ————— phase 6 : assemblage —————
    async def assembler(self, mission: Mission) -> None:
        mission.phase = "assemblage"
        mission.statut = "assemblage"
        contrat = contrat_texte(mission.contrat)
        titre = mission.question[:80]
        chapo = conclusion = ""
        sections_txt = "\n\n".join(
            f"## §{s['n']} — {s['titre']}\n\n{s['texte']}"
            for s in mission.sections)
        data, _ = await self._llm(mission, agents.EDITEUR.format(
            question=mission.question, contrat=contrat,
            sections=sections_txt[:9000]), 1400, 0.5)
        if isinstance(data, dict):
            titre = str(data.get("titre") or titre)
            chapo = str(data.get("chapo") or "")
            conclusion = str(data.get("conclusion") or "")
        if mission.images:
            chapo_md = (f"![couverture](/media/{mission.images[0]})\n\n"
                        if mission.images else "")
        else:
            chapo_md = ""
        mission.article = (f"# {titre}\n\n{chapo_md}{chapo}\n\n{sections_txt}"
                           + (f"\n\n## Conclusion\n\n{conclusion}"
                              if conclusion else ""))
        compte = self._compte_moteurs(mission)
        mission.charts = [
            {"titre": "Documents récoltés par moteur",
             "labels": list(compte.keys()), "data": list(compte.values()),
             "type": "bar",
             "note": "Compteurs réels de la flotte de recherche."},
            {"titre": "Mots par section",
             "labels": [f"§{s['n']}" for s in mission.sections],
             "data": [s["mots"] for s in mission.sections],
             "type": "line",
             "note": "Volume réel écrit par chaque expert."}]
        mission.statut = "livrée"
        await self._publier(mission, {
            "type": "livre", "titre": titre, "article": mission.article,
            "charts": mission.charts, "images": mission.images,
            "duree": round(time.monotonic() - mission.t0, 1)})
        await self._dire(mission,
                         f"Livrable terminé en "
                         f"{round(time.monotonic() - mission.t0)} secondes. "
                         "Le document est dans le panneau central.", "MAÎTRE")

    def _compte_moteurs(self, mission: Mission) -> dict:
        compte: dict[str, int] = {}
        for d in mission.docs:
            compte[d.get("moteur", "?")] = \
                compte.get(d.get("moteur", "?"), 0) + 1
        return compte

    async def lancer(self, mission: Mission) -> None:
        try:
            await self.planifier(mission)
            await self.rechercher(mission)
            await self.produire(mission)
            await self.valider(mission)
            await self.illustrer(mission)
            await self.assembler(mission)
        except Exception as exc:  # noqa: BLE001 — la mission ne crashe pas le HUD
            mission.statut = "échec"
            await self._publier(mission, {"type": "erreur",
                                          "texte": str(exc)[:300]})
            await self._dire(mission,
                             "Une erreur a interrompu la mission : "
                             f"{str(exc)[:120]}", "MAÎTRE", "erreur")

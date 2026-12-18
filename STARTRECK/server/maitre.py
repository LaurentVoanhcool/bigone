"""STARTRECK — le MAÎTRE : orchestrateur de mission. Contrat de livrable,
plan, recherche parallèle, fan-out des experts synchronisé sur la flotte,
comité, éditeur, graphiques à vraies données. Chaque action publie un
événement (tableau de bord) et une réplique TTS : l'utilisateur VOIT et
ENTEND l'IA travailler."""
from __future__ import annotations

import asyncio
import time

from . import agents, fleet, leecher

# ————— Contrat de livrable (héritage V7, copié autonome) —————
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
STOP = {"le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "en",
        "dans", "pour", "qui", "que", "quoi", "comment", "pourquoi", "sur",
        "au", "aux", "à", "a", "the", "of", "and", "est", "sont", "avec",
        "par", "plus", "tout", "tous", "cette", "ce", "cet", "son", "sa",
        "ses", "leur", "leurs", "nous", "vous", "il", "elle", "ils", "je",
        "veux", "fais", "fait"}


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
    def __init__(self, mid: int, question: str, demo: bool):
        self.id = mid
        self.question = question
        self.demo = demo
        self.contrat = contrat_de(question)
        self.plan: dict = {}
        self.docs: list[dict] = []
        self.sections: list[dict] = []
        self.article: str = ""
        self.charts: list[dict] = []
        self.statut = "en attente"
        self.phase = ""
        self.t0 = time.monotonic()
        self.demo_i = 0


class Maitre:
    """Le chef d'orchestre : distribue la flotte, séquence les phases,
    publie les événements et les répliques TTS."""

    def __init__(self, bus, demo_auto: bool = True):
        self.bus = bus
        self.demo_auto = demo_auto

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

    # ————— phases —————
    async def planifier(self, mission: Mission) -> None:
        mission.phase = "plan"
        contrat = contrat_texte(mission.contrat)
        await self._dire(mission,
                         f"Livrable verrouillé : {contrat}. Je compose le "
                         "plan et j'arme la flotte.", "MAÎTRE")
        if mission.demo or not fleet.FLOTTE.cles:
            agents_demo = [{"nom": n, "domaine": mission.question[:60],
                            "angle": t} for t, n in agents.DEMO_SECTIONS[:5]]
            mission.plan = {"maitre": "MAÎTRE DE FLOTTE",
                            "type_contenu": mission.contrat["type"],
                            "public": "l'équipe qui exécute",
                            "strategie": "mode démo : plan produit daté",
                            "agents": agents_demo[:4],
                            "plan": [{"n": i + 1, "titre": t, "agent": n,
                                      "angle": t}
                                     for i, (t, n) in
                                     enumerate(agents.DEMO_SECTIONS[:5])]}
        else:
            data, brut = await self._llm(mission, agents.MAITRE.format(
                question=mission.question, contrat=contrat))
            if not isinstance(data, dict) or not data.get("plan"):
                data = self._plan_secours(mission, contrat)
            mission.plan = data
        mission.statut = "plan prêt"
        await self._publier(mission, {
            "type": "plan", "plan": mission.plan,
            "contrat": mission.contrat})
        await self._dire(
            mission,
            f"Plan prêt : {len(mission.plan['plan'])} sections, "
            f"{len(mission.plan['agents'])} experts. La recherche démarre.",
            "MAÎTRE")

    def _plan_secours(self, mission: Mission, contrat: str) -> dict:
        return {"maitre": "MAÎTRE DE FLOTTE",
                "type_contenu": mission.contrat["type"],
                "public": "l'équipe qui exécute",
                "strategie": "plan produit de secours",
                "agents": [{"nom": n, "domaine": mission.question[:60],
                            "angle": t} for t, n in agents.DEMO_SECTIONS[:3]],
                "plan": [{"n": i + 1, "titre": t, "agent": n, "angle": t}
                         for i, (t, n) in enumerate(agents.DEMO_SECTIONS[:5])]}

    async def rechercher(self, mission: Mission) -> None:
        mission.phase = "recherche"
        mission.statut = "recherche"
        await self._dire(mission,
                         "Flotte de recherche lancée sur tous les moteurs.",
                         "MAÎTRE")
        if mission.demo or not fleet.FLOTTE.cles:
            for nom, n in [("duckduckgo", 5), ("wikipedia_fr", 3),
                           ("wikipedia_en", 2), ("gnews", 4),
                           ("openalex", 3), ("archive", 2)]:
                await asyncio.sleep(0.35)
                await self._publier(mission, {"type": "recherche",
                                              "moteur": nom,
                                              "requete": mission.question[:60],
                                              "trouves": n})
            mission.docs = [{"moteur": "demo", "titre": "Mode démo",
                             "url": "", "texte": mission.question}]
        else:
            mission.docs = await leecher.moissonner(
                mission.question, [], self._publier_mission(mission))
        await self._publier(mission, {"type": "recherche_finie",
                                      "total": len(mission.docs)})
        await self._dire(mission,
                         f"{len(mission.docs)} documents réunis. "
                         "Les experts écrivent en parallèle.", "MAÎTRE")

    def _publier_mission(self, mission: Mission):
        async def publier(ev: dict) -> None:
            await self._publier(mission, ev)
        return publier

    async def produire(self, mission: Mission) -> None:
        mission.phase = "production"
        mission.statut = "production"
        plan = mission.plan
        agent_par_nom = {a["nom"]: a for a in plan.get("agents", [])}
        contrat = contrat_texte(mission.contrat)
        resumes: list[str] = []
        sem = asyncio.Semaphore(max(2, min(6, len(fleet.FLOTTE.cles) or 3)))

        async def produire_un(part: dict) -> None:
            n = part["n"]
            expert = agent_par_nom.get(part["agent"]) or {
                "nom": part["agent"], "domaine": mission.question[:60],
                "angle": part["titre"]}
            async with sem:
                await self._publier(mission, {
                    "type": "agent_debut", "agent": expert["nom"],
                    "section": n, "titre": part["titre"]})
                await self._dire(
                    mission,
                    f"{expert['nom']} écrit « {part['titre']} ».",
                    expert["nom"], "agent")
                if mission.demo or not fleet.FLOTTE.cles:
                    mission.demo_i += 1
                    await asyncio.sleep(1.2)
                    texte = self._texte_demo(mission, part, expert)
                else:
                    docs = "\n".join(
                        f"- [{d['moteur']}] {d['titre']} ({d['url']}) "
                        f"{d['texte'][:300]}"
                        for d in mission.docs[:12]) or "(aucune)"
                    prompt = agents.EXPERT.format(
                        nom=expert["nom"], domaine=expert["domaine"],
                        angle=expert["angle"], question=mission.question,
                        contrat=contrat, docs=docs,
                        resume="\n".join(resumes)[-1200:] or "(première)",
                        n=n, titre=part["titre"],
                        angle_section=part.get("angle") or part["titre"],
                        min_mots=350)
                    _data, brut = await self._llm(mission, prompt, 2600, 0.8)
                    texte = brut.strip()
                mots = len(texte.split())
                resumes.append(f"§{n} {part['titre']} : {texte[:300]}")
                mission.sections.append({
                    "n": n, "titre": part["titre"], "agent": expert["nom"],
                    "texte": texte, "mots": mots})
                await self._publier(mission, {
                    "type": "agent_fin", "agent": expert["nom"], "section": n,
                    "titre": part["titre"], "mots": mots})
                await self._dire(
                    mission,
                    f"« {part['titre']} » terminée : {mots} mots.",
                    expert["nom"], "agent")

        await asyncio.gather(*(produire_un(p) for p in plan["plan"]))
        mission.sections.sort(key=lambda s: s["n"])

    def _texte_demo(self, mission: Mission, part: dict, expert: dict) -> str:
        moteur_compte = {}
        for d in mission.docs:
            moteur_compte[d["moteur"]] = moteur_compte.get(d["moteur"], 0) + 1
        lignes = [f"**{part['titre']}**", "",
                  f"- Expert : {expert['nom']} ({expert['domaine']})",
                  f"- Livrable verrouillé : {contrat_texte(mission.contrat)}",
                  f"- Documentation récoltée : "
                  f"{sum(moteur_compte.values())} documents — "
                  + ", ".join(f"{k} : {v}" for k, v in moteur_compte.items()),
                  "",
                  "Mode démo : ce texte simule le travail d'un expert pour "
                  "présenter le tableau de bord. Connecte tes clés API "
                  "(fichier cles.json ou variable STARTRECK_API_KEYS) pour "
                  "la production réelle."]
        return "\n".join(lignes)

    async def valider(self, mission: Mission) -> None:
        mission.phase = "comité"
        mission.statut = "comité"
        contrat = contrat_texte(mission.contrat)
        for s in mission.sections:
            if mission.demo or not fleet.FLOTTE.cles:
                s["score"], s["note"] = 8.0, "Mode démo : format conforme."
            else:
                data, _ = await self._llm(mission, agents.CRITIQUE.format(
                    contrat=contrat, titre=s["titre"], texte=s["texte"][:6000]),
                    500, 0.2)
                s["score"] = float(data.get("score", 7)) \
                    if isinstance(data, dict) else 7.0
                s["note"] = str(data.get("note", ""))[:300] \
                    if isinstance(data, dict) else ""
            await self._publier(mission, {
                "type": "note", "section": s["n"], "score": s["score"],
                "note": s.get("note", "")})
        await self._dire(mission,
                         "Comité de lecture terminé. J'assemble le livrable.",
                         "MAÎTRE")

    async def assembler(self, mission: Mission) -> None:
        mission.phase = "assemblage"
        mission.statut = "assemblage"
        contrat = contrat_texte(mission.contrat)
        titre, chapo, conclusion = mission.question[:80], "", ""
        sections_txt = "\n\n".join(
            f"## §{s['n']} — {s['titre']}\n\n{s['texte']}"
            for s in mission.sections)
        if not (mission.demo or not fleet.FLOTTE.cles):
            data, _ = await self._llm(mission, agents.EDITEUR.format(
                question=mission.question, contrat=contrat,
                sections=sections_txt[:8000]), 1200, 0.5)
            if isinstance(data, dict):
                titre = str(data.get("titre") or titre)
                chapo = str(data.get("chapo") or "")
                conclusion = str(data.get("conclusion") or "")
        mission.article = (f"# {titre}\n\n{chapo}\n\n{sections_txt}"
                           + (f"\n\n## Conclusion\n\n{conclusion}"
                              if conclusion else ""))
        mission.charts = [
            {"titre": "Documents récoltés par moteur",
             "labels": list(self._compte_moteurs(mission).keys()),
             "data": list(self._compte_moteurs(mission).values()),
             "type": "bar",
             "note": "Compteurs réels de la flotte de recherche."},
            {"titre": "Mots par section",
             "labels": [f"§{s['n']}" for s in mission.sections],
             "data": [s["mots"] for s in mission.sections],
             "type": "line",
             "note": "Volume réel écrit par chaque expert."}]
        mission.statut = "livrée"
        await self._publier(mission, {"type": "livre",
                                      "titre": titre,
                                      "article": mission.article,
                                      "charts": mission.charts,
                                      "duree": round(time.monotonic()
                                                     - mission.t0, 1)})
        await self._dire(mission,
                         f"Livrable terminé en {round(time.monotonic() - mission.t0)} "
                         "secondes. Le document est dans le panneau central.",
                         "MAÎTRE")

    def _compte_moteurs(self, mission: Mission) -> dict:
        compte: dict[str, int] = {}
        for d in mission.docs:
            compte[d.get("moteur", "?")] = compte.get(d.get("moteur", "?"), 0) + 1
        return compte

    async def lancer(self, mission: Mission) -> None:
        try:
            await self.planifier(mission)
            await self.rechercher(mission)
            await self.produire(mission)
            await self.valider(mission)
            await self.assembler(mission)
        except Exception as exc:  # noqa: BLE001 — la mission ne crashe pas le HUD
            mission.statut = "échec"
            await self._publier(mission, {"type": "erreur",
                                          "texte": str(exc)[:300]})
            await self._dire(mission,
                             "Une erreur a interrompu la mission : "
                             f"{str(exc)[:120]}", "MAÎTRE", "erreur")

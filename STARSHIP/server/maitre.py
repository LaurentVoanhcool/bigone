"""STARTRECK — le MAÎTRE (production réelle) : contrat de livrable, plan,
recherche parallèle, fan-out des experts synchronisé sur la flotte (10 clés
→ 20 écritures simultanées), comité de lecture avec réécriture des sections
faibles, illustration Agnes généreuse (couverture + TOUTES les sections,
insérées dans l'article), graphiques à vraies données, archive des missions
et manifest d'animation (diaporama 2 voix lié au contenu réel). Chaque
action publie un événement et une réplique TTS ancrée dans ce qui vient
d'être trouvé ou fait — jamais de phrase pré-enregistrée creuse."""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from . import agents, fleet, leecher, scenes

ARCHIVE_DIR = Path.home() / "STARTRECK"
ARCHIVE = ARCHIVE_DIR / "missions.json"
MOTS_PAR_SCENE = 35
MAX_SCENES = 48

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


def voix_de(nom: str) -> str:
    """Deux voix au fil de la mission : le maître parle d'une voix, chaque
    expert de l'autre (stable par nom)."""
    return "H" if (nom or "MAÎTRE") == "MAÎTRE" else \
        ("F" if sum(map(ord, nom)) % 2 == 0 else "H")


def _scinder(texte: str, mots_par_scene: int = MOTS_PAR_SCENE) -> list[str]:
    """Découpe un texte en scènes courtes (~35 mots), aux frontières de
    phrases quand c'est possible."""
    phrases = re.findall(r"[^.!?…]+[.!?…]?", texte or "")
    scenes, courant = [], ""
    for p in phrases:
        p = p.strip()
        if not p:
            continue
        if len((courant + " " + p).split()) > mots_par_scene and courant:
            scenes.append(courant.strip())
            courant = p
        else:
            courant = (courant + " " + p).strip()
    if courant.strip():
        scenes.append(courant.strip())
    return scenes or [texte.strip()]


def manifest_de(mission: "Mission") -> list[dict]:
    """Le film : le VRAI livrable découpé en scènes, chaque scène portée
    par une voix (le maître introduit, les experts exposent), habillée par
    l'image Agnes de la section et un décor SVG cinématique animé choisi
    d'après le sujet (cosmos, océan, montagne, ville, abstrait)."""
    images = {Path(img).stem: img for img in mission.images}
    titre = (mission.article.split("\n")[0].lstrip("# ").strip()
             if mission.article else mission.question)
    type_g, pal_g = scenes.motif_de(mission.question, mission.id)
    film: list[dict] = [{
        "speaker": "GÉNÉRIQUE", "voix": "H", "role": "titre",
        "texte": titre,
        "image": images.get("couverture"),
        "decor": {"type": type_g, "palette": pal_g, "graine": mission.id}}]
    if mission.article:
        chapo = ""
        for bloc in mission.article.split("\n\n"):
            bloc = bloc.strip()
            if bloc and not bloc.startswith(("#", "![", "##", "§")):
                chapo = bloc[:400]
                break
        if chapo:
            film.append({
                "speaker": "MAÎTRE", "voix": "H", "role": "chapo",
                "texte": chapo, "image": images.get("couverture"),
                "decor": {"type": type_g, "palette": pal_g,
                          "graine": mission.id}})
    for s in mission.sections:
        img = images.get(f"section_{s['n']}")
        type_s, pal_s = scenes.motif_de(f"{s['titre']} {mission.question}",
                                        mission.id * 100 + s["n"])
        morceaux = _scinder(s["texte"])
        for i, morceau in enumerate(morceaux):
            film.append({
                "speaker": s["agent"], "voix": voix_de(s["agent"]),
                "role": "exposé",
                "texte": (f"Section {s['n']}, {s['titre']}. {morceau}"
                          if i == 0 else morceau),
                "image": img if i == 0 else None,
                "decor": {"type": type_s, "palette": pal_s,
                          "graine": mission.id * 100 + s["n"]}})
        if len(film) >= MAX_SCENES:
            break
    film.append({
        "speaker": "GÉNÉRIQUE", "voix": "H", "role": "générique de fin",
        "texte": f"Fin du film — {titre[:80]}. STARTRECK : comité "
                 "multi-agents, recherche réelle, écriture parallèle, "
                 "images Agnes.",
        "image": images.get("couverture"),
        "decor": {"type": type_g, "palette": pal_g, "graine": mission.id}})
    return film[:MAX_SCENES + 2]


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
        self.manifest: list[dict] = []
        self.statut = "en attente"
        self.phase = ""
        self.t0 = time.monotonic()


def charger_archive() -> list[dict]:
    try:
        data = json.loads(ARCHIVE.read_text(encoding="utf-8"))
        return data.get("missions", []) if isinstance(data, dict) else []
    except Exception:
        return []


def sauver_archive(missions: list[dict]) -> None:
    try:
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        ARCHIVE.write_text(json.dumps({"missions": missions[-100:]},
                                      ensure_ascii=False, indent=1),
                           encoding="utf-8")
    except Exception:
        pass


def archiver(mission: Mission) -> None:
    """Chaque mission est archivée (question modifiable, supprimable,
    relançable) — les questions ne disparaissent plus."""
    entrees = [m for m in charger_archive() if m.get("id") != mission.id]
    entrees.append({
        "id": mission.id, "question": mission.question,
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "statut": mission.statut, "titre": (mission.article.split("\n")[0]
                                            .lstrip("# ").strip()[:120]
                                            if mission.article else ""),
        "article": mission.article, "images": mission.images,
        "charts": mission.charts, "manifest": mission.manifest})
    sauver_archive(entrees)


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
        await self._publier(mission, {"type": "tts", "texte": phrase,
                                      "voix": voix_de(agent)})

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
        compte: dict[str, int] = {}
        for d in mission.docs:
            compte[d.get("moteur", "?")] = compte.get(d.get("moteur", "?"), 0) + 1
        bilan = ", ".join(f"{k} {v}" for k, v in sorted(compte.items()))
        premier = mission.docs[0]["titre"][:90] if mission.docs else ""
        await self._dire(mission,
                         f"{len(mission.docs)} documents réunis ({bilan}). "
                         f"Premier signal : « {premier} ». "
                         "Les experts écrivent en parallèle.", "MAÎTRE")

    # ————— phase 3 : production parallèle —————
    async def produire(self, mission: Mission) -> None:
        mission.phase = "production"
        mission.statut = "production"
        plan = mission.plan
        agent_par_nom = {a.get("nom", ""): a for a in plan.get("agents", [])}
        contrat = contrat_texte(mission.contrat)
        resumes: list[str] = []
        sem = asyncio.Semaphore(max(2, min(24, len(fleet.FLOTTE.cles)
                                           * fleet.PARALLEL_PAR_CLE)))

        def expert_de(part: dict) -> dict:
            e = dict(agent_par_nom.get(part.get("agent", "")) or {})
            return {"nom": e.get("nom") or part.get("agent") or "Expert",
                    "domaine": e.get("domaine") or mission.question[:60],
                    "angle": e.get("angle") or part.get("titre", "")}

        async def produire_un(part: dict) -> None:
            expert = expert_de(part)
            async with sem:
                await self._publier(mission, {
                    "type": "agent_debut", "agent": expert["nom"],
                    "section": part["n"], "titre": part["titre"]})
                sources = mission.docs[:14]
                docs = "\n".join(
                    f"- [{d['moteur']}] {d['titre']} ({d['url']}) "
                    f"{d['texte'][:280]}"
                    for d in sources) or "(aucune)"
                piste = sources[0]["titre"][:70] if sources else ""
                await self._dire(mission,
                                 f"J'écris « {part['titre']} » en m'appuyant "
                                 f"sur {len(sources)} documents, dont "
                                 f"« {piste} ».", expert["nom"], "agent")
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
                                 f"« {part['titre']} » terminée : {mots} "
                                 "mots.", expert["nom"], "agent")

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
                             f"{len(faibles)} section(s) faible(s) — "
                             + "; ".join(f"§{s['n']} à {s['score']}/10"
                                         for s in faibles)
                             + ". Réécriture imposée par le comité.",
                             "MAÎTRE")
        for s in faibles:
            brut = await fleet.FLOTTE.call([{
                "role": "user",
                "content": agents.REECRITURE.format(
                    domaine=s["agent"], titre=s["titre"], contrat=contrat,
                    note=s["note"], texte=s["texte"][:6000],
                    min_mots=350)}], 3000, 0.8)
            s["texte"] = brut.strip()
            s["mots"] = len(s["texte"].split())
            s["score"] = None
            await self._publier(mission, {"type": "agent_fin",
                                          "agent": "Comité",
                                          "section": s["n"],
                                          "titre": s["titre"] + " (réécrite)",
                                          "mots": s["mots"]})
            await self._dire(mission,
                             f"§{s['n']} « {s['titre']} » réécrite : "
                             f"{s['mots']} mots après la remarque du comité.",
                             "Comité", "agent")
        await self._dire(mission,
                         "Comité de lecture terminé. J'assemble le livrable "
                         "et la couverture.", "MAÎTRE")

    # ————— phase 5 : images Agnes (parallèle, généreuses) —————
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
        for s in mission.sections[:10]:
            sujets.append((f"section_{s['n']}",
                           f"editorial illustration for the chapter "
                           f"« {s['titre'][:90]} » about: "
                           f"{mission.question[:160]}. One clear symbolic "
                           f"scene, concrete subject in the foreground"))
        taches = []
        for j, (nom, prompt) in enumerate(sujets):
            style = STYLES[j % len(STYLES)]
            taches.append((nom, fleet.FLOTTE.image(
                f"{prompt}. {style}.", dossier / f"{nom}.png")))
        await self._dire(mission,
                         f"Je lance {len(sujets)} illustrations Agnes en "
                         "parallèle — une par section et la couverture.",
                         "MAÎTRE")
        resultats = await asyncio.gather(*(t[1] for t in taches),
                                         return_exceptions=True)
        for (nom, _), res in zip(sujets, resultats):
            if res and not isinstance(res, Exception):
                rel = f"mission_{mission.id}/{nom}.png"
                mission.images.append(rel)
                await self._publier(mission, {"type": "image", "nom": nom,
                                              "url": f"/media/{rel}"})
        await self._dire(mission,
                         f"{len(mission.images)} illustration(s) générée(s) "
                         "par Agnes et insérées dans le livrable.", "MAÎTRE")

    # ————— phase 6 : assemblage —————
    async def assembler(self, mission: Mission) -> None:
        mission.phase = "assemblage"
        mission.statut = "assemblage"
        contrat = contrat_texte(mission.contrat)
        titre = mission.question[:80]
        chapo = conclusion = ""
        images_par_section = {int(Path(img).stem.split("_")[-1]): img
                              for img in mission.images
                              if Path(img).stem.startswith("section_")}
        couverture = next((img for img in mission.images
                           if Path(img).stem == "couverture"), None)
        sections_txt = "\n\n".join(
            (f"![illustration §{s['n']}](/media/{images_par_section[s['n']]})\n\n"
             if s["n"] in images_par_section else "")
            + f"## §{s['n']} — {s['titre']}\n\n{s['texte']}"
            for s in mission.sections)
        data, _ = await self._llm(mission, agents.EDITEUR.format(
            question=mission.question, contrat=contrat,
            sections=sections_txt[:9000]), 1400, 0.5)
        if isinstance(data, dict):
            titre = str(data.get("titre") or titre)
            chapo = str(data.get("chapo") or "")
            conclusion = str(data.get("conclusion") or "")
        chapo_md = (f"![couverture](/media/{couverture})\n\n"
                    if couverture else "")
        mission.article = (f"# {titre}\n\n{chapo_md}{chapo}\n\n{sections_txt}"
                           + (f"\n\n## Conclusion\n\n{conclusion}"
                              if conclusion else ""))
        mission.manifest = manifest_de(mission)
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
        archiver(mission)
        await self._publier(mission, {
            "type": "livre", "titre": titre, "article": mission.article,
            "charts": mission.charts, "images": mission.images,
            "manifest": mission.manifest,
            "duree": round(time.monotonic() - mission.t0, 1)})
        await self._dire(mission,
                         f"Livrable « {titre[:70]} » terminé en "
                         f"{round(time.monotonic() - mission.t0)} secondes : "
                         f"{len(mission.sections)} sections, "
                         f"{len(mission.images)} images, "
                         f"{len(mission.manifest)} scènes animées. "
                         "Le document est dans le panneau central, et la "
                         "mission est archivée.", "MAÎTRE")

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
            archiver(mission)
            await self._publier(mission, {"type": "erreur",
                                          "texte": str(exc)[:300]})
            await self._dire(mission,
                             "Une erreur a interrompu la mission : "
                             f"{str(exc)[:120]}", "MAÎTRE", "erreur")

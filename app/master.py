"""L'IA MAÎTRE : à partir de la question seule, elle définit le maître,
les agents, le type de contenu, la stratégie, le public et le workflow.
Rien n'est figé : si le JSON échoue, un plan de secours rule-based garantit
que la mission part quand même."""
from __future__ import annotations

import json

from . import agents, config
from .db import db, log_event
from .dispatcher import extract_json


def _workflows_text() -> str:
    return "\n".join(f"- {k} : {v}" for k, v in config.WORKFLOWS.items())


def _fallback(question: str, context: str, pages: int = 5) -> dict:
    """Plan de secours rule-based, MAIS aligné sur l'intention réelle de
    l'utilisateur : un roman doit partir en workflow longform avec des
    parties d'œuvre, un projet logiciel en workflow code, jamais un plan
    d'article sur une demande créative."""
    domain = question.strip().rstrip("?")[:80] or "sujet général"
    intent = config.detect_intent(question)
    if intent == "code":
        return {
            "maitre": "Architecte logiciel en chef",
            "type_contenu": "projet logiciel complet",
            "strategie": "architecte → fichiers générés → QA d'intégration",
            "public": "utilisateur du logiciel",
            "workflow": "code",
            "workflow_raison": "plan de secours : demande de code détectée",
            "agents": [{"name": "Architecte logiciel", "domain": domain,
                        "angle": "structure du projet et choix techniques",
                        "justification": "recrutement de secours"}],
            "plan": [{"n": 1, "title": f"Projet : {domain}", "agent":
                      "Architecte logiciel", "section_type": "code",
                      "angle": "concevoir le projet complet"}],
        }
    if intent == "creation":
        n_parts = max(2, min(5, pages))
        progression = ["l'irruption : plante le décor, la voix, le mystère",
                       "l'enchaînement : l'intrigue se noue, les personnages "
                       "agissent et parlent",
                       "la montée : tension, révélation, bascule",
                       "le creux de l'œuvre : la partie la plus sombre ou la "
                       "plus vraie",
                       "l'ouverture finale : la partie qui donne envie de la "
                       "suite ou referme l'œuvre"]
        return {
            "maitre": "Écrivain en chef",
            "type_contenu": "œuvre de création (roman, polar, nouvelle…)",
            "strategie": "les parties de l'œuvre s'écrivent dans l'ordre, "
                         "chacune prolonge la précédente ; la vérité "
                         "documentaire sert le récit, jamais l'inverse",
            "public": "lecteur de fiction exigeant",
            "workflow": "longform",
            "workflow_raison": "plan de secours : demande de création "
                               "détectée → écriture séquentielle de l'œuvre",
            "agents": [
                {"name": "Romancier", "domain": domain,
                 "angle": "la plume : narration, rythme, style",
                 "justification": "recrutement de secours"},
                {"name": "Scénariste", "domain": domain,
                 "angle": "les scènes et les dialogues incarnés",
                 "justification": "recrutement de secours"},
                {"name": "Documentaliste", "domain": domain,
                 "angle": "la vérité d'époque et des lieux réels mobilisés",
                 "justification": "recrutement de secours"},
            ],
            "plan": [
                {"n": i + 1, "agent": ["Romancier", "Scénariste",
                                       "Documentaliste"][i % 3],
                 "section_type": "récit",
                 "title": f"{domain} — partie {i + 1}/{n_parts}",
                 "angle": progression[i % len(progression)]}
                for i in range(n_parts)
            ],
        }
    angles = ["les faits établis", "les mécanismes en jeu",
              "les enjeux de fond", "les acteurs et leurs intérêts",
              "les voies de sortie"]
    contrat = config.deliverable_contract(question)
    if contrat["kind"] == "document" and contrat["type"] in (
            "manuel stratégique", "texte stratégique", "agenda opérationnel",
            "manuel", "étude de marché"):
        titres = ["Le diagnostic : la situation, les chiffres, les faits",
                  "La stratégie : les piliers et les messages",
                  "Le dispositif : l'organisation et les outils",
                  "L'agenda : le calendrier daté, du lancement au jour J",
                  "L'exécution : les protocoles et les garde-fous"]
        return {
            "maitre": "Directeur de la stratégie en chef",
            "type_contenu": contrat["type"],
            "strategie": "un document opérationnel qui répond à la demande, "
                         "chaque section est un morceau du livrable final",
            "public": "l'équipe qui doit exécuter la stratégie",
            "workflow": config.DEFAULT_WORKFLOW,
            "workflow_raison": "plan de secours : demande de document "
                               "opérationnel détectée",
            "agents": [
                {"name": "Analyste", "domain": domain,
                 "angle": "les faits et les chiffres qui fondent la stratégie",
                 "justification": "recrutement de secours"},
                {"name": "Stratège", "domain": domain,
                 "angle": "les piliers, les messages et le plan d'action",
                 "justification": "recrutement de secours"},
                {"name": "Logisticien", "domain": domain,
                 "angle": "l'agenda, les protocoles et les garde-fous",
                 "justification": "recrutement de secours"},
            ],
            "plan": [
                {"n": i + 1, "agent": ["Analyste", "Stratège",
                                       "Logisticien"][i % 3],
                 "section_type": "document",
                 "title": titres[i % len(titres)],
                 "angle": angles[i % len(angles)]}
                for i in range(pages)
            ],
        }
    return {
        "maitre": "Rédacteur en chef universel",
        "type_contenu": "article de fond",
        "strategie": "chaque expert couvre un angle, le comité harmonise",
        "public": "lecteur curieux et exigeant",
        "workflow": config.DEFAULT_WORKFLOW,
        "workflow_raison": "plan de secours rule-based",
        "agents": [
            {"name": f"Expert {i + 1} ({angles[i % len(angles)]})",
             "domain": domain,
             "angle": f"lecture {['factuelle', 'historique', 'prospective'][i]}",
             "justification": "recrutement de secours"}
            for i in range(3)
        ],
        "plan": [
            {"n": i + 1, "agent": f"Expert {(i % 3) + 1}",
             "section_type": sec,
             "title": f"{sec} : ce que les sources disent de « {domain} »"
             if sec == "constat" else
             f"{sec} : {angles[i % len(angles)]} du sujet",
             "angle": f"traiter {sec} de « {domain} »"}
            for i, sec in enumerate(
                [config.SECTION_ORDER[i % len(config.SECTION_ORDER)]
                 for i in range(pages)])
        ],
    }


def _contrat_text(contrat: dict) -> str:
    kind, type_, form = contrat.get("kind", "document"), \
        contrat.get("type", ""), contrat.get("formulation", "")
    return (f"le livrable à PRODUIRE est un {type_ or 'document de fond'} "
            f"({kind}) — exigé par la formulation de l'utilisateur "
            f"« {form} »" if form else
            f"le livrable par défaut est un {type_ or 'document de fond'} "
            f"({kind})")


def _coherence(data: dict, contrat: dict) -> str | None:
    """Le plan du maître respecte-t-il le CONTRAT de livrable ? Retourne la
    raison de l'incohérence, ou None. « Je veux un X » produit X — toujours."""
    kind = contrat.get("kind", "document")
    wf = data.get("workflow") or ""
    type_contenu = (data.get("type_contenu") or "").lower()
    fiction = any(m in type_contenu for m in config.FICTION_WORDS)
    if kind == "code":
        if wf != "code":
            return "la demande demande du code : workflow « code » obligatoire"
        return None
    if kind == "oeuvre":
        if wf != "longform" and not fiction:
            return (f"la demande demande une ŒUVRE ({contrat.get('type')}) : "
                    "workflow « longform » obligatoire")
        return None
    if wf == "longform" or fiction:
        return (f"la demande est un DOCUMENT ({contrat.get('type')}, exigé "
                "par sa formulation) : ni workflow « longform », ni type "
                "narratif/fictionnel — pas de roman déguisé")
    return None


async def _repare_coherence(mission_id: int, data: dict, contrat: dict,
                            raison: str, llm) -> dict | None:
    try:
        raw = await llm(mission_id, "IA MAÎTRE", [
            {"role": "system",
             "content": "Tu répares un plan. Il est invalide pour la raison "
             "suivante : " + raison + "\nCONTRAT : " + _contrat_text(contrat)
             + "\nPlan fautif : <<<" + json.dumps(data, ensure_ascii=False)
             + ">>>\nRenvoie le plan CORRIGÉ au même format JSON : le même "
             "type de livrable, un workflow cohérent, et si le contrat est "
             "un DOCUMENT, des agents VRAIS EXPERTS MÉTIERS (pas de "
             "personnages de fiction) et des sections qui sont des "
             "MORCEAUX DU LIVRABLE (jamais des scènes ni un récit). "
             "JSON brut uniquement, aucun texte autour."}],
            max_tokens=2400, temperature=0.3, strong=True)
        repaired = extract_json(raw)
        if _plan_valide(repaired) and not _coherence(repaired, contrat):
            return repaired
    except Exception:  # noqa: BLE001 — le forcage code prend le relais
        pass
    return None


def _force_contrat(data: dict, contrat: dict) -> dict:
    kind = contrat.get("kind", "document")
    if kind == "code":
        data["workflow"] = "code"
    elif kind == "oeuvre":
        data["workflow"] = "longform"
        if not any(m in (data.get("type_contenu") or "").lower()
                   for m in config.FICTION_WORDS):
            data["type_contenu"] = contrat.get("type") or "œuvre"
    else:
        if data.get("workflow") == "longform" or \
                any(m in (data.get("type_contenu") or "").lower()
                    for m in config.FICTION_WORDS):
            data["workflow"] = config.DEFAULT_WORKFLOW
        data["type_contenu"] = contrat.get("type") or "article de fond"
    return data


def _plan_valide(data) -> bool:
    return isinstance(data, dict) and bool(data.get("agents")) \
        and bool(data.get("plan"))


async def plan(mission_id: int, llm) -> dict:
    """Analyse la question et installe le dispositif complet en base."""
    conn = db()
    camp = dict(conn.execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    question = camp["question_claire"] or camp["question"]
    try:
        options = json.loads(camp["options"] or "{}")
    except Exception:  # noqa: BLE001
        options = {}
    pages = max(3, min(config.MAX_PAGES, int(options.get("pages") or 5)))
    min_words = max(config.MIN_WORDS, int(options.get("min_words") or
                                          config.PAGE_WORDS))
    options["min_words"] = min_words
    conn.execute("UPDATE missions SET options = ? WHERE id = ?",
                 (json.dumps(options, ensure_ascii=False), mission_id))
    conn.commit()
    contrat = config.deliverable_contract(question)
    consigne_maitre = agents.get("MAITRE").format(
        question=question, context=camp["context"] or "(aucun)",
        min_agents=3, max_agents=config.MAX_AGENTS,
        workflows=_workflows_text(), n_sections=pages,
        sections=", ".join(config.SECTION_ORDER),
        contrat=_contrat_text(contrat))
    raw = await llm(mission_id, "IA MAÎTRE", [
        {"role": "system", "content": consigne_maitre}],
        max_tokens=2400, temperature=0.6, strong=True)
    data = extract_json(raw)
    if not _plan_valide(data):
        raw = (raw or "")[:6000]
        try:
            repaired = await llm(mission_id, "IA MAÎTRE", [
                {"role": "system",
                 "content": "Tu répares une réponse devenue invalide. "
                 "Voici une réponse qui devait être du JSON BRUT mais qui ne "
                 "l'est pas (texte parasite, bloc de code, JSON tronqué ou "
                 "cassé). Renvoie UNIQUEMENT le JSON corrigé, complet et "
                 "valide, sans aucun texte autour : <<<" + raw + ">>>"}],
                max_tokens=2400, temperature=0.2, strong=True)
            data = extract_json(repaired)
        except Exception:  # noqa: BLE001 — la tentative suivante prend le relais
            data = None
    if not _plan_valide(data):
        log_event(mission_id, "IA MAÎTRE",
                  "Réparation impossible → dernier essai avec la consigne "
                  "complète", "warn")
        try:
            raw2 = await llm(mission_id, "IA MAÎTRE", [
                {"role": "system",
                 "content": consigne_maitre
                 + "\nRAPPEL ABSOLU : ta réponse doit être UNIQUEMENT le JSON "
                 "brut, sans aucun texte avant ni après."}],
                max_tokens=2400, temperature=0.4, strong=True)
            data = extract_json(raw2)
        except Exception:  # noqa: BLE001 — le fallback prend le relais
            data = None
    if not _plan_valide(data):
        log_event(mission_id, "IA MAÎTRE",
                  "Réponse inexploitable (3 tentatives) : plan de secours "
                  f"rule-based (contrat : {_contrat_text(contrat)})", "warn")
        data = _fallback(question, camp["context"], pages)
    raison = _coherence(data, contrat)
    if raison:
        log_event(mission_id, "IA MAÎTRE",
                  f"Plan incohérent avec le contrat : {raison} → "
                  "réparation imposée", "warn")
        repare = await _repare_coherence(mission_id, data, contrat,
                                         raison, llm)
        data = repare or _force_contrat(data, contrat)
        log_event(mission_id, "IA MAÎTRE",
                  "Plan aligné sur le contrat : "
                  f"{_contrat_text(contrat)} — workflow "
                  f"« {data.get('workflow')} »", "ok")
    workflow = data.get("workflow") if data.get("workflow") in config.WORKFLOWS \
        else config.DEFAULT_WORKFLOW
    n_agents = 0
    for a in data["agents"][:config.MAX_AGENTS]:
        if not isinstance(a, dict) or not a.get("name"):
            continue
        conn.execute(
            "INSERT INTO agents(mission_id, name, domain, role, angle,"
            " justification) VALUES (?, ?, ?, 'expert', ?, ?)",
            (mission_id, str(a.get("name"))[:120], str(a.get("domain"))[:120],
             str(a.get("angle"))[:400], str(a.get("justification"))[:400]))
        n_agents += 1
    n_parts = 0
    for p in data["plan"]:
        if not isinstance(p, dict) or not p.get("title"):
            continue
        conn.execute(
            "INSERT INTO parts(mission_id, n, title, agent, section_type, angle)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (mission_id, int(p.get("n") or n_parts + 1),
             str(p.get("title"))[:200], str(p.get("agent"))[:120],
             str(p.get("section_type") or "constat")[:40],
             str(p.get("angle"))[:400]))
        n_parts += 1
    if n_parts == 0:
        for i, sec in enumerate(config.SECTION_ORDER[:3]):
            conn.execute(
                "INSERT INTO parts(mission_id, n, title, agent, section_type)"
                " VALUES (?, ?, ?, 'Expert 1', ?)",
                (mission_id, i + 1,
                 f"{sec} : ce que les sources disent de « "
                 f"{question.strip().rstrip('?')[:80]} »", sec))
        n_parts = 3
    conn.execute(
        "UPDATE missions SET master_json = ?, workflow = ?, phase = 'production'"
        " WHERE id = ?",
        (json.dumps(dict(data, contrat=contrat), ensure_ascii=False),
         workflow, mission_id))
    conn.commit()
    log_event(mission_id, "IA MAÎTRE",
              f"Dispositif installé : {n_agents} agents, {n_parts} sections, "
              f"workflow « {workflow} » ({data.get('workflow_raison', '')})",
              "ok")
    return data


def view(mission_id: int) -> dict:
    row = db().execute("SELECT master_json FROM missions WHERE id = ?",
                       (mission_id,)).fetchone()
    try:
        return json.loads(row["master_json"] or "{}") if row else {}
    except Exception:  # noqa: BLE001
        return {}

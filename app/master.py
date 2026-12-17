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
    domain = question.strip().rstrip("?")[:80] or "sujet général"
    angles = ["les faits établis", "les mécanismes en jeu",
              "les enjeux de fond", "les acteurs et leurs intérêts",
              "les voies de sortie"]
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
    raw = await llm(mission_id, "IA MAÎTRE", [
        {"role": "system", "content": agents.get("MAITRE").format(
            question=question, context=camp["context"] or "(aucun)",
            min_agents=3, max_agents=config.MAX_AGENTS,
            workflows=_workflows_text(), n_sections=pages,
            sections=", ".join(config.SECTION_ORDER))}],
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
        except Exception:  # noqa: BLE001 — le fallback prend le relais
            data = None
    if not _plan_valide(data):
        log_event(mission_id, "IA MAÎTRE",
                  "Réponse inexploitable (même après réparation) : "
                  "plan de secours rule-based", "warn")
        data = _fallback(question, camp["context"], pages)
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
        (json.dumps(data, ensure_ascii=False), workflow, mission_id))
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

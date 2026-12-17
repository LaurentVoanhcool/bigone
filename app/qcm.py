"""QCM interactif dynamique : c'est l'IA maître qui définit les questions
(rien n'est figé), l'utilisateur répond en quelques secondes ou clique
« tout remplir par défaut », puis la mission tourne en bulk."""
from __future__ import annotations

import json

from . import agents, config
from .db import db, log_event
from .dispatcher import extract_json


def _save(mission_id: int, questions: list, answers: dict | None) -> None:
    conn = db()
    conn.execute("DELETE FROM qcm WHERE mission_id = ?", (mission_id,))
    conn.execute(
        "INSERT INTO qcm(mission_id, questions, answers) VALUES (?, ?, ?)",
        (mission_id, json.dumps(questions, ensure_ascii=False),
         json.dumps(answers, ensure_ascii=False) if answers is not None else None))
    conn.commit()


def questions_for(mission_id: int) -> list:
    row = db().execute("SELECT questions FROM qcm WHERE mission_id = ?",
                       (mission_id,)).fetchone()
    try:
        data = json.loads(row["questions"] or "[]") if row else []
    except Exception:  # noqa: BLE001
        data = []
    return data if isinstance(data, list) else []


def answers_of(mission_id: int) -> dict:
    row = db().execute("SELECT answers FROM qcm WHERE mission_id = ?",
                       (mission_id,)).fetchone()
    try:
        data = json.loads(row["answers"] or "{}") if row else {}
    except Exception:  # noqa: BLE001
        data = {}
    return data if isinstance(data, dict) else {}


def _default_questions(mission_id: int) -> list:
    agents_rows = [r["name"] for r in db().execute(
        "SELECT name FROM agents WHERE mission_id = ?",
        (mission_id,)).fetchall()]
    return [
        {"id": "type_contenu", "label": "Type de contenu",
         "type": "single",
         "options": ["article de fond", "dossier", "essai", "note technique"],
         "default": "article de fond"},
        {"id": "workflow", "label": "Procédure multi-agents",
         "type": "single",
         "options": list(config.WORKFLOWS.keys()), "default": config.DEFAULT_WORKFLOW},
        {"id": "public", "label": "Public visé", "type": "single",
         "options": ["grand public curieux", "lecteur exigeant", "spécialistes",
                     "décideurs"], "default": "lecteur exigeant"},
        {"id": "agents", "label": "Agents du comité (cases à cocher)",
         "type": "multi", "options": agents_rows or ["Expert"],
         "default": agents_rows or ["Expert"]},
        {"id": "ton", "label": "Ton", "type": "single",
         "options": ["profond et dense", "cash et direct", "pédagogique",
                     "solennel"], "default": "profond et dense"},
        {"id": "longueur", "label": "Longueur par section", "type": "single",
         "options": ["600 mots", "900 mots", "1200 mots"],
         "default": "600 mots"},
        {"id": "priorite", "label": "Angle à renforcer", "type": "text",
         "options": [], "default": ""},
        {"id": "exigence", "label": "Exigence de finition", "type": "single",
         "options": ["excellence maximale (plus de relectures)",
                     "rapide et correct"], "default": "excellence maximale (plus de relectures)"},
    ]


async def generate(mission_id: int, llm) -> list:
    """Prépare les 8 questions : l'IA d'abord, repli rule-based sinon."""
    conn = db()
    camp = dict(conn.execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())
    mview = {}
    try:
        mview = json.loads(camp["master_json"] or "{}")
    except Exception:  # noqa: BLE001
        pass
    agent_names = ", ".join(
        r["name"] for r in conn.execute(
            "SELECT name FROM agents WHERE mission_id = ?",
            (mission_id,)).fetchall()) or "(aucun)"
    try:
        raw = await llm(mission_id, "IA MAÎTRE", [
            {"role": "system", "content": agents.get("QCM").format(
                count=config.QCM_COUNT, question=camp["question"],
                maitre=mview.get("maitre", "—"),
                type_contenu=mview.get("type_contenu", "—"),
                workflow=camp["workflow"] or "—",
                agents=agent_names)}],
            max_tokens=2200, temperature=0.6)
        data = extract_json(raw)
        questions = data.get("questions") if isinstance(data, dict) else None
        if not isinstance(questions, list) or not questions:
            raise ValueError("qcm vide")
    except Exception as exc:  # noqa: BLE001 — le QCM ne doit jamais bloquer
        log_event(mission_id, "IA MAÎTRE",
                  f"QCM : repli rule-based ({str(exc)[:120]})", "warn")
        questions = _default_questions(mission_id)
    questions = questions[:config.QCM_COUNT]
    for q in questions:
        if not isinstance(q, dict) or not q.get("label"):
            q.clear()
            q.update({"id": "q", "label": "Question", "type": "text",
                      "options": [], "default": ""})
        q.setdefault("id", f"q{abs(hash(str(q.get('label')))) % 9999}")
        q.setdefault("type", "single")
        q.setdefault("options", [])
        q.setdefault("default", "" if q["type"] == "text" else
                     (q["options"][0] if q["options"] else ""))
    _save(mission_id, questions, None)
    log_event(mission_id, "IA MAÎTRE",
              f"QCM interactif prêt : {len(questions)} questions", "ok")
    return questions


def apply(mission_id: int, answers: dict) -> str:
    """Enregistre les réponses et retourne le bloc de préférences injecté
    dans tous les prompts du comité."""
    questions = questions_for(mission_id)
    clean: dict = {}
    for q in questions:
        qid = str(q.get("id"))
        if qid in answers:
            value = answers[qid]
            if isinstance(value, list) and not value:
                value = q.get("default", "")
            clean[qid] = value
        else:
            clean[qid] = q.get("default", "")
    for key, value in answers.items():
        key = str(key)
        if key not in clean:
            clean[key] = value
    _save(mission_id, questions, clean)
    lignes = []
    by_id = {str(q.get("id")): q for q in questions}
    for qid, value in clean.items():
        label = by_id.get(qid, {}).get("label", qid) if isinstance(value, (str, list)) else qid
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value) or "(aucun)"
        if value in ("", None):
            continue
        lignes.append(f"- {label} : {value}")
    prefs = "\n".join(lignes) or "(aucune préférence : valeurs par défaut)"
    log_event(mission_id, "UNIVERSAL",
              f"QCM répondu ({len(clean)} réponses) — production en bulk", "ok")
    return prefs


def prefs_view(mission_id: int) -> str:
    answers = answers_of(mission_id)
    if not answers:
        return "(aucune préférence : valeurs par défaut)"
    questions = questions_for(mission_id)
    by_id = {str(q.get("id")): q for q in questions}
    lignes = []
    for qid, value in answers.items():
        label = by_id.get(qid, {}).get("label", qid)
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value) or "(aucun)"
        if value in ("", None):
            continue
        lignes.append(f"- {label} : {value}")
    return "\n".join(lignes) or "(aucune préférence : valeurs par défaut)"

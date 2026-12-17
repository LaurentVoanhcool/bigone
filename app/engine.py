"""Moteur UNIVERSAL : question → IA maître → [QCM interactif] → production
en bulk (parallèle sur le pool de clés) → effets du workflow choisi (débat
contradictoire, fact-check, double relecture) → comité de lecture →
assemblage article + rapport. Le rapport ne peut jamais rester vide."""
from __future__ import annotations

import asyncio
import json

from . import agents, animation, config, master, qcm, timemag, typo
from .db import db, log_event
from .dispatcher import dispatcher, extract_json

RUNNING: dict[int, asyncio.Task] = {}


def _set(mission_id: int, **fields) -> None:
    sets = ", ".join(f"{k} = ?" for k in fields)
    db().execute(f"UPDATE missions SET {sets} WHERE id = ?",
                 (*fields.values(), mission_id))
    db().commit()


def _camp(mission_id: int) -> dict:
    return dict(db().execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())


async def _llm(mission_id: int, who: str, messages: list[dict], **kw) -> str:
    text, _ = await dispatcher.call(messages, **kw)
    log_event(mission_id, who, "réponse reçue")
    return text


async def _produce_one(mission_id: int, part: dict, agent: dict,
                       mview: dict, prefs: str) -> None:
    conn = db()
    conn.execute("UPDATE parts SET status = 'writing' WHERE id = ?",
                 (part["id"],))
    conn.commit()
    log_event(mission_id, agent["name"], f"Écrit : {part['title']}")
    content = await _llm(mission_id, agent["name"], [
        {"role": "system", "content": agents.EXPERT.format(
            name=agent["name"], domain=agent["domain"], angle=agent["angle"],
            question=_camp(mission_id)["question"],
            context=_camp(mission_id)["context"] or "(aucun)",
            type_contenu=mview.get("type_contenu", "article de fond"),
            public=mview.get("public", "lecteur curieux"),
            strategie=mview.get("strategie", ""),
            prefs=prefs,
            n=part["n"], title=part["title"], angle_section=part["angle"] or part["title"],
            section_type=part["section_type"], min_words=config.MIN_WORDS,
            style=config.STYLE_LINE, editorial=config.EDITORIAL_LINE)}],
        max_tokens=2600, temperature=0.8)
    content = typo.fix(content)
    conn.execute("UPDATE parts SET content = ?, status = 'written' WHERE id = ?",
                 (content, part["id"]))
    conn.commit()


async def _contradictoire(mission_id: int, part: dict, agent: dict,
                          critique: dict, mview: dict, prefs: str) -> None:
    log_event(mission_id, critique["name"],
              f"Conteste : {part['title']} (workflow débat)", "warn")
    raw = await _llm(mission_id, critique["name"], [
        {"role": "system", "content": agents.CONTRADICTOIRE.format(
            question=_camp(mission_id)["question"],
            critique=critique["name"], domaine=critique["domain"],
            title=part["title"], auteur=agent["name"],
            section_type=part["section_type"], texte=(part["content"] or "")[:7000])}],
        max_tokens=700, temperature=0.7)
    consigne = ""
    for line in raw.splitlines():
        if line.strip().upper().startswith("CONSIGNE"):
            consigne = line.split(":", 1)[1].strip()
    if not consigne:
        consigne = "intégrer la contradiction ci-dessus"
    content = await _llm(mission_id, agent["name"], [
        {"role": "system", "content": agents.REWRITE.format(
            name=agent["name"], domain=agent["domain"],
            title=part["title"], moyenne="—",
            consignes=f"{consigne} — contradiction : {raw[:400]}",
            texte=part["content"] or "", min_words=config.MIN_WORDS,
            style=config.STYLE_LINE)}],
        max_tokens=2600, temperature=0.8)
    conn = db()
    conn.execute(
        "UPDATE parts SET content = ?, status = 'débat',"
        " note = note || ? WHERE id = ?",
        (typo.fix(content), f" | débat : {critique['name']}", part["id"]))
    conn.commit()


async def _factcheck(mission_id: int) -> None:
    conn = db()
    parts = [dict(r) for r in conn.execute(
        "SELECT n, content FROM parts WHERE mission_id = ? AND content IS NOT NULL"
        " ORDER BY n", (mission_id,)).fetchall()]
    claims = []
    for p in parts:
        for sentence in (p["content"] or "").split(". "):
            sentence = sentence.strip()
            if len(sentence) > 80 and any(c.isdigit() for c in sentence):
                claims.append(f"n°{p['n']} | {sentence[:300]}")
    if not claims:
        return
    raw = await _llm(mission_id, "FACT-CHECKER", [
        {"role": "system", "content": agents.FACTCHECK.format(
            question=_camp(mission_id)["question"],
            claims="\n".join(claims[:40]))}],
        max_tokens=1400, temperature=0.3)
    data = extract_json(raw)
    problems = [p for p in (data.get("problems") or [])
                if isinstance(p, dict) and p.get("verdict") != "ok"] \
        if isinstance(data, dict) else []
    for p in problems[:20]:
        try:
            num = int(p.get("n"))
        except (TypeError, ValueError):
            continue
        conn.execute("UPDATE parts SET status = 'fact-check', note = note || ?"
                     " WHERE mission_id = ? AND n = ?",
                     (f" | fact-check : {str(p.get('verdict'))[:40]} — "
                      f"{str(p.get('fix'))[:160]}", mission_id, num))
    conn.commit()
    log_event(mission_id, "FACT-CHECKER",
              f"{len(claims)} affirmation(s) vérifiée(s) : "
              f"{len(problems)} problème(s)", "warn" if problems else "ok")


async def _review_one(mission_id: int, part: dict, mview: dict,
                      prefs: str) -> None:
    camp = _camp(mission_id)
    raw = await _llm(mission_id, "COMITÉ DE LECTURE", [
        {"role": "system", "content": agents.CRITIQUE.format(
            question=camp["question"], title=part["title"],
            agent=part["agent"], texte=(part["content"] or "")[:8000],
            style_ref=config.STYLE_LINE,
            public=mview.get("public", "lecteur curieux"))}],
        max_tokens=900, temperature=0.4)
    data = extract_json(raw)
    scores = data.get("scores", {}) if isinstance(data, dict) else {}
    try:
        moyenne = float(data.get("moyenne") or sum(
            v for v in scores.values() if isinstance(v, (int, float)))
            / max(1, len(scores)))
    except (TypeError, ValueError, ZeroDivisionError):
        moyenne = 7.0
    conn = db()
    if moyenne < config.REWRITE_THRESHOLD:
        consignes = str(data.get("consignes") or data.get("raisons") or "")
        agent = dict(conn.execute(
            "SELECT * FROM agents WHERE mission_id = ? AND name = ?",
            (mission_id, part["agent"])).fetchone() or
            {"name": part["agent"], "domain": "expert"})
        log_event(mission_id, "COMITÉ DE LECTURE",
                  f"« {part['title']} » : {moyenne}/10 → réécriture", "warn")
        content = await _llm(mission_id, part["agent"], [
            {"role": "system", "content": agents.REWRITE.format(
                name=agent["name"], domain=agent["domain"],
                title=part["title"], moyenne=moyenne, consignes=consignes,
                texte=part["content"] or "", min_words=config.MIN_WORDS,
                style=config.STYLE_LINE)}],
            max_tokens=2600, temperature=0.8)
        conn.execute(
            "UPDATE parts SET content = ?, score = ?, status = 'rewritten',"
            " note = ? WHERE id = ?",
            (typo.fix(content), moyenne, consignes[:300], part["id"]))
    else:
        conn.execute(
            "UPDATE parts SET score = ?, status = 'validated', note = ?"
            " WHERE id = ?",
            (moyenne, str(data.get("raisons", ""))[:300] if isinstance(data, dict) else "",
             part["id"]))
        log_event(mission_id, "COMITÉ DE LECTURE",
                  f"« {part['title']} » : {moyenne}/10 validé", "ok")
    conn.commit()


async def _assemble(mission_id: int, mview: dict) -> None:
    conn = db()
    parts = [dict(r) for r in conn.execute(
        "SELECT * FROM parts WHERE mission_id = ? AND content IS NOT NULL"
        " ORDER BY n", (mission_id,)).fetchall()]
    camp = _camp(mission_id)
    section_types = []
    for p in parts:
        if p["section_type"] not in section_types:
            section_types.append(p["section_type"])
    workflow = camp["workflow"] or config.DEFAULT_WORKFLOW
    data: dict = {}
    try:
        raw = await _llm(mission_id, "ÉDITEUR", [
            {"role": "system", "content": agents.EDITEUR.format(
                done=len(parts), question=camp["question"],
                type_contenu=mview.get("type_contenu", ""),
                public=mview.get("public", ""),
                workflow=workflow,
                sections=" ; ".join(f"n°{p['n']} {p['title']}" for p in parts),
                s1=section_types[0] if section_types else "constat",
                s2=section_types[1] if len(section_types) > 1 else "mécanisme")}],
            max_tokens=1600, temperature=0.6)
        parsed = extract_json(raw)
        if isinstance(parsed, dict) and (parsed.get("edito") or parsed.get("titre")):
            data = parsed
    except Exception as exc:  # noqa: BLE001 — l'assemblage ne doit jamais échouer
        log_event(mission_id, "ÉDITEUR", f"Appel échoué : {str(exc)[:150]}", "warn")
    if not data:
        log_event(mission_id, "ÉDITEUR",
                  "Repli rule-based : édito assemblé depuis les sections", "warn")
        data = {
            "titre": camp["question"][:200],
            "chapo": f"{len(parts)} sections produites par le comité multi-agents.",
            "edito": "Ce dossier a été produit par un comité d'experts recrutés "
                     f"spécifiquement pour la question « {camp['question']} ».",
            "conclusion": "",
            "sections_intro": {s: "" for s in section_types},
        }

    article_html_parts = [f"<h1>{data.get('titre', camp['question'])}</h1>",
                          f"<p class=chapo>{data.get('chapo', '')}</p>",
                          f"<div class=edito>{data.get('edito', '')}</div>"]
    for s in section_types:
        intro = (data.get("sections_intro") or {}).get(s, "")
        article_html_parts.append(f"<h2>{s}</h2>")
        if intro:
            article_html_parts.append(f"<p class=chapo>{intro}</p>")
        for p in [x for x in parts if x["section_type"] == s]:
            paras = "".join(f"<p>{q}</p>"
                            for q in (p["content"] or "").split("\n\n") if q.strip())
            article_html_parts.append(
                f"<article><h3>{p['n']}. {p['title']}</h3>"
                f"<p class=meta>{p['agent']}"
                + (f" — {p['score']}/10" if p["score"] is not None else "")
                + f"</p>{paras}</article>")
    if data.get("conclusion"):
        article_html_parts.append(f"<h2>Conclusion</h2><p>{data['conclusion']}</p>")
    article_html = "\n".join(article_html_parts)
    article_md = "\n\n".join(
        [f"# {data.get('titre', camp['question'])}", data.get("chapo", ""),
         data.get("edito", "")]
        + [p["content"] or "" for p in parts]
        + ([f"## Conclusion", data["conclusion"]] if data.get("conclusion") else []))

    rapport = _rapport_rule_based(camp, parts, mview)
    db().execute(
        "UPDATE missions SET article = ?, article_html = ?, rapport = ?,"
        " status = 'done', phase = 'terminée', finished_at = datetime('now')"
        " WHERE id = ?",
        (article_md, article_html, rapport, mission_id))
    db().commit()
    log_event(mission_id, "ÉDITEUR",
              f"Article et rapport publiés : {len(parts)} sections", "ok")


async def _run_impl(mission_id: int) -> None:
    _set(mission_id, status="running")
    mview = master.view(mission_id)
    if not mview:
        mview = await master.plan(mission_id, _llm)
        await qcm.generate(mission_id, _llm)
        _set(mission_id, status="qcm", phase="qcm interactif")
        log_event(mission_id, "UNIVERSAL",
                  "En attente du QCM interactif (ou « tout remplir par défaut »)")
        return
    if not qcm.answers_of(mission_id) and qcm.questions_for(mission_id):
        _set(mission_id, status="qcm", phase="qcm interactif")
        return
    prefs = qcm.prefs_view(mission_id)
    workflow = _camp(mission_id)["workflow"] or config.DEFAULT_WORKFLOW
    conn = db()
    parts = [dict(r) for r in conn.execute(
        "SELECT * FROM parts WHERE mission_id = ? AND content IS NULL"
        " ORDER BY n", (mission_id,)).fetchall()]
    agents_rows = {a["name"]: dict(a) for a in conn.execute(
        "SELECT * FROM agents WHERE mission_id = ?", (mission_id,)).fetchall()}
    if not agents_rows:
        agents_rows = {"Expert": {"name": "Expert", "domain": "expert",
                                  "angle": ""}}
    sem = asyncio.Semaphore(config.MAX_PARALLEL_AGENTS)

    async def produce(part: dict) -> None:
        agent = agents_rows.get(part["agent"]) or {
            "name": part["agent"] or "Expert", "domain": "expert",
            "angle": part["title"]}
        async with sem:
            await _produce_one(mission_id, part, agent, mview, prefs)

    _set(mission_id, phase=f"production ({workflow})")
    await asyncio.gather(*(produce(p) for p in parts))

    written = [dict(r) for r in conn.execute(
        "SELECT * FROM parts WHERE mission_id = ? AND content IS NOT NULL"
        " ORDER BY n", (mission_id,)).fetchall()]
    if workflow in ("investigation", "audit"):
        _set(mission_id, phase="fact-check")
        await _factcheck(mission_id)
    if workflow == "debat":
        _set(mission_id, phase="débat contradictoire")
        names = list(agents_rows)
        for i, part in enumerate(written):
            agent = agents_rows.get(part["agent"]) or {
                "name": part["agent"] or "Expert", "domain": "expert",
                "angle": ""}
            critique = agents_rows[names[(i + 1) % len(names)]]
            if critique["name"] == agent["name"]:
                continue
            await _contradictoire(mission_id, part, agent, critique, mview, prefs)
    if workflow == "comite":
        _set(mission_id, phase="double relecture")
        for part in written:
            part = dict(conn.execute(
                "SELECT * FROM parts WHERE id = ?", (part["id"],)).fetchone())
            await _review_one(mission_id, part, mview, prefs)
    _set(mission_id, phase="comité de lecture")
    reviewed = [dict(r) for r in conn.execute(
        "SELECT * FROM parts WHERE mission_id = ? AND score IS NULL"
        " AND content IS NOT NULL ORDER BY n", (mission_id,)).fetchall()]
    sem2 = asyncio.Semaphore(config.MAX_PARALLEL_AGENTS)

    async def review(part: dict) -> None:
        async with sem2:
            await _review_one(mission_id, part, mview, prefs)

    await asyncio.gather(*(review(p) for p in reviewed))
    _set(mission_id, phase="assemblage")
    await _assemble(mission_id, mview)
    options = json.loads(_camp(mission_id)["options"] or "{}")
    if options.get("animation", True):
        _set(mission_id, phase="animation")
        await animation.build(mission_id, _llm)
    if options.get("time_magazine", True):
        _set(mission_id, phase="super time magazine")
        try:
            await timemag.build(mission_id, _llm)
        except Exception as exc:  # noqa: BLE001 — les images ne bloquent jamais
            log_event(mission_id, "SUPER TIME MAGAZINE",
                      f"Échec des images (non bloquant) : {str(exc)[:150]}", "warn")
    _set(mission_id, phase="terminée")


def _rapport_rule_based(camp: dict, parts: list[dict], mview: dict) -> str:
    lignes = [f"Rapport du comité — mission n°{camp['id']} : {camp['question']}", ""]
    lignes.append(f"Type de contenu : {mview.get('type_contenu', '—')} · "
                  f"Public : {mview.get('public', '—')} · "
                  f"Workflow : {camp['workflow'] or '—'}")
    lignes.append(f"Maître : {mview.get('maitre', '—')} · "
                  f"Stratégie : {mview.get('strategie', '—')}")
    lignes.append("")
    for p in parts:
        note = f"{p['score']}/10" if p["score"] is not None else "non noté"
        lignes.append(f"n°{p['n']} — {p['title']} · {p['agent']} · {note} · {p['status']}")
    if not parts:
        lignes.append("Aucune section produite : voir journal de la mission.")
    return "\n".join(lignes)


async def _run(mission_id: int) -> None:
    try:
        await _run_impl(mission_id)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log_event(mission_id, "DISPATCHEUR",
                  f"Mission arrêtée : {str(exc)[:200]}", "error")
        _set(mission_id, status="error", phase=f"erreur : {str(exc)[:150]}")


def start(mission_id: int) -> bool:
    if mission_id in RUNNING and not RUNNING[mission_id].done():
        return False
    RUNNING[mission_id] = asyncio.get_event_loop().create_task(_run(mission_id))
    return True


def cancel(mission_id: int) -> None:
    task = RUNNING.get(mission_id)
    if task and not task.done():
        task.cancel()
    log_event(mission_id, "DISPATCHEUR", "Mission annulée par l'utilisateur", "warn")

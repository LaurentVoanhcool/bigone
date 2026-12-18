"""Moteur BIGONE : demande → reformulation claire → IA maître → [QCM
interactif] → recherche multi-moteurs (agents par angle) → production en bulk
parallèle → effets du workflow → comité de lecture avec boucles de réécriture
→ assemblage → animation → SUPER TIME MAGAZINE. Une section refaite à la
demande ne relance que ce qui est nécessaire."""
from __future__ import annotations

import asyncio
import json
import re
from html import escape as _hesc
from pathlib import Path

from . import agents, animation, config, master, qcm, research, styles, timemag, typo
from .db import db, log_event
from .dispatcher import dispatcher, extract_json

RUNNING: dict[int, asyncio.Task] = {}
REDO: set[int] = set()


def _set(mission_id: int, **fields) -> None:
    sets = ", ".join(f"{k} = ?" for k in fields)
    db().execute(f"UPDATE missions SET {sets} WHERE id = ?",
                 (*fields.values(), mission_id))
    db().commit()


def _camp(mission_id: int) -> dict:
    return dict(db().execute("SELECT * FROM missions WHERE id = ?",
                             (mission_id,)).fetchone())


def _options(mission_id: int) -> dict:
    try:
        return json.loads(_camp(mission_id)["options"] or "{}")
    except Exception:  # noqa: BLE001
        return {}


async def _llm(mission_id: int, who: str, messages: list[dict], **kw) -> str:
    strong = kw.pop("strong", False)
    text, _ = await dispatcher.call(messages, strong=strong, **kw)
    log_event(mission_id, who, "réponse reçue"
              + (" (modèle fort)" if strong else ""))
    return text


async def _llm_long(mission_id: int, who: str, messages: list[dict], **kw) -> str:
    """Grand contenu : la réponse tronquée (finish_reason « length ») est
    automatiquement continuée et fusionnée par le dispatcher."""
    text = await dispatcher.call_long(messages, **kw)
    log_event(mission_id, who, "réponse reçue (continuation automatique si tronquée)")
    return text


def _prefs(mission_id: int, base: str) -> str:
    """Préférences QCM + consignes libres écrites dans le formulaire."""
    consignes = str(_options(mission_id).get("consignes") or "").strip()
    if consignes:
        return f"{base}\n- Consignes libres du formulaire : {consignes[:800]}"
    return base


def _safe_rel_path(p: str) -> str:
    """Chemin relatif sûr pour écrire un fichier généré (pas de .., pas d'absolu)."""
    parts = [seg for seg in (p or "").replace("\\", "/").split("/")
             if seg not in ("", ".", "..")]
    return "/".join(parts)[:160]


def _strip_fences(text: str) -> str:
    """Le modèle entoure parfois le fichier d'un bloc markdown : on le retire."""
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[^\n]*\n", "", text)
        text = re.sub(r"\n?```\s*$", "", text)
    return text.strip()


def _code_dir(mission_id: int) -> Path:
    d = config.MEDIA_DIR / "code" / f"mission_{mission_id}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _head_of(path: Path, chars: int = 2000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:chars]
    except OSError:
        return "(fichier absent)"


async def _reformulate(mission_id: int) -> dict:
    """Item 5 : on reformule clairement la demande AVANT toute action."""
    camp = _camp(mission_id)
    if camp["question_claire"]:
        try:
            return json.loads(camp["sous_questions"] or "[]")
        except Exception:  # noqa: BLE001
            return []
    data: dict = {}
    try:
        raw = await _llm(mission_id, "REFORMULATEUR", [
            {"role": "system", "content": agents.get("REFORMULATEUR").format(
                question=camp["question"],
                context=(camp["context"] or "(aucun)")[:3000])}],
            max_tokens=900, temperature=0.4)
        parsed = extract_json(raw)
        if isinstance(parsed, dict) and parsed.get("question_claire"):
            data = parsed
    except Exception as exc:  # noqa: BLE001
        log_event(mission_id, "REFORMULATEUR",
                  f"Repli : question conservée telle quelle ({str(exc)[:100]})",
                  "warn")
    question_claire = str(data.get("question_claire") or camp["question"])[:500]
    sous = [str(q)[:200] for q in (data.get("sous_questions") or [])
            if isinstance(q, str) and q.strip()][:4]
    _set(mission_id, question_claire=question_claire,
         sous_questions=json.dumps(sous, ensure_ascii=False))
    log_event(mission_id, "REFORMULATEUR",
              f"Question reformulée : « {question_claire[:160]} »"
              + (f" — {len(sous)} sous-question(s)" if sous else ""), "ok")
    return sous


CREATION_TYPES = config.FICTION_WORDS


def _contrat_txt(mission_id: int) -> str:
    """Le contrat de livrable, en texte injectable dans les prompts de
    réécriture : « je veux un X » reste verrouillé pendant les relectures."""
    contrat = master.view(mission_id).get("contrat") or {}
    return master._contrat_text(contrat)


def _is_creation(mview: dict, workflow: str) -> bool:
    """La mission produit-elle une ŒUVRE (fiction, grande forme narrative)
    plutôt qu'un document ? Le contrat de livrable décide — plus le
    workflow seul : un roman exige longform, mais longform ne fait pas
    d'une demande de document une œuvre."""
    if workflow == "code":
        return False
    contrat = mview.get("contrat") or {}
    if contrat.get("kind") == "oeuvre":
        return True
    type_contenu = (mview.get("type_contenu") or "").lower()
    return any(t in type_contenu for t in CREATION_TYPES)


async def _produce_one(mission_id: int, part: dict, agent: dict,
                       mview: dict, prefs: str, resume: str = "") -> None:
    conn = db()
    conn.execute("UPDATE parts SET status = 'writing' WHERE id = ?",
                 (part["id"],))
    conn.commit()
    log_event(mission_id, agent["name"], f"Écrit : {part['title']}")
    camp = _camp(mission_id)
    question = camp["question_claire"] or camp["question"]
    docs_rows = research.retrieve(mission_id, part["title"], limit=5,
                                  question=question)
    docs = "\n".join(f"- [{d['kind']}] {d['title']} ({d['url']}\n  {d['body'][:1400]}"
                     for d in docs_rows) or \
        "(aucune documentation trouvée : écris un constat honnête, n'invente aucun fait)"
    sources_txt = "\n".join(
        f"- [{s['kind']}] {s['title']} — {s['url']}"
        for s in research.sources_for(mission_id, limit=25)) or "(aucune trace)"
    creation = _is_creation(mview, camp["workflow"] or config.DEFAULT_WORKFLOW)
    prompt_name = "EXPERT_CREATION" if creation else "EXPERT"
    content = await _llm_long(mission_id, agent["name"], [
        {"role": "system", "content": agents.get(prompt_name).format(
            name=agent["name"], domain=agent["domain"], angle=agent["angle"],
            question=question,
            context=camp["context"] or "(aucun)",
            type_contenu=mview.get("type_contenu", "article de fond"),
            contrat=_contrat_txt(mission_id),
            public=mview.get("public", "lecteur curieux"),
            strategie=mview.get("strategie", ""),
            prefs=prefs, docs=docs, sources=sources_txt,
            resume=resume.strip() or "(première section — tu ouvres l'ouvrage)",
            n=part["n"], title=part["title"],
            angle_section=part["angle"] or part["title"],
            section_type=part["section_type"],
            min_words=int(_options(mission_id).get("min_words", config.MIN_WORDS)),
            style=config.STYLE_LINE, editorial=config.EDITORIAL_LINE)}],
        max_tokens=2600, temperature=0.8)
    content = typo.fix(content)
    conn.execute(
        "UPDATE parts SET content = ?, summary = ?, status = 'written'"
        " WHERE id = ?",
        (content, _resume_of(content), part["id"]))
    conn.commit()


def _resume_of(content: str) -> str:
    """Résumé glissant rule-based : 400 premiers caractères aplanis."""
    aplati = " ".join((content or "").split())
    return aplati[:400] + ("…" if len(aplati) > 400 else "")


async def _contradictoire(mission_id: int, part: dict, agent: dict,
                          critique: dict, mview: dict, prefs: str) -> None:
    log_event(mission_id, critique["name"],
              f"Conteste : {part['title']} (workflow débat)", "warn")
    raw = await _llm(mission_id, critique["name"], [
        {"role": "system", "content": agents.get("CONTRADICTOIRE").format(
            question=_camp(mission_id)["question_claire"]
            or _camp(mission_id)["question"],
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
        {"role": "system", "content": agents.get("REWRITE").format(
            name=agent["name"], domain=agent["domain"],
            title=part["title"], moyenne="—",
            consignes=f"{consigne} — contradiction : {raw[:400]}",
            contrat=_contrat_txt(mission_id),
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
            noms = re.findall(r"\b[A-ZÀ-Þ][a-zà-ÿ]{2,}(?:\s+"
                              r"[A-ZÀ-Þ][a-zà-ÿ]{1,})+", sentence)
            if len(sentence) > 80 and (any(c.isdigit() for c in sentence)
                                       or len(noms) >= 1):
                claims.append(f"n°{p['n']} | {sentence[:300]}")
    if not claims:
        return
    raw = await _llm(mission_id, "FACT-CHECKER", [
        {"role": "system", "content": agents.get("FACTCHECK").format(
            question=_camp(mission_id)["question_claire"]
            or _camp(mission_id)["question"],
            claims="\n".join(claims[:60]))}],
        max_tokens=1400, temperature=0.3, strong=True)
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
                     (f" | instruction : fact-check {str(p.get('verdict'))[:40]}"
                      f" — corrige : {str(p.get('fix'))[:160]}",
                      mission_id, num))
    conn.commit()
    log_event(mission_id, "FACT-CHECKER",
              f"{len(claims)} affirmation(s) vérifiée(s) : "
              f"{len(problems)} problème(s)"
              + (" → réécriture forcée des sections touchées" if problems else ""),
              "warn" if problems else "ok")


async def _review_one(mission_id: int, part: dict, mview: dict,
                      prefs: str) -> None:
    """Comité de lecture avec boucle de réflexion : tant que la note est
    faible, l'agent reprend son texte en pensant différemment (max
    config.REWRITE_MAX_ROUNDS tours)."""
    camp = _camp(mission_id)
    question = camp["question_claire"] or camp["question"]
    conn = db()
    content = part["content"] or ""
    creation = _is_creation(mview, camp["workflow"] or config.DEFAULT_WORKFLOW)
    critique_name = "CRITIQUE_CREATION" if creation else "CRITIQUE"
    for round_i in range(config.REWRITE_MAX_ROUNDS + 1):
        raw = await _llm(mission_id, "COMITÉ DE LECTURE", [
            {"role": "system", "content": agents.get(critique_name).format(
                question=question, title=part["title"],
                agent=part["agent"], texte=content[:8000],
                style_ref=config.STYLE_LINE,
                public=mview.get("public", "lecteur curieux"))}],
            max_tokens=900, temperature=0.4, strong=True)
        data = extract_json(raw)
        if not isinstance(data, dict):
            log_event(mission_id, "COMITÉ DE LECTURE",
                      "Réponse inexploitable (JSON illisible) → note de secours 7/10",
                      "warn")
            data = {}
        scores = data.get("scores") if isinstance(data.get("scores"), dict) else {}
        vals = [v for v in scores.values() if isinstance(v, (int, float))]
        if data.get("moyenne") is None and not vals:
            moyenne = 7.0
        else:
            try:
                moyenne = float(data.get("moyenne") or sum(vals) / max(1, len(vals)))
            except (TypeError, ValueError):
                moyenne = 7.0
        force_factcheck = (" | instruction : fact-check"
                           in (part.get("note") or "")) and round_i == 0
        if (moyenne >= config.REWRITE_THRESHOLD and not force_factcheck) \
                or round_i == config.REWRITE_MAX_ROUNDS:
            conn.execute(
                "UPDATE parts SET score = ?, status = 'validated', note = ?"
                " WHERE id = ?",
                (moyenne, str(data.get("raisons", ""))[:300], part["id"]))
            conn.commit()
            log_event(mission_id, "COMITÉ DE LECTURE",
                      f"« {part['title']} » : {moyenne}/10 validé", "ok")
            return
        consignes = str(data.get("consignes") or data.get("raisons") or "")
        agent = dict(conn.execute(
            "SELECT * FROM agents WHERE mission_id = ? AND name = ?",
            (mission_id, part["agent"])).fetchone() or
            {"name": part["agent"], "domain": "expert"})
        instruction = part["note"].split(" | instruction : ")[-1] \
            if " | instruction : " in part["note"] else ""
        log_event(mission_id, "COMITÉ DE LECTURE",
                  f"« {part['title']} » : {moyenne}/10 → réflexion et réécriture"
                  f" (tour {round_i + 1}/{config.REWRITE_MAX_ROUNDS})", "warn")
        content = await _llm(mission_id, part["agent"], [
            {"role": "system", "content": agents.get("REWRITE").format(
                name=agent["name"], domain=agent["domain"],
                title=part["title"], moyenne=moyenne,
                consignes=(f"{instruction} — " if instruction else "")
                + f"{consignes} — change d'approche, pense différemment, "
                "cherche l'angle qui rend le texte réellement bon",
                contrat=_contrat_txt(mission_id),
                texte=content, min_words=config.MIN_WORDS,
                style=config.STYLE_LINE)}],
            max_tokens=2600, temperature=0.85)
        content = typo.fix(content)
        conn.execute("UPDATE parts SET content = ?, status = 'rewritten'"
                     " WHERE id = ?", (content, part["id"]))
        conn.commit()
    conn.execute("UPDATE parts SET score = 5.0, status = 'flagged_review'"
                 " WHERE id = ?", (part["id"],))
    conn.commit()


def _inline_md(t: str) -> str:
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<i>\1</i>", t)
    return t


def _md_html(text: str) -> str:
    """Mini-markdown des textes publiés : listes à puces (*, -, •), gras,
    italique, séparations de paragraphes — une liste ne finit plus en un
    seul pavé <p> illisible."""
    out: list[str] = []
    in_list = False
    for ln in (text or "").strip().split("\n"):
        l = ln.strip()
        if not l:
            if in_list:
                out.append("</ul>")
                in_list = False
            continue
        m = re.match(r"^(\*|-|•)\s+(.*)", l)
        if m:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline_md(m.group(2))}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        out.append(f"<p>{_inline_md(l)}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


async def _assemble(mission_id: int, mview: dict) -> None:
    conn = db()
    parts = [dict(r) for r in conn.execute(
        "SELECT * FROM parts WHERE mission_id = ? AND content IS NOT NULL"
        " ORDER BY n", (mission_id,)).fetchall()]
    camp = _camp(mission_id)
    question = camp["question_claire"] or camp["question"]
    section_types = []
    for p in parts:
        if p["section_type"] not in section_types:
            section_types.append(p["section_type"])
    workflow = camp["workflow"] or config.DEFAULT_WORKFLOW
    detail: list[str] = []
    budget = 12000
    for p in parts:
        extrait = (p["content"] or "").strip()
        if not extrait:
            continue
        bloc = (f"n°{p['n']} [{p['section_type']}] « {p['title']} » "
                f"par {p['agent']} :\n{extrait}")
        if len(bloc) > 1500:
            bloc = bloc[:1500] + "… [extrait tronqué]"
        detail.append(bloc[:max(200, budget)] if budget <= len(bloc) else bloc)
        budget -= len(bloc)
        if budget <= 0:
            break
    sections_detail = "\n\n".join(detail) or "(sections indisponibles)"
    creation = _is_creation(mview, workflow)
    data: dict = {}
    try:
        editeur_name = "EDITEUR_CREATION" if creation else "EDITEUR"
        raw = await _llm(mission_id, "ÉDITEUR", [
            {"role": "system", "content": agents.get(editeur_name).format(
                done=len(parts), question=question,
                type_contenu=mview.get("type_contenu", ""),
                public=mview.get("public", ""),
                workflow=workflow,
                sections=sections_detail,
                s1=section_types[0] if section_types else "constat",
                s2=section_types[1] if len(section_types) > 1 else "mécanisme")}],
            max_tokens=2400, temperature=0.6, strong=True)
        parsed = extract_json(raw)
        if isinstance(parsed, dict) and (parsed.get("edito") or parsed.get("titre")):
            data = parsed
    except Exception as exc:  # noqa: BLE001 — l'assemblage ne doit jamais échouer
        log_event(mission_id, "ÉDITEUR", f"Appel échoué : {str(exc)[:150]}", "warn")
    if not data:
        log_event(mission_id, "ÉDITEUR",
                  "Repli rule-based : édito assemblé depuis les sections", "warn")
        if creation:
            data = {"titre": question[:200], "chapo": "", "edito": "",
                    "conclusion": "", "sections_intro": {}}
        else:
            data = {
                "titre": question[:200],
                "chapo": f"{len(parts)} sections produites par le comité multi-agents.",
                "edito": "Ce dossier a été produit par un comité d'experts recrutés "
                         f"spécifiquement pour la question « {question} ».",
                "conclusion": "",
                "sections_intro": {s: "" for s in section_types},
            }

    article_html_parts = [f"<h1>{data.get('titre', question)}</h1>",
                          f"<p class=chapo>{data.get('chapo', '')}</p>",
                          f"<div class=edito>{_md_html(data.get('edito', ''))}</div>"]
    if creation:
        for p in parts:
            paras = _md_html(p["content"] or "")
            article_html_parts.append(
                f"<article><h3>{p['title']}</h3>{paras}</article>")
    else:
        for s in section_types:
            intro = (data.get("sections_intro") or {}).get(s, "")
            article_html_parts.append(f"<h2>{s}</h2>")
            if intro:
                article_html_parts.append(f"<p class=chapo>{intro}</p>")
            for p in [x for x in parts if x["section_type"] == s]:
                paras = _md_html(p["content"] or "")
                article_html_parts.append(
                    f"<article><h3>{p['n']}. {p['title']}</h3>"
                    f"<p class=meta>{p['agent']}"
                    + (f" — {p['score']}/10" if p["score"] is not None else "")
                    + f"</p>{paras}</article>")
    if data.get("conclusion"):
        article_html_parts.append(
            f"<h2>Conclusion</h2>{_md_html(data['conclusion'])}")
    sources = research.sources_for(mission_id, limit=30)
    if sources and not creation:
        liens = "".join(
            f'<li><a href="{s["url"]}">{s["title"]}</a> <span class=meta>'
            f'[{s["kind"]}]</span></li>'
            for s in sources if s["url"])
        if liens:
            article_html_parts.append(
                f"<h2>Sources consultées</h2><ol class=sources>{liens}</ol>")
    article_html = "\n".join(article_html_parts)
    article_md = "\n\n".join(
        [f"# {data.get('titre', question)}", data.get("chapo", ""),
         data.get("edito", "")]
        + [p["content"] or "" for p in parts]
        + ([f"## Conclusion", data["conclusion"]] if data.get("conclusion") else [])
        + (([f"## Sources consultées"] + [
            f"- [{s['title']}]({s['url']}) ({s['kind']})"
            for s in sources if s["url"]])
           if any(s["url"] for s in sources) and not creation else []))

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
    redo = mission_id in REDO
    camp = _camp(mission_id)
    await _reformulate(mission_id)
    mview = master.view(mission_id)
    if not mview:
        mview = await master.plan(mission_id, _llm)
        await qcm.generate(mission_id, _llm)
        _set(mission_id, status="qcm", phase="qcm interactif")
        log_event(mission_id, "BIGONE",
                  "En attente du QCM interactif (ou « tout remplir par défaut »)")
        return
    if not qcm.answers_of(mission_id) and qcm.questions_for(mission_id):
        _set(mission_id, status="qcm", phase="qcm interactif")
        return
    prefs = _prefs(mission_id, qcm.prefs_view(mission_id))
    choix_workflow = str(qcm.answers_of(mission_id).get("workflow") or "").strip()
    if choix_workflow in config.WORKFLOWS:
        if choix_workflow != (_camp(mission_id)["workflow"] or ""):
            _set(mission_id, workflow=choix_workflow)
            log_event(mission_id, "BIGONE",
                      f"Workflow choisi au QCM : {choix_workflow}", "ok")
    workflow = _camp(mission_id)["workflow"] or config.DEFAULT_WORKFLOW
    conn = db()
    camp = _camp(mission_id)
    question_travail = camp["question_claire"] or camp["question"]
    sous_early = []
    try:
        sous_early = json.loads(camp["sous_questions"] or "[]")
    except Exception:  # noqa: BLE001
        pass
    style_task = styles.start_style_images(
        mission_id, question_travail,
        (sous_early or []) + [p["angle"] for p in conn.execute(
            "SELECT DISTINCT angle FROM parts WHERE mission_id = ? AND angle"
            " != ''", (mission_id,)).fetchall()])
    if not redo and workflow != "code" \
            and not _is_creation(mview, workflow):
        n_sources = conn.execute(
            "SELECT COUNT(*) FROM sources WHERE mission_id = ?",
            (mission_id,)).fetchone()[0]
        if n_sources == 0:
            _set(mission_id, phase="recherche multi-moteurs")
            sous = []
            try:
                sous = json.loads(_camp(mission_id)["sous_questions"] or "[]")
            except Exception:  # noqa: BLE001
                pass
            n = await research.gather(                mission_id, _camp(mission_id)["question_claire"]
                or _camp(mission_id)["question"], sous)
            log_event(mission_id, "RECHERCHE",
                      f"{n} documents injectés dans les prompts des experts")
    if workflow == "code":
        await _run_code(mission_id, mview, prefs)
    else:
        parts = [dict(r) for r in conn.execute(
            "SELECT * FROM parts WHERE mission_id = ? AND content IS NULL"
            " ORDER BY n", (mission_id,)).fetchall()]
        agents_rows = {a["name"]: dict(a) for a in conn.execute(
            "SELECT * FROM agents WHERE mission_id = ?", (mission_id,)).fetchall()}
        if not agents_rows:
            agents_rows = {"Expert": {"name": "Expert", "domain": "expert",
                                      "angle": ""}}
        try:
            n_keys = len(await dispatcher.refresh())
        except Exception:  # noqa: BLE001 — le pool peut être vide au démarrage
            n_keys = 0
        par = max(config.MAX_PARALLEL_AGENTS, n_keys)
        sem = asyncio.Semaphore(par)

        async def produce(part: dict) -> None:
            agent = agents_rows.get(part["agent"]) or {
                "name": part["agent"] or "Expert", "domain": "expert",
                "angle": part["title"]}
            async with sem:
                await _produce_one(mission_id, part, agent, mview, prefs)

        _set(mission_id, phase=f"production ({workflow})")
        if parts:
            if workflow == "longform":
                _set(mission_id, phase="production long-form (chapitre par chapitre)")
                resumes: list[str] = []
                for p in parts:
                    agent = agents_rows.get(p["agent"]) or {
                        "name": p["agent"] or "Expert", "domain": "expert",
                        "angle": p["title"]}
                    await _produce_one(mission_id, p, agent, mview, prefs,
                                       resume="\n".join(resumes)[-1500:])
                    row = conn.execute("SELECT content FROM parts WHERE id = ?",
                                       (p["id"],)).fetchone()
                    resumes.append(_resume_of(row["content"] if row else ""))
            else:
                await asyncio.gather(*(produce(p) for p in parts))

        if not redo:
            written = [dict(r) for r in conn.execute(
                "SELECT * FROM parts WHERE mission_id = ? AND content IS NOT NULL"
                " ORDER BY n", (mission_id,)).fetchall()]
            _set(mission_id, phase="fact-check")
            if not _is_creation(mview, workflow):
                await _factcheck(mission_id)
            else:
                log_event(mission_id, "FACT-CHECKER",
                          "Œuvre de création : fact-check désactivé (la "
                          "justesse documentaire est du ressort des experts)",
                          "ok")
            if workflow == "debat":
                _set(mission_id, phase="débat contradictoire")
                names = list(agents_rows)
                sem3 = asyncio.Semaphore(par)

                async def debat(i: int) -> None:
                    part = written[i]
                    agent = agents_rows.get(part["agent"]) or {
                        "name": part["agent"] or "Expert", "domain": "expert",
                        "angle": ""}
                    critique = agents_rows[names[(i + 1) % len(names)]]
                    if critique["name"] == agent["name"]:
                        return
                    async with sem3:
                        await _contradictoire(mission_id, part, agent, critique,
                                              mview, prefs)

                await asyncio.gather(*(debat(i) for i in range(len(written))))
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
        sem2 = asyncio.Semaphore(par)

        async def review(part: dict) -> None:
            async with sem2:
                await _review_one(mission_id, part, mview, prefs)

        await asyncio.gather(*(review(p) for p in reviewed))
        _set(mission_id, phase="assemblage")
        await _assemble(mission_id, mview)
    _set(mission_id, phase="graphiques de l'article")
    try:
        await _charts(mission_id)
    except Exception as exc:  # noqa: BLE001 — les graphiques ne bloquent jamais
        log_event(mission_id, "DATA-VISUALISEUR",
                  f"Échec (non bloquant) : {str(exc)[:150]}", "warn")
    if redo:
        REDO.discard(mission_id)
        _set(mission_id, phase="terminée")
        return
    options = _options(mission_id)
    style_images: dict[str, str] = {}
    if not style_task.done():
        _set(mission_id, phase="images de style (parallèle)")
    try:
        style_images = await style_task
    except Exception as exc:  # noqa: BLE001 — les images ne bloquent jamais
        log_event(mission_id, "STYLE IMAGES",
                  f"Échec (non bloquant) : {str(exc)[:150]}", "warn")
    if options.get("animation", True):
        _set(mission_id, phase="animation")
        await animation.build(mission_id, _llm, style_images)
    if options.get("time_magazine", True):
        _set(mission_id, phase="super time magazine")
        try:
            await timemag.build(mission_id, _llm)
        except Exception as exc:  # noqa: BLE001 — les images ne bloquent jamais
            log_event(mission_id, "SUPER TIME MAGAZINE",
                      f"Échec des images (non bloquant) : {str(exc)[:150]}", "warn")
    _set(mission_id, phase="terminée")


def _code_fallback_plan(question: str) -> dict:
    return {"titre_projet": question[:120], "langage": "Python",
            "description": question,
            "lancement": "python main.py",
            "fichiers": [{"path": "main.py", "role": "point d'entrée du projet",
                          "interfaces": "programme principal complet",
                          "dependances": []}]}


async def _code_gen_file(mission_id: int, plan: dict, f: dict, projet: str,
                         langage: str, description: str, prefs: str,
                         consigne: str = "") -> str:
    plan_txt = json.dumps(plan.get("fichiers"), ensure_ascii=False, indent=1)
    role = str(f.get("role", ""))
    if consigne:
        role = f"{role} — CORRECTION IMPOSÉE PAR LE QA : {consigne}"
    prompt = agents.get("CODE_FILE").format(
        langage=langage, projet=projet, description=description,
        plan=plan_txt[:6000], path=f["path"], role=role,
        interfaces=str(f.get("interfaces", ""))[:1500],
        dependances=", ".join(f.get("dependances") or []) or "aucun fichier",
        prefs=prefs)
    content = await _llm_long(
        mission_id, "DÉVELOPPEUR",
        [{"role": "system", "content": prompt}],
        max_tokens=config.CODE_MAX_TOKENS_PER_FILE, temperature=0.3,
        max_segments=config.CODE_MAX_SEGMENTS)
    return _strip_fences(content)


async def _run_code(mission_id: int, mview: dict, prefs: str) -> None:
    """Workflow « code » : plan de fichiers par l'ARCHITECTE, génération
    PARALLÈLE fichier par fichier (un appel long par fichier, continuation
    automatique si tronqué), QA d'intégration qui relance les fichiers
    incohérents, manifest en base et ZIP téléchargeable."""
    conn = db()
    camp = _camp(mission_id)
    question = camp["question_claire"] or camp["question"]
    _set(mission_id, phase="conception du projet (architecte)")
    raw = await _llm(mission_id, "ARCHITECTE LOGICIEL", [
        {"role": "system", "content": agents.get("CODE_PLAN").format(
            question=question, context=(camp["context"] or "(aucun)")[:4000],
            prefs=prefs, n_files=config.CODE_MAX_FILES)}],
        max_tokens=3000, temperature=0.4, strong=True)
    plan = extract_json(raw)
    if not isinstance(plan, dict) or not isinstance(plan.get("fichiers"), list) \
            or not plan["fichiers"]:
        log_event(mission_id, "ARCHITECTE LOGICIEL",
                  "Plan inexploitable : repli mono-fichier", "warn")
        plan = _code_fallback_plan(question)
    fichiers = []
    for f in plan["fichiers"][:config.CODE_MAX_FILES]:
        if isinstance(f, dict) and _safe_rel_path(str(f.get("path", ""))):
            f["path"] = _safe_rel_path(str(f["path"]))
            fichiers.append(f)
    if not fichiers:
        plan = _code_fallback_plan(question)
        fichiers = plan["fichiers"]
    langage = str(plan.get("langage") or "Python")
    projet = str(plan.get("titre_projet") or question[:120])
    description = str(plan.get("description") or question)
    log_event(mission_id, "ARCHITECTE LOGICIEL",
              f"Projet « {projet} » ({langage}) : {len(fichiers)} fichiers —"
              " génération parallèle", "ok")
    try:
        n_keys = len(await dispatcher.refresh())
    except Exception:  # noqa: BLE001
        n_keys = 0
    sem = asyncio.Semaphore(max(config.MAX_PARALLEL_AGENTS, n_keys))
    code_dir = _code_dir(mission_id)
    generated: list[dict] = []

    async def gen(f: dict) -> None:
        try:
            async with sem:
                content = await _code_gen_file(
                    mission_id, plan, f, projet, langage, description, prefs)
            dest = code_dir / f["path"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            generated.append({"path": f["path"], "role": str(f.get("role", "")),
                              "bytes": len(content.encode("utf-8"))})
            log_event(mission_id, "DÉVELOPPEUR",
                      f"{f['path']} écrit ({len(content.splitlines())} lignes)", "ok")
        except Exception as exc:  # noqa: BLE001 — un fichier raté ne tue pas le projet
            log_event(mission_id, "DÉVELOPPEUR",
                      f"{f.get('path')} ÉCHEC : {str(exc)[:140]}", "error")

    _set(mission_id, phase="génération du code (parallèle)")
    await asyncio.gather(*(gen(f) for f in fichiers))
    log_event(mission_id, "DÉVELOPPEUR",
              f"{len(generated)}/{len(fichiers)} fichier(s) généré(s)", "ok")

    _set(mission_id, phase="QA d'intégration")
    resume = "\n\n".join(
        f"--- {f['path']} (interfaces attendues : {f.get('interfaces', '')})\n"
        f"{_head_of(code_dir / f['path'])}"
        for f in fichiers if (code_dir / f["path"]).exists())
    problemes: list[dict] = []
    try:
        raw = await _llm(mission_id, "INGÉNIEUR D'INTÉGRATION", [
            {"role": "system", "content": agents.get("CODE_QA").format(
                projet=projet, langage=langage,
                plan=json.dumps(plan.get("fichiers"), ensure_ascii=False,
                                indent=1)[:4000],
                resume_fichiers=resume[:9000])}],
            max_tokens=1400, temperature=0.2, strong=True)
        data = extract_json(raw)
        problemes = [p for p in (data.get("problemes") or [])
                     if isinstance(p, dict) and p.get("path")] \
            if isinstance(data, dict) else []
    except Exception as exc:  # noqa: BLE001 — le QA ne bloque jamais la livraison
        log_event(mission_id, "INGÉNIEUR D'INTÉGRATION",
                  f"QA échoué (non bloquant) : {str(exc)[:140]}", "warn")
    for p in problemes[:config.CODE_QA_MAX_FIXES]:
        path = _safe_rel_path(str(p.get("path")))
        f = next((x for x in fichiers if x["path"] == path), None)
        if not f:
            continue
        log_event(mission_id, "INGÉNIEUR D'INTÉGRATION",
                  f"Incohérence détectée dans {path} : {str(p.get('probleme'))[:140]}"
                  " → reprise", "warn")
        try:
            content = await _code_gen_file(
                mission_id, plan, f, projet, langage, description, prefs,
                consigne=str(p.get("correction") or "")[:400])
            (code_dir / path).write_text(content, encoding="utf-8")
            for g in generated:
                if g["path"] == path:
                    g["bytes"] = len(content.encode("utf-8"))
            log_event(mission_id, "INGÉNIEUR D'INTÉGRATION",
                      f"{path} corrigé et réécrit", "ok")
        except Exception as exc:  # noqa: BLE001
            log_event(mission_id, "INGÉNIEUR D'INTÉGRATION",
                      f"{path} : correction échouée : {str(exc)[:120]}", "error")

    manifest = {"titre_projet": projet, "langage": langage,
                "description": description,
                "lancement": str(plan.get("lancement") or ""),
                "fichiers": generated}
    conn.execute("UPDATE missions SET code_manifest = ? WHERE id = ?",
                 (json.dumps(manifest, ensure_ascii=False), mission_id))
    liste = "\n".join(f"- `{g['path']}` — {g['role']}" for g in generated)
    lancement = str(plan.get("lancement") or "")
    article_md = "\n\n".join([
        f"# {projet}", description,
        f"## Fichiers du projet\n{liste}",
        f"## Installation et lancement\n{lancement}",
        "Le code source complet du projet est téléchargeable en ZIP depuis "
        "cette page (bouton « Télécharger le code (ZIP) »).",
    ])
    lignes_html = "".join(
        f"<li><code>{_hesc(g['path'])}</code> — {_hesc(g['role'])} "
        f"<span class=meta>({g['bytes']} octets)</span></li>" for g in generated)
    article_html = "\n".join([
        f"<h1>{_hesc(projet)}</h1>",
        f"<p class=chapo>{_hesc(description)}</p>",
        f"<h2>Fichiers du projet</h2><ul class=sources>{lignes_html}</ul>",
        f"<h2>Installation et lancement</h2><p><code>{_hesc(lancement)}</code></p>",
        "<p>Le code source complet du projet est téléchargeable en ZIP "
        "depuis cette page.</p>",
    ])
    rapport = _rapport_rule_based(camp, [], mview) + "\n\n" \
        + "=== 6. PROJET LOGICIEL GÉNÉRÉ ===\n" + liste
    db().execute(
        "UPDATE missions SET article = ?, article_html = ?, rapport = ?,"
        " status = 'done', phase = 'terminée', finished_at = datetime('now')"
        " WHERE id = ?", (article_md, article_html, rapport, mission_id))
    db().commit()
    log_event(mission_id, "ARCHITECTE LOGICIEL",
              f"Projet livré : {len(generated)} fichier(s), ZIP disponible", "ok")


def _rapport_rule_based(camp: dict, parts: list[dict], mview: dict) -> str:
    lignes = [f"Rapport du comité — mission n°{camp['id']} : "
              f"{camp['question_claire'] or camp['question']}", ""]
    lignes.append(f"Type de contenu : {mview.get('type_contenu', '—')} · "
                  f"Public : {mview.get('public', '—')} · "
                  f"Workflow : {camp['workflow'] or '—'}")
    lignes.append(f"Maître : {mview.get('maitre', '—')} · "
                  f"Stratégie : {mview.get('strategie', '—')}")
    lignes.append("")

    lignes.append("=== 1. REFORMULATION (mots-clés et sous-questions) ===")
    lignes.append(f"Question claire : {camp['question_claire'] or '—'}")
    try:
        sous = json.loads(camp["sous_questions"] or "[]")
    except Exception:  # noqa: BLE001
        sous = []
    for i, sq in enumerate(sous):
        lignes.append(f"  sous-question {i + 1} : {sq}")
    lignes.append("")

    rdata = research.report_data(camp["id"])
    lignes.append("=== 2. JOURNAL DE RECHERCHE (requêtes → moteurs → résultats) ===")
    if rdata["searches"]:
        for s in rdata["searches"]:
            lignes.append(f"[{s['agent']}] requête « {s['query']} »"
                          f" → {s['engine']} : {s['n_results']} résultat(s)")
    else:
        lignes.append("Aucune recherche enregistrée pour cette mission.")
    lignes.append("")
    lignes.append("=== 3. SOURCES TROUVÉES (où l'IA a cherché, ce qu'elle a trouvé) ===")
    if rdata["sources"]:
        seen: set[str] = set()
        for src in rdata["sources"]:
            cle = (src["url"] or src["title"]).lower()
            if cle in seen:
                continue
            seen.add(cle)
            lignes.append(f"[{src['kind']}] {src['title'][:140]}"
                          + (f" — {src['url'][:160]}" if src["url"] else "")
                          + (f" — {src['body'][:160]}" if src.get("body") else ""))
    else:
        lignes.append("Aucune source : voir le journal ci-dessus (moteurs écartés ?).")
    lignes.append("")
    lignes.append("=== 4. PROMPTS D'IMAGES (ce qui a été envoyé aux modèles d'image) ===")
    if rdata["images"]:
        for img in rdata["images"]:
            artiste = f" · {img['artiste']}" if img.get("artiste") else ""
            lignes.append(f"[{img['section']}{artiste}] {img['prompt'][:220]}")
    else:
        lignes.append("Aucune image générée.")
    lignes.append("")
    lignes.append("=== 5. SECTIONS ET NOTES DU COMITÉ ===")
    for p in parts:
        note = f"{p['score']}/10" if p["score"] is not None else "non noté"
        lignes.append(f"n°{p['n']} — {p['title']} · {p['agent']} · {note} · {p['status']}"
                      + (f" · {p['note'][:160]}" if p.get("note") else ""))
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


def redo_part(mission_id: int, n: int, instruction: str = "") -> bool:
    """Item 14 : l'utilisateur juge un texte faible, donne une instruction ;
    l'agent repense et réécrit la section, le comité revalide, l'article est
    réassemblé (sans relancer animation ni images)."""
    conn = db()
    part = conn.execute("SELECT id, note FROM parts WHERE mission_id = ?"
                        " AND n = ?", (mission_id, n)).fetchone()
    if not part:
        return False
    note = part["note"] or ""
    if instruction.strip():
        note = (note + f" | instruction : {instruction.strip()[:400]}")[:600]
    conn.execute(
        "UPDATE parts SET content = NULL, summary = NULL, score = NULL,"
        " status = 'pending', note = ? WHERE id = ?", (note, part["id"]))
    conn.commit()
    log_event(mission_id, "BIGONE",
              f"Section n°{n} refusée par l'utilisateur — reprise en réflexion"
              + (f" : {instruction.strip()[:120]}" if instruction.strip() else ""),
              "warn")
    REDO.add(mission_id)
    return start(mission_id)


def cancel(mission_id: int) -> None:
    task = RUNNING.get(mission_id)
    if task and not task.done():
        task.cancel()
    log_event(mission_id, "DISPATCHEUR", "Mission annulée par l'utilisateur", "warn")


CHART_TYPES = {"bar", "line", "pie", "doughnut", "radar"}


def _valid_chart(c: dict) -> bool:
    """Validation stricte : type connu, 2 à 8 labels, données numériques
    alignées sur les labels — un graphique inventé ne passe jamais."""
    if not isinstance(c, dict):
        return False
    if str(c.get("type", "")).lower() not in CHART_TYPES:
        return False
    labels = c.get("labels")
    datasets = c.get("datasets")
    if not isinstance(labels, list) or not isinstance(datasets, list) \
            or not (2 <= len(labels) <= 8) or not datasets:
        return False
    for d in datasets:
        if not isinstance(d, dict) or not isinstance(d.get("data"), list):
            return False
        if len(d["data"]) != len(labels):
            return False
        if not all(isinstance(v, (int, float))
                   and not isinstance(v, bool) for v in d["data"]):
            return False
    return True


async def _charts(mission_id: int) -> int:
    """Le DATA-VISUALISEUR lit l'article et les sources, et produit 0 à 3
    graphiques (Chart.js côté navigateur). Non bloquant, jamais inventé."""
    camp = _camp(mission_id)
    article = camp["article"] or camp["question"]
    sources = "\n".join(
        f"[{s['kind']}] {s['title']} : {s['body'][:200]}"
        for s in [dict(r) for r in db().execute(
            "SELECT kind, title, body FROM sources WHERE mission_id = ?"
            " AND body != '' ORDER BY id LIMIT 40",
            (mission_id,)).fetchall()]) or "(aucune source chiffrée)"
    raw = await _llm(mission_id, "DATA-VISUALISEUR", [
        {"role": "system", "content": agents.get("GRAPHISTE").format(
            article=article[:9000], sources=sources[:6000])}],
        max_tokens=1600, temperature=0.3, strong=True)
    data = extract_json(raw)
    charts = data.get("charts") if isinstance(data, dict) else None
    if not isinstance(charts, list):
        charts = []
    conn = db()
    conn.execute("DELETE FROM charts WHERE mission_id = ?", (mission_id,))
    n = 0
    for c in charts[:3]:
        if not _valid_chart(c):
            continue
        conn.execute(
            "INSERT INTO charts(mission_id, titre, type, labels, datasets, note)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (mission_id, str(c.get("titre", ""))[:160],
             str(c.get("type", "bar"))[:20],
             json.dumps([str(x)[:80] for x in c["labels"]], ensure_ascii=False),
             json.dumps([{"label": str(d.get("label", ""))[:80],
                          "data": d["data"]} for d in c["datasets"]],
                        ensure_ascii=False),
             str(c.get("note", ""))[:300]))
        n += 1
    conn.commit()
    log_event(mission_id, "DATA-VISUALISEUR",
              f"{n} graphique(s) validé(s) sur {len(charts)} proposé(s)",
              "ok" if n else "info")
    return n


def charts_for(mission_id: int) -> list[dict]:
    rows = [dict(r) for r in db().execute(
        "SELECT id, titre, type, labels, datasets, note FROM charts"
        " WHERE mission_id = ? ORDER BY id", (mission_id,)).fetchall()]
    for r in rows:
        try:
            r["labels"] = json.loads(r["labels"])
        except Exception:  # noqa: BLE001
            r["labels"] = []
        try:
            r["datasets"] = json.loads(r["datasets"])
        except Exception:  # noqa: BLE001
            r["datasets"] = []
    return rows


async def _rewrite_part(mission_id: int, part: dict, agent: dict,
                        instruction: str) -> None:
    conn = db()
    conn.execute("UPDATE parts SET status = 'rewriting' WHERE id = ?",
                 (part["id"],))
    conn.commit()
    camp = _camp(mission_id)
    question = camp["question_claire"] or camp["question"]
    docs_rows = research.retrieve(mission_id, part["title"], limit=5,
                                  question=f"{question} {instruction}")
    docs = "\n".join(f"- [{d['kind']}] {d['title']} ({d['url']}\n  {d['body'][:1400]}"
                     for d in docs_rows) or \
        "(aucune documentation complémentaire)"
    contrat = master.view(mission_id).get("contrat") or {}
    content = await _llm_long(mission_id, agent["name"], [
        {"role": "system", "content": agents.get("REECRITURE").format(
            name=agent["name"], domain=agent["domain"],
            instruction=instruction[:600],
            contrat=master._contrat_text(contrat),
            contrat_type=contrat.get("type") or "document de fond",
            title=part["title"], section_type=part["section_type"],
            texte=part["content"] or "", docs=docs,
            min_words=int(_options(mission_id).get("min_words", config.MIN_WORDS)),
            style=config.STYLE_LINE)}],
        max_tokens=2600, temperature=0.8)
    content = typo.fix(content)
    conn.execute(
        "UPDATE parts SET content = ?, summary = ?, status = 'réécrite',"
        " score = NULL, note = ? WHERE id = ?",
        (content, _resume_of(content),
         (part["note"] or "")[:300] + f" | réécriture complète : {instruction[:120]}",
         part["id"]))
    conn.commit()
    log_event(mission_id, agent["name"],
              f"Section « {part['title']} » réécrite sur instruction", "ok")


async def _rewrite_all_impl(mission_id: int, instruction: str) -> None:
    """Réécriture complète demandée par l'utilisateur depuis l'article :
    l'INSTRUCTION est un contrat de FORMAT (pas une sous-question) ; une
    recherche complémentaire ne part que si elle demande du contenu
    supplémentaire (« ajoute des recherches sur X »), jamais sur les mots
    de l'instruction elle-même. Puis chaque section est réécrite en
    parallèle, puis l'article est réassemblé."""
    _set(mission_id, status="running", phase="réécriture complète")
    log_event(mission_id, "BIGONE",
              f"Réécriture complète demandée : « {instruction[:160]} »", "info")
    camp = _camp(mission_id)
    question = camp["question_claire"] or camp["question"]
    conn = db()
    sujet_recherche = ""
    match = re.search(
        r"(?:ajoute|fais|lance|recherche|documente)[^.:!?]*recherches?\s+sur\s+"
        r"(.{4,120})", instruction, re.I)
    if match:
        sujet_recherche = match.group(1).strip(" .!?")
    if sujet_recherche:
        try:
            n = await research.gather(mission_id, sujet_recherche, [])
            log_event(mission_id, "RECHERCHE",
                      f"{n} document(s) complémentaire(s) : « "
                      f"{sujet_recherche[:120]} »")
        except Exception as exc:  # noqa: BLE001 — non bloquant
            log_event(mission_id, "RECHERCHE",
                      f"Recherche complémentaire échouée (non bloquant) : "
                      f"{str(exc)[:120]}", "warn")
    else:
        log_event(mission_id, "RECHERCHE",
                  "Instruction de format : aucune recherche relancée "
                  "(l'instruction ne demande pas de contenu nouveau)", "info")
    prefs = _prefs(mission_id, qcm.prefs_view(mission_id))
    mview = master.view(mission_id)
    parts = [dict(r) for r in conn.execute(
        "SELECT * FROM parts WHERE mission_id = ? AND content IS NOT NULL"
        " ORDER BY n", (mission_id,)).fetchall()]
    agents_rows = {a["name"]: dict(a) for a in conn.execute(
        "SELECT * FROM agents WHERE mission_id = ?", (mission_id,)).fetchall()}
    try:
        n_keys = len(await dispatcher.refresh())
    except Exception:  # noqa: BLE001
        n_keys = 0
    sem = asyncio.Semaphore(max(config.MAX_PARALLEL_AGENTS, n_keys))

    async def rw(part: dict) -> None:
        agent = agents_rows.get(part["agent"]) or {
            "name": part["agent"] or "Expert", "domain": "expert",
            "angle": part["title"]}
        async with sem:
            await _rewrite_part(mission_id, part, agent, instruction)

    if parts:
        await asyncio.gather(*(rw(p) for p in parts))
    _set(mission_id, phase="assemblage de la réécriture")
    await _assemble(mission_id, mview)
    try:
        await _charts(mission_id)
    except Exception as exc:  # noqa: BLE001 — les graphiques ne bloquent jamais
        log_event(mission_id, "DATA-VISUALISEUR",
                  f"Échec (non bloquant) : {str(exc)[:150]}", "warn")
    _set(mission_id, phase="terminée")
    log_event(mission_id, "BIGONE", "Réécriture complète publiée", "ok")


def start_rewrite(mission_id: int, instruction: str) -> bool:
    """L'utilisateur écrit sa consigne en fin d'article : l'IA relance un
    processus spécial de réécriture (recherche + sections + assemblage)."""
    if mission_id in RUNNING and not RUNNING[mission_id].done():
        return False
    log_event(mission_id, "BIGONE",
              "Nouvelle réécriture complète programmée", "info")
    RUNNING[mission_id] = asyncio.get_event_loop().create_task(
        _rewrite_all_impl(mission_id, instruction))
    return True

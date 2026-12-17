from __future__ import annotations

import asyncio
import io
import json
import zipfile

import uvicorn
from fastapi import FastAPI, Form, Request
from fastapi.responses import (HTMLResponse, JSONResponse, PlainTextResponse,
                               RedirectResponse, Response)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import agents, animation, config, engine, master, qcm, research, styles, timemag
from .db import db, log_event
from .dispatcher import dispatcher

app = FastAPI(title="BIGONE")
templates = Jinja2Templates(directory=str(config.BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(config.BASE_DIR / "static")), name="static")
app.mount("/media", StaticFiles(directory=str(config.MEDIA_DIR)), name="media")


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    missions = db().execute(
        "SELECT m.*, (SELECT COUNT(*) FROM parts p WHERE p.mission_id = m.id"
        " AND p.content IS NOT NULL) AS done,"
        " (m.animation IS NOT NULL) AS has_anim FROM missions m"
        " ORDER BY m.id DESC LIMIT 50").fetchall()
    return templates.TemplateResponse(request, "index.html",
                                      {"missions": missions,
                                       "workflows": config.WORKFLOWS})


@app.post("/mission/new")
async def new_mission(question: str = Form(...), context: str = Form(""),
                      pages: int = Form(5), casting: str = Form("defaut"),
                      emission: str = Form(""), consignes: str = Form(""),
                      format: str = Form("paysage")):
    if not question.strip():
        return RedirectResponse("/", status_code=303)
    pages = max(1, min(config.MAX_PAGES, pages or 5))
    fmt = "portrait" if format == "portrait" else "paysage"
    conn = db()
    cur = conn.execute(
        "INSERT INTO missions(question, context, options, status, phase,"
        ' "cast", emission_prompt) VALUES (?, ?, ?, \'running\', \'reformulation\','
        " ?, ?)",
        (question.strip(), (context or "").strip(),
         json.dumps({"pages": pages, "consignes": (consignes or "").strip()[:1200],
                     "format": fmt}, ensure_ascii=False),
         "IA" if casting == "ia" else None, (emission or "").strip()[:2000]))
    conn.commit()
    mission_id = cur.lastrowid
    log_event(mission_id, "BIGONE", "Question reçue : analyse par l'IA maître")
    engine.start(mission_id)
    return RedirectResponse(f"/mission/{mission_id}", status_code=303)


@app.get("/mission/{mission_id}", response_class=HTMLResponse)
async def mission_page(request: Request, mission_id: int):
    camp = db().execute("SELECT * FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "mission.html",
                                      {"camp": camp})


@app.get("/api/mission/{mission_id}")
async def mission_status(mission_id: int):
    camp = db().execute("SELECT * FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return JSONResponse({"error": "not found"}, status_code=404)
    conn = db()
    parts = [dict(r) for r in conn.execute(
        "SELECT n, title, agent, section_type, status, score,"
        " (content IS NOT NULL) AS content_present FROM parts"
        " WHERE mission_id = ? ORDER BY n", (mission_id,)).fetchall()]
    agents = [dict(r) for r in conn.execute(
        "SELECT name, domain, angle, justification FROM agents"
        " WHERE mission_id = ? ORDER BY id", (mission_id,)).fetchall()]
    events = [dict(r) for r in conn.execute(
        "SELECT ts, who, msg, kind FROM events WHERE mission_id = ?"
        " ORDER BY id DESC LIMIT 40", (mission_id,)).fetchall()]
    try:
        rpms = await dispatcher.rpm_view()
    except Exception:  # noqa: BLE001
        rpms = []
    try:
        mview = json.loads(camp["master_json"] or "{}")
    except Exception:  # noqa: BLE001
        mview = {}
    return {"mission": {"id": camp["id"], "question": camp["question"],
                        "question_claire": camp["question_claire"],
                        "status": camp["status"], "phase": camp["phase"],
                        "workflow": camp["workflow"]},
            "master": {k: mview.get(k, "") for k in
                       ("maitre", "type_contenu", "strategie", "public")},
            "agents": agents, "parts": parts, "events": events, "rpm": rpms,
            "images": timemag.for_mission(mission_id)}


@app.post("/mission/{mission_id}/cancel")
async def mission_cancel(mission_id: int):
    engine.cancel(mission_id)
    return RedirectResponse(f"/mission/{mission_id}", status_code=303)


@app.get("/api/mission/{mission_id}/charts")
async def mission_charts(mission_id: int):
    if not db().execute("SELECT id FROM missions WHERE id = ?",
                        (mission_id,)).fetchone():
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"charts": engine.charts_for(mission_id)}


@app.get("/api/keys")
async def keys_api():
    try:
        rpms = await dispatcher.rpm_view()
    except Exception:  # noqa: BLE001
        rpms = []
    return {"keys": rpms}


@app.get("/api/mission/{mission_id}/qcm")
async def qcm_get(mission_id: int):
    camp = db().execute("SELECT id, status FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return JSONResponse({"error": "not found"}, status_code=404)
    questions = qcm.questions_for(mission_id)
    return {"questions": questions,
            "answered": camp["status"] != "qcm",
            "ready": bool(questions)}


@app.post("/mission/{mission_id}/qcm")
async def qcm_post(request: Request, mission_id: int):
    camp = db().execute("SELECT id, status FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return JSONResponse({"error": "not found"}, status_code=404)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    answers = body.get("answers") if isinstance(body, dict) else {}
    if not isinstance(answers, dict):
        answers = {}
    qcm.apply(mission_id, answers)
    db().execute("UPDATE missions SET status = 'running', phase = 'production'"
                 " WHERE id = ?", (mission_id,))
    db().commit()
    engine.start(mission_id)
    return RedirectResponse(f"/mission/{mission_id}", status_code=303)


@app.get("/mission/{mission_id}/article", response_class=HTMLResponse)
async def article_page(request: Request, mission_id: int):
    camp = db().execute("SELECT * FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return RedirectResponse("/", status_code=303)
    edited_html = None
    if camp["article_edited"]:
        parts = []
        for bloc in camp["article_edited"].split("\n\n"):
            bloc = bloc.strip()
            if bloc.startswith("### "):
                parts.append(f"<h3>{bloc[4:]}</h3>")
            elif bloc.startswith("## "):
                parts.append(f"<h2>{bloc[3:]}</h2>")
            elif bloc.startswith("# "):
                parts.append(f"<h1>{bloc[2:]}</h1>")
            elif bloc:
                parts.append(f"<p>{bloc}</p>")
        edited_html = "\n".join(parts)
    return templates.TemplateResponse(
        request, "article.html",
        {"camp": camp, "imgs_view": timemag.for_mission(mission_id),
         "edited_html": edited_html,
         "edit_mode": request.query_params.get("mode") == "edit"})


@app.post("/mission/{mission_id}/article/edit")
async def article_edit(request: Request, mission_id: int):
    camp = db().execute("SELECT id FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return JSONResponse({"error": "not found"}, status_code=404)
    form = await request.form()
    mode = str(form.get("mode", "save"))
    if mode == "reset":
        db().execute("UPDATE missions SET article_edited = NULL WHERE id = ?",
                     (mission_id,))
    else:
        texte = str(form.get("article", "")).strip()
        db().execute("UPDATE missions SET article_edited = ? WHERE id = ?",
                     (texte or None, mission_id))
    db().commit()
    return RedirectResponse(f"/mission/{mission_id}/article", status_code=303)


@app.post("/mission/{mission_id}/article/rewrite")
async def article_rewrite(request: Request, mission_id: int):
    camp = db().execute("SELECT id, status FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return JSONResponse({"error": "not found"}, status_code=404)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    instruction = str(body.get("instruction", "")).strip() \
        if isinstance(body, dict) else ""
    if not instruction:
        return JSONResponse({"error": "instruction vide"}, status_code=400)
    if not engine.start_rewrite(mission_id, instruction):
        return JSONResponse({"error": "une mission est déjà en cours"},
                            status_code=409)
    return {"ok": True}


@app.post("/mission/{mission_id}/part/{n}/refaire")
async def part_refaire(request: Request, mission_id: int, n: int):
    camp = db().execute("SELECT id FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return JSONResponse({"error": "not found"}, status_code=404)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    instruction = str(body.get("instruction", "")) if isinstance(body, dict) else ""
    engine.redo_part(mission_id, n, instruction)
    return RedirectResponse(f"/mission/{mission_id}", status_code=303)


@app.post("/api/mission/{mission_id}/animation/scene/{n}")
async def animation_scene_edit(request: Request, mission_id: int, n: int):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    texte = str(body.get("texte", "")) if isinstance(body, dict) else ""
    manifest = await animation.regen_scene(mission_id, n, texte)
    if not manifest:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {"ok": True, "scene": next(
        (s for s in manifest["scenes"] if s["n"] == n), None)}


@app.post("/mission/{mission_id}/animation/export")
async def animation_export(mission_id: int):
    camp = db().execute("SELECT id, animation FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp or not camp["animation"]:
        return JSONResponse({"error": "not found"}, status_code=404)
    state = animation.export_state(mission_id)
    if state.get("state") not in ("pending",):
        asyncio.get_event_loop().create_task(animation.export_mp4(mission_id))
    return RedirectResponse(f"/mission/{mission_id}/animation", status_code=303)


@app.get("/api/mission/{mission_id}/animation/export")
async def animation_export_state(mission_id: int):
    return animation.export_state(mission_id)


@app.get("/mission/{mission_id}/zip")
async def mission_zip(mission_id: int):
    row = db().execute("SELECT id, code_manifest FROM missions WHERE id = ?",
                       (mission_id,)).fetchone()
    if not row or not row["code_manifest"]:
        return JSONResponse({"error": "pas de projet code pour cette mission"},
                            status_code=404)
    try:
        manifest = json.loads(row["code_manifest"])
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "manifest illisible"}, status_code=500)
    code_dir = config.MEDIA_DIR / "code" / f"mission_{mission_id}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in manifest.get("fichiers") or []:
            path = str(f.get("path", "")).replace("\\", "/")
            if not path or path.startswith("/") or ".." in path.split("/"):
                continue
            src = code_dir / path
            if not src.is_file():
                continue
            z.write(src, path)
    if not buf.getbuffer().nbytes:
        return JSONResponse({"error": "fichiers introuvables"}, status_code=404)
    return Response(
        buf.getvalue(), media_type="application/zip",
        headers={"Content-Disposition":
                 f'attachment; filename="bigone-code-{mission_id}.zip"'})


@app.get("/mission/{mission_id}/rapport", response_class=PlainTextResponse)
async def rapport_page(mission_id: int):
    camp = db().execute("SELECT rapport FROM missions WHERE id = ?",
                        (mission_id,)).fetchone()
    if not camp:
        return PlainTextResponse("introuvable", status_code=404)
    return camp["rapport"] or "(rapport non encore assemblé)"


@app.get("/mission/{mission_id}/animation", response_class=HTMLResponse)
async def animation_page(request: Request, mission_id: int):
    manifest = animation.manifest_for(mission_id)
    if not manifest:
        return RedirectResponse(f"/mission/{mission_id}", status_code=303)
    return templates.TemplateResponse(request, "animation.html",
                                      {"camp": db().execute(
                                          "SELECT * FROM missions WHERE id = ?",
                                          (mission_id,)).fetchone()})


@app.get("/api/mission/{mission_id}/animation")
async def animation_manifest(mission_id: int):
    manifest = animation.manifest_for(mission_id)
    if not manifest:
        return JSONResponse({"error": "not found"}, status_code=404)
    return manifest


@app.get("/prompts", response_class=HTMLResponse)
async def prompts_page(request: Request):
    lignes = []
    for nom in agents.PROMPTS:
        lignes.append({"nom": nom,
                       "texte": agents.get(nom),
                       "modifie": agents.est_modifie(nom)})
    return templates.TemplateResponse(request, "prompts.html",
                                      {"prompts": lignes})


@app.post("/prompts/save")
async def prompts_save(request: Request):
    form = await request.form()
    nom = str(form.get("nom", ""))
    if nom in agents.PROMPTS:
        agents.sauver(nom, str(form.get("texte", "")))
    return RedirectResponse("/prompts", status_code=303)


@app.post("/prompts/reset")
async def prompts_reset(request: Request):
    form = await request.form()
    nom = str(form.get("nom", ""))
    if nom in agents.PROMPTS:
        agents.reinitialiser(nom)
    return RedirectResponse("/prompts", status_code=303)


@app.post("/prompts/reset_all")
async def prompts_reset_all():
    for nom in agents.PROMPTS:
        agents.reinitialiser(nom)
    return RedirectResponse("/prompts", status_code=303)


@app.get("/keys", response_class=HTMLResponse)
async def keys_page(request: Request):
    keys = db().execute(
        "SELECT k.*, COALESCE(s.requests_ok, 0) AS ok, COALESCE(s.requests_fail, 0) AS fails"
        " FROM api_keys k LEFT JOIN key_stats s ON s.key_id = k.id ORDER BY k.id").fetchall()
    search_keys = db().execute(
        "SELECT * FROM search_keys ORDER BY id").fetchall()
    return templates.TemplateResponse(
        request, "keys.html",
        {"keys": keys, "engines": research.engines_view(),
         "actifs": research.engines_actifs(),
         "search_keys": search_keys,
         "providers": config.SEARCH_PROVIDERS,
         "styles": styles.view()})


@app.post("/styles")
async def styles_save(request: Request):
    form = await request.form()
    choisis = form.getlist("styles")
    styles.set_styles_actifs([str(c) for c in choisis])
    return RedirectResponse("/keys", status_code=303)


@app.post("/search-keys/add")
async def search_keys_add(provider: str = Form(...), api_key: str = Form(...),
                          rpm_limit: int = Form(config.SEARCH_RPM_DEFAULT)):
    provider = provider.strip().lower()
    if provider in config.SEARCH_PROVIDERS and api_key.strip():
        db().execute(
            "INSERT INTO search_keys(provider, api_key, rpm_limit)"
            " VALUES (?, ?, ?)",
            (provider, api_key.strip(), max(1, rpm_limit)))
        db().commit()
    return RedirectResponse("/keys", status_code=303)


@app.post("/search-keys/{key_id}/toggle")
async def search_keys_toggle(key_id: int):
    db().execute("UPDATE search_keys SET active = 1 - active WHERE id = ?",
                 (key_id,))
    db().commit()
    return RedirectResponse("/keys", status_code=303)


@app.post("/search-keys/{key_id}/delete")
async def search_keys_delete(key_id: int):
    db().execute("DELETE FROM search_keys WHERE id = ?", (key_id,))
    db().commit()
    return RedirectResponse("/keys", status_code=303)


@app.post("/keys/add")
async def keys_add(api_key: str = Form(...), label: str = Form(""),
                   rpm_limit: int = Form(config.DEFAULT_RPM_PER_KEY)):
    keys = [line.strip() for line in api_key.splitlines() if line.strip()]
    for i, key in enumerate(keys):
        key_label = label.strip() or "clé"
        suffix = f" {i + 1}" if len(keys) > 1 else ""
        db().execute("INSERT INTO api_keys(api_key, label, rpm_limit) VALUES (?, ?, ?)",
                     (key, f"{key_label}{suffix}", max(1, rpm_limit)))
    db().commit()
    return RedirectResponse("/keys", status_code=303)


@app.post("/keys/{key_id}/toggle")
async def keys_toggle(key_id: int):
    db().execute("UPDATE api_keys SET active = 1 - active WHERE id = ?", (key_id,))
    db().commit()
    return RedirectResponse("/keys", status_code=303)


@app.post("/keys/{key_id}/delete")
async def keys_delete(key_id: int):
    db().execute("DELETE FROM api_keys WHERE id = ?", (key_id,))
    db().execute("DELETE FROM key_stats WHERE key_id = ?", (key_id,))
    db().commit()
    return RedirectResponse("/keys", status_code=303)


def main() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8603, log_level="info")


if __name__ == "__main__":
    main()

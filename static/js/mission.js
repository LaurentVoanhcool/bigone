let QCM_DATA = null;
let lastStatus = window.STATUS;

const PHASES = {
  "reformulation": ["🧠", "Le REFORMULATEUR clarifie ta demande…"],
  "analyse": ["🧠", "L'IA maître réfléchit et recrute son comité…"],
  "qcm interactif": ["📝", "À toi de jouer : le QCM interactif est prêt !"],
  "recherche multi-moteurs": ["🔎", "Les agents de recherche moissonnent les moteurs libres…"],
  "conception du projet": ["📐", "L'ARCHITECTE LOGICIEL conçoit le plan de fichiers…"],
  "génération du code": ["💻", "Les développeurs écrivent chaque fichier en parallèle…"],
  "QA d'intégration": ["🧪", "L'INGÉNIEUR D'INTÉGRATION vérifie la cohérence entre fichiers…"],
  "production": ["✍️", "Les experts écrivent leurs sections en parallèle…"],
  "fact-check": ["🕵️", "Le FACT-CHECKER passe les affirmations au crible…"],
  "débat contradictoire": ["⚔️", "Les agents se disputent — pour ton bien !"],
  "double relecture": ["👀", "Double relecture croisée en cours…"],
  "comité de lecture": ["⚖️", "Le comité note chaque section…"],
  "assemblage": ["🗞️", "L'ÉDITEUR assemble l'article…"],
  "animation": ["🎬", "Le SCÉNARISTE écrit le dialogue de l'animation…"],
  "voix française (TTS locale)": ["🔊", "Synthèse des voix françaises…"],
  "super time magazine": ["🖼️", "Le DIRECTEUR ARTISTIQUE prépare la une…"],
  "terminée": ["✅", "Mission terminée !"],
};

function phaseView(phase, status) {
  const key = Object.keys(PHASES).find(k => (phase || "").toLowerCase().startsWith(k));
  if (key) return PHASES[key];
  if (status === "qcm") return PHASES["qcm interactif"];
  return ["⏳", `Phase : ${phase || "—"}`];
}

async function poll() {
  try {
    const r = await fetch(`/api/mission/${window.MISSION_ID}`);
    if (!r.ok) return;
    const s = await r.json();
    render(s);
    if (s.mission.status === "qcm" && !QCM_DATA) await loadQcm();
  } catch (e) { /* réseau local : on retentera */ }
}

async function loadQcm() {
  try {
    const r = await fetch(`/api/mission/${window.MISSION_ID}/qcm`);
    if (!r.ok) return;
    QCM_DATA = await r.json();
    if (QCM_DATA.ready && !QCM_DATA.answered) {
      renderQcm(QCM_DATA.questions);
      document.getElementById("loader").classList.add("hidden");
      document.getElementById("qcm-block").classList.remove("hidden");
    }
  } catch (e) { /* on retentera au prochain tour */ }
}

function renderQcm(questions) {
  const form = document.getElementById("qcm-form");
  form.innerHTML = questions.map((q, i) => {
    const id = esc(String(q.id));
    const defaults = Array.isArray(q.default) ? q.default : [q.default];
    let body = "";
    if (q.type === "text") {
      body = `<input type="text" name="${id}" value="${esc(q.default || "")}" placeholder="facultatif">`;
    } else {
      body = (q.options || []).map(o =>
        `<label class="opt"><input type="checkbox" name="${id}" value="${esc(o)}"` +
        `${defaults.includes(o) ? " checked" : ""}> ${esc(o)}</label>`).join("");
      body += `<input type="text" class="qcm-other" name="${id}__autre"` +
        ` placeholder="ou propose ta propre réponse / complète (libre)">`;
    }
    return `<div class="qcm-q"><div class="qcm-label">${i + 1}. ${esc(q.label)}` +
      ` <small>(${q.type === "text" ? "texte libre" : "cases à cocher + réponse libre"})</small></div>${body}</div>`;
  }).join("");
}

function fillDefaults() {
  if (!QCM_DATA || !QCM_DATA.ready) return;
  renderQcm(QCM_DATA.questions);
}

function collectAnswers() {
  const form = document.getElementById("qcm-form");
  const answers = {};
  if (!QCM_DATA || !QCM_DATA.ready) return answers;
  for (const q of QCM_DATA.questions) {
    const id = String(q.id);
    if (q.type === "text") {
      answers[id] = form.querySelector(`[name="${CSS.escape(id)}"]`)?.value || "";
      continue;
    }
    const cochees = [...form.querySelectorAll(`[name="${CSS.escape(id)}"]:checked`)]
      .map(el => el.value);
    const autre = (form.querySelector(`[name="${CSS.escape(id)}__autre"]`)?.value || "").trim();
    if (autre) {
      if (!cochees.length) {
        answers[id] = autre;
      } else {
        answers[id] = cochees.concat(autre.split(/\s*[,;]\s*/).filter(Boolean));
      }
    } else {
      answers[id] = cochees;
    }
  }
  return answers;
}

async function sendQcm() {
  const answers = collectAnswers();
  await fetch(`/mission/${window.MISSION_ID}/qcm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answers })
  });
  QCM_DATA = null;
  document.getElementById("qcm-block").classList.add("hidden");
  document.getElementById("loader").classList.remove("hidden");
  document.getElementById("loader-text").textContent =
    "🔎 Recherche puis production en bulk : le comité travaille…";
  poll();
}

function submitQcm(e) { e.preventDefault(); sendQcm(); return false; }

function refaire(n) {
  const instruction = prompt(
    `Section n°${n} : donne tes instructions à l'IA pour refaire ce texte\n` +
    `(vide = elle réfléchit juste mieux) :`);
  if (instruction === null) return;
  fetch(`/mission/${window.MISSION_ID}/part/${n}/refaire`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ instruction })
  }).then(() => { lastStatus = "running"; poll(); });
}

function render(s) {
  const m = s.mission;
  const loader = document.getElementById("loader");
  const loaderText = document.getElementById("loader-text");

  const banner = document.getElementById("done-banner");
  if (m.status === "done") {
    loader.classList.add("hidden");
    if (lastStatus && lastStatus !== "done") banner.classList.remove("hidden");
  } else if (m.status === "error") {
    loader.classList.add("hidden");
    loaderText.textContent = `💥 Mission arrêtée : ${m.phase}`;
  } else if (m.status !== "qcm") {
    const [emoji, texte] = phaseView(m.phase, m.status);
    loaderText.innerHTML = `<span class="phase-emoji">${emoji}</span> ${esc(texte)} <span class="dots"></span>`;
  }
  lastStatus = m.status;

  const qc = document.getElementById("question-claire");
  if (m.question_claire) {
    qc.classList.remove("hidden");
    qc.innerHTML = `<b>Question reformulée :</b> ${esc(m.question_claire)}`;
  }

  const masterView = document.getElementById("master-view");
  if (s.master && s.master.maitre) {
    document.getElementById("master-block").classList.remove("hidden");
    masterView.innerHTML =
      `<div><b>${esc(s.master.maitre)}</b></div>` +
      `<div>Type de contenu : ${esc(s.master.type_contenu || "—")}</div>` +
      `<div>Public : ${esc(s.master.public || "—")}</div>` +
      `<div>Stratégie : ${esc(s.master.strategie || "—")}</div>` +
      `<div>Workflow : <b>${esc(m.workflow || "—")}</b></div>`;
  }

  document.getElementById("agents-list").innerHTML = (s.agents || []).map(a =>
    `<div class="agent"><b>${esc(a.name)}</b> <span class="meta">(${esc(a.domain)})</span>` +
    `<div>${esc(a.angle)}</div></div>`).join("") || '<div class="meta">recrutement en cours…</div>';

  const parts = s.parts || [];
  const doneCount = parts.filter(p => p.score != null).length;
  const pct = parts.length ? Math.round((100 * doneCount) / parts.length) : 0;
  document.getElementById("parts-list").innerHTML =
    `<div class="progress big"><div id="progress-bar" style="width:${pct}%"></div></div>` +
    (parts.map(p =>
      `<div class="part">n°${p.n} — ${esc(p.title)} <span class="meta">· ${esc(p.agent)}</span>` +
      ` <span class="status-${esc(p.status)}">${esc(p.status)}</span>` +
      (p.score != null ? ` <span class="meta">${p.score}/10</span>` : "") +
      (p.content_present && p.status !== 'writing' ?
        ` <button class="mini-btn" onclick="refaire(${p.n})">refaire ✏️</button>` : "") +
      `</div>`).join("")) || '<div class="meta">plan en préparation…</div>';

  document.getElementById("rpm-list").innerHTML = (s.rpm || []).map(k =>
    `<div class="agent">${esc(k.label)} — ${k.rpm_used}/${k.rpm_limit} rpm` +
    (k.quarantined ? ` <b class="warn">en pause</b>` : "") + `</div>`).join("")
    || '<div class="meta">aucune clé configurée</div>';

  document.getElementById("event-feed").innerHTML = (s.events || []).map(e =>
    `<div class="${esc(e.kind)}">[${esc(e.ts)}] <b>${esc(e.who)}</b> — ${esc(e.msg)}</div>`).join("");

  const imgs = s.images || {};
  const imgBlock = document.getElementById("images-block");
  const imgList = document.getElementById("images-list");
  const entries = Object.entries(imgs).filter(([k]) => k !== "briefing");
  if (entries.length) {
    imgBlock.classList.remove("hidden");
    imgList.innerHTML = entries.map(([section, path]) =>
      `<figure class="mag-img"><img src="/media/${esc(path)}" alt="${esc(section)}">` +
      `<figcaption>${esc(section)}</figcaption></figure>`).join("");
  }
}

function esc(x) {
  return String(x ?? "").replace(/[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

poll();
setInterval(poll, 3000);

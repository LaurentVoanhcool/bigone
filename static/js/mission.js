let QCM_DATA = null;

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
    let body = "";
    if (q.type === "multi") {
      body = (q.options || []).map(o =>
        `<label class="opt"><input type="checkbox" name="${id}" value="${esc(o)}"` +
        `${(q.default || []).includes(o) ? " checked" : ""}> ${esc(o)}</label>`).join("");
    } else if (q.type === "text") {
      body = `<input type="text" name="${id}" value="${esc(q.default || "")}" placeholder="facultatif">`;
    } else {
      body = (q.options || []).map(o =>
        `<label class="opt"><input type="radio" name="${id}" value="${esc(o)}"` +
        `${o === q.default ? " checked" : ""}> ${esc(o)}</label>`).join("");
    }
    return `<div class="qcm-q"><div class="qcm-label">${i + 1}. ${esc(q.label)}` +
      ` <small>(${q.type === "multi" ? "plusieurs choix" : q.type === "text" ? "texte libre" : "un choix"})</small></div>${body}</div>`;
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
    if (q.type === "multi") {
      answers[id] = [...form.querySelectorAll(`[name="${CSS.escape(id)}"]:checked`)]
        .map(el => el.value);
    } else if (q.type === "text") {
      answers[id] = form.querySelector(`[name="${CSS.escape(id)}"]`)?.value || "";
    } else {
      const picked = form.querySelector(`[name="${CSS.escape(id)}"]:checked`);
      answers[id] = picked ? picked.value : (q.default || "");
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
    "Production en bulk : le comité travaille…";
  poll();
}

function submitQcm(e) { e.preventDefault(); sendQcm(); return false; }

function render(s) {
  const m = s.mission;
  const loader = document.getElementById("loader");
  const loaderText = document.getElementById("loader-text");
  if (m.status === "done" || m.status === "error") {
    loader.classList.add("hidden");
  } else if (m.status !== "qcm") {
    loaderText.textContent = `Phase : ${m.phase} — le comité travaille…`;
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

  document.getElementById("parts-list").innerHTML = (s.parts || []).map(p =>
    `<div class="part">n°${p.n} — ${esc(p.title)} <span class="meta">· ${esc(p.agent)}</span>` +
    ` <span class="status-${esc(p.status)}">${esc(p.status)}</span>` +
    (p.score != null ? ` <span class="meta">${p.score}/10</span>` : "") + `</div>`).join("")
    || '<div class="meta">plan en préparation…</div>';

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

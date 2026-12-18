/* STARTRECK — le HUD : constellation de la flotte, agents vivants, flux
d'événements, graphiques réels, DEUX VOIX (homme/femme) ancrées dans le
contexte réel, archive des missions (voir / modifier / supprimer /
relancer), et animation du livrable en diaporama. */

const $ = (sel) => document.querySelector(sel);
let mission = null;
let voixActive = true;
let voixH = null, voixF = null;
const agents = new Map();

function log(texte, classe = "") {
  const ligne = document.createElement("div");
  ligne.className = "tick " + classe;
  ligne.textContent = texte;
  $("#flux").prepend(ligne);
  while ($("#flux").children.length > 60) $("#flux").lastChild.remove();
}

function chargerVoix() {
  if (!("speechSynthesis" in window)) return;
  const fr = speechSynthesis.getVoices().filter(v => v.lang.startsWith("fr"));
  const toutes = fr.length ? fr : speechSynthesis.getVoices();
  const hommes = toutes.filter(v => /paul|thomas|henri|nicolas|daniel|jerome|male|homm/i.test(v.name));
  const femmes = toutes.filter(v => /virginie|amelie|amélie|audrey|julie|marie|celine|céline|female|femme/i.test(v.name));
  voixH = hommes[0] || toutes[0] || null;
  voixF = femmes[0] || toutes[1] || voixH;
}
if ("speechSynthesis" in window) {
  chargerVoix();
  speechSynthesis.onvoiceschanged = chargerVoix;
}

function parler(texte, voix = "H") {
  if (!voixActive || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(texte);
  u.lang = "fr-FR";
  u.rate = 1.05;
  const v = voix === "F" ? voixF : voixH;
  if (v) u.voice = v;
  speechSynthesis.speak(u);
}

function reinitialiser() {
  mission = null;
  agents.clear();
  $("#escouade").innerHTML = "";
  $("#plan").innerHTML = "";
  $("#flux").innerHTML = "";
  $("#livrable").innerHTML = "";
  $("#charts").innerHTML = "";
  $("#radar").innerHTML = "";
  $("#courant").textContent = "";
  $("#animer").style.display = "none";
  $("#contrat").textContent = "Livrable : …";
}

function carteAgent(nom) {
  if (agents.has(nom)) return agents.get(nom);
  const carte = document.createElement("div");
  carte.className = "agent";
  carte.innerHTML = `<div class="anneau"></div>
    <div class="nom">${nom}</div>
    <div class="etat">en veille</div>`;
  $("#escouade").appendChild(carte);
  agents.set(nom, carte);
  return carte;
}

function etatAgent(nom, etat, texte) {
  const carte = carteAgent(nom);
  carte.querySelector(".etat").textContent = texte || etat;
  carte.className = "agent " + etat;
}

function afficherFlotte(cles) {
  $("#flotte").innerHTML = cles.map(c =>
    `<div class="cle ${c.quarantaine ? "malade" : ""}">
     <b>${c.label}</b> ${c.rpm_utilise}/${c.rpm} rpm
     · ${c.en_vol} en vol · ${c.appels} appels</div>`).join("");
  $("#mode").textContent = "FLOTTE ARMÉE";
}

function pousserChart(c) {
  const panneau = $("#charts");
  const bloc = document.createElement("div");
  bloc.className = "chart";
  const canvas = document.createElement("canvas");
  bloc.appendChild(canvas);
  panneau.appendChild(bloc);
  new Chart(canvas, {
    type: c.type === "line" ? "line" : "bar",
    data: { labels: c.labels,
            datasets: [{ label: c.titre, data: c.data,
                         borderColor: "#4fd1ff",
                         backgroundColor: "rgba(79,209,255,.25)",
                         borderWidth: 2 }] },
    options: { responsive: true, plugins: { title: { display: true,
      text: c.titre, color: "#bfe9ff" } },
      scales: { x: { ticks: { color: "#7fb8d8" } },
                y: { ticks: { color: "#7fb8d8" } } } } });
  const note = document.createElement("p");
  note.className = "note-chart";
  note.textContent = c.note || "";
  bloc.appendChild(note);
}

function afficherArticle(m) {
  const md = m.article || "";
  const html = md
    .replace(/!\[([^\]]*)\]\(([^)]+)\)/g,
      '<img src="$2" alt="$1" class="illus">')
    .replace(/^# (.*)$/m, "<h1>$1</h1>")
    .replace(/^## (.*)$/gm, "<h2>$1</h2>")
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .split("\n").map(l =>
      l.startsWith("- ") ? "<li>" + l.slice(2) + "</li>" :
      l.startsWith("<") ? l : "<p>" + l + "</p>")
    .join("\n").replace(/<li><p>/g, "<li>").replace(/<\/p><\/li>/g, "</li>")
    .replace(/(<li>[\s\S]*?<\/li>)(?!\s*<li>)/g, "<ul>$1</ul>");
  $("#livrable").innerHTML = html;
}

/* ————— archive des missions ————— */
async function rafraichirHistorique() {
  const r = await fetch("/api/historique");
  const liste = await r.json();
  $("#historique").innerHTML = liste.map(e =>
    `<div class="histo" data-id="${e.id}">
     <span class="histo-q" title="${e.question.replace(/"/g, "&quot;")}">
       #${e.id} — ${(e.titre || e.question).slice(0, 46)}</span>
     <span class="histo-actions">
       <button data-a="voir">📖</button>
       <button data-a="relancer">🔄</button>
       <button data-a="modifier">✏️</button>
       <button data-a="supprimer">🗑</button>
     </span></div>`).join("")
    || '<p class="tick">Aucune mission archivée.</p>';
}

$("#historique").addEventListener("click", async (e) => {
  const btn = e.target.closest("button");
  if (!btn) return;
  const bloc = e.target.closest(".histo");
  const id = parseInt(bloc.dataset.id, 10);
  const action = btn.dataset.a;
  if (action === "voir") {
    const m = await (await fetch(`/api/historique/${id}`)).json();
    if (m.article) { afficherArticle(m); window.scrollTo(0, 0); }
    return;
  }
  if (action === "relancer") {
    reinitialiser();
    await fetch(`/api/historique/${id}/relancer`, { method: "POST" });
    return;
  }
  if (action === "modifier") {
    const m = await (await fetch(`/api/historique/${id}`)).json();
    const q = prompt("Modifier la question :", m.question || "");
    if (q && q.trim()) {
      await fetch(`/api/historique/${id}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q }) });
      rafraichirHistorique();
    }
    return;
  }
  if (action === "supprimer") {
    await fetch(`/api/historique/${id}`, { method: "DELETE" });
    rafraichirHistorique();
  }
});

/* ————— le FILM : décors SVG cinématiques animés (techniques des
CodePens rVoXJa, wEWyLE, PgEOWg, ZpPzYd et airnan) : décor vivant servi
par le serveur, transitions crossfade + Ken Burns (pas de clic, tout en
transition), ornements qui se dessinent (line-draw), texte en fade-up,
deux voix. ————— */
let manifest = null, sceneIdx = 0, enLecture = false, minuterie = null;
const decors = new Map();
let kenburnsSens = 1;

function delaiScene(t) { return Math.max(4000, Math.min(16000, (t.length / 15) * 1000)); }

async function decorSvg(sc) {
  const d = sc.decor || { type: "abstrait", palette: "nuit", graine: 7 };
  const cle = `${d.type}/${d.palette}`;
  if (!decors.has(cle)) {
    decors.set(cle, await (await fetch(`/api/decor/${cle}`)).text());
  }
  return decors.get(cle);
}

async function montrerScene(i) {
  if (!manifest || !manifest.length) return;
  sceneIdx = Math.max(0, Math.min(manifest.length - 1, i));
  const sc = manifest[sceneIdx];
  const stage = $("#stage");
  stage.classList.add("transition");
  await new Promise(r => setTimeout(r, 420));
  const svg = await decorSvg(sc);
  $("#scene-decor").innerHTML = svg;
  const img = $("#scene-img");
  if (sc.image) {
    img.src = `/media/${sc.image}`;
    img.style.display = "block";
    img.classList.remove("kb-a", "kb-b");
    void img.offsetWidth;
    img.classList.add(kenburnsSens > 0 ? "kb-a" : "kb-b");
    kenburnsSens = -kenburnsSens;
  } else {
    img.style.display = "none";
  }
  const role = sc.role === "titre" ? "titre" :
               sc.role === "générique de fin" ? "fin" : "exposé";
  $("#scene-texte").className = role === "titre" ? "grand-titre" :
    role === "fin" ? "fin-titre" : "";
  $("#scene-texte").textContent =
    (role === "exposé" ? `${sc.speaker} — ` : "") + sc.texte;
  $("#p-compteur").textContent = `${sceneIdx + 1} / ${manifest.length}`;
  $("#player-progression").style.width =
    `${(100 * sceneIdx) / Math.max(1, manifest.length - 1)}%`;
  const ornement = $("#ornement");
  const clone = ornement.cloneNode(true);
  ornement.replaceWith(clone);
  stage.classList.remove("transition");
}

function lireScene() {
  if (!manifest || !manifest.length) return;
  enLecture = true;
  $("#p-play").textContent = "⏸";
  const sc = manifest[sceneIdx];
  if ("speechSynthesis" in window) {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(sc.texte);
    u.lang = "fr-FR";
    u.rate = sc.role === "titre" ? 0.95 : 1.05;
    const v = sc.voix === "F" ? voixF : voixH;
    if (v) u.voice = v;
    u.onend = () => { if (enLecture) sceneSuivante(); };
    u.onerror = () => { if (enLecture) sceneSuivante(); };
    speechSynthesis.speak(u);
  } else {
    minuterie = setTimeout(sceneSuivante, delaiScene(sc.texte));
  }
}

async function sceneSuivante() {
  if (sceneIdx + 1 >= manifest.length) { pauseScene(); return; }
  await montrerScene(sceneIdx + 1);
  if (enLecture) lireScene();
}

function pauseScene() {
  enLecture = false;
  $("#p-play").textContent = "▶";
  if (minuterie) { clearTimeout(minuterie); minuterie = null; }
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}

$("#animer").addEventListener("click", async () => {
  if (!manifest || !manifest.length) return;
  $("#player").classList.remove("cache");
  enLecture = true;
  await montrerScene(0);
  lireScene();
});
$("#p-play").addEventListener("click", () => enLecture ? pauseScene() : lireScene());
$("#p-suivant").addEventListener("click", async () => { pauseScene(); await montrerScene(sceneIdx + 1); });
$("#p-avant").addEventListener("click", async () => { pauseScene(); await montrerScene(sceneIdx - 1); });
$("#p-fermer").addEventListener("click", () => { pauseScene(); $("#player").classList.add("cache"); });

/* ————— flux SSE ————— */
const SOURCES = new EventSource("/api/events");
SOURCES.onmessage = (e) => {
  const ev = JSON.parse(e.data);
  switch (ev.type) {
    case "systeme":
      log("◍ " + ev.texte, "sys");
      $("#mode").textContent = "FLOTTE ARMÉE";
      break;
    case "alerte":
      log("⚠ " + ev.texte, "err");
      $("#mode").textContent = "NON ARMÉE";
      break;
    case "mission":
      reinitialiser();
      mission = ev.mission;
      $("#contrat").textContent =
        "Livrable : " + (ev.contrat ? ev.contrat.type : "…");
      log("▶ Mission n°" + ev.mission + " — " + ev.question, "sys");
      break;
    case "plan":
      $("#plan").innerHTML = ev.plan.plan.map(
        p => `<div class="etape"><span class="num">§${p.n}</span>
              ${p.titre} <em>— ${p.agent}</em></div>`).join("");
      (ev.plan.agents || []).forEach(a => carteAgent(a.nom));
      break;
    case "recherche":
      log(`⌕ ${ev.moteur} : « ${ev.requete.slice(0, 46)}… » → ${ev.trouves} résultat(s)`);
      const jauge = document.createElement("span");
      jauge.className = "jauge-moteur" + (ev.trouves ? " plein" : "");
      jauge.title = ev.moteur + " : " + ev.trouves;
      $("#radar").appendChild(jauge);
      break;
    case "recherche_finie":
      log("⌕ Recherche terminée : " + ev.total + " documents", "sys");
      break;
    case "agent_debut":
      etatAgent(ev.agent, "actif", "écrit §" + ev.section);
      $("#courant").textContent = ev.agent + " → " + ev.titre;
      break;
    case "agent_fin":
      etatAgent(ev.agent, "fini", "§" + ev.section + " — " + ev.mots + " mots");
      log("✔ " + ev.agent + " — « " + ev.titre + " » (" + ev.mots + " mots)");
      break;
    case "note":
      log("✎ Comité : §" + ev.section + " noté " + ev.score + "/10");
      break;
    case "flotte":
      if (ev.cles) afficherFlotte(ev.cles);
      break;
    case "image":
      log("🖼 " + ev.nom + " générée par Agnes");
      break;
    case "livre":
      log("★ Livrable terminé en " + ev.duree + " s", "sys");
      afficherArticle(ev);
      (ev.charts || []).forEach(pousserChart);
      manifest = ev.manifest || [];
      $("#animer").style.display = manifest.length ? "block" : "none";
      rafraichirHistorique();
      break;
    case "tts":
      parler(ev.texte, ev.voix || "H");
      $("#parole").textContent = (ev.voix === "F" ? "👩 " : "👨 ") + ev.texte;
      break;
    case "erreur":
      log("✖ " + ev.texte, "err");
      break;
  }
};

/* ————— actions ————— */
async function armer() {
  const texte = $("#cles").value.trim();
  if (!texte) { log("⚠ Colle au moins une clé sk-… dans le champ.", "err"); return; }
  const r = await fetch("/api/cles", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texte }) });
  const data = await r.json();
  if (!r.ok) { log("⚠ " + (data.erreur || "armement refusé"), "err"); return; }
  afficherFlotte(data.stats);
  $("#cles").value = "";
  log("⏏ Flotte armée : " + data.cles + " clé(s), sauvegardée(s).", "sys");
}

async function lancer() {
  const question = $("#question").value.trim();
  if (!question) return;
  reinitialiser();
  const r = await fetch("/api/mission", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }) });
  if (!r.ok) {
    const err = await r.json().catch(() => ({}));
    log("⚠ " + (err.erreur || "mission refusée"), "err");
    return;
  }
  const data = await r.json();
  mission = data.mission;
  $("#contrat").textContent = "Livrable : " +
    (data.contrat ? data.contrat.type : "…");
}

$("#go").addEventListener("click", lancer);
$("#question").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); lancer(); }
});
$("#armer").addEventListener("click", armer);
$("#voix").addEventListener("click", () => {
  voixActive = !voixActive;
  $("#voix").textContent = voixActive ? "🔊 Voix : ON" : "🔇 Voix : OFF";
  if (!voixActive && "speechSynthesis" in window) speechSynthesis.cancel();
});

fetch("/api/flotte").then(r => r.json()).then(f => {
  if (f.armee) {
    afficherFlotte(f.cles);
  } else {
    $("#mode").textContent = "NON ARMÉE";
    $("#flotte").innerHTML =
      '<div class="cle">Colle tes clés API (une par ligne, sk-…) dans le ' +
      'champ ci-dessous, puis ARMER — ou remplis cles.json.</div>';
  }
});
rafraichirHistorique();

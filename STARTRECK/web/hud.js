/* STARTRECK — le HUD : constellation de la flotte, agents vivants, flux
d'événements, graphiques réels, voix de l'IA, armement de la flotte à
chaud (clés collées directement ici). */

const $ = (sel) => document.querySelector(sel);
let mission = null;
let voixActive = true;
const agents = new Map();

function log(texte, classe = "") {
  const ligne = document.createElement("div");
  ligne.className = "tick " + classe;
  ligne.textContent = texte;
  $("#flux").prepend(ligne);
  while ($("#flux").children.length > 60) $("#flux").lastChild.remove();
}

function parler(texte) {
  if (!voixActive || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(texte);
  u.lang = "fr-FR";
  u.rate = 1.05;
  u.pitch = 1.0;
  speechSynthesis.speak(u);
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
      mission = ev.mission;
      log("▶ Mission n°" + ev.mission + " — " + ev.question, "sys");
      $("#contrat").textContent =
        "Livrable : " + (ev.contrat ? ev.contrat.type : "…");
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
      break;
    case "tts":
      parler(ev.texte);
      $("#parole").textContent = "🔊 " + ev.texte;
      break;
    case "erreur":
      log("✖ " + ev.texte, "err");
      break;
  }
};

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
  $("#livrable").innerHTML = "";
  $("#charts").innerHTML = "";
  $("#radar").innerHTML = "";
  $("#plan").innerHTML = "";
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

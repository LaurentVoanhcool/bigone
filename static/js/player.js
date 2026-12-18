let MANIFEST = null;
let idx = 0;
let playing = false;
let audio = null;
let fallbackTimer = null;
let editMode = false;

function speakName(sp, sc) { return (sc && sc.name) || (sp === "H" ? "Julian" : "Éléa"); }

function fallbackDelay(text) {
  return Math.max(4000, Math.min(20000, (text.length / 15) * 1000));
}

function clearFallback() {
  if (fallbackTimer) { clearTimeout(fallbackTimer); fallbackTimer = null; }
}

async function showScene(i) {
  if (!MANIFEST) return;
  idx = Math.max(0, Math.min(MANIFEST.scenes.length - 1, i));
  const sc = MANIFEST.scenes[idx];
  // IMPORTANT : le SVG est injecté EN INLINE (pas en <img>). Un SVG chargé
  // via <img> passe en « mode sécurisé » : le navigateur y bloque les
  // images externes (<image href="/media/...">), donc les scènes habillées
  // par une image IA apparaissaient vides. En inline, l'image se charge.
  const stageSvg = document.getElementById("stage-svg");
  const v = `v=${sc.n}-${Date.now() % 100000}`;
  const swap = (html) => {
    stageSvg.style.opacity = "0";
    setTimeout(() => {
      if (html !== null) stageSvg.innerHTML = html;
      else { stageSvg.innerHTML = ""; const img = document.createElement("img");
             img.src = `/media/${sc.svg}?${v}`; img.alt = "scène";
             stageSvg.appendChild(img); }
      stageSvg.style.opacity = "1";
    }, 160);
  };
  try {
    const r = await fetch(`/media/${sc.svg}?${v}`);
    if (!r.ok) throw new Error("http " + r.status);
    swap(await r.text());
  } catch (e) {
    swap(null);
  }
  document.getElementById("scene-text").textContent = `${speakName(sc.speaker, sc)} — ${sc.texte}`;
  document.getElementById("scene-counter").textContent = `${idx + 1} / ${MANIFEST.scenes.length}`;
  document.getElementById("progress-bar").style.width =
    `${(100 * idx) / Math.max(1, MANIFEST.scenes.length - 1)}%`;
  if (editMode) loadEditFields();
}

function playScene() {
  if (!MANIFEST) return;
  playing = true;
  document.getElementById("btn-play").textContent = "⏸";
  clearFallback();
  const sc = MANIFEST.scenes[idx];
  if (audio) { audio.pause(); audio = null; }
  if (sc.audio) {
    audio = new Audio(`/media/${sc.audio}?v=${Date.now() % 100000}`);
    audio.onended = () => nextScene(true);
    audio.onerror = () => { fallbackTimer = setTimeout(() => nextScene(true), fallbackDelay(sc.texte)); };
    audio.play().catch(() => {
      fallbackTimer = setTimeout(() => nextScene(true), fallbackDelay(sc.texte));
    });
  } else {
    fallbackTimer = setTimeout(() => nextScene(true), fallbackDelay(sc.texte));
  }
}

function pauseScene() {
  playing = false;
  document.getElementById("btn-play").textContent = "▶";
  clearFallback();
  if (audio) audio.pause();
}

function nextScene(auto) {
  if (idx + 1 >= MANIFEST.scenes.length) { pauseScene(); return; }
  showScene(idx + 1);
  if (playing || auto) playScene();
}

function toggleEdit() {
  editMode = !editMode;
  document.getElementById("btn-edit").textContent =
    editMode ? "✅ Quitter l'édition" : "✏️ Modifier les textes";
  document.getElementById("edit-zone").classList.toggle("hidden", !editMode);
  if (editMode) { pauseScene(); loadEditFields(); }
}

function loadEditFields() {
  if (!MANIFEST) return;
  const sc = MANIFEST.scenes[idx];
  document.getElementById("edit-n").textContent = sc.n;
  document.getElementById("edit-texte").value = sc.texte;
  document.getElementById("edit-msg").textContent = "";
}

async function saveScene() {
  if (!MANIFEST) return;
  const sc = MANIFEST.scenes[idx];
  const texte = document.getElementById("edit-texte").value;
  document.getElementById("edit-msg").textContent = "Régénération du SVG et de la voix…";
  try {
    const r = await fetch(`/api/mission/${window.MISSION_ID}/animation/scene/${sc.n}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texte })
    });
    if (r.ok) {
      const data = await r.json();
      if (data.scene) MANIFEST.scenes[idx] = data.scene;
      showScene(idx);
      document.getElementById("edit-msg").textContent = "✅ Enregistré.";
    } else {
      document.getElementById("edit-msg").textContent = "❌ Échec de l'enregistrement.";
    }
  } catch (e) {
    document.getElementById("edit-msg").textContent = "❌ Erreur réseau.";
  }
}

async function exportMp4() {
  document.getElementById("export-state").textContent = "export lancé…";
  try {
    await fetch(`/mission/${window.MISSION_ID}/animation/export`, { method: "POST" });
    pollExport();
  } catch (e) {
    document.getElementById("export-state").textContent = "erreur réseau";
  }
}

let exportPoll = null;
function pollExport() {
  if (exportPoll) clearInterval(exportPoll);
  exportPoll = setInterval(async () => {
    try {
      const r = await fetch(`/api/mission/${window.MISSION_ID}/animation/export`);
      const s = await r.json();
      if (s.state === "pending") {
        document.getElementById("export-state").textContent =
          `conversion… ${s.done || 0}/${s.total || "?"}`;
      } else if (s.state === "done") {
        clearInterval(exportPoll);
        document.getElementById("export-state").innerHTML =
          `<a href="/media/${s.path}" download>⬇️ Télécharger le MP4</a>`;
      } else if (s.state === "error") {
        clearInterval(exportPoll);
        document.getElementById("export-state").textContent = `❌ ${s.error || "échec"}`;
      }
    } catch (e) { /* on retente */ }
  }, 2000);
}

document.getElementById("btn-play").onclick = () => playing ? pauseScene() : playScene();
document.getElementById("btn-prev").onclick = () => { const was = playing; pauseScene(); showScene(idx - 1); if (was) playScene(); };
document.getElementById("btn-next").onclick = () => { const was = playing; pauseScene(); nextScene(false); if (was) playScene(); };
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "TEXTAREA") return;
  if (e.key === " ") { e.preventDefault(); playing ? pauseScene() : playScene(); }
  if (e.key === "ArrowRight") document.getElementById("btn-next").click();
  if (e.key === "ArrowLeft") document.getElementById("btn-prev").click();
});

async function init() {
  try {
    const r = await fetch(`/api/mission/${window.MISSION_ID}/animation`);
    if (!r.ok) return;
    MANIFEST = await r.json();
    showScene(0);
    const withAudio = MANIFEST.scenes.filter(s => s.audio).length;
    document.getElementById("player-note").textContent = withAudio
      ? `${withAudio} scène(s) avec voix française (TTS locale). Espace = lecture/pause, ← → = navigation.`
      : "Pas d'audio disponible : diaporama minuté (TTS locale indisponible sur cette machine).";
    const st = await fetch(`/api/mission/${window.MISSION_ID}/animation/export`);
    const s = await st.json();
    if (s.state === "done") {
      document.getElementById("export-state").innerHTML =
        `<a href="/media/${s.path}" download>⬇️ Télécharger le MP4</a>`;
    }
  } catch (e) { /* page statique */ }
}

init();

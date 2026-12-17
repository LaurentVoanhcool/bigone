let MANIFEST = null;
let idx = 0;
let playing = false;
let audio = null;
let fallbackTimer = null;

function speakName(sp) { return sp === "H" ? "Marc" : "Léa"; }

function fallbackDelay(text) {
  return Math.max(4000, Math.min(20000, (text.length / 15) * 1000));
}

function clearFallback() {
  if (fallbackTimer) { clearTimeout(fallbackTimer); fallbackTimer = null; }
}

function showScene(i) {
  if (!MANIFEST) return;
  idx = Math.max(0, Math.min(MANIFEST.scenes.length - 1, i));
  const sc = MANIFEST.scenes[idx];
  document.getElementById("scene-img").src = `/media/${sc.svg}?v=${sc.n}`;
  document.getElementById("subtitle").textContent = `${speakName(sc.speaker)} — ${sc.texte}`;
  document.getElementById("scene-counter").textContent = `${idx + 1} / ${MANIFEST.scenes.length}`;
  document.getElementById("progress-bar").style.width =
    `${(100 * idx) / Math.max(1, MANIFEST.scenes.length - 1)}%`;
}

function playScene() {
  if (!MANIFEST) return;
  playing = true;
  document.getElementById("btn-play").textContent = "⏸";
  clearFallback();
  const sc = MANIFEST.scenes[idx];
  if (audio) { audio.pause(); audio = null; }
  if (sc.audio) {
    audio = new Audio(`/media/${sc.audio}`);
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

document.getElementById("btn-play").onclick = () => playing ? pauseScene() : playScene();
document.getElementById("btn-prev").onclick = () => { const was = playing; pauseScene(); showScene(idx - 1); if (was) playScene(); };
document.getElementById("btn-next").onclick = () => { const was = playing; pauseScene(); nextScene(false); if (was) playScene(); };
document.addEventListener("keydown", (e) => {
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
  } catch (e) { /* on retentera pas : page statique */ }
}

init();

"""STARTRECK — flotte de clés API Agnes (production réelle, aucun mode
démo) : chaque clé a son RPM propre (fenêtre glissante de 60 s), son
parallélisme, son circuit breaker ; le maître distribue les appels en
round-robin équitable. Les réponses tronquées (finish_reason « length »)
sont poursuivies et fusionnées ; les images passent par
/images/generations (b64) avec un quota image séparé par clé. Les clés se
chargent depuis l'environnement, cles.json (recherché à plusieurs
endroits), la base BIGONE voisine, ou COLLÉES DIRECTEMENT dans le HUD
(armement à chaud + sauvegarde automatique)."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import sqlite3
import time
from pathlib import Path

import httpx

RPM_WINDOW = 60.0
REQUEST_TIMEOUT = 120.0
IMAGE_TIMEOUT = 180.0
BASE = os.environ.get("STARTRECK_BASE", "https://apihub.agnes-ai.com/v1")
MODEL = os.environ.get("STARTRECK_MODEL", "agnes-3.0-flash")
MODEL_FALLBACK = os.environ.get("STARTRECK_MODEL_FALLBACK", "agnes-2.5-flash")
IMAGE_MODEL = os.environ.get("STARTRECK_IMAGE_MODEL", "agnes-image-2.5-flash")
IMAGE_RPM_PAR_CLE = int(os.environ.get("STARTRECK_IMAGE_RPM", "6"))
PARALLEL_PAR_CLE = int(os.environ.get("STARTRECK_PARALLEL", "2"))
RPM_DEFAUT = int(os.environ.get("STARTRECK_RPM_DEFAUT", "30"))
MEDIA = Path(__file__).resolve().parent.parent / "media"
CODE_DIR = Path(__file__).resolve().parent.parent

NUDITY_BAN = ("STRICT RULE: absolutely no nudity, no nude figures, no "
              "erotic or sexualized content of any kind; every figure is "
              "fully clothed. No text in the image.")

SK_RE = re.compile(r"sk-[A-Za-z0-9_\-]{8,}")


class Cle:
    def __init__(self, label: str, api_key: str, rpm: int):
        self.label = label
        self.api_key = api_key
        self.rpm = max(1, rpm)
        self.parallel = PARALLEL_PAR_CLE
        self.fenetre: list[float] = []
        self.img_fenetre: list[float] = []
        self.en_vol = 0
        self.echecs = 0
        self.quarantaine_jusqua = 0.0
        self.appels = 0
        self.appels_image = 0
        self.lock = asyncio.Lock()

    def rpm_utilise(self, now: float) -> int:
        return len([t for t in self.fenetre if now - t < RPM_WINDOW])

    def img_rpm_utilise(self, now: float) -> int:
        return len([t for t in self.img_fenetre if now - t < RPM_WINDOW])

    def dispo(self, now: float) -> bool:
        return (self.quarantaine_jusqua <= now
                and self.en_vol < self.parallel
                and self.rpm_utilise(now) < self.rpm)

    def attente(self, now: float) -> float:
        """Secondes à attendre avant que cette clé redevienne utilisable."""
        q = max(0.0, self.quarantaine_jusqua - now)
        if q > 0:
            return q
        if self.rpm_utilise(now) >= self.rpm and self.fenetre:
            plus_ancien = min(self.fenetre)
            return max(0.05, RPM_WINDOW - (now - plus_ancien))
        return 0.0


class Flotte:
    def __init__(self) -> None:
        self.cles: list[Cle] = []
        self.client: httpx.AsyncClient | None = None
        self.origine = ""

    # ————— chargement —————
    def charger(self) -> int:
        cles: list[tuple[str, str, int]] = []
        cru = os.environ.get("STARTRECK_API_KEYS", "")
        if cru:
            cles = parser_cles(cru)
        if not cles:
            cles, self.origine = self._cles_fichier()
        if not cles:
            cles = self._cles_bigone()
        self.cles = [Cle(label, cle, rpm) for label, cle, rpm in cles]
        return len(self.cles)

    def armer_texte(self, texte: str) -> int:
        """Arme la flotte depuis un texte collé dans le HUD (une clé par
        ligne, format libre : « sk-… » ou « label|rpm|sk-… »), et sauvegarde
        automatiquement dans cles.json pour survivre au redémarrage ET au
        retéléchargement du .bat (sauvegarde hors du dossier extrait)."""
        cles = parser_cles(texte)
        if not cles:
            return 0
        self.cles = [Cle(label, cle, rpm) for label, cle, rpm in cles]
        self.origine = "collées dans le HUD"
        self._sauvegarder(cles)
        return len(self.cles)

    @staticmethod
    def _chemin_sauvegarde() -> Path:
        """L'endroit stable : PROFILE\\STARTRECK\\cles.json — jamais dans le
        dossier extrait (bigone-main), que le .bat écrase à chaque mise à
        jour."""
        dossier = Path.home() / "STARTRECK"
        try:
            dossier.mkdir(parents=True, exist_ok=True)
            return dossier / "cles.json"
        except Exception:
            return CODE_DIR / "cles.json"

    def _sauvegarder(self, cles: list[tuple[str, str, int]]) -> None:
        try:
            self._chemin_sauvegarde().write_text(
                json.dumps({"cles": [f"{l}|{r}|{k}" for l, r, k in cles]},
                           ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def chemins_cles(self) -> list[Path]:
        candidats = []
        env = os.environ.get("STARTRECK_KEYS_FILE", "")
        if env:
            candidats.append(Path(env))
        candidats += [
            self._chemin_sauvegarde(),
            CODE_DIR / "cles.json",
            Path.cwd() / "cles.json",
            Path.cwd().parent / "cles.json",
            CODE_DIR.parent / "cles.json",
        ]
        vus: set[Path] = set()
        out = []
        for c in candidats:
            if c not in vus:
                vus.add(c)
                out.append(c)
        return out

    def _cles_fichier(self) -> tuple[list[tuple[str, str, int]], str]:
        for fichier in self.chemins_cles():
            if not fichier.exists():
                continue
            try:
                data = json.loads(fichier.read_text(encoding="utf-8"))
            except Exception:
                continue
            entrees = data.get("cles") if isinstance(data, dict) else data
            cles = parser_cles("\n".join(str(e) for e in entrees)
                               if isinstance(entrees, list) else "")
            if cles:
                return cles, str(fichier)
        return [], ""

    def _cles_bigone(self) -> list[tuple[str, str, int]]:
        """Import automatique des clés actives d'une installation BIGONE
        voisine (data/bigone.db, table api_keys) : si tu as déjà armé
        BIGONE, STARTRECK démarre armé, sans rien retaper."""
        for candidat in (CODE_DIR.parent / "data" / "bigone.db",
                         Path.home() / "STARTRECK" / "data" / "bigone.db"):
            if not candidat.exists():
                continue
            try:
                con = sqlite3.connect(f"file:{candidat}?mode=ro", uri=True)
                rows = con.execute(
                    "SELECT COALESCE(label, ''), api_key, rpm_limit "
                    "FROM api_keys WHERE active = 1 ORDER BY id").fetchall()
                con.close()
                if rows:
                    self.origine = f"importées de {candidat.parent.name}"
                    return [(r[0] or f"bigone-{i}", r[1],
                             max(1, int(r[2] or RPM_DEFAUT)))
                            for i, r in enumerate(rows, 1)]
            except Exception:
                continue
        return []

    async def _http(self) -> httpx.AsyncClient:
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(timeout=REQUEST_TIMEOUT)
        return self.client

    # ————— texte —————
    async def call(self, messages: list[dict], max_tokens: int = 2400,
                   temperature: float = 0.7, segments: int = 3) -> str:
        texte, _ = await self._call_detail(messages, max_tokens, temperature)
        for _ in range(max(0, segments - 1)):
            if len(texte.split()) < 40 or not texte.strip():
                break
            chain = messages + [
                {"role": "assistant", "content": texte},
                {"role": "user",
                 "content": "Reprends EXACTEMENT là où tu t'es arrêté, sans "
                            "répéter la moindre phrase déjà écrite, même "
                            "style, jusqu'à la fin naturelle."}]
            suite, fini = await self._call_detail(chain, max_tokens,
                                                  temperature)
            texte = self._fusion(texte, suite)
            if fini:
                break
        return texte

    async def _call_detail(self, messages, max_tokens, temperature
                           ) -> tuple[str, bool]:
        """(texte, fini) — fini=True quand le modèle a terminé naturellement."""
        last_error: Exception | None = None
        for _ in range(12):
            now = time.monotonic()
            dispo = sorted((c for c in self.cles if c.dispo(now)),
                           key=lambda c: (c.en_vol, c.rpm_utilise(now)))
            if dispo:
                cle = dispo[0]
                async with cle.lock:
                    now = time.monotonic()
                    cle.fenetre = [t for t in cle.fenetre
                                   if now - t < RPM_WINDOW]
                    cle.fenetre.append(now)
                    cle.en_vol += 1
                    cle.appels += 1
                try:
                    return await self._execute_texte(cle, messages, max_tokens,
                                                     temperature)
                except Exception as exc:
                    last_error = exc
                finally:
                    cle.en_vol -= 1
            attentes = [c.attente(time.monotonic()) for c in self.cles]
            await asyncio.sleep(min(attentes) if attentes else 0.4)
        raise last_error or RuntimeError(
            "flotte saturée : toutes les clés sont en quarantaine")

    async def _execute_texte(self, cle: Cle, messages, max_tokens,
                             temperature) -> tuple[str, bool]:
        http = await self._http()
        erreur: Exception | None = None
        for model in (MODEL, MODEL_FALLBACK):
            try:
                resp = await http.post(
                    f"{BASE}/chat/completions",
                    json={"model": model, "messages": messages,
                          "max_tokens": max_tokens,
                          "temperature": temperature},
                    headers={"Authorization": f"Bearer {cle.api_key}"})
                if resp.status_code == 429:
                    cle.quarantaine_jusqua = time.monotonic() + 10
                    continue
                if resp.status_code >= 400:
                    cle.echecs += 1
                    continue
                data = resp.json()
                choix = (data.get("choices") or [{}])[0]
                contenu = choix.get("message", {}).get("content", "")
                if contenu.strip():
                    cle.echecs = 0
                    return contenu, choix.get("finish_reason") != "length"
            except Exception as exc:
                cle.echecs += 1
                erreur = exc
                continue
        cle.quarantaine_jusqua = time.monotonic() + 30
        raise erreur or RuntimeError(
            f"clé {cle.label} : tous les modèles ont échoué")

    @staticmethod
    def _fusion(texte: str, suite: str) -> str:
        suite = suite.strip()
        if not suite:
            return texte
        limite = min(len(texte), len(suite), 400)
        for taille in range(limite, 7, -1):
            if texte[-taille:] == suite[:taille]:
                return texte + suite[taille:]
        return texte.rstrip() + (" " if texte[-1:].isalnum() else "\n") + suite

    # ————— images —————
    async def image(self, prompt: str, chemin: Path, taille: str = "1024x1024"
                    ) -> Path | None:
        prompt = f"{prompt.strip()[:850]} — {NUDITY_BAN}"
        for _ in range(6):
            now = time.monotonic()
            dispo = sorted((c for c in self.cles
                            if c.quarantaine_jusqua <= now
                            and c.img_rpm_utilise(now) < IMAGE_RPM_PAR_CLE),
                           key=lambda c: c.img_rpm_utilise(now))
            if not dispo:
                await asyncio.sleep(1.0)
                continue
            cle = dispo[0]
            cle.img_fenetre.append(time.monotonic())
            cle.appels_image += 1
            http = await self._http()
            try:
                resp = await http.post(
                    f"{BASE}/images/generations",
                    json={"model": IMAGE_MODEL, "prompt": prompt, "n": 1,
                          "size": taille, "response_format": "b64_json"},
                    headers={"Authorization": f"Bearer {cle.api_key}"},
                    timeout=IMAGE_TIMEOUT)
                if resp.status_code == 429:
                    cle.quarantaine_jusqua = time.monotonic() + 12
                    continue
                if resp.status_code >= 400:
                    cle.echecs += 1
                    continue
                b64 = (resp.json().get("data") or [{}])[0].get("b64_json", "")
                if b64:
                    cle.echecs = 0
                    chemin.parent.mkdir(parents=True, exist_ok=True)
                    chemin.write_bytes(base64.b64decode(b64))
                    return chemin
            except Exception:
                cle.echecs += 1
                continue
        return None

    def stats(self) -> list[dict]:
        now = time.monotonic()
        return [{"label": c.label, "rpm": c.rpm,
                 "rpm_utilise": c.rpm_utilise(now), "en_vol": c.en_vol,
                 "appels": c.appels, "images": c.appels_image,
                 "echecs": c.echecs,
                 "quarantaine": c.quarantaine_jusqua > now}
                for c in self.cles]


def parser_cles(texte: str) -> list[tuple[str, str, int]]:
    """Parse un texte libre : « label|rpm|sk-… » ou juste « sk-… », une
    entrée par ligne, et même un JSON collé en vrac (tous les sk- sont
    extraits, les doublons ignorés)."""
    out: list[tuple[str, str, int]] = []
    vues: set[str] = set()

    def ajouter(label: str, cle: str, rpm: int) -> None:
        cle = cle.strip()
        if not cle or cle in vues:
            return
        vues.add(cle)
        out.append((label or f"cle-{len(out) + 1}", cle, max(1, rpm)))

    for brut in (texte or "").splitlines():
        brut = brut.strip()
        if not brut or brut.startswith(("#", "//")):
            continue
        for m in re.finditer(r'([^|"\[\]{}]+)\|(\d{1,4})\|'
                             r'(sk-[A-Za-z0-9_\-]{8,})', brut):
            ajouter(m.group(1).strip().strip('" ,'), m.group(3),
                    int(m.group(2)))
        for m in SK_RE.finditer(brut):
            ajouter("", m.group(0), RPM_DEFAUT)
    return out


FLOTTE = Flotte()


def extraire_json(brut: str):
    brut = (brut or "").strip()
    if brut.startswith("```"):
        brut = brut.split("```")[1]
        if brut.startswith("json"):
            brut = brut[4:]
    for ouvrant, fermant in (("{", "}"), ("[", "]")):
        debut = brut.find(ouvrant)
        if debut == -1:
            continue
        profondeur = 0
        for i in range(debut, len(brut)):
            if brut[i] == ouvrant:
                profondeur += 1
            elif brut[i] == fermant:
                profondeur -= 1
                if profondeur == 0:
                    try:
                        return json.loads(brut[debut:i + 1])
                    except Exception:
                        break
    return None

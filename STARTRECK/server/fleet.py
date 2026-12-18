"""STARTRECK — flotte de clés API : chaque clé a son RPM propre (token
bucket glissant), son parallélisme, son circuit breaker ; le maître
distribue les appels en round-robin équitable et synchronisé. Toutes les
métriques sont exposées en direct pour le tableau de bord."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import httpx

RPM_WINDOW = 60.0
REQUEST_TIMEOUT = 90.0
BASE = os.environ.get("STARTRECK_BASE", "https://apihub.agnes-ai.com/v1")
MODEL = os.environ.get("STARTRECK_MODEL", "agnes-3.0-flash")
MODEL_FALLBACK = os.environ.get("STARTRECK_MODEL_FALLBACK", "agnes-2.5-flash")


class Cle:
    def __init__(self, label: str, api_key: str, rpm: int, parallel: int = 2):
        self.label = label
        self.api_key = api_key
        self.rpm = max(1, rpm)
        self.parallel = max(1, parallel)
        self.fenetre: list[float] = []
        self.en_vol = 0
        self.echecs = 0
        self.quarantaine_jusqua = 0.0
        self.appels = 0
        self.lock = asyncio.Lock()

    def rpm_utilise(self, now: float) -> int:
        return len([t for t in self.fenetre if now - t < RPM_WINDOW])

    def dispo(self, now: float) -> bool:
        return (self.quarantaine_jusqua <= now
                and self.en_vol < self.parallel
                and self.rpm_utilise(now) < self.rpm)

    def attente(self, now: float) -> float:
        if self.rpm_utilise(now) >= self.rpm:
            return max(0.05, RPM_WINDOW - (now - self.fenetre[0]) + 0.05)
        return 0.0


class Flotte:
    """Le pool synchronisé par le maître : une requête part sur la clé la
    plus libre, jamais au-delà du RPM déclaré, et les clés malades sont
    mises en quarantaine automatiquement."""

    def __init__(self) -> None:
        self.cles: list[Cle] = []
        self.client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    def charger(self) -> int:
        cru = os.environ.get("STARTRECK_API_KEYS", "")
        fichier = Path(os.environ.get(
            "STARTRECK_KEYS_FILE",
            str(Path(__file__).resolve().parent.parent / "cles.json")))
        if fichier.exists():
            try:
                contenu = fichier.read_text(encoding="utf-8").strip()
                try:
                    data = json.loads(contenu)
                    if isinstance(data, dict) and \
                            isinstance(data.get("cles"), list):
                        cru = "\n".join(str(x) for x in data["cles"])
                    else:
                        cru = contenu
                except Exception:
                    cru = contenu
            except Exception:
                pass
        cles: list[Cle] = []
        for i, brut in enumerate([c for c in cru.replace("\n", ",").split(",")
                                  if c.strip()], 1):
            morceaux = brut.strip().split("|")
            cle = morceaux[-1].strip()
            rpm = int(morceaux[1]) if len(morceaux) > 1 and \
                morceaux[1].strip().isdigit() else 30
            label = morceaux[0].strip() if len(morceaux) > 1 else f"clé-{i}"
            cles.append(Cle(label, cle, rpm))
        self.cles = cles
        return len(cles)

    async def _http(self) -> httpx.AsyncClient:
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(timeout=REQUEST_TIMEOUT)
        return self.client

    async def call(self, messages: list[dict], max_tokens: int = 2400,
                   temperature: float = 0.7) -> str:
        if not self.cles:
            raise RuntimeError("aucune clé API — lance le mode démo")
        last_error: Exception | None = None
        for tour in range(6):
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
                    return await self._execute(cle, messages, max_tokens,
                                               temperature)
                finally:
                    cle.en_vol -= 1
            attentes = [c.attente(time.monotonic()) for c in self.cles]
            await asyncio.sleep(min(attentes) if attentes else 0.5)
        raise last_error or RuntimeError("flotte saturée : toutes les clés "
                                         "sont en quarantaine")

    async def _execute(self, cle: Cle, messages: list[dict], max_tokens: int,
                       temperature: float) -> str:
        http = await self._http()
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
                    if cle.echecs >= 3:
                        cle.quarantaine_jusqua = time.monotonic() + 60
                    continue
                data = resp.json()
                contenu = (data.get("choices") or [{}])[0].get(
                    "message", {}).get("content", "")
                if contenu.strip():
                    cle.echecs = 0
                    return contenu
            except Exception:
                cle.echecs += 1
                continue
        cle.quarantaine_jusqua = time.monotonic() + 30
        raise RuntimeError(f"clé {cle.label} : tous les modèles ont échoué")

    def stats(self) -> list[dict]:
        now = time.monotonic()
        return [{"label": c.label, "rpm": c.rpm,
                 "rpm_utilise": c.rpm_utilise(now), "en_vol": c.en_vol,
                 "appels": c.appels, "echecs": c.echecs,
                 "quarantaine": c.quarantaine_jusqua > now}
                for c in self.cles]


FLOTTE = Flotte()


def extraire_json(brut: str):
    """Premier objet/tableau JSON valide dans la réponse du modèle."""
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

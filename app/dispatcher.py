"""Client Agnes AI compatible OpenAI — pool de clés, RPM individuel par clé,
circuit breaker, 1 requête simultanée par clé.
"""
from __future__ import annotations

import asyncio
import json
import re
import time

import httpx

from . import config
from .db import db


class KeyState:
    def __init__(self, key_id: int, api_key: str, label: str, rpm_limit: int) -> None:
        self.key_id = key_id
        self.api_key = api_key
        self.label = label
        self.rpm_limit = max(1, rpm_limit)
        self.in_flight = 0
        self.fail_streak = 0
        self.quarantined_until = 0.0
        self.window: list[float] = []
        self.lock = asyncio.Lock()

    def rpm_used(self, now: float) -> int:
        return len([t for t in self.window if now - t < config.RPM_WINDOW_SECONDS])

    def available(self, now: float) -> bool:
        return self.quarantined_until <= now and self.in_flight < config.MAX_PARALLEL_PER_KEY


class Dispatcher:
    def __init__(self) -> None:
        self.states: dict[int, KeyState] = {}
        self.client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    async def _http(self) -> httpx.AsyncClient:
        if self.client is None or self.client.is_closed:
            self.client = httpx.AsyncClient(timeout=config.REQUEST_TIMEOUT)
        return self.client

    async def refresh(self) -> list[KeyState]:
        rows = db().execute(
            "SELECT id, api_key, label, rpm_limit FROM api_keys WHERE active = 1 ORDER BY id"
        ).fetchall()
        async with self._lock:
            live = {r["id"] for r in rows}
            for kid in list(self.states):
                if kid not in live:
                    del self.states[kid]
            for r in rows:
                if r["id"] not in self.states:
                    self.states[r["id"]] = KeyState(r["id"], r["api_key"], r["label"] or "", r["rpm_limit"])
                else:
                    self.states[r["id"]].rpm_limit = max(1, r["rpm_limit"])
            return list(self.states.values())

    def _stats(self, state: KeyState, ok: bool, tokens: int) -> None:
        conn = db()
        conn.execute(
            "INSERT INTO key_stats(key_id, requests_total, requests_ok, requests_fail,"
            " tokens_total, last_used) VALUES (?, 1, ?, ?, ?, datetime('now'))"
            " ON CONFLICT(key_id) DO UPDATE SET requests_total = requests_total + 1,"
            " requests_ok = requests_ok + excluded.requests_ok,"
            " requests_fail = requests_fail + excluded.requests_fail,"
            " tokens_total = tokens_total + excluded.tokens_total,"
            " last_used = datetime('now')",
            (state.key_id, 1 if ok else 0, 0 if ok else 1, tokens),
        )
        conn.commit()

    async def _throttle(self, state: KeyState) -> None:
        while True:
            now = time.time()
            state.window = [t for t in state.window if now - t < config.RPM_WINDOW_SECONDS]
            if len(state.window) < state.rpm_limit:
                state.window.append(now)
                return
            wait = config.RPM_WINDOW_SECONDS - (now - state.window[0]) + 0.05
            await asyncio.sleep(max(0.05, wait))

    async def call(self, messages: list[dict], max_tokens: int = 1600,
                   temperature: float = 0.85, key: KeyState | None = None,
                   strong: bool = False) -> tuple[str, KeyState]:
        """Appel LLM simple : renvoie (texte, clé utilisée)."""
        text, used, _finish = await self.call_detail(messages, max_tokens,
                                                     temperature, key, strong)
        return text, used

    async def call_detail(self, messages: list[dict], max_tokens: int = 1600,
                          temperature: float = 0.85, key: KeyState | None = None,
                          strong: bool = False) -> tuple[str, KeyState, str]:
        """Comme call(), mais renvoie aussi le finish_reason du modèle
        (« length » = réponse tronquée par max_tokens). Appel LLM qui
        n'abandonne jamais sur une panne de clé : la clé demandée (ou la moins
        chargée) d'abord, puis toutes les autres, puis de nouveaux rounds sur
        tout le pool — config.CALL_ROUNDS fois.
        strong=True : utilise le modèle fort (config.TEXT_MODEL_STRONG) pour
        les étapes de synthèse — comité, éditeur, fact-checker, maître."""
        last_error: Exception | None = None
        for round_i in range(config.CALL_ROUNDS):
            if round_i:
                await asyncio.sleep(config.CALL_ROUND_DELAY)
            states = await self.refresh()
            if not states:
                raise RuntimeError("Aucune clé API configurée")
            now = time.time()
            if key is not None:
                order = [s for s in states if s.key_id == key.key_id]
                order += [s for s in states
                          if s.key_id != key.key_id and s.available(now)]
            else:
                order = [s for s in states if s.available(now)]
            if not order:
                last_error = RuntimeError(
                    "Toutes les clés sont en quarantine/rate limit")
                continue
            order.sort(key=lambda s: (s.key_id != (key.key_id if key else -1),
                                      s.in_flight, s.rpm_used(now), s.fail_streak))
            for k in order:
                try:
                    async with k.lock:
                        k.in_flight += 1
                        try:
                            return await self._execute(k, messages, max_tokens,
                                                       temperature, strong)
                        finally:
                            k.in_flight -= 1
                except Exception as exc:  # noqa: BLE001 — la clé suivante prend le relais
                    last_error = exc
        raise last_error or RuntimeError("Aucune clé API disponible")

    async def call_long(self, messages: list[dict], max_tokens: int = 2600,
                        temperature: float = 0.85, strong: bool = False,
                        max_segments: int | None = None) -> str:
        """Grands contenus : si le modèle s'arrête sur finish_reason « length »
        (texte tronqué), on lui redemande la suite et on fusionne, jusqu'à
        max_segments segments. Évite les textes coupés en plein milieu."""
        segments = max_segments or config.LONGFORM_MAX_SEGMENTS
        text, _key, finish = await self.call_detail(messages, max_tokens,
                                                    temperature, None, strong)
        chain = list(messages)
        for _ in range(max(0, segments - 1)):
            if finish != "length" or not text.strip():
                break
            chain = chain + [
                {"role": "assistant", "content": text},
                {"role": "user",
                 "content": "Reprends EXACTEMENT là où tu t'es arrêté, sans "
                            "répéter la moindre phrase déjà écrite, sans "
                            "transition ni reprise au début, même style et "
                            "mêmes exigences, jusqu'à la fin naturelle."}]
            nxt, _key, finish = await self.call_detail(chain, max_tokens,
                                                       temperature)
            text = self._merge(text, nxt)
        return text

    @staticmethod
    def _merge(text: str, nxt: str) -> str:
        """Fusionne un segment tronqué avec sa suite en supprimant le
        chevauchement si le modèle a répété la fin du segment précédent."""
        nxt = nxt.strip()
        if not nxt:
            return text
        limit = min(len(text), len(nxt), 400)
        for size in range(limit, 7, -1):
            if text[-size:] == nxt[:size]:
                suite = nxt[size:]
                if suite and (text[-1:].isalnum() or text[-1:] in '»"\'') \
                        and suite[:1].isalnum():
                    return text + " " + suite
                return text + suite
        if text.endswith(("\n", " ", "-")):
            return text + nxt
        if text.rstrip().endswith((".", "!", "?", ":", '"', "»")):
            return text.rstrip() + "\n\n" + nxt
        return text + nxt

    async def _execute(self, key: KeyState, messages: list[dict],
                       max_tokens: int, temperature: float,
                       strong: bool = False) -> tuple[str, KeyState]:
        await self._throttle(key)
        http = await self._http()
        models = [config.TEXT_MODEL_STRONG if strong and config.TEXT_MODEL_STRONG
                  else config.TEXT_MODEL, config.TEXT_MODEL_FALLBACK]
        if strong:
            max_tokens = max(max_tokens, 4000)
        last_error = ""
        t0 = time.time()
        for model in models:
            payload = {"model": model, "messages": messages,
                       "max_tokens": max_tokens, "temperature": temperature}
            if strong and config.REASONING_EFFORT:
                payload["reasoning_effort"] = config.REASONING_EFFORT
            try:
                resp = await http.post(
                    f"{config.AGNES_BASE}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {key.api_key}"},
                )
                if resp.status_code == 429:
                    last_error = "429 rate limit"
                    await asyncio.sleep(5)
                    continue
                if resp.status_code >= 400:
                    body = (resp.text or "")[:300]
                    last_error = f"HTTP {resp.status_code} ({model}) : {body}"
                    continue
                data = resp.json()
                if not isinstance(data, dict):
                    last_error = f"réponse non JSON objet ({model})"
                    continue
                choices = data.get("choices") or []
                choice = choices[0] if choices and isinstance(choices[0], dict) else {}
                message = choice.get("message") or {}
                if not isinstance(message, dict):
                    message = {}
                text = str(message.get("content") or "")
                if not text:
                    last_error = f"réponse vide ({model})"
                    continue
                usage = data.get("usage") or {}
                tokens = int(usage.get("total_tokens") or 0) \
                    if isinstance(usage, dict) else 0
                key.fail_streak = 0
                self._stats(key, True, tokens)
                finish = str(choice.get("finish_reason") or "")
                return text, key, finish
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
        key.fail_streak += 1
        if key.fail_streak >= config.FAIL_STREAK_LIMIT:
            key.quarantined_until = time.time() + config.FAIL_QUARANTINE_SECONDS
        self._stats(key, False, 0)
        raise RuntimeError(f"Clé {key.label or key.key_id} : {last_error}")

    async def rpm_view(self) -> list[dict]:
        states = await self.refresh()
        now = time.time()
        return [{"key_id": s.key_id, "label": s.label or f"clé {s.key_id}",
                 "rpm_limit": s.rpm_limit, "rpm_used": s.rpm_used(now),
                 "in_flight": s.in_flight,
                 "quarantined": s.quarantined_until > now,
                 "fail_streak": s.fail_streak} for s in states]


dispatcher = Dispatcher()


def extract_json(text: str) -> list | dict | None:
    """Extrait le JSON d'une réponse LLM en tolérant les erreurs classiques :
    bloc de code markdown ```json, texte avant/après, virgules traînantes,
    guillemets typographiques et crochets/accolades fermants manquants."""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = min([i for i in (text.find("["), text.find("{")) if i >= 0],
                default=-1)
    if start < 0:
        return None
    ouvrant, fermant = ("[", "]") if text[start] == "[" else ("{", "}")
    depth = 0
    end = -1
    in_str = False
    esc = False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == ouvrant:
            depth += 1
        elif c == fermant:
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if end < 0:
        end = len(text)
    candidat = text[start:end]
    essais = [candidat,
              re.sub(r",\s*([}\]])", r"\1", candidat),
              re.sub(r",\s*([}\]])", r"\1",
                     candidat.replace("\u00ab", '"').replace("\u00bb", '"')
                     .replace("\u201c", '"').replace("\u201d", '"'))]
    for essai in essais:
        try:
            return json.loads(essai)
        except Exception:  # noqa: BLE001 — essai suivant
            continue
    for essai in essais:
        for manques in (fermant, fermant * 2, fermant * 3, "])", "]})"):
            try:
                return json.loads(essai + manques)
            except Exception:  # noqa: BLE001 — essai suivant
                continue
    return None

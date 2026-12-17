"""TTS locale : edge-tts avec voix françaises homme/femme (installé par
universal.bat). Sur un petit PC sans connexion, la synthèse échoue proprement
et le lecteur retombe sur un minutage calculé."""
from __future__ import annotations

import asyncio

VOICES = {"F": "fr-FR-DeniseNeural", "H": "fr-FR-HenriNeural"}


async def synth(texte: str, speaker: str, path, timeout: float = 60.0) -> bool:
    voice = VOICES.get(speaker, VOICES["F"])
    try:
        async def run():
            import edge_tts
            com = edge_tts.Communicate(texte, voice)
            await com.save(str(path))
        await asyncio.wait_for(run(), timeout=timeout)
        return True
    except Exception:  # noqa: BLE001 — pas d'audio : le diaporama reste minuté
        return False

# STARTRECK — le comité multi-agents en direct

L'expérience : tu écris un ordre de mission, et tu **vois et entends** l'IA
travailler — flotte de clés API synchronisée par le maître, recherche
multi-moteurs en parallèle, experts qui écrivent chacun leur section,
comité de lecture, livrable final avec **graphiques réels** (compteurs de
recherche, mots par section), le tout animé sur un **tableau de bord
futuriste** avec narration **texte → voix**.

## Installation (Windows) — un seul fichier

Télécharge **[STARTRECK.bat](STARTRECK.bat)**, double-clique. C'est tout :

1. vérifie Python 3.10+, curl et tar (fournis avec Windows 10/11) ;
2. télécharge la dernière version depuis GitHub dans `%USERPROFILE%\STARTRECK` ;
3. crée un environnement Python isolé et installe les dépendances ;
4. ouvre le tableau de bord sur **http://127.0.0.1:7890**.

## Les clés API — la flotte

Sans clé, STARTRECK démarre en **MODE DÉMO** : tout le tableau de bord
fonctionne (agents, flux, TTS, graphiques) avec un contenu simulé.

Pour la production réelle, deux façons d'armer la flotte :

- fichier `cles.json` (copie `cles.exemple.json`) — format `label|rpm|clé` :

```json
{ "cles": ["flotte-a|60|sk-...", "flotte-b|120|sk-..."] }
```

- ou variable d'environnement (décommente la ligne dans le .bat) :

```
set STARTRECK_API_KEYS=flotte-a|60|sk-xxx,flotte-b|120|sk-yyy
```

Chaque clé garde **son RPM propre** (bucket glissant), son parallélisme,
son circuit breaker ; le maître distribue chaque appel à la clé la plus
libre — plus tu ajoutes de clés, plus la mission va vite, sans jamais
dépasser un seul RPM déclaré.

## Architecture

```
STARTRECK/
  STARTRECK.bat          installeur + lanceur (tout-en-un)
  requirements.txt       FastAPI, uvicorn, httpx
  cles.exemple.json      modèle de flotte de clés
  server/
    main.py              HUD + SSE temps réel + API missions
    maitre.py            orchestrateur : contrat → plan → recherche →
                         production parallèle → comité → assemblage
    fleet.py             flotte de clés (RPM par clé, round-robin, quarantaine)
    leecher.py           recherche multi-moteurs parallèle (6 moteurs libres)
    agents.py            prompts (contrat de livrable verrouillé)
  web/
    index.html           le tableau de bord
    hud.css / hud.js     néons, anneaux d'agents, flux SSE, Chart.js,
                         narration Web Speech (fr-FR)
```

## Le contrat de livrable

« Je veux un X » reçoit X — un texte stratégique → un manuel opérationnel
daté, un article de presse → un article, un code → du code, un roman → un
roman. Le livrable est détecté sur ta formulation, verrouillé dans chaque
prompt, et impossible à dévier : pas de roman déguisé dans une demande de
stratégie.

## API

| Route | Rôle |
|---|---|
| `POST /api/mission` | `{ "question": "…" }` — lance une mission |
| `GET /api/events` | flux SSE de tous les événements (agents, recherche, TTS, livrable) |
| `GET /api/flotte` | état live des clés (RPM, en vol, quarantaine) |
| `GET /api/mission/{id}` | état complet d'une mission + livrable |

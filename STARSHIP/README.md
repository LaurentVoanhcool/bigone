# STARSHIP — le film du comité (version cinématique de STARTRECK)

Tout STARTRECK (production réelle Agnes, flotte de clés, comité, archive),
plus **LE FILM** : quand le livrable est prêt, **▶ ANIMER LE LIVRABLE**
ouvre un vrai film généré avec l'IA, à la qualité des plus beaux CodePens
SVG (line-draw de rVoXJa, transitions de sdras, scène vivante de PgEOWg,
cosmos de Yasio, l'ambiance nocturne d'airnan) :

- **décors SVG cinématiques animés** générés par le serveur — cosmos
  (nébuleuses, étoiles qui scintillent, étoiles filantes, planète à
  anneaux), océan (lune, reflet, vagues en parallaxe, bulles), montagnes
  (parallaxe, brume, oiseaux), ville (skyline, fenêtres vivantes),
  abstrait (orbes floues, lignes qui se dessinent) — choisis d'après le
  sujet et la section, zéro dépendance (SMIL) ;
- **transitions automatiques** (pas au clic) : crossfade + zoom du stage,
  **Ken Burns** alterné sur les images Agnes, ornements **line-draw** qui
  se dessinent entre les scènes, titre en fade-blur, texte en fade-up ;
- **générique d'ouverture** (titre du livrable) et **générique de fin** ;
- **deux voix** (le maître, chaque expert) lisent chaque scène, avance
  automatique à la fin de la voix.

Le serveur tourne sur **http://127.0.0.1:7891** (STARTRECK reste sur 7890 :
les deux peuvent tourner en même temps). L'installeur installe tout dans
**le dossier du .bat** (`%~dp0STARSHIP`).

## Installation (Windows) — un seul fichier

Télécharge **[STARTRECK.bat](STARTRECK.bat)**, double-clique. C'est tout :

1. vérifie Python 3.10+, curl et tar (fournis avec Windows 10/11) ;
2. télécharge la dernière version depuis GitHub dans `%USERPROFILE%\STARTRECK` ;
3. crée un environnement Python isolé et installe les dépendances ;
4. ouvre le tableau de bord sur **http://127.0.0.1:7890**.

## Armer la flotte (4 façons)

1. **Directement dans le HUD** (recommandé) : colle tes clés dans le champ
   **« Clés API »** du tableau de bord (une par ligne, `sk-…` ou
   `label|rpm|sk-…`, un JSON collé en vrac marche aussi) puis clique
   **ARMER LA FLOTTE** — armement à chaud, sans relancer, et sauvegarde
   automatique dans `cles.json`.
2. **Automatique** : si BIGONE est installé avec ses clés (`data/bigone.db`),
   STARTRECK **les importe tout seul** au démarrage — rien à retaper.
3. Fichier `cles.json` (copie `cles.exemple.json`) — format `label|rpm|clé` :

```json
{ "cles": ["flotte-a|60|ta-cle-agnes", "flotte-b|120|ta-deuxieme-cle"] }
```

   Le fichier est cherché dans le dossier du code, le dossier courant, son
   parent, et `PROFILE\STARTRECK\cles.json` — pose-le où tu veux parmi ces
   endroits.

4. Variable d'environnement (décommente la ligne dans le .bat) :

```
set STARTRECK_API_KEYS=flotte-a|60|cle-1,flotte-b|120|cle-2
```

Chaque clé garde **son RPM propre** (bucket glissant), son parallélisme
(2 appels simultanés par clé par défaut), son circuit breaker avec
quarantaine ; un quota image séparé (`6 img/min/clé`). Le maître distribue
chaque appel à la clé la plus libre — plus tu ajoutes de clés, plus la
mission va vite, sans jamais dépasser un seul RPM déclaré.

## Le workflow d'une mission

1. **Contrat** — le livrable est détecté sur ta formulation et verrouillé
   (« je veux un texte stratégique avec agenda » → manuel opérationnel daté,
   jamais un roman) ;
2. **Plan** — le maître compose sections et experts (JSON, réparé si
   tronqué) ;
3. **Recherche** — 6 moteurs libres en parallèle (DuckDuckGo, Wikipédia
   FR/EN, GNews, OpenAlex, Archive), compteurs streamés au HUD en direct ;
4. **Production** — les experts écrivent leurs sections **en parallèle**,
   résumé glissant pour la continuité, reprise automatique des réponses
   tronquées ;
5. **Comité** — chaque section notée ; sous 6,5/10, **réécriture imposée** ;
6. **Illustration** — couverture + **une image par section** (jusqu'à 10)
   générées par Agnes en parallèle et **insérées dans l'article**
   (garde-fou anti-nudité gravé dans le code) ;
7. **Assemblage** — éditeur (chapo + conclusion), livrable affiché dans le
   HUD avec ses images et **deux graphiques réels** (documents par moteur,
   mots par section), **manifest d'animation** (diaporama 2 voix) et
   **archivage** de la mission.

Chaque action est parlée à l'utilisateur (**deux voix** : le maître d'une,
chaque expert de l'autre) et les répliques sont **ancrées dans le contexte
réel** — nombre de documents trouvés, titres des sources, scores du comité,
scènes générées — jamais de phrases pré-enregistrées. Le flux streamé en
SSE anime le HUD : anneaux d'agents, radar de recherche, jauges de flotte.

## Archive et animation

- **Archive des missions** : chaque mission (même échouée) est archivée dans
  `PROFILE\STARTRECK\missions.json` — listée dans le HUD, **consultable**,
  **modifiable** (✏️), **relançable** (🔄) et **supprimable** (🗑).
- **Animation** : quand le livrable est prêt, le bouton
  **▶ ANIMER LE LIVRABLE** ouvre le diaporama — le vrai contenu découpé en
  scènes (~35 mots), chaque scène portée par la voix du maître ou de
  l'expert qui l'a écrite, habillée par l'image Agnes de la section.

## Architecture

```
STARTRECK/
  STARTRECK.bat          installeur + lanceur (tout-en-un)
  requirements.txt       FastAPI, uvicorn, httpx
  cles.exemple.json      modèle de flotte de clés
  server/
    main.py              HUD + SSE + API missions + /media (images)
    maitre.py            orchestrateur (contrat → plan → recherche →
                         production → comité → images → assemblage)
    fleet.py             flotte Agnes (RPM par clé, round-robin, quarantaine,
                         reprise de troncature, /images/generations)
    leecher.py           recherche multi-moteurs parallèle
    agents.py            prompts (contrat de livrable verrouillé)
  web/
    index.html           le tableau de bord
    hud.css / hud.js     néons, anneaux d'agents, SSE, Chart.js, voix
```

## API

| Route | Rôle |
|---|---|
| `POST /api/mission` | `{ "question": "…" }` — lance une mission (refus 503 si flotte non armée) |
| `GET /api/events` | flux SSE (agents, recherche, notes, images, TTS, livrable) |
| `GET /api/flotte` | état live des clés (RPM, en vol, images, quarantaine) |
| `GET /api/mission/{id}` | état complet + livrable + images + manifest d'animation |
| `POST /api/cles` | `{ "texte": "sk-…\nsk-…" }` — arme la flotte à chaud + sauvegarde |
| `GET /api/historique` | archive des missions (liste) |
| `GET /api/historique/{id}` | mission archivée complète (article, manifest) |
| `PUT /api/historique/{id}` | `{ "question": "…" }` — modifie la question |
| `DELETE /api/historique/{id}` | supprime la mission de l'archive |
| `POST /api/historique/{id}/relancer` | relance la mission avec sa question stockée |

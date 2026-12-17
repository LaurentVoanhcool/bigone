# BIGONE — chat LLM multi-agents universel

App locale (FastAPI + SQLite) dérivée d'`universal/` (lsocioV2), placée à la
racine de ce dépôt. L'IA reformule la demande, recrute ses experts, cherche
des données sur des moteurs libres, produit un article, une animation et une
couverture SUPER TIME MAGAZINE.

## Lancer (Windows)

Double-cliquer `bigone.bat` : il installe tout (venv, dépendances, **ffmpeg**
pour l'export vidéo, serveur, navigateur). Serveur : http://127.0.0.1:8603.

## Flux

```
demande (autant de caractères que voulu)
→ REFORMULATEUR   la question est reformulée clairement avant toute action
→ IA MAÎTRE       agents, type de contenu, stratégie, public, workflow,
                  plan découpé selon le NOMBRE DE PAGES choisi
→ QCM INTERACTIF  8 questions générées par l'IA (tout remplir par défaut)
→ RECHERCHE       agents par angle (factuel, histoire, chiffres, contrepoids)
                  sur moteurs LIBRES sans inscription (DDG, Wikipédia, arXiv,
                  Crossref, SearX) ; BDD des moteurs : seuls ceux qui
                  marchent sont réutilisés
→ PRODUCTION      sections écrites en parallèle, nourries des sources
→ COMITÉ          relecture G-Eval + boucles de réécriture (les textes
                  faibles sont refaits en réfléchissant différemment,
                  jusqu'à N tours, avec tes instructions possibles)
→ ÉDITEUR         article complet + rapport (repli rule-based)
→ ANIMATION       diaporama ~10 min, dialogue Léa/Marc passionnant, scènes
                  SVG lisibles (panneau plein, texte jamais tronqué),
                  images IA liées au dialogue, voix fr-FR locales,
                  textes éditables, EXPORT MP4 ffmpeg SUR DEMANDE
→ SUPER TIME      couverture dans le style d'un artiste choisi par l'IA
```

## Interactions

- **Annonce de fin** : bannière « mission terminée » avec lecture de
  l'article / visionnage de l'animation / rapport.
- **HUD ludique** : phases avec emojis, progression, bouton « refaire » par
  section avec instructions personnalisées.
- **Édition** : l'article (markdown simple, retour à l'original possible) et
  chaque texte de l'animation (SVG + voix régénérés).
- **Export MP4** : uniquement à la demande (bouton 🎥), ffmpeg installé par
  `bigone.bat`.

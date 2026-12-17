# UNIVERSAL — chat LLM multi-agents universel

App locale (FastAPI + SQLite) inspirée de SOCIOV1, mais **universelle** : plus
uniquement de la sociologie. L'IA maître lit la question (n'importe quel
domaine) et définit elle-même : son propre profil, les agents experts réels à
recruter, le type de contenu, la stratégie, le public et le workflow
multi-agents. Rien n'est figé.

## Lancer (Windows)

Double-cliquer `universal.bat` : il installe tout (venv, dépendances, serveur,
navigateur). Serveur : http://127.0.0.1:8602 — page Clés API pour le pool
multi-clés (RPM individuel par clé, pause automatique si dépassement).

## Flux

```
question (+ très grande fenêtre de contexte libre)
→ IA MAÎTRE      définit maître, agents, type de contenu, stratégie, public,
                 workflow (standard, débat, investigation, vulgarisation,
                 essai, comité, prospective, audit)
→ QCM INTERACTIF 8 questions générées par l'IA pour CETTE question (types
                 d'agents en cases à cocher, contenu, stratégie, public, ton,
                 longueur…) — bouton « tout remplir par défaut », puis
                 production en bulk
→ AGENTS         chaque expert écrit sa section, en parallèle sur le pool
                 de clés (bulk, jamais de freinage)
→ WORKFLOW       effets réels selon le choix : débat contradictoire entre
                 agents, fact-check FActScore des affirmations, double
                 relecture croisée
→ COMITÉ         grille de lecture, réécriture si note < 8
→ ÉDITEUR        assemblage : article complet + rapport garanti non vide
                 (repli rule-based si l'IA échoue)
```

## Sorties (par étapes)

1. **Article complet** (livré) — style profond Steiner/Céline sans vulgarité,
   ligne éditoriale : humanité, pacifisme, anti-impérialisme, pro-BRICS,
   LFI/Mélenchon, Assange.
2. **Animation SVG ~10 min** (livrée) — diaporama de scènes SVG animées
   (`/mission/<id>/animation`) : dialogue homme/femme en français (Léa & Marc,
   style carnet de recherche : question → réponse → approfondissement),
   scénario écrit par l'IA depuis l'article, voix françaises locales
   (edge-tts fr-FR Denise/Henri, installées par `universal.bat`) ; sans
   connexion, le diaporama retombe sur un minutage calculé.
3. **Images SUPER TIME MAGAZINE** (livrées) — le DIRECTEUR ARTISTIQUE IA se
   demande « comment TIME aurait traité la question, quel artiste sait la
   traiter », choisit un vrai artiste et fait générer la couverture (image IA
   via Agnes, puis masthead et lignes de une composés en SVG par-dessus,
   texte toujours net) ; sans image générée, couverture livrée en SVG pur.
4. **QCM interactif dynamique** généré par l'IA (8 questions, tout remplir par
   défaut, cases à cocher agents / contenu / stratégie / public) — livré.

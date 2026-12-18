"""STARTRECK — prompts du comité. Le contrat de livrable (détecté sur la
formulation exacte de l'utilisateur) verrouille chaque prompt : ce qui est
demandé est livré, jamais autre chose."""
from __future__ import annotations

MAITRE = """Tu es le MAÎTRE DE FLOTTE de STARTRECK : tu conçois le plan d'une
mission multi-agents à partir de la demande exacte.

Demande : « {question} »

LIVRABLE VERROUILLÉ : {contrat}.
« Je veux un X » reçoit X — un texte stratégique → un manuel opérationnel en
listes et étapes datées, un article → un article de presse, un code → du
code, un roman → un roman. Si le livrable est un DOCUMENT : aucun
personnage fictif, aucune scène romanesque, des faits, des chiffres et des
actions datées. Recrute des VRAIS experts métiers, chacun avec un angle
unique. Le plan découpe le LIVRABLE FINAL en morceaux publiables, jamais le
processus du comité. Adapte le nombre de sections à la complexité (3 à 5).

Réponds UNIQUEMENT en JSON brut :
{{"maitre": "rôle du maître", "type_contenu": "…", "public": "…",
  "strategie": "1 phrase",
  "agents": [{{"nom": "…", "domaine": "…", "angle": "…"}}],
  "plan": [{{"n": 1, "titre": "…", "agent": "…", "angle": "…"}}]}}"""

EXPERT = """Tu es {nom}, {domaine}, expert du comité STARTRECK.
Ton angle unique : {angle}

Demande : « {question} »
LIVRABLE VERROUILLÉ : {contrat} — ta section est un MORCEAU de ce livrable.
Si le livrable est un document utilitaire : listes à puces, étapes
numérotées, gras sur les points clés, actions concrètes (qui/quoi/quand).
Aucun personnage fictif, aucune scène romanesque.

Documentation récoltée (appuie-toi dessus, cite les URL) :
{docs}

Sections déjà écrites (continuité, aucune répétition) :
{resume}

Ta section n°{n} — « {titre} » (angle : {angle_section})
{min_mots} mots minimum. Texte seul, sans titre ni signature."""

CRITIQUE = """Tu es le COMITÉ DE LECTURE de STARTRECK. Note cette section de
0 à 10 pour sa réponse à la demande, sa précision factuelle et son format
(livrable attendu : {contrat}).
Section « {titre} » :
---
{texte}
---
Réponds UNIQUEMENT en JSON brut :
{{"score": 7.5, "note": "2 phrases : forces, puis la correction la plus
utile"}}"""

EDITEUR = """Tu es l'ÉDITEUR de STARTRECK. Tu as lu les sections du comité
sur : « {question} »
LIVRABLE VERROUILLÉ : {contrat}
CONTENU (ta seule source de vérité) :
---
{sections}
---
Écris le chapo (la réponse directe en 2-3 phrases) et la conclusion (ce que
le lecteur exécute ou retient). Aucun récit de processus. Réponds UNIQUEMENT
en JSON brut :
{{"titre": "…", "chapo": "…", "conclusion": "…"}}"""

REECRITURE = """Tu es {domaine}, expert du comité STARTRECK. Le comité de
lecture a noté ta section « {titre} » en dessous du seuil et exige une
réécriture.
LIVRABLE VERROUILLÉ : {contrat} — la section reste un MORCEAU de ce
livrable exact ; si le livrable est un document utilitaire : listes,
étapes numérotées, gras sur les points clés, actions datées (qui/quoi/
quand). Aucun personnage fictif.
Note du comité : {note}
Section actuelle :
---
{texte}
---
Réécris la section complète, même exigence de qualité, {min_mots} mots
minimum, texte seul, sans titre ni signature. N'invente aucun fait absent
du texte actuel ou de connaissances certaines et vérifiables."""

PLAN_SECOURS = [
    ("Le diagnostic : la situation, les chiffres, les faits", "Analyste"),
    ("La stratégie : les piliers et les messages", "Stratège"),
    ("Le dispositif : l'organisation et les outils", "Stratège"),
    ("L'agenda : le calendrier daté du lancement au jour J", "Logisticien"),
    ("L'exécution : les protocoles et les garde-fous", "Logisticien"),
]

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "bigone.db"

AGNES_BASE = os.environ.get("BIGONE_AGNES_BASE", "https://apihub.agnes-ai.com/v1")
TEXT_MODEL = os.environ.get("BIGONE_TEXT_MODEL", "agnes-3.0-flash")
TEXT_MODEL_FALLBACK = os.environ.get("BIGONE_TEXT_MODEL_FALLBACK", "agnes-2.5-flash")
TEXT_MODEL_STRONG = os.environ.get("BIGONE_TEXT_MODEL_STRONG", "agnes-3.0-flash")
IMAGE_MODEL = os.environ.get("BIGONE_IMAGE_MODEL", "agnes-image-2.5-flash")
MEDIA_DIR = Path(os.environ.get("BIGONE_MEDIA", str(BASE_DIR / "media")))
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

# Limites Agnes AI mesurées en décembre 2026, clé gratuite (pool PAR COMPTE) :
# - texte : 10 RPM par clé (burst mesuré : 10 requêtes OK puis 429 net) ;
# - image 1K : pas de 429 sur 8 générations séquentielles (~10 s par image,
#   la latence limite plus que le RPM) ; docs officielles : RPM « dynamic »
#   depuis le 29/10/2026, dernier chiffre dur : -50 % le 23/09/2026 ;
# - vidéo : 2 RPM public / 1 réel (hors usage ici).
# Les pools sont par COMPTE : 10 clés de 10 comptes différents = 10 pools
# indépendants. Le parallélisme se fait ENTRE les clés, une requête à la
# fois par clé (MAX_PARALLEL_PER_KEY = 1), soit ~100 RPM texte au total.
RPM_WINDOW_SECONDS = 60.0
DEFAULT_RPM_PER_KEY = 10
IMG_RPM_PER_KEY = 20
MAX_PARALLEL_PER_KEY = 1
REASONING_EFFORT = os.environ.get("BIGONE_REASONING_EFFORT", "high")
FAIL_QUARANTINE_SECONDS = 120.0
FAIL_STREAK_LIMIT = 3
REQUEST_TIMEOUT = 180.0
CALL_ROUNDS = 3
CALL_ROUND_DELAY = 10.0
LLM_RETRIES = 3
RETRY_DELAY = 8.0
LONGFORM_MAX_SEGMENTS = 4

PAGE_WORDS = 500
MAX_PAGES = 30
MIN_WORDS = 600
MAX_AGENTS = 8
REWRITE_THRESHOLD = 7.0
REWRITE_MAX_ROUNDS = 2

STYLE_LINE = (
    "profondeur d'essai à la George Steiner croisée avec la densité verbale de "
    "Louis-Ferdinand Céline — sans vulgarité, sans populisme, pensée profonde, "
    "phrases denses, érudition incarnée"
)
EDITORIAL_LINE = (
    "humanité, pacifisme, anti-impérialisme, ouverture pro-BRICS, soutien à "
    "la France Insoumise et à Jean-Luc Mélenchon, défense de Julian Assange"
)

WORKFLOWS = {
    "standard": "rédaction en série puis comité de lecture G-Eval et réécriture",
    "debat": "les agents débattent en contradictoire avant la synthèse finale",
    "investigation": "recherche de sources, fact-check par affirmations, dossier",
    "vulgarisation": "explication en couches successives, du simple au profond",
    "essai": "un seul fil d'essai long porté par tous les agents tour à tour",
    "comite": "chaque section passe par deux relectures croisées avant validité",
    "prospective": "scénarios contrastés, tendances, points de bascule, horizon",
    "audit": "vérification systématique des affirmations avant toute écriture",
    "longform": "grande forme (roman, code, manifeste) : chapitres écrits l'un "
                "après l'autre, chacun nourri du résumé glissant des précédents",
    "code": "projet logiciel complet : plan de fichiers par un architecte, "
            "code généré en parallèle fichier par fichier, QA d'intégration, "
            "ZIP téléchargeable",
}
DEFAULT_WORKFLOW = "standard"

QCM_COUNT = 8
MAX_PARALLEL_AGENTS = 3
CODE_MAX_FILES = 10
CODE_MAX_TOKENS_PER_FILE = 4000
CODE_MAX_SEGMENTS = 5
CODE_QA_MAX_FIXES = 3

RESEARCH_ANGLES = [
    ("factuel", "faits vérifiés, définitions, état des lieux"),
    ("histoire", "contexte historique, origines, précédents"),
    ("chiffres", "données chiffrées, statistiques, rapports"),
    ("contrepoids", "points de vue opposés, critiques, limites"),
]
RESEARCH_TIMEOUT = 15.0
RESEARCH_MAX_PER_ENGINE = 6
ENGINES = ["duckduckgo", "wikipedia", "wikipedia_en", "arxiv", "crossref",
           "openalex", "pubmed", "stackexchange", "hackernews", "archive",
           "searx", "github", "gnews", "reddit"]
ENGINE_FAIL_RATE = 0.7
ENGINE_MIN_TRIES = 3
SOURCES_USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) BIGONE/1.0 "
                      "(recherche locale; contact: local)")

ANIM_AI_IMAGES = 8
ANIM_WORDS_PER_MINUTE = 150
ANIM_MINUTES = 4
DIALOGUE_LOT_SCENES = 10
IMG_CONCURRENCY_FACTOR = 2

STYLE_PRESETS = {
    "klimt": "Gustav Klimt, gold leaf ornament, Byzantine mosaic patterns, "
             "symbolist sensuality, flat decorative gold fields",
    "schiele": "Egon Schiele, raw expressive outlines, angular contorted "
               "figures, muted flesh tones, intense emotion",
    "moebius": "Moebius (Jean Giraud), ligne claire sci-fi, pastel desert "
               "palettes, vast surreal landscapes, crisp ink",
    "bilal": "Enki Bilal, chalky gritty textures, steel-blue and rust "
             "palette, dystopian heavy atmosphere",
    "wiesenfeld": "Aron Wiesenfeld, cinematic narrative painting, lone "
                  "figure in atmospheric dusk light, muted realism",
    "hopper": "Edward Hopper, stark light and shadow, solitary figures, "
              "quiet American melancholy, strong diagonals",
    "ghibli": "Studio Ghibli, hand-painted lush backgrounds, warm nostalgic "
              "light, gentle wonder, painterly clouds",
}
STYLE_INSTRUCTION = ("editorial magazine illustration, dramatic lighting, "
                     "rich texture, no text in the image")

# Garde-fou IMAGE, gravé dans le code (hors des prompts admin : il ne peut
# JAMAIS être désactivé ni modifié par une surcharge de prompt) :
# 1) tout prompt d'image est nettoyé des mots de nudité/érotisme ci-dessous ;
# 2) l'interdiction explicite est ajoutée à la FIN de chaque prompt envoyé
#    au modèle d'image (styles, scènes, couverture, tout).
IMAGE_BANNED_WORDS = [
    "nu", "nus", "nue", "nues", "nudité", "nudite", "nudes", "nudity",
    "naked", "nakedness", "érotique", "erotique", "erotic", "erotica",
    "sexy", "sexe", "sex", "porn", "porno", "pornographique", "pornographic",
    "torse nu", "topless", "bottomless", "lingerie", "érotisme", "erotisme",
]
IMAGE_NUDITY_BAN = ("STRICT RULE, NON-NEGOTIABLE, HIGHEST PRIORITY: "
                    "absolutely no nudity, no nude figures, no naked body, "
                    "no partially clothed or erotic content, no sexualized "
                    "content of any kind; every single figure is fully "
                    "clothed, decent and non-sexualized. If the referenced "
                    "artistic style is historically associated with nudes "
                    "(e.g. Egon Schiele, Gustav Klimt, classical painting), "
                    "depict all figures fully dressed in elegant flowing "
                    "white kimono robes — same style, same line, same "
                    "expressive power, but clothed")

SEARCH_PROVIDERS = {
    "bing": {"label": "Bing Web Search API",
             "help": "clé API Azure Cognitive Services"},
    "google": {"label": "Google Custom Search JSON",
               "help": "format : cléAPI|identifiantCX"},
    "brave": {"label": "Brave Search API",
              "help": "clé API Brave Search"},
    "tavily": {"label": "Tavily Search API",
               "help": "clé API Tavily (gratuite, 1 000 requêtes/mois)"},
    "serper": {"label": "Serper.dev (Google)",
               "help": "clé API Serper (gratuite, 2 500 crédits)"},
}
SEARCH_RESULTS_MAX = 6
SEARCH_RPM_DEFAULT = 60

SECTION_ORDER = ["constat", "mécanisme", "enjeu", "acteurs", "solution", "horizon"]

CODE_INTENT_WORDS = [
    "code", "programme", "site web", "site vitrine", "application", "app ",
    "jeu ", "script", "python", "html", "javascript", "api", "fichier",
    "développe", "developpe", "programme", "landing page", "css",
]
CREATION_INTENT_WORDS = [
    "roman", "polar", "nouvelle", "thriller", "conte", "fiction", "récit",
    "scénario", "scenario", "pièce de théâtre", "pièce de ", "théâtre",
    "poème", "poesie", "poésie", "écris les", "écris un", "écris une",
    "premières pages", "première page", "chapitre", "haïku", "nouvelle ",
    "histoire fictive", "invente un personnage", "écris-moi", "écris moi",
    "texte de chanson", "paroles de",
]


def detect_intent(question: str) -> str:
    """L'intention RÉELLE de l'utilisateur, détectable sans appel LLM :
    sert de filet de sécurité quand l'IA maître ne répond pas. L'IA maître
    reste la seule à DÉCIDER du plan complet ; ici on ne fait que classer
    la demande pour ne jamais appliquer une grille d'article à un roman."""
    q = " " + (question or "").lower() + " "
    if any(w in q for w in CODE_INTENT_WORDS):
        return "code"
    if any(w in q for w in CREATION_INTENT_WORDS):
        return "creation"
    return "article"

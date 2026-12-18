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

def detect_intent(question: str) -> str:
    """L'intention RÉELLE de l'utilisateur, détectable sans appel LLM.
    Sert de CONTRAT (pas de simple filet) : le maître peut tout inventer
    SAUF le type de livrable — « je veux un X » produit X, toujours."""
    return deliverable_contract(question)["kind"]


# Le livrable demandé, détecté SUR LA FORMULATION LITTÉRALE. Chaque motif
# capture ce que l'utilisateur veut RECEVOIR : la demande exacte doit être
# livrée exactement — une chanson → une chanson, un code → un code, un
# manuel → un manuel, un roman → un roman, une étude → une étude.
DELIVERABLE_PATTERNS = [
    ("oeuvre", "roman", ["roman", "polar", "thriller", "nouvelle", "conte",
                         "fiction", "récit", "scénario", "scénario de film"]),
    ("oeuvre", "poème", ["poème", "poesie", "poésie", "haïku", "haiku"]),
    ("oeuvre", "chanson", ["chanson", "paroles de", "texte de chanson"]),
    ("oeuvre", "pièce de théâtre", ["pièce de théâtre", "pièce de ",
                                    "scénario de pièce"]),
    ("oeuvre", "discours", ["écris un discours", "ecris un discours",
                            "rédige un discours", "redige un discours"]),
    ("code", "code source", ["code source", "code ", "programme", "script",
                             "application", "app ", "site web", "site vitrine",
                             "landing page", "jeu ", "api "]),
    ("document", "manuel stratégique", ["manuel stratégique", "manuel de "
                                        "campagne", "playbook"]),
    ("document", "texte stratégique", ["texte stratégique", "texte de "
                                       "stratégie", "document stratégique",
                                       "stratégie complète", "plan stratégique",
                                       "stratégie d"]),
    ("document", "agenda opérationnel", ["agenda", "calendrier de campagne",
                                         "planning", "rétroplanning"]),
    ("document", "étude de marché", ["étude de marché", "etude de marche",
                                     "business plan", "étude ", "etude "]),
    ("document", "article de presse", ["article de presse", "article de "
                                       "journal", "brève", "papier de presse"]),
    ("document", "manuel", ["manuel", "guide ", "mode d'emploi", "protocole",
                            "documentation", "documentation technique"]),
    ("document", "dossier", ["dossier", "rapport ", "note de synthèse",
                             "fiche de lecture"]),
    ("document", "article de fond", ["article", "essai", "analyse", "enquête",
                                     "enquete", "recherche documentaire"]),
]

# Un livrable DOCUMENT exclut tout ce qui relève de la fabulation : pas de
# personnages inventés, pas de scènes, pas de roman déguisé. Ces demandes
# utilisateur (« je veux un document/manuel/agenda ») verrouillent le genre.
DOCUMENT_LOCK_WORDS = ["je veux un texte", "je veux un document", "je veux un "
                       "manuel", "je veux une étude", "je veux une etude",
                       "pas un roman", "pas de roman", "pas une histoire",
                       "je demande une réécriture"]

# Les marqueurs de fiction dans un type de contenu : leur présence côté
# maître ou côté expert signale une œuvre — interdite quand le contrat
# demande un document.
FICTION_WORDS = ("roman", "polar", "nouvelle", "thriller", "conte", "fiction",
                 "récit", "scénario", "poème", "poesie", "poésie", "théâtre",
                 "chanson", "haïku")

# Moteurs spécialisés : inutiles hors de leur domaine (pubmed sur une
# campagne politique = du bruit pur), on ne les interroge que si la question
# touche leur territoire.
ENGINES_SPECIALISES = {
    "pubmed": ["santé", "médica", "medica", "clinique", "maladie", "vaccin",
               "hôpital", "hopital", "cancer", "médicament", "medicament",
               "virus", "épidémie", "epidemie", "nutrition", "psychiatrie",
               "thérapie", "therapie", "sport"],
    "stackexchange": ["code", "python", "javascript", "programmation",
                      "bug", "sql", "serveur", "linux", "regex", "docker",
                      "algorithme", "développe", "developpe", "api", "css"],
    "hackernews": ["startup", "tech", "silicon", "open source", "logiciel",
                   "ia ", "intelligence artificielle", "llm", "crypto",
                   "bitcoin", "programmation", "code"],
    "reddit": ["avis", "communauté", "communaute", "forum", "débat", "debat",
               "opinion", "témoin", "temoin"],
}


def deliverable_contract(question: str) -> dict:
    """Extrait le livrable demandé SUR LA FORMULATION : kind (oeuvre/code/
    document), type (la chose exacte demandée) et formulation (les mots de
    l'utilisateur qui l'exigent). Rien n'est inventé : sans motif clair, la
    demande reste un document de fond — jamais une œuvre par défaut."""
    q = " " + (question or "").lower() + " "
    for kind, type_, mots in DELIVERABLE_PATTERNS:
        for mot in mots:
            if mot in q:
                return {"kind": kind, "type": type_, "formulation": mot.strip()}
    for mot in DOCUMENT_LOCK_WORDS:
        if mot in q:
            return {"kind": "document", "type": "document demandé",
                    "formulation": mot}
    return {"kind": "document", "type": "article de fond",
            "formulation": ""}


def moteurs_pour(question: str) -> list[str]:
    """Les moteurs utiles pour CETTE question : les moteurs généralistes
    partent toujours, les spécialisés ne partent que si le domaine colle.
    Divise par 2-3 le nombre d'appels sans perdre de matière."""
    q = " " + (question or "").lower() + " "
    out = []
    for name in ENGINES:
        domaines = ENGINES_SPECIALISES.get(name)
        if domaines and not any(d in q for d in domaines):
            continue
        out.append(name)
    return out

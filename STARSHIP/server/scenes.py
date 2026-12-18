"""STARSHIP — décors SVG cinématiques (inspirés des meilleurs CodePens :
line-draw de rVoXJa, transitions de sdras, scène vivante multi-couches de
PgEOWg, cosmos de Yasio, et l'ambiance nocturne d'airnan). Chaque scène du
film reçoit un décor animé complet (SMIL, zéro dépendance) : ciel dégradé,
étoiles qui scintillent, planète à anneaux, vagues en parallaxe, montagnes
dans la brume, skyline aux fenêtres vivantes, orbes et lignes qui se
dessinent. Tout est généré côté serveur, deterministe par graine."""
from __future__ import annotations

import random

W, H = 1600, 900

PALETTES: dict[str, dict[str, str]] = {
    "nuit":    {"ciel1": "#060a1c", "ciel2": "#131b3f", "acc": "#8f9bff",
                "lum": "#e8ecff", "or": "#cfd6ff", "brume": "#3a4a8a"},
    "cosmos":  {"ciel1": "#0b0722", "ciel2": "#2a1450", "acc": "#b18cff",
                "lum": "#f2eaff", "or": "#ffd98f", "brume": "#5b3a9e"},
    "aube":    {"ciel1": "#12233f", "ciel2": "#b4583a", "acc": "#f0a35e",
                "lum": "#ffe9c9", "or": "#ffd27a", "brume": "#7a4a6a"},
    "abysse":  {"ciel1": "#03121c", "ciel2": "#07384a", "acc": "#4fd1c7",
                "lum": "#d9fbf4", "or": "#8fe6d8", "brume": "#0e5c6e"},
    "braise":  {"ciel1": "#1c0a0a", "ciel2": "#4a1a12", "acc": "#ff8f5e",
                "lum": "#ffe3cf", "or": "#ffb36b", "brume": "#8a3524"},
}


def motif_de(texte: str, graine: int) -> tuple[str, str]:
    """Choisit (type de décor, palette) d'après le contenu, stable par
    graine : le film respire avec le sujet."""
    t = (texte or "").lower()
    if any(m in t for m in ("espace", "cosmos", "étoile", "etoile", "ia ",
                            "intelligence", "donnée", "data", "algorithme",
                            "réseau", "reseau", "futur", "planète")):
        type_ = "cosmos"
    elif any(m in t for m in ("mer", "océan", "ocean", "eau", "vote",
                              "peuple", "flot", "mouvement", "profond")):
        type_ = "ocean"
    elif any(m in t for m in ("montagne", "sommet", "stratégie", "strategie",
                              "agenda", "escalade", "objectif", "campagne")):
        type_ = "montagne"
    elif any(m in t for m in ("ville", "urbain", "quartier", "rue", "société",
                              "societe", "multitude", "foule", "cité")):
        type_ = "ville"
    else:
        type_ = "abstrait"
    palette = list(PALETTES)[graine % len(PALETTES)]
    return type_, palette


def _etoiles(rnd: random.Random, n: int = 90) -> str:
    out = []
    for i in range(n):
        x, y = rnd.uniform(0, W), rnd.uniform(0, H * 0.65)
        r = rnd.uniform(0.6, 2.4)
        dur = rnd.uniform(2.0, 6.0)
        debut = rnd.uniform(0, 5)
        out.append(
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r:.1f}" fill="var(--lum)"'
            f' opacity="{rnd.uniform(.3, .9):.2f}">'
            f'<animate attributeName="opacity" '
            f'values="{rnd.uniform(.1,.3):.2f};1;{rnd.uniform(.1,.3):.2f}" '
            f'dur="{dur:.1f}s" begin="{debut:.1f}s" '
            f'repeatCount="indefinite"/></circle>')
    return "".join(out)


def _etoile_filante(rnd: random.Random) -> str:
    x, y = rnd.uniform(W * 0.2, W * 0.9), rnd.uniform(40, H * 0.3)
    dur = rnd.uniform(6, 11)
    return (f'<g opacity="0"><line x1="{x:.0f}" y1="{y:.0f}" '
            f'x2="{x + 180:.0f}" y2="{y + 70:.0f}" stroke="var(--lum)" '
            f'stroke-width="2" stroke-linecap="round"/>'
            f'<animate attributeName="opacity" values="0;0;1;0;0" '
            f'keyTimes="0;.55;.62;.72;1" dur="{dur:.1f}s" '
            f'repeatCount="indefinite"/></g>')


def _brume(rnd: random.Random, palette: dict, y: float, op: float) -> str:
    return (f'<ellipse cx="{rnd.uniform(0, W):.0f}" cy="{y:.0f}" '
            f'rx="{rnd.uniform(500, 900):.0f}" ry="{rnd.uniform(60, 130):.0f}"'
            f' fill="var(--brume)" opacity="{op}">'
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="-120 0; 120 0; -120 0" dur="{rnd.uniform(28, 50):.0f}s"'
            f' repeatCount="indefinite"/></ellipse>')


def decor_cosmos(rnd: random.Random, p: dict) -> str:
    px, py, pr = rnd.uniform(W * .6, W * .85), rnd.uniform(H * .2, H * .4), rnd.uniform(90, 150)
    return f"""
    <defs>
      <radialGradient id="neb" cx="50%" cy="40%">
        <stop offset="0%" stop-color="var(--acc)" stop-opacity=".5"/>
        <stop offset="100%" stop-color="var(--acc)" stop-opacity="0"/>
      </radialGradient>
      <radialGradient id="pl" cx="35%" cy="35%">
        <stop offset="0%" stop-color="var(--or)"/>
        <stop offset="70%" stop-color="var(--acc)"/>
        <stop offset="100%" stop-color="var(--ciel1)"/>
      </radialGradient>
    </defs>
    <ellipse cx="{W * .3:.0f}" cy="{H * .3:.0f}" rx="560" ry="300"
             fill="url(#neb)"><animateTransform attributeName="transform"
      type="scale" values="1;1.15;1" dur="24s" additive="sum"
      repeatCount="indefinite"/></ellipse>
    <ellipse cx="{W * .75:.0f}" cy="{H * .55:.0f}" rx="480" ry="260"
             fill="url(#neb)" opacity=".6"/>
    {_etoiles(rnd)}
    {_etoile_filante(rnd)}{_etoile_filante(rnd)}
    <g><animateTransform attributeName="transform" type="translate"
        values="0 0; 0 -14; 0 0" dur="18s" repeatCount="indefinite"/>
      <circle cx="{px:.0f}" cy="{py:.0f}" r="{pr:.0f}" fill="url(#pl)"/>
      <ellipse cx="{px:.0f}" cy="{py:.0f}" rx="{pr * 1.9:.0f}"
               ry="{pr * .42:.0f}" fill="none" stroke="var(--lum)"
               stroke-opacity=".55" stroke-width="5"
               transform="rotate(-18 {px:.0f} {py:.0f})"/>
      <ellipse cx="{px:.0f}" cy="{py:.0f}" rx="{pr * 2.25:.0f}"
               ry="{pr * .55:.0f}" fill="none" stroke="var(--acc)"
               stroke-opacity=".3" stroke-width="2"
               transform="rotate(-18 {px:.0f} {py:.0f})"/>
    </g>
    <polygon points="0,{H} 0,{H * .78:.0f} {W * .18:.0f},{H * .62:.0f}
      {W * .34:.0f},{H * .8:.0f} {W * .52:.0f},{H * .66:.0f}
      {W * .7:.0f},{H * .84:.0f} {W * .86:.0f},{H * .7:.0f} {W},{H * .82:.0f}
      {W},{H}" fill="var(--ciel1)" opacity=".92"/>
    {_brume(rnd, p, H * .88, .25)}
    """


def decor_ocean(rnd: random.Random, p: dict) -> str:
    mx = rnd.uniform(W * .25, W * .75)
    vagues = []
    for i, (y, op, dur) in enumerate(
            [(H * .68, .35, 16), (H * .76, .5, 13), (H * .84, .7, 10),
             (H * .92, .9, 8)]):
        dephasage = -i * 260
        vagues.append(f"""
    <g opacity="{op}"><path d="M-1600,{y:.0f}
      Q -1400,{y - 46:.0f} -1200,{y:.0f} T -800,{y:.0f} T -400,{y:.0f}
      T 0,{y:.0f} T 400,{y:.0f} T 800,{y:.0f} T 1200,{y:.0f} T 1600,{y:.0f}
      T 2000,{y:.0f} T 2400,{y:.0f} T 2800,{y:.0f} T 3200,{y:.0f}
      L 3200,{H} L -1600,{H} Z" fill="var(--ciel2)"/>
      <animateTransform attributeName="transform" type="translate"
        values="0 0; {dephasage % 800} 6; 0 0" dur="{dur}s"
        repeatCount="indefinite"/></g>""")
    bulles = "".join(
        f'<circle cx="{rnd.uniform(0, W):.0f}" cy="{H:.0f}" '
        f'r="{rnd.uniform(2, 6):.1f}" fill="var(--lum)" opacity="0">'
        f'<animate attributeName="cy" from="{H + 20:.0f}" '
        f'to="{rnd.uniform(H * .5, H * .8):.0f}" dur="{rnd.uniform(7, 14):.0f}s"'
        f' repeatCount="indefinite"/>'
        f'<animate attributeName="opacity" values="0;.6;0" dur="8s" '
        f'begin="{rnd.uniform(0, 6):.0f}s" repeatCount="indefinite"/>'
        f'</circle>' for _ in range(14))
    return f"""
    <defs>
      <radialGradient id="lune" cx="50%" cy="50%">
        <stop offset="0%" stop-color="var(--lum)"/>
        <stop offset="70%" stop-color="var(--or)"/>
        <stop offset="100%" stop-color="var(--or)" stop-opacity="0"/>
      </radialGradient>
    </defs>
    {_etoiles(rnd, 45)}
    <circle cx="{mx:.0f}" cy="{H * .22:.0f}" r="150" fill="url(#lune)"
            opacity=".9"><animate attributeName="opacity"
      values=".75;1;.75" dur="9s" repeatCount="indefinite"/></circle>
    <g opacity=".35" transform="translate({mx - 60:.0f} 0)">
      <rect x="0" y="{H * .3:.0f}" width="120" height="{H * .6:.0f}"
            fill="url(#lune)"><animate attributeName="opacity"
        values=".2;.45;.2" dur="7s" repeatCount="indefinite"/></rect>
    </g>
    {''.join(vagues)}
    {bulles}
    """


def decor_montagne(rnd: random.Random, p: dict) -> str:
    couche = []
    for i, (base, op, coul) in enumerate(
            [(H * .55, .35, "var(--acc)"), (H * .68, .55, "var(--brume)"),
             (H * .8, .8, "var(--ciel2)"), (H * .92, 1, "var(--ciel1)")]):
        points = f"0,{H} 0,{base:.0f}"
        x = 0
        while x < W:
            pic = x + rnd.uniform(120, 260)
            sommet = base - rnd.uniform(60, 190)
            points += f" {pic:.0f},{sommet:.0f} {pic + rnd.uniform(80, 160):.0f},{base:.0f}"
            x = pic + rnd.uniform(80, 160)
        points += f" {W},{H}"
        couche.append(f'<polygon points="{points}" fill="{coul}" '
                      f'opacity="{op}"/>')
    return f"""
    <defs>
      <radialGradient id="soleil" cx="50%" cy="50%">
        <stop offset="0%" stop-color="var(--or)"/>
        <stop offset="60%" stop-color="var(--or)" stop-opacity=".55"/>
        <stop offset="100%" stop-color="var(--or)" stop-opacity="0"/>
      </radialGradient>
    </defs>
    {_etoiles(rnd, 30)}
    <circle cx="{W * .7:.0f}" cy="{H * .3:.0f}" r="190"
            fill="url(#soleil)"><animate attributeName="r"
      values="170;205;170" dur="11s" repeatCount="indefinite"/></circle>
    <circle cx="{W * .7:.0f}" cy="{H * .3:.0f}" r="60" fill="var(--lum)"
            opacity=".9"/>
    {''.join(couche)}
    {_brume(rnd, p, H * .72, .3)}{_brume(rnd, p, H * .85, .4)}
    <g stroke="var(--lum)" stroke-width="3" fill="none" opacity=".8">
      <path d="M {W * .3:.0f},{H * .25:.0f} q 20,-18 40,0 q 20,-18 40,0">
        <animate attributeName="opacity" values="0;0;.8;0;0"
          keyTimes="0;.4;.5;.65;1" dur="17s" repeatCount="indefinite"/>
        <animateTransform attributeName="transform" type="translate"
          values="0 0; 220 -30" dur="17s" repeatCount="indefinite"/>
      </path>
    </g>
    """


def decor_ville(rnd: random.Random, p: dict) -> str:
    batiments = fenetres = ""
    x = 0
    bi = 0
    while x < W:
        larg = rnd.uniform(70, 170)
        haut = rnd.uniform(H * .18, H * .5)
        batiments += (f'<rect x="{x:.0f}" y="{H - haut:.0f}" '
                      f'width="{larg:.0f}" height="{haut:.0f}" '
                      f'fill="var(--ciel1)" opacity=".96"/>')
        for _ in range(int(larg * haut / 4200)):
            fx = x + rnd.uniform(8, larg - 16)
            fy = H - haut + rnd.uniform(10, haut - 18)
            fenetres += (
                f'<rect x="{fx:.0f}" y="{fy:.0f}" width="7" height="10" '
                f'fill="var(--or)" opacity="{rnd.uniform(.2, .9):.2f}">'
                f'<animate attributeName="opacity" '
                f'values="{rnd.uniform(.1,.3):.2f};.95;'
                f'{rnd.uniform(.1,.4):.2f}" dur="{rnd.uniform(3, 9):.1f}s" '
                f'begin="{rnd.uniform(0, 5):.1f}s" '
                f'repeatCount="indefinite"/></rect>')
        x += larg + rnd.uniform(6, 26)
        bi += 1
    return f"""
    {_etoiles(rnd, 55)}
    <circle cx="{W * .8:.0f}" cy="{H * .18:.0f}" r="90" fill="var(--lum)"
            opacity=".85"/>
    <g>
      {batiments}
      {fenetres}
    </g>
    {_brume(rnd, p, H * .8, .35)}
    <g opacity=".5"><animateTransform attributeName="transform"
        type="translate" values="0 0; -40 6; 0 0" dur="30s"
        repeatCount="indefinite"/>
      <rect x="0" y="{H * .9:.0f}" width="{W}" height="{H * .1:.0f}"
            fill="var(--brume)"/>
    </g>
    """


def decor_abstrait(rnd: random.Random, p: dict) -> str:
    orbes = lignes = ""
    points: list[tuple[float, float]] = []
    for i in range(9):
        ox, oy = rnd.uniform(W * .1, W * .9), rnd.uniform(H * .15, H * .8)
        r = rnd.uniform(26, 90)
        points.append((ox, oy))
        orbes += (f'<circle cx="{ox:.0f}" cy="{oy:.0f}" r="{r:.0f}" '
                  f'fill="var(--acc)" opacity="{rnd.uniform(.12, .3):.2f}" '
                  f'filter="url(#flou)">'
                  f'<animateTransform attributeName="transform" '
                  f'type="translate" '
                  f'values="0 0; {rnd.uniform(-60, 60):.0f} '
                  f'{rnd.uniform(-40, 40):.0f}; 0 0" '
                  f'dur="{rnd.uniform(12, 26):.0f}s" '
                  f'repeatCount="indefinite"/></circle>')
    for i in range(len(points) - 1):
        (x1, y1), (x2, y2) = points[i], points[i + 1]
        lignes += (f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" '
                   f'y2="{y2:.0f}" stroke="var(--lum)" stroke-opacity=".4" '
                   f'stroke-width="1.6" stroke-dasharray="600" '
                   f'stroke-dashoffset="600">'
                   f'<animate attributeName="stroke-dashoffset" '
                   f'from="600" to="0" dur="{rnd.uniform(4, 9):.1f}s" '
                   f'begin="{i * 1.2:.1f}s" fill="freeze" '
                   f'repeatCount="indefinite"/></line>')
    particules = "".join(
        f'<circle cx="{rnd.uniform(0, W):.0f}" '
        f'cy="{rnd.uniform(0, H):.0f}" r="{rnd.uniform(1.5, 3.5):.1f}" '
        f'fill="var(--lum)" opacity="0">'
        f'<animate attributeName="opacity" values="0;.8;0" '
        f'dur="{rnd.uniform(4, 9):.1f}s" begin="{rnd.uniform(0, 6):.1f}s" '
        f'repeatCount="indefinite"/></circle>' for _ in range(40))
    return f"""
    <defs><filter id="flou" x="-60%" y="-60%" width="220%" height="220%">
      <feGaussianBlur stdDeviation="26"/></filter></defs>
    {orbes}
    {lignes}
    {particules}
    {_etoile_filante(rnd)}
    """


DECORS = {"cosmos": decor_cosmos, "ocean": decor_ocean,
          "montagne": decor_montagne, "ville": decor_ville,
          "abstrait": decor_abstrait}

_CACHE: dict[tuple[str, str], str] = {}


def decor_svg(type_: str, palette: str, graine: int = 7) -> str:
    """Le SVG complet d'un décor animé — deterministe, mis en cache."""
    cle = (type_, palette)
    if cle in _CACHE:
        return _CACHE[cle]
    p = PALETTES.get(palette, PALETTES["nuit"])
    rnd = random.Random(f"{type_}-{palette}-{graine}")
    gen = DECORS.get(type_, decor_abstrait)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}"
 preserveAspectRatio="xMidYMid slice" role="img">
  <style>
    .decor-svg {{ --ciel1: {p['ciel1']}; --ciel2: {p['ciel2']};
      --acc: {p['acc']}; --lum: {p['lum']}; --or: {p['or']};
      --brume: {p['brume']}; }}
  </style>
  <g class="decor-svg">
    <rect width="{W}" height="{H}" fill="var(--ciel1)"/>
    <rect width="{W}" height="{H}" fill="url(#ciel)"/>
    <defs>
      <linearGradient id="ciel" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="var(--ciel2)" stop-opacity=".9"/>
        <stop offset="100%" stop-color="var(--ciel1)"/>
      </linearGradient>
    </defs>
    {gen(rnd, p)}
    <rect width="{W}" height="{H}" fill="var(--ciel1)" opacity=".12">
      <animate attributeName="opacity" values=".05;.2;.05" dur="13s"
        repeatCount="indefinite"/></rect>
  </g>
</svg>"""
    _CACHE[cle] = svg
    return svg

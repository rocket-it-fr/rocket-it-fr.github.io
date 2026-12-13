# -*- coding: utf-8 -*-
"""
ROCKET IT — Générateur des études de cas.

Usage (depuis la racine du site) :
    python3 _build/build_cas_clients.py

Ce script :
  1. génère une page cas-client-<slug>.html par étude de cas publiée ;
  2. met à jour les tuiles secteurs et la grille des cas de realisations.html
     (entre les balises <!-- BUILD:... --> / <!-- /BUILD:... -->) ;
  3. met à jour la liste des pages de cas dans sitemap.xml.

Le dossier _build/ n'est pas publié par GitHub Pages (Jekyll ignore les dossiers en "_").
"""
import html
import json
import os
import re
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cas_clients_data import CAS, SECTEURS, TEMOIGNAGES, REFERENCES  # noqa: E402

SITE = "https://www.rocket-it.fr"
TODAY = date.today().isoformat()
MAX_CHIPS_CARTE = 5

SECTEUR_BY_KEY = {k: (icon, label, desc) for k, icon, label, desc in SECTEURS}


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf-8") as f:
        return f.read()


def write(path, content):
    with open(os.path.join(ROOT, path), "w", encoding="utf-8") as f:
        f.write(content)


def text(s):
    """HTML -> texte brut (pour <title>, meta, JSON-LD)."""
    return html.unescape(re.sub(r"<[^>]+>", "", s)).replace(" ", " ")


def attr(s):
    return html.escape(text(s), quote=True)


def replace_block(source, name, content):
    pattern = re.compile(r"(<!-- BUILD:%s -->)(.*?)(\s*<!-- /BUILD:%s -->)" % (name, name), re.S)
    if not pattern.search(source):
        raise SystemExit("Balise BUILD:%s introuvable" % name)
    return pattern.sub(lambda m: m.group(1) + "\n" + content + m.group(3), source, count=1)


# ---------------------------------------------------------------------------
# Gabarit commun repris de realisations.html (gtag, en-tête, pied de page)
# ---------------------------------------------------------------------------
REAL = read("realisations.html")
GTAG = re.search(r"<!-- Google tag \(gtag\.js\) -->.*?</script>\s*<script>.*?</script>", REAL, re.S).group(0)
FAVICONS = re.search(r'(<link rel="icon" type="image/x-icon".*?<link rel="stylesheet" href="css/style.css">)', REAL, re.S).group(1)
HEADER = re.search(r'<header class="site-header">.*?</header>', REAL, re.S).group(0)
FOOTER = re.search(r'<footer class="site-footer">.*?</footer>', REAL, re.S).group(0)

def effective(cas):
    """Cas nommé : titre, titre SEO et présentation propres au client remplacent la version anonyme."""
    c = dict(cas)
    client = cas.get("client")
    if client:
        for key in ("titre", "seo_titre", "apropos"):
            if client.get(key):
                c[key] = client[key]
    return c


PUBLIES = [effective(c) for c in CAS if c.get("publie", True)]
SLUGS_PUBLIES = {c["slug"] for c in PUBLIES}


def logo_ratio(path):
    """Rapport largeur/hauteur d'un logo (Pillow requis ; 3 par défaut)."""
    try:
        from PIL import Image
        with Image.open(os.path.join(ROOT, path)) as im:
            return im.width / im.height
    except Exception:
        return 3.0


def logo_height(path, area=6200, hmin=26, hmax=64, wmax=160):
    """Hauteur d'affichage qui donne à chaque logo un poids visuel comparable."""
    r = logo_ratio(path)
    h = max(hmin, min(hmax, (area / r) ** 0.5))
    if h * r > wmax:
        h = wmax / r
    return round(h)


def logo_html(cas, css_class):
    client = cas.get("client")
    if client and client.get("logo"):
        return '<div class="case-id-brand"><img src="%s" alt="Logo %s" style="height:%dpx"></div>' % (
            client["logo"], attr(client["nom"]), logo_height(client["logo"], area=5200, hmax=72, wmax=230))
    return '<div class="%s" aria-hidden="true">%s</div>' % (css_class, cas["icone"])


def chips(modules, limit=None):
    shown = modules if limit is None else modules[:limit]
    out = "".join('<span class="case-module">%s</span>' % m for m in shown)
    if limit is not None and len(modules) > limit:
        out += '<span class="case-module more">+%d</span>' % (len(modules) - limit)
    return out


def card(cas, heading="h3", with_id=True):
    client = cas.get("client")
    icon = (
        '<span class="case-card-logo"><img src="%s" alt="Logo %s" loading="lazy" style="height:%dpx"></span>'
        % (client["logo"], attr(client["nom"]), logo_height(client["logo"], area=2600, hmin=22, hmax=40, wmax=130))
        if client and client.get("logo")
        else '<span class="case-card-icon" aria-hidden="true">%s</span>' % cas["icone"]
    )
    id_attr = ' id="%s"' % cas["slug"] if with_id else ""
    return (
        '        <article class="case-card"%s data-sectors="%s">\n'
        '          <a href="%s.html" class="case-card-link">\n'
        '            <div class="case-card-top">%s<span class="case-tag">%s</span></div>\n'
        '            <%s>%s</%s>\n'
        '            <p>%s</p>\n'
        '            <div class="case-card-modules">%s</div>\n'
        '            <span class="case-card-more">Lire l\'étude de cas</span>\n'
        '          </a>\n'
        '        </article>'
    ) % (id_attr, " ".join(cas["secteurs"]), cas["slug"], icon, cas["tag"],
         heading, cas["titre"], heading, cas["resume"], chips(cas["modules"], MAX_CHIPS_CARTE))


def related(cas, n=3):
    same = [c for c in PUBLIES if c is not cas and set(c["secteurs"]) & set(cas["secteurs"])]
    idx = PUBLIES.index(cas)
    others = [PUBLIES[(idx + i) % len(PUBLIES)] for i in range(1, len(PUBLIES))]
    out = []
    for c in same + others:
        if c not in out and c is not cas:
            out.append(c)
    return out[:n]


def li(items):
    return "\n".join(
        '            <li><strong>%s</strong>&nbsp;: %s</li>' % (lead, txt) for lead, txt in items)


# ---------------------------------------------------------------------------
# 1. Pages de cas
# ---------------------------------------------------------------------------
def build_case_page(cas):
    url = "%s/%s.html" % (SITE, cas["slug"])
    client = cas.get("client")
    secteur_label = SECTEUR_BY_KEY[cas["secteurs"][0]][1]

    if client:
        client_html = '<div class="case-id-client">%s</div>' % client["nom"]
        if client.get("site"):
            client_html = ('<div class="case-id-client"><a href="%s" target="_blank" rel="noopener">%s</a></div>'
                           % (client["site"], client["nom"]))
    else:
        client_html = '<div class="case-id-client is-anonymous">Client confidentiel</div>'

    identite = "\n".join(
        "            <div><dt>%s</dt><dd>%s</dd></div>" % (k, v) for k, v in cas["identite"])

    temoignage = ""
    if cas.get("temoignage"):
        t = TEMOIGNAGES[cas["temoignage"]]
        temoignage = """
          <div class="case-block">
            <h2><span aria-hidden="true">💬</span> Le mot du client</h2>
            <article class="testimonial">
              <p class="testimonial-text">%s</p>
              <div class="testimonial-author"><div class="testimonial-name">%s</div><div class="testimonial-role">%s</div></div>
            </article>
          </div>""" % (t["texte"], t["nom"], t["role"])

    resultats = "\n".join(
        '            <div class="case-result"><strong>%s</strong><span>%s</span></div>' % (lead, txt[:1].upper() + txt[1:])
        for lead, txt in cas["resultats"])

    autres = "\n".join(card(c, heading="h3", with_id=False) for c in related(cas))

    jsonld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Accueil", "item": SITE + "/"},
                    {"@type": "ListItem", "position": 2, "name": "Réalisations", "item": SITE + "/realisations.html"},
                    {"@type": "ListItem", "position": 3, "name": text(cas["titre"]), "item": url},
                ],
            },
            {
                "@type": "Article",
                "headline": text(cas["titre"]),
                "description": text(cas["seo_desc"]),
                "url": url,
                "inLanguage": "fr-FR",
                "image": SITE + "/assets/og-rocket-it.jpg",
                "datePublished": cas.get("date", TODAY),
                "dateModified": TODAY,
                "author": {"@id": SITE + "/#organization"},
                "publisher": {"@id": SITE + "/#organization"},
                "about": ({"@type": "Organization", "name": text(client["nom"]), **({"url": client["site"]} if client.get("site") else {})}
                          if client else text(secteur_label)),
            },
        ],
    }

    page = f"""<!DOCTYPE html>
<html lang="fr">
<head>
{GTAG}
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{attr(cas["seo_titre"])}</title>
<meta name="description" content="{attr(cas["seo_desc"])}">
<meta name="author" content="James Cauliez, ROCKET IT">
<meta name="robots" content="index, follow">
<link rel="canonical" href="{url}">

<!-- Open Graph (Facebook, LinkedIn) -->
<meta property="og:type" content="article">
<meta property="og:locale" content="fr_FR">
<meta property="og:site_name" content="ROCKET IT">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{attr(cas["titre"])}">
<meta property="og:description" content="{attr(cas["resume"])}">
<meta property="og:image" content="{SITE}/assets/og-rocket-it.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="ROCKET IT — Partenaire Zoho Officiel Certifié">

<!-- Twitter Card -->
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{attr(cas["titre"])}">
<meta name="twitter:description" content="{attr(cas["resume"])}">
<meta name="twitter:image" content="{SITE}/assets/og-rocket-it.jpg">

{FAVICONS}
<script type="application/ld+json">
{json.dumps(jsonld, ensure_ascii=False, indent=2)}
</script>
</head>
<body>

<!-- Page générée par _build/build_cas_clients.py — modifier _build/cas_clients_data.py puis relancer le script -->

{HEADER}

<main>

  <section class="page-header">
    <div class="container">
      <div class="page-header-inner">
        <nav class="breadcrumb" aria-label="Fil d'Ariane"><a href="index.html">Accueil</a><span aria-hidden="true">›</span><a href="realisations.html">Réalisations</a><span aria-hidden="true">›</span><span aria-current="page">Étude de cas</span></nav>
        <span class="section-label">Étude de cas · {secteur_label}</span>
        <h1 class="case-title">{cas["titre"]}</h1>
        <p class="lead">{cas["resume"]}</p>
      </div>
    </div>
  </section>

  <section class="section">
    <div class="container case-layout">

      <aside class="case-id" aria-label="Carte d'identité du client">
        <div class="case-id-head{' has-brand' if client else ''}">
          {logo_html(cas, "case-id-logo")}
          <div><div class="case-id-title">Carte d'identité</div>{client_html}</div>
        </div>
        <dl>
{identite}
        </dl>
        <div class="case-id-label">{cas.get("modules_label", "Solutions Zoho")}</div>
        <div class="case-card-modules">{chips(cas["modules"])}</div>
        <span class="case-id-zoho"><img src="assets/zoho-authorized-partner-horizontal.webp" alt="ROCKET IT - Partenaire Zoho Officiel Certifié (Authorized Partner)" loading="lazy"></span>
      </aside>

      <div class="case-body">
          <div class="case-block">
            <h2><span aria-hidden="true">🏢</span> À propos du client</h2>
            <p>{cas["apropos"]}</p>
          </div>

          <div class="case-block">
            <h2><span aria-hidden="true">🎯</span> Challenges</h2>
            <ul class="case-list">
{li(cas["challenges"])}
            </ul>
          </div>

          <div class="case-block">
            <h2><span aria-hidden="true">⚡</span> Solution</h2>
            <ul class="case-list">
{li(cas["solution"])}
            </ul>
          </div>

          <div class="case-block">
            <h2><span aria-hidden="true">💡</span> Résultats</h2>
            <div class="case-results">
{resultats}
            </div>
          </div>
{temoignage}
      </div>

    </div>
  </section>

  <section class="section section-soft">
    <div class="container">
      <span class="section-label">Autres réalisations</span>
      <h2 style="margin-bottom:2rem;">D'autres projets qui pourraient vous inspirer.</h2>
      <div class="case-grid">
{autres}
      </div>
      <p style="margin-top:2rem;"><a href="realisations.html#etudes-de-cas" class="btn btn-secondary btn-arrow">Toutes nos études de cas</a></p>
    </div>
  </section>

  <section class="cta-section">
    <div class="container">
      <span class="section-label" style="padding-left:0;">Votre projet</span>
      <h2>Un contexte similaire ?</h2>
      <p>Chaque projet est unique. Parlons de vos enjeux et voyons comment Zoho peut s'adapter à votre métier.</p>
      <a href="contact.html" class="btn btn-primary btn-arrow">Consultation gratuite</a>
    </div>
  </section>

</main>

{FOOTER}

<script src="js/main.js"></script>
</body>
</html>
"""
    write(cas["slug"] + ".html", page)


# ---------------------------------------------------------------------------
# 2. realisations.html : tuiles secteurs + grille de cas
# ---------------------------------------------------------------------------
def build_realisations():
    tiles = []
    for key, icon, label, desc in SECTEURS:
        n = sum(1 for c in PUBLIES if key in c["secteurs"])
        if n:
            tiles.append(
                '        <a class="sector" href="#secteur-%s" data-filter="%s">'
                '<div class="sector-icon" aria-hidden="true">%s</div><h3>%s</h3><p>%s</p>'
                '<span class="sector-count">%d étude%s de cas</span></a>'
                % (key, key, icon, html.escape(label), html.escape(desc), n, "s" if n > 1 else ""))
        else:
            tiles.append(
                '        <div class="sector"><div class="sector-icon" aria-hidden="true">%s</div>'
                '<h3>%s</h3><p>%s</p></div>' % (icon, html.escape(label), html.escape(desc)))

    labels = {k: label for k, _, label, _ in SECTEURS}
    src = read("realisations.html")
    src = replace_block(src, "SECTEURS", "\n".join(tiles))
    src = replace_block(src, "CAS", "\n".join(card(c) for c in PUBLIES))
    src = replace_block(src, "SECTEURS_JSON",
                        "<script>window.ROCKET_SECTEURS = %s;</script>" % json.dumps(labels, ensure_ascii=False))
    src = re.sub(r"(<title>Réalisations Zoho : )\d+", r"\g<1>%d" % len(PUBLIES), src)
    write("realisations.html", src)


# ---------------------------------------------------------------------------
# 2 bis. Références : mur de logos (realisations.html) et bandeau (index.html)
# ---------------------------------------------------------------------------
def build_references():
    tiles, items = [], []
    for nom, logo, slug in REFERENCES:
        h = logo_height(logo)
        img = '<img src="%s" alt="Logo %s" loading="lazy" style="height:%dpx">' % (logo, attr(nom), h)
        # Bandeau défilant : chargement immédiat (le lazy-loading ne se déclenche pas sur un élément animé hors écran, notamment sur iPhone)
        # width/height donnent les proportions avant chargement : la largeur du bandeau est stable dès l'ouverture (Safari)
        hm = round(h * 0.8)
        img_m = '<img src="%s" alt="%s" width="%d" height="%d" decoding="async" style="height:%dpx">' % (
            logo, attr(nom), round(hm * logo_ratio(logo)), hm, hm)
        if slug and slug in SLUGS_PUBLIES:
            tiles.append('        <a class="ref-card" href="%s.html" title="Voir l\'étude de cas %s">%s</a>' % (slug, attr(nom), img))
            items.append('<a class="logo-item" href="%s.html" tabindex="-1">%s</a>' % (slug, img_m))
        else:
            tiles.append('        <div class="ref-card">%s</div>' % img)
            items.append('<span class="logo-item">%s</span>' % img_m)
    write("realisations.html", replace_block(read("realisations.html"), "REFERENCES", "\n".join(tiles)))
    group = "".join(items)
    marquee = ('      <div class="logo-marquee" aria-label="Quelques clients de ROCKET IT">\n'
               '        <div class="logo-track">\n'
               '          <div class="logo-group">%s</div>\n'
               '          <div class="logo-group" aria-hidden="true">%s</div>\n'
               '        </div>\n'
               '      </div>\n'
               '      <script>window.addEventListener("load",function(){var t=document.querySelector(".logo-track");'
               'if(t){t.style.animation="none";void t.offsetWidth;t.style.animation="";}});</script>') % (group, group)
    write("index.html", replace_block(read("index.html"), "MARQUEE", marquee))


# ---------------------------------------------------------------------------
# 3. sitemap.xml
# ---------------------------------------------------------------------------
def build_sitemap():
    urls = "\n".join(
        "  <url>\n    <loc>%s/%s.html</loc>\n    <lastmod>%s</lastmod>\n"
        "    <changefreq>monthly</changefreq>\n    <priority>0.7</priority>\n  </url>"
        % (SITE, c["slug"], TODAY) for c in PUBLIES)
    write("sitemap.xml", replace_block(read("sitemap.xml"), "CAS", urls))


if __name__ == "__main__":
    # Supprime les pages de cas dépubliées
    slugs = {c["slug"] for c in PUBLIES}
    for f in os.listdir(ROOT):
        if f.startswith("cas-client-") and f.endswith(".html") and f[:-5] not in slugs:
            os.remove(os.path.join(ROOT, f))
            print("supprimé :", f)
    for c in PUBLIES:
        build_case_page(c)
    build_realisations()
    build_references()
    build_sitemap()
    print("%d pages de cas générées, realisations.html et sitemap.xml mis à jour." % len(PUBLIES))

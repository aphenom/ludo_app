"""Identité visuelle réglable dans Gestion › Configuration : nom, logo, icône, couleurs, image d'accueil.

- Les couleurs de surface et de bordure sont calculées à partir de la couleur de fond, et la
  couleur du texte des boutons à partir de la couleur des boutons (noir ou blanc selon le contraste).
- Les icônes (site, application installée, notifications) sont créées à partir d'une seule
  image carrée envoyée par l'équipe.
"""
import os

from django.conf import settings
from django.templatetags.static import static

DEFAUT = {'fond': '#120A33', 'principale': '#A3FF12', 'bouton': '#7CDB0A'}
# Surfaces d'origine du thème violet (gardées telles quelles si le fond n'a pas changé)
SURFACES_ORIGINE = {'surface': '#1E1247', 'surface-2': '#2B1B63', 'bord': '#3A2A7A', 'bord-fort': '#4A36A0'}
TAILLES = {'icon-192': 192, 'icon-512': 512, 'apple-180': 180, 'favicon-32': 32}
MASQUABLES = {'maskable-192': 192, 'maskable-512': 512}


def _rvb(hexa):
    h = hexa.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hexa(rvb):
    return '#' + ''.join(f'{max(0, min(255, round(c))):02X}' for c in rvb)


def _melange(a, b, t):
    """Mélange la couleur a avec b (t = part de b, 0 à 1)."""
    ra, rb = _rvb(a), _rvb(b)
    return _hexa(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def _luminance(hexa):
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, v, b = (canal(c) for c in _rvb(hexa))
    return 0.2126 * r + 0.7152 * v + 0.0722 * b


def texte_sur(fond):
    """Noir ou blanc, celui qui contraste le mieux avec ce fond."""
    return '#0E1400' if _luminance(fond) > 0.35 else '#FFFFFF'


def theme(config):
    """Variables CSS du thème (mêmes noms côté plateforme et côté écran de jeu)."""
    fond = config.couleur_fond or DEFAUT['fond']
    clair = '#FFFFFF' if _luminance(fond) < 0.4 else '#000000'
    if fond.upper() == DEFAUT['fond']:
        surfaces = dict(SURFACES_ORIGINE)
    else:
        surfaces = {'surface': _melange(fond, clair, .07), 'surface-2': _melange(fond, clair, .13),
                    'bord': _melange(fond, clair, .20), 'bord-fort': _melange(fond, clair, .28)}
    return {'fond': fond, **surfaces, 'accent': config.couleur_principale or DEFAUT['principale'],
            'cta': config.couleur_bouton or DEFAUT['bouton'], 'cta-texte': texte_sur(config.couleur_bouton or DEFAUT['bouton'])}


def theme_personnalise(config):
    return (config.couleur_fond.upper(), config.couleur_principale.upper(), config.couleur_bouton.upper()) != \
        (DEFAUT['fond'], DEFAUT['principale'], DEFAUT['bouton'])


def css_theme(config):
    """Bloc :root { … } à insérer dans les pages, ou '' si les couleurs d'origine sont gardées."""
    if not theme_personnalise(config):
        return ''
    return ':root{' + ''.join(f'--{k}:{v};' for k, v in theme(config).items()) + '}'


# --- Icônes ------------------------------------------------------------------------------------
def _dossier():
    return os.path.join(settings.MEDIA_ROOT, 'config', 'icones')


def icone_url(config, nom):
    """URL d'une icône : celle générée à partir de l'icône envoyée, sinon celle fournie d'origine."""
    fichier = f'{nom}-v{config.icones_version}.png'
    if config.icone and config.icones_version and os.path.exists(os.path.join(_dossier(), fichier)):
        base = settings.MEDIA_URL if settings.MEDIA_URL.startswith('/') else '/' + settings.MEDIA_URL
        return f'{base.rstrip("/")}/config/icones/{fichier}'
    defaut = {'favicon-32': 'icon-192', 'apple-180': 'icon-192'}.get(nom, nom)
    return static(f'app/icons/{defaut}.png')


def generer_icones(config):
    """Crée toutes les tailles d'icône à partir de config.icone (carrée, ≥ 512 px)."""
    from PIL import Image
    os.makedirs(_dossier(), exist_ok=True)
    with Image.open(config.icone.path) as source:
        image = source.convert('RGBA')
    v = config.icones_version
    for nom, taille in TAILLES.items():
        image.resize((taille, taille), Image.LANCZOS).save(os.path.join(_dossier(), f'{nom}-v{v}.png'))
    # Icônes « masquables » (Android découpe en cercle) : l'image au centre, sur la couleur de fond
    for nom, taille in MASQUABLES.items():
        fond = Image.new('RGBA', (taille, taille), _rvb(config.couleur_fond) + (255,))
        interieur = round(taille * .72)
        petite = image.resize((interieur, interieur), Image.LANCZOS)
        fond.alpha_composite(petite, ((taille - interieur) // 2, (taille - interieur) // 2))
        fond.save(os.path.join(_dossier(), f'{nom}-v{v}.png'))
    # Petite icône de la barre de notifications : silhouette blanche (si l'image a de la transparence)
    alpha = image.getchannel('A')
    if alpha.getextrema()[0] < 250:
        badge = Image.new('RGBA', image.size, (255, 255, 255, 0))
        badge.putalpha(alpha)
        badge.resize((96, 96), Image.LANCZOS).save(os.path.join(_dossier(), f'badge-96-v{v}.png'))
    # Anciennes versions
    for f in os.listdir(_dossier()):
        if not f.endswith(f'-v{v}.png'):
            os.remove(os.path.join(_dossier(), f))

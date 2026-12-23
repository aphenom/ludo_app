import json

from .models import Config
from .pays import pays as fiche_pays


def plateforme(request):
    config = Config.get()
    p = fiche_pays()
    reel = config.mode_argent_reel
    from .identite import css_theme, icone_url
    ctx = {'config': config, 'pays': p, 'monnaie': p.monnaie, 'theme_css': css_theme(config),
           'icone_favicon': icone_url(config, 'favicon-32'), 'icone_apple': icone_url(config, 'apple-180'),
           'devise_label': p.monnaie.symbole if reel else 'jetons',
           # Pour le JavaScript des pages (calcul du gain affiché) : unités minimales -> texte
           'monnaie_js': json.dumps({'dec': p.monnaie.decimales if reel else 0,
                                     'sym': p.monnaie.symbole if reel else 'jetons'})}
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        profil = getattr(user, 'profil', None)
        if profil is not None:
            ctx['profil'] = profil
            ctx['solde'] = profil.portefeuille.solde(config.devise)
    return ctx

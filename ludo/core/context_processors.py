from .models import Config


def plateforme(request):
    config = Config.get()
    ctx = {'config': config, 'devise_label': config.devise_affichage if config.mode_argent_reel else 'jetons'}
    user = getattr(request, 'user', None)
    if user is not None and user.is_authenticated:
        profil = getattr(user, 'profil', None)
        if profil is not None:
            ctx['profil'] = profil
            ctx['solde'] = profil.portefeuille.solde(config.devise)
    return ctx

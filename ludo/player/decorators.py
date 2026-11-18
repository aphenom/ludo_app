from functools import wraps

from django.contrib.auth.decorators import login_required

from .models import Portefeuille, Profil


def joueur_requis(vue):
    """Connexion obligatoire ; garantit request.profil."""
    @login_required
    @wraps(vue)
    def wrapper(request, *args, **kwargs):
        profil, _ = Profil.objects.get_or_create(user=request.user, defaults={'pseudo': request.user.username[:20]})
        Portefeuille.objects.get_or_create(profil=profil)
        request.profil = profil
        return vue(request, *args, **kwargs)
    return wrapper

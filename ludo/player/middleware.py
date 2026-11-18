from django.contrib.auth import logout
from django.shortcuts import render


class CompteBloqueMiddleware:
    """Un compte bloqué est déconnecté et voit une page d'explication."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not user.is_staff:
            profil = getattr(user, 'profil', None)
            if profil is not None and profil.bloque:
                motif = profil.motif_blocage
                logout(request)
                return render(request, 'player/bloque.html', {'motif': motif}, status=403)
        return self.get_response(request)

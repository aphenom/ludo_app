from datetime import date

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Config
from player.decorators import joueur_requis
from player.services import OperationRefusee

from . import services
from .models import Defi


def pour_accueil(profil):
    """Cartes de l'accueil : défi du jour, série, mission du jour."""
    config = Config.get()
    d = services.defi_du_jour()
    ctx = {'defi': d, 'defi_etat': services.etat_defi(d)}
    if d:
        ctx['defi_essais_restants'] = max(0, d.essais - services.essais_joues(d, profil))
        ctx['defi_top'] = services.classement(d, 3)
        ctx['defi_moi'] = next((l for l in services.classement(d) if l['profil_id'] == profil.pk), None)
    if services.fidelite_active(config):
        if config.serie_active:
            serie = services.serie_de(profil)
            ctx['serie_jours'] = services.serie_affichee(serie)
            ctx['serie_aujourdhui'] = bool(serie and serie.dernier_jour == timezone.localdate())
            prochain = next(((j, v) for j, v in services.paliers_serie(config) if j > ctx['serie_jours']), None)
            ctx['serie_prochain'] = prochain
            ctx['serie_active'] = True
        ctx['mission'] = services.mission_du_jour(profil)
    return ctx


@joueur_requis
def defi(request):
    jour = timezone.localdate()
    if request.GET.get('jour'):
        try:
            jour = date.fromisoformat(request.GET['jour'])
        except ValueError:
            pass
    d = services.defi_du_jour(jour, creer=jour == timezone.localdate())
    lignes = (d.resultats if d and d.cloture and d.resultats else services.classement(d)) if d else []
    if d and not d.cloture and services.fidelite_active():
        lignes = [dict(l, gain=d.gains[l['rang'] - 1] if l['rang'] <= len(d.gains) else 0) for l in lignes]
    moi = next((l for l in lignes if l['profil_id'] == request.profil.pk), None)
    restants = max(0, d.essais - services.essais_joues(d, request.profil)) if d else 0
    hier = Defi.objects.filter(date__lt=jour, cloture=True).first()
    return render(request, 'engagement/defi.html', {
        'd': d, 'etat': services.etat_defi(d), 'jour': jour, 'aujourdhui': jour == timezone.localdate(),
        'lignes': lignes[:20], 'moi': moi, 'nb_joueurs': len(lignes),
        'mes_essais': d.essais_joues.filter(profil=request.profil).select_related('partie') if d else [],
        'restants': restants, 'prochain_essai': (d.essais - restants + 1) if d else 1,
        'gains_jetons': services.fidelite_active() and d and d.gains,
        'hier': hier, 'bareme': services.SCORE,
    })


@require_POST
@joueur_requis
def defi_jouer(request):
    try:
        partie = services.lancer_essai(request.profil)
    except OperationRefusee as e:
        messages.error(request, str(e))
        return redirect('engagement:defi')
    return redirect('jeu:jouer', code=partie.code)

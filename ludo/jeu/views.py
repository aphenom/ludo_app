import json
import logging

from django.contrib import messages
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Config, TypePartie
from core.signing import verifier
from player.decorators import joueur_requis
from player.services import bonus_quotidien_disponible

from . import services
from .models import COULEURS, HEX_COULEURS, Partie, StatutPartie

log = logging.getLogger('betludo')


def accueil(request):
    config = Config.get()
    ctx = {'config': config}
    if request.user.is_authenticated:
        profil = getattr(request.user, 'profil', None)
        ctx['parties_ouvertes'] = (Partie.objects.filter(type=TypePartie.PUBLIQUE, statut=StatutPartie.ATTENTE,
                                                         devise=config.devise)
                                   .select_related('createur').order_by('-date_creation')[:8])
        if profil:
            ctx['mes_parties'] = (Partie.objects.filter(participations__profil=profil,
                                                        statut__in=[StatutPartie.ATTENTE, StatutPartie.EN_COURS])
                                  .distinct().order_by('-date_creation')[:5])
            ctx['bonus_dispo'] = not config.mode_argent_reel and bonus_quotidien_disponible(profil)
            from engagement.views import pour_accueil
            ctx.update(pour_accueil(profil))
        return render(request, 'jeu/accueil.html', ctx)
    return render(request, 'jeu/landing.html', ctx)


@joueur_requis
def mode_bot(request):
    config = Config.get()
    if not config.type_actif(TypePartie.BOT):
        messages.error(request, "Le mode contre l'ordinateur n'est pas disponible.")
        return redirect('jeu:accueil')
    if request.method == 'POST':
        try:
            partie = services.creer_partie(request.profil, TypePartie.BOT, int(request.POST.get('mise', 0)))
        except (services.OperationRefusee, services.SoldeInsuffisant, ValueError) as e:
            messages.error(request, str(e) or 'Mise invalide.')
            return redirect('jeu:bot')
        return redirect('jeu:jouer', code=partie.code)
    mises = services.mises_proposees(pour_bot=True)
    return render(request, 'jeu/bot.html', {'mises': mises, 'mise_defaut': mises[len(mises) // 2] if mises else config.mise_min})


@joueur_requis
def creer(request):
    config = Config.get()
    types = [t for t in (TypePartie.PRIVEE, TypePartie.PUBLIQUE) if config.type_actif(t)]
    if not types:
        messages.error(request, "La création de parties n'est pas disponible.")
        return redirect('jeu:accueil')
    if request.method == 'POST':
        try:
            type_partie = request.POST.get('type')
            if type_partie not in types:
                raise services.OperationRefusee('Type de partie indisponible.')
            partie = services.creer_partie(request.profil, type_partie, int(request.POST.get('mise', 0)),
                                           int(request.POST.get('joueurs', 2)))
        except (services.OperationRefusee, services.SoldeInsuffisant, ValueError) as e:
            messages.error(request, str(e) or 'Valeurs invalides.')
            return redirect('jeu:creer')
        return redirect('jeu:salle', code=partie.code)
    mises = services.mises_proposees(pour_bot=False)
    return render(request, 'jeu/creer.html', {
        'mises': mises, 'mise_defaut': mises[len(mises) // 2] if mises else config.mise_min, 'types': types,
        'taux': float(config.taux_commission)})


def _participation(partie, request):
    if not request.user.is_authenticated or not hasattr(request.user, 'profil'):
        return None
    return partie.participations.filter(profil=request.user.profil).first()


def _etat(partie, request):
    moi = _participation(partie, request)
    places = []
    parts = {p.siege: p for p in partie.participations.all()}
    for i, couleur in enumerate(COULEURS[partie.nombre_joueurs]):
        p = parts.get(i)
        places.append({'pseudo': p.pseudo if p else None, 'couleur': HEX_COULEURS[couleur],
                       'moi': bool(moi and p and p.pk == moi.pk)})
    return {
        'code': partie.code, 'statut': partie.statut, 'places': places,
        'places_libres': partie.places_libres, 'inscrit': bool(moi),
        'expire_le': partie.expire_le.isoformat() if partie.expire_le else None,
    }


def salle(request, code):
    partie = get_object_or_404(Partie, code=code.upper())
    if partie.est_bot:
        raise Http404
    if partie.expiree:
        services.annuler_partie(partie, "Délai d'attente dépassé")
        partie.refresh_from_db()
    moi = _participation(partie, request)
    if moi and partie.statut == StatutPartie.EN_COURS:
        return redirect('jeu:jouer', code=partie.code)
    return render(request, 'jeu/salle.html', {
        'partie': partie, 'moi': moi, 'etat': _etat(partie, request),
        'lien': services.lien_partage(partie), 'gain': partie.gain_prevu()})


@require_POST
@joueur_requis
def rejoindre(request, code):
    try:
        partie = services.rejoindre_partie(request.profil, code.upper())
    except Partie.DoesNotExist:
        raise Http404
    except (services.OperationRefusee, services.SoldeInsuffisant) as e:
        messages.error(request, str(e))
        return redirect('jeu:salle', code=code)
    if partie.statut == StatutPartie.EN_COURS:
        return redirect('jeu:jouer', code=partie.code)
    return redirect('jeu:salle', code=partie.code)


@require_POST
@joueur_requis
def quitter(request, code):
    try:
        services.quitter_partie(request.profil, code.upper())
        messages.success(request, 'Tu as quitté la partie : ta mise t\'a été rendue.')
    except services.OperationRefusee as e:
        messages.error(request, str(e))
        return redirect('jeu:salle', code=code)
    return redirect('jeu:accueil')


def etat(request, code):
    partie = get_object_or_404(Partie, code=code.upper())
    if partie.expiree:
        services.annuler_partie(partie, "Délai d'attente dépassé")
        partie.refresh_from_db()
    return JsonResponse(_etat(partie, request))


@joueur_requis
def jouer(request, code):
    partie = get_object_or_404(Partie, code=code.upper())
    moi = partie.participations.filter(profil=request.profil).first()
    if not moi:
        return redirect('jeu:salle', code=partie.code)
    if partie.statut == StatutPartie.ATTENTE:
        return redirect('jeu:salle', code=partie.code)
    if partie.statut != StatutPartie.EN_COURS:
        return redirect('jeu:resultat', code=partie.code)
    return redirect(services.url_jeu(partie, moi))


@joueur_requis
def resultat(request, code):
    partie = get_object_or_404(Partie, code=code.upper())
    moi = partie.participations.filter(profil=request.profil).first()
    if not moi:
        raise Http404
    ctx = {'partie': partie, 'moi': moi, 'participations': partie.participations.all()}
    if partie.defi:
        from engagement import services as eng
        essai = getattr(partie, 'essai_defi', None)
        if essai:
            lignes = eng.classement(essai.defi)
            ctx.update(essai=essai, defi_rang=next((l['rang'] for l in lignes if l['profil_id'] == request.profil.pk), None),
                       defi_total=len(lignes), defi_restants=max(0, essai.defi.essais - eng.essais_joues(essai.defi, request.profil)),
                       defi_ouvert=eng.etat_defi(essai.defi) == 'ouvert',
                       meilleur=essai.defi.essais_joues.filter(profil=request.profil, score__isnull=False)
                       .order_by('-score').values_list('score', flat=True).first())
    return render(request, 'jeu/resultat.html', ctx)


@joueur_requis
def historique(request):
    parts = (request.profil.participations.select_related('partie', 'partie__vainqueur')
             .order_by('-partie__date_creation')[:50])
    return render(request, 'jeu/historique.html', {'participations': parts})


@csrf_exempt
@require_POST
def api_evenement(request):
    """Événements envoyés par le serveur de jeu, signés HMAC (en-tête X-Betludo-Signature)."""
    corps = request.body
    if not verifier(corps, request.headers.get('X-Betludo-Signature', '')):
        log.warning('Événement de jeu refusé : signature invalide')
        return JsonResponse({'ok': False, 'erreur': 'signature'}, status=403)
    try:
        data = json.loads(corps)
        partie = Partie.objects.get(code=data['code'])
    except (ValueError, KeyError):
        return HttpResponseBadRequest('requête invalide')
    except Partie.DoesNotExist:
        return JsonResponse({'ok': False, 'erreur': 'partie inconnue'}, status=404)
    evenement = data.get('event')
    if evenement == 'fin':
        siege = int(data.get('gagnant'))
        if not partie.participations.filter(siege=siege).exists():
            return HttpResponseBadRequest('siège inconnu')
        partie = services.terminer_partie(partie, siege, {
            'coups': data.get('coups'), 'duree': data.get('duree'), 'auto': data.get('auto'),
            'stats': data.get('stats') if isinstance(data.get('stats'), dict) else {},
            'journal': data.get('journal'), 'source': 'serveur de jeu'})
    elif evenement == 'debut':
        partie.evenements.create(type='premier_coup', donnees={'connectes': data.get('connectes')})
    elif evenement == 'incident':
        partie = services.mettre_en_litige(partie, str(data.get('motif', 'Incident signalé par le serveur de jeu')))
    else:
        return HttpResponseBadRequest('événement inconnu')
    return JsonResponse({'ok': True, 'statut': partie.statut})

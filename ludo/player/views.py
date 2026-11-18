from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Config

from .decorators import joueur_requis
from .forms import DepotForm, PauseForm, ProfilForm, RetraitForm
from .paiement import ErreurPaiement, initier_depot, verifier_depot_cinetpay
from .services import (OperationRefusee, SoldeInsuffisant, bonus_quotidien_disponible,
                       creer_depot, creer_retrait, reclamer_bonus_quotidien, rejeter_demande)


@joueur_requis
def portefeuille(request):
    config = Config.get()
    profil = request.profil
    initial = {'numero': profil.contact_retrait or profil.contact, 'operateur': profil.operateur_retrait or 'ORANGE'}
    transactions = Paginator(profil.transactions.select_related('partie').all(), 20).get_page(request.GET.get('page'))
    return render(request, 'player/portefeuille.html', {
        'depot_form': DepotForm(initial=initial),
        'retrait_form': RetraitForm(initial=initial),
        'transactions': transactions,
        'demandes': profil.demandes.all()[:10],
        'bonus_dispo': not config.mode_argent_reel and bonus_quotidien_disponible(profil),
        'onglet': request.GET.get('onglet', 'historique'),
    })


@require_POST
@joueur_requis
def bonus_quotidien(request):
    try:
        reclamer_bonus_quotidien(request.profil)
        messages.success(request, 'Bonus du jour ajouté à ton solde !')
    except OperationRefusee as e:
        messages.error(request, str(e))
    return redirect(request.POST.get('next') or 'player:portefeuille')


@require_POST
@joueur_requis
def depot(request):
    form = DepotForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Vérifie le montant et le numéro.')
        return redirect('/portefeuille/?onglet=depot')
    try:
        d = creer_depot(request.profil, form.cleaned_data['montant'], form.cleaned_data['numero'],
                        form.cleaned_data['operateur'])
        url = initier_depot(d)
    except OperationRefusee as e:
        messages.error(request, str(e))
        return redirect('/portefeuille/?onglet=depot')
    except ErreurPaiement as e:
        rejeter_demande(d, commentaire=str(e), statut='ECHOUEE')
        messages.error(request, f'Paiement impossible : {e}')
        return redirect('/portefeuille/?onglet=depot')
    if url:
        return redirect(url)
    messages.success(request, f'Demande de dépôt {d.reference} enregistrée. Envoie {d.montant} F au numéro indiqué '
                              f'avec la référence {d.reference} : ton solde sera crédité dès réception.')
    return redirect('/portefeuille/?onglet=depot')


@require_POST
@joueur_requis
def retrait(request):
    form = RetraitForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Vérifie le montant et le numéro.')
        return redirect('/portefeuille/?onglet=retrait')
    try:
        d = creer_retrait(request.profil, form.cleaned_data['montant'], form.cleaned_data['numero'],
                          form.cleaned_data['operateur'])
        messages.success(request, f'Demande de retrait {d.reference} enregistrée. Tu seras payé sur '
                                  f'{d.numero} après vérification.')
    except (OperationRefusee, SoldeInsuffisant) as e:
        messages.error(request, str(e))
    return redirect('/portefeuille/?onglet=retrait')


@joueur_requis
def profil(request):
    profil = request.profil
    if request.method == 'POST':
        form = ProfilForm(request.POST, request.FILES, instance=profil)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profil mis à jour.')
            return redirect('player:profil')
    else:
        form = ProfilForm(instance=profil)
    stats = profil.participations.filter(partie__statut='TERMINEE')
    return render(request, 'player/profil.html', {
        'form': form, 'pause_form': PauseForm(),
        'nb_parties': stats.count(), 'nb_victoires': stats.filter(statut='GAGNANT').count(),
        'lien_parrainage': request.build_absolute_uri(f'/accounts/signup/?ref={profil.code}'),
        'filleuls': profil.filleuls.count(),
    })


@require_POST
@joueur_requis
def pause(request):
    form = PauseForm(request.POST)
    if form.is_valid():
        p = request.profil
        p.auto_exclu_jusqua = timezone.now() + timedelta(days=form.cleaned_data['jours'])
        p.save(update_fields=['auto_exclu_jusqua'])
        messages.success(request, "Pause de jeu activée. Tu ne pourras pas créer ni rejoindre de partie "
                                  f"jusqu'au {timezone.localtime(p.auto_exclu_jusqua):%d/%m/%Y %H:%M}.")
    return redirect('player:profil')


@csrf_exempt
def cinetpay_notification(request):
    """Webhook CinetPay : on revérifie toujours auprès de l'API avant de créditer."""
    if request.method == 'GET':
        return HttpResponse('ok')
    reference = request.POST.get('cpm_trans_id') or request.POST.get('transaction_id')
    if reference:
        verifier_depot_cinetpay(reference)
    return HttpResponse('ok')


def page(request, slug):
    config = Config.get()
    pages = {
        'faq': ('Questions fréquentes', config.faq),
        'conditions': ("Conditions d'utilisation", config.condition_term),
        'confidentialite': ('Politique de confidentialité', config.privacy_policy),
        'a-propos': ('À propos', config.about),
    }
    if slug not in pages:
        return render(request, 'player/page.html', {'titre': 'Page introuvable', 'contenu': ''}, status=404)
    titre, contenu = pages[slug]
    return render(request, 'player/page.html', {'titre': titre, 'contenu': contenu})

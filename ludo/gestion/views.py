import csv
from functools import wraps

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import transaction as db_transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import Config, Devise, TypePartie
from jeu import services as jeu_services
from jeu.models import Partie, StatutPartie
from player import services as wallet
from player.models import DemandePaiement, Profil, StatutDemande, Transaction, TypeTransaction

from . import insights
from .forms import AjustementForm, BlocageForm, ConfigForm, PalierFormSet, TraitementForm


def staff(vue):
    @staff_member_required(login_url='/accounts/login/')
    @wraps(vue)
    def wrapper(request, *a, **k):
        return vue(request, *a, **k)
    return wrapper


def _page(request, qs, n=30):
    return Paginator(qs, n).get_page(request.GET.get('page'))


@staff
def tableau_de_bord(request):
    jours = int(request.GET.get('jours', 30)) if request.GET.get('jours', '30').isdigit() else 30
    jours = jours if jours in (1, 7, 30, 90, 365) else 30
    data = insights.tableau_de_bord(jours)
    return render(request, 'gestion/tableau_de_bord.html', {'d': data, 'jours': jours, 'section': 'tdb'})


@staff
def configuration(request):
    config = Config.get()
    if request.method == 'POST':
        form = ConfigForm(request.POST, request.FILES, instance=config)
        paliers = PalierFormSet(request.POST, prefix='paliers')
        if form.is_valid() and paliers.is_valid():
            ancien_mode = Config.get().mode_argent_reel
            obj = form.save(commit=False)
            obj.modifie_par = request.user
            obj.save()
            paliers.save()
            if ancien_mode != obj.mode_argent_reel:
                messages.warning(request, "Mode d'argent modifié. Les parties déjà créées gardent leur devise ; "
                                          'les nouvelles utilisent le nouveau mode.')
            messages.success(request, 'Configuration enregistrée.')
            return redirect('gestion:configuration')
        messages.error(request, 'Corrigez les erreurs signalées.')
    else:
        form = ConfigForm(instance=config)
        paliers = PalierFormSet(prefix='paliers')
    return render(request, 'gestion/configuration.html', {'form': form, 'paliers': paliers, 'section': 'config'})


@staff
def parties(request):
    qs = Partie.objects.select_related('createur', 'vainqueur').annotate(n=Count('participations')).order_by('-date_creation')
    statut, type_, q = request.GET.get('statut'), request.GET.get('type'), request.GET.get('q', '').strip()
    if statut:
        qs = qs.filter(statut=statut)
    if type_:
        qs = qs.filter(type=type_)
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(participations__pseudo__icontains=q)).distinct()
    return render(request, 'gestion/parties.html', {
        'parties': _page(request, qs), 'statuts': StatutPartie.choices, 'types': TypePartie.choices,
        'section': 'parties'})


@staff
def partie(request, code):
    p = get_object_or_404(Partie, code=code)
    return render(request, 'gestion/partie.html', {
        'p': p, 'participations': p.participations.select_related('profil'),
        'evenements': p.evenements.exclude(type='journal'), 'journal': p.evenements.filter(type='journal').first(),
        'transactions': p.transactions.select_related('profil'), 'section': 'parties'})


@staff
@require_POST
def partie_action(request, code):
    p = get_object_or_404(Partie, code=code)
    action = request.POST.get('action')
    motif = request.POST.get('motif', '').strip() or 'Décision administrateur'
    if action == 'annuler':
        jeu_services.annuler_partie(p, motif, auteur=request.user)
        messages.success(request, 'Partie annulée, mises remboursées.')
    elif action == 'vainqueur':
        jeu_services.terminer_partie(p, int(request.POST['siege']), {'source': 'administrateur', 'motif': motif},
                                     auteur=request.user)
        messages.success(request, 'Vainqueur déclaré et gains versés.')
    elif action == 'litige':
        jeu_services.mettre_en_litige(p, motif, auteur=request.user)
        messages.success(request, 'Partie marquée à vérifier.')
    return redirect('gestion:partie', code=code)


@staff
def joueurs(request):
    qs = Profil.objects.select_related('user', 'wallet').annotate(n_parties=Count('participations')).order_by('-date_creation')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(pseudo__icontains=q) | Q(user__username__icontains=q) | Q(nom__icontains=q) |
                       Q(prenom__icontains=q) | Q(code__iexact=q))
    if request.GET.get('filtre') == 'bloques':
        qs = qs.filter(bloque=True)
    if request.GET.get('filtre') == 'pause':
        qs = qs.filter(auto_exclu_jusqua__gt=timezone.now())
    return render(request, 'gestion/joueurs.html', {'joueurs': _page(request, qs), 'section': 'joueurs'})


@staff
def joueur(request, pk):
    p = get_object_or_404(Profil, pk=pk)
    parts = p.participations.select_related('partie')[:30]
    return render(request, 'gestion/joueur.html', {
        'j': p, 'pf': p.portefeuille, 'transactions': p.transactions.all()[:50], 'participations': parts,
        'demandes': p.demandes.all()[:20], 'ajustement_form': AjustementForm(), 'blocage_form': BlocageForm(),
        'victoires': p.participations.filter(statut='GAGNANT').count(), 'filleuls': p.filleuls.all()[:20],
        'section': 'joueurs'})


@staff
@require_POST
def joueur_action(request, pk):
    p = get_object_or_404(Profil, pk=pk)
    action = request.POST.get('action')
    if action == 'bloquer':
        form = BlocageForm(request.POST)
        form.is_valid()
        p.bloque, p.motif_blocage = True, form.cleaned_data.get('motif', '')
        p.save(update_fields=['bloque', 'motif_blocage'])
        messages.success(request, 'Compte bloqué.')
    elif action == 'debloquer':
        p.bloque, p.motif_blocage = False, ''
        p.save(update_fields=['bloque', 'motif_blocage'])
        messages.success(request, 'Compte débloqué.')
    elif action == 'lever_pause':
        p.auto_exclu_jusqua = None
        p.save(update_fields=['auto_exclu_jusqua'])
        messages.success(request, 'Pause levée.')
    elif action == 'ajuster':
        form = AjustementForm(request.POST)
        if form.is_valid():
            try:
                with db_transaction.atomic():
                    wallet.mouvement(p, form.cleaned_data['devise'], form.cleaned_data['montant'],
                                     TypeTransaction.AJUSTEMENT, form.cleaned_data['motif'], auteur=request.user)
                messages.success(request, 'Solde ajusté.')
            except wallet.SoldeInsuffisant as e:
                messages.error(request, str(e))
        else:
            messages.error(request, 'Ajustement invalide.')
    return redirect('gestion:joueur', pk=pk)


def _transactions_filtrees(request):
    qs = Transaction.objects.select_related('profil', 'partie', 'auteur')
    if request.GET.get('type'):
        qs = qs.filter(type=request.GET['type'])
    if request.GET.get('devise'):
        qs = qs.filter(devise=request.GET['devise'])
    if request.GET.get('du'):
        qs = qs.filter(date_creation__date__gte=request.GET['du'])
    if request.GET.get('au'):
        qs = qs.filter(date_creation__date__lte=request.GET['au'])
    if request.GET.get('q'):
        q = request.GET['q'].strip()
        qs = qs.filter(Q(code__icontains=q) | Q(profil__pseudo__icontains=q) | Q(partie__code__icontains=q))
    return qs


@staff
def transactions(request):
    qs = _transactions_filtrees(request)
    if request.GET.get('export') == 'csv':
        rep = HttpResponse(content_type='text/csv; charset=utf-8')
        rep['Content-Disposition'] = 'attachment; filename="transactions.csv"'
        rep.write('﻿')
        w = csv.writer(rep, delimiter=';')
        w.writerow(['date', 'code', 'joueur', 'type', 'devise', 'montant', 'solde_apres', 'partie', 'description'])
        for t in qs.iterator():
            w.writerow([timezone.localtime(t.date_creation).strftime('%d/%m/%Y %H:%M'), t.code,
                        t.profil.pseudo if t.profil else 'PLATEFORME', t.get_type_display(), t.devise, t.montant,
                        t.solde_apres if t.solde_apres is not None else '', t.partie.code if t.partie else '',
                        t.description])
        return rep
    return render(request, 'gestion/transactions.html', {
        'transactions': _page(request, qs, 50), 'types': TypeTransaction.choices, 'devises': Devise.choices,
        'section': 'transactions'})


@staff
def paiements(request):
    attente = DemandePaiement.objects.filter(statut=StatutDemande.EN_ATTENTE).select_related('profil')
    historique = DemandePaiement.objects.exclude(statut=StatutDemande.EN_ATTENTE).select_related('profil', 'traitee_par')
    return render(request, 'gestion/paiements.html', {
        'depots': attente.filter(type=DemandePaiement.DEPOT), 'retraits': attente.filter(type=DemandePaiement.RETRAIT),
        'historique': _page(request, historique), 'form': TraitementForm(), 'section': 'paiements'})


@staff
@require_POST
def paiement_action(request, pk):
    d = get_object_or_404(DemandePaiement, pk=pk)
    form = TraitementForm(request.POST)
    form.is_valid()
    ref, com = form.cleaned_data.get('reference_externe', ''), form.cleaned_data.get('commentaire', '')
    action = request.POST.get('action')
    if action == 'valider':
        if d.type == DemandePaiement.DEPOT:
            wallet.valider_depot(d, auteur=request.user, reference_externe=ref)
            messages.success(request, f'Dépôt {d.reference} validé : joueur crédité.')
        else:
            wallet.valider_retrait(d, auteur=request.user, reference_externe=ref)
            messages.success(request, f'Retrait {d.reference} marqué comme payé.')
    elif action == 'rejeter':
        wallet.rejeter_demande(d, auteur=request.user, commentaire=com or 'Rejeté par un administrateur')
        messages.success(request, f'Demande {d.reference} rejetée' +
                         (' : montant rendu au joueur.' if d.type == DemandePaiement.RETRAIT else '.'))
    return redirect('gestion:paiements')


@staff
def notifications(request):
    """Diffusion d'une notification à un groupe de joueurs + état des canaux (push, SMS)."""
    from datetime import timedelta

    from django.conf import settings as reglages
    from django.contrib.auth.models import User

    from alertes import push
    from alertes.models import Diffusion, Notification, PushDevice
    from player import jeko
    from player.models import SmsEnvoi
    from player.sms import provider

    from .forms import DiffusionForm
    config = Config.get()
    if request.method == 'POST':
        form = DiffusionForm(request.POST)
        if form.is_valid():
            cible = form.cleaned_data['cible']
            il_y_a_7j = timezone.now() - timedelta(days=7)
            users = User.objects.filter(is_active=True, is_staff=False, profil__isnull=False, profil__bloque=False)
            if cible == 'actifs':
                users = users.filter(last_login__gte=il_y_a_7j)
            elif cible == 'inactifs':
                users = users.filter(Q(last_login__lt=il_y_a_7j) | Q(last_login__isnull=True))
            elif cible == 'jamais':
                users = users.filter(profil__participations__isnull=True)
            # Jeu responsable : jamais de relance vers un joueur en pause de jeu.
            users = users.exclude(profil__auto_exclu_jusqua__gt=timezone.now()).distinct()
            if cible == 'inactifs' and config.mode_argent_reel:
                messages.error(request, "En mode argent réel, pas de relance des joueurs inactifs (jeu responsable).")
                return redirect('gestion:notifications')
            liste = list(users)
            n = push.notify(liste, form.cleaned_data['titre'], form.cleaned_data['message'],
                            url=form.cleaned_data['lien'] or '/', kind='annonce')
            Diffusion.objects.create(cible=cible, title=form.cleaned_data['titre'], body=form.cleaned_data['message'],
                                     url=form.cleaned_data['lien'] or '/', destinataires=n, auteur=request.user)
            messages.success(request, f'Notification envoyée à {n} joueur(s).')
            return redirect('gestion:notifications')
    else:
        form = DiffusionForm()
    il_y_a_30j = timezone.now() - timedelta(days=30)
    return render(request, 'gestion/notifications.html', {
        'section': 'notifications', 'form': form,
        'diffusions': Diffusion.objects.select_related('auteur')[:20],
        'canaux': {
            'webpush': push.webpush_configured(), 'fcm': push.fcm_configured(),
            'appareils': PushDevice.objects.filter(active=True).count(),
            'joueurs_abonnes': PushDevice.objects.filter(active=True).values('user').distinct().count(),
            'notifs_30j': Notification.objects.filter(created_at__gte=il_y_a_30j).count(),
            'lues_30j': Notification.objects.filter(created_at__gte=il_y_a_30j, read_at__isnull=False).count(),
            'sms': provider(), 'sms_30j': SmsEnvoi.objects.filter(created_at__gte=il_y_a_30j).count(),
            'sms_echecs_30j': SmsEnvoi.objects.filter(created_at__gte=il_y_a_30j, status='failed').count(),
            'jeko': jeko.actif(), 'jeko_webhook': bool(reglages.JEKO_WEBHOOK_SECRET),
            'fournisseur': {'manuel': 'Manuel (validation par l\'équipe)', 'jeko': 'Jèko',
                            'cinetpay': 'CinetPay'}.get(config.fournisseur_paiement, config.fournisseur_paiement),
        },
    })


@staff
def fidelite(request):
    """Défi du jour (classement, historique) et suivi des séries et missions."""
    from datetime import timedelta

    from django.db.models import Count, Max

    from engagement import services as eng
    from engagement.models import Defi, MissionJour, Serie
    if request.method == 'POST' and request.POST.get('action') == 'cloturer':
        d = get_object_or_404(Defi, pk=request.POST.get('defi'))
        eng.cloturer(d)
        messages.success(request, f'{d} clôturé : classement figé et gains versés.')
        return redirect('gestion:fidelite')
    aujourdhui = timezone.localdate()
    d = eng.defi_du_jour()
    il_y_a_7j = aujourdhui - timedelta(days=7)
    historique = (Defi.objects.annotate(nb_essais=Count('essais_joues'),
                                        nb_joueurs=Count('essais_joues__profil', distinct=True),
                                        meilleur=Max('essais_joues__score'))[:30])
    return render(request, 'gestion/fidelite.html', {
        'section': 'fidelite', 'defi': d, 'etat': eng.etat_defi(d),
        'classement': eng.classement(d, 50) if d else [], 'historique': historique,
        'fidelite_active': eng.fidelite_active(),
        'stats': {
            'series_actives': Serie.objects.filter(dernier_jour__gte=aujourdhui - timedelta(days=1)).count(),
            'record': Serie.objects.aggregate(m=Max('record'))['m'] or 0,
            'series_7': Serie.objects.filter(actuelle__gte=7, dernier_jour__gte=aujourdhui - timedelta(days=1)).count(),
            'missions_7j': MissionJour.objects.filter(date__gte=il_y_a_7j).count(),
            'missions_reussies_7j': MissionJour.objects.filter(date__gte=il_y_a_7j, terminee_le__isnull=False).count(),
        },
    })

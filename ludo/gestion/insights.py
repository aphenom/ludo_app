"""Indicateurs de pilotage de l'activité."""
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from core.models import Devise, TypePartie
from jeu.models import Participation, Partie, StatutPartie
from player.models import DemandePaiement, Portefeuille, Profil, StatutDemande, Transaction, TypeTransaction


def _somme(qs, champ='montant'):
    return qs.aggregate(s=Sum(champ))['s'] or 0


def periode(jours):
    fin = timezone.now()
    return fin - timedelta(days=jours), fin


def joueurs(debut, fin):
    maintenant = timezone.now()
    actifs = lambda j: Profil.objects.filter(  # noqa: E731
        participations__partie__date_creation__gte=maintenant - timedelta(days=j)).distinct().count()
    # Rétention J7 : inscrits il y a 7 à 14 jours, ayant joué au moins 7 jours après leur inscription.
    cohorte = Profil.objects.filter(date_creation__gte=maintenant - timedelta(days=14),
                                    date_creation__lt=maintenant - timedelta(days=7))
    n_cohorte = cohorte.count()
    retenus = 0
    for p in cohorte.only('id', 'date_creation'):
        if Participation.objects.filter(profil=p, partie__date_creation__gte=p.date_creation + timedelta(days=7)).exists():
            retenus += 1
    ont_joue = Profil.objects.filter(participations__isnull=False).distinct().count()
    total = Profil.objects.count()
    return {
        'total': total,
        'nouveaux': Profil.objects.filter(date_creation__gte=debut, date_creation__lt=fin).count(),
        'actifs_1': actifs(1), 'actifs_7': actifs(7), 'actifs_30': actifs(30),
        'conversion': (ont_joue / total * 100) if total else 0,
        'retention_j7': (retenus / n_cohorte * 100) if n_cohorte else None, 'cohorte_j7': n_cohorte,
        'bloques': Profil.objects.filter(bloque=True).count(),
        'en_pause': Profil.objects.filter(auto_exclu_jusqua__gt=maintenant).count(),
        'parrainages': Profil.objects.filter(invite_par__isnull=False, date_creation__gte=debut).count(),
    }


def parties(debut, fin):
    qs = Partie.objects.filter(date_creation__gte=debut, date_creation__lt=fin)
    par_type = {t.value: {'label': t.label, 'total': 0, 'terminees': 0, 'annulees': 0} for t in TypePartie}
    for ligne in qs.values('type', 'statut').annotate(n=Count('id')):
        d = par_type[ligne['type']]
        d['total'] += ligne['n']
        if ligne['statut'] == StatutPartie.TERMINEE:
            d['terminees'] += ligne['n']
        if ligne['statut'] == StatutPartie.ANNULEE:
            d['annulees'] += ligne['n']
    multi = qs.exclude(type=TypePartie.BOT)
    n_multi = multi.count()
    remplies = multi.filter(date_demarrage__isnull=False).count()
    bot_fini = qs.filter(type=TypePartie.BOT, statut=StatutPartie.TERMINEE)
    n_bot = bot_fini.count()
    bot_gagne = bot_fini.filter(vainqueur__est_bot=True).count()
    terminees = qs.filter(statut=StatutPartie.TERMINEE)
    taille = dict(multi.values_list('nombre_joueurs').annotate(n=Count('id')))
    return {
        'total': qs.count(),
        'par_type': list(par_type.values()),
        'en_attente': Partie.objects.filter(statut=StatutPartie.ATTENTE).count(),
        'en_cours': Partie.objects.filter(statut=StatutPartie.EN_COURS).count(),
        'litiges': Partie.objects.filter(statut=StatutPartie.LITIGE).count(),
        'taux_remplissage': (remplies / n_multi * 100) if n_multi else None,
        'bot_parties': n_bot, 'bot_taux_victoire': (bot_gagne / n_bot * 100) if n_bot else None,
        'duree_moyenne': terminees.aggregate(a=Avg('duree_s'))['a'] or 0,
        'coups_moyens': terminees.aggregate(a=Avg('nb_coups'))['a'] or 0,
        'mise_moyenne': qs.aggregate(a=Avg('mise'))['a'] or 0,
        'taille': {n: taille.get(n, 0) for n in (2, 3, 4)},
    }


def finances(debut, fin, devise):
    t = Transaction.objects.filter(devise=devise, date_creation__gte=debut, date_creation__lt=fin)
    mises = -_somme(t.filter(type=TypeTransaction.MISE))
    rembourse = _somme(t.filter(type=TypeTransaction.REMBOURSEMENT))
    gains = _somme(t.filter(type=TypeTransaction.GAIN))
    commission = _somme(t.filter(type=TypeTransaction.COMMISSION))
    resultat_bot = _somme(t.filter(type=TypeTransaction.RESULTAT_BOT))
    bonus = _somme(t.filter(type=TypeTransaction.BONUS))
    champ = Portefeuille.champ(devise)
    d = DemandePaiement.objects.filter(date_creation__gte=debut, date_creation__lt=fin)
    depots = _somme(d.filter(type=DemandePaiement.DEPOT, statut=StatutDemande.VALIDEE))
    retraits = _somme(d.filter(type=DemandePaiement.RETRAIT, statut=StatutDemande.VALIDEE))
    return {
        'devise': devise,
        'mises': mises - rembourse, 'gains': gains, 'commission': commission, 'resultat_bot': resultat_bot,
        'resultat': commission + resultat_bot, 'bonus': bonus,
        'marge': ((commission + resultat_bot) / (mises - rembourse) * 100) if mises - rembourse else None,
        'depots': depots, 'retraits': retraits,
        'retraits_attente': _somme(DemandePaiement.objects.filter(type=DemandePaiement.RETRAIT, statut=StatutDemande.EN_ATTENTE)),
        'depots_attente': DemandePaiement.objects.filter(type=DemandePaiement.DEPOT, statut=StatutDemande.EN_ATTENTE).count(),
        'soldes_joueurs': Portefeuille.objects.aggregate(s=Sum(champ))['s'] or 0,
        'mises_en_jeu': mises_en_jeu(devise),
    }


def mises_en_jeu(devise):
    """Argent des joueurs immobilisé dans des parties non réglées."""
    total = 0
    for p in Partie.objects.filter(devise=devise, statut__in=[StatutPartie.ATTENTE, StatutPartie.EN_COURS,
                                                               StatutPartie.LITIGE]).annotate(
            n=Count('participations', filter=Q(participations__est_bot=False))):
        total += p.mise * p.n
    return total


def series(jours, devise):
    debut = timezone.now() - timedelta(days=jours - 1)
    debut = debut.replace(hour=0, minute=0, second=0, microsecond=0)
    jours_liste = [(debut + timedelta(days=i)).date() for i in range(jours)]

    def par_jour(qs, champ_date, agg):
        return {r['j']: r['v'] for r in qs.annotate(j=TruncDate(champ_date)).values('j').annotate(v=agg)}

    p = par_jour(Partie.objects.filter(date_creation__gte=debut), 'date_creation', Count('id'))
    i = par_jour(Profil.objects.filter(date_creation__gte=debut), 'date_creation', Count('id'))
    t = Transaction.objects.filter(devise=devise, date_creation__gte=debut)
    m = par_jour(t.filter(type=TypeTransaction.MISE), 'date_creation', Sum('montant'))
    r = par_jour(t.filter(type__in=[TypeTransaction.COMMISSION, TypeTransaction.RESULTAT_BOT]), 'date_creation', Sum('montant'))
    return {
        'labels': [j.strftime('%d/%m') for j in jours_liste],
        'parties': [p.get(j, 0) for j in jours_liste],
        'inscriptions': [i.get(j, 0) for j in jours_liste],
        'mises': [-(m.get(j) or 0) for j in jours_liste],
        'resultat': [r.get(j) or 0 for j in jours_liste],
    }


def heures_de_pointe(debut):
    c = Counter(timezone.localtime(d).hour for d in
                Partie.objects.filter(date_creation__gte=debut).values_list('date_creation', flat=True))
    return [c.get(h, 0) for h in range(24)]


def top_joueurs(debut, devise, n=10):
    lignes = list(Transaction.objects.filter(devise=devise, date_creation__gte=debut, profil__isnull=False)
                  .values('profil')
                  .annotate(mise=Sum('montant', filter=Q(type=TypeTransaction.MISE)),
                            rembourse=Sum('montant', filter=Q(type=TypeTransaction.REMBOURSEMENT)),
                            gain=Sum('montant', filter=Q(type=TypeTransaction.GAIN)))
                  .order_by('mise')[:n])
    profils = Profil.objects.in_bulk([l['profil'] for l in lignes])
    resultat = []
    for l in lignes:
        mise = -(l['mise'] or 0) - (l['rembourse'] or 0)
        if mise <= 0:
            continue
        resultat.append({'profil': profils[l['profil']], 'mise': mise, 'gain': l['gain'] or 0,
                         'net': (l['gain'] or 0) - mise,
                         'parties': Participation.objects.filter(profil_id=l['profil'],
                                                                 partie__date_creation__gte=debut).count()})
    return resultat


def alertes_collusion(debut, min_parties=5, seuil=0.8):
    """Groupes de joueurs qui jouent souvent ensemble avec presque toujours le même gagnant."""
    groupes = defaultdict(list)
    for partie in (Partie.objects.filter(statut=StatutPartie.TERMINEE, date_creation__gte=debut)
                   .exclude(type=TypePartie.BOT).prefetch_related('participations')):
        ids = tuple(sorted(p.profil_id for p in partie.participations.all()))
        groupes[ids].append(partie.vainqueur.profil_id if partie.vainqueur else None)
    alertes = []
    for ids, gagnants in groupes.items():
        if len(gagnants) < min_parties:
            continue
        gagnant, n = Counter(gagnants).most_common(1)[0]
        if n / len(gagnants) >= seuil:
            profils = {p.id: p for p in Profil.objects.filter(id__in=ids)}
            alertes.append({'joueurs': [profils[i] for i in ids if i in profils], 'parties': len(gagnants),
                            'gagnant': profils.get(gagnant), 'taux': n / len(gagnants) * 100})
    return sorted(alertes, key=lambda a: -a['parties'])


def alertes_auto(debut, seuil=0.5):
    """Joueurs dont plus de la moitié des coups ont été joués automatiquement (absents)."""
    return (Participation.objects.filter(partie__date_creation__gte=debut, partie__statut=StatutPartie.TERMINEE,
                                         est_bot=False, coups_auto__gt=10)
            .select_related('profil', 'partie').order_by('-coups_auto')[:10])


def tableau_de_bord(jours=30):
    debut, fin = periode(jours)
    from core.models import Config
    config = Config.get()
    devise = Devise.REEL if config.mode_argent_reel else Devise.JETON
    return {
        'jours': jours, 'devise': devise,
        'joueurs': joueurs(debut, fin),
        'parties': parties(debut, fin),
        'finances': finances(debut, fin, devise),
        'finances_autre': finances(debut, fin, Devise.JETON if devise == Devise.REEL else Devise.REEL),
        'series': series(min(jours, 60), devise),
        'heures': heures_de_pointe(debut),
        'top': top_joueurs(debut, devise),
        'collusion': alertes_collusion(debut),
        'absents': alertes_auto(debut),
    }

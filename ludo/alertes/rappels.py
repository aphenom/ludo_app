"""Rappels automatiques, au plus un par joueur et par jour, entre 9 h et 21 h.

- Partie en attente : la partie que le joueur a créée attend encore des joueurs et expire bientôt
  (utile dans tous les modes : sinon sa mise reste bloquée jusqu'au remboursement).
- Bonus du jour : en mode jetons uniquement, quand le bonus quotidien est disponible.

Garde-fous (jeu responsable) : aucun rappel « reviens jouer » en mode argent réel, aucun
rappel pendant une pause de jeu ou à un compte bloqué, arrêt automatique après 3 rappels
ignorés de suite, et chaque joueur peut couper les rappels dans son centre de notifications.
"""
from datetime import timedelta

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from core.models import Config

from .models import Rappel
from .push import notify

HEURE_MIN, HEURE_MAX = 9, 21
IGNORES_MAX = 3


def _eligible(user, aujourdhui):
    profil = getattr(user, 'profil', None)
    if profil is None or profil.bloque:
        return None
    if profil.auto_exclu_jusqua and profil.auto_exclu_jusqua > timezone.now():
        return None
    r, _ = Rappel.objects.get_or_create(user=user)
    if not r.actif or r.dernier_envoi == aujourdhui:
        return None
    # Revenu depuis le dernier rappel ? On remet le compteur à zéro.
    if r.dernier_envoi and user.last_login and timezone.localtime(user.last_login).date() >= r.dernier_envoi:
        r.ignores_de_suite = 0
    if r.ignores_de_suite >= IGNORES_MAX:
        return None
    return r


def _envoye(r, aujourdhui):
    r.dernier_envoi = aujourdhui
    r.ignores_de_suite += 1
    r.save(update_fields=['dernier_envoi', 'ignores_de_suite'])


def envoyer_rappels(maintenant=None):
    from jeu.models import Partie, StatutPartie
    from player.services import bonus_quotidien_disponible
    maintenant = maintenant or timezone.now()
    local = timezone.localtime(maintenant)
    bilan = {'partie_en_attente': 0, 'bonus_du_jour': 0}
    from engagement.services import tache_defi
    bilan.update(tache_defi(maintenant))  # ouverture / clôture du défi du jour (avant le filtre horaire)
    if not HEURE_MIN <= local.hour < HEURE_MAX:
        bilan['hors_horaires'] = True
        return bilan
    aujourdhui = local.date()
    config = Config.get()

    # 1. Parties créées qui attendent encore des joueurs et expirent dans moins de 10 minutes
    bientot = Partie.objects.filter(statut=StatutPartie.ATTENTE, expire_le__gt=maintenant,
                                    expire_le__lte=maintenant + timedelta(minutes=10)
                                    ).exclude(type='BOT').select_related('createur__user')
    for p in bientot:
        user = p.createur.user if p.createur else None
        r = user and _eligible(user, aujourdhui)
        if not r:
            continue
        reste = p.nombre_joueurs - p.places_prises
        notify([user], 'Ta partie attend encore', f"Il manque {reste} joueur{'s' if reste > 1 else ''}. "
               'Partage le lien, sinon elle sera annulée et ta mise remboursée.',
               url=reverse('jeu:salle', args=[p.code]), kind='rappel')
        _envoye(r, aujourdhui)
        bilan['partie_en_attente'] += 1

    # 2. Bonus du jour (mode jetons seulement)
    if not config.mode_argent_reel and config.jetons_quotidiens:
        recents = User.objects.filter(is_active=True, profil__isnull=False,
                                      last_login__gte=maintenant - timedelta(days=30)).select_related('profil')
        for user in recents:
            if not bonus_quotidien_disponible(user.profil):
                continue
            r = _eligible(user, aujourdhui)
            if not r:
                continue
            notify([user], 'Ton bonus du jour est prêt',
                   f'{config.jetons_quotidiens} jetons t\'attendent. Un tour de plateau ?',
                   url=reverse('player:portefeuille'), kind='rappel')
            _envoye(r, aujourdhui)
            bilan['bonus_du_jour'] += 1
    return bilan

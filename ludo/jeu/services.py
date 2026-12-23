"""Cycle de vie d'une partie et mouvements d'argent associés."""
import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError
from django.db import transaction as db_transaction
from django.urls import reverse
from django.utils import timezone

from alertes import evenements
from core.models import Config, Devise, PalierMise, TypePartie
from core.identite import theme, theme_personnalise
from core.pays import monnaie
from core.signing import creer_jeton
from player.models import Profil, TypeTransaction
from player.services import (OperationRefusee, SoldeInsuffisant, ecriture_plateforme,
                             mouvement, verser_bonus_parrainage)

from .models import COULEURS, EvenementPartie, Participation, Partie, StatutParticipation, StatutPartie

log = logging.getLogger('betludo')



def nom_bot():
    return Config.get().nom_bot or 'Ludobot'


def mises_proposees(pour_bot):
    config = Config.get()
    qs = PalierMise.objects.filter(actif=True, montant__gte=config.mise_min, montant__lte=config.mise_max)
    qs = qs.filter(pour_bot=True) if pour_bot else qs.filter(pour_multijoueur=True)
    return list(qs.values_list('montant', flat=True))


def verifier_joueur(profil):
    if profil.bloque:
        raise OperationRefusee('Votre compte est bloqué. Contactez le support.')
    if profil.auto_exclu_jusqua and profil.auto_exclu_jusqua > timezone.now():
        raise OperationRefusee("Vous êtes en pause de jeu jusqu'au "
                               f"{timezone.localtime(profil.auto_exclu_jusqua):%d/%m/%Y %H:%M}.")


def verifier_mise(mise, pour_bot):
    config = Config.get()
    if mise < config.mise_min or mise > config.mise_max:
        raise OperationRefusee(f'La mise doit être comprise entre {config.mise_min} et {config.mise_max}.')
    if not config.mise_libre and mise not in mises_proposees(pour_bot):
        raise OperationRefusee("Ce montant de mise n'est pas proposé.")


def _log(partie, type_, donnees=None, auteur=None):
    EvenementPartie.objects.create(partie=partie, type=type_, donnees=donnees or {}, auteur=auteur)


def _reattribuer_sieges(partie):
    couleurs = COULEURS[partie.nombre_joueurs]
    parts = list(partie.participations.order_by('date_inscription', 'id'))
    # Deux passes pour ne pas heurter la contrainte d'unicité (partie, siège).
    for i, p in enumerate(parts):
        Participation.objects.filter(pk=p.pk).update(siege=100 + i)
    for i, p in enumerate(parts):
        Participation.objects.filter(pk=p.pk).update(siege=i, couleur=couleurs[i])


def _demarrer(partie):
    total = partie.mise * partie.nombre_joueurs
    if partie.est_bot:
        partie.cagnotte = partie.mise
        partie.commission = 0
        partie.gain_vainqueur = int(partie.mise * partie.multiplicateur_bot)
    else:
        partie.cagnotte = total
        partie.commission = int(total * partie.taux_commission / 100)
        partie.gain_vainqueur = total - partie.commission
    partie.statut = StatutPartie.EN_COURS
    partie.date_demarrage = timezone.now()
    partie.save()
    _log(partie, 'demarrage', {'cagnotte': partie.cagnotte, 'gain': partie.gain_vainqueur})


def creer_partie(profil, type_partie, mise, nombre_joueurs=2):
    config = Config.get()
    verifier_joueur(profil)
    if not config.type_actif(type_partie):
        raise OperationRefusee("Ce type de partie n'est pas disponible pour le moment.")
    if type_partie == TypePartie.BOT:
        nombre_joueurs = 2
    if nombre_joueurs not in COULEURS:
        raise OperationRefusee('Nombre de joueurs invalide (2 à 4).')
    verifier_mise(mise, type_partie == TypePartie.BOT)
    devise = config.devise
    with db_transaction.atomic():
        partie = Partie.objects.create(
            type=type_partie, devise=devise, nombre_joueurs=nombre_joueurs, mise=mise,
            taux_commission=0 if type_partie == TypePartie.BOT else config.taux_commission,
            multiplicateur_bot=config.multiplicateur_bot if type_partie == TypePartie.BOT else 0,
            createur=profil, delai_tour=config.delai_tour, rejouer_sur_six=config.rejouer_sur_six,
            sortie_sur_un=config.sortie_sur_un, barrages=config.barrages,
            expire_le=timezone.now() + timedelta(minutes=config.delai_attente_min))
        Participation.objects.create(partie=partie, profil=profil, pseudo=profil.pseudo, siege=0,
                                     couleur=COULEURS[nombre_joueurs][0])
        mouvement(profil, devise, -mise, TypeTransaction.MISE, f'Mise partie {partie.code}', partie=partie)
        _log(partie, 'creation', {'par': profil.pseudo})
        if type_partie == TypePartie.BOT:
            Participation.objects.create(partie=partie, profil=None, est_bot=True, pseudo=nom_bot(), siege=1,
                                         couleur=COULEURS[2][1])
            _demarrer(partie)
    return partie


def creer_partie_defi(profil):
    """Partie gratuite contre l'ordinateur pour le défi du jour (aucune mise, aucun gain)."""
    config = Config.get()
    verifier_joueur(profil)
    with db_transaction.atomic():
        partie = Partie.objects.create(
            type=TypePartie.BOT, devise='JETON', nombre_joueurs=2, mise=0, taux_commission=0, multiplicateur_bot=0,
            createur=profil, delai_tour=config.delai_tour, rejouer_sur_six=config.rejouer_sur_six,
            sortie_sur_un=config.sortie_sur_un, barrages=config.barrages, defi=True)
        Participation.objects.create(partie=partie, profil=profil, pseudo=profil.pseudo, siege=0,
                                     couleur=COULEURS[2][0])
        Participation.objects.create(partie=partie, profil=None, est_bot=True, pseudo=nom_bot(), siege=1,
                                     couleur=COULEURS[2][1])
        _log(partie, 'creation', {'par': profil.pseudo, 'defi': True})
        _demarrer(partie)
    return partie


def rejoindre_partie(profil, code):
    verifier_joueur(profil)
    partie = Partie.objects.get(code=code)
    if partie.expiree:
        annuler_partie(partie, "Délai d'attente dépassé")
        raise OperationRefusee("Cette partie a expiré : les mises ont été remboursées.")
    with db_transaction.atomic():
        partie = Partie.objects.select_for_update().get(code=code)
        if partie.est_bot:
            raise OperationRefusee('Cette partie est privée.')
        if partie.participations.filter(profil=profil).exists():
            return partie
        if partie.statut != StatutPartie.ATTENTE:
            raise OperationRefusee('Cette partie a déjà commencé ou est terminée.')
        if partie.places_libres <= 0:
            raise OperationRefusee('Cette partie est complète.')
        if partie.devise != Config.get().devise:
            raise OperationRefusee("Cette partie n'est plus disponible.")
        siege = partie.places_prises
        try:
            Participation.objects.create(partie=partie, profil=profil, pseudo=profil.pseudo, siege=siege,
                                         couleur=COULEURS[partie.nombre_joueurs][siege])
        except IntegrityError:
            raise OperationRefusee('Place déjà prise, réessayez.')
        mouvement(profil, partie.devise, -partie.mise, TypeTransaction.MISE, f'Mise partie {partie.code}',
                  partie=partie)
        _log(partie, 'inscription', {'joueur': profil.pseudo})
        if partie.places_prises >= partie.nombre_joueurs:
            _demarrer(partie)
        evenements.joueur_rejoint(partie, profil)
    return partie


def quitter_partie(profil, code):
    """Un joueur quitte une partie qui n'a pas encore démarré : sa mise lui est rendue."""
    with db_transaction.atomic():
        partie = Partie.objects.select_for_update().get(code=code)
        if partie.statut != StatutPartie.ATTENTE:
            raise OperationRefusee('La partie a déjà commencé : impossible de la quitter.')
        part = partie.participations.filter(profil=profil).first()
        if not part:
            return partie
        mouvement(profil, partie.devise, partie.mise, TypeTransaction.REMBOURSEMENT,
                  f'Sortie de la partie {partie.code}', partie=partie)
        part.delete()
        _log(partie, 'sortie', {'joueur': profil.pseudo})
        if not partie.participations.exists():
            partie.statut = StatutPartie.ANNULEE
            partie.motif = 'Tous les joueurs sont partis'
            partie.date_fin = timezone.now()
            partie.save()
        else:
            _reattribuer_sieges(partie)
    return partie


def annuler_partie(partie, motif, auteur=None):
    """Annule une partie non terminée et rembourse toutes les mises."""
    with db_transaction.atomic():
        p = Partie.objects.select_for_update().get(pk=partie.pk)
        if p.statut in (StatutPartie.TERMINEE, StatutPartie.ANNULEE):
            return p
        for part in p.participations.filter(est_bot=False, statut=StatutParticipation.INSCRIT):
            mouvement(part.profil, p.devise, p.mise, TypeTransaction.REMBOURSEMENT,
                      f'Partie {p.code} annulée', partie=p, auteur=auteur)
            part.statut = StatutParticipation.REMBOURSE
            part.save(update_fields=['statut'])
        p.statut = StatutPartie.ANNULEE
        p.motif = motif[:255]
        p.date_fin = timezone.now()
        p.save()
        _log(p, 'annulation', {'motif': motif}, auteur)
        evenements.partie_annulee(p)
        return p


def terminer_partie(partie, siege_gagnant, infos=None, auteur=None):
    """Règle une partie : crédite le vainqueur et comptabilise le résultat de la plateforme.

    Idempotent : un second appel sur une partie terminée ne fait rien.
    """
    infos = infos or {}
    with db_transaction.atomic():
        p = Partie.objects.select_for_update().get(pk=partie.pk)
        if p.statut not in (StatutPartie.EN_COURS, StatutPartie.LITIGE):
            return p
        gagnant = p.participations.get(siege=siege_gagnant)
        for part in p.participations.all():
            part.statut = StatutParticipation.GAGNANT if part.pk == gagnant.pk else StatutParticipation.PERDANT
            auto = (infos.get('auto') or {}).get(str(part.siege))
            if auto is not None:
                part.coups_auto = int(auto)
            part.save()
        if p.mise == 0:
            pass  # partie gratuite (défi du jour) : aucun mouvement d'argent
        elif p.est_bot:
            if gagnant.est_bot:
                ecriture_plateforme(p.devise, p.mise, TypeTransaction.RESULTAT_BOT, f'Partie {p.code} gagnée par le bot', p)
            else:
                mouvement(gagnant.profil, p.devise, p.gain_vainqueur, TypeTransaction.GAIN,
                          f'Victoire partie {p.code}', partie=p, auteur=auteur)
                ecriture_plateforme(p.devise, p.mise - p.gain_vainqueur, TypeTransaction.RESULTAT_BOT,
                                    f'Partie {p.code} perdue par le bot', p)
        else:
            mouvement(gagnant.profil, p.devise, p.gain_vainqueur, TypeTransaction.GAIN,
                      f'Victoire partie {p.code}', partie=p, auteur=auteur)
            if p.commission:
                ecriture_plateforme(p.devise, p.commission, TypeTransaction.COMMISSION, f'Commission partie {p.code}', p)
        p.vainqueur = gagnant
        p.statut = StatutPartie.TERMINEE
        p.date_fin = timezone.now()
        p.nb_coups = int(infos.get('coups') or 0)
        p.duree_s = int(infos.get('duree') or (p.date_fin - (p.date_demarrage or p.date_fin)).total_seconds())
        p.save()
        _log(p, 'fin', {k: v for k, v in infos.items() if k != 'journal'}, auteur)
        if infos.get('journal'):
            _log(p, 'journal', {'coups': infos['journal']})
        evenements.partie_terminee(p)
        from engagement.services import apres_partie
        apres_partie(p, infos.get('stats') or {})
    for part in p.participations.filter(est_bot=False).select_related('profil'):
        verser_bonus_parrainage(part.profil)
    return p


def mettre_en_litige(partie, motif, auteur=None):
    with db_transaction.atomic():
        p = Partie.objects.select_for_update().get(pk=partie.pk)
        if p.statut != StatutPartie.EN_COURS:
            return p
        p.statut = StatutPartie.LITIGE
        p.motif = motif[:255]
        p.save()
        _log(p, 'litige', {'motif': motif}, auteur)
        return p


def lien_partage(partie):
    return settings.SITE_PUBLIC_URL.rstrip('/') + reverse('jeu:salle', args=[partie.code])


def url_jeu(partie, participation):
    """URL du front de jeu avec un jeton signé propre à ce joueur."""
    roster = [{'s': p.siege, 'c': p.couleur, 'n': p.pseudo, 'b': p.est_bot}
              for p in partie.participations.order_by('siege')]
    config = Config.get()
    jeton = creer_jeton({
        'p': partie.code, 's': participation.siege, 'u': participation.profil_id,
        'roster': roster, 't': partie.type, 'd': partie.delai_tour, 'r6': partie.rejouer_sur_six,
        's1': partie.sortie_sur_un, 'bar': partie.barrages,
        'gain': partie.gain_vainqueur, 'mise': partie.mise, 'df': 1 if partie.defi else 0,
        'cur': monnaie().symbole if partie.devise == Devise.REEL else 'jetons',
        'dec': monnaie().decimales if partie.devise == Devise.REEL else 0,
        # Identité visuelle : nom et couleurs de la plateforme, appliqués à l'écran de jeu
        'th': {'n': config.app_name, **({} if not theme_personnalise(config) else
                                        {k: v for k, v in theme(config).items()})},
        'ret': settings.SITE_PUBLIC_URL.rstrip('/') + reverse('jeu:resultat', args=[partie.code]),
    })
    return settings.GAME_PUBLIC_URL.rstrip('/') + '/?' + urlencode({'t': jeton})


def verifier_parties(heures_litige=3):
    """Tâche périodique : expire les parties en attente et signale les parties bloquées."""
    n_exp = n_lit = 0
    for p in Partie.objects.filter(statut=StatutPartie.ATTENTE, expire_le__lt=timezone.now()):
        annuler_partie(p, "Délai d'attente dépassé")
        n_exp += 1
    limite = timezone.now() - timedelta(hours=heures_litige)
    for p in Partie.objects.filter(statut=StatutPartie.EN_COURS, date_demarrage__lt=limite):
        mettre_en_litige(p, f'Aucun résultat reçu après {heures_litige} h')
        n_lit += 1
    return n_exp, n_lit


__all__ = ['creer_partie', 'rejoindre_partie', 'quitter_partie', 'annuler_partie', 'terminer_partie',
           'mettre_en_litige', 'url_jeu', 'lien_partage', 'verifier_parties', 'mises_proposees',
           'OperationRefusee', 'SoldeInsuffisant', 'Profil']

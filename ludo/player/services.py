"""Opérations sur les portefeuilles. Toujours appelées dans transaction.atomic()."""
import logging

from django.db import transaction as db_transaction
from django.db.models import F, Sum
from django.utils import timezone

from core.models import Config, Devise

from .models import (DemandePaiement, Portefeuille, Profil, StatutDemande,
                     Transaction, TypeTransaction)

log = logging.getLogger('betludo')


class SoldeInsuffisant(Exception):
    pass


class OperationRefusee(Exception):
    pass


def _portefeuille_verrouille(profil):
    Portefeuille.objects.get_or_create(profil=profil)
    return Portefeuille.objects.select_for_update().get(profil=profil)


def mouvement(profil, devise, montant, type_, description='', partie=None, demande=None, auteur=None,
              autoriser_negatif=False):
    """Crédite (montant > 0) ou débite (montant < 0) un joueur et écrit le grand livre."""
    if montant == 0:
        return None
    if not db_transaction.get_connection().in_atomic_block:
        raise RuntimeError('mouvement() doit être appelé dans transaction.atomic()')
    pf = _portefeuille_verrouille(profil)
    champ = Portefeuille.champ(devise)
    actuel = getattr(pf, champ)
    if montant < 0 and actuel + montant < 0 and not autoriser_negatif:
        raise SoldeInsuffisant(f'Solde insuffisant ({actuel} < {-montant}).')
    Portefeuille.objects.filter(pk=pf.pk).update(**{champ: F(champ) + montant})
    pf.refresh_from_db(fields=[champ])
    return Transaction.objects.create(
        profil=profil, type=type_, devise=devise, montant=montant, solde_apres=getattr(pf, champ),
        description=description[:255], partie=partie, demande=demande, auteur=auteur)


def ecriture_plateforme(devise, montant, type_, description='', partie=None):
    """Résultat de la plateforme (commission, résultat des parties contre l'ordinateur)."""
    return Transaction.objects.create(profil=None, type=type_, devise=devise, montant=montant,
                                      description=description[:255], partie=partie)


# --- Bonus (jetons) --------------------------------------------------------------------

def crediter_bienvenue(profil):
    config = Config.get()
    with db_transaction.atomic():
        if config.jetons_bienvenue and not profil.transactions.filter(type=TypeTransaction.BONUS,
                                                                      description__startswith='Bienvenue').exists():
            mouvement(profil, Devise.JETON, config.jetons_bienvenue, TypeTransaction.BONUS, 'Bienvenue sur la plateforme')


def bonus_quotidien_disponible(profil):
    config = Config.get()
    return bool(config.jetons_quotidiens) and profil.dernier_bonus_quotidien != timezone.localdate()


def reclamer_bonus_quotidien(profil):
    config = Config.get()
    with db_transaction.atomic():
        p = Profil.objects.select_for_update().get(pk=profil.pk)
        if not bonus_quotidien_disponible(p):
            raise OperationRefusee('Bonus du jour déjà récupéré.')
        p.dernier_bonus_quotidien = timezone.localdate()
        p.save(update_fields=['dernier_bonus_quotidien'])
        return mouvement(p, Devise.JETON, config.jetons_quotidiens, TypeTransaction.BONUS, 'Bonus quotidien')


def verser_bonus_parrainage(filleul):
    """Appelé à la première partie terminée du filleul."""
    config = Config.get()
    parrain = filleul.invite_par
    if not parrain or filleul.bonus_parrainage_verse or not config.bonus_parrainage:
        return
    with db_transaction.atomic():
        f = Profil.objects.select_for_update().get(pk=filleul.pk)
        if f.bonus_parrainage_verse:
            return
        f.bonus_parrainage_verse = True
        f.save(update_fields=['bonus_parrainage_verse'])
        mouvement(parrain, Devise.JETON, config.bonus_parrainage, TypeTransaction.BONUS,
                  f'Parrainage de {f.pseudo}')
        from alertes import evenements
        evenements.parrainage_verse(parrain, f, config.bonus_parrainage)


# --- Dépôts / retraits -----------------------------------------------------------------

def total_depose_aujourdhui(profil):
    debut = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return profil.demandes.filter(type=DemandePaiement.DEPOT, date_creation__gte=debut).exclude(
        statut__in=[StatutDemande.REJETEE, StatutDemande.ECHOUEE]).aggregate(s=Sum('montant'))['s'] or 0


def creer_depot(profil, montant, numero, operateur):
    config = Config.get()
    if not config.mode_argent_reel or not config.etat_depot:
        raise OperationRefusee('Les dépôts sont fermés.')
    if montant < config.minimum_depot:
        raise OperationRefusee(f'Dépôt minimum : {config.minimum_depot}.')
    if total_depose_aujourdhui(profil) + montant > config.plafond_depot_jour:
        raise OperationRefusee('Plafond de dépôt journalier atteint.')
    return DemandePaiement.objects.create(profil=profil, type=DemandePaiement.DEPOT, montant=montant,
                                          numero=numero, operateur=operateur,
                                          fournisseur=config.fournisseur_paiement)


def valider_depot(demande, auteur=None, reference_externe=''):
    with db_transaction.atomic():
        d = DemandePaiement.objects.select_for_update().get(pk=demande.pk)
        if d.type != DemandePaiement.DEPOT or d.statut != StatutDemande.EN_ATTENTE:
            return d
        d.statut = StatutDemande.VALIDEE
        d.traitee_par = auteur
        d.date_traitement = timezone.now()
        if reference_externe:
            d.reference_externe = reference_externe
        d.save()
        mouvement(d.profil, Devise.FCFA, d.montant, TypeTransaction.DEPOT,
                  f'Dépôt {d.get_operateur_display()} {d.reference}', demande=d, auteur=auteur)
        from alertes import evenements
        evenements.depot_valide(d)
        return d


def rejeter_demande(demande, auteur=None, commentaire='', statut=StatutDemande.REJETEE):
    with db_transaction.atomic():
        d = DemandePaiement.objects.select_for_update().get(pk=demande.pk)
        if d.statut != StatutDemande.EN_ATTENTE:
            return d
        d.statut = statut
        d.traitee_par = auteur
        d.date_traitement = timezone.now()
        d.commentaire = commentaire[:255]
        d.save()
        if d.type == DemandePaiement.RETRAIT:
            # Le montant avait été retenu à la demande : on le rend.
            mouvement(d.profil, Devise.FCFA, d.montant + d.frais, TypeTransaction.RETRAIT_ANNULE,
                      f'Retrait {d.reference} non effectué', demande=d, auteur=auteur)
        if d.type == DemandePaiement.RETRAIT or d.fournisseur == 'manuel':
            from alertes import evenements
            evenements.demande_refusee(d)
        return d


def creer_retrait(profil, montant, numero, operateur):
    config = Config.get()
    if not config.mode_argent_reel or not config.etat_retrait:
        raise OperationRefusee('Les retraits sont fermés.')
    if montant < config.minimum_retrait:
        raise OperationRefusee(f'Retrait minimum : {config.minimum_retrait}.')
    frais = int(montant * config.frais_retrait_pct / 100)
    with db_transaction.atomic():
        d = DemandePaiement.objects.create(profil=profil, type=DemandePaiement.RETRAIT, montant=montant, frais=frais,
                                           numero=numero, operateur=operateur, fournisseur='manuel')
        mouvement(profil, Devise.FCFA, -(montant + frais), TypeTransaction.RETRAIT,
                  f'Retrait {d.get_operateur_display()} {d.reference}', demande=d)
    return d


def valider_retrait(demande, auteur=None, reference_externe=''):
    """L'administrateur confirme avoir envoyé l'argent sur le numéro du joueur."""
    with db_transaction.atomic():
        d = DemandePaiement.objects.select_for_update().get(pk=demande.pk)
        if d.type != DemandePaiement.RETRAIT or d.statut != StatutDemande.EN_ATTENTE:
            return d
        d.statut = StatutDemande.VALIDEE
        d.traitee_par = auteur
        d.date_traitement = timezone.now()
        d.reference_externe = reference_externe
        d.save()
        from alertes import evenements
        evenements.retrait_paye(d)
        return d

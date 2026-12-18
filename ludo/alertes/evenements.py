"""Déclencheurs des notifications BetLudo. Toujours envoyées après validation de la
transaction en base (on_commit) : une opération annulée ne prévient personne."""
from django.db import transaction
from django.urls import reverse

from .push import notify


def _apres(fn):
    transaction.on_commit(fn)


def _montant(valeur, devise):
    from core.templatetags.betludo import montant
    return montant(valeur, devise)


def joueur_rejoint(partie, profil):
    """Prévient les autres joueurs d'une partie à plusieurs."""
    autres = [p.profil for p in partie.participations.filter(est_bot=False).exclude(profil=profil)
              .select_related('profil')]
    url = reverse('jeu:salle', args=[partie.code])
    if partie.places_prises >= partie.nombre_joueurs:
        tous = autres + [profil]
        _apres(lambda: notify(tous, 'Ta partie commence !',
                              f'{partie.nombre_joueurs} joueurs, cagnotte {_montant(partie.gain_vainqueur, partie.devise)}. '
                              'Rejoins le plateau vite : le chrono tourne.', url=url, kind='partie_debut'))
    else:
        reste = partie.nombre_joueurs - partie.places_prises
        _apres(lambda: notify(autres, f'{profil.pseudo} a rejoint ta partie',
                              f"Plus que {reste} place{'s' if reste > 1 else ''} avant le départ.", url=url,
                              kind='partie_rejoint'))


def partie_annulee(partie):
    joueurs = [p.profil for p in partie.participations.filter(est_bot=False).select_related('profil')]
    if partie.est_bot or not joueurs:
        return
    _apres(lambda: notify(joueurs, 'Partie annulée', f'{partie.motif or "Partie annulée"}. '
                          f'Ta mise de {_montant(partie.mise, partie.devise)} t\'a été rendue.',
                          url=reverse('player:portefeuille'), kind='partie_annulee'))


def partie_terminee(partie):
    """Résultat d'une partie à plusieurs (contre l'ordinateur, le joueur voit déjà l'écran de fin)."""
    if partie.est_bot or not partie.vainqueur_id:
        return
    gagnant = partie.vainqueur
    url = reverse('jeu:resultat', args=[partie.code])
    perdants = [p.profil for p in partie.participations.filter(est_bot=False).exclude(pk=gagnant.pk)
                .select_related('profil')]

    def envoyer():
        notify([gagnant.profil], 'Victoire !', f'Tu remportes {_montant(partie.gain_vainqueur, partie.devise)}. '
               'Une revanche ?', url=url, kind='partie_gagnee')
        notify(perdants, 'Partie terminée', f'{gagnant.pseudo} a gagné cette fois. Prends ta revanche !',
               url=url, kind='partie_perdue')
    _apres(envoyer)


def depot_valide(demande):
    _apres(lambda: notify([demande.profil], 'Dépôt reçu',
                          f'{_montant(demande.montant, "REEL")} ajoutés à ton solde. Bonne partie !',
                          url=reverse('player:portefeuille'), kind='depot_ok'))


def demande_refusee(demande):
    if demande.type == 'RETRAIT':
        titre, corps = 'Retrait non effectué', f'Ton retrait {demande.reference} a été annulé : le montant est revenu sur ton solde.'
    else:
        titre, corps = 'Dépôt non abouti', f'Le dépôt {demande.reference} n\'a pas abouti. Aucun montant n\'a été crédité.'
    if demande.commentaire and not demande.commentaire.startswith('Jèko'):
        corps += f' Motif : {demande.commentaire}'
    _apres(lambda: notify([demande.profil], titre, corps, url=reverse('player:portefeuille'), kind='paiement_refuse'))


def retrait_paye(demande):
    _apres(lambda: notify([demande.profil], 'Retrait envoyé',
                          f'{_montant(demande.montant, "REEL")} envoyés sur ton numéro {demande.numero}.',
                          url=reverse('player:portefeuille'), kind='retrait_ok'))


def parrainage_verse(parrain, filleul, montant):
    _apres(lambda: notify([parrain], 'Bonus de parrainage',
                          f'{filleul.pseudo} a joué sa première partie : {_montant(montant, "JETON")} pour toi !',
                          url=reverse('player:portefeuille'), kind='parrainage'))

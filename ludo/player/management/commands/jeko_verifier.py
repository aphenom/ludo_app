"""Vérifie auprès de Jèko les dépôts restés « en attente » (un paiement échoué n'envoie pas
de webhook, et un webhook peut se perdre). À lancer toutes les 10 minutes :
  */10 * * * *  python manage.py jeko_verifier
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from player import jeko
from player.models import DemandePaiement


class Command(BaseCommand):
    help = 'Met à jour les dépôts Jèko en attente (crédités, échoués ou abandonnés).'

    def handle(self, **opts):
        if not jeko.actif():
            self.stdout.write("Jèko n'est pas configuré.")
            return
        maintenant = timezone.now()
        en_cours = DemandePaiement.objects.filter(fournisseur='jeko', type=DemandePaiement.DEPOT, statut='EN_ATTENTE',
                                                  date_creation__lte=maintenant - timedelta(minutes=2))
        bilan = {'crédités': 0, 'échoués': 0, 'en cours': 0, 'abandonnés': 0, 'erreurs': 0}
        for d in en_cours.select_related('profil'):
            try:
                statut = jeko.rafraichir(d)
            except jeko.JekoError:
                bilan['erreurs'] += 1
                continue
            if statut == 'success':
                bilan['crédités'] += 1
            elif statut in jeko.STATUTS_ECHEC:
                bilan['échoués'] += 1
            elif d.date_creation < maintenant - timedelta(hours=24):
                jeko.echec(d, 'abandonné (pas de paiement en 24 h)')
                bilan['abandonnés'] += 1
            else:
                bilan['en cours'] += 1
        self.stdout.write(', '.join(f'{k} : {v}' for k, v in bilan.items()))

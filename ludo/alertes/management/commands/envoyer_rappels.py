"""Rappels quotidiens (partie en attente, bonus du jour en mode jetons). À lancer toutes les 5 minutes :
  */5 * * * *  python manage.py envoyer_rappels
"""
from django.core.management.base import BaseCommand

from alertes.rappels import envoyer_rappels


class Command(BaseCommand):
    help = 'Envoie les rappels du jour (au plus un par joueur, entre 9 h et 21 h).'

    def handle(self, **opts):
        self.stdout.write(', '.join(f'{k} : {v}' for k, v in envoyer_rappels().items()))

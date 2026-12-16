"""Envoie une notification de test à un joueur : python manage.py tester_push 0701020304"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from alertes.models import PushDevice
from alertes.push import notify
from player.forms import normaliser_telephone


class Command(BaseCommand):
    help = 'Envoie une notification de test (centre de notifications + appareils abonnés).'

    def add_arguments(self, parser):
        parser.add_argument('identifiant', help='numéro de téléphone ou nom d\'utilisateur')

    def handle(self, identifiant, **opts):
        user = User.objects.filter(username=normaliser_telephone(identifiant) or identifiant).first()
        if not user:
            raise CommandError('Utilisateur introuvable.')
        n = PushDevice.objects.filter(user=user, active=True).count()
        from django.conf import settings
        settings.PUSH_SYNC = True
        notify([user], 'Test BetLudo', 'Si tu lis ceci, les notifications fonctionnent.', url='/notifications/',
               kind='annonce')
        self.stdout.write(f'Notification créée ; {n} appareil(s) abonné(s) contacté(s).')

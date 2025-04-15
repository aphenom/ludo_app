# accounts/management/commands/seed.py
from datetime import datetime
from django.utils.timezone import make_aware
from django.utils import timezone

import json
from django.core.management.base import BaseCommand

from core.models import Config, Mise, TauxCommission

class Command(BaseCommand):
    help = 'Seed the database with initial data'

    def handle(self, *args, **kwargs):
        # Ajouter des utilisateurs
        self.stdout.write("Création des configurations de démonstration...")
        
        date_format = '%Y-%m-%d %H:%M:%S'

        taux_commissions = [
            {"taux": 25, "debut": "2024-09-24 22:07:05"},
        ]

        mises = [
            {"montant": 500, "nombre_minimum": 2, "nombre_maximum":2},
        ]

        configs = [
            {
                "app_name": "Ludo-Round", 
                "slogan": "Max tes gains avec le meilleur du ludo", 
                "gameplay_url": "http://localhost:3000", 
                "gameplay_backend_url": "http://localhost:8080", 
                "email": "contact@ludo-round.com", 
                "currency": "FCFA", 
                "contact": None, 
                "notification_api_url": None, 
                "notification_api_id": None, 
                "notification_api_key": "YmM0MjAwMzE4ZjkxYWFmMjBiNGJkZTFjYWFkZDBjYmEzOTRlMGU0YmZiODEwNGU2MWEzMDY2M2ZlMGE2MjJiNQ", 
                "transaction_api_url": None, 
                "transaction_api_id": "5874786", 
                "transaction_api_key": "1121307539667c1e026ec794.68685186", 
                "transaction_api_password": "password", 
                "minimum_retrait": 1000, 
                "minimum_depot": 500, 
            }
        ]

        for config_data in configs:
            config = Config.objects.create(
                app_name=config_data['app_name'],
                slogan=config_data['slogan'],
                gameplay_url=config_data['gameplay_url'],
                gameplay_backend_url=config_data['gameplay_backend_url'],
                email=config_data['email'],
                currency=config_data['currency'],
                contact=config_data['contact'],
                notification_api_url=config_data['notification_api_url'],
                notification_api_id=config_data['notification_api_id'],
                notification_api_key=config_data['notification_api_key'],
                transaction_api_url=config_data['transaction_api_url'],
                transaction_api_id=config_data['transaction_api_id'],
                transaction_api_key=config_data['transaction_api_key'],
                transaction_api_password=config_data['transaction_api_password'],
                minimum_retrait=config_data['minimum_retrait'],
                minimum_depot=config_data['minimum_depot'],
            )
            config.save()
            self.stdout.write(f"Config {config} créée.")

        for taux_commission_data in taux_commissions:
            taux_commission = TauxCommission.objects.create(
                taux=taux_commission_data['taux'],
                debut=make_aware(datetime.strptime(taux_commission_data['debut'], date_format)),
            )
            taux_commission.save()
            self.stdout.write(f"Taux Commission {taux_commission} créé.")

        for mise_data in mises:
            if not Mise.objects.filter(montant=mise_data['montant'], nombre_minimum=mise_data['nombre_minimum']).exists():
                mise = Mise.objects.create(
                    montant=mise_data['montant'],
                    nombre_minimum=mise_data['nombre_minimum'],
                    nombre_maximum=mise_data['nombre_maximum'],
                    date_validation=timezone.now()
                )
                mise.save()
                self.stdout.write(f"Mise {mise} créée.")
            else:
                self.stdout.write(f"Mise {mise} existe déjà.")

        self.stdout.write(self.style.SUCCESS("Seeding Ludo.Config terminé avec succès."))

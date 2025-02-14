# accounts/management/commands/seed.py
from datetime import datetime
from django.utils.timezone import make_aware

import json
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from allauth.socialaccount.models import SocialAccount 
from allauth.account.models import EmailAddress

class Command(BaseCommand):
    help = 'Seed the database with initial data'

    def handle(self, *args, **kwargs):
        # Ajouter des utilisateurs
        self.stdout.write("Création des utilisateurs de démonstration...")
        
        date_format = '%Y-%m-%d %H:%M:%S'

        users = [
            {"username": "demo1", "email": "demo1@example.com", "password": "demo123"},
            {"username": "demo2", "email": "demo2@example.com", "password": "demo123"},
            {"username": "demo3", "email": "demo3@example.com", "password": "demo123"},
            {"username": "demo4", "email": "demo4@example.com", "password": "demo123"},
            {"username": "demo5", "email": "demo5@example.com", "password": "demo123"},
            {"username": "demo6", "email": "demo6@example.com", "password": "demo123"},
            {"username": "demo7", "email": "demo7@example.com", "password": "demo123"},
            {"username": "demo8", "email": "demo8@example.com", "password": "demo123"},
            {"username": "admin", "email": "admin@example.com", "password": "12345", "is_staff": True, "is_superuser": True},
        ]

        email_adresses = [
            {"email": "demo1@example.com", "verified": 0, "primary":1},
            {"email": "demo2@example.com", "verified": 0, "primary":1},
            {"email": "demo3@example.com", "verified": 0, "primary":1},
            {"email": "demo4@example.com", "verified": 0, "primary":1},
            {"email": "demo5@example.com", "verified": 0, "primary":1},
            {"email": "demo6@example.com", "verified": 0, "primary":1},
            {"email": "demo7@example.com", "verified": 0, "primary":1},
            {"email": "demo8@example.com", "verified": 0, "primary":1},
            {"email": "admin@example.com", "verified": 1, "primary":1},
        ]

        social_accounts = [
            {"provider": "facebook", "uid": "7982187541826015", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "7982187541826015", "email": "demo1@example.com", "name": "Player 1 Demo", "first_name": "Player 1", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826015", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826015", "email": "demo2@example.com", "name": "Player 2 Demo", "first_name": "Player 2", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826014", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826014", "email": "demo3@example.com", "name": "Player 3 Demo", "first_name": "Player 3", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826013", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826013", "email": "demo4@example.com", "name": "Player 4 Demo", "first_name": "Player 4", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826012", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826012", "email": "demo5@example.com", "name": "Player 5 Demo", "first_name": "Player 5", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826011", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826011", "email": "demo6@example.com", "name": "Player 6 Demo", "first_name": "Player 6", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826010", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826010", "email": "demo7@example.com", "name": "Player 7 Demo", "first_name": "Player 7", "last_name": "Demo"}'},
            {"provider": "facebook", "uid": "6982187541826016", "last_login": "2024-09-28 20:36:12",
              "date_joined": "2024-09-26 23:09:44", "extra_data": '{"id": "6982187541826016", "email": "demo8@example.com", "name": "Player 8 Demo", "first_name": "Player 8", "last_name": "Demo"}'},
        ]

        for user_data in users:
            if not User.objects.filter(username=user_data['username']).exists():
                user = User.objects.create_user(
                    username=user_data['username'],
                    email=user_data['email'],
                    password=user_data['password'],
                )
                if 'is_staff' in user_data:
                    user.is_staff = user_data['is_staff']
                if 'is_superuser' in user_data:
                    user.is_superuser = user_data['is_superuser']
                user.save()
                self.stdout.write(f"Utilisateur {user.username} créé.")
            else:
                user = User.objects.filter(username=user_data['username']).first()
                self.stdout.write(f"Utilisateur {user_data['username']} existe déjà.")

            for email_data in email_adresses:
                if not EmailAddress.objects.filter(email=email_data['email']).exists() and email_data['email'] == user_data['email']:
                    email = EmailAddress.objects.create(
                        email=email_data['email'],
                        verified=email_data['verified'],
                        primary=email_data['primary'],
                        user=user,
                    )
                    email.save()
                    self.stdout.write(f"Email {email.email} créé.")
                else:
                    self.stdout.write(f"Email {email_data['email']} existe déjà.")

            for social_data in social_accounts:
                if not SocialAccount.objects.filter(uid=social_data['uid']).exists() and json.loads(social_data['extra_data'])["email"] == user_data['email']:
                    social_account = SocialAccount.objects.create(
                        provider=social_data['provider'],
                        uid=social_data['uid'],
                        last_login=social_data['last_login'],
                        date_joined=make_aware(datetime.strptime(social_data['date_joined'], date_format)),
                        extra_data=json.loads(social_data['extra_data']),
                        user=user,
                    )
                    social_account.save()
                    self.stdout.write(f"Compte social {social_account.uid} créé.")
                else:
                    self.stdout.write(f"Compte social {social_data['uid']} existe déjà.")


        self.stdout.write(self.style.SUCCESS("Seeding Ludo.player terminé avec succès."))

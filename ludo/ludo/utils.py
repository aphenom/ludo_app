from decimal import Decimal
import string
import random
from django.conf import settings
from django.urls import resolve
from django.utils import timezone
from django.db.models import Q, Sum

from core.models import Config, TauxCommission, TauxTransaction
from player.models import HistoriqueNotification, Participation, Profil, Transaction, Partie, Visiteur
from .my_enum import Genre, TypeTransaction

import requests
import json
from django.core.mail import send_mail

from telegram import Bot
from asgiref.sync import async_to_sync # Importez cet utilitaire

from decouple import config as env

import firebase_admin
from firebase_admin import credentials, messaging

cred = credentials.Certificate(env("FIREBASE_SERVICE_ACCOUNT_PATH"))
firebase_admin.initialize_app(cred)

    
    
def ContextConfig(request):
    
    try:  
        config = Config.objects.filter(etat_validation=True, etat_suppression=False).first()  
    except:
        config = None

    user = request.user

    try:  
        my_current_url = resolve(request.path_info).url_name 
    except:
        my_current_url = None

    code_invitation = request.session.get('code_invitation', '')

    next = request.session.get('next', '')

    minimum_depot = config.minimum_depot if config and config.minimum_depot else 100

    minimum_retrait = config.minimum_retrait if config and config.minimum_retrait else 1000

    profil = None
    complement_genre = ""
    if user.is_authenticated:
        try:
            # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
            profil = Profil.objects.get(user=user)
            if profil.genre == Genre.Feminin:
                complement_genre = "e"
        except Profil.DoesNotExist:
            print("L'utilisateur n'a pas de compte social lié à Facebook")

    total_transactions = Transaction.objects.filter(profil=profil).filter(Q((Q(type=TypeTransaction.Retrait) | Q(type=TypeTransaction.Mise)), etat_suppression=False) 
                                       | Q((Q(type=TypeTransaction.Depot) | Q(type=TypeTransaction.Gain)), etat_validation=True)).aggregate(
                                           solde=Sum('montant'), depot=Sum('depot'), mise=Sum('mise'), gain=Sum('gain'), retrait=Sum('retrait')
                                           )

    solde = total_transactions["solde"] if total_transactions and total_transactions["solde"] else 0
    total_depot = total_transactions["depot"] if total_transactions and total_transactions["depot"] else 0
    total_mise = total_transactions["mise"] if total_transactions and total_transactions["mise"] else 0
    total_gain = total_transactions["gain"] if total_transactions and total_transactions["gain"] else 0
    total_retrait = total_transactions["retrait"] if total_transactions and total_transactions["retrait"] else 0

    solde_retirable = (total_gain - total_retrait) if (total_depot - total_mise) >= 0 else ((total_gain - total_retrait) + (total_depot - total_mise))
    #total_depot = 
    
    notifications_attentes = None
    if profil:
        notifications_attentes = HistoriqueNotification.objects.filter(profil=profil, etat_lecture=False, etat_validation=True, etat_suppression=False)

    partie_encours = None
    if profil:
        partie_encours = Participation.objects.filter(profil = profil, partie__etat_fin = False, partie__etat_validation=True, partie__etat_suppression=False, etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False).first()

    siege_social = env('SIEGE_SOCIAL', 'CI')

    facebook_pixel_id = env('FACEBOOK_PIXEL_ID', '')

    google_tag_manager = env('GOOGLE_TAG_MANAGER', '')
    
    google_analytics = env('GOOGLE_ANALYTICS', '') 
    
    theme_color = env('THEME_COLOR', '') 
    
    firebase_api_key = env('FIREBASE_API_KEY', '') 
    firebase_domain = env('FIREBASE_DOMAIN', '') 
    firebase_project_id = env('FIREBASE_PROJECT_ID', '') 
    firebase_sender_id = env('FIREBASE_SENDER_ID', '') 
    firebase_app_id = env('FIREBASE_APP_ID', '') 
    firebase_storage_bucket = env('FIREBASE_STORAGE_BUCKET', '') 
    firebase_vapid_key = env('FIREBASE_VAPID_KEY', '') 

    return {
        'config' : config, 
        'profil' : profil, 
        'notifications_attentes' : notifications_attentes, 
        'complement_genre' : complement_genre, 
        'my_current_url' : my_current_url, 
        'code_invitation' : code_invitation, 
        'next' : next,
        'solde' : solde,
        'solde_retirable' : solde_retirable,
        'total_depot' : total_depot,
        'total_mise' : total_mise,
        'total_gain' : total_gain,
        'total_retrait' : total_retrait,
        'minimum_depot' : minimum_depot,
        'minimum_retrait' : minimum_retrait,
        'partie_encours' : partie_encours,
        'siege_social' : siege_social,
        'facebook_pixel_id' : facebook_pixel_id,
        'google_tag_manager' : google_tag_manager,
        'google_analytics' : google_analytics,
        'theme_color' : theme_color,
        'firebase_api_key' : firebase_api_key,
        'firebase_domain' : firebase_domain,
        'firebase_project_id' : firebase_project_id,
        'firebase_sender_id' : firebase_sender_id,
        'firebase_app_id' : firebase_app_id,
        'firebase_vapid_key' : firebase_vapid_key,
        }      
    # return {'config' : config, 'costum_parallax' : costum_parallax, 'my_current_url':my_current_url, 'notification_messages':notification_messages, 'gtag':settings.GTAG}      

def CurrentConfig():
    try:  
        return Config.objects.filter(etat_validation=True, etat_suppression=False).order_by("-pk").first()
    except:
        return None
    

def CurrentTauxCommission():
    return TauxCommission.objects.filter(etat_validation=True, etat_suppression=False).order_by("-pk").first()

def CurrentTauxTransaction():
    return TauxTransaction.objects.filter(etat_validation=True, etat_suppression=False).order_by("-pk").first()

def DetermineCagnotte(mise, nombre_participants, taux_commission):
    montant = None
    if taux_commission is None:
        taux_commission = 0
    montant = Decimal(mise*nombre_participants)*Decimal(1-(taux_commission/100))
    return round(montant)
     
def DetermineCommission(mise, nombre_participants, taux_commission):
    montant = None
    if taux_commission is None:
        taux_commission = 0
    montant = Decimal(mise*nombre_participants)*Decimal(taux_commission/100)
    return round(montant)

def DetermineFraisGenere(montant, taux_frais):
    valeur = None
    if taux_frais is None:
        taux_frais = 0
    valeur = Decimal(montant)*Decimal(taux_frais/100)
    return round(valeur)


# notification wonderpush
WONDERPUSH_SECRET = CurrentConfig().notification_api_id if CurrentConfig() and CurrentConfig().notification_api_id else "YmM0MjAwMzE4ZjkxYWFmMjBiNGJkZTFjYWFkZDBjYmEzOTRlMGU0YmZiODEwNGU2MWEzMDY2M2ZlMGE2MjJiNQ"

def send_notification_to_device(installation_id, profil_id, title, message, url):
    
    visiteur = None
    if installation_id:
        visiteur = Visiteur.objects.filter(visiteur_id=installation_id, etat_validation=True, 
                                                        etat_suppression=False).order_by("-pk").first()
    else: 
        visiteur = Visiteur.objects.filter(visiteur_id__isnull=False, profil_id=int(profil_id),
                                           etat_validation=True, etat_suppression=False).order_by("-pk").first()
    if visiteur:
        try:  
            url = f"https://management-api.wonderpush.com/v1/deliveries?accessToken={WONDERPUSH_SECRET}"
            headers = {
                "accept": "text/plain",
                'Content-Type': 'application/json',
            }

            payload = {
                "targetInstallationIds": [visiteur.visiteur_id],
                "notification": {
                    "alert": {
                        "title": title,
                        "text": message
                    },
                    "targetUrl": url
                }
            }

            response = requests.post(url, json=payload, headers=headers)
            print(response.text)
            
            return response.json()
        except:
            pass

        if profil_id:
            try:  
                visiteur = Visiteur.objects.filter(profil__pk=int(profil_id), token__isnull=False, etat_validation=True, 
                                                                etat_suppression=False).order_by("-pk").first()
                message = messaging.Message(
                    notification=messaging.Notification(
                        title=title,
                        body=message,
                    ),
                    data={
                        "url": url
                    },
                    token=visiteur.token,
                )

                response = messaging.send(message)
                
                return response
            except:
                pass
            
        return None
    

def send_state_mail(email, subject, state, message):
    
    subject = str(subject) + " | Notification"
    message = f'''<!DOCTYPE html>
                    <html lang="fr">
                    <head>
                        <meta charset="UTF-8">
                        <meta name="viewport" content="width=device-width, initial-scale=1.0">
                        <title>{subject}</title>
                    </head>
                    <body>
                       <p style="color:red">Ceci est une alerte système, ne repondez pas à ce message.</p>
                        
                        <p>État: <strong>{state}</strong><br>                        
                        {message}</p>                        
                        <p>Merci
                        <br>L'équipe { CurrentConfig().app_name }</p>
                    </body>
                    </html>
                '''
    send_mail(
        subject=subject,
        message='',
        html_message=message,
        from_email=None,
        recipient_list=email,
        fail_silently=True,
    )


def send_telegram_message(request, message, code = None):
    
    if not env('TELEGRAM_BOT_TOKEN') or not env('TELEGRAM_CHANNEL_ID'):
        return None
    
    bot = Bot(token=env('TELEGRAM_BOT_TOKEN'))
    
    # Définissez une fonction asynchrone locale ou utilisez une lambda
    # pour encapsuler l'appel complet à l'API.
    async def send_message_task():
        return await bot.send_message(
            chat_id=env('TELEGRAM_CHANNEL_ID'), 
            text=message,
            parse_mode='HTML'
        )

    # Utilisez async_to_sync sur la *fonction* que vous venez de définir, 
    # puis appelez-la immédiatement avec () et capturez le résultat.
    try:
        # sent_message_object sera maintenant l'objet Message de Telegram
        sent_message_object = async_to_sync(send_message_task)()
        
        # Note: Les versions récentes de PTB utilisent 'id' au lieu de 'message_id'
        print(f"Message envoyé avec succès. ID: {sent_message_object.id}")

        if code and sent_message_object.id:
            partie = Partie.objects.filter(code=code).first()
            if partie:
                partie.message_telegram_id = sent_message_object.id
                partie.save()

        return sent_message_object
        
    except Exception as e:
        print(f"Une erreur est survenue lors de l'envoi du message Telegram: {e}")
        # Gérez l'erreur comme vous le souhaitez dans votre application Django
        return None
    
def delete_telegram_message(request, message_id):
    
    if not env('TELEGRAM_BOT_TOKEN') or not env('TELEGRAM_CHANNEL_ID'):
        return None
    
    bot = Bot(token=env('TELEGRAM_BOT_TOKEN'))
    
    async def delete_message_task():
        # Appelle la méthode delete_message de l'API Telegram
        return await bot.delete_message(
            chat_id=env('TELEGRAM_CHANNEL_ID'),
            message_id=message_id
        )

    try:
        # Exécute la tâche de manière synchrone
        success = async_to_sync(delete_message_task)()
        print(f"Message ID {message_id} supprimé avec succès.")
        return success # Renvoie True si réussi
    except Exception as e:
        # Gère les erreurs (par exemple, si le message a déjà été supprimé, 
        # si le bot n'a pas les droits d'administration, etc.)
        print(f"Erreur lors de la suppression du message: {e}")
        return False    
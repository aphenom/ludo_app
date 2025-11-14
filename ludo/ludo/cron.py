import datetime
# import the logging library
import logging

from django.http import JsonResponse
from django_dump_die.middleware import dd
from core.models import CronLog
from ludo.my_enum import TypeTransaction
from player.models import Transaction
from ludo.utils import send_state_mail, CurrentConfig, ContextConfig
import json
import requests
from django.urls import reverse


# Get an instance of a logger
logger = logging.getLogger(__name__)


'''servant de destination pour la route pour executant cette tache ajoutant les quittances'''
def cron_transfert_cinetpay(request):
    
    transactions_en_cours = Transaction.objects.filter(type=TypeTransaction.Retrait, etat_validation=False, etat_suppression=False)
    
    config = CurrentConfig()

    apikey = config.transaction_api_key if config and config.transaction_api_key else "1121307539667c1e026ec794.68685186"
    apipassword = config.transaction_api_password if config and config.transaction_api_password else "password"
    site_id = config.transaction_api_id if config and config.transaction_api_id else "5874786"
    
    data_send = None

    siege_social = ContextConfig(request)['siege_social']

    if siege_social == "RDC":
        pass
    else:
        # connectons nous au service pour avoir le token
        url_login = "https://client.cinetpay.com/v1/auth/login"
        headers_login = {
            "accept": "text/plain",
            'Content-Type': 'application/x-www-form-urlencoded',
        }
        payload_login = {
            "apikey": apikey,
            "password": apipassword,
        }
        response_login = requests.post(url_login, data=payload_login, headers=headers_login)
        data_login = response_login.json()
        token = data_login["data"]["token"]

        #creons un contact de transfert au cas où le numero n'existe pas deja dans la liste du service
        if token :    
            payload_send = []

            url_send = f"https://client.cinetpay.com/v1/transfer/money/send/contact?token={token}"
            
            headers_send = {
                "accept": "text/plain",
                'Content-Type': 'application/x-www-form-urlencoded',
            }

            row = 0

            for transaction in transactions_en_cours:
                if transaction.data_api and transaction.data_api != "":
                    data_api = json.loads(transaction.data_api) 
                    if not "treatment_status" in data_api:
                        row = row + 1
                        transaction.code = modifier_chaine_code_retry(transaction.code)
                        transaction.save()
                        payload_send.append({
                                        "prefix": data_api["prefix"],
                                        "phone": data_api["phone"],
                                        "amount": int(transaction.retrait),
                                        "client_transaction_id": transaction.code,
                                        "notify_url": request.build_absolute_uri(reverse('player:player_retrait_callback',args=[transaction.code])),
                                        "payment_method": data_api["canal"] if data_api["canal"]  != "telecom" else "",
                                    })
        
            # dd(payload_send)
            
            response_send = requests.post(url_send, data={"data":json.dumps(payload_send)}, headers=headers_send)
            data_send = response_send.json()
            # data = veos.import_quittance()


            if data_send["code"] == 0:
                send_state_mail("amosk.consulting@gmail.com", "Reussite - Lancement des transferts via cinetpay", "1", "Data : "+ str(row) + "\n \r" +  str(data_send))
                CronLog.objects.create(action="Transfert Cinetpay", table="player_transaction", description="Reussite - Lancement des transferts via cinetpay", row=row).save()
            elif data_send["code"] == 602:
                send_state_mail("amosk.consulting@gmail.com", "Solde insuffisant - Lancement des transferts via cinetpay", "0", "Data : "+ str(row) + "\n \r" +  str(data_send))
            else:
                send_state_mail("amosk.consulting@gmail.com", "Echec - Lancement des transferts via cinetpay", "0", "Data : "+ str(row) + "\n \r" +  str(data_send))
        else:
            send_state_mail("amosk.consulting@gmail.com", "Echec token - Lancement des transferts via cinetpay", "0", "Data : "+ str(row))


    return JsonResponse(data_send, safe=False)


def modifier_chaine_code_retry(chaine):
    if len(chaine) < 2:
        return chaine + "-1"  # Si la chaîne est trop courte, on ajoute directement "-1"

    if chaine[-2] != "-":  
        return chaine + "-1"  # Si l'avant-dernier caractère n'est pas "-", on ajoute "-1"
    else:
        dernier_chiffre = int(chaine[-1])  # Convertir le dernier caractère en entier
        nouvelle_valeur = dernier_chiffre + 1  # L'incrémenter
        return chaine[:-1] + str(nouvelle_valeur)  # Remplacer l'ancien dernier chiffre par la nouvelle valeur




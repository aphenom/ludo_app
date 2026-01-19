import json
import traceback
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect, render
from django.conf import settings
from allauth.socialaccount.models import SocialAccount
from django.urls import reverse
import requests

from core.models import Mise
from ludo.my_enum import TypeReferenceNotification, TypeTransaction, Visibilite
from player.forms import ProfilForm
from ludo.utils import ContextConfig, CurrentConfig, CurrentTauxCommission, CurrentTauxTransaction, DetermineCagnotte, DetermineCommission, DetermineFraisGenere, send_state_mail
from player.models import HistoriqueNotification, Participation, Partie, Profil, Transaction
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from cinetpay_sdk.s_d_k import Cinetpay
from django_dump_die.middleware import dd
import math
from django.db.models import Q, Sum
from django.template.defaultfilters import floatformat
from django.contrib.humanize.templatetags.humanize import intcomma
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
import base64
from django.db import transaction as transaction_db

import logging

# Create a logger for this file
logger = logging.getLogger(CurrentConfig().app_name if CurrentConfig() else "Ludo")

# page tableau de bord de l'utilisateur
@login_required
def dashboard(request):

    tab = request.GET.get('tab', None)

    profil = ContextConfig(request)['profil']

    config = ContextConfig(request)['config']

    solde = ContextConfig(request)['solde']

    solde_retirable = ContextConfig(request)['solde_retirable']
    
    siege_social = ContextConfig(request)['siege_social']

    participations = Participation.objects.filter(profil=profil, partie__etat_validation=True, partie__etat_suppression=False, etat_validation=True, etat_suppression=False)

    transactions = Transaction.objects.filter(profil=profil).filter(
        Q((Q(type=TypeTransaction.Retrait) | Q(type=TypeTransaction.Mise)), etat_suppression=False) 
        | Q((Q(type=TypeTransaction.Depot) | Q(type=TypeTransaction.Gain)), etat_suppression=False))

    return render(request, 'player/dashboard.html', locals())


# gestion du profil de l'utilisateur
@login_required
def profil(request):

   # Récupérer l'utilisateur connecté
    user = request.user
    # Si l'utilisateur est authentifié via Facebook
    if user.is_authenticated:
        try:
            # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
            profil = Profil.objects.get(user=user)
        except Profil.DoesNotExist:
            print("L'utilisateur n'a pas de compte social lié à Facebook")

    if request.method == 'POST': # S'il s'agit d'une requête POST
        form = ProfilForm(request.POST, request.FILES, instance=profil) # Nous reprenons les données
        if form.is_valid() : # Nous vérifions que les données envoyées sont valides
            form = form.save(commit=False)
            if profil.invite_par is None and form.code_invite_par:
                invite_par = Profil.objects.filter(code=form.code_invite_par, etat_suppression=False).exclude(pk=profil.pk).filter()
                if invite_par:
                    form.invite_par = invite_par
                else:
                    form.code_invite_par = None
            form.save()
            return HttpResponseRedirect(reverse('player:player_profil'))

    else: # Si ce n'est pas du POST, c'est probablement une requête     GET
        form = ProfilForm(instance=profil) # Nous créons un formulaire prérempli 
        
    return render(request, 'player/profil.html', locals())


# gestion des invitations
@login_required
def invitation(request):

    profil = ContextConfig(request)['profil']

    invites = Profil.objects.filter(invite_par = profil, etat_suppression=False)

    return render(request, 'player/invitation.html', locals())


# gestion des notifications
@login_required
def notifications(request):

    profil = ContextConfig(request)['profil']

    notifications = HistoriqueNotification.objects.filter(profil = profil, etat_suppression=False)

    return render(request, 'player/notifications.html', locals())


#mise a jour des notifications by user
@login_required
def update_notification_user(request):

    response_data = {}

    if request.method == 'POST':

        id_notification = request.POST.get('id_notification')
        type = request.POST.get('type', 'read') #read sinon unread

        changement = False

        profil = ContextConfig(request)['profil']  # Si le profil est lié à l'utilisateur
        
        # Vérification de la participation en cours
        notification = HistoriqueNotification.objects.filter(
            id=id_notification,
            profil=profil, 
            etat_suppression=False).first()

        if notification is None:
            return JsonResponse(response_data)
        
        if type == 'read' and notification.etat_lecture is False:
            notification.etat_lecture = True
            notification.save()
            changement = True

        if type == 'unread' and notification.etat_lecture is True:
            notification.etat_lecture = False
            notification.save()
            changement = True
        
        # Structure de la réponse
        response_data = {
            'changement': changement,
            'type': type,
        }

    return JsonResponse(response_data)


# initier le rechargement de compte
@login_required
def rechargement(request, montant):
    
    response = reverse('player:player_dashboard')+"?tab=transaction-tab"

    config = CurrentConfig()

    montant_depot = int(montant)

    minimum_depot = int(config.minimum_depot) if config and config.minimum_depot else 100

    conformite = math.ceil(montant_depot / minimum_depot) * minimum_depot if montant_depot > 0 else minimum_depot

    if montant_depot == int(conformite):
        try:
            # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
            profil = Profil.objects.get(user=request.user, etat_validation=True, etat_suppression=False)
            # Afficher les informations du compte social
            # print(profil)
        except Profil.DoesNotExist:
            raise Http404 # print("L'utilisateur n'a pas de compte social lié à Facebook")
            
        try:
            with transaction_db.atomic():    
                transaction = Transaction()
                transaction.config = config
                transaction.depot = montant_depot
                transaction.montant = montant_depot
                transaction.frais_genere = DetermineFraisGenere(montant, CurrentTauxTransaction().taux if CurrentTauxTransaction() and CurrentTauxTransaction().taux else None)
                transaction.taux_frais_genere = CurrentTauxTransaction()
                # a transformer en False en production
                transaction.etat_validation = False # a transformer en False en production
                transaction.etat_suppression = True # (sera changé au bout du process) a transformer en True en production
                transaction.description = "Rechargement du compte"
                transaction.type = TypeTransaction.Depot
                transaction.profil = profil
                transaction.save()

                apikey = config.transaction_api_key if config and config.transaction_api_key else "1121307539667c1e026ec794.68685186" #25145057167bf3030b28461.80589286
                site_id = config.transaction_api_id if config and config.transaction_api_id else "5874786" #105888771
                
                siege_social = ContextConfig(request)['siege_social']

                if siege_social == "RDC":

                    transaction.type_api = "Afribapay"
                    transaction.save()
                    
                    ### init and generate token in order to access to afribapay gateway subdomain

                    auth_string = f"{site_id}:{apikey}"
                    encoded_auth = base64.b64encode(auth_string.encode('utf-8')).decode('utf-8')

                    url = config.transaction_api_url if config and config.transaction_api_url else "https://api-sandbox.afribapay.com/v1/"

                    payload = ""
                    headers = {
                    'Content-Type': 'application/json',
                    'Authorization': 'Basic {}'.format(encoded_auth)
                    }

                    # response = requests.request("POST", url+"token", headers=headers, data=payload)

                    return redirect("https://payment.lucongo.com/pay/payment-button/payment-button.php?currency={}&amount={}&transaction_id={}&notify_url={}".format(config.currency if config and config.currency else "CDF", transaction.montant, transaction.code, request.build_absolute_uri(reverse('player:player_rechargement_callback',args=[transaction.code]))))
                else:
                    
                    transaction.type_api = "Cinetpay"
                    transaction.save()
                
                    client = Cinetpay(apikey,site_id)
                    data = { 
                        'amount' : transaction.montant, #transaction.montant
                        'currency' : "XOF",            
                        'transaction_id' : transaction.code,  
                        'description' : transaction.description,  
                        'return_url' : request.build_absolute_uri(reverse('player:player_rechargement_callback',args=[transaction.code])),
                        'notify_url' : request.build_absolute_uri(reverse('player:player_rechargement_callback',args=[transaction.code])), 
                        'customer_name' : profil.nom,                              
                        'customer_surname' : profil.prenom,       
                    }  

                    retour = client.PaymentInitialization(data)
                    # dd(retour) # type: ignore
                    if retour and (retour["code"] == '201' or retour["code"] == '00'):
                        response = retour["data"]["payment_url"]
                    # print(retour)
                    # return JsonResponse(retour) 
        except Exception as e:
            # Gérer l'erreur de transaction
            print(f"Erreur de transaction : {e}")
            messages.error(request, f"Erreur de transaction : {e}")

    return HttpResponseRedirect(response)


# callback rechargement de compte
@csrf_exempt
def rechargement_callback(request, code):
    
    response = reverse('player:player_dashboard')+"?tab=transaction-tab"

    user = request.user

    config = CurrentConfig()

    siege_social = ContextConfig(request)['siege_social']

    try:
        # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
        transaction = Transaction.objects.get(code=code)
        # Afficher les informations du compte social
        # print(profil)
    except Transaction.DoesNotExist:
       raise Http404 # print("L'utilisateur n'a pas de compte social lié à Facebook")

    if request.method == 'POST' and siege_social != "RDC":
        #transaction.etat_validation = True
        transaction.contact_transaction = str(request.POST.get('cpm_phone_prefixe',"")) + str(request.POST.get('cel_phone_num')) 
        transaction.operateur = str(request.POST.get('payment_method',"")) 
        #transaction.description = str(request.POST.get('cpm_error_message',transaction.description)) 
        transaction.etat_suppression = False
    
    
    try:
        with transaction_db.atomic():  

            apikey = config.transaction_api_key if config and config.transaction_api_key else "1121307539667c1e026ec794.68685186"
            site_id = config.transaction_api_id if config and config.transaction_api_id else "5874786"

            if siege_social == "RDC":
                
                #### init and generate token

                auth_string = f"{site_id}:{apikey}"
                encoded_auth = base64.b64encode(auth_string.encode('utf-8')).decode('utf-8')

                url = config.transaction_api_url if config and config.transaction_api_url else "https://api-sandbox.afribapay.com/v1/"

                payload = ""
                headers = {
                'Content-Type': 'application/json',
                'Authorization': 'Basic {}'.format(encoded_auth)
                }

                retour_token = requests.request("POST", url+"token", headers=headers, data=payload)

                #### check payment

                payload={}
                headers = {
                'Authorization': 'Bearer {}'.format(json.loads(retour_token.text)['data']['access_token']),
                'Content-Type': 'application/json'
                }


                retour_data = requests.request("GET", url+"status?order_id="+transaction.code, headers=headers, data=payload)
                
                # dd(response.text)

                retour = json.loads(retour_data.text)
                
                if 'data' in retour:
                    if transaction.etat_validation == False:
                        transaction.contact_transaction = retour['data']['phone_number'] 
                        transaction.operateur = retour['data']['operator'] if 'operator' in retour['data'] else None
                        # transaction.data_api = retour["data"]
                        #transaction.description = str(request.POST.get('cpm_error_message',transaction.description)) 
                        transaction.etat_suppression = False

                        if retour['data']['status'] == "SUCCESS":
                            transaction.etat_validation = True
                            transaction.etat_suppression = False
                            transaction.save()

                            notification = HistoriqueNotification(
                                profil=transaction.profil,
                                objet = transaction.description,
                                message = "Ton réchargement de {} {} a été effectué avec succès !".format(intcomma(floatformat(transaction.montant,-2)), config.currency if config and config.currency else "CDF"),
                                type_reference = TypeReferenceNotification.Transaction,
                                id_reference = transaction.pk
                            )
                            notification.save()

                            rechargement_first = bonus_rechargement_first(request, transaction.code, 4000, 'const')

                            print(rechargement_first)

                    if retour['data']['status'] == "FAILED":
                        transaction.etat_validation = False
                        transaction.etat_suppression = True
            
            else:

                client = Cinetpay(apikey,site_id)
                #transaction_id = "XXXXXX"

                retour = client.TransactionVerfication_trx(code)
                
                #succes
                if retour and retour["code"] == '00' and transaction.etat_validation is False:
                    transaction.etat_validation = True
                    transaction.etat_suppression = False
                    # transaction.data_api = retour["data"]
                    # transaction.save()

                    notification = HistoriqueNotification(
                        profil=transaction.profil,
                        objet = transaction.description,
                        message = "Ton réchargement de {} {} a été effectué avec succès !".format(intcomma(floatformat(transaction.montant,-2)), config.currency if config and config.currency else "FCFA"),
                        type_reference = TypeReferenceNotification.Transaction,
                        id_reference = transaction.pk
                    )
                    notification.save()
                    
                    rechargement_first = bonus_rechargement_first(request, transaction.code, 1000, 'const')
                
                #echec
                if retour and retour["code"] in ["600", "602", "604", "608", "625", "627"]:
                    transaction.etat_validation = False
                    transaction.etat_suppression = True
            
            transaction.save()

    except Exception as e:
        # Gérer l'erreur de transaction
        print(f"Erreur de transaction : {e}")
        messages.error(request, f"Erreur de transaction : {e}")
    # print(retour)
    # JsonResponse(retour) 
    if user.is_authenticated:
        return HttpResponseRedirect(response)
    else:
        return HttpResponse(
            'Traitement terminé !<br>'
            '<a href="{}">Cliquez ici pour continuer</a>'.format(request.build_absolute_uri(reverse('player:player_rechargement_callback',args=[transaction.code]))),
            status=200
        )


# initier retrait du compte
@login_required
def retrait(request, pays, canal, contact, montant, email):

    response = reverse('player:player_dashboard')+"?tab=withdraw-tab"

    pays = pays
    canal = canal
    contact = contact
    montant = montant 
    email = email

    config = CurrentConfig()

    solde = ContextConfig(request)['solde']  # Stocker le solde dans une variable pour éviter d'appeler plusieurs fois
    
    solde_retirable = ContextConfig(request)['solde_retirable']  # Stocker le solde retirable dans une variable pour éviter d'appeler plusieurs fois
    
    montant_retrait = int(montant)

    minimum_retrait = int(config.minimum_retrait) if config and config.minimum_retrait else 100

    conformite = math.ceil(montant_retrait / minimum_retrait) * minimum_retrait if montant_retrait > 0 else minimum_retrait

    # Vérifier si le profil a assez de solde pour le retrait
    if solde_retirable < montant_retrait:
        raise ValueError("Solde utilisateur insuffisant")

    if montant_retrait == int(conformite):
        try:
            # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
            profil = Profil.objects.get(user=request.user, etat_validation=True, etat_suppression=False)
            # Afficher les informations du compte social
            # print(profil)
        except Profil.DoesNotExist:
            raise Http404 # print("L'utilisateur n'a pas de compte social lié à Facebook")
        
        with transaction_db.atomic():  
                
            transaction = Transaction()
            transaction.config = config
            transaction.contact_transaction = str(pays) + str(contact)
            transaction.retrait = montant_retrait
            transaction.montant = (-1)*montant_retrait
            transaction.frais_genere = DetermineFraisGenere(montant, CurrentTauxTransaction().taux if CurrentTauxTransaction() and CurrentTauxTransaction().taux else None)
            transaction.taux_frais_genere = CurrentTauxTransaction()
            transaction.etat_validation = False 
            transaction.description = "Retrait d'argent du compte"
            transaction.type = TypeTransaction.Retrait
            transaction.profil = profil
            transaction.save()

            apikey = config.transaction_api_key if config and config.transaction_api_key else "1121307539667c1e026ec794.68685186"
            apipassword = config.transaction_api_password if config and config.transaction_api_password else "password"
            site_id = config.transaction_api_id if config and config.transaction_api_id else "5874786"
            
            siege_social = ContextConfig(request)['siege_social']

            if siege_social == "RDC":

                transaction.type_api = "Afribapay"
                transaction.data_api = json.dumps({
                                        "operator": "{}".format(canal),
                                        "country": "CD",
                                        "phone_number": "{}".format(contact),
                                        "amount": montant_retrait,
                                        "currency":"{}".format(config.currency if config and config.currency else "CDF"),
                                        "order_id": "{}".format(transaction.code),
                                        "merchant_key": "{}".format(apipassword), #"mk_sandbox_56639916uJ2508",apipassword# achanger
                                        "reference_id": "ref_{}".format(transaction.code),
                                        "lang":"fr",
                                        "return_url" : request.build_absolute_uri(reverse('player:player_retrait_callback',args=[transaction.code])),
                                        "cancel_url" : request.build_absolute_uri(reverse('player:player_retrait_callback',args=[transaction.code])),
                                        "notify_url" : request.build_absolute_uri(reverse('player:player_retrait_callback',args=[transaction.code]))
                                        })
                transaction.save()

                #try
                # connectons nous au service pour avoir le token
                auth_string = f"{site_id}:{apikey}"
                encoded_auth = base64.b64encode(auth_string.encode('utf-8')).decode('utf-8')
                
                url = config.transaction_api_url if config and config.transaction_api_url else "https://api-sandbox.afribapay.com/v1/"

                payload_login = ""
                headers_login = {
                'Content-Type': 'application/json',
                'Authorization': 'Basic {}'.format(encoded_auth)
                }

                response_login = requests.request("POST", url+"token", headers=headers_login, data=payload_login)
                data_login = response_login.json()
                token = data_login["data"]["access_token"]
                if token :
                    url_send = url+"pay/payout" #url.replace("api", "api-payout")+"pay/payout"
                    
                    headers_send = {
                    'Authorization': 'Bearer {}'.format(token),
                    'Content-Type': 'application/json'
                    }

                    payload_send = transaction.data_api

                    response_send = requests.post(url_send, data=payload_send, headers=headers_send)
                    retour = response_send.json()
                    # dd(retour)
                    # dd(data_send)
                    # (data_send)

                    if "data" in retour and (retour['data']['status'] == "PENDING" or retour['data']['status'] == "SUCCESS"  or retour['data']['status'] != "FAILED"):
                        response = reverse('player:player_dashboard')+"?tab=transaction-tab"
                    else:
                        messages.error(request, str(retour))
                        transaction.etat_suppression = True
                        transaction.save()
                """
                except Exception as e:
                    # Gérer les exceptions liées aux vérifications
                    send_state_mail("amosk.consulting@gmail.com", "Echec retrait", "0", transaction + "\n \r" + data_send if transaction and data_send else str(e))
                    messages.error(request, str(e))  # Afficher le message d'erreur correspondant
                    #return redirect('error_page')  # Rediriger vers une page d'erreur
                    # dd(payload)
                """
            
            else:

                try:

                    transaction.type_api = "Cinetpay"
                    transaction.data_api = json.dumps({
                                                "prefix": pays,
                                                "phone": contact,
                                                "name": profil.nom,
                                                "surname": profil.prenom,
                                                "email": email,
                                                "canal": canal
                                            })
                    transaction.save()
                    
                    data_send = None
                    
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
                    token = data_login["data"]["token"] if data_login and data_login["data"] and data_login["data"]["token"] else None

                    #creons un contact de transfert au cas où le numero n'existe pas deja dans la liste du service
                    if token :
                        url_contact = f"https://client.cinetpay.com/v1/transfer/contact?token={token}"
                        headers_contact = {
                            "accept": "text/plain",
                            'Content-Type': 'application/x-www-form-urlencoded',
                        }
                        payload_contact = {"data": json.dumps([
                            {
                                "prefix": pays,
                                "phone": contact,
                                "name": profil.nom,
                                "surname": profil.prenom,
                                "email": email
                            }
                        ])} 
                        response_contact = requests.post(url_contact, data=payload_contact, headers=headers_contact)
                        data_contact = response_contact.json()
                        # print(data_contact)

                        #transferons l'argent au contact créé
                        if data_contact["code"] == 0:
                            url_send = f"https://client.cinetpay.com/v1/transfer/money/send/contact?token={token}"
                            
                            headers_send = {
                                "accept": "text/plain",
                                'Content-Type': 'application/x-www-form-urlencoded',
                            }

                            payload_send = {"data": json.dumps([
                                {
                                    "prefix": str(pays),
                                    "phone": str(contact),
                                    "amount": montant_retrait,
                                    "client_transaction_id": transaction.code,
                                    "notify_url": request.build_absolute_uri(reverse('player:player_retrait_callback',args=[transaction.code])),
                                    "payment_method": canal if canal != "telecom" else "",
                                }
                            ])} 

                            response_send = requests.post(url_send, data=payload_send, headers=headers_send)
                            data_send = response_send.json()
                            # dd(data_send)
                            # (data_send)

                            if data_send["code"] == 0 or data_send["code"] == 602:
                                response = reverse('player:player_dashboard')+"?tab=transaction-tab"
                            else:
                                messages.error(request, str(data_send))
                                transaction.etat_suppression = True
                                transaction.save()

                    else:
                        send_state_mail(["amosk.consulting@gmail.com","bakarballo@gmail.com"], "Echec retrait", "0", transaction + "\n \r" + data_login if transaction and data_login else str(e))
                    

                except Exception as e:
                    # Gérer les exceptions liées aux vérifications
                    send_state_mail(["amosk.consulting@gmail.com","bakarballo@gmail.com"], "Echec retrait", "0", transaction + "\n \r" + data_send if transaction and data_send else str(e))
                    transaction.etat_validation = False
                    transaction.etat_suppression = True
                    transaction.save()
                    logger.error('Erreur de transaction : {} ---------- {}'.format(e, traceback.format_exc()))
                    messages.error(request, str(e))  # Afficher le message d'erreur correspondant
                    #return redirect('error_page')  # Rediriger vers une page d'erreur
                    # dd(payload)

    return HttpResponseRedirect(response)


# callback retrait du compte
@csrf_exempt        
def retrait_callback(request, code):

    user = request.user
    
    response = reverse('player:player_dashboard')+"?tab=transaction-tab"

    config = CurrentConfig()

    try:
        # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
        transaction = Transaction.objects.get(code=code)
        # Afficher les informations du compte social
        # print(profil)
    except Transaction.DoesNotExist:
       raise Http404 # print("L'utilisateur n'a pas de compte social lié à Facebook")

    apikey = config.transaction_api_key if config and config.transaction_api_key else "1121307539667c1e026ec794.68685186"
    apipassword = config.transaction_api_password if config and config.transaction_api_password else "password"
    site_id = config.transaction_api_id if config and config.transaction_api_id else "5874786"

    siege_social = ContextConfig(request)['siege_social']

    if siege_social == "RDC":
        
        try:

            with transaction_db.atomic():    
                #### init and generate token

                auth_string = f"{site_id}:{apikey}"
                encoded_auth = base64.b64encode(auth_string.encode('utf-8')).decode('utf-8')

                url = config.transaction_api_url if config and config.transaction_api_url else "https://api-ci4.afribapay.com/"

                payload = ""
                headers = {
                'Content-Type': 'application/json',
                'Authorization': 'Basic {}'.format(encoded_auth)
                }

                response_token = requests.request("POST", url+"token", headers=headers, data=payload)

                #### check payment

                payload={}
                headers = {
                'Authorization': 'Bearer {}'.format(json.loads(response_token.text)['data']['access_token']),
                'Content-Type': 'application/json'
                }


                response_retrait = requests.request("GET", url+"status?order_id="+transaction.code, headers=headers, data=payload)

                retour = json.loads(response_retrait.text)

                # dd(retour)
                
                if 'data' in retour:

                    transaction.operateur = retour['data']['operator'] if 'operator' in retour['data'] else transaction.operateur
                    data_api = json.loads(transaction.data_api)
                    data_api["treatment_status"] = retour['data']['status'] 
                    transaction.data_api = json.dumps(data_api)
                    if retour['data']['status'] == "SUCCESS":
                        transaction.etat_validation = True
                        transaction.etat_suppression = False
                        notification = HistoriqueNotification(
                            profil=transaction.profil,
                            objet = transaction.description,
                            message = "Ton rétrait de {} {} a été effectué avec succès !".format(intcomma(floatformat(transaction.retrait,-2)), config.currency if config and config.currency else "CDF"),
                            type_reference = TypeReferenceNotification.Transaction,
                            id_reference = transaction.pk
                        )
                        notification.save()
                    if retour['data']['status'] == "FAILED":
                        transaction.etat_validation = False
                        transaction.etat_suppression = True
                        transaction.description = retour["data"][0]["comment"]
                        notification = HistoriqueNotification(
                            profil=transaction.profil,
                            objet = transaction.description,
                            message = "Ton rétrait de {} {} a été rejetée !".format(intcomma(floatformat(transaction.retrait,-2)), config.currency if config and config.currency else "CFD"),
                            type_reference = TypeReferenceNotification.Transaction,
                            id_reference = transaction.pk
                        )
                        notification.save()
                    transaction.save()

                elif 'error' in retour:
                    transaction.etat_validation = False
                    transaction.etat_suppression = True
                    transaction.description = retour["error"]["message"]
                    notification = HistoriqueNotification(
                        profil=transaction.profil,
                        objet = transaction.description,
                        message = "Ton rétrait de {} {} a été rejetée !".format(intcomma(floatformat(transaction.retrait,-2)), config.currency if config and config.currency else "CFD"),
                        type_reference = TypeReferenceNotification.Transaction,
                        id_reference = transaction.pk
                    )
                    notification.save()
                    transaction.save()
                
        except Exception as e:
            # Gérer les exceptions liées aux vérifications
            messages.error(request, str(e))  # Afficher le message d'erreur correspondant
            send_state_mail(["amosk.consulting@gmail.com","bakarballo@gmail.com"], "Echec retrait", "0", str(e))
            #return redirect('error_page')  # Rediriger vers une page d'erreur
            # dd(payload)
        
   
    else:

        try:
            with transaction_db.atomic():  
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

                # verifions le transfert d'argent
                if token :
                    url_check = f"https://client.cinetpay.com/v1/transfer/check/money?token={token}&client_transaction_id={code}"
                    headers_check = {
                        "accept": "text/plain",
                        'Content-Type': 'application/x-www-form-urlencoded',
                    }
                    response_check = requests.get(url_check, headers=headers_check)
                    data_check = response_check.json()
                    # print(data_check)
                    # dd(data_check)

                    #transferons l'argent au contact créé
                    if data_check["code"] == 0:
                        transaction.operateur = data_check["data"][0]["operator"]
                        data_api = json.loads(transaction.data_api)
                        data_api["treatment_status"] = data_check["data"][0]["treatment_status"]
                        transaction.data_api = json.dumps(data_api)
                        if data_check["data"][0]["treatment_status"] == "VAL":
                            transaction.etat_validation = True
                            transaction.etat_suppression = False
                            notification = HistoriqueNotification(
                                profil=transaction.profil,
                                objet = transaction.description,
                                message = "Ton rétrait de {} {} a été effectué avec succès !".format(intcomma(floatformat(transaction.retrait,-2)), config.currency if config and config.currency else "FCFA"),
                                type_reference = TypeReferenceNotification.Transaction,
                                id_reference = transaction.pk
                            )
                            notification.save()
                        if data_check["data"][0]["treatment_status"] == "REJ":
                            transaction.etat_validation = False
                            transaction.etat_suppression = True
                            transaction.description = data_check["data"][0]["comment"]
                            notification = HistoriqueNotification(
                                profil=transaction.profil,
                                objet = transaction.description,
                                message = "Ton rétrait de {} {} a été rejetée !".format(intcomma(floatformat(transaction.retrait,-2)), config.currency if config and config.currency else "FCFA"),
                                type_reference = TypeReferenceNotification.Transaction,
                                id_reference = transaction.pk
                            )
                            notification.save()
                        transaction.save()

        except Exception as e:
            # Gérer les exceptions liées aux vérifications
            messages.error(request, str(e))  # Afficher le message d'erreur correspondant
            send_state_mail(["amosk.consulting@gmail.com","bakarballo@gmail.com"], "Echec retrait", "0", str(e))
            #return redirect('error_page')  # Rediriger vers une page d'erreur
            # dd(payload)


    # print(retour)
    # JsonResponse(retour) 
    if user.is_authenticated:
        return HttpResponseRedirect(response)
    else:
        return HttpResponse("Traitement terminé !", status=200)


# script de bonus de rechargement
def bonus_rechargement_first(request, transaction_origine_code, valeur, type="const"):
    try:
        with transaction_db.atomic():  
            transaction_origine = Transaction.objects.get(code=transaction_origine_code)

            # cherchons le 1er rechargement succes du user

            rechargement_first = Transaction.objects.filter(profil = transaction_origine.profil, type = TypeTransaction.Depot, etat_validation = True, etat_suppression = False).order_by("date_validation").first()

            if(rechargement_first and rechargement_first.code == transaction_origine.code):
               
                montant = 0
                if type == "%":
                    montant = round((transaction_origine.montant * valeur)/100)
                else:
                    montant = valeur
               
                transaction = Transaction()
                transaction.config = transaction_origine.config
                transaction.depot = montant
                transaction.montant = montant
                # transaction.frais_genere = DetermineFraisGenere(montant, CurrentTauxTransaction().taux if CurrentTauxTransaction() and CurrentTauxTransaction().taux else None)
                # transaction.taux_frais_genere = CurrentTauxTransaction()
                # a transformer en False en production
                transaction.etat_validation = True # a transformer en False en production
                transaction.etat_suppression = False # (sera changé au bout du process) a transformer en True en production
                transaction.description = "Bonus rechargement du compte"
                transaction.type = TypeTransaction.Depot
                transaction.profil = transaction_origine.profil
                transaction.save()

                notification = HistoriqueNotification(
                    profil=transaction.profil,
                    objet = transaction.description,
                    message = "Tu as reçu un bonus de {} {} pour ton 1er rechargement !".format(intcomma(floatformat(transaction.montant,-2)), transaction.config.currency if transaction.config and transaction.config.currency else "FCFA"),
                    type_reference = TypeReferenceNotification.Transaction,
                    id_reference = transaction.pk
                )
                notification.save()

                return True
            
            else:
                return False

    except Exception as e:
        # Gérer l'erreur de transaction
        print(f"Erreur de transaction : {e}")
        messages.error(request, f"Erreur de transaction : {e}")
        logger.error('Erreur de transaction : {} ---------- {}'.format(e, traceback.format_exc()))
        return (f"Erreur de transaction : {e}")
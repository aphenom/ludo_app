import datetime
import json
import logging
import os
import signal
import traceback
import psutil
import subprocess
from django.utils import timezone
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.conf import settings
from allauth.socialaccount.models import SocialAccount
from django.urls import reverse
import requests

from core.models import Mise
from .tasks import executer_bot_navigation, notification_partie_disponible
from .my_enum import TypeProfil, TypeTransaction, Visibilite
from .utils import ContextConfig, CurrentConfig, CurrentTauxCommission, DetermineCagnotte, DetermineCommission, delete_telegram_message, send_notification_to_device, send_state_mail, send_telegram_message
from player.models import Participation, Partie, Profil, Transaction, Visiteur
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django_dump_die.middleware import dd
from urllib.parse import urlencode
from django.template.defaultfilters import floatformat
from django.contrib.humanize.templatetags.humanize import intcomma
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth import login, logout
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.core.mail import send_mail
from django.utils.http import urlsafe_base64_decode
from django.contrib.auth import get_user_model
from django.db import transaction
from allauth.account.views import SignupView
from allauth.account.models import EmailAddress
from decouple import config as env


# Create a logger for this file
logger = logging.getLogger(CurrentConfig().app_name if CurrentConfig() else "Ludo")
    
# fonctiannilite de connexion facebook
def facebook_login_with_state(request):
    # Ajouter des paramètres que tu souhaites passer dans l'URL de redirection
    next_url = request.GET.get('next', ContextConfig(request)['next'])
    code_invitation = request.GET.get('code_invitation', ContextConfig(request)['code_invitation'])

    request.session['next'] = next_url
    request.session['code_invitation'] = code_invitation

    # custom_variable = 'custom_value'  # Variable que tu veux passer
    # custom_variable = request.GET.get('custom_variable', custom_variable)
    state = urlencode({'next': next_url, 'code_invitation': code_invitation})
    
    # Exemple d'utilisation : récupérer l'utilisateur connecté via Facebook
    facebook_login_url = f'/accounts/facebook/login/?{state}'
    return redirect(facebook_login_url)


# fonctiannilite de connexion facebook
def connect_with_state(request):
    # Ajouter des paramètres que tu souhaites passer dans l'URL de redirection
    type = request.GET.get('type', 'login')
    process = request.GET.get('process', 'login')
    next_url = request.GET.get('next', ContextConfig(request)['next'])
    code_invitation = request.GET.get('code_invitation', ContextConfig(request)['code_invitation'])

    request.session['next'] = next_url
    request.session['code_invitation'] = code_invitation

    # custom_variable = 'custom_value'  # Variable que tu veux passer
    # custom_variable = request.GET.get('custom_variable', custom_variable)
    state = urlencode({'next': next_url, 'code_invitation': code_invitation})
    
    if type == "login":
        url = reverse('account_login')
    else: 
        url = reverse('account_signup')
    return redirect(f'{url}?next={next_url}&code_invitation={code_invitation}&process={process}')


#@login_required
# index de la plateforme
def index(request):

    # send_notification_to_device("6d37c0e08f34c443388e8f32005290525e9632a7", "welcome", "to you ohhh")
    # 6735cbb21c7c97cdebc3110ead81e0c81daa3604 mac
    # print("notif")

    # Récupérer les paramètres de `state` dans la requête
    next_url = request.GET.get('next', ContextConfig(request)['next'])
    code_invitation = request.GET.get('code_invitation', ContextConfig(request)['code_invitation'])
    
    # pour rejoindre une partie privee /?rejoindre_partie_code=code
    rejoindre_partie_code = request.GET.get('rejoindre_partie_code', "")
    
    # pour rejoindre une partie privee /?public_partie_code=code
    public_partie_code = request.GET.get('public_partie_code', "")

    # Récupérer l'utilisateur connecté
    user = request.user

    # a supprimer en prod
    # user = User.objects.all().first()
    # login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])

    # Exemple d'utilisation : récupérer l'utilisateur connecté via Facebook
    if user.is_authenticated:
        try:
            social_account = SocialAccount.objects.get(user=user, provider='facebook')
            checking_user(request, user, social_account, code_invitation)

            # Ajoute ici tes traitements en fonction de `custom_variable` ou des données utilisateur
        except SocialAccount.DoesNotExist:
            checking_user(request, user, None, code_invitation)
            # dd(user)
            # return HttpResponse("Erreur: aucun compte Facebook trouvé.", status=404)

        if 'next' in request.session:
                del request.session['next']
        if 'code_invitation' in request.session:
                del request.session['code_invitation']              
   
    # dd(request)
    # determinons l'ensemble des mises possibles
    liste_mises = Mise.objects.filter(etat_validation=True, etat_suppression=False)

    # parcourons les mises pour creer des parties ou recuperons celles en attentes en fonction et determinons les choix possibles pour les parties privees
    choix_parties_privees = generation_parties(request)
        
    #trions les choix pour les parties privees 
    choix_parties_privees_triees = sorted(choix_parties_privees, key=lambda x: x['montant_cagnotte'], reverse=True)
    # dd(choix_parties_privees)

    # recuperons les parties valides pretes a recevoir des joueurs
    liste_parties = Partie.objects.filter(visibilite = Visibilite.Public, etat_demarrage = False, etat_validation=True, etat_suppression=False).order_by("-montant_cagnotte")

    # partie privee pour utilisateur connecté
    # Si l'utilisateur est authentifié via Facebook
    if user.is_authenticated:
        try:
            # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
            profil = Profil.objects.get(user=user)

            partie_privee = Partie.objects.filter(organise_par=profil, visibilite = Visibilite.Privee, etat_demarrage = False, etat_validation=True, etat_suppression=False).first()

            participation_en_cours = Participation.objects.filter(profil = profil, partie__etat_fin = False, partie__etat_validation=True, partie__etat_suppression=False, etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False).first()
            
            if participation_en_cours:
                partie_en_cours = participation_en_cours.partie
                return redirect(reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), partie_en_cours.code]))
            
            # Afficher les informations du compte social
            # print(profil)


        except Profil.DoesNotExist:
            print("L'utilisateur n'a pas de compte social lié à Facebook")

    if next_url != '/' and next_url != '':
        return redirect(next_url)
    
    # messages.error(request, "La partie n'existe pas.")
    
    return render(request, 'index.html', locals())


'''a supprimer en prod'''
def login_demo_xyz(request):
    email = request.GET.get('email', "amorosomai@yahoo.fr") 
    user = User.objects.filter(email=email).first()
    login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])
    return redirect(reverse('index'))



'''Avoir une partie privee via code'''
@login_required
def api_get_partie_privee_via_by_code(request):
    # dd(request)
    data = {}
    if request.method == 'GET':
        # no need to do this
        # request_csrf_token = request.POST.get('csrfmiddlewaretoken', '')
        code_partie_privee = request.GET.get('code_partie_privee')  
        # dd(code_partie_privee)   
        partie = Partie.objects.filter(code=code_partie_privee, etat_demarrage = False, etat_validation=True, etat_suppression=False, visibilite=Visibilite.Privee).first() #,visibilite-=Visibilite.Privee) 
        # answers_list = Answer.objects.filter(is_active=True, question__pub__uuid__exact=uuid).values()
        config = CurrentConfig()
        if partie:
            data = {
                'mise': partie.montant_mise,
                'nombre_participants': partie.nombre_participants,
                'gain': partie.montant_cagnotte,
                'minimum_depot': config.minimum_depot if config and config.minimum_depot else 100,
                'solde': ContextConfig(request)['solde'],
                'currency': config.currency if config and config.currency else "FCFA",
                # 'answers': list(answers_list),
            }
    return JsonResponse(data) 


# misons afin de participer a une partie
@login_required
def participer_partie(request, leurre, type, code):
    config = CurrentConfig()
    profil = ContextConfig(request)['profil']  # Assurez-vous que 'profil' existe dans ContextConfig
    solde = ContextConfig(request)['solde']  # Stocker le solde dans une variable pour éviter d'appeler plusieurs fois
    response = reverse('index')
    if type in ["Public", "public", Visibilite.Public]:
        type = Visibilite.Public
    else:
        type = Visibilite.Privee
    try:
        # Récupérer les données de la partie
        partie = Partie.objects.get(
            code=code, visibilite=type, etat_demarrage=False, 
            etat_validation=True, etat_suppression=False
        )

        # Vérifier s'il y a des places disponibles
        if partie.places_disponibles <= 0:
            raise ValueError("Nombre de participants atteint")

        # Vérifier si le profil a assez de solde pour la mise
        if solde < partie.montant_mise:
            raise ValueError("Solde insuffisant")

        # Vérifier que l'utilisateur ne participe pas déjà à une autre partie en cours
        participation_en_cours = Participation.objects.filter(
            profil=profil, 
            partie__etat_fin=False, partie__etat_validation=True, partie__etat_suppression=False, 
            etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
        ).first()

        if participation_en_cours:
            raise ValueError("Vous participez déjà à une autre partie en cours.")

        # Si tout est bon, créer une nouvelle participation
        participation = Participation(
            partie=partie,
            profil=profil
        )
        participation.save()

        # Créer une transaction de mise
        transaction_mise = Transaction(
            config=config,
            mise=partie.montant_mise,
            montant=(-1)*partie.montant_mise,
            etat_validation=True,
            description="Mise pour une partie",
            type=TypeTransaction.Mise,  # Assurez-vous que TypeTransaction.Mise est bien défini
            type_api="Système",
            partie=partie,
            profil=profil
        )
        transaction_mise.save()
        
        # Rediriger vers la page de la partie
        response = reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), code])
                  
        if partie.places_disponibles > 0 and partie.visibilite == Visibilite.Public:
            # envoyons un mail pour signaler demarrage partie
            send_state_mail(["amosk.consulting@gmail.com","bakarballo@gmail.com"], "Jeu #{} lancé par {}".format(code, profil.code), "0", request.build_absolute_uri(reverse('participation_bot', args=[code])))
            # notification télégramme
            text_app_name = partie.config.app_name if partie.config else "Lucongo"
            text_currency = partie.config.currency if partie.config and partie.config.currency else "FCFA"

            text_mise = intcomma(floatformat(partie.montant_mise, -2))
            text_gain = intcomma(floatformat(partie.montant_cagnotte, -2))
            
            siege_social = ContextConfig(request)['siege_social']

            if siege_social == "RDC":

                text_body = (
                                "<b>🎲🎮 Nouvelle partie lancée !</b>"
                                "\n\nUn joueur attend un adversaire sur {}♟️ \n"
                                "Mise : {} {} \n"
                                "Gain : {} {} \n"
                                "👉 <b>Rejoins le et défie le maintenant en cliquant sur :</b> \n"
                                "<a href='{}'>🔗 {}.com</a>"
                                "\n\n\n<b>🎲🎮 Lisano ya sika ebandi!</b>"
                                "\n\nMosani moko azali kozela monguna na {}♟️ \n"
                                "Pari: {} {} \n"
                                "Litomba: {} {} \n"
                                "👉 <b>Sangisa ye pe défier ye sikoyo na ko cliquer na:</b> \n"
                                "<a href='{}'>🔗 {}.com</a>".format(
                                    text_app_name, 
                                    text_mise,
                                    text_currency,
                                    text_gain,
                                    text_currency,
                                    request.build_absolute_uri(response),
                                    text_app_name,
                                    text_app_name, 
                                    text_mise,
                                    text_currency,
                                    text_gain,
                                    text_currency,
                                    request.build_absolute_uri(response),
                                    text_app_name)
                            )
            else:
                text_body = (
                                "<b>🎲🎮 Nouvelle partie lancée !</b>"
                                "\n\nUn joueur attend un adversaire sur {}♟️ \n"
                                "Mise : {} {} \n"
                                "Gain : {} {} \n"
                                "👉 <b>Rejoins le et défie le maintenant en cliquant sur :</b> \n"
                                "<a href='{}'>🔗 {}.com</a>".format(
                                    text_app_name, 
                                    text_mise,
                                    text_currency,
                                    text_gain,
                                    text_currency,
                                    request.build_absolute_uri(response),
                                    text_app_name)
                            )

            send_telegram_message(request, text_body, code)
            
            # notification push
            url = request.build_absolute_uri(reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), partie.code]))
            notification_partie_disponible.delay(partie.code, url, 'new')
            notification_partie_disponible.apply_async(
                                                args=[partie.code, url, 'old'], 
                                                countdown=120  # 300 secondes = 5 minutes
                                            )
            
            # ne faisons pas attendre plus longtemps activons le bot
            """             
            if partie.places_disponibles == 1:
                executer_bot_navigation.apply_async(
                    args=[request.build_absolute_uri(reverse('participation_bot', args=[code]))],
                    countdown=60 #270  # 180 secondes = 4 minutes 30
                )
                """ 
    except Partie.DoesNotExist:
        # Gérer l'erreur si la partie n'existe pas
        messages.error(request, "Cette partie n’est plus disponible. Lance une nouvelle partie pour continuer à jouer 🎮")
        #return redirect('error_page')  # Redirigez vers une page d'erreur ou l'index si nécessaire

    except ValueError as e:
        # Gérer les exceptions liées aux vérifications
        messages.error(request, str(e))  # Afficher le message d'erreur correspondant
        #return redirect('error_page')  # Rediriger vers une page d'erreur

    return redirect(response)


# creons une partie privee et misons automatiquement afin de participer
@login_required
def creer_partie_privee(request, nombre_participants, leurre, montant_mise):
    
    config = CurrentConfig()
    profil = ContextConfig(request)['profil']  # Assurez-vous que 'profil' existe dans ContextConfig
    solde = ContextConfig(request)['solde']  # Stocker le solde dans une variable pour éviter d'appeler plusieurs fois
    response = reverse('index')
    montant_mise = int(montant_mise)
    nombre_participants = int(nombre_participants)
    montant_cagnotte = DetermineCagnotte(montant_mise, nombre_participants, CurrentTauxCommission().taux if CurrentTauxCommission() and CurrentTauxCommission().taux else None)
    montant_commission = DetermineCommission(montant_mise, nombre_participants, CurrentTauxCommission().taux if CurrentTauxCommission() and CurrentTauxCommission().taux else None)

    try:
        # Récupérer la mise correspondante
        mise = Mise.objects.get(
            montant=montant_mise, nombre_minimum__lte=nombre_participants, 
            etat_validation=True, etat_suppression=False, visibilite__in=[Visibilite.Privee, None]
        )

        # Vérifier si le profil a assez de solde pour la mise
        if solde < montant_mise:
            raise ValueError("Solde insuffisant")

        # Vérifier que l'utilisateur ne participe pas déjà à une autre partie en cours
        participation_en_cours = Participation.objects.filter(
            profil=profil, 
            partie__etat_fin=False, partie__etat_validation=True, partie__etat_suppression=False, 
            etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
        ).first()

        if participation_en_cours:
            raise ValueError("Vous participez déjà à une autre partie en cours.")

        # Si tout est bon, créer une nouvelle partie puis une participation
        partie = Partie(
            config = config,
            delai_tour = config.delai_tour if config and config.delai_tour else None,
            mise = mise,
            montant_mise = montant_mise,
            nombre_participants = nombre_participants,
            montant_cagnotte = montant_cagnotte,
            montant_commission = montant_commission,
            taux_comission = CurrentTauxCommission(),
            visibilite = Visibilite.Privee,
            organise_par = profil
        )
        partie.save()
            
        participation = Participation(
            partie=partie,
            profil=profil
        )
        participation.save()

        # Créer une transaction de mise
        transaction_mise = Transaction(
            config=config,
            mise=montant_mise,
            montant=(-1)*montant_mise,
            etat_validation=True,
            description="Mise pour une partie",
            type=TypeTransaction.Mise,  # Assurez-vous que TypeTransaction.Mise est bien défini
            type_api="Système",
            partie=partie,
            profil=profil
        )
        transaction_mise.save()
        
        # Rediriger vers la page de la partie
        response = reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), partie.code])

    except Mise.DoesNotExist:
        # Gérer l'erreur si la partie n'existe pas
        messages.error(request, "Cette mise n'est pas possible.")
        #return redirect('error_page')  # Redirigez vers une page d'erreur ou l'index si nécessaire

    except ValueError as e:
        # Gérer les exceptions liées aux vérifications
        messages.error(request, str(e))  # Afficher le message d'erreur correspondant
        #return redirect('error_page')  # Rediriger vers une page d'erreur

    return redirect(response)


# accedons a la partie avec legitimite
@login_required
def index_partie(request, leurre, code):
    config = CurrentConfig()
    profil = ContextConfig(request)['profil']
    try:
        # Récupérer la partei
        partie = Partie.objects.get(
            code = code, etat_fin = False, 
            etat_validation=True, etat_suppression=False
            )
        
        # verifions qu'il participe a la partie en cours
        participation_en_cours_match = Participation.objects.filter(
            profil = profil, 
            partie = partie, 
            etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
            ).first()
        
        # ici tout est bon il accede à l'interface passé toutes les vérifications donc peut participer
        if participation_en_cours_match:
                    
            """           
            executer_bot_navigation.apply_async(
                args=[request.build_absolute_uri(reverse('participation_bot', args=[code]))],
                countdown=30  # 180 secondes = 4 minutes 30
            ) """
            return render(request, 'index_partie.html', locals())

        raise ValueError("Cette partie n’est plus disponible. Lance une nouvelle partie pour continuer à jouer 🎮")

    except Partie.DoesNotExist:
       messages.error(request, "Cette partie n’est plus disponible. Lance une nouvelle partie pour continuer à jouer 🎮")
    
    except ValueError as e:
        # Gérer les exceptions liées aux vérifications
        messages.error(request, str(e))  # Afficher le message d'erreur correspondant
        #return redirect('error_page')  # Rediriger vers une page d'erreur
    
    return redirect(reverse('index'))


# checking servant lorsque le joueur attend le demarrage du jeu
@login_required
def check_participation_et_partie(request, code_partie):

    response_data = {}

    peut_supprimer_participation = False

    profil = ContextConfig(request)['profil']  # Si le profil est lié à l'utilisateur
    
    # Vérification de la participation en cours
    participation_en_cours = Participation.objects.filter(
        profil=profil, 
        partie__code=code_partie,
        etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
    ).first()

    if participation_en_cours is None:
        return JsonResponse(response_data)
    
    # Récupération de la partie en cours
    partie_en_cours = Partie.objects.filter(
        pk=participation_en_cours.partie.pk,
        etat_fin=False, 
        etat_validation=True, 
        etat_suppression=False
    ).first()

    if partie_en_cours is None:
        return JsonResponse(response_data)

    # dernier membre ayant rejoint la partie pour voir le delais d'attente pour possible retrait
    last_participation = Participation.objects.filter(
        partie=partie_en_cours,
        etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
    ).order_by("-pk")
    if partie_en_cours.visibilite == Visibilite.Public:
        difference_delais = timezone.now() - last_participation.first().date_creation
        temps_derniere_participation = difference_delais.total_seconds() / 60
        if temps_derniere_participation >= 5:
            peut_supprimer_participation = True
    else:
        if partie_en_cours.organise_par != profil:
            difference_delais = timezone.now() - last_participation.first().date_creation
            temps_derniere_participation = difference_delais.total_seconds() / 60
            if temps_derniere_participation >= 5:
                peut_supprimer_participation = True
        else:
            if last_participation.count() == 1:
                    peut_supprimer_participation = True
    
    # Structure de la réponse
    response_data = {
        'participation_en_cours': True,
        'partie_en_cours': True,
        'partie_etat_demarrage': partie_en_cours.etat_demarrage,
        'places_disponibles': partie_en_cours.places_disponibles,
        'peut_supprimer_participation': peut_supprimer_participation
    }

    return JsonResponse(response_data)


# annuler participation au jeu quand c'est possible
@login_required
def annuler_participation(request, code_partie):

    peut_supprimer_participation = False

    profil = ContextConfig(request)['profil']  # Si le profil est lié à l'utilisateur

    config = CurrentConfig()
    
    # Vérification de la participation en cours
    participation_en_cours = Participation.objects.filter(
        profil=profil, 
        partie__code=code_partie,
        etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
    ).first()

    if participation_en_cours is None:
        return redirect(reverse('index'))
    
    # Récupération de la partie en cours
    partie_en_cours = Partie.objects.filter(
        pk=participation_en_cours.partie.pk,
        etat_demarrage=False, 
        etat_fin=False, 
        etat_validation=True, 
        etat_suppression=False
    ).first()

    if partie_en_cours is None:
        return redirect(reverse('index'))

    # dernier membre ayant rejoint la partie pour voir le delais d'attente pour possible retrait
    last_participation = Participation.objects.filter(
        partie=partie_en_cours,
        etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False
    ).order_by("-pk")
    if partie_en_cours.visibilite == Visibilite.Public:
        difference_delais = timezone.now() - last_participation.first().date_creation
        temps_derniere_participation = difference_delais.total_seconds() / 60
        if temps_derniere_participation >= 5:
            peut_supprimer_participation = True
    else:
        if partie_en_cours.organise_par != profil:
            difference_delais = timezone.now() - last_participation.first().date_creation
            temps_derniere_participation = difference_delais.total_seconds() / 60
            if temps_derniere_participation >= 5:
                peut_supprimer_participation = True
        else:
            if last_participation.count() == 1:
                    peut_supprimer_participation = True

    # tous les feux sont au vert on supprime la partie
    if peut_supprimer_participation == True:

        try:
            api_url = f"{config.gameplay_backend_url}/api/rooms/remove-player" if config and config.gameplay_backend_url else "http://localhost:8080/api/rooms/remove-player"

            # dd(data)

            headers = {
                #"Authorization": f"Bearer {BEARER_TOKEN}",
                "Content-Type": "application/json"
            }

            data = {
                "roomName": str(partie_en_cours.code), #24092024220722011294"", #partie_en_cours.code,
                "sessionID": str(participation_en_cours.uuid) #"36122024113608592351" # 
            }
            
            # Appel de l'API en utilisant la méthode POST avec les données JSON et les en-têtes
            response = requests.post(api_url, json=data, headers=headers)
            
            #return JsonResponse(response, safe=False)

            # return json.loads(response.content)

            # Vérification du statut de la réponse
            if response.status_code == 200:

                participation_en_cours.etat_validation = False
                participation_en_cours.etat_suppression = True
                participation_en_cours.save()
                # remboursons la mise
                transaction_mise = Transaction(
                    config=config,
                    depot=partie_en_cours.montant_mise,
                    montant=partie_en_cours.montant_mise,
                    etat_validation=True,
                    description="Remboursement de mise pour une participation annulée.",
                    type=TypeTransaction.Depot,  # Assurez-vous que TypeTransaction.Mise est bien défini
                    type_api="Système",
                    partie=partie_en_cours,
                    profil=profil
                )
                transaction_mise.save()
                
                if partie_en_cours.nombre_participants == partie_en_cours.places_disponibles and partie_en_cours.visibilite == Visibilite.Public:
                    # delete notification télégramme
                    delete_telegram_message(request, partie_en_cours.message_telegram_id)

            else:
                response = {
                'statut': 1,
                'message': 'TRAITEMENT ERREUR',
                'data': {
                    'description': str(response)
                    }
                }
                messages.error(request, str(response))           
                # La réponse ne correspond pas à ce qui est attendu
                # return JsonResponse({"error": "Erreur lors de l'envoie du sinistre sur VEOS"}, status=500, safe=False)
                # raise ValueError("Erreur lors de l'envoie du sinistre sur VEOS")
                # Si la requête n'a pas réussi, retournez None ou une valeur par défaut selon votre cas
                # return JsonResponse({"error": ""}, status=500)

        except Exception as e:
            # Une erreur s'est produite lors du chargement 
            response = {
            'statut': 1,
            'message': 'TRAITEMENT ERREUR',
            'data': {
                'description': str(e)
                }
            }
            messages.error(request, str(response))           
            # return response
            # return JsonResponse(f"Erreur lors du chargement JSON : {e}", safe=False)
            # raise ValueError(f"Erreur lors du chargement JSON : {e}")

    return redirect(reverse('index'))


#mise a jour partie API
@csrf_exempt
def api_update_room_info(request):
    if request.method == 'POST':
        try:
            
            config = CurrentConfig()
     
            # Parse les données JSON envoyées
            data = json.loads(request.body)
            room_name = data.get('eventRoomName') #code
            event_type = data.get('eventType') #etat_demarrage #etat_fin 
            player_name = data.get('eventPlayerName') #"" ou code (etat fin) 

            # Ajoutez votre logique de traitement ici
            print(f"Received event '{event_type}' for room '{room_name}' and with player '{player_name}'")

            partie = Partie.objects.filter(code=room_name, etat_validation=True, etat_suppression=False).first()
            
            player = Profil.objects.filter(code=player_name).first()

            participations = Participation.objects.filter(partie=partie, etat_fin=False, 
                                                               etat_exclusion=False, etat_validation=True, 
                                                               etat_suppression=False)

            if partie and partie.etat_demarrage is False and event_type == "etat_demarrage":
                
                partie.date_demarrage = timezone.now()
                partie.etat_demarrage = True
                partie.save()
                
                for participation in participations:
                
                    visiteur = Visiteur.objects.filter(profil=participation.profil, etat_validation=True, 
                                                        etat_suppression=False).order_by("-pk").first()
                
                    participation.date_demarrage = timezone.now()
                    participation.etat_demarrage = True
                    participation.save()

                    # notification push particpants                
                    if visiteur and participation.profil != player:
                        url = request.build_absolute_uri(reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), partie.code]))
                        send_notification_to_device(visiteur.visiteur_id, participation.profil.pk, "Démarrage de la partie", f"Ta partie {partie} vient de démarrer ; assure-toi de garder la plateforme {config.app_name if config else 'Ludo-Round'} active pour participer !", url)

                #suppression notification telegram
                if partie.message_telegram_id:
                    delete_telegram_message(request, partie.message_telegram_id)

            if partie and partie.etat_demarrage is True and partie.etat_fin is False and event_type == "etat_fin":
                
                partie.date_fin = timezone.now()
                partie.etat_fin = True
                partie.vainqueur = player
                partie.save()

                for participation in participations:
                   
                    participation.date_fin = timezone.now()
                    participation.etat_fin = True
                    
                    if participation.profil == player:
                    
                        participation.etat_victoire = True
                        # deposons le gain du gagnant
                    
                        if player.type_profil == TypeProfil.Physique:
                    
                            transaction_mise = Transaction(
                                config=config,
                                gain=partie.montant_cagnotte,
                                montant=partie.montant_cagnotte,
                                etat_validation=True,
                                description=f"Victoire à la partie : {partie}.",
                                type=TypeTransaction.Gain,  # Assurez-vous que TypeTransaction.Mise est bien défini
                                type_api="Système",
                                partie=partie,
                                profil=player
                            )
                            transaction_mise.save()

                    participation.save()

                    visiteur = Visiteur.objects.filter(profil=participation.profil, etat_validation=True, 
                                                        etat_suppression=False).order_by("-pk").first()
                    if visiteur:
                        url = request.build_absolute_uri(reverse('player:player_dashboard'))
                        send_notification_to_device(visiteur.visiteur_id, participation.profil.pk, "Fin de la partie", f"Ta partie {partie} vient de finir. Le vainqueur est : {partie.vainqueur.code} !", url)

            # Réponse de succès
            return JsonResponse({"message": "Room info received and processed."}, status=200)
        except Exception as e:
            print(f"Error processing room info: {str(e)}")
            return JsonResponse({"error": "Failed to process room info."}, status=500)
    return JsonResponse({"error": "Invalid request method."}, status=400)


# permet de generer des parties pour l'utilisateur et accessible pour tout le reseau
def generation_parties(request):
    
    liste_mises = Mise.objects.filter(etat_validation=True, etat_suppression=False)
    
    choix_parties_privees = []

    # parcourons les mises pour creer des parties ou recuperons celles en attentes en fonction
    for mise in liste_mises:
        nombre_max = mise.nombre_maximum if mise.nombre_maximum else 4
        for nombre_participants in range(mise.nombre_minimum,5):
            if nombre_participants >= 2 and nombre_participants <= nombre_max:

                #montant
                montant_cagnotte = DetermineCagnotte(mise.montant, nombre_participants, CurrentTauxCommission().taux if CurrentTauxCommission() and CurrentTauxCommission().taux else None)
                montant_commission = DetermineCommission(mise.montant, nombre_participants, CurrentTauxCommission().taux if CurrentTauxCommission() and CurrentTauxCommission().taux else None)
                
                #config 
                config = CurrentConfig()
                
                #choix pour creation de partie
                if mise.visibilite in [Visibilite.Privee, None]:
                    choix_parties_privees.append({
                        "mise":mise,
                        "nombre_participants":nombre_participants,
                        "montant_cagnotte":montant_cagnotte,
                        "montant_commission":montant_commission,
                        "texte_option":"Mise : {} {} | {} | Gain : {} {}".format(intcomma(floatformat(mise.montant,-2)), config.currency if config and config.currency else "FCFA", "1 contre 1" if nombre_participants < 3 else "Joueurs : "+str(nombre_participants), intcomma(floatformat(montant_cagnotte,-2)), config.currency if config and config.currency else "FCFA"),
                        "valeur_option":"{};{};{};{};{}".format(mise.montant, nombre_participants, montant_cagnotte, ContextConfig(request)['solde'], config.minimum_depot if config and config.minimum_depot else 100)
                    })

                #gerons les parties par defaut
                if mise.visibilite in [Visibilite.Public, None]:
                    partie = Partie.objects.filter(nombre_participants=nombre_participants,
                                                montant_mise = mise.montant, 
                                                visibilite = Visibilite.Public, 
                                                etat_demarrage = False,
                                                etat_validation=True, etat_suppression=False).first()
                    if partie:
                        # partie deja existante donc en ligne
                        pass
                    else:
                        partie = Partie()
                        partie.config = config
                        partie.delai_tour = config.delai_tour if config and config.delai_tour else None
                        partie.mise = mise
                        partie.montant_mise = mise.montant
                        partie.nombre_participants = nombre_participants
                        partie.montant_cagnotte = montant_cagnotte
                        partie.montant_commission = montant_commission
                        partie.taux_comission = CurrentTauxCommission()
                        partie.save()

    return choix_parties_privees


# gestion de la connexion du bon profil en fonction de facebook
def checking_user(request, user, social_account, code_invitation):
    try:
        # Récupération des données Facebook si présentes
        email = user.email
        nom = prenom = id_facebook = None

        if social_account:
            facebook_data = social_account.extra_data
            nom = facebook_data.get('last_name')
            prenom = facebook_data.get('first_name')
            email = facebook_data.get('email') or email
            id_facebook = facebook_data.get('id')

        # Recherche du profil lié à l'utilisateur
        profil = Profil.objects.filter(user=user).first()

        if profil:
            # Mise à jour des informations du profil existant
            updated = False
            if email and profil.email != email:
                profil.email = email
                updated = True
            if nom and profil.nom != nom:
                profil.nom = nom
                updated = True
            if prenom and profil.prenom != prenom:
                profil.prenom = prenom
                updated = True
            if id_facebook and profil.id_facebook != id_facebook:
                profil.id_facebook = id_facebook
                updated = True
            if updated:
                profil.save()

        else:
            # Création d’un nouveau profil
            profil = Profil(
                user=user,
                email=email or '',
                nom=nom or '',
                prenom=prenom or '',
                id_facebook=id_facebook or '',
                date_validation=timezone.now()
            )

            # Traitement du code d’invitation
            if code_invitation:
                profil.code_invite_par = code_invitation
                invite_par = Profil.objects.filter(code=code_invitation, etat_suppression=False).first()
                if invite_par:
                    profil.invite_par = invite_par
                else:
                    profil.code_invite_par = ""

            profil.save()

    except Exception as e:
        # Log du message d’erreur
        messages.error(request, f"Une erreur est survenue lors de la configuration du profil : {str(e)}")
   


# enregistrement de l'appareil du visiteur """"
@csrf_exempt
def register_device(request):
    if request.method == "POST":
        try:
            # Charger le corps de la requête en tant que JSON
            data = json.loads(request.body)
            installation_id = data.get("installation_id")
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON data'}, status=400)

        if installation_id:
            # Vérifiez si cet identifiant d'appareil existe déjà
            visitor, created = Visiteur.objects.get_or_create(
                visiteur_id=installation_id,
                profil=ContextConfig(request)['profil']
            )

            if created:
                visitor.save()
                return JsonResponse({'message': 'Device Installation ID enregistré.'}, status=200)
            else:
                return JsonResponse({'message': 'Device Installation ID déjà existant.'}, status=200)

    return JsonResponse({'error': 'Invalid request'}, status=400)


@csrf_exempt
def save_fcm_token(request):

    data = json.loads(request.body)
    token = data.get("token")

    Visiteur.objects.update_or_create(
        profil=ContextConfig(request)['profil'],
        defaults={'token': token}
    )

    return JsonResponse({"status": "ok"})

def faq(request):
    choix_parties_privees = generation_parties(request)
    return render(request, 'faq.html', locals())


def privacy(request):
    choix_parties_privees = generation_parties(request)
    return render(request, 'privacy.html', locals())


def cgu(request):
    choix_parties_privees = generation_parties(request)
    return render(request, 'cgu.html', locals())

#supprimer en prod
def annuler(request):
    user = request.user
    if user.is_authenticated:
        try:
            # Récupérer les données de l'utilisateur à partir du modèle SocialAccount
            profil = Profil.objects.get(user=user)

            participation_en_cours = Participation.objects.filter(profil = profil, partie__etat_fin = False, partie__etat_validation=True, partie__etat_suppression=False, etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False)
                        
            for participation in participation_en_cours:
                participation.etat_exclusion = True
                participation.save()
                
                participation_bots_en_cours = Participation.objects.filter(partie=participation.partie, profil__type_profil = TypeProfil.Bot, partie__etat_fin = False, partie__etat_validation=True, partie__etat_suppression=False, etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False)
                if participation.partie.places_disponibles == participation.partie.nombre_participants - participation_bots_en_cours.count():
                    for participation_bot in participation_bots_en_cours:
                        participation_bot.etat_exclusion = True
                        participation_bot.save()

            return redirect(reverse('index'))
        except Profil.DoesNotExist:
            print("L'utilisateur n'a pas de compte social lié à Facebook")



class mysignup(SignupView):
    """Display the register form and handle user registration."""

    """ form_class = MemberRegisterForm
    #template_name = "phone_auth/signup.html"
    #success_url = reverse_lazy("phone_auth:phone_login")""" 

    def form_valid(self, form):
        dd(form)
        form.save(self.request)
        user = User.objects.get(email=form.cleaned_data['email'])
        if not user.username:
            user.username = user.email
            user.save()
        if form.errors:
            return render(self.request, self.template_name, context={"form": form})
        return super().form_valid(form)      
        
    """ def get_context_data(self, **kwargs):
        context=super(mysignup, self).get_context_data(**kwargs)
        context["next"]=self.request.GET.get('next', '/')
        return context""" 

    """ def get_success_url(self):
        redirect_to=reverse('checking_email', args=[str(self.request.POST['email'])])+'?next='+self.request.POST['next']
        " response = reverse('checking_email')
        response['Location'] += '?your=querystring'
        return response "
        "
        if are_all_cookies_accepted(self.request) == False:
            response = HttpResponseRedirect(redirect_to)
            accept_cookies(self.request, response, None)
            return response 
        "         
        return redirect_to""" 
     

def participation_bot(request, code_partie):

    logout(request)

    response = reverse('index')
    
    bot = None
    """     
    bot_profils = Profil.objects.filter(type_profil=TypeProfil.Bot, etat_validation=True, etat_suppression=False)
    for bot_profil in bot_profils:
        participation_bot_en_cours = Participation.objects.filter(profil = bot_profil, partie__code=code_partie, partie__etat_fin = False, partie__etat_validation=True, partie__etat_suppression=False, etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False)
        if participation_bot_en_cours.exists() :
            bot = bot_profil
            break
    login(request, bot.user, backend=settings.AUTHENTICATION_BACKENDS[0])
    response = reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), code_partie])
    return redirect(response)
         """
    try:
        # Récupérer les données de la partie
        partie = Partie.objects.get(
            code=code_partie, visibilite=Visibilite.Public, etat_demarrage=False, 
            etat_validation=True, etat_suppression=False
        )

        # Vérifier s'il y a des places disponibles
        if partie.places_disponibles <= 0:
            raise ValueError("Nombre de participants atteint")
        
        if partie.places_disponibles > 1:
            raise ValueError("Nombre de participants encore important")

        bot_profils = Profil.objects.filter(type_profil=TypeProfil.Bot, etat_validation=True, etat_suppression=False)

        for bot_profil in bot_profils:
            participation_bot_en_cours = Participation.objects.filter(profil = bot_profil, partie__etat_fin = False, partie__etat_validation=True, partie__etat_suppression=False, etat_fin=False, etat_exclusion=False, etat_validation=True, etat_suppression=False)
            if not participation_bot_en_cours.exists() :
                bot = bot_profil
                break
        
        # si on a toujours pas de bot dispo il faut en creer
        if bot is  None:
            now = datetime.datetime.now()
            # Convertir en une chaîne de caractères formatée
            text_now = now.strftime("%Y%m%d%H%M%S")
            user_data = {"username": text_now, "email": "{}@ludo-bot.com".format(text_now), "password": "{}bot123".format(text_now)}
            email_data ={"email": "{}@ludo-bot.com".format(text_now), "verified": 1, "primary":1}

            if not User.objects.filter(username=user_data['username']).exists():
                user = User.objects.create_user(
                    username=user_data['username'],
                    email=user_data['email'],
                    password=user_data['password'],
                )
                user.save()
            else:
                user = User.objects.filter(username=user_data['username']).first()

            if not EmailAddress.objects.filter(email=email_data['email']).exists() and email_data['email'] == user_data['email']:
                email = EmailAddress.objects.create(
                    email=email_data['email'],
                    verified=email_data['verified'],
                    primary=email_data['primary'],
                    user=user,
                )
                email.save()

            checking_user(request, user, None, '')

            bot = Profil.objects.get(user=user)
            bot.type_profil = TypeProfil.Bot
            bot.save()
        
        #authentifions le user
        login(request, bot.user, backend=settings.AUTHENTICATION_BACKENDS[0])

        # Si tout est bon, créer une nouvelle participation
        participation = Participation(
            partie=partie,
            profil=bot
        )
        participation.save()
        
        # Rediriger vers la page de la partie
        response = reverse('index_partie', args=[timezone.now().strftime('%d%m%Y%H%M%S%f'), code_partie])

    except Partie.DoesNotExist:
        # Gérer l'erreur si la partie n'existe pas
        messages.error(request, "La partie est terminée ou n'existe pas.")
        logger.error("Particpation avec le bot --- La partie est terminée ou n'existe pas.")
        #return redirect('error_page')  # Redirigez vers une page d'erreur ou l'index si nécessaire
    
    except Exception as e:
        logger.error('Erreur avec la participation du bot : {} ---------- {}'.format(e, traceback.format_exc()))

    return redirect(response)


def manifest(request):
    return JsonResponse({
        "name": env('APP_NAME'),
        "short_name": env('APP_SHORT_NAME'),
        "start_url": "/",
        "display": "standalone",
        "theme_color": env('THEME_COLOR'),
        "background_color": env('THEME_COLOR'),
        "id": "/",
        "navigationColor": env('THEME_COLOR'),
        "navigationColorDark": env('THEME_COLOR'),
        "icons": [
            {
                "src": f"/static/{env('ICON_PATH')}/icon-192.png",
                "sizes": "192x192",
                "type": "image/png"
            },
            {
                "src": f"/static/{env('ICON_PATH')}/icon-512.png",
                "sizes": "512x512",
                "type": "image/png"
            }],
        "screenshots": [
            {
                "src": f"/static/{env('SCREENSHOT_PATH')}/mobile-screenshot.png",
                "sizes": "1080x1920",
                "type": "image/png",
                "form_factor": "narrow"
            },
            {
                "src": f"/static/{env('SCREENSHOT_PATH')}/desktop-screenshot.png",
                "sizes": "1920x1080",
                "type": "image/png",
                "form_factor": "wide"
            }
        ]
    })


def service_worker(request):
    js = f"""
    const APP_NAME = "{env('APP_NAME')}";
    const APP_VERSION = "{env('APP_VERSION')}";
    const CACHE_NAME = APP_NAME.toLowerCase().replace(/\\s+/g, "-") + "-v" + APP_VERSION;

    const urlsToCache = [
    "/",
    "/manifest_json",
    "/static/front/css/style.css",
    "/static/dashboard/css/style.css",
    "/static/front/js/main.js",
    "/static/dashboard/js/main.js"
    ];

    // Installation
    self.addEventListener("install", event => {{
    event.waitUntil(
        caches.open(CACHE_NAME).then(cache => cache.addAll(urlsToCache))
    );
    }});

    // Fetch
    self.addEventListener("fetch", event => {{
    event.respondWith(
        caches.match(event.request).then(response => {{
        return response || fetch(event.request);
        }})
    );
    }});
    """
    return HttpResponse(js, content_type="application/javascript")


def assetlinks(request):
    """
    Génère dynamiquement le fichier /.well-known/assetlinks.json
    en fonction du .env (APP_NAME, PACKAGE_ID)
    """
    # Ces variables viennent du .env ou settings.py
    PACKAGE_ID = env('APP_PACKAGE_ID')        # ex: com.ludofric.www.twa
    CERT_FINGERPRINT = env('APP_SHA256_FINGERPRINT')  # SHA256 de ton keystore

    data = [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": PACKAGE_ID,
                "sha256_cert_fingerprints": [CERT_FINGERPRINT]
            }
        }
    ]
    return JsonResponse(data, safe=False)


def firebase_messaging_sw(request):
    js = f"""
        importScripts('https://www.gstatic.com/firebasejs/10.7.0/firebase-app-compat.js');
        importScripts('https://www.gstatic.com/firebasejs/10.7.0/firebase-messaging-compat.js');

        firebase.initializeApp({{
            apiKey: "{env('FIREBASE_API_KEY')}",
            authDomain: "{env('FIREBASE_DOMAIN')}",
            projectId: "{env('FIREBASE_PROJECT_ID')}",
            messagingSenderId: "{env('FIREBASE_SENDER_ID')}",
            appId: "{env('FIREBASE_APP_ID')}"
        }});

        const messaging = firebase.messaging();

        messaging.onBackgroundMessage(function(payload) {{
            const title = payload.data.title;
            const options = {{
                body: payload.data.body,
                icon: '/static/{env('ICON_PATH')}/icon-192.png',
                badge: '/static/{env('ICON_PATH')}/icon-192.png',
                data: {{
                    url: payload.data.url
                }}
            }};

            self.registration.showNotification(title, options);
        }});

        self.addEventListener('notificationclick', function(event) {{
            event.notification.close();

            const urlToOpen = new URL(
                event.notification.data?.url || "/",
                self.location.origin
            ).href;

            event.waitUntil(
                clients.matchAll({{
                    type: "window",
                    includeUncontrolled: true
                }}).then(function(clientList) {{

                    for (const client of clientList) {{
                        if (client.url === urlToOpen && 'focus' in client) {{
                            return client.focus();
                        }}
                    }}

                    return clients.openWindow(urlToOpen);
                }})
            );
        }});
    """

    return HttpResponse(js, content_type="application/javascript")


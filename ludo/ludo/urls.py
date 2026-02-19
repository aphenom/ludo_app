"""
URL configuration for ludo project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from .views import annuler, annuler_participation, api_get_partie_privee_via_by_code, assetlinks, cgu, check_participation_et_partie, connect_with_state, creer_partie_privee, facebook_login_with_state, faq, firebase_messaging_sw, index, index_partie, login_demo_xyz, manifest, save_fcm_token, service_worker, mysignup, participation_bot, participer_partie, privacy, register_device, api_update_room_info
from .cron import cron_transfert_cinetpay


urlpatterns = [

    path('', index, name='index'),
    #path('annuler/', annuler, name='annuler'),
    path('faq/', faq, name='faq'),
    path('privacy/', privacy, name='privacy'),
    path('cgu/', cgu, name='cgu'),
   
    path('connect_with_state/', connect_with_state, name='connect_with_state'),

    #a supprimer en prod
    path('login_demo_xyz/', login_demo_xyz, name='login_demo_xyz'),

    # Django admin
    path('admin/', admin.site.urls),

    # path('accounts/signup/', mysignup.as_view(), name='signup'),
    
    path('participer_partie/<str:leurre>/<str:type>/<str:code>/', participer_partie, name='participer_partie'),
    
    path('creer_partie_privee/<str:nombre_participants>/<str:leurre>/<str:montant_mise>/', creer_partie_privee, name='creer_partie_privee'),
    
    path('index_partie/<str:leurre>/<str:code>/', index_partie, name='index_partie'),
    
    path('check_participation_et_partie/<str:code_partie>/', check_participation_et_partie, name='check_participation_et_partie'),
    
    path('annuler_participation/<str:code_partie>/', annuler_participation, name='annuler_participation'),
    
    path('participation_bot/<str:code_partie>/', participation_bot, name='participation_bot'),

    path('api/update-room-info/', api_update_room_info, name='api_update_room_info'),

    # path('facebook-login/', facebook_login_with_state, name='facebook_login_with_state'),
    
    # path('accounts/login/', facebook_login_with_state, name='facebook_login_with_state'),
    
    path('api/api_get_partie_privee_via_by_code/', api_get_partie_privee_via_by_code, name='api_get_partie_privee_via_by_code'),
    
    path('api/register_device/', register_device, name='register_device'),

    # path('accounts/facebook/login/callback/', custom_login_redirect, name='custom_login_redirect'),

    # Rediriger la connexion normale vers Facebook
    # path('accounts/login/', custom_login_redirect),

    # Allauth URLs pour l'authentification
    path('accounts/', include('allauth.urls')),

    path('tinymce/', include('tinymce.urls')),

    path('player/', include('player.urls')),

    path('cron/cron_transfert_cinetpay/', cron_transfert_cinetpay, name='cron_transfert_cinetpay'),

    path("manifest_json/", manifest, name="manifest"),
    
    path("sw_js/", service_worker, name="service-worker"),
    
    path('.well-known/assetlinks.json', assetlinks, name='assetlinks'),
   
    path("firebase-messaging-sw.js/", firebase_messaging_sw, name="firebase-messaging-sw"),
    
    path("save_fcm_token/", save_fcm_token, name="save-fcm-token"),
    
    #path("offline", offline, name="service-offline"),
    
]

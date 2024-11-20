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
from .views import annuler, annuler_participation, api_get_partie_privee_via_by_code, cgu, check_participation_et_partie, creer_partie_privee, facebook_login_with_state, faq, index, index_partie, index_partie_bot, list_active_bots, participer_partie, privacy, register_device, start_bot_host, stop_bot


urlpatterns = [

    path('', index, name='index'),
    path('annuler/', annuler, name='annuler'),
    path('faq/', faq, name='faq'),
    path('privacy/', privacy, name='privacy'),
    path('cgu/', cgu, name='cgu'),

    # Django admin
    path('admin/', admin.site.urls),

    
    path('participer_partie/<str:leurre>/<str:type>/<str:code>/', participer_partie, name='participer_partie'),
    
    path('creer_partie_privee/<str:nombre_participants>/<str:leurre>/<str:montant_mise>/', creer_partie_privee, name='creer_partie_privee'),
    
    path('index_partie/<str:leurre>/<str:code>/', index_partie, name='index_partie'),
    
    path('check_participation_et_partie/<str:code_partie>/', check_participation_et_partie, name='check_participation_et_partie'),
    
    path('annuler_participation/<str:code_partie>/', annuler_participation, name='annuler_participation'),

    #path('bots/list/', list_active_bots, name='list_active_bots'),
    #path('bots/start/', start_bot, name='start_bot'),
    #path('bots/start_bot_host/', start_bot_host, name='start_bot_host'),
    #path('bots/stop/<str:bot_id>/', stop_bot, name='stop_bot'),
    path('bots/start/<str:room_id>/', start_bot_host, name='start_bot_host_id'),
    path('bots/stop/<str:room_id>/<int:pid>/', stop_bot, name='stop_bot_host_id'),
    path('index_partie_bot/<str:code>/', index_partie_bot, name='index_partie_bot'),
    path('bots/list_active_bots/', list_active_bots, name='list_active_bots_host'),

    # path('facebook-login/', facebook_login_with_state, name='facebook_login_with_state'),
    
    path('accounts/login/', facebook_login_with_state, name='facebook_login_with_state'),
    
    path('api/api_get_partie_privee_via_by_code/', api_get_partie_privee_via_by_code, name='api_get_partie_privee_via_by_code'),
    
    path('api/register_device/', register_device, name='register_device'),

    # path('accounts/facebook/login/callback/', custom_login_redirect, name='custom_login_redirect'),

    # Rediriger la connexion normale vers Facebook
    # path('accounts/login/', custom_login_redirect),

    # Allauth URLs pour l'authentification
    path('accounts/', include('allauth.urls')),

    path('tinymce/', include('tinymce.urls')),

    path('player/', include('player.urls')),
]

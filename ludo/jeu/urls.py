from django.urls import path

from . import views

app_name = 'jeu'

urlpatterns = [
    path('', views.accueil, name='accueil'),
    path('jouer/ordinateur/', views.mode_bot, name='bot'),
    path('jouer/creer/', views.creer, name='creer'),
    path('p/<str:code>/', views.salle, name='salle'),
    path('p/<str:code>/rejoindre/', views.rejoindre, name='rejoindre'),
    path('p/<str:code>/quitter/', views.quitter, name='quitter'),
    path('p/<str:code>/jouer/', views.jouer, name='jouer'),
    path('p/<str:code>/resultat/', views.resultat, name='resultat'),
    path('mes-parties/', views.historique, name='historique'),
    path('api/partie/<str:code>/etat/', views.etat, name='etat'),
    path('api/jeu/evenement/', views.api_evenement, name='api_evenement'),
]

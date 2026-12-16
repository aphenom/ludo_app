from django.urls import path

from . import connexion, views

app_name = 'player'

urlpatterns = [
    path('connexion/', connexion.connexion, name='connexion'),
    path('connexion/code/', connexion.connexion_code, name='connexion_code'),
    path('connexion/whatsapp/', connexion.connexion_whatsapp, name='connexion_whatsapp'),
    path('connexion/whatsapp/etat/', connexion.connexion_whatsapp_etat, name='connexion_whatsapp_etat'),
    path('whatsapp/webhook/', views.whatsapp_webhook, name='whatsapp_webhook'),
    path('connexion/inscription/', connexion.connexion_inscription, name='connexion_inscription'),
    path('portefeuille/', views.portefeuille, name='portefeuille'),
    path('portefeuille/bonus/', views.bonus_quotidien, name='bonus'),
    path('portefeuille/depot/', views.depot, name='depot'),
    path('portefeuille/retrait/', views.retrait, name='retrait'),
    path('profil/', views.profil, name='profil'),
    path('profil/pause/', views.pause, name='pause'),
    path('paiement/cinetpay/notification/', views.cinetpay_notification, name='cinetpay_notification'),
    path('paiement/jeko/retour/', views.jeko_retour, name='jeko_retour'),
    path('paiement/jeko/webhook/', views.jeko_webhook, name='jeko_webhook'),
    path('pages/<slug:slug>/', views.page, name='page'),
]

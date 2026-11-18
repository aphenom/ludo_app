from django.urls import path

from . import views

app_name = 'player'

urlpatterns = [
    path('portefeuille/', views.portefeuille, name='portefeuille'),
    path('portefeuille/bonus/', views.bonus_quotidien, name='bonus'),
    path('portefeuille/depot/', views.depot, name='depot'),
    path('portefeuille/retrait/', views.retrait, name='retrait'),
    path('profil/', views.profil, name='profil'),
    path('profil/pause/', views.pause, name='pause'),
    path('paiement/cinetpay/notification/', views.cinetpay_notification, name='cinetpay_notification'),
    path('pages/<slug:slug>/', views.page, name='page'),
]

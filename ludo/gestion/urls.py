from django.urls import path

from . import views

app_name = 'gestion'

urlpatterns = [
    path('', views.tableau_de_bord, name='tdb'),
    path('configuration/', views.configuration, name='configuration'),
    path('parties/', views.parties, name='parties'),
    path('parties/<str:code>/', views.partie, name='partie'),
    path('parties/<str:code>/action/', views.partie_action, name='partie_action'),
    path('joueurs/', views.joueurs, name='joueurs'),
    path('joueurs/<int:pk>/', views.joueur, name='joueur'),
    path('joueurs/<int:pk>/action/', views.joueur_action, name='joueur_action'),
    path('transactions/', views.transactions, name='transactions'),
    path('paiements/', views.paiements, name='paiements'),
    path('paiements/<int:pk>/action/', views.paiement_action, name='paiement_action'),
    path('fidelite/', views.fidelite, name='fidelite'),
    path('notifications/', views.notifications, name='notifications'),
]

from django.urls import path

from . import views

app_name = 'engagement'

urlpatterns = [
    path('defi/', views.defi, name='defi'),
    path('defi/jouer/', views.defi_jouer, name='defi_jouer'),
]

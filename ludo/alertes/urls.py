from django.urls import path

from . import views

app_name = 'alertes'

urlpatterns = [
    path('sw.js', views.service_worker, name='service_worker'),
    path('manifest.webmanifest', views.manifest, name='manifest'),
    path('hors-ligne/', views.hors_ligne, name='hors_ligne'),
    path('.well-known/assetlinks.json', views.assetlinks, name='assetlinks'),
    path('api/push/config/', views.push_config, name='push_config'),
    path('api/push/abonner/', views.push_abonner, name='push_abonner'),
    path('api/push/fcm/', views.push_fcm, name='push_fcm'),
    path('api/push/desabonner/', views.push_desabonner, name='push_desabonner'),
    path('api/notifications/', views.non_lues, name='non_lues'),
    path('notifications/', views.centre, name='centre'),
    path('notifications/rappels/', views.rappels, name='rappels'),
    path('notifications/<int:pk>/', views.ouvrir, name='ouvrir'),
    path('cron/rappels/', views.cron_rappels, name='cron_rappels'),
]

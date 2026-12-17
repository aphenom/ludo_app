from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from player.connexion import ancienne_inscription

admin.site.site_header = 'BetLudo – administration technique'
admin.site.site_title = 'BetLudo admin'

urlpatterns = [
    path('admin/', admin.site.urls),
    path('gestion/', include('gestion.urls')),
    path('accounts/signup/', ancienne_inscription),
    path('accounts/', include('allauth.urls')),
    path('', include('alertes.urls')),
    path('', include('engagement.urls')),
    path('tinymce/', include('tinymce.urls')),
    path('', include('player.urls')),
    path('', include('jeu.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

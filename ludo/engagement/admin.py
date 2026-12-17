from django.contrib import admin

from .models import Defi, DefiEssai, MissionJour, Serie


@admin.register(Defi)
class DefiAdmin(admin.ModelAdmin):
    list_display = ('date', 'debut', 'fin', 'essais', 'cloture', 'gains_verses')


@admin.register(DefiEssai)
class DefiEssaiAdmin(admin.ModelAdmin):
    list_display = ('defi', 'profil', 'score', 'victoire', 'date_fin')
    raw_id_fields = ('profil', 'partie')


@admin.register(Serie)
class SerieAdmin(admin.ModelAdmin):
    list_display = ('profil', 'actuelle', 'record', 'dernier_jour')
    raw_id_fields = ('profil',)


@admin.register(MissionJour)
class MissionJourAdmin(admin.ModelAdmin):
    list_display = ('profil', 'date', 'code', 'progres', 'objectif', 'terminee_le')
    list_filter = ('code', 'date')
    raw_id_fields = ('profil',)

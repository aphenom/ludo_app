from django.contrib import admin

from .models import EvenementPartie, Participation, Partie


class ParticipationInline(admin.TabularInline):
    model = Participation
    extra = 0
    readonly_fields = ('profil', 'est_bot', 'pseudo', 'siege', 'couleur', 'statut', 'coups_auto')
    can_delete = False


@admin.register(Partie)
class PartieAdmin(admin.ModelAdmin):
    list_display = ('code', 'type', 'devise', 'nombre_joueurs', 'mise', 'statut', 'date_creation')
    list_filter = ('type', 'statut', 'devise')
    search_fields = ('code', 'participations__pseudo')
    inlines = [ParticipationInline]
    readonly_fields = [f.name for f in Partie._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(EvenementPartie)
class EvenementPartieAdmin(admin.ModelAdmin):
    list_display = ('date', 'partie', 'type', 'auteur')
    list_filter = ('type',)
    search_fields = ('partie__code',)

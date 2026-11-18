from django.contrib import admin

from .models import Config, PalierMise


@admin.register(Config)
class ConfigAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not Config.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PalierMise)
class PalierMiseAdmin(admin.ModelAdmin):
    list_display = ('montant', 'actif', 'pour_bot', 'pour_multijoueur')
    list_editable = ('actif', 'pour_bot', 'pour_multijoueur')

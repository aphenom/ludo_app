from django.contrib import admin

from .models import DemandePaiement, Portefeuille, Profil, Transaction


@admin.register(Profil)
class ProfilAdmin(admin.ModelAdmin):
    list_display = ('pseudo', 'user', 'contact', 'pays_residence', 'bloque', 'date_creation')
    search_fields = ('pseudo', 'user__username', 'nom', 'prenom', 'code')
    list_filter = ('bloque', 'pays_residence')
    raw_id_fields = ('user', 'invite_par')


@admin.register(Portefeuille)
class PortefeuilleAdmin(admin.ModelAdmin):
    list_display = ('profil', 'solde_reel', 'solde_jetons', 'date_modification')
    search_fields = ('profil__pseudo',)
    readonly_fields = ('profil', 'solde_reel', 'solde_jetons')

    def has_add_permission(self, request):
        return False


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('date_creation', 'code', 'profil', 'type', 'devise', 'montant', 'solde_apres', 'partie')
    list_filter = ('type', 'devise')
    search_fields = ('code', 'profil__pseudo', 'partie__code')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DemandePaiement)
class DemandePaiementAdmin(admin.ModelAdmin):
    list_display = ('date_creation', 'reference', 'profil', 'type', 'montant', 'operateur', 'statut')
    list_filter = ('type', 'statut', 'operateur')
    search_fields = ('reference', 'profil__pseudo', 'reference_externe')
    readonly_fields = ('reference', 'profil', 'type', 'montant', 'frais', 'statut')

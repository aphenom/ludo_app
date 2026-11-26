from django import forms
from django.forms import modelformset_factory

from core.models import Config, Devise, PalierMise

GROUPES_CONFIG = [
    ('Mode de jeu', ['mode_argent_reel', 'jeu_ouvert', 'activer_bot', 'activer_privee', 'activer_publique',
                     'numero_agrement', 'societe']),
    ('Économie', ['taux_commission', 'multiplicateur_bot', 'mise_min', 'mise_max', 'mise_libre', 'devise_affichage']),
    ('Jetons (mode virtuel)', ['jetons_bienvenue', 'jetons_quotidiens', 'bonus_parrainage']),
    ('Dépôts et retraits (argent réel)', ['etat_depot', 'etat_retrait',
                                          'minimum_depot', 'minimum_retrait', 'plafond_depot_jour',
                                          'frais_retrait_pct', 'fournisseur_paiement', 'numero_depot_manuel',
                                          'transaction_api_url', 'transaction_api_id', 'transaction_api_key',
                                          ]),
    ('Règles de partie', ['delai_tour', 'delai_attente_min', 'rejouer_sur_six', 'sortie_sur_un', 'barrages']),
    ('Jeu responsable', ['age_minimum', 'message_jeu_responsable']),
    ('Identité et contact', ['app_name', 'slogan', 'email', 'contact', 'address', 'logo']),
    ('SMS (optionnel)', ['sms_api_url', 'sms_api_id', 'sms_api_key']),
    ('Contenus', ['note_information', 'faq', 'about', 'condition_term', 'privacy_policy']),
]


class ConfigForm(forms.ModelForm):
    class Meta:
        model = Config
        fields = [c for _, champs in GROUPES_CONFIG for c in champs]
        widgets = {
            'transaction_api_key': forms.PasswordInput(render_value=True),
            'sms_api_key': forms.PasswordInput(render_value=True),
        }

    def groupes(self):
        for titre, champs in GROUPES_CONFIG:
            yield titre, [self[c] for c in champs]


PalierFormSet = modelformset_factory(PalierMise, fields=['montant', 'actif', 'pour_bot', 'pour_multijoueur'],
                                     extra=2, can_delete=True)


class AjustementForm(forms.Form):
    devise = forms.ChoiceField(choices=Devise.choices)
    montant = forms.IntegerField(help_text='Positif pour créditer, négatif pour débiter.')
    motif = forms.CharField(max_length=200)


class BlocageForm(forms.Form):
    motif = forms.CharField(max_length=200, required=False)


class TraitementForm(forms.Form):
    reference_externe = forms.CharField(label='Référence opérateur', max_length=100, required=False)
    commentaire = forms.CharField(max_length=200, required=False)

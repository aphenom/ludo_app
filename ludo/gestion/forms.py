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
    ('Défi du jour, série et missions', ['defi_actif', 'defi_heure_debut', 'defi_heure_fin', 'defi_essais', 'defi_gains',
                                         'defi_lot', 'defi_sponsor', 'serie_active', 'serie_paliers',
                                         'missions_actives', 'mission_recompense']),
    ('Jeu responsable', ['age_minimum', 'message_jeu_responsable']),
    ('Identité et contact', ['app_name', 'slogan', 'email', 'contact', 'address', 'logo']),
    ('Contenus', ['note_information', 'faq', 'about', 'condition_term', 'privacy_policy']),
]


class ConfigForm(forms.ModelForm):
    class Meta:
        model = Config
        fields = [c for _, champs in GROUPES_CONFIG for c in champs]
        widgets = {
            'transaction_api_key': forms.PasswordInput(render_value=True),
            'defi_heure_debut': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
            'defi_heure_fin': forms.TimeInput(attrs={'type': 'time'}, format='%H:%M'),
        }

    def _entiers(self, champ, separateur=None):
        valeur = (self.cleaned_data.get(champ) or '').replace(' ', '')
        try:
            if separateur:
                for morceau in filter(None, valeur.split(',')):
                    jours, jetons = morceau.split(separateur)
                    int(jours), int(jetons)
            else:
                [int(x) for x in filter(None, valeur.split(','))]
        except ValueError:
            raise forms.ValidationError('Format invalide.')
        return valeur

    def clean_defi_gains(self):
        return self._entiers('defi_gains')

    def clean_serie_paliers(self):
        return self._entiers('serie_paliers', ':')

    def clean(self):
        donnees = super().clean()
        debut, fin = donnees.get('defi_heure_debut'), donnees.get('defi_heure_fin')
        if debut and fin and fin <= debut:
            self.add_error('defi_heure_fin', "La clôture doit être après l'ouverture (même jour).")
        return donnees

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


class DiffusionForm(forms.Form):
    CIBLES = [('tous', 'Tous les joueurs'), ('actifs', 'Actifs ces 7 derniers jours'),
              ('inactifs', 'Inactifs depuis 7 jours ou plus (mode jetons uniquement)'),
              ('jamais', "Inscrits n'ayant jamais joué")]
    cible = forms.ChoiceField(label='Destinataires', choices=CIBLES)
    titre = forms.CharField(label='Titre', max_length=60)
    message = forms.CharField(label='Message', max_length=180, widget=forms.Textarea(attrs={'rows': 3}))
    lien = forms.CharField(label='Lien ouvert au toucher', max_length=200, required=False, initial='/',
                           help_text='Chemin du site, ex. /jouer/creer/')

    def clean_lien(self):
        lien = self.cleaned_data.get('lien') or '/'
        if not lien.startswith('/') or lien.startswith('//'):
            raise forms.ValidationError('Indiquez un chemin du site qui commence par /.')
        return lien

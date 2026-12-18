from django import forms
from django.conf import settings

from core.models import Config

from .models import PAYS, Profil, operateurs_du_pays


def normaliser_telephone(valeur):
    """Numéro du pays de la plateforme -> chiffres E.164 sans le + (« 2250701020304 », « 243812345678 »).
    Voir core/pays.py."""
    from core.pays import normaliser
    return normaliser(valeur)


def _exemple():
    from core.pays import pays
    return pays().exemple


class ChampMontant(forms.CharField):
    """Montant d'argent réel saisi dans la monnaie du pays (« 12,50 » en dollars, « 1 000 » en
    francs CFA) et rendu en unités minimales (1250, 1000)."""

    def __init__(self, *args, min_value=None, **kwargs):
        self.min_minimes = min_value
        kwargs.setdefault('widget', forms.TextInput(attrs={'inputmode': 'decimal', 'autocomplete': 'off'}))
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        from core.pays import en_unites
        return en_unites(value) if isinstance(value, int) else value

    def to_python(self, value):
        from core.pays import formater, vers_minimes
        value = super().to_python(value)
        if value in self.empty_values:
            return None
        try:
            minimes = vers_minimes(value)
        except ValueError as exc:
            raise forms.ValidationError(f'Montant invalide ({exc}).')
        if self.min_minimes is not None and minimes < self.min_minimes:
            raise forms.ValidationError(f'Minimum {formater(self.min_minimes)}.')
        return minimes


class InscriptionForm(forms.Form):
    """Champs ajoutés au formulaire d'inscription allauth (ACCOUNT_SIGNUP_FORM_CLASS)."""

    pseudo = forms.CharField(label='Pseudo (visible en partie)', max_length=20)
    prenom = forms.CharField(label='Prénom(s)', max_length=150, required=False)
    nom = forms.CharField(label='Nom', max_length=100, required=False)
    pays_residence = forms.ChoiceField(label='Pays', choices=PAYS, initial=lambda: settings.PAYS)
    code_parrain = forms.CharField(label='Code de parrainage (facultatif)', max_length=10, required=False)
    majeur = forms.BooleanField(label="J'ai l'âge minimum requis et j'accepte les conditions d'utilisation")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'username' in self.fields:
            self.fields['username'].label = 'Numéro de téléphone'
            self.fields['username'].widget.attrs.update({'placeholder': _exemple(), 'inputmode': 'tel'})
        age = Config.get().age_minimum
        self.fields['majeur'].label = f"J'ai {age} ans ou plus et j'accepte les conditions d'utilisation"

    def clean_pseudo(self):
        pseudo = self.cleaned_data['pseudo'].strip()
        if Profil.objects.filter(pseudo__iexact=pseudo).exists():
            raise forms.ValidationError('Ce pseudo est déjà pris.')
        return pseudo

    def clean_code_parrain(self):
        code = self.cleaned_data.get('code_parrain', '').strip().upper()
        if code and not Profil.objects.filter(code=code).exists():
            raise forms.ValidationError('Code de parrainage inconnu.')
        return code

    def signup(self, request, user):
        """Appelé par allauth après la création de l'utilisateur."""
        from .adapters import completer_profil
        completer_profil(user, self.cleaned_data)


class DepotForm(forms.Form):
    montant = ChampMontant(label='Montant', min_value=1)
    operateur = forms.ChoiceField(label='Opérateur', choices=operateurs_du_pays)
    numero = forms.CharField(label='Numéro Mobile Money', max_length=20,
                             widget=forms.TextInput(attrs={'type': 'tel', 'inputmode': 'tel'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.pays import pays
        self.fields['numero'].widget.attrs['placeholder'] = pays().exemple

    def clean_numero(self):
        tel = normaliser_telephone(self.cleaned_data['numero'])
        if not tel:
            from core.pays import pays
            raise forms.ValidationError(f"Numéro invalide : un numéro mobile de {pays().nom} (ex. {pays().exemple}).")
        return '+' + tel


class RetraitForm(DepotForm):
    pass


class ProfilForm(forms.ModelForm):
    class Meta:
        model = Profil
        fields = ['pseudo', 'prenom', 'nom', 'pays_residence', 'contact_retrait', 'operateur_retrait', 'photo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['operateur_retrait'].choices = [('', '—')] + operateurs_du_pays()

    def clean_pseudo(self):
        pseudo = self.cleaned_data['pseudo'].strip()
        if Profil.objects.filter(pseudo__iexact=pseudo).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ce pseudo est déjà pris.')
        return pseudo


class PauseForm(forms.Form):
    jours = forms.TypedChoiceField(label='Durée de la pause', coerce=int,
                                   choices=[(1, '24 heures'), (7, '7 jours'), (30, '30 jours'), (90, '3 mois')])

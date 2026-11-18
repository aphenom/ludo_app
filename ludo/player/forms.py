import phonenumbers
from django import forms
from django.conf import settings
from phonenumber_field.formfields import PhoneNumberField

from core.models import Config

from .models import OPERATEURS, PAYS, Profil


def normaliser_telephone(valeur):
    """'07 01 02 03 04' -> '2250701020304' (chiffres E.164 sans le +)."""
    try:
        num = phonenumbers.parse(str(valeur), settings.PHONENUMBER_DEFAULT_REGION)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164).lstrip('+')


class InscriptionForm(forms.Form):
    """Champs ajoutés au formulaire d'inscription allauth (ACCOUNT_SIGNUP_FORM_CLASS)."""

    pseudo = forms.CharField(label='Pseudo (visible en partie)', max_length=20)
    prenom = forms.CharField(label='Prénom(s)', max_length=150, required=False)
    nom = forms.CharField(label='Nom', max_length=100, required=False)
    pays_residence = forms.ChoiceField(label='Pays', choices=PAYS, initial='CI')
    code_parrain = forms.CharField(label='Code de parrainage (facultatif)', max_length=10, required=False)
    majeur = forms.BooleanField(label="J'ai l'âge minimum requis et j'accepte les conditions d'utilisation")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'username' in self.fields:
            self.fields['username'].label = 'Numéro de téléphone'
            self.fields['username'].widget.attrs.update({'placeholder': '07 00 00 00 00', 'inputmode': 'tel'})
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
    montant = forms.IntegerField(label='Montant', min_value=1)
    operateur = forms.ChoiceField(label='Opérateur', choices=OPERATEURS)
    numero = PhoneNumberField(label='Numéro Mobile Money', region=settings.PHONENUMBER_DEFAULT_REGION)


class RetraitForm(DepotForm):
    pass


class ProfilForm(forms.ModelForm):
    class Meta:
        model = Profil
        fields = ['pseudo', 'prenom', 'nom', 'pays_residence', 'contact_retrait', 'operateur_retrait', 'photo']

    def clean_pseudo(self):
        pseudo = self.cleaned_data['pseudo'].strip()
        if Profil.objects.filter(pseudo__iexact=pseudo).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ce pseudo est déjà pris.')
        return pseudo


class PauseForm(forms.Form):
    jours = forms.TypedChoiceField(label='Durée de la pause', coerce=int,
                                   choices=[(1, '24 heures'), (7, '7 jours'), (30, '30 jours'), (90, '3 mois')])

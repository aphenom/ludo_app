from allauth.account.forms import LoginForm

from core.pays import pays

from .forms import normaliser_telephone


class ConnexionForm(LoginForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['login'].label = 'Numéro de téléphone'
        self.fields['login'].widget.attrs.update({'placeholder': pays().exemple, 'inputmode': 'tel'})

    def clean_login(self):
        brut = self.cleaned_data['login'].strip()
        return normaliser_telephone(brut) or brut

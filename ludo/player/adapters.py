from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django import forms

from .forms import normaliser_telephone
from .models import Profil
from .services import crediter_bienvenue


def completer_profil(user, data):
    profil, _ = Profil.objects.get_or_create(user=user, defaults={'pseudo': data.get('pseudo') or user.username})
    profil.pseudo = data.get('pseudo') or profil.pseudo
    profil.prenom = data.get('prenom', '')
    profil.nom = data.get('nom', '')
    profil.pays_residence = data.get('pays_residence') or 'CI'
    profil.majeur_confirme = bool(data.get('majeur'))
    if user.username.isdigit():
        profil.contact = '+' + user.username
    code = (data.get('code_parrain') or '').upper()
    if code:
        profil.invite_par = Profil.objects.filter(code=code).exclude(pk=profil.pk).first()
    profil.save()
    user.first_name, user.last_name = profil.prenom[:150], profil.nom[:150]
    user.save(update_fields=['first_name', 'last_name'])
    crediter_bienvenue(profil)
    return profil


class CompteAdapter(DefaultAccountAdapter):
    def clean_username(self, username, shallow=False):
        tel = normaliser_telephone(username)
        if not tel:
            raise forms.ValidationError('Numéro de téléphone invalide.')
        return super().clean_username(tel, shallow=shallow)


class SocialAdapter(DefaultSocialAccountAdapter):
    def save_user(self, request, sociallogin, form=None):
        user = super().save_user(request, sociallogin, form)
        extra = sociallogin.account.extra_data or {}
        profil, _ = Profil.objects.get_or_create(user=user, defaults={'pseudo': (extra.get('first_name') or user.username)[:20]})
        profil.id_facebook = sociallogin.account.uid
        profil.prenom = extra.get('first_name', '')
        profil.nom = extra.get('last_name', '')
        profil.save()
        crediter_bienvenue(profil)
        return user

from allauth.account.adapter import DefaultAccountAdapter
from django.contrib.auth import get_user_model

User = get_user_model()

class MyAccountAdapter(DefaultAccountAdapter):
    def save_user(self, request, user, form, commit=True):
        user = super().save_user(request, user, form, commit=False)

        # Si username vide → on met email
        if not user.username:
            user.username = user.email

        # 🔥 Vérification supplémentaire anti-duplication
        if User.objects.filter(username=user.username).exists():
            raise ValueError("Un compte existe déjà avec cet email. Tu peux utiliser la fonction « Mot de passe oublié » sur la page de connexion pour récupérer ton compte.")

        if commit:
            user.save()

        return user



from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Portefeuille, Profil


@receiver(post_save, sender=User)
def creer_profil(sender, instance, created, **kwargs):
    if created:
        profil, _ = Profil.objects.get_or_create(user=instance, defaults={'pseudo': instance.username[:20]})
        Portefeuille.objects.get_or_create(profil=profil)

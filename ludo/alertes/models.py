from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class PushDevice(models.Model):
    """Appareil qui reçoit les notifications push : navigateur ou APK TWA (Web Push),
    ou APK WebView/natif (jeton Firebase Cloud Messaging). Repris de MaxQuiz."""

    KINDS = [('webpush', 'Web Push (navigateur, APK TWA)'), ('fcm', 'Firebase (APK)')]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='push_devices')
    kind = models.CharField(max_length=8, choices=KINDS)
    # CharField et non TextField : MySQL n'indexe pas un TEXT unique sans longueur.
    endpoint = models.CharField('adresse Web Push ou jeton FCM', max_length=700, unique=True)
    p256dh = models.CharField(max_length=200, blank=True, default='')
    auth = models.CharField(max_length=100, blank=True, default='')
    user_agent = models.CharField(max_length=200, blank=True, default='')
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_success_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'appareil (notifications)'
        verbose_name_plural = 'appareils (notifications)'

    def __str__(self):
        return f'{self.user} · {self.kind}'


class Notification(models.Model):
    """Notification conservée dans l'application, même si le push est refusé ou hors ligne."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    kind = models.CharField('type', max_length=30, default='info')
    title = models.CharField('titre', max_length=120)
    body = models.CharField('message', max_length=300, blank=True, default='')
    url = models.CharField('lien', max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    pushed = models.PositiveSmallIntegerField('appareils atteints', default=0)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'read_at'])]

    def __str__(self):
        return self.title


class Rappel(models.Model):
    """Suivi des rappels quotidiens envoyés à un joueur (au plus un par jour)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='rappel')
    actif = models.BooleanField('rappels activés', default=True)
    dernier_envoi = models.DateField(null=True, blank=True)
    ignores_de_suite = models.PositiveSmallIntegerField('rappels ignorés de suite', default=0)

    class Meta:
        verbose_name = 'réglage des rappels'

    def __str__(self):
        return f'Rappels de {self.user}'


class Diffusion(models.Model):
    """Notification envoyée par l'équipe à un groupe de joueurs (espace de gestion)."""

    CIBLES = [('tous', 'Tous les joueurs'), ('actifs', 'Actifs ces 7 derniers jours'),
              ('inactifs', 'Inactifs depuis 7 jours ou plus'), ('jamais', "Inscrits n'ayant jamais joué")]
    cible = models.CharField(max_length=10, choices=CIBLES, default='tous')
    title = models.CharField('titre', max_length=120)
    body = models.CharField('message', max_length=300, blank=True)
    url = models.CharField('lien', max_length=300, blank=True, default='/')
    destinataires = models.PositiveIntegerField(default=0)
    auteur = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='+')
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title

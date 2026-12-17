from django.db import models


class Defi(models.Model):
    """Défi du jour : parties gratuites contre l'ordinateur, notées, classement du jour."""

    date = models.DateField(unique=True)
    debut = models.DateTimeField()
    fin = models.DateTimeField()
    essais = models.PositiveSmallIntegerField(default=3)
    gains = models.JSONField('jetons par rang', default=list, blank=True)
    lot = models.CharField(max_length=150, blank=True)
    sponsor = models.CharField(max_length=80, blank=True)
    gains_verses = models.BooleanField('gains en jetons versés', default=False)
    annonce = models.BooleanField('ouverture annoncée', default=False)
    cloture = models.BooleanField(default=False)
    resultats = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['-date']
        verbose_name = 'défi du jour'
        verbose_name_plural = 'défis du jour'

    def __str__(self):
        return f'Défi du {self.date:%d/%m/%Y}'


class DefiEssai(models.Model):
    defi = models.ForeignKey(Defi, models.CASCADE, related_name='essais_joues')
    profil = models.ForeignKey('player.Profil', models.CASCADE, related_name='essais_defi')
    partie = models.OneToOneField('jeu.Partie', models.CASCADE, related_name='essai_defi')
    score = models.PositiveIntegerField(null=True, blank=True)
    victoire = models.BooleanField(default=False)
    details = models.JSONField(default=dict, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True)
    date_fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-score', 'date_fin']
        verbose_name = 'essai de défi'

    def __str__(self):
        return f'{self.profil} · {self.score}'


class Serie(models.Model):
    """Jours de suite avec au moins une partie terminée (un jour manqué toléré par semaine)."""

    profil = models.OneToOneField('player.Profil', models.CASCADE, related_name='serie')
    actuelle = models.PositiveIntegerField(default=0)
    record = models.PositiveIntegerField(default=0)
    dernier_jour = models.DateField(null=True, blank=True)
    joker_semaine = models.CharField('semaine du dernier joker utilisé', max_length=10, blank=True)
    paliers = models.JSONField('paliers déjà récompensés dans cette série', default=list, blank=True)

    class Meta:
        verbose_name = 'série de jours'

    def __str__(self):
        return f'{self.profil} · {self.actuelle} j'


class MissionJour(models.Model):
    profil = models.ForeignKey('player.Profil', models.CASCADE, related_name='missions')
    date = models.DateField()
    code = models.CharField(max_length=20)
    objectif = models.PositiveSmallIntegerField(default=1)
    progres = models.PositiveSmallIntegerField(default=0)
    recompense = models.PositiveIntegerField(default=0)
    terminee_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date']
        constraints = [models.UniqueConstraint(fields=['profil', 'date'], name='une_mission_par_jour')]
        verbose_name = 'mission du jour'

    def __str__(self):
        return f'{self.profil} · {self.code} · {self.date}'

    @property
    def libelle(self):
        from .services import MISSIONS
        return MISSIONS[self.code][0].format(n=self.objectif)

    @property
    def pct(self):
        return min(100, round(100 * self.progres / max(1, self.objectif)))

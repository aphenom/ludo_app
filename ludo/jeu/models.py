import secrets

from django.db import models
from django.utils import timezone

from core.models import Devise, TypePartie

ALPHABET_CODE = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'

# Ordre de jeu dans le sens du plateau. À 2 joueurs, les couleurs sont face à face.
COULEURS = {
    2: ['red', 'green'],
    3: ['red', 'yellow', 'green'],
    4: ['red', 'yellow', 'green', 'blue'],
}
NOMS_COULEURS = {'red': 'Rouge', 'yellow': 'Jaune', 'green': 'Vert', 'blue': 'Bleu'}
HEX_COULEURS = {'red': '#FF4D5E', 'yellow': '#FFC83D', 'green': '#2ED47A', 'blue': '#3D8BFF'}


def generer_code():
    return ''.join(secrets.choice(ALPHABET_CODE) for _ in range(6))


class StatutPartie(models.TextChoices):
    ATTENTE = 'ATTENTE', 'En attente de joueurs'
    EN_COURS = 'EN_COURS', 'En cours'
    TERMINEE = 'TERMINEE', 'Terminée'
    ANNULEE = 'ANNULEE', 'Annulée (remboursée)'
    LITIGE = 'LITIGE', 'À vérifier'


class Partie(models.Model):
    code = models.CharField(max_length=8, unique=True, default=generer_code, editable=False)
    type = models.CharField(max_length=10, choices=TypePartie.choices)
    devise = models.CharField(max_length=5, choices=Devise.choices)
    nombre_joueurs = models.PositiveSmallIntegerField('nombre de joueurs')
    mise = models.PositiveBigIntegerField('mise par joueur')
    taux_commission = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    multiplicateur_bot = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    cagnotte = models.PositiveBigIntegerField('mises réunies', default=0)
    commission = models.PositiveBigIntegerField(default=0)
    gain_vainqueur = models.PositiveBigIntegerField('gain du vainqueur', default=0)
    statut = models.CharField(max_length=10, choices=StatutPartie.choices, default=StatutPartie.ATTENTE, db_index=True)
    createur = models.ForeignKey('player.Profil', models.PROTECT, related_name='parties_creees')
    vainqueur = models.ForeignKey('Participation', models.SET_NULL, null=True, blank=True, related_name='+')
    delai_tour = models.PositiveSmallIntegerField(default=15)
    rejouer_sur_six = models.BooleanField(default=True)
    sortie_sur_un = models.BooleanField('sortie sur un 1', default=True)
    barrages = models.BooleanField(default=True)
    defi = models.BooleanField('partie du défi du jour', default=False)
    nb_coups = models.PositiveIntegerField(default=0)
    duree_s = models.PositiveIntegerField('durée (s)', default=0)
    motif = models.CharField("motif (annulation / litige)", max_length=255, blank=True)
    date_creation = models.DateTimeField(auto_now_add=True, db_index=True)
    expire_le = models.DateTimeField(null=True, blank=True)
    date_demarrage = models.DateTimeField(null=True, blank=True)
    date_fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date_creation']

    def __str__(self):
        return f'{self.code} · {self.get_type_display()} · {self.nombre_joueurs} j · {self.mise}'

    @property
    def est_bot(self):
        return self.type == TypePartie.BOT

    @property
    def places_prises(self):
        return self.participations.count()

    @property
    def places_libres(self):
        return max(0, self.nombre_joueurs - self.places_prises)

    @property
    def expiree(self):
        return self.statut == StatutPartie.ATTENTE and self.expire_le and self.expire_le < timezone.now()

    @property
    def regles(self):
        """Résumé lisible des règles de la partie."""
        r = ['sortie sur 6 ou 1' if self.sortie_sur_un else 'sortie sur 6 uniquement']
        if self.rejouer_sur_six:
            r.append('on rejoue après un 6')
        r.append('barrages activés' if self.barrages else 'sans barrages')
        return ' · '.join(r)

    def gain_prevu(self):
        """Gain du vainqueur tel qu'affiché avant le démarrage."""
        if self.est_bot:
            return int(self.mise * self.multiplicateur_bot)
        total = self.mise * self.nombre_joueurs
        return total - int(total * self.taux_commission / 100)


class StatutParticipation(models.TextChoices):
    INSCRIT = 'INSCRIT', 'Inscrit'
    GAGNANT = 'GAGNANT', 'Gagnant'
    PERDANT = 'PERDANT', 'Perdant'
    REMBOURSE = 'REMBOURSE', 'Remboursé'


class Participation(models.Model):
    partie = models.ForeignKey(Partie, models.CASCADE, related_name='participations')
    profil = models.ForeignKey('player.Profil', models.PROTECT, null=True, blank=True, related_name='participations')
    est_bot = models.BooleanField(default=False)
    pseudo = models.CharField(max_length=30)
    siege = models.PositiveSmallIntegerField()
    couleur = models.CharField(max_length=10)
    statut = models.CharField(max_length=10, choices=StatutParticipation.choices, default=StatutParticipation.INSCRIT)
    coups_auto = models.PositiveIntegerField('coups joués automatiquement', default=0)
    date_inscription = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['siege']
        constraints = [
            models.UniqueConstraint(fields=['partie', 'siege'], name='siege_unique'),
            models.UniqueConstraint(fields=['partie', 'profil'], name='joueur_unique_par_partie',
                                    condition=models.Q(est_bot=False)),
        ]

    def __str__(self):
        return f'{self.pseudo} ({self.couleur}) – {self.partie.code}'

    @property
    def hex(self):
        return HEX_COULEURS.get(self.couleur, '#888')


class EvenementPartie(models.Model):
    """Journal d'audit : événements reçus du serveur de jeu et actions administrateur."""

    partie = models.ForeignKey(Partie, models.CASCADE, related_name='evenements')
    type = models.CharField(max_length=30)
    donnees = models.JSONField(default=dict, blank=True)
    auteur = models.ForeignKey('auth.User', models.SET_NULL, null=True, blank=True, related_name='+')
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return f'{self.partie.code} {self.type}'

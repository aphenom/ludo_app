import secrets
import string

from django.contrib.auth.models import User
from django.db import models
from phonenumber_field.modelfields import PhoneNumberField

from core.models import Devise

PAYS = [
    ('CI', "Côte d'Ivoire"), ('ML', 'Mali'), ('BF', 'Burkina Faso'), ('SN', 'Sénégal'),
    ('GN', 'Guinée'), ('NE', 'Niger'), ('TD', 'Tchad'), ('CG', 'Congo'), ('CM', 'Cameroun'),
    ('BJ', 'Bénin'), ('TG', 'Togo'), ('GA', 'Gabon'), ('CD', 'RD Congo'), ('AUTRE', 'Autre'),
]

# Tous les opérateurs connus ; la fiche pays (core/pays.py) choisit ceux proposés aux joueurs.
OPERATEURS = [('ORANGE', 'Orange Money'), ('MTN', 'MTN MoMo'), ('MOOV', 'Moov Money'), ('WAVE', 'Wave'),
              ('VODACOM', 'M-Pesa (Vodacom)'), ('AIRTEL', 'Airtel Money'), ('AFRICELL', 'Africell Money')]


def operateurs_du_pays():
    from core.pays import pays
    codes = pays().operateurs
    return [(c, l) for c, l in OPERATEURS if c in codes]


def _pays_defaut():
    from django.conf import settings
    return getattr(settings, 'PAYS', 'CI')


def _code_parrainage():
    alphabet = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(7))


class Profil(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profil')
    pseudo = models.CharField('pseudo', max_length=30)
    nom = models.CharField('nom', max_length=100, blank=True)
    prenom = models.CharField('prénom(s)', max_length=150, blank=True)
    contact = PhoneNumberField('téléphone', blank=True, null=True, unique=True)
    contact_retrait = PhoneNumberField('numéro de retrait', blank=True, null=True)
    operateur_retrait = models.CharField('opérateur de retrait', max_length=10, choices=OPERATEURS, blank=True)
    pays_residence = models.CharField('pays', max_length=5, choices=PAYS, default=_pays_defaut)
    id_facebook = models.CharField(max_length=40, blank=True, null=True, unique=True)
    photo = models.ImageField(upload_to='joueurs/', blank=True, null=True)
    majeur_confirme = models.BooleanField('âge minimum confirmé', default=False)

    code = models.CharField('code de parrainage', max_length=10, unique=True, default=_code_parrainage, editable=False)
    invite_par = models.ForeignKey('self', models.SET_NULL, null=True, blank=True, related_name='filleuls')
    bonus_parrainage_verse = models.BooleanField(default=False)

    bloque = models.BooleanField('compte bloqué', default=False)
    motif_blocage = models.CharField('motif du blocage', max_length=255, blank=True)
    auto_exclu_jusqua = models.DateTimeField("auto-exclusion jusqu'au", null=True, blank=True)
    dernier_bonus_quotidien = models.DateField(null=True, blank=True)

    date_creation = models.DateTimeField('inscription', auto_now_add=True)
    date_modification = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date_creation']
        verbose_name = 'joueur'

    def __str__(self):
        return f'{self.pseudo} ({self.code})'

    @property
    def nom_complet(self):
        return f'{self.prenom} {self.nom}'.strip() or self.pseudo

    @property
    def initiale(self):
        return (self.pseudo or '?')[0].upper()

    @property
    def portefeuille(self):
        return Portefeuille.objects.get_or_create(profil=self)[0]


class Portefeuille(models.Model):
    """Soldes du joueur. Ne jamais modifier directement : passer par player.services."""

    profil = models.OneToOneField(Profil, on_delete=models.CASCADE, related_name='wallet')
    solde_reel = models.BigIntegerField('solde argent réel (unités minimales)', default=0)
    solde_jetons = models.BigIntegerField('solde jetons', default=0)
    date_modification = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'portefeuille'

    def __str__(self):
        return f'Portefeuille de {self.profil.pseudo}'

    def solde(self, devise):
        return self.solde_reel if devise == Devise.REEL else self.solde_jetons

    @staticmethod
    def champ(devise):
        return 'solde_reel' if devise == Devise.REEL else 'solde_jetons'


class TypeTransaction(models.TextChoices):
    DEPOT = 'DEPOT', 'Dépôt'
    RETRAIT = 'RETRAIT', 'Retrait'
    RETRAIT_ANNULE = 'RETRAIT_ANNULE', 'Retrait annulé (remboursé)'
    MISE = 'MISE', 'Mise'
    GAIN = 'GAIN', 'Gain'
    REMBOURSEMENT = 'REMBOURSEMENT', 'Remboursement de mise'
    BONUS = 'BONUS', 'Bonus'
    AJUSTEMENT = 'AJUSTEMENT', 'Ajustement administrateur'
    COMMISSION = 'COMMISSION', 'Commission plateforme'
    RESULTAT_BOT = 'RESULTAT_BOT', "Résultat maison (partie contre l'ordinateur)"


class Transaction(models.Model):
    """Grand livre. Une ligne par mouvement ; jamais modifiée après création.

    Les lignes sans profil (COMMISSION, RESULTAT_BOT) décrivent le résultat de la plateforme.
    """

    code = models.CharField(max_length=32, unique=True, editable=False)
    profil = models.ForeignKey(Profil, models.PROTECT, null=True, blank=True, related_name='transactions')
    type = models.CharField(max_length=20, choices=TypeTransaction.choices)
    devise = models.CharField(max_length=5, choices=Devise.choices)
    montant = models.BigIntegerField('montant (signé)')
    solde_apres = models.BigIntegerField('solde après', null=True, blank=True)
    description = models.CharField(max_length=255, blank=True)
    partie = models.ForeignKey('jeu.Partie', models.SET_NULL, null=True, blank=True, related_name='transactions')
    demande = models.ForeignKey('DemandePaiement', models.SET_NULL, null=True, blank=True, related_name='transactions')
    auteur = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name='+',
                               verbose_name='saisi par')
    date_creation = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-date_creation', '-id']
        indexes = [models.Index(fields=['type', 'devise', 'date_creation'])]

    def __str__(self):
        return f'{self.code} {self.get_type_display()} {self.montant}'

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = 'T' + secrets.token_hex(8).upper()
        super().save(*args, **kwargs)


class StatutDemande(models.TextChoices):
    EN_ATTENTE = 'EN_ATTENTE', 'En attente'
    VALIDEE = 'VALIDEE', 'Validée'
    REJETEE = 'REJETEE', 'Rejetée'
    ECHOUEE = 'ECHOUEE', 'Échouée'


class DemandePaiement(models.Model):
    """Dépôt ou retrait Mobile Money (argent réel uniquement)."""

    DEPOT = 'DEPOT'
    RETRAIT = 'RETRAIT'

    reference = models.CharField(max_length=40, unique=True, editable=False)
    profil = models.ForeignKey(Profil, models.PROTECT, related_name='demandes')
    type = models.CharField(max_length=10, choices=[(DEPOT, 'Dépôt'), (RETRAIT, 'Retrait')])
    montant = models.PositiveBigIntegerField()
    frais = models.PositiveBigIntegerField(default=0)
    numero = PhoneNumberField('numéro Mobile Money')
    operateur = models.CharField(max_length=10, choices=OPERATEURS)
    statut = models.CharField(max_length=12, choices=StatutDemande.choices, default=StatutDemande.EN_ATTENTE)
    fournisseur = models.CharField(max_length=20, default='manuel')
    reference_externe = models.CharField('référence opérateur', max_length=100, blank=True)
    url_paiement = models.URLField(max_length=500, blank=True)
    commentaire = models.CharField(max_length=255, blank=True)
    traitee_par = models.ForeignKey(User, models.SET_NULL, null=True, blank=True, related_name='+')
    date_creation = models.DateTimeField(auto_now_add=True)
    date_traitement = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date_creation']
        verbose_name = 'demande de paiement'
        verbose_name_plural = 'demandes de paiement'

    def __str__(self):
        return f'{self.get_type_display()} {self.montant} – {self.profil.pseudo} ({self.get_statut_display()})'

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = ('D' if self.type == self.DEPOT else 'R') + secrets.token_hex(7).upper()
        super().save(*args, **kwargs)


class CodeConnexion(models.Model):
    """Code de connexion à usage unique envoyé par SMS (repris de MaxQuiz)."""

    telephone = models.CharField(max_length=20, db_index=True)
    code = models.CharField(max_length=6)
    date_creation = models.DateTimeField(auto_now_add=True)
    utilise = models.BooleanField(default=False)
    tentatives = models.PositiveSmallIntegerField(default=0)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        verbose_name = 'code de connexion (SMS)'
        verbose_name_plural = 'codes de connexion (SMS)'
        ordering = ['-date_creation']

    def __str__(self):
        return f'{self.telephone} · {self.date_creation:%d/%m %H:%M}'


class SmsEnvoi(models.Model):
    """SMS envoyé (code de connexion…) et son statut chez le prestataire."""

    OPERATEURS_SMS = [('orange', 'Orange'), ('mtn', 'MTN'), ('moov', 'Moov'), ('autre', 'Autre')]
    phone = models.CharField('numéro', max_length=20)
    operateur = models.CharField('opérateur', max_length=8, choices=OPERATEURS_SMS, default='autre')
    kind = models.CharField('type', max_length=12, default='otp')
    provider = models.CharField('prestataire', max_length=12, default='orange')
    sender_name = models.CharField("nom d'expéditeur utilisé", max_length=11, blank=True, default='')
    resource_id = models.CharField('identifiant chez le prestataire', max_length=120, blank=True, default='')
    status = models.CharField('statut', max_length=24, default='sent')
    error = models.CharField('erreur', max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'SMS envoyé'
        verbose_name_plural = 'SMS envoyés'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.phone} · {self.status}'


class DemandeWhatsApp(models.Model):
    """Connexion par lien WhatsApp : le navigateur attend que le code arrive par WhatsApp."""

    code = models.CharField(max_length=12, unique=True)
    telephone = models.CharField('numéro confirmé par WhatsApp', max_length=20, blank=True, default='')
    date_creation = models.DateTimeField(auto_now_add=True, db_index=True)
    date_validation = models.DateTimeField(null=True, blank=True)
    utilisee = models.BooleanField(default=False)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        verbose_name = 'connexion par WhatsApp'
        verbose_name_plural = 'connexions par WhatsApp'
        ordering = ['-date_creation']

    def __str__(self):
        return f'{self.code} · {self.telephone or "en attente"}'

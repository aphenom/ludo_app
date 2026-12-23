import datetime

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from tinymce.models import HTMLField


class Devise(models.TextChoices):
    REEL = 'REEL', 'Argent réel (monnaie du pays)'
    JETON = 'JETON', 'Jetons (virtuel)'


class TypePartie(models.TextChoices):
    BOT = 'BOT', "Contre l'ordinateur"
    PRIVEE = 'PRIVEE', 'Privée (sur invitation)'
    PUBLIQUE = 'PUBLIQUE', 'Publique'


def valider_couleur(valeur):
    import re
    if not re.fullmatch(r'#[0-9A-Fa-f]{6}', valeur or ''):
        raise ValidationError('Couleur au format #RRGGBB, par exemple #120A33.')


def valider_image(fichier):
    if not fichier or not getattr(fichier, '_file', True):
        return
    if fichier.size > 2 * 1024 * 1024:
        raise ValidationError('Image trop lourde : 2 Mo au maximum.')


def valider_icone(fichier):
    valider_image(fichier)
    if not fichier:
        return
    from PIL import Image
    try:
        fichier.seek(0)
        largeur, hauteur = Image.open(fichier).size
        fichier.seek(0)
    except Exception:
        raise ValidationError('Image illisible.')
    if largeur != hauteur or largeur < 512:
        raise ValidationError(f'Il faut une image carrée d\'au moins 512 × 512 px (reçu {largeur} × {hauteur}).')


class Config(models.Model):
    """Configuration unique de la plateforme (une seule ligne, id=1)."""

    # Identité
    app_name = models.CharField('nom de la plateforme', max_length=50, default='Ludofric')
    slogan = models.CharField('slogan', max_length=120, blank=True, default='Le ludo entre amis')
    email = models.EmailField('email de contact', blank=True)
    contact = models.CharField('téléphone de contact', max_length=50, blank=True)
    address = models.CharField('adresse', max_length=200, blank=True)
    societe = models.CharField('société exploitante', max_length=150, blank=True,
                               help_text='Affiché aux joueurs (mentions légales).')
    numero_agrement = models.CharField("numéro d'agrément", max_length=100, blank=True,
                                       help_text="Agrément de l'autorité des jeux, requis pour l'argent réel.")
    logo = models.ImageField(upload_to='config/', blank=True, null=True, validators=[valider_image],
                             help_text="Logo complet avec le nom, affiché en haut des pages (32 px de haut). PNG à fond transparent conseillé. "
                                       "Sans logo, l'icône et le nom de la plateforme sont affichés.")

    # Identité visuelle (voir core/identite.py)
    icone = models.ImageField(
        "icône de l'application", upload_to='config/', blank=True, null=True, validators=[valider_icone],
        help_text="Image carrée d'au moins 512 × 512 px : icône du site, de l'application installée et des "
                  "notifications. Les tailles nécessaires sont créées automatiquement.")
    icones_version = models.PositiveIntegerField(default=0, editable=False)
    image_accueil = models.ImageField(
        "image de la page d'accueil", upload_to='config/', blank=True, null=True, validators=[valider_image],
        help_text='Illustration de la page de présentation et des partages sur les réseaux sociaux.')
    nom_bot = models.CharField("nom de l'ordinateur", max_length=20, default='Ludobot',
                               help_text="Nom affiché pour l'adversaire ordinateur.")
    couleur_fond = models.CharField('couleur de fond', max_length=7, default='#120A33', validators=[valider_couleur],
                                    help_text='Fond des pages et du plateau. Une couleur sombre est conseillée.')
    couleur_principale = models.CharField('couleur principale', max_length=7, default='#A3FF12',
                                          validators=[valider_couleur], help_text='Liens, choix sélectionnés, mises en avant.')
    couleur_bouton = models.CharField('couleur des boutons', max_length=7, default='#7CDB0A', validators=[valider_couleur],
                                      help_text='Boutons principaux (Jouer, Déposer…). Le texte s\'adapte tout seul.')

    # Mode d'argent
    pays = models.CharField('pays des réglages', max_length=5, blank=True, editable=False,
                            help_text='Renseigné par la commande appliquer_fiche_pays.')
    mode_argent_reel = models.BooleanField(
        'argent réel activé', default=False,
        help_text="Désactivé : toutes les parties se jouent en jetons virtuels. "
                  "Activé : mises, dépôts et retraits dans la monnaie du pays. N'activez qu'avec un agrément valide.")

    # Types de partie
    activer_bot = models.BooleanField("mode contre l'ordinateur", default=True)
    activer_privee = models.BooleanField('parties privées (lien)', default=True)
    activer_publique = models.BooleanField('parties publiques', default=True)
    jeu_ouvert = models.BooleanField('création de parties ouverte', default=True,
                                     help_text='Coupe-circuit : interdit toute nouvelle partie.')

    # Économie
    taux_commission = models.DecimalField(
        'commission sur la cagnotte (%)', max_digits=5, decimal_places=2, default=10,
        validators=[MinValueValidator(0), MaxValueValidator(50)])
    multiplicateur_bot = models.DecimalField(
        "gain contre l'ordinateur (× mise)", max_digits=4, decimal_places=2, default=1.8,
        validators=[MinValueValidator(1), MaxValueValidator(10)])
    mise_min = models.PositiveIntegerField('mise minimum', default=200)
    mise_max = models.PositiveIntegerField('mise maximum', default=25000)
    mise_libre = models.BooleanField('mise libre', default=False,
                                     help_text='Autorise tout montant entre min et max, en plus des paliers.')

    # Jetons (mode virtuel)
    jetons_bienvenue = models.PositiveIntegerField('jetons de bienvenue', default=5000)
    jetons_quotidiens = models.PositiveIntegerField('bonus quotidien (jetons)', default=1000)
    bonus_parrainage = models.PositiveIntegerField('bonus parrainage (jetons)', default=2000)

    # Dépôts / retraits (mode réel)
    etat_depot = models.BooleanField('dépôts ouverts', default=True)
    etat_retrait = models.BooleanField('retraits ouverts', default=True)
    minimum_depot = models.PositiveIntegerField('dépôt minimum', default=500)
    minimum_retrait = models.PositiveIntegerField('retrait minimum', default=1000)
    plafond_depot_jour = models.PositiveIntegerField('plafond de dépôt par jour et par joueur', default=100000)
    frais_retrait_pct = models.DecimalField('frais de retrait (%)', max_digits=5, decimal_places=2, default=0)
    fournisseur_paiement = models.CharField(
        'fournisseur de paiement', max_length=20, default='manuel',
        choices=[('manuel', 'Manuel (validation par un administrateur)'),
                 ('jeko', 'Jèko (Wave, Orange Money, MTN, Moov) – clés dans le fichier .env'),
                 ('cinetpay', 'CinetPay')])
    transaction_api_url = models.CharField('URL API CinetPay', max_length=200, blank=True,
                                           default='https://api-checkout.cinetpay.com/v2')
    transaction_api_id = models.CharField('ID site CinetPay', max_length=100, blank=True)
    transaction_api_key = models.CharField('clé API CinetPay', max_length=200, blank=True)
    numero_depot_manuel = models.CharField(
        'numéro Mobile Money de réception (mode manuel)', max_length=50, blank=True)

    # Partie
    delai_tour = models.PositiveIntegerField('délai par tour (s)', default=15,
                                             validators=[MinValueValidator(5), MaxValueValidator(120)])
    delai_attente_min = models.PositiveIntegerField("délai max d'attente des joueurs (min)", default=30)
    rejouer_sur_six = models.BooleanField('rejouer après un 6', default=True)
    sortie_sur_un = models.BooleanField(
        'sortir un pion avec un 1', default=True,
        help_text='Activé : un pion sort de sa base sur un 6 ou un 1. Désactivé : uniquement sur un 6.')
    barrages = models.BooleanField(
        'barrages', default=True,
        help_text="Deux pions d'une même couleur sur une case forment un barrage : les adversaires ne peuvent "
                  "ni le franchir ni s'y poser (et donc pas le capturer).")

    # Défi du jour, série et missions (fidélité)
    defi_actif = models.BooleanField('défi du jour', default=True,
                                     help_text="Partie gratuite contre l'ordinateur, notée, avec classement du jour.")
    defi_heure_debut = models.TimeField('ouverture du défi', default=datetime.time(12, 0))
    defi_heure_fin = models.TimeField('clôture du défi', default=datetime.time(22, 0))
    defi_essais = models.PositiveSmallIntegerField('essais par joueur et par jour', default=3)
    defi_gains = models.CharField(
        'jetons gagnés par rang', max_length=100, default='3000,1500,750,300,300',
        help_text="Du 1er au dernier rang récompensé, séparés par des virgules. Versés en mode jetons uniquement.")
    defi_lot = models.CharField('lot à gagner (texte affiché)', max_length=150, blank=True,
                                help_text="Ex. « Un forfait internet offert par … ». Remis par l'équipe.")
    defi_sponsor = models.CharField('sponsor du défi', max_length=80, blank=True)
    serie_active = models.BooleanField('série de jours 🔥', default=True,
                                       help_text='Mode jetons uniquement. Un jour manqué toléré par semaine.')
    serie_paliers = models.CharField('récompenses de série (jours:jetons)', max_length=100,
                                     default='3:500,7:1500,14:3000,30:7000')
    missions_actives = models.BooleanField('mission du jour', default=True, help_text='Mode jetons uniquement.')
    mission_recompense = models.PositiveIntegerField('jetons par mission réussie', default=500)

    # Jeu responsable
    age_minimum = models.PositiveIntegerField('âge minimum', default=18)
    message_jeu_responsable = models.CharField(
        'message jeu responsable', max_length=255, blank=True,
        default="Jouer comporte des risques. Ne misez que ce que vous pouvez vous permettre de perdre.")

    # Contenus
    note_information = HTMLField("bandeau d'information", blank=True)
    faq = HTMLField('FAQ', blank=True)
    about = HTMLField('à propos', blank=True)
    privacy_policy = HTMLField('politique de confidentialité', blank=True)
    condition_term = HTMLField("conditions d'utilisation", blank=True)

    date_modification = models.DateTimeField(auto_now=True)
    modifie_par = models.ForeignKey('auth.User', models.SET_NULL, null=True, blank=True,
                                    related_name='+', verbose_name='modifié par')

    class Meta:
        verbose_name = 'configuration'
        verbose_name_plural = 'configuration'

    def __str__(self):
        return f'Configuration {self.app_name}'

    def clean(self):
        if self.mise_min > self.mise_max:
            raise ValidationError({'mise_min': 'La mise minimum dépasse la mise maximum.'})

    def save(self, *args, **kwargs):
        self.pk = 1
        ancienne = Config.objects.filter(pk=1).values_list('icone', flat=True).first()
        nouvelle_icone = bool(self.icone) and str(self.icone) != (ancienne or '')
        if nouvelle_icone:
            self.icones_version += 1
        super().save(*args, **kwargs)
        if nouvelle_icone:
            from .identite import generer_icones
            generer_icones(self)

    def delete(self, *args, **kwargs):
        raise ValidationError('La configuration ne peut pas être supprimée.')

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def devise(self):
        return Devise.REEL if self.mode_argent_reel else Devise.JETON

    def type_actif(self, type_partie):
        return {
            TypePartie.BOT: self.activer_bot,
            TypePartie.PRIVEE: self.activer_privee,
            TypePartie.PUBLIQUE: self.activer_publique,
        }.get(type_partie, False) and self.jeu_ouvert


class PalierMise(models.Model):
    """Montants de mise proposés aux joueurs (boutons)."""

    montant = models.PositiveIntegerField('montant', unique=True)
    actif = models.BooleanField('actif', default=True)
    pour_bot = models.BooleanField("proposé contre l'ordinateur", default=True)
    pour_multijoueur = models.BooleanField('proposé en multijoueur', default=True)

    class Meta:
        ordering = ['montant']
        verbose_name = 'palier de mise'
        verbose_name_plural = 'paliers de mise'

    def __str__(self):
        return f'{self.montant:,}'.replace(',', ' ')

"""Fiche pays : tout ce qui change d'un pays à l'autre, au même endroit.

Chaque pays a sa propre plateforme (sa base, ses comptes, son argent, sa licence) et le même
code. Le pays d'une plateforme se choisit avec la variable d'environnement PAYS (CI, CD…).

Montants : toujours des entiers dans l'unité la plus petite de la monnaie du pays
(1 franc CFA ; 1 centime de dollar). On n'utilise jamais de nombres à virgule pour l'argent
et on ne convertit jamais une monnaie en une autre.
"""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings


@dataclass(frozen=True)
class Monnaie:
    code: str          # ISO 4217
    nom: str           # « francs CFA », « dollars »
    symbole: str       # affiché après le montant : 12 500 F, 12,50 $
    decimales: int     # 0 pour le franc CFA, 2 pour le dollar

    @property
    def facteur(self):
        return 10 ** self.decimales


@dataclass(frozen=True)
class Pays:
    code: str
    nom: str
    indicatif: str                 # sans le +
    chiffres: int                  # chiffres après l'indicatif
    zero_garde: bool               # CI : le 0 initial fait partie du numéro ; RDC : 0 de trunk à retirer
    exemple: str                   # exemple de saisie
    groupes: tuple                 # découpage pour l'affichage du numéro local
    monnaie: Monnaie
    fuseau: str
    operateurs: tuple              # codes de player.models.OPERATEURS proposés aux joueurs
    prefixes: dict = field(default_factory=dict)  # préfixe local -> opérateur (pour les SMS)
    fournisseurs: tuple = ('manuel',)             # fournisseurs de paiement possibles
    regulateur: str = ''
    debuts: tuple = ()                            # premiers chiffres possibles du numéro local (mobiles)
    # Réglages d'argent proposés à l'installation (unités minimales)
    mises: tuple = ()
    mise_min: int = 0
    mise_max: int = 0
    minimum_depot: int = 0
    minimum_retrait: int = 0
    plafond_depot_jour: int = 0


XOF = Monnaie('XOF', 'francs CFA', 'F', 0)
USD = Monnaie('USD', 'dollars', '$', 2)

FICHES = {
    'CI': Pays(
        code='CI', nom="Côte d'Ivoire", indicatif='225', chiffres=10, zero_garde=True,
        exemple='07 00 00 00 00', groupes=(2, 2, 2, 2, 2), monnaie=XOF, fuseau='Africa/Abidjan',
        operateurs=('WAVE', 'ORANGE', 'MTN', 'MOOV'),
        prefixes={'07': 'orange', '05': 'mtn', '01': 'moov'},
        fournisseurs=('manuel', 'jeko', 'cinetpay'), regulateur='LONACI', debuts=('01', '05', '07'),
        mises=(200, 500, 1000, 2500, 5000, 10000, 25000), mise_min=200, mise_max=25000,
        minimum_depot=500, minimum_retrait=1000, plafond_depot_jour=500000),
    'CD': Pays(
        code='CD', nom='République démocratique du Congo', indicatif='243', chiffres=9, zero_garde=False,
        exemple='081 234 5678', groupes=(3, 3, 3), monnaie=USD, fuseau='Africa/Kinshasa',
        operateurs=('VODACOM', 'ORANGE', 'AIRTEL', 'AFRICELL'),
        prefixes={'81': 'vodacom', '82': 'vodacom', '83': 'vodacom', '84': 'orange', '85': 'orange',
                  '89': 'orange', '97': 'airtel', '98': 'airtel', '99': 'airtel', '90': 'africell',
                  '91': 'africell'},
        fournisseurs=('manuel',), regulateur='CSJA (ministère des Finances)', debuts=('8', '9'),
        mises=(50, 100, 200, 500, 1000, 2500), mise_min=50, mise_max=2500,
        minimum_depot=100, minimum_retrait=200, plafond_depot_jour=50000),
}


def pays():
    """Fiche du pays de cette plateforme."""
    code = getattr(settings, 'PAYS', 'CI')
    try:
        return FICHES[code]
    except KeyError:
        raise RuntimeError(f"Pays inconnu : PAYS={code}. Choix possibles : {', '.join(FICHES)}")


def monnaie():
    return pays().monnaie


# --- Montants ------------------------------------------------------------------------------
def _groupes(entier):
    return f'{entier:,}'.replace(',', '\u202f')


def formater(minimes, decimales=None, symbole=None):
    """1250000 -> « 1 250 000 F » (XOF) ; 1250 -> « 12,50 $ » (USD). Sans symbole si symbole=''."""
    m = monnaie()
    decimales = m.decimales if decimales is None else decimales
    symbole = m.symbole if symbole is None else symbole
    try:
        n = int(minimes)
    except (TypeError, ValueError):
        return minimes
    signe = '-' if n < 0 else ''
    n = abs(n)
    if decimales:
        facteur = 10 ** decimales
        texte = f'{_groupes(n // facteur)},{n % facteur:0{decimales}d}'
    else:
        texte = _groupes(n)
    return f'{signe}{texte} {symbole}'.strip()


def vers_minimes(saisie):
    """« 12,5 » ou « 12.50 » -> 1250 (USD) ; « 1 000 » -> 1000 (XOF). Lève ValueError."""
    m = monnaie()
    texte = str(saisie).replace('\u202f', '').replace('\xa0', '').replace(' ', '').replace(',', '.')
    try:
        valeur = Decimal(texte)
    except InvalidOperation:
        raise ValueError('montant invalide')
    minimes = (valeur * m.facteur).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    if minimes != valeur * m.facteur:
        raise ValueError(f'au plus {m.decimales} chiffres après la virgule' if m.decimales else 'pas de centimes')
    return int(minimes)


def en_unites(minimes):
    """1250 -> « 12.50 » (pour remplir un champ de saisie)."""
    m = monnaie()
    if not m.decimales:
        return str(int(minimes))
    n = int(minimes)
    return f'{n // m.facteur}.{n % m.facteur:0{m.decimales}d}' if n >= 0 else '-' + en_unites(-n)


# --- Téléphone ---------------------------------------------------------------------------------
def normaliser(saisie):
    """Numéro saisi -> chiffres E.164 sans le + (« 2250701020304 », « 243812345678 »), ou None.
    Seuls les numéros du pays de la plateforme sont acceptés."""
    p = pays()
    chiffres = ''.join(c for c in str(saisie or '') if c.isdigit())
    if str(saisie or '').strip().startswith('00'):
        chiffres = chiffres[2:]
    if chiffres.startswith(p.indicatif) and len(chiffres) in (len(p.indicatif) + p.chiffres,
                                                              len(p.indicatif) + p.chiffres + 1):
        local = chiffres[len(p.indicatif):]
    else:
        local = chiffres
    if not p.zero_garde and len(local) == p.chiffres + 1 and local.startswith('0'):
        local = local[1:]
    if len(local) != p.chiffres:
        return None
    if p.debuts and not local.startswith(p.debuts):
        return None
    return p.indicatif + local


def afficher_numero(tel):
    """« 243812345678 » -> « +243 812 345 678 »."""
    p = pays()
    if not tel or not tel.startswith(p.indicatif):
        return f'+{tel}' if tel else ''
    local, morceaux, i = tel[len(p.indicatif):], [], 0
    for g in p.groupes:
        morceaux.append(local[i:i + g])
        i += g
    if i < len(local):
        morceaux.append(local[i:])
    return f'+{p.indicatif} ' + ' '.join(m for m in morceaux if m)


def operateur_sms(tel):
    """Opérateur probable d'un numéro (pour le nom d'expéditeur des SMS)."""
    p = pays()
    local = tel[len(p.indicatif):] if tel and tel.startswith(p.indicatif) else (tel or '')
    for prefixe, op in p.prefixes.items():
        if local.startswith(prefixe):
            return op
    return 'autre'

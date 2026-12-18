from django import template

from core.models import Config, Devise
from core.pays import en_unites, formater

register = template.Library()


def _espace(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return n
    signe = '-' if n < 0 else ''
    return signe + f'{abs(n):,}'.replace(',', ' ')


def _devise(devise):
    return devise or Config.get().devise


@register.filter
def montant(valeur, devise=None):
    """Montant avec son unité : « 12 500 F », « 12,50 $ » (argent réel du pays) ou « 12 500 jetons ».
    Les montants sont stockés en unités minimales (franc, centime de dollar) : voir core/pays.py."""
    if _devise(devise) == Devise.REEL:
        return formater(valeur)
    return f'{_espace(valeur)} jetons'


@register.filter
def somme(valeur, devise=None):
    """Même chose sans l'unité (tableaux, boutons de mise)."""
    if _devise(devise) == Devise.REEL:
        return formater(valeur, symbole='')
    return _espace(valeur)


@register.filter
def saisie(valeur):
    """Valeur pour un champ de saisie d'argent réel : 1250 -> 12.50 (USD)."""
    try:
        return en_unites(valeur)
    except (TypeError, ValueError):
        return valeur


@register.filter
def nombre(valeur):
    return _espace(valeur)


@register.filter
def pct(valeur):
    try:
        return f'{float(valeur):.1f} %'.replace('.', ',')
    except (TypeError, ValueError):
        return '—'


@register.filter
def rang(valeur):
    """1 -> 1er, 2 -> 2e (ordinal français abrégé)."""
    try:
        n = int(valeur)
    except (TypeError, ValueError):
        return valeur
    return '1er' if n == 1 else f'{n}e'

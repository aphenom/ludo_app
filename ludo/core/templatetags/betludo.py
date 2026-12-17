from django import template

from core.models import Config, Devise

register = template.Library()


def _espace(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return n
    signe = '-' if n < 0 else ''
    return signe + f'{abs(n):,}'.replace(',', ' ')


@register.filter
def montant(valeur, devise=None):
    """Formate un montant : 12 500 F ou 12 500 jetons."""
    config = Config.get()
    devise = devise or config.devise
    suffixe = config.devise_affichage if devise == Devise.FCFA else 'jetons'
    return f'{_espace(valeur)} {suffixe}'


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

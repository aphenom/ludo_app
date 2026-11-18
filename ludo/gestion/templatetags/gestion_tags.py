from django import template

from jeu.models import Partie, StatutPartie
from player.models import DemandePaiement, StatutDemande

register = template.Library()


@register.simple_tag
def compteurs():
    return {
        'paiements': DemandePaiement.objects.filter(statut=StatutDemande.EN_ATTENTE).count(),
        'litiges': Partie.objects.filter(statut=StatutPartie.LITIGE).count(),
    }


@register.filter
def duree(secondes):
    try:
        s = int(secondes or 0)
    except (TypeError, ValueError):
        return '—'
    return f'{s // 60} min {s % 60:02d} s'

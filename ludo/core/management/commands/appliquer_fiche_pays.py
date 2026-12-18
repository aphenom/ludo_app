"""Applique la fiche du pays de cette plateforme (variable PAYS) aux réglages d'argent :
mises minimale et maximale, paliers de mise, minimums de dépôt et de retrait, plafond, et
fournisseur de paiement s'il n'existe pas dans ce pays.

À lancer une fois à l'installation d'une nouvelle plateforme pays :
    PAYS=CD python manage.py appliquer_fiche_pays
Sur une plateforme déjà initialisée pour un autre pays, la commande refuse sans --forcer.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Config, PalierMise
from core.pays import formater, pays


class Command(BaseCommand):
    help = "Règle les montants (mises, paliers, dépôts) selon la fiche du pays de la plateforme."

    def add_arguments(self, parser):
        parser.add_argument('--forcer', action='store_true',
                            help="Écrase les réglages même s'ils ont été faits pour un autre pays.")

    def handle(self, forcer=False, **opts):
        p = pays()
        config = Config.get()
        if config.pays and config.pays != p.code and not forcer:
            raise CommandError(f'Cette base a été réglée pour {config.pays}, pas pour {p.code}. '
                               'Une plateforme = une base par pays. Ajoutez --forcer seulement si c\'est voulu.')
        if config.mode_argent_reel and not forcer:
            raise CommandError("Le mode argent réel est actif : désactivez-le avant de changer les montants.")
        with transaction.atomic():
            config.pays = p.code
            config.mise_min, config.mise_max = p.mise_min, p.mise_max
            config.minimum_depot, config.minimum_retrait = p.minimum_depot, p.minimum_retrait
            config.plafond_depot_jour = p.plafond_depot_jour
            if config.fournisseur_paiement not in p.fournisseurs:
                config.fournisseur_paiement = 'manuel'
            config.save()
            PalierMise.objects.all().delete()
            PalierMise.objects.bulk_create(PalierMise(montant=m, actif=True) for m in p.mises)
        self.stdout.write(self.style.SUCCESS(
            f'{p.nom} : monnaie {p.monnaie.code}, mises de {formater(p.mise_min)} à {formater(p.mise_max)}, '
            f'paliers {", ".join(formater(m) for m in p.mises)}, fuseau {p.fuseau}.'))

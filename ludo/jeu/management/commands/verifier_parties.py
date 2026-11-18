from django.core.management.base import BaseCommand

from jeu.services import verifier_parties


class Command(BaseCommand):
    help = "Annule les parties en attente expirées (remboursement) et signale les parties sans résultat. " \
           "À lancer toutes les 5 minutes (cron)."

    def add_arguments(self, parser):
        parser.add_argument('--heures-litige', type=int, default=3)

    def handle(self, *args, **opts):
        n_exp, n_lit = verifier_parties(opts['heures_litige'])
        self.stdout.write(f'{n_exp} partie(s) expirée(s) remboursée(s), {n_lit} partie(s) mise(s) en litige.')

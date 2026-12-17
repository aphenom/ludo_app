import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Config, Devise, TypePartie
from core.signing import creer_jeton, lire_jeton, signer
from player import services as wallet
from player.models import DemandePaiement, Transaction, TypeTransaction

from . import services
from .models import Partie, StatutPartie


def joueur(nom, jetons=10000, fcfa=0):
    u = User.objects.create_user(nom, password='x')
    p = u.profil
    p.pseudo = nom
    p.save()
    from django.db import transaction
    with transaction.atomic():
        if jetons:
            wallet.mouvement(p, Devise.JETON, jetons, TypeTransaction.BONUS, 'test')
        if fcfa:
            wallet.mouvement(p, Devise.FCFA, fcfa, TypeTransaction.AJUSTEMENT, 'test')
    return p


def sans_fidelite():
    """Désactive défi, série et missions pour les tests qui vérifient des soldes exacts."""
    Config.objects.update(defi_actif=False, serie_active=False, missions_actives=False)


def solde(p, devise=Devise.JETON):
    p.wallet.refresh_from_db()
    return p.wallet.solde(devise)


def resultat_plateforme(devise=Devise.JETON):
    return sum(Transaction.objects.filter(profil=None, devise=devise).values_list('montant', flat=True))


@override_settings(GAME_SHARED_SECRET='test-secret')
class PartieTests(TestCase):
    def setUp(self):
        sans_fidelite()
        self.a, self.b, self.c = joueur('awa'), joueur('koffi'), joueur('yao')

    def test_partie_multijoueur_complete(self):
        p = services.creer_partie(self.a, TypePartie.PRIVEE, 1000, 3)
        self.assertEqual(solde(self.a), 9000)
        services.rejoindre_partie(self.b, p.code)
        p.refresh_from_db()
        self.assertEqual(p.statut, StatutPartie.ATTENTE)
        services.rejoindre_partie(self.c, p.code)
        p.refresh_from_db()
        self.assertEqual(p.statut, StatutPartie.EN_COURS)
        self.assertEqual((p.cagnotte, p.commission, p.gain_vainqueur), (3000, 300, 2700))
        services.terminer_partie(p, 1, {'coups': 80})
        services.terminer_partie(p, 2, {'coups': 80})  # idempotent : ignoré
        self.assertEqual(solde(self.b), 9000 + 2700)
        self.assertEqual(solde(self.c), 9000)
        self.assertEqual(resultat_plateforme(), 300)
        # Conservation : ce qui est sorti des joueurs = gains + commission
        self.assertEqual(solde(self.a) + solde(self.b) + solde(self.c) + resultat_plateforme(), 30000)

    def test_bot_victoire_et_defaite(self):
        p = services.creer_partie(self.a, TypePartie.BOT, 1000)
        self.assertEqual(p.statut, StatutPartie.EN_COURS)
        self.assertEqual(p.gain_vainqueur, 1800)
        services.terminer_partie(p, 0)
        self.assertEqual(solde(self.a), 10800)
        self.assertEqual(resultat_plateforme(), -800)
        p2 = services.creer_partie(self.a, TypePartie.BOT, 1000)
        services.terminer_partie(p2, 1)
        self.assertEqual(solde(self.a), 9800)
        self.assertEqual(resultat_plateforme(), 200)

    def test_solde_insuffisant(self):
        pauvre = joueur('pauvre', jetons=100)
        with self.assertRaises(wallet.SoldeInsuffisant):
            services.creer_partie(pauvre, TypePartie.BOT, 200)
        self.assertEqual(Partie.objects.count(), 0)

    def test_quitter_et_expiration(self):
        p = services.creer_partie(self.a, TypePartie.PUBLIQUE, 500, 4)
        services.rejoindre_partie(self.b, p.code)
        services.quitter_partie(self.a, p.code)
        self.assertEqual(solde(self.a), 10000)
        p.refresh_from_db()
        self.assertEqual(list(p.participations.values_list('pseudo', 'siege', 'couleur')), [('koffi', 0, 'red')])
        Partie.objects.filter(pk=p.pk).update(expire_le=timezone.now() - timedelta(minutes=1))
        services.verifier_parties()
        p.refresh_from_db()
        self.assertEqual(p.statut, StatutPartie.ANNULEE)
        self.assertEqual(solde(self.b), 10000)

    def test_type_desactive_et_mise_hors_palier(self):
        config = Config.get()
        config.activer_bot = False
        config.save()
        with self.assertRaises(services.OperationRefusee):
            services.creer_partie(self.a, TypePartie.BOT, 1000)
        with self.assertRaises(services.OperationRefusee):
            services.creer_partie(self.a, TypePartie.PRIVEE, 1234, 2)

    def test_mode_argent_reel(self):
        config = Config.get()
        config.mode_argent_reel = True
        config.save()
        riche = joueur('riche', jetons=0, fcfa=5000)
        p = services.creer_partie(riche, TypePartie.BOT, 1000)
        self.assertEqual(p.devise, Devise.FCFA)
        self.assertEqual(solde(riche, Devise.FCFA), 4000)

    def test_jeton_de_jeu(self):
        p = services.creer_partie(self.a, TypePartie.BOT, 1000)
        url = services.url_jeu(p, p.participations.get(siege=0))
        jeton = url.split('t=')[1]
        data = lire_jeton(jeton)
        self.assertEqual(data['p'], p.code)
        self.assertEqual([r['b'] for r in data['roster']], [False, True])
        self.assertIsNone(lire_jeton(jeton[:-2] + 'xx'))
        self.assertIsNone(lire_jeton(creer_jeton({'p': 1}, ttl=-5)))

    def test_regles_figees_a_la_creation(self):
        config = Config.get()
        config.sortie_sur_un, config.barrages = False, True
        config.save()
        p = services.creer_partie(self.a, TypePartie.BOT, 1000)
        config.sortie_sur_un, config.barrages = True, False
        config.save()
        data = lire_jeton(services.url_jeu(p, p.participations.get(siege=0)).split('t=')[1])
        self.assertEqual((data['s1'], data['bar']), (False, True))  # la partie garde ses règles
        self.assertIn('sortie sur 6 uniquement', p.regles)

    def test_api_evenement_signee(self):
        p = services.creer_partie(self.a, TypePartie.BOT, 1000)
        corps = json.dumps({'event': 'fin', 'code': p.code, 'gagnant': 0, 'coups': 50, 'duree': 300,
                            'journal': [[0, 6, 'x']]}).encode()
        url = reverse('jeu:api_evenement')
        r = self.client.post(url, corps, content_type='application/json', HTTP_X_BETLUDO_SIGNATURE='mauvaise')
        self.assertEqual(r.status_code, 403)
        r = self.client.post(url, corps, content_type='application/json', HTTP_X_BETLUDO_SIGNATURE=signer(corps))
        self.assertEqual(r.json()['statut'], 'TERMINEE')
        self.assertEqual(solde(self.a), 10800)
        self.assertTrue(p.evenements.filter(type='journal').exists())


class PaiementTests(TestCase):
    def setUp(self):
        sans_fidelite()
        c = Config.get()
        c.mode_argent_reel = True
        c.save()
        self.j = joueur('ali', jetons=0, fcfa=0)

    def test_depot_manuel_puis_retrait_rejete(self):
        d = wallet.creer_depot(self.j, 5000, '+2250701020304', 'ORANGE')
        self.assertEqual(solde(self.j, Devise.FCFA), 0)
        wallet.valider_depot(d)
        wallet.valider_depot(d)  # idempotent
        self.assertEqual(solde(self.j, Devise.FCFA), 5000)
        r = wallet.creer_retrait(self.j, 3000, '+2250701020304', 'ORANGE')
        self.assertEqual(solde(self.j, Devise.FCFA), 2000)
        wallet.rejeter_demande(r)
        self.assertEqual(solde(self.j, Devise.FCFA), 5000)
        r2 = wallet.creer_retrait(self.j, 5000, '+2250701020304', 'WAVE')
        wallet.valider_retrait(r2)
        self.assertEqual(solde(self.j, Devise.FCFA), 0)
        self.assertEqual(DemandePaiement.objects.filter(statut='VALIDEE').count(), 2)

    def test_retrait_superieur_au_solde(self):
        with self.assertRaises(wallet.SoldeInsuffisant):
            wallet.creer_retrait(self.j, 1000, '+2250701020304', 'ORANGE')
        self.assertEqual(DemandePaiement.objects.count(), 0)

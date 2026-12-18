"""Fiche pays : Côte d'Ivoire (francs CFA) et RDC (dollars, centimes)."""
from io import StringIO
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from core import pays as P
from core.models import Config, Devise, PalierMise, TypePartie
from core.signing import lire_jeton
from core.templatetags.betludo import montant, somme
from jeu import services
from jeu.tests import joueur, sans_fidelite, solde


class FicheTests(TestCase):
    def test_cote_d_ivoire(self):
        self.assertEqual(P.normaliser('07 01 02 03 04'), '2250701020304')
        self.assertEqual(P.normaliser('+225 05 01 02 03 04'), '2250501020304')
        self.assertIsNone(P.normaliser('081 234 5678'))  # numéro de RDC refusé
        self.assertEqual(P.formater(1250000), '1\u202f250\u202f000 F')
        self.assertEqual(P.vers_minimes('1 000'), 1000)
        with self.assertRaises(ValueError):
            P.vers_minimes('10,5')  # pas de centimes en francs CFA

    @override_settings(PAYS='CD')
    def test_rdc(self):
        self.assertEqual(P.normaliser('081 234 5678'), '243812345678')
        self.assertEqual(P.normaliser('+243 99 123 4567'), '243991234567')
        self.assertEqual(P.normaliser('00243 81 234 5678'), '243812345678')
        self.assertIsNone(P.normaliser('07 01 02 03 04'))
        self.assertEqual(P.afficher_numero('243812345678'), '+243 812 345 678')
        self.assertEqual(P.operateur_sms('243812345678'), 'vodacom')
        self.assertEqual(P.formater(1250), '12,50 $')
        self.assertEqual(P.formater(123456789), '1\u202f234\u202f567,89 $')
        self.assertEqual(P.vers_minimes('12,5'), 1250)
        self.assertEqual(P.vers_minimes('0.50'), 50)
        self.assertEqual(P.en_unites(1250), '12.50')
        with self.assertRaises(ValueError):
            P.vers_minimes('1,234')
        self.assertEqual(montant(1250, Devise.REEL), '12,50 $')
        self.assertEqual(somme(50, Devise.REEL), '0,50')
        self.assertEqual(montant(1250, Devise.JETON), '1\u202f250 jetons')

    def test_pays_inconnu(self):
        with override_settings(PAYS='XX'), self.assertRaises(RuntimeError):
            P.pays()


@override_settings(PAYS='CD', GAME_SHARED_SECRET='test-secret', PUSH_SYNC=True)
class PlateformeRdcTests(TestCase):
    def setUp(self):
        sans_fidelite()
        out = StringIO()
        call_command('appliquer_fiche_pays', stdout=out)
        self.assertIn('0,50 $', out.getvalue())
        self.config = Config.get()
        self.config.mode_argent_reel = True
        self.config.minimum_retrait = 200
        self.config.save()
        self.a = joueur('awa')

    def test_reglages_appliques(self):
        self.assertEqual((self.config.pays, self.config.mise_min, self.config.mise_max), ('CD', 50, 2500))
        self.assertEqual(sorted(PalierMise.objects.values_list('montant', flat=True)), [50, 100, 200, 500, 1000, 2500])
        with override_settings(PAYS='CI'), self.assertRaises(CommandError):
            call_command('appliquer_fiche_pays', stdout=StringIO())

    def test_depot_en_dollars_et_operateurs_du_pays(self):
        self.client.force_login(self.a.user)
        r = self.client.get(reverse('player:portefeuille') + '?onglet=depot')
        self.assertContains(r, 'M-Pesa (Vodacom)')
        self.assertNotContains(r, 'Wave')
        r = self.client.post(reverse('player:depot'), {'montant': '12,50', 'operateur': 'VODACOM', 'numero': '081 234 5678'})
        self.assertEqual(r.status_code, 302)
        from player.models import DemandePaiement
        from player.services import valider_depot
        d = DemandePaiement.objects.get()
        self.assertEqual((d.montant, str(d.numero)), (1250, '+243812345678'))
        valider_depot(d)
        self.assertEqual(solde(self.a, Devise.REEL), 1250)
        self.assertContains(self.client.get(reverse('player:portefeuille')), '12,50 $')
        r = self.client.post(reverse('player:depot'), {'montant': '5', 'operateur': 'WAVE', 'numero': '081 234 5678'})
        self.assertEqual(DemandePaiement.objects.count(), 1)  # Wave n'existe pas en RDC
        r = self.client.post(reverse('player:depot'), {'montant': '5', 'operateur': 'ORANGE', 'numero': '07 01 02 03 04'})
        self.assertEqual(DemandePaiement.objects.count(), 1)  # numéro ivoirien refusé

    def test_partie_en_dollars(self):
        from player.models import TypeTransaction
        from player.services import mouvement
        mouvement(self.a, Devise.REEL, 1000, TypeTransaction.AJUSTEMENT, 'test')
        self.client.force_login(self.a.user)
        r = self.client.get(reverse('jeu:bot'))
        self.assertContains(r, '0,50')
        self.assertContains(r, '"dec": 2')
        r = self.client.post(reverse('jeu:bot'), {'mise': '100'})
        from jeu.models import Partie
        partie = Partie.objects.get()
        self.assertEqual((partie.devise, partie.mise, partie.gain_vainqueur), (Devise.REEL, 100, 180))
        jeton = lire_jeton(parse_qs(urlparse(self.client.get(reverse('jeu:jouer', args=[partie.code]))['Location']).query)['t'][0])
        self.assertEqual((jeton['cur'], jeton['dec'], jeton['gain']), ('$', 2, 180))
        services.terminer_partie(partie, 0, {})
        self.assertEqual(solde(self.a, Devise.REEL), 1000 - 100 + 180)
        self.assertContains(self.client.get(reverse('jeu:resultat', args=[partie.code])), '1,80 $')

    def test_connexion_par_code_avec_un_numero_rdc(self):
        from player.models import CodeConnexion
        with override_settings(DEBUG=False, OTP_AFFICHER_CODE=False, SMS_PROVIDER='console', OTP_NUMEROS_TEST={}):
            r = self.client.post(reverse('player:connexion'), {'telephone': '081 234 5678'})
            self.assertRedirects(r, reverse('player:connexion_code'), fetch_redirect_response=False)
            self.assertContains(self.client.get(reverse('player:connexion_code')), '+243 812 345 678')
            self.client.post(reverse('player:connexion_code'), {'code': CodeConnexion.objects.get().code})
            self.client.post(reverse('player:connexion_inscription'), {'pseudo': 'Kabeya', 'pays_residence': 'CD', 'majeur': 'on'})
        u = User.objects.get(username='243812345678')
        self.assertEqual((u.profil.pseudo, u.profil.pays_residence), ('Kabeya', 'CD'))

    def test_gestion_en_dollars(self):
        admin = User.objects.create_user('admin', password='x', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        r = self.client.get(reverse('gestion:configuration'))
        self.assertContains(r, 'value="0.50"')       # mise minimale affichée en dollars
        self.assertNotContains(r, 'value="jeko"')    # Jèko n'existe qu'en Côte d'Ivoire
        self.assertContains(r, 'République démocratique du Congo')
        from gestion.forms import AjustementForm
        f = AjustementForm({'devise': 'REEL', 'montant': '-2,25', 'motif': 'test'})
        self.assertTrue(f.is_valid())
        self.assertEqual(f.cleaned_data['montant'], -225)

    def test_controle_de_coherence(self):
        from core.checks import coherence_pays
        self.assertEqual(coherence_pays(None), [])
        with override_settings(PAYS='CI'):
            self.assertEqual(coherence_pays(None)[0].id, 'betludo.W001')

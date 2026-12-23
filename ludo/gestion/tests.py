from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Config, TypePartie
from jeu import services
from jeu.tests import joueur, sans_fidelite


@override_settings(GAME_SHARED_SECRET='test-secret')
class PagesTests(TestCase):
    """Chaque page s'affiche (joueur et administrateur), dans les deux modes d'argent."""

    def setUp(self):
        sans_fidelite()
        self.a, self.b = joueur('awa'), joueur('koffi')
        self.admin = User.objects.create_user('admin', password='x', is_staff=True, is_superuser=True)
        self.bot = services.creer_partie(self.a, TypePartie.BOT, 1000)
        services.terminer_partie(self.bot, 1, {'coups': 40, 'journal': [[0, 6, 1, 0, 16, 0]]})
        self.multi = services.creer_partie(self.a, TypePartie.PRIVEE, 1000, 2)

    def _pages_joueur(self):
        self.client.force_login(self.a.user)
        for url in [reverse('jeu:accueil'), reverse('jeu:bot'), reverse('jeu:creer'),
                    reverse('jeu:salle', args=[self.multi.code]), reverse('jeu:etat', args=[self.multi.code]),
                    reverse('jeu:resultat', args=[self.bot.code]), reverse('jeu:historique'),
                    reverse('player:portefeuille'), '/portefeuille/?onglet=depot', '/portefeuille/?onglet=retrait',
                    reverse('player:profil'), reverse('player:page', args=['faq']), reverse('alertes:centre')]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
        r = self.client.get(reverse('jeu:jouer', args=[self.bot.code]))
        self.assertEqual(r.status_code, 302)

    def test_pages_joueur_jetons(self):
        self._pages_joueur()

    def test_pages_joueur_argent_reel(self):
        c = Config.get()
        c.mode_argent_reel = True
        c.save()
        self._pages_joueur()

    def test_rejoindre_par_lien(self):
        self.client.force_login(self.b.user)
        r = self.client.get(reverse('jeu:salle', args=[self.multi.code]))
        self.assertContains(r, 'Rejoindre')
        r = self.client.post(reverse('jeu:rejoindre', args=[self.multi.code]))
        self.assertRedirects(r, reverse('jeu:jouer', args=[self.multi.code]), fetch_redirect_response=False)
        r = self.client.get(reverse('jeu:jouer', args=[self.multi.code]))
        self.assertTrue(r['Location'].startswith('http://localhost:8080/?t='))

    def test_visiteur(self):
        for url in [reverse('jeu:accueil'), reverse('account_login'), reverse('player:connexion'),
                    reverse('jeu:salle', args=[self.multi.code]), '/manifest.webmanifest', '/sw.js', '/hors-ligne/']:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        r = self.client.get('/accounts/signup/?ref=' + self.a.code)
        self.assertRedirects(r, '/connexion/?ref=' + self.a.code, fetch_redirect_response=False)

    @override_settings(DEBUG=False, OTP_AFFICHER_CODE=False, SMS_PROVIDER='console', OTP_NUMEROS_TEST={})
    def test_inscription_par_code_sms(self):
        from player.models import CodeConnexion
        self.client.get(reverse('player:connexion') + '?ref=' + self.a.code)
        r = self.client.post(reverse('player:connexion'), {'telephone': '07 01 02 03 04'})
        self.assertRedirects(r, reverse('player:connexion_code'), fetch_redirect_response=False)
        code = CodeConnexion.objects.get(telephone='2250701020304').code
        self.assertNotContains(self.client.get(reverse('player:connexion_code')), code)  # jamais affiché en production
        r = self.client.post(reverse('player:connexion_code'), {'code': code})
        self.assertRedirects(r, reverse('player:connexion_inscription'), fetch_redirect_response=False)
        r = self.client.get(reverse('player:connexion_inscription'))
        self.assertContains(r, self.a.code)  # code de parrainage prérempli
        r = self.client.post(reverse('player:connexion_inscription'), {
            'pseudo': 'Nouvo', 'pays_residence': 'CI', 'majeur': 'on', 'code_parrain': self.a.code})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        u = User.objects.get(username='2250701020304')
        self.assertFalse(u.has_usable_password())
        self.assertEqual(u.profil.pseudo, 'Nouvo')
        self.assertEqual(str(u.profil.contact), '+2250701020304')
        self.assertEqual(u.profil.invite_par, self.a)
        self.assertEqual(u.profil.wallet.solde_jetons, Config.get().jetons_bienvenue)
        # Reconnexion : directement connecté, sans repasser par l'inscription
        self.client.logout()
        self.client.post(reverse('player:connexion'), {'telephone': '+225 0701020304'})
        code = CodeConnexion.objects.filter(telephone='2250701020304').first().code
        r = self.client.post(reverse('player:connexion_code'), {'code': code})
        self.assertRedirects(r, reverse('jeu:accueil'), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), u.pk)

    def test_pages_gestion(self):
        self.client.force_login(self.admin)
        for url in [reverse('gestion:tdb'), reverse('gestion:tdb') + '?jours=7', reverse('gestion:configuration'),
                    reverse('gestion:parties'), reverse('gestion:partie', args=[self.bot.code]),
                    reverse('gestion:partie', args=[self.multi.code]), reverse('gestion:joueurs'),
                    reverse('gestion:joueur', args=[self.a.pk]), reverse('gestion:transactions'),
                    reverse('gestion:transactions') + '?export=csv', reverse('gestion:paiements'),
                    reverse('gestion:notifications'), reverse('gestion:fidelite'),
                    reverse('admin:index')]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)

    def test_gestion_interdite_aux_joueurs(self):
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get(reverse('gestion:tdb')).status_code, 302)

    def test_config_enregistrement(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('gestion:configuration'))
        form = r.context['form']
        data = {}
        for name, field in form.fields.items():
            v = form.initial.get(name)
            if isinstance(v, bool):
                if v:
                    data[name] = 'on'
            elif v is not None and name not in ('logo', 'icone', 'image_accueil'):
                data[name] = v
        data['mode_argent_reel'] = 'on'
        pal = r.context['paliers']
        data.update({'paliers-TOTAL_FORMS': str(pal.initial_form_count()), 'paliers-INITIAL_FORMS': str(pal.initial_form_count()),
                     'paliers-MIN_NUM_FORMS': '0', 'paliers-MAX_NUM_FORMS': '1000'})
        for i, f in enumerate(pal.forms):
            if f.instance.pk:
                data.update({f'paliers-{i}-id': f.instance.pk, f'paliers-{i}-montant': f.instance.montant,
                             f'paliers-{i}-actif': 'on', f'paliers-{i}-pour_bot': 'on', f'paliers-{i}-pour_multijoueur': 'on'})
        r = self.client.post(reverse('gestion:configuration'), data)
        self.assertEqual(r.status_code, 302, r.context and (r.context['form'].errors, r.context['paliers'].errors, r.context['paliers'].non_form_errors()))
        self.assertTrue(Config.get().mode_argent_reel)

    def test_actions_admin(self):
        self.client.force_login(self.admin)
        services.rejoindre_partie(self.b, self.multi.code)
        r = self.client.post(reverse('gestion:partie_action', args=[self.multi.code]), {'action': 'vainqueur', 'siege': 1})
        self.assertEqual(r.status_code, 302)
        self.multi.refresh_from_db()
        self.assertEqual(self.multi.vainqueur.profil, self.b)
        r = self.client.post(reverse('gestion:joueur_action', args=[self.b.pk]),
                             {'action': 'ajuster', 'devise': 'JETON', 'montant': -500, 'motif': 'test'})
        self.b.wallet.refresh_from_db()
        self.assertEqual(self.b.wallet.solde_jetons, 10000 - 1000 + 1800 - 500)
        self.client.post(reverse('gestion:joueur_action', args=[self.b.pk]), {'action': 'bloquer', 'motif': 'fraude'})
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get(reverse('jeu:accueil')).status_code, 403)

    def test_valeurs_de_formulaire_non_localisees(self):
        """Régression : 1000 ne doit pas être rendu « 1 000 » dans value=... (séparateur de milliers)."""
        import re
        self.client.force_login(self.b.user)
        html = self.client.get(reverse('jeu:bot')).content.decode()
        valeurs = re.findall(r'name="mise" value="([^"]+)"', html)
        self.assertIn('1000', valeurs)
        r = self.client.post(reverse('jeu:bot'), {'mise': '10000'})
        self.assertIn('/jouer/', r['Location'])

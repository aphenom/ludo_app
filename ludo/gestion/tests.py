from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Config, TypePartie
from jeu import services
from jeu.tests import joueur


@override_settings(GAME_SHARED_SECRET='test-secret')
class PagesTests(TestCase):
    """Chaque page s'affiche (joueur et administrateur), dans les deux modes d'argent."""

    def setUp(self):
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
                    reverse('player:profil'), reverse('player:page', args=['faq'])]:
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
        for url in [reverse('jeu:accueil'), reverse('account_login'), reverse('account_signup'),
                    reverse('jeu:salle', args=[self.multi.code])]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_inscription_par_telephone(self):
        r = self.client.post(reverse('account_signup') + '?ref=' + self.a.code, {
            'username': '07 01 02 03 04', 'password1': 'Ludo2026!', 'password2': 'Ludo2026!', 'pseudo': 'Nouvo',
            'pays_residence': 'CI', 'majeur': 'on', 'code_parrain': self.a.code})
        self.assertEqual(r.status_code, 302, r.content[:2000])
        u = User.objects.get(username='2250701020304')
        self.assertEqual(u.profil.pseudo, 'Nouvo')
        self.assertEqual(u.profil.invite_par, self.a)
        self.assertEqual(u.profil.wallet.solde_jetons, Config.get().jetons_bienvenue)
        self.client.logout()
        r = self.client.post(reverse('account_login'), {'login': '0701020304', 'password': 'Ludo2026!'})
        self.assertEqual(r.status_code, 302)

    def test_pages_gestion(self):
        self.client.force_login(self.admin)
        for url in [reverse('gestion:tdb'), reverse('gestion:tdb') + '?jours=7', reverse('gestion:configuration'),
                    reverse('gestion:parties'), reverse('gestion:partie', args=[self.bot.code]),
                    reverse('gestion:partie', args=[self.multi.code]), reverse('gestion:joueurs'),
                    reverse('gestion:joueur', args=[self.a.pk]), reverse('gestion:transactions'),
                    reverse('gestion:transactions') + '?export=csv', reverse('gestion:paiements'),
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
            elif v is not None and name != 'logo':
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

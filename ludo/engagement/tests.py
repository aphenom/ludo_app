"""Défi du jour, série de jours et mission du jour."""
import json
from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from alertes.models import Notification
from core.models import Config, Devise
from core.signing import signer
from jeu import services as jeu
from jeu.tests import joueur, solde
from player.services import OperationRefusee

from . import services
from .models import Defi, DefiEssai, MissionJour, Serie


def config(**kw):
    Config.objects.update(**kw)
    return Config.get()


def ouvrir_defi(**kw):
    maintenant = timezone.now()
    d = services.defi_du_jour()
    Defi.objects.filter(pk=d.pk).update(debut=maintenant - timedelta(hours=1), fin=maintenant + timedelta(hours=1), **kw)
    d.refresh_from_db()
    return d


def finir(partie, gagnant_siege, stats, test=None):
    corps = json.dumps({'event': 'fin', 'code': partie.code, 'gagnant': gagnant_siege, 'coups': 80, 'duree': 300,
                        'auto': {'0': stats.get('auto', 0), '1': 0},
                        'stats': {'0': stats, '1': {'captures': 1, 'arrives': 4 if gagnant_siege == 1 else 2, 'coups': 40}}}).encode()
    return test.client.post('/api/jeu/evenement/', corps, content_type='application/json',
                            HTTP_X_BETLUDO_SIGNATURE=signer(corps))


@override_settings(GAME_SHARED_SECRET='test-secret', PUSH_SYNC=True)
class DefiTests(TestCase):
    def setUp(self):
        config(serie_active=False, missions_actives=False, defi_essais=2, defi_gains='3000,1500')
        self.a, self.b = joueur('awa', jetons=0), joueur('koffi', jetons=0)

    def test_score(self):
        score, d = services.calculer_score(True, {'captures': 2, 'arrives': 4, 'coups': 40})
        self.assertEqual(score, 1000 + 600 + 200 + 200)
        score, d = services.calculer_score(False, {'captures': 1, 'arrives': 2, 'coups': 50})
        self.assertEqual(score, 300 + 100)
        score, d = services.calculer_score(True, {'captures': 0, 'arrives': 4, 'coups': 40}, auto=20)
        self.assertEqual(score, (1000 + 600 + 200) // 2)  # la moitié des coups joués par l'ordinateur

    def test_ferme_avant_l_heure(self):
        d = services.defi_du_jour()
        Defi.objects.filter(pk=d.pk).update(debut=timezone.now() + timedelta(hours=1), fin=timezone.now() + timedelta(hours=2))
        with self.assertRaises(OperationRefusee):
            services.lancer_essai(self.a)

    def test_essai_gratuit_note_et_limite(self):
        ouvrir_defi()
        p1 = services.lancer_essai(self.a)
        self.assertTrue(p1.defi)
        self.assertEqual((p1.mise, p1.gain_vainqueur, p1.statut), (0, 0, 'EN_COURS'))
        self.assertEqual(services.lancer_essai(self.a), p1)  # partie en cours : on la reprend
        self.assertEqual(solde(self.a), 0)
        self.client.force_login(self.a.user)
        r = self.client.get(reverse('jeu:jouer', args=[p1.code]))
        from core.signing import lire_jeton
        from urllib.parse import parse_qs, urlparse
        jeton = lire_jeton(parse_qs(urlparse(r['Location']).query)['t'][0])
        self.assertEqual(jeton['df'], 1)
        self.assertEqual(finir(p1, 0, {'captures': 2, 'arrives': 4, 'coups': 40}, self).status_code, 200)
        e = DefiEssai.objects.get(partie=p1)
        self.assertEqual((e.score, e.victoire), (2000, True))
        self.assertEqual(solde(self.a), 0)  # aucune mise, aucun gain direct
        p2 = services.lancer_essai(self.a)
        finir(p2, 1, {'captures': 0, 'arrives': 1, 'coups': 60}, self)
        with self.assertRaises(OperationRefusee):
            services.lancer_essai(self.a)
        r = self.client.get(reverse('jeu:resultat', args=[p1.code]))
        self.assertContains(r, '2\u202f000 pts')
        self.assertContains(r, 'Rapidité')

    def test_classement_cloture_et_gains(self):
        d = ouvrir_defi()
        pa = services.lancer_essai(self.a)
        finir(pa, 1, {'captures': 1, 'arrives': 2, 'coups': 50}, self)          # 400
        pb = services.lancer_essai(self.b)
        finir(pb, 0, {'captures': 0, 'arrives': 4, 'coups': 70}, self)          # 1600 + 50
        lignes = services.classement(d)
        self.assertEqual([(l['pseudo'], l['score']) for l in lignes], [('koffi', 1650), ('awa', 400)])
        self.client.force_login(self.a.user)
        r = self.client.get(reverse('engagement:defi'))
        self.assertContains(r, 'koffi')
        self.assertContains(r, '+3\u202f000')
        with self.captureOnCommitCallbacks(execute=True):
            services.cloturer(d)
            services.cloturer(d)  # idempotent
        self.assertEqual((solde(self.b), solde(self.a)), (3000, 1500))
        self.assertTrue(Notification.objects.filter(user=self.b.user, kind='defi', body__contains='1er').exists())
        d.refresh_from_db()
        self.assertEqual(d.resultats[0]['gain'], 3000)

    def test_pas_de_jetons_en_argent_reel(self):
        config(mode_argent_reel=True)
        d = ouvrir_defi()
        pa = services.lancer_essai(self.a)
        finir(pa, 0, {'captures': 0, 'arrives': 4, 'coups': 60}, self)
        self.assertEqual(Config.get().devise, Devise.FCFA)
        services.cloturer(d)
        self.assertEqual(solde(self.a), 0)
        self.assertEqual(solde(self.a, Devise.FCFA), 0)

    def test_pause_de_jeu_bloque_le_defi(self):
        ouvrir_defi()
        self.a.auto_exclu_jusqua = timezone.now() + timedelta(days=1)
        self.a.save()
        with self.assertRaises(OperationRefusee):
            services.lancer_essai(self.a)

    def test_tache_annonce_puis_cloture_apres_grace(self):
        d = ouvrir_defi()
        self.a.user.last_login = timezone.now()
        self.a.user.save()
        with self.captureOnCommitCallbacks(execute=True):
            bilan = services.tache_defi()
        self.assertEqual(bilan['defi_annonce'], 1)
        self.assertEqual(services.tache_defi()['defi_annonce'], 0)  # une seule annonce
        Defi.objects.filter(pk=d.pk).update(fin=timezone.now() - timedelta(minutes=10))
        self.assertEqual(services.tache_defi()['defi_clotures'], 0)  # grâce de 20 minutes
        Defi.objects.filter(pk=d.pk).update(fin=timezone.now() - timedelta(minutes=25))
        self.assertEqual(services.tache_defi()['defi_clotures'], 1)

    def test_desactive(self):
        config(defi_actif=False)
        self.assertIsNone(services.defi_du_jour())
        self.client.force_login(self.a.user)
        self.assertNotContains(self.client.get(reverse('jeu:accueil')), 'Défi du jour')


@override_settings(GAME_SHARED_SECRET='test-secret', PUSH_SYNC=True)
class SerieMissionTests(TestCase):
    def setUp(self):
        config(defi_actif=False, serie_paliers='3:500', mission_recompense=200)
        self.a = joueur('awa', jetons=0)
        self.j = timezone.localdate()

    def _jour(self, n):
        from django.db import transaction
        with transaction.atomic():
            return services.maj_serie(self.a, self.j + timedelta(days=n))

    def test_serie_joker_et_remise_a_zero(self):
        self._jour(0)
        self._jour(0)  # deux parties le même jour : un seul jour
        self._jour(1)
        s = self._jour(2)
        self.assertEqual(s.actuelle, 3)
        self.assertEqual(solde(self.a), 500)  # palier des 3 jours
        # jour 3 manqué : joker de la semaine utilisé
        s = self._jour(4)
        self.assertEqual(s.actuelle, 4)
        self.assertTrue(s.joker_semaine)
        self.assertEqual(services.serie_affichee(s, self.j + timedelta(days=9)), 0)
        s = self._jour(9)
        self.assertEqual((s.actuelle, s.record), (1, 4))
        self.assertEqual(solde(self.a), 500)  # le palier n'est pas payé deux fois… dans la même série

    def test_pas_de_serie_ni_mission_en_argent_reel(self):
        config(mode_argent_reel=True)
        self.assertIsNone(self._jour(0))
        self.assertIsNone(services.mission_du_jour(self.a))

    def test_mission_du_jour_stable_et_recompensee_une_fois(self):
        m1 = services.mission_du_jour(self.a)
        self.assertEqual(services.mission_du_jour(self.a).pk, m1.pk)
        MissionJour.objects.filter(pk=m1.pk).update(code='jouer', objectif=2)
        b = joueur('koffi')
        for _ in range(3):
            self.a.wallet.refresh_from_db()
            from django.db import transaction
            with transaction.atomic():
                from player.services import mouvement
                from player.models import TypeTransaction
                mouvement(self.a, Devise.JETON, 1000, TypeTransaction.AJUSTEMENT, 'test')
                mouvement(b, Devise.JETON, 1000, TypeTransaction.AJUSTEMENT, 'test')
            p = jeu.creer_partie(self.a, 'PRIVEE', 1000, 2)
            jeu.rejoindre_partie(b, p.code)
            with self.captureOnCommitCallbacks(execute=True):
                jeu.terminer_partie(p, 1, {'stats': {'0': {'captures': 1, 'arrives': 1, 'coups': 30}}})
        m = MissionJour.objects.get(pk=m1.pk)
        self.assertEqual((m.progres, bool(m.terminee_le)), (2, True))
        bonus = self.a.transactions.filter(description='Mission du jour réussie')
        self.assertEqual([t.montant for t in bonus], [200])
        self.assertTrue(Notification.objects.filter(user=self.a.user, kind='mission').exists())
        self.assertEqual(Serie.objects.get(profil=self.a).actuelle, 1)

    def test_cartes_d_accueil(self):
        config(defi_actif=True)
        ouvrir_defi()
        self.client.force_login(self.a.user)
        r = self.client.get(reverse('jeu:accueil'))
        self.assertContains(r, 'Mission du jour')
        self.assertContains(r, '🔥')
        self.assertContains(r, 'Défi du jour')
        self.assertContains(r, 'essais gratuits')

    def test_configuration_par_l_equipe(self):
        from django.contrib.auth.models import User
        admin = User.objects.create_user('admin', password='x', is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        r = self.client.get(reverse('gestion:configuration'))
        self.assertContains(r, 'Défi du jour, série et missions')
        config(defi_actif=True)
        ouvrir_defi()
        services.lancer_essai(self.a)
        self.assertEqual(self.client.get(reverse('gestion:fidelite')).status_code, 200)
        self.assertContains(r, 'name="defi_gains"')

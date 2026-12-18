"""Briques reprises de MaxQuiz : connexion par code SMS, paiement Jèko, notifications push."""
import hashlib
import hmac
import json
from datetime import timedelta
from unittest import mock

from cryptography.hazmat.primitives import hashes as _h
from cryptography.hazmat.primitives import serialization as _s
from cryptography.hazmat.primitives.asymmetric import ec as _ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Config, Devise, TypePartie
from jeu import services
from jeu.tests import joueur, sans_fidelite, solde
from player import jeko
from player.models import CodeConnexion, DemandePaiement, StatutDemande
from player.services import creer_depot

from . import push
from .models import Notification, PushDevice, Rappel
from .rappels import envoyer_rappels

VAPID_PRIV, VAPID_PUB = push.generate_vapid_keys()


def argent_reel(**kw):
    c = Config.get()
    c.mode_argent_reel = True
    for k, v in kw.items():
        setattr(c, k, v)
    c.save()
    return c


# --- Connexion par code SMS ------------------------------------------------------------
@override_settings(DEBUG=False, OTP_AFFICHER_CODE=False, SMS_PROVIDER='console', OTP_NUMEROS_TEST={})
class ConnexionSmsTests(TestCase):
    def _demander(self, tel='0701020304'):
        return self.client.post(reverse('player:connexion'), {'telephone': tel})

    def test_numero_invalide(self):
        r = self._demander('12')
        self.assertContains(r, 'Numéro invalide')
        self.assertFalse(CodeConnexion.objects.exists())

    def test_mauvais_code_puis_blocage(self):
        self._demander()
        for i in range(5):
            r = self.client.post(reverse('player:connexion_code'), {'code': '000000' if i % 2 else '999999'})
        bon = CodeConnexion.objects.get().code
        r = self.client.post(reverse('player:connexion_code'), {'code': bon})
        self.assertContains(r, 'Trop de tentatives')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_code_expire(self):
        self._demander()
        CodeConnexion.objects.update(date_creation=timezone.now() - timedelta(minutes=11))
        r = self.client.post(reverse('player:connexion_code'), {'code': CodeConnexion.objects.get().code})
        self.assertContains(r, 'Code expiré')

    def test_limite_de_codes(self):
        for _ in range(3):
            self._demander()
        r = self._demander()
        self.assertContains(r, 'Trop de codes demandés')
        self.assertEqual(CodeConnexion.objects.count(), 3)

    @override_settings(OTP_NUMEROS_TEST={'0700000000': '123456'})
    def test_numero_de_test_sans_sms(self):
        with mock.patch('player.sms.envoyer_code') as sms:
            for _ in range(5):  # jamais limité, jamais de SMS
                self._demander('07 00 00 00 00')
        sms.assert_not_called()
        r = self.client.post(reverse('player:connexion_code'), {'code': '123 456'})
        self.assertRedirects(r, reverse('player:connexion_inscription'), fetch_redirect_response=False)

    @override_settings(OTP_AFFICHER_CODE=True)
    def test_code_affiche_en_mode_test(self):
        self._demander()
        self.assertContains(self.client.get(reverse('player:connexion_code')), CodeConnexion.objects.get().code)

    def test_sms_en_echec(self):
        from player.sms import SmsError
        with mock.patch('player.sms.envoyer_code', side_effect=SmsError('HTTP 500')):
            r = self._demander()
        self.assertContains(r, 'pas pu partir')
        self.assertNotIn('otp_tel', self.client.session)

    def test_compte_existant_connecte_et_next(self):
        u = User.objects.create_user('2250701020304')
        self.client.get(reverse('player:connexion') + '?next=/mes-parties/')
        self._demander()
        r = self.client.post(reverse('player:connexion_code'), {'code': CodeConnexion.objects.get().code})
        self.assertRedirects(r, '/mes-parties/', fetch_redirect_response=False)
        self.assertEqual(int(self.client.session['_auth_user_id']), u.pk)

    def test_next_externe_ignore(self):
        self.client.get(reverse('player:connexion') + '?next=https://pirate.example/')
        self.assertEqual(self.client.session.get('otp_next'), '')

    def test_inscription_sans_verification_refusee(self):
        r = self.client.get(reverse('player:connexion_inscription'))
        self.assertRedirects(r, reverse('player:connexion'), fetch_redirect_response=False)

    def test_envoi_orange(self):
        from player import sms
        reponses = [(200, {'access_token': 'tok', 'expires_in': 3600}),
                    (201, {'outboundSMSMessageRequest': {'resourceURL': 'https://api.orange.com/x/req/abc123'}})]
        sms._token.update(value='', expires=0)
        with override_settings(SMS_PROVIDER='orange', ORANGE_CLIENT_ID='i', ORANGE_CLIENT_SECRET='s',
                               ORANGE_SMS_SENDER_NUMBER='2250000', ORANGE_SMS_SENDER_NAME='BetLudo'), \
                mock.patch('player.sms._http', side_effect=reponses) as http:
            ligne = sms.envoyer_code('2250701020304', '123456')
        self.assertEqual((ligne.status, ligne.resource_id, ligne.operateur, ligne.sender_name),
                         ('sent', 'abc123', 'orange', 'BetLudo'))
        corps = json.loads(http.call_args_list[1].args[3])['outboundSMSMessageRequest']
        self.assertEqual(corps['address'], 'tel:+2250701020304')
        self.assertIn('123456', corps['outboundSMSTextMessage']['message'])


# --- Paiement Jèko ----------------------------------------------------------------------
@override_settings(JEKO_API_KEY='k', JEKO_API_KEY_ID='kid', JEKO_STORE_ID='store', JEKO_WEBHOOK_SECRET='whsec',
                   PUSH_SYNC=True)
class JekoTests(TestCase):
    def setUp(self):
        argent_reel(fournisseur_paiement='jeko', minimum_depot=500)
        self.p = joueur('awa', jetons=0)
        self.client.force_login(self.p.user)

    def _deposer(self, montant=2000):
        with mock.patch('player.jeko._appel', return_value={'id': 'pr_1', 'redirectUrl': 'https://pay.jeko.africa/r/1'}) as appel:
            r = self.client.post(reverse('player:depot'), {'montant': montant, 'operateur': 'WAVE',
                                                            'numero': '0701020304'})
        return r, appel

    def _webhook(self, corps, signature=None, evenement='TRANSACTION_COMPLETED'):
        brut = json.dumps(corps).encode()
        sig = signature if signature is not None else hmac.new(b'whsec', brut, hashlib.sha256).hexdigest()
        return self.client.post(reverse('player:jeko_webhook'), brut, content_type='application/json',
                                HTTP_JEKO_SIGNATURE=sig, HTTP_JEKO_EVENT=evenement)

    def _corps(self, d, centimes=None, statut='success'):
        return {'id': 'txn_9', 'status': statut, 'transactionType': 'payment',
                'amount': {'amount': centimes if centimes is not None else d.montant * 100, 'currency': 'XOF'},
                'transactionDetails': {'reference': d.reference}}

    def test_depot_redirige_vers_jeko(self):
        r, appel = self._deposer()
        self.assertRedirects(r, 'https://pay.jeko.africa/r/1', fetch_redirect_response=False)
        d = DemandePaiement.objects.get()
        corps = appel.call_args.args[2]
        self.assertEqual((corps['amountCents'], corps['currency'], corps['reference']), (200000, 'XOF', d.reference))
        self.assertEqual(corps['paymentDetails']['data']['paymentMethod'], 'wave')
        self.assertEqual((d.fournisseur, d.reference_externe, d.statut), ('jeko', 'pr_1', StatutDemande.EN_ATTENTE))

    def test_webhook_credite_une_seule_fois_et_notifie(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self._webhook(self._corps(d)).status_code, 200)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self._webhook(self._corps(d)).status_code, 200)  # rejoué : rien de plus
        d.refresh_from_db()
        self.assertEqual(d.statut, StatutDemande.VALIDEE)
        self.assertEqual(solde(self.p, Devise.REEL), 2000)
        self.assertEqual(Notification.objects.filter(user=self.p.user, kind='depot_ok').count(), 1)

    def test_webhook_signature_fausse(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        self.assertEqual(self._webhook(self._corps(d), signature='abc').status_code, 400)
        self.assertEqual(solde(self.p, Devise.REEL), 0)

    def test_webhook_montant_different_reste_en_attente(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        self._webhook(self._corps(d, centimes=100000))
        d.refresh_from_db()
        self.assertEqual(d.statut, StatutDemande.EN_ATTENTE)
        self.assertIn('à vérifier', d.commentaire)
        self.assertEqual(solde(self.p, Devise.REEL), 0)

    def test_webhook_echec(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        self._webhook(self._corps(d, statut='error'))
        d.refresh_from_db()
        self.assertEqual(d.statut, StatutDemande.ECHOUEE)

    def test_retour_interroge_jeko(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        statut = {'status': 'success', 'transaction': {'id': 't1', 'amount': {'amount': 200000}}}
        with mock.patch('player.jeko._appel', return_value=statut):
            r = self.client.get(reverse('player:jeko_retour') + f'?ref={d.reference}')
        self.assertRedirects(r, '/portefeuille/?onglet=depot', fetch_redirect_response=False)
        self.assertEqual(solde(self.p, Devise.REEL), 2000)

    def test_retour_echec(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        with mock.patch('player.jeko._appel', return_value={'status': 'pending'}):
            self.client.get(reverse('player:jeko_retour') + f'?ref={d.reference}&echec=1')
        d.refresh_from_db()
        self.assertEqual(d.statut, StatutDemande.ECHOUEE)

    def test_retour_d_un_autre_joueur_ignore(self):
        self._deposer()
        d = DemandePaiement.objects.get()
        self.client.force_login(joueur('koffi').user)
        with mock.patch('player.jeko._appel') as appel:
            self.client.get(reverse('player:jeko_retour') + f'?ref={d.reference}')
        appel.assert_not_called()

    def test_jeko_injoignable(self):
        with mock.patch('player.jeko._appel', side_effect=jeko.JekoError('HTTP 503')):
            r = self.client.post(reverse('player:depot'), {'montant': 2000, 'operateur': 'MTN', 'numero': '0501020304'})
        self.assertRedirects(r, '/portefeuille/?onglet=depot', fetch_redirect_response=False)
        self.assertEqual(DemandePaiement.objects.get().statut, StatutDemande.ECHOUEE)

    def test_commande_verifier(self):
        from io import StringIO

        from django.core.management import call_command
        d = creer_depot(self.p, 1000, '0701020304', 'ORANGE')
        DemandePaiement.objects.filter(pk=d.pk).update(reference_externe='pr_2',
                                                        date_creation=timezone.now() - timedelta(minutes=5))
        out = StringIO()
        with mock.patch('player.jeko._appel', return_value={'status': 'expired'}):
            call_command('jeko_verifier', stdout=out)
        self.assertIn('échoués : 1', out.getvalue())


# --- Notifications push ------------------------------------------------------------------
@override_settings(PUSH_SYNC=True, GAME_SHARED_SECRET='test-secret')
class PushTests(TestCase):
    def setUp(self):
        sans_fidelite()
        self.a, self.b = joueur('awa'), joueur('koffi')

    def test_vecteur_rfc8291(self):
        as_priv = _ec.derive_private_key(int.from_bytes(push.b64u_dec('yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw'),
                                                        'big'), _ec.SECP256R1())
        corps = push.encrypt_payload(b'When I grow up, I want to be a watermelon',
                                     'BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4',
                                     'BTBZMqHH6r4Tts7J_aSIgg', salt=push.b64u_dec('DGv6ra1nlYgDCS1FRnbzlw'),
                                     server_key=as_priv)
        self.assertEqual(push.b64u(corps),
                         'DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzA'
                         'C8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN')

    @override_settings(VAPID_PRIVATE_KEY=VAPID_PRIV, VAPID_PUBLIC_KEY=VAPID_PUB)
    def test_signature_vapid(self):
        entete = push.vapid_header('https://fcm.googleapis.com/fcm/send/abc')
        jeton = entete.split('t=')[1].split(',')[0]
        tete, corps, sig = jeton.split('.')
        brut = push.b64u_dec(sig)
        der = encode_dss_signature(int.from_bytes(brut[:32], 'big'), int.from_bytes(brut[32:], 'big'))
        pub = _ec.EllipticCurvePublicKey.from_encoded_point(_ec.SECP256R1(), push.b64u_dec(VAPID_PUB))
        pub.verify(der, f'{tete}.{corps}'.encode(), _ec.ECDSA(_h.SHA256()))
        self.assertEqual(json.loads(push.b64u_dec(corps))['aud'], 'https://fcm.googleapis.com')

    def _abonner(self, user, endpoint='https://push.example/abc'):
        self.client.force_login(user)
        ua = _ec.generate_private_key(_ec.SECP256R1())
        p256dh = push.b64u(ua.public_key().public_bytes(_s.Encoding.X962, _s.PublicFormat.UncompressedPoint))
        return self.client.post('/api/push/abonner/', json.dumps(
            {'endpoint': endpoint, 'keys': {'p256dh': p256dh, 'auth': push.b64u(b'0123456789abcdef')}}),
            content_type='application/json')

    @override_settings(VAPID_PRIVATE_KEY=VAPID_PRIV, VAPID_PUBLIC_KEY=VAPID_PUB)
    def test_abonnement_envoi_et_appareil_expire(self):
        self.assertEqual(self._abonner(self.a.user).status_code, 200)
        self.assertEqual(PushDevice.objects.get().user, self.a.user)
        with mock.patch('alertes.push._post', return_value=(201, b'')) as post:
            push.notify([self.a], 'Salut', 'Test', url='/')
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[2]['Content-Encoding'], 'aes128gcm')
        self.assertEqual(Notification.objects.get().pushed, 1)
        with mock.patch('alertes.push._post', return_value=(410, b'')):
            push.notify([self.a], 'Encore', '')
        self.assertFalse(PushDevice.objects.get().active)

    def test_abonnement_refuse_sans_connexion(self):
        r = self.client.post('/api/push/abonner/', json.dumps({'endpoint': 'https://x/y', 'keys': {}}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 401)

    def test_notifications_de_partie(self):
        p = services.creer_partie(self.a, TypePartie.PRIVEE, 1000, 2)
        with self.captureOnCommitCallbacks(execute=True):
            services.rejoindre_partie(self.b, p.code)
        self.assertEqual(Notification.objects.filter(kind='partie_debut').count(), 2)
        with self.captureOnCommitCallbacks(execute=True):
            services.terminer_partie(p, 1, {'coups': 30})
        self.assertTrue(Notification.objects.filter(user=self.b.user, kind='partie_gagnee').exists())
        self.assertTrue(Notification.objects.filter(user=self.a.user, kind='partie_perdue').exists())

    def test_partie_a_trois_et_annulation(self):
        c = joueur('chloe')
        p = services.creer_partie(self.a, TypePartie.PRIVEE, 1000, 3)
        with self.captureOnCommitCallbacks(execute=True):
            services.rejoindre_partie(self.b, p.code)
        n = Notification.objects.get(user=self.a.user)
        self.assertIn('koffi', n.title)
        self.assertIn('1 place', n.body)
        with self.captureOnCommitCallbacks(execute=True):
            services.annuler_partie(p, "Délai d'attente dépassé")
        self.assertEqual(Notification.objects.filter(kind='partie_annulee').count(), 2)
        self.assertFalse(Notification.objects.filter(user=c.user).exists())

    def test_pas_de_notification_si_operation_annulee(self):
        from django.db import transaction
        try:
            with self.captureOnCommitCallbacks(execute=True), transaction.atomic():
                push_avant = Notification.objects.count()
                from alertes import evenements
                p = services.creer_partie(self.a, TypePartie.PRIVEE, 1000, 2)
                evenements.partie_annulee(p)
                raise RuntimeError
        except RuntimeError:
            pass
        self.assertEqual(Notification.objects.count(), push_avant)

    def test_centre_et_pastille(self):
        push.notify([self.a], 'Bienvenue', 'Premier message', url='/mes-parties/', kind='annonce')
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get('/api/notifications/').json()['nombre'], 1)
        r = self.client.get(reverse('jeu:accueil'))
        self.assertContains(r, 'data-pastille')
        r = self.client.get(reverse('alertes:centre'))
        self.assertContains(r, 'Premier message')
        self.assertEqual(self.client.get('/api/notifications/').json()['nombre'], 0)
        n = Notification.objects.get()
        self.assertRedirects(self.client.get(reverse('alertes:ouvrir', args=[n.pk])), '/mes-parties/',
                             fetch_redirect_response=False)
        self.client.force_login(self.b.user)  # on n'ouvre pas la notification d'un autre
        self.assertRedirects(self.client.get(reverse('alertes:ouvrir', args=[n.pk])), reverse('alertes:centre'),
                             fetch_redirect_response=False)

    def test_manifest_et_service_worker(self):
        m = self.client.get('/manifest.webmanifest').json()
        self.assertEqual(m['display'], 'standalone')
        self.assertTrue(any(i['purpose'] == 'maskable' for i in m['icons']))
        r = self.client.get('/sw.js')
        self.assertEqual(r['Service-Worker-Allowed'], '/')
        self.assertContains(r, "addEventListener('push'")

    def test_depot_manuel_et_retrait_notifies(self):
        from player import services as wallet
        argent_reel(fournisseur_paiement='manuel', minimum_retrait=500)
        with self.captureOnCommitCallbacks(execute=True):
            d = wallet.creer_depot(self.a, 1000, '0701020304', 'ORANGE')
            wallet.valider_depot(d)
            r = wallet.creer_retrait(self.a, 500, '0701020304', 'ORANGE')
            wallet.rejeter_demande(r, commentaire='numéro erroné')
        kinds = list(Notification.objects.filter(user=self.a.user).values_list('kind', flat=True))
        self.assertIn('depot_ok', kinds)
        self.assertIn('paiement_refuse', kinds)
        self.assertIn('numéro erroné', Notification.objects.get(kind='paiement_refuse').body)


# --- Rappels -----------------------------------------------------------------------------
@override_settings(PUSH_SYNC=True)
class RappelsTests(TestCase):
    def setUp(self):
        sans_fidelite()
        self.a = joueur('awa')
        self.a.user.last_login = timezone.now() - timedelta(days=1)
        self.a.user.save()
        self.midi = timezone.localtime().replace(hour=12, minute=0)

    def test_bonus_du_jour_une_fois_par_jour(self):
        self.assertEqual(envoyer_rappels(self.midi)['bonus_du_jour'], 1)
        self.assertEqual(envoyer_rappels(self.midi)['bonus_du_jour'], 0)

    def test_hors_horaires(self):
        self.assertTrue(envoyer_rappels(self.midi.replace(hour=23)).get('hors_horaires'))

    def test_pas_de_relance_en_argent_reel_ni_en_pause(self):
        argent_reel()
        self.assertEqual(envoyer_rappels(self.midi)['bonus_du_jour'], 0)
        Config.objects.update(mode_argent_reel=False)
        self.a.auto_exclu_jusqua = timezone.now() + timedelta(days=7)
        self.a.save()
        self.assertEqual(envoyer_rappels(self.midi)['bonus_du_jour'], 0)

    def test_arret_apres_trois_rappels_ignores(self):
        Rappel.objects.create(user=self.a.user, ignores_de_suite=3,
                              dernier_envoi=timezone.localdate() - timedelta(days=1))
        self.a.user.last_login = timezone.now() - timedelta(days=3)
        self.a.user.save()
        self.assertEqual(envoyer_rappels(self.midi)['bonus_du_jour'], 0)

    def test_rappels_coupes_par_le_joueur(self):
        self.client.force_login(self.a.user)
        self.client.post(reverse('alertes:rappels'), {'actif': '0'})
        self.assertEqual(envoyer_rappels(self.midi)['bonus_du_jour'], 0)

    def test_partie_en_attente_qui_expire(self):
        p = services.creer_partie(self.a, TypePartie.PRIVEE, 1000, 2)
        p.expire_le = self.midi + timedelta(minutes=5)
        p.save()
        bilan = envoyer_rappels(self.midi)
        self.assertEqual(bilan['partie_en_attente'], 1)
        self.assertEqual(bilan['bonus_du_jour'], 0)  # un seul rappel par jour


@override_settings(PUSH_SYNC=True)
class DiffusionTests(TestCase):
    def test_diffusion_par_l_equipe(self):
        a, b = joueur('awa'), joueur('koffi')
        b.auto_exclu_jusqua = timezone.now() + timedelta(days=1)
        b.save()
        admin = User.objects.create_user('admin', password='x', is_staff=True)
        self.client.force_login(admin)
        r = self.client.post(reverse('gestion:notifications'), {'cible': 'tous', 'titre': 'Tournoi samedi',
                                                                'message': 'Inscris-toi !', 'lien': '/jouer/creer/'})
        self.assertRedirects(r, reverse('gestion:notifications'), fetch_redirect_response=False)
        self.assertEqual(list(Notification.objects.values_list('user__username', flat=True)), ['awa'])
        r = self.client.post(reverse('gestion:notifications'), {'cible': 'tous', 'titre': 'x', 'message': 'y',
                                                                'lien': 'https://pirate.example'})
        self.assertContains(r, 'commence par /')


# --- Connexion par WhatsApp ---------------------------------------------------------------
WA = dict(WHATSAPP_NUMERO='2250700000000', WHATSAPP_APP_SECRET='appsecret', WHATSAPP_VERIFY_TOKEN='verif',
          WHATSAPP_TOKEN='', WHATSAPP_PHONE_NUMBER_ID='', DEBUG=False, OTP_AFFICHER_CODE=False, OTP_NUMEROS_TEST={})


def message_wa(expediteur, texte):
    return {'object': 'whatsapp_business_account', 'entry': [{'id': '1', 'changes': [{'field': 'messages', 'value': {
        'messaging_product': 'whatsapp', 'contacts': [{'wa_id': expediteur}],
        'messages': [{'from': expediteur, 'id': 'wamid.1', 'type': 'text', 'text': {'body': texte}}]}}]}]}


@override_settings(**WA)
class ConnexionWhatsAppTests(TestCase):
    def _webhook(self, corps, secret=b'appsecret'):
        brut = json.dumps(corps).encode()
        sig = 'sha256=' + hmac.new(secret, brut, hashlib.sha256).hexdigest()
        return self.client.post('/whatsapp/webhook/', brut, content_type='application/json', HTTP_X_HUB_SIGNATURE_256=sig)

    def _demarrer(self):
        from player.models import DemandeWhatsApp
        self.client.post(reverse('player:connexion_whatsapp'))
        r = self.client.get(reverse('player:connexion_whatsapp'))
        d = DemandeWhatsApp.objects.get()
        self.assertContains(r, 'https://wa.me/2250700000000?text=')
        self.assertContains(r, d.code)
        return d

    def test_bouton_affiche_seulement_si_configure(self):
        self.assertContains(self.client.get(reverse('player:connexion')), 'Continuer avec WhatsApp')
        with override_settings(WHATSAPP_NUMERO=''):
            self.assertNotContains(self.client.get(reverse('player:connexion')), 'Continuer avec WhatsApp')
            self.assertEqual(self.client.post(reverse('player:connexion_whatsapp')).status_code, 404)

    def test_verification_du_webhook(self):
        r = self.client.get('/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=verif&hub.challenge=42')
        self.assertEqual(r.content, b'42')
        r = self.client.get('/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=faux&hub.challenge=42')
        self.assertEqual(r.status_code, 403)

    def test_nouveau_joueur(self):
        d = self._demarrer()
        etat = reverse('player:connexion_whatsapp_etat')
        self.assertEqual(self.client.get(etat).json(), {'attente': True})
        self.assertEqual(self._webhook(message_wa('2250701020304', f'Code de connexion BetLudo : {d.code}')).status_code, 200)
        self.assertEqual(self.client.get(etat).json()['url'], reverse('player:connexion_inscription'))
        r = self.client.post(reverse('player:connexion_inscription'), {'pseudo': 'Awa', 'pays_residence': 'CI', 'majeur': 'on'})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.get(username='2250701020304').profil.pseudo, 'Awa')
        self.assertEqual(self.client.get(etat).json(), {'expire': True})  # usage unique

    def test_joueur_existant_et_code_en_minuscules(self):
        u = User.objects.create_user('2250701020304')
        d = self._demarrer()
        self._webhook(message_wa('2250701020304', d.code.lower()))
        self.assertEqual(self.client.get(reverse('player:connexion_whatsapp_etat')).json()['url'], reverse('jeu:accueil'))
        self.assertEqual(int(self.client.session['_auth_user_id']), u.pk)

    def test_signature_fausse_refusee(self):
        d = self._demarrer()
        self.assertEqual(self._webhook(message_wa('2250701020304', d.code), secret=b'autre').status_code, 403)
        self.assertEqual(self.client.get(reverse('player:connexion_whatsapp_etat')).json(), {'attente': True})

    def test_code_expire(self):
        from player.models import DemandeWhatsApp
        d = self._demarrer()
        DemandeWhatsApp.objects.update(date_creation=timezone.now() - timedelta(minutes=11))
        self._webhook(message_wa('2250701020304', d.code))
        self.assertFalse(DemandeWhatsApp.objects.get().telephone)
        self.assertEqual(self.client.get(reverse('player:connexion_whatsapp_etat')).json(), {'expire': True})

    def test_un_code_ne_sert_qu_une_fois(self):
        from player.models import DemandeWhatsApp
        d = self._demarrer()
        self._webhook(message_wa('2250701020304', d.code))
        self._webhook(message_wa('2250509080706', d.code))  # un autre numéro renvoie le même code
        self.assertEqual(DemandeWhatsApp.objects.get().telephone, '2250701020304')

    @override_settings(WHATSAPP_TOKEN='tok', WHATSAPP_PHONE_NUMBER_ID='123', WHATSAPP_REPONSE=True)
    def test_reponse_de_confirmation(self):
        d = self._demarrer()
        with mock.patch('player.whatsapp._envoyer', return_value={}) as envoi:
            self._webhook(message_wa('2250701020304', d.code))
        self.assertEqual(envoi.call_args.args[0]['to'], '2250701020304')
        self.assertEqual(envoi.call_args.args[0]['type'], 'text')

    @override_settings(WHATSAPP_TOKEN='tok', WHATSAPP_PHONE_NUMBER_ID='123', WHATSAPP_MODELE_CODE='code_connexion',
                       CONNEXION_CODE_PAR='whatsapp', SMS_PROVIDER='console')
    def test_code_par_whatsapp_puis_sms_en_secours(self):
        from player.whatsapp import WhatsAppError
        with mock.patch('player.whatsapp._envoyer', return_value={}) as envoi:
            self.client.post(reverse('player:connexion'), {'telephone': '0701020304'})
        corps = envoi.call_args.args[0]
        self.assertEqual((corps['type'], corps['template']['name']), ('template', 'code_connexion'))
        self.assertEqual(corps['template']['components'][0]['parameters'][0]['text'],
                         CodeConnexion.objects.get().code)
        self.assertContains(self.client.get(reverse('player:connexion_code')), 'sur WhatsApp')
        with mock.patch('player.whatsapp._envoyer', side_effect=WhatsAppError('HTTP 500')), \
                mock.patch('player.sms.envoyer_code') as sms:
            self.client.post(reverse('player:connexion_code'), {'renvoyer': '1'})
        sms.assert_called_once()
        self.assertContains(self.client.get(reverse('player:connexion_code')), 'par SMS')

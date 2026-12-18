"""Fournisseurs de paiement Mobile Money.

- « manuel » : le joueur envoie l'argent au numéro de réception affiché ; un administrateur
  valide le dépôt dans l'espace de gestion après l'avoir vu arriver.
- « jeko » : paiement en ligne Jèko (Wave, Orange Money, MTN, Moov), voir player/jeko.py.
- « cinetpay » : paiement en ligne CinetPay (API v2 checkout). Le webhook de notification
  est vérifié en rappelant l'API /payment/check : on ne fait jamais confiance au contenu
  du webhook lui-même.

Les retraits sont toujours payés par un administrateur (puis marqués « validés »).
"""
import logging

import requests
from django.conf import settings

from django.urls import reverse

from core.models import Config
from core.pays import en_unites, monnaie, vers_minimes

from .models import DemandePaiement, StatutDemande
from .services import rejeter_demande, valider_depot

log = logging.getLogger('betludo')


class ErreurPaiement(Exception):
    pass


def initier_depot(demande: DemandePaiement, request=None):
    """Renvoie l'URL vers laquelle rediriger le joueur, ou None en mode manuel."""
    config = Config.get()
    if demande.fournisseur == 'jeko':
        from . import jeko
        try:
            return jeko.demarrer(demande, request)
        except jeko.JekoError as exc:
            raise ErreurPaiement(str(exc)) from exc
    if demande.fournisseur != 'cinetpay':
        return None
    base = (config.transaction_api_url or 'https://api-checkout.cinetpay.com/v2').rstrip('/')
    site = settings.SITE_PUBLIC_URL.rstrip('/')
    corps = {
        'apikey': config.transaction_api_key,
        'site_id': config.transaction_api_id,
        'transaction_id': demande.reference,
        'amount': int(demande.montant) if not monnaie().decimales else en_unites(demande.montant),
        'currency': monnaie().code,
        'description': f'Depot {config.app_name} {demande.reference}',
        'notify_url': site + reverse('player:cinetpay_notification'),
        'return_url': site + reverse('player:portefeuille'),
        'channels': 'MOBILE_MONEY',
        'customer_phone_number': str(demande.numero),
    }
    try:
        rep = requests.post(f'{base}/payment', json=corps, timeout=20)
        data = rep.json()
    except (requests.RequestException, ValueError) as exc:
        raise ErreurPaiement(f'Fournisseur injoignable : {exc}') from exc
    url = (data.get('data') or {}).get('payment_url')
    if data.get('code') != '201' or not url:
        raise ErreurPaiement(data.get('message') or 'Paiement refusé par le fournisseur.')
    demande.url_paiement = url[:500]
    demande.save(update_fields=['url_paiement'])
    return url


def verifier_depot_cinetpay(reference):
    """Interroge CinetPay et valide / rejette la demande. Renvoie la demande."""
    config = Config.get()
    demande = DemandePaiement.objects.filter(reference=reference, type=DemandePaiement.DEPOT).first()
    if demande is None or demande.statut != StatutDemande.EN_ATTENTE:
        return demande
    base = (config.transaction_api_url or 'https://api-checkout.cinetpay.com/v2').rstrip('/')
    try:
        rep = requests.post(f'{base}/payment/check', json={
            'apikey': config.transaction_api_key, 'site_id': config.transaction_api_id,
            'transaction_id': reference}, timeout=20)
        data = rep.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning('Vérification CinetPay impossible pour %s : %s', reference, exc)
        return demande
    infos = data.get('data') or {}
    statut = infos.get('status')
    montant = vers_minimes(infos.get('amount') or 0)
    if statut == 'ACCEPTED' and montant >= demande.montant:
        return valider_depot(demande, reference_externe=infos.get('operator_id') or '')
    if statut in ('REFUSED', 'CANCELED'):
        return rejeter_demande(demande, commentaire=f'CinetPay : {statut}', statut=StatutDemande.ECHOUEE)
    return demande

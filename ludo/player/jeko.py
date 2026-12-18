"""Dépôts en ligne avec Jèko (Wave, Orange Money, MTN MoMo, Moov Money). Repris de MaxQuiz.
Documentation : https://developer.jeko.africa

Parcours :
1. le joueur choisit montant et opérateur ; on crée la DemandePaiement (montant fixé par le
   serveur) puis une demande de paiement Jèko, et on le redirige vers Jèko ;
2. il paie dans son application Mobile Money puis revient sur /paiement/jeko/retour/ ;
3. Jèko confirme par webhook TRANSACTION_COMPLETED signé HMAC-SHA256 : c'est la source de
   vérité. Le retour du navigateur et la commande `jeko_verifier` interrogent aussi le statut,
   car un paiement échoué n'envoie pas de webhook.
Le solde n'est crédité qu'une fois (valider_depot est idempotent) et seulement si le montant
reçu correspond exactement ; sinon la demande reste en attente pour un administrateur.

Les clés restent dans le fichier d'environnement (JEKO_API_KEY, JEKO_API_KEY_ID,
JEKO_STORE_ID, JEKO_WEBHOOK_SECRET), jamais dans la base.
"""
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

from core.pays import monnaie
from django.urls import reverse

from .models import DemandePaiement, StatutDemande
from .services import rejeter_demande, valider_depot

log = logging.getLogger('betludo')

# Opérateur BetLudo -> moyen de paiement Jèko
METHODES = {'WAVE': 'wave', 'ORANGE': 'orange', 'MTN': 'mtn', 'MOOV': 'moov'}
STATUTS_ECHEC = ('error', 'failed', 'expired', 'cancelled', 'canceled')


class JekoError(Exception):
    pass


def actif():
    return all(getattr(settings, k, '') for k in ('JEKO_API_KEY', 'JEKO_API_KEY_ID', 'JEKO_STORE_ID'))


def _appel(methode, chemin, corps=None):
    url = settings.JEKO_API_URL.rstrip('/') + chemin
    data = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=data, method=methode, headers={
        'X-API-KEY': settings.JEKO_API_KEY, 'X-API-KEY-ID': settings.JEKO_API_KEY_ID,
        'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as exc:
        log.warning('Jèko %s %s : HTTP %s %s', methode, chemin, exc.code, exc.read()[:300].decode(errors='replace'))
        raise JekoError(f'HTTP {exc.code}') from exc
    except Exception as exc:  # réseau, délai, réponse illisible
        log.warning('Jèko %s %s : %s', methode, chemin, exc)
        raise JekoError(str(exc)) from exc


def demarrer(demande: DemandePaiement, request=None):
    """Crée la demande de paiement chez Jèko et renvoie l'URL où envoyer le joueur."""
    if not actif():
        raise JekoError("Jèko n'est pas configuré.")
    methode = METHODES.get(demande.operateur)
    if not methode:
        raise JekoError('Opérateur non pris en charge par Jèko.')
    base = settings.SITE_PUBLIC_URL.rstrip('/') or (request.build_absolute_uri('/').rstrip('/') if request else '')
    retour = base + reverse('player:jeko_retour')
    res = _appel('POST', '/partner_api/payment_requests', {
        'storeId': settings.JEKO_STORE_ID,
        'amountCents': centimes(demande.montant),
        'currency': monnaie().code,
        'reference': demande.reference,
        'paymentDetails': {'type': 'redirect', 'data': {
            'paymentMethod': methode,
            'successUrl': f'{retour}?ref={demande.reference}',
            'errorUrl': f'{retour}?ref={demande.reference}&echec=1'}},
    })
    demande.reference_externe = str(res.get('id', ''))[:100]
    url = res.get('redirectUrl') or ''
    demande.url_paiement = url[:200]
    demande.save(update_fields=['reference_externe', 'url_paiement'])
    if not url:
        raise JekoError(f"Pas de lien de paiement ({res.get('errorReason') or 'inconnu'})")
    return url


def centimes(minimes):
    """Unités minimales de la monnaie du pays -> centimes Jèko (2 000 F = 200000)."""
    return int(minimes) * 100 // monnaie().facteur


def montant_ok(demande, montant):
    """Jèko donne les montants en centimes : 2 000 F = 200000."""
    try:
        return int(montant) == centimes(demande.montant)
    except (TypeError, ValueError):
        return False


def _confirmer(demande, id_transaction=''):
    """Crédite une seule fois ; valider_depot prévient le joueur (notification)."""
    return valider_depot(demande, reference_externe=id_transaction or demande.reference_externe)


def _a_verifier(demande, montant, source):
    log.warning('Jèko (%s) : montant inattendu pour %s (%s au lieu de %s centimes)',
                source, demande.reference, montant, centimes(demande.montant))
    DemandePaiement.objects.filter(pk=demande.pk, statut=StatutDemande.EN_ATTENTE).update(
        commentaire=f'Jèko : reçu {montant} centimes au lieu de {centimes(demande.montant)}, à vérifier'[:255])


def echec(demande, motif='Paiement non abouti'):
    if demande.statut == StatutDemande.EN_ATTENTE:
        rejeter_demande(demande, commentaire=f'Jèko : {motif}', statut=StatutDemande.ECHOUEE)


def rafraichir(demande):
    """Interroge Jèko sur une demande en cours et la met à jour. Renvoie le statut Jèko."""
    if demande.fournisseur != 'jeko' or not demande.reference_externe or demande.statut != StatutDemande.EN_ATTENTE:
        return None
    res = _appel('GET', f'/partner_api/payment_requests/{demande.reference_externe}')
    statut = str(res.get('status', '')).lower()
    if statut == 'success':
        txn = res.get('transaction') or {}
        montant = (txn.get('amount') or {}).get('amount')
        if montant_ok(demande, montant):
            _confirmer(demande, txn.get('id', ''))
        else:
            _a_verifier(demande, montant, 'statut')
    elif statut in STATUTS_ECHEC:
        echec(demande, res.get('errorReason') or 'paiement non abouti')
    return statut


def signature_valide(corps_brut, signature):
    secret = getattr(settings, 'JEKO_WEBHOOK_SECRET', '')
    if not (secret and signature):
        return False
    attendu = hmac.new(secret.encode(), corps_brut, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu, signature.strip().lower())


def traiter_webhook(evenement, corps):
    """TRANSACTION_COMPLETED : on retrouve la demande par notre référence et on vérifie le
    montant avant de créditer. Renvoie un court compte rendu pour les journaux."""
    if evenement != 'TRANSACTION_COMPLETED':
        return f'ignoré : {evenement}'
    ref = (corps.get('transactionDetails') or {}).get('reference') or ''
    if corps.get('transactionType', 'payment') != 'payment' or not ref:
        return 'ignoré : pas un dépôt BetLudo'
    demande = DemandePaiement.objects.filter(fournisseur='jeko', reference=ref,
                                             type=DemandePaiement.DEPOT).first()
    if not demande:
        return f'référence inconnue : {ref}'
    statut = str(corps.get('status', '')).lower()
    if statut != 'success':
        if statut == 'error':
            echec(demande, 'paiement refusé')
        return f'{ref} : {statut}'
    montant = (corps.get('amount') or {}).get('amount')
    if not montant_ok(demande, montant):
        _a_verifier(demande, montant, 'webhook')
        return f'{ref} : montant à vérifier'
    _confirmer(demande, corps.get('id', ''))
    return f'{ref} : crédité'

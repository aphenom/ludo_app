"""Connexion par WhatsApp avec l'API WhatsApp Cloud de Meta.

Deux façons de faire, réglées dans le fichier d'environnement :

1. Lien WhatsApp (recommandé, gratuit). Le joueur touche « Continuer avec WhatsApp » ; son
   téléphone ouvre WhatsApp avec un message pré-rempli (« Code de connexion BetLudo : BL-7K3Q9P »)
   adressé au numéro de BetLudo. Il appuie sur Envoyer. Meta transmet le message au webhook
   /whatsapp/webhook/ avec le numéro de l'expéditeur : c'est WhatsApp qui garantit ce numéro,
   on connecte donc le navigateur qui attendait ce code. Les messages reçus ne sont pas
   facturés par Meta ; seule la réponse de confirmation (facultative) compte comme un
   message de service.

2. Code par WhatsApp. Le code à 6 chiffres part dans un modèle « authentification » approuvé
   par Meta (facturé par message), à la place du SMS. En cas d'échec, le SMS prend le relais.
"""
import hashlib
import hmac
import json
import logging
import re
import secrets
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

log = logging.getLogger('betludo')
ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'  # sans 0/O ni 1/I/L : pas de confusion à la lecture
MOTIF = re.compile(r'\bBL-([A-Z0-9]{6})\b')
VALIDITE_MIN = 10


class WhatsAppError(Exception):
    pass


def lien_actif():
    return bool(settings.WHATSAPP_NUMERO and settings.WHATSAPP_APP_SECRET)


def envoi_actif():
    return bool(settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_NUMBER_ID)


def code_par_whatsapp():
    return settings.CONNEXION_CODE_PAR == 'whatsapp' and envoi_actif() and bool(settings.WHATSAPP_MODELE_CODE)


def nouveau_code():
    return 'BL-' + ''.join(secrets.choice(ALPHABET) for _ in range(6))


def texte_message(code):
    from core.models import Config
    return f'Code de connexion {Config.get().app_name} : {code}'


def lien_wa_me(code):
    from urllib.parse import quote
    return f'https://wa.me/{settings.WHATSAPP_NUMERO}?text={quote(texte_message(code))}'


# --- Webhook ---------------------------------------------------------------------------
def signature_valide(corps_brut, entete):
    """En-tête X-Hub-Signature-256 : « sha256=<hmac hex du corps avec le secret de l'app> »."""
    secret = settings.WHATSAPP_APP_SECRET
    if not (secret and entete and entete.startswith('sha256=')):
        return False
    attendu = hmac.new(secret.encode(), corps_brut, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attendu, entete[7:].strip().lower())


def messages_recus(corps):
    """[(numéro de l'expéditeur, texte)] depuis la notification Meta."""
    sortie = []
    for entree in corps.get('entry') or []:
        for changement in entree.get('changes') or []:
            valeur = changement.get('value') or {}
            for m in valeur.get('messages') or []:
                texte = ''
                if m.get('type') == 'text':
                    texte = (m.get('text') or {}).get('body', '')
                elif m.get('type') == 'button':
                    texte = (m.get('button') or {}).get('text', '')
                if m.get('from') and texte:
                    sortie.append((m['from'], texte))
    return sortie


def traiter_webhook(corps):
    """Valide les demandes de connexion dont le code arrive par WhatsApp. Renvoie un compte rendu."""
    from .forms import normaliser_telephone
    from .models import DemandeWhatsApp
    bilan = []
    for expediteur, texte in messages_recus(corps):
        trouve = MOTIF.search(texte.upper())
        if not trouve:
            bilan.append('message sans code')
            continue
        tel = normaliser_telephone('+' + ''.join(c for c in expediteur if c.isdigit()))
        n = DemandeWhatsApp.objects.filter(
            code='BL-' + trouve.group(1), telephone='', date_creation__gte=timezone.now() - timedelta(minutes=VALIDITE_MIN)
        ).update(telephone=tel or '', date_validation=timezone.now())
        if n and tel:
            bilan.append('connexion validée')
            if settings.WHATSAPP_REPONSE and envoi_actif():
                try:
                    from core.models import Config
                    envoyer_texte(tel, f'✅ C\'est bon ! Retourne sur {Config.get().app_name} : tu es connecté.')
                except WhatsAppError:
                    pass
        else:
            bilan.append('code inconnu ou expiré')
    return ', '.join(bilan) or 'rien à traiter'


# --- Envoi -----------------------------------------------------------------------------
def _envoyer(corps):
    url = f'https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/{settings.WHATSAPP_PHONE_NUMBER_ID}/messages'
    req = urllib.request.Request(url, data=json.dumps(corps).encode(), method='POST', headers={
        'Authorization': f'Bearer {settings.WHATSAPP_TOKEN}', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read() or b'{}')
    except urllib.error.HTTPError as exc:
        log.warning('WhatsApp : HTTP %s %s', exc.code, exc.read()[:300].decode(errors='replace'))
        raise WhatsAppError(f'HTTP {exc.code}') from exc
    except Exception as exc:
        log.warning('WhatsApp : %s', exc)
        raise WhatsAppError(str(exc)) from exc


def envoyer_texte(tel, texte):
    """Message libre : possible seulement dans les 24 h qui suivent un message du joueur."""
    return _envoyer({'messaging_product': 'whatsapp', 'to': tel, 'type': 'text', 'text': {'body': texte}})


def envoyer_code(tel, code):
    """Code à 6 chiffres dans le modèle d'authentification (corps + bouton « Copier le code »)."""
    return _envoyer({
        'messaging_product': 'whatsapp', 'to': tel, 'type': 'template',
        'template': {'name': settings.WHATSAPP_MODELE_CODE, 'language': {'code': settings.WHATSAPP_MODELE_LANGUE},
                     'components': [
                         {'type': 'body', 'parameters': [{'type': 'text', 'text': code}]},
                         {'type': 'button', 'sub_type': 'url', 'index': '0',
                          'parameters': [{'type': 'text', 'text': code}]}]}})

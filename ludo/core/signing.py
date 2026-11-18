"""Signature HMAC partagée avec le serveur de jeu.

Format du jeton : base64url(payload JSON) + '.' + base64url(HMAC-SHA256(payload)).
Le serveur de jeu Node implémente exactement le même format (backend/auth.js).
"""
import base64
import hashlib
import hmac
import json
import time

from django.conf import settings


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def signer(data: bytes) -> str:
    return hmac.new(settings.GAME_SHARED_SECRET.encode(), data, hashlib.sha256).hexdigest()


def verifier(data: bytes, signature: str) -> bool:
    return bool(signature) and hmac.compare_digest(signer(data), signature)


def creer_jeton(payload: dict, ttl: int | None = None) -> str:
    payload = dict(payload)
    payload['exp'] = int(time.time()) + (ttl or settings.GAME_TOKEN_TTL)
    corps = _b64(json.dumps(payload, separators=(',', ':')).encode())
    sig = hmac.new(settings.GAME_SHARED_SECRET.encode(), corps.encode(), hashlib.sha256).digest()
    return f'{corps}.{_b64(sig)}'


def lire_jeton(jeton: str) -> dict | None:
    try:
        corps, sig = jeton.split('.')
        attendu = hmac.new(settings.GAME_SHARED_SECRET.encode(), corps.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(attendu, _unb64(sig)):
            return None
        payload = json.loads(_unb64(corps))
        if payload.get('exp', 0) < time.time():
            return None
        return payload
    except (ValueError, json.JSONDecodeError):
        return None

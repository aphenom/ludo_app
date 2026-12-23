"""
Paramètres Django de la plateforme BetLudo.

Toutes les valeurs sensibles ou dépendantes de l'environnement sont lues dans
le fichier .env (voir .env.example) via python-decouple.
"""

import os
from pathlib import Path

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='127.0.0.1,localhost', cast=Csv())
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', default='', cast=Csv())

# --- Lien avec le serveur de jeu (mern-ludo) ---------------------------------
# Secret partagé : signe les jetons d'accès aux parties et les événements de jeu.
GAME_SHARED_SECRET = config('GAME_SHARED_SECRET')
# URL publique du front du jeu (React servi par le serveur Node).
GAME_PUBLIC_URL = config('GAME_PUBLIC_URL', default='http://localhost:8080')
# URL publique de la plateforme (pour les liens de partage et les retours).
SITE_PUBLIC_URL = config('SITE_PUBLIC_URL', default='http://localhost:8000')
# Durée de validité d'un jeton de partie (secondes).
GAME_TOKEN_TTL = config('GAME_TOKEN_TTL', default=6 * 3600, cast=int)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'django.contrib.sites',
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    'allauth.socialaccount.providers.facebook',
    'tinymce',
    'phonenumber_field',
    'core',
    'player',
    'jeu',
    'gestion',
    'alertes',
    'engagement',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'allauth.account.middleware.AccountMiddleware',
    'player.middleware.CompteBloqueMiddleware',
]

SITE_ID = 1
ROOT_URLCONF = 'ludo.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.plateforme',
                'alertes.context_processors.notifications',
            ],
        },
    },
]

WSGI_APPLICATION = 'ludo.wsgi.application'

# --- Base de données ---------------------------------------------------------
DB_ENGINE = config('DB_ENGINE', default='mysql')
if DB_ENGINE == 'sqlite':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': config('DB_NAME', default=str(BASE_DIR / 'db.sqlite3')),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.mysql',
            'NAME': config('DB_NAME'),
            'USER': config('DB_USER'),
            'PASSWORD': config('DB_PASSWORD'),
            'HOST': config('DB_HOST', default='127.0.0.1'),
            'PORT': config('DB_PORT', default='3306'),
            'OPTIONS': {
                'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
                'charset': 'utf8mb4',
            },
            'ATOMIC_REQUESTS': False,
        }
    }

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=True, cast=bool)
    # HSTS : commencer petit (1 heure) le temps de vérifier HTTPS, puis passer à 31536000 (1 an).
    SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=3600, cast=int)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = config('SECURE_HSTS_INCLUDE_SUBDOMAINS', default=False, cast=bool)
    SECURE_HSTS_PRELOAD = config('SECURE_HSTS_PRELOAD', default=False, cast=bool)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 6}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
]

LANGUAGE_CODE = 'fr-fr'
# Pays de cette plateforme (une plateforme par pays) : voir core/pays.py
PAYS = config('PAYS', default='CI')
from core.pays import FICHES as _FICHES  # noqa: E402
TIME_ZONE = config('TIME_ZONE', default=_FICHES[PAYS].fuseau if PAYS in _FICHES else 'UTC')
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True

STATIC_URL = 'static/'
MEDIA_URL = 'media/'
STATIC_ROOT = config('STATIC_ROOT', default=os.path.join(BASE_DIR, 'staticfiles'))
MEDIA_ROOT = config('MEDIA_ROOT', default=os.path.join(BASE_DIR, 'media'))
STATICFILES_DIRS = (os.path.join(BASE_DIR, 'static'),)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTHENTICATION_BACKENDS = (
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
)

# --- Comptes (allauth) -------------------------------------------------------
# Connexion par numéro de téléphone (stocké comme nom d'utilisateur) + mot de passe.
# Facebook reste possible si une SocialApp est configurée dans l'admin.
ACCOUNT_AUTHENTICATION_METHOD = 'username'
ACCOUNT_USERNAME_REQUIRED = True
ACCOUNT_EMAIL_REQUIRED = False
ACCOUNT_EMAIL_VERIFICATION = 'none'
ACCOUNT_SIGNUP_FORM_CLASS = 'player.forms.InscriptionForm'
ACCOUNT_FORMS = {'login': 'player.forms_auth.ConnexionForm'}
ACCOUNT_ADAPTER = 'player.adapters.CompteAdapter'
ACCOUNT_LOGOUT_ON_GET = False
ACCOUNT_SESSION_REMEMBER = True
SOCIALACCOUNT_EMAIL_VERIFICATION = 'none'
SOCIALACCOUNT_ADAPTER = 'player.adapters.SocialAdapter'
LOGIN_URL = '/connexion/'  # connexion par téléphone + code SMS ; /accounts/login/ reste pour l'équipe
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'

SOCIALACCOUNT_PROVIDERS = {
    'facebook': {
        'METHOD': 'oauth2',
        'SCOPE': ['email', 'public_profile'],
        'FIELDS': ['id', 'first_name', 'last_name', 'name', 'email'],
        'VERSION': 'v18.0',
    }
}

PHONENUMBER_DEFAULT_REGION = config('PHONENUMBER_DEFAULT_REGION', default=PAYS)

TINYMCE_DEFAULT_CONFIG = {
    'height': 320,
    'menubar': False,
    'plugins': 'lists link',
    'toolbar': 'undo redo | bold italic | bullist numlist | link',
}

MESSAGE_STORAGE = 'django.contrib.messages.storage.session.SessionStorage'

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {
        'betludo': {'handlers': ['console'], 'level': config('LOG_LEVEL', default='INFO')},
    },
}


# --- Connexion par code SMS (repris de MaxQuiz) --------------------------------------
# SMS_PROVIDER=console : le code est seulement écrit dans les journaux (développement).
# SMS_PROVIDER=orange : API SMS d'Orange (https://developer.orange.com/apis/sms).
SMS_PROVIDER = config('SMS_PROVIDER', default='console')
ORANGE_CLIENT_ID = config('ORANGE_CLIENT_ID', default='')
ORANGE_CLIENT_SECRET = config('ORANGE_CLIENT_SECRET', default='')
ORANGE_SMS_SENDER_NUMBER = config('ORANGE_SMS_SENDER_NUMBER', default=(_FICHES[PAYS].indicatif if PAYS in _FICHES else '') + '0000')
ORANGE_SMS_SENDER_NAME = config('ORANGE_SMS_SENDER_NAME', default='')
SMS_NOM_OPERATEURS = config('SMS_NOM_OPERATEURS', default='orange')
# Affiche le code à l'écran (tests uniquement, jamais pour le public).
OTP_AFFICHER_CODE = config('OTP_AFFICHER_CODE', default=False, cast=bool)
# Numéros de test, code fixe sans SMS : 0700000000:123456,0700000001:654321
OTP_NUMEROS_TEST = {
    p.split(':')[0].strip(): p.split(':')[1].strip()
    for p in config('OTP_NUMEROS_TEST', default='').split(',') if ':' in p
}

# --- Paiement Jèko (Wave, Orange Money, MTN, Moov, Djamo) ---------------------------
JEKO_API_URL = config('JEKO_API_URL', default='https://api.jeko.africa')
JEKO_API_KEY = config('JEKO_API_KEY', default='')
JEKO_API_KEY_ID = config('JEKO_API_KEY_ID', default='')
JEKO_STORE_ID = config('JEKO_STORE_ID', default='')
JEKO_WEBHOOK_SECRET = config('JEKO_WEBHOOK_SECRET', default='')

# --- Notifications push (Web Push VAPID + Firebase pour un APK WebView) -------------
VAPID_PUBLIC_KEY = config('VAPID_PUBLIC_KEY', default='')
VAPID_PRIVATE_KEY = config('VAPID_PRIVATE_KEY', default='')
VAPID_SUBJECT = config('VAPID_SUBJECT', default='mailto:contact@example.com')
FCM_SERVICE_ACCOUNT_JSON = config('FCM_SERVICE_ACCOUNT_JSON', default='')
PUSH_SYNC = config('PUSH_SYNC', default=False, cast=bool)
# Application Android (TWA) : nom du paquet et empreinte(s) SHA-256 du certificat
ANDROID_PACKAGE_NAME = config('ANDROID_PACKAGE_NAME', default='')
ANDROID_SHA256_FINGERPRINTS = config('ANDROID_SHA256_FINGERPRINTS', default='')
# Jeton pour lancer les rappels depuis un service externe (cron-job.org) : /cron/rappels/?token=...
CRON_TOKEN = config('CRON_TOKEN', default='')

# --- Connexion par WhatsApp (API WhatsApp Cloud de Meta) ----------------------------
# Lien WhatsApp (gratuit) : le joueur envoie un message pré-rempli à ce numéro ; le webhook
# reconnaît son numéro et le connecte. Actif dès que WHATSAPP_NUMERO et WHATSAPP_APP_SECRET sont remplis.
WHATSAPP_NUMERO = config('WHATSAPP_NUMERO', default='')            # ex. 2250700000000
WHATSAPP_APP_SECRET = config('WHATSAPP_APP_SECRET', default='')    # vérifie la signature des webhooks
WHATSAPP_VERIFY_TOKEN = config('WHATSAPP_VERIFY_TOKEN', default='')  # jeton choisi lors de la déclaration du webhook
# Envoi de messages (réponse de confirmation, code par modèle d'authentification)
WHATSAPP_TOKEN = config('WHATSAPP_TOKEN', default='')
WHATSAPP_PHONE_NUMBER_ID = config('WHATSAPP_PHONE_NUMBER_ID', default='')
WHATSAPP_API_VERSION = config('WHATSAPP_API_VERSION', default='v23.0')
WHATSAPP_REPONSE = config('WHATSAPP_REPONSE', default=True, cast=bool)  # « Tu es connecté » après le message
WHATSAPP_MODELE_CODE = config('WHATSAPP_MODELE_CODE', default='')   # modèle d'authentification approuvé par Meta
WHATSAPP_MODELE_LANGUE = config('WHATSAPP_MODELE_LANGUE', default='fr')
# Canal du code à 6 chiffres : sms ou whatsapp (modèle payant par message, SMS en secours)
CONNEXION_CODE_PAR = config('CONNEXION_CODE_PAR', default='sms')

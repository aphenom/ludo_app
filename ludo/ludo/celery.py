import os
from celery import Celery

# Indique ton settings.py
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ludo.settings')

app = Celery('ludo')

# Charger la config Django avec le préfixe CELERY_
app.config_from_object('django.conf:settings', namespace='CELERY')

# Découvrir automatiquement les tâches dans les apps
app.autodiscover_tasks()

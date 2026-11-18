from django.apps import AppConfig


class PlayerConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'player'
    verbose_name = 'Joueurs et portefeuilles'

    def ready(self):
        from . import signals  # noqa: F401

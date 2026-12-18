from django.core.checks import Warning, register


@register()
def coherence_pays(app_configs, **kwargs):
    """Avertit si la base a été réglée pour un autre pays que celui de la plateforme."""
    from django.db.utils import DatabaseError

    try:
        from core.models import Config
        from core.pays import pays
        code = pays().code
        config = Config.objects.filter(pk=1).only('pays').first()
    except (DatabaseError, RuntimeError):
        return []
    if config and config.pays and config.pays != code:
        return [Warning(f'Base réglée pour {config.pays} mais PAYS={code}.',
                        hint='Une plateforme = un pays = une base. Vérifiez la variable PAYS.', id='betludo.W001')]
    return []

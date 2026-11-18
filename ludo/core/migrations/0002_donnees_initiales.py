from django.db import migrations

PALIERS = [200, 500, 1000, 2500, 5000, 10000, 25000]


def creer(apps, schema_editor):
    Config = apps.get_model('core', 'Config')
    PalierMise = apps.get_model('core', 'PalierMise')
    Config.objects.get_or_create(pk=1)
    for m in PALIERS:
        PalierMise.objects.get_or_create(montant=m)


class Migration(migrations.Migration):
    dependencies = [('core', '0001_initial')]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]

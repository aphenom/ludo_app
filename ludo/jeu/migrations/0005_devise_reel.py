from django.db import migrations


def xof_vers_reel(apps, schema_editor):
    apps.get_model('jeu', 'Partie').objects.filter(devise='XOF').update(devise='REEL')


def reel_vers_xof(apps, schema_editor):
    apps.get_model('jeu', 'Partie').objects.filter(devise='REEL').update(devise='XOF')


class Migration(migrations.Migration):
    dependencies = [('jeu', '0004_partie_defi')]

    operations = [migrations.RunPython(xof_vers_reel, reel_vers_xof)]

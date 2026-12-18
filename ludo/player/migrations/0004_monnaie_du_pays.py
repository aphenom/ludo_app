"""Fiche pays : le solde « FCFA » devient le solde d'argent réel du pays (unités minimales),
et la devise « XOF » des transactions devient « REEL »."""
from django.db import migrations


def xof_vers_reel(apps, schema_editor):
    apps.get_model('player', 'Transaction').objects.filter(devise='XOF').update(devise='REEL')


def reel_vers_xof(apps, schema_editor):
    apps.get_model('player', 'Transaction').objects.filter(devise='REEL').update(devise='XOF')


class Migration(migrations.Migration):
    dependencies = [('player', '0003_connexion_whatsapp')]

    operations = [
        migrations.RenameField('portefeuille', 'solde_fcfa', 'solde_reel'),
        migrations.RunPython(xof_vers_reel, reel_vers_xof),
    ]

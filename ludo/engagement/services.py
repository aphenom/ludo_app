"""Défi du jour, série de jours 🔥 et mission du jour (repris de MaxQuiz, adapté au ludo).

Garde-fou jeu responsable :
- la série et les missions n'existent qu'en mode jetons (elles ne poussent jamais à miser de l'argent) ;
- le défi du jour est gratuit (aucune mise) ; ses gains sont des jetons, versés seulement en mode
  jetons. En argent réel, seul un lot offert par un sponsor peut être affiché et remis par l'équipe ;
- un joueur en pause de jeu ou bloqué ne peut pas jouer le défi.
"""
import random
from datetime import datetime, timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from core.models import Config, Devise
from player.models import TypeTransaction
from player.services import OperationRefusee, mouvement

from .models import Defi, DefiEssai, MissionJour, Serie

# code : (libellé, objectif)
MISSIONS = {
    'jouer': ('Termine {n} parties', 2),
    'gagner_bot': ("Gagne une partie contre l'ordinateur", 1),
    'captures': ('Capture {n} pions adverses', 3),
    'arrives': ('Ramène {n} pions à la maison', 6),
    'defi': ('Joue le défi du jour', 1),
    'ami': ('Joue une partie avec des amis', 1),
}
GRACE = timedelta(minutes=20)
SCORE = {'victoire': 1000, 'arrive': 150, 'capture': 100, 'vitesse_max': 400, 'vitesse_par_coup': 5}


def fidelite_active(config=None):
    return not (config or Config.get()).mode_argent_reel


def _entiers(texte):
    return [int(x) for x in (texte or '').replace(' ', '').split(',') if x.strip().lstrip('-').isdigit()]


def paliers_serie(config=None):
    sortie = []
    for morceau in ((config or Config.get()).serie_paliers or '').replace(' ', '').split(','):
        if ':' in morceau:
            j, v = morceau.split(':', 1)
            if j.isdigit() and v.isdigit():
                sortie.append((int(j), int(v)))
    return sorted(sortie)


def _rang(n):
    return '1er' if n == 1 else f'{n}e'


def _crediter(profil, montant, motif):
    if montant > 0:
        mouvement(profil, Devise.JETON, montant, TypeTransaction.BONUS, motif)


def _notifier(profil, titre, corps, url, kind):
    from alertes.push import notify
    transaction.on_commit(lambda: notify([profil], titre, corps, url=url, kind=kind))


# --- Défi du jour ----------------------------------------------------------------------------
def defi_du_jour(jour=None, creer=True):
    """Défi du jour (créé à la volée avec les réglages du moment), ou None si désactivé."""
    config = Config.get()
    jour = jour or timezone.localdate()
    d = Defi.objects.filter(date=jour).first()
    if d or not creer or not config.defi_actif:
        return d
    tz = timezone.get_current_timezone()
    d, _ = Defi.objects.get_or_create(date=jour, defaults=dict(
        debut=timezone.make_aware(datetime.combine(jour, config.defi_heure_debut), tz),
        fin=timezone.make_aware(datetime.combine(jour, config.defi_heure_fin), tz),
        essais=config.defi_essais, gains=_entiers(config.defi_gains), lot=config.defi_lot,
        sponsor=config.defi_sponsor))
    return d


def etat_defi(d, maintenant=None):
    maintenant = maintenant or timezone.now()
    if d is None:
        return 'inactif'
    if maintenant < d.debut:
        return 'bientot'
    if maintenant >= d.fin or d.cloture:
        return 'ferme'
    return 'ouvert'


def essais_joues(d, profil):
    return d.essais_joues.filter(profil=profil).count() if d else 0


def lancer_essai(profil):
    """Crée une partie gratuite du défi pour ce joueur. Lève OperationRefusee."""
    from jeu.services import creer_partie_defi
    d = defi_du_jour()
    if etat_defi(d) != 'ouvert':
        raise OperationRefusee("Le défi du jour n'est pas ouvert en ce moment.")
    with transaction.atomic():
        # Verrou sur le défi : deux clics rapides ne donnent pas un essai de plus.
        d = Defi.objects.select_for_update().get(pk=d.pk)
        en_cours = d.essais_joues.filter(profil=profil, score__isnull=True, partie__statut='EN_COURS').first()
        if en_cours:
            return en_cours.partie
        if essais_joues(d, profil) >= d.essais:
            raise OperationRefusee(f"Tu as joué tes {d.essais} essais du jour. Reviens demain !")
        partie = creer_partie_defi(profil)
        DefiEssai.objects.create(defi=d, profil=profil, partie=partie)
    return partie


def calculer_score(victoire, stats, auto=0):
    """Victoire + pions arrivés + captures + bonus de rapidité. Les coups joués automatiquement
    (joueur absent) réduisent le score d'autant : on ne marque pas en laissant jouer l'ordinateur."""
    arrives = 4 if victoire else int(stats.get('arrives') or 0)
    captures = int(stats.get('captures') or 0)
    coups = int(stats.get('coups') or 0)
    detail = {'victoire': SCORE['victoire'] if victoire else 0, 'arrives': arrives * SCORE['arrive'],
              'captures': captures * SCORE['capture'],
              'vitesse': max(0, SCORE['vitesse_max'] - SCORE['vitesse_par_coup'] * coups) if victoire and coups else 0}
    brut = sum(detail.values())
    part_auto = min(1.0, auto / coups) if coups else 0.0
    detail['penalite_auto'] = -round(brut * part_auto)
    detail.update(nb_arrives=arrives, nb_captures=captures, nb_coups=coups, nb_auto=auto)
    return max(0, brut + detail['penalite_auto']), detail


def classement(d, limite=None):
    """Meilleur score de chaque joueur ; à égalité, le premier à l'avoir atteint passe devant."""
    meilleurs = {}
    for e in d.essais_joues.filter(score__isnull=False).select_related('profil').order_by('-score', 'date_fin'):
        meilleurs.setdefault(e.profil_id, e)
    lignes = [{'rang': i + 1, 'profil_id': e.profil_id, 'pseudo': e.profil.pseudo, 'score': e.score,
               'victoire': e.victoire} for i, e in enumerate(meilleurs.values())]
    return lignes[:limite] if limite else lignes


def _noter_essai(partie, participation, stats):
    essai = DefiEssai.objects.filter(partie=partie).first()
    if not essai or essai.score is not None:
        return
    s = stats.get(str(participation.siege)) or stats.get(participation.siege) or {}
    victoire = partie.vainqueur_id == participation.pk
    essai.score, essai.details = calculer_score(victoire, s, participation.coups_auto)
    essai.victoire = victoire
    essai.date_fin = timezone.now()
    essai.save()


def annoncer(d):
    """Notification d'ouverture (mode jetons), comptée comme le rappel du jour du joueur."""
    from django.contrib.auth.models import User

    from alertes.push import notify
    from alertes.rappels import _envoye, _eligible
    n = 0
    if fidelite_active():
        jour = timezone.localdate()
        prix = f' {d.gains[0]} jetons pour le 1er.' if d.gains else ''
        if d.lot:
            prix = f' À gagner : {d.lot}.'
        for user in User.objects.filter(is_active=True, profil__isnull=False,
                                        last_login__gte=timezone.now() - timedelta(days=30)).select_related('profil'):
            r = _eligible(user, jour)
            if not r:
                continue
            notify([user], 'Le défi du jour est ouvert 🎲',
                   f"{d.essais} essais gratuits contre l'ordinateur jusqu'à {timezone.localtime(d.fin):%H:%M}.{prix}",
                   url=reverse('engagement:defi'), kind='defi')
            _envoye(r, jour)
            n += 1
    Defi.objects.filter(pk=d.pk).update(annonce=True)
    return n


def cloturer(d):
    """Fige le classement, verse les jetons aux premiers (mode jetons) et prévient chaque participant."""
    from alertes.push import notify
    with transaction.atomic():
        d = Defi.objects.select_for_update().get(pk=d.pk)
        if d.cloture:
            return d
        lignes = classement(d)
        verser = fidelite_active() and not d.gains_verses
        from player.models import Profil
        profils = {p.pk: p for p in Profil.objects.filter(pk__in=[l['profil_id'] for l in lignes])}
        for ligne in lignes:
            gain = d.gains[ligne['rang'] - 1] if ligne['rang'] <= len(d.gains) else 0
            ligne['gain'] = gain if verser else 0
            if ligne['gain']:
                _crediter(profils[ligne['profil_id']], gain, f"Défi du {d.date:%d/%m} : {_rang(ligne['rang'])} place")
        d.resultats = lignes
        d.cloture = True
        d.gains_verses = d.gains_verses or verser
        d.save()

    def prevenir():
        total = len(lignes)
        for ligne in lignes:
            p = profils[ligne['profil_id']]
            if ligne['gain']:
                corps = f"Tu finis {_rang(ligne['rang'])} sur {total} avec {ligne['score']} points : +{ligne['gain']} jetons !"
            elif ligne['rang'] == 1 and d.lot:
                corps = f"Tu finis 1er sur {total} ! Tu remportes : {d.lot}. L'équipe va te contacter."
            else:
                corps = f"Tu finis {_rang(ligne['rang'])} sur {total} avec {ligne['score']} points. Revanche demain ?"
            notify([p], 'Résultats du défi du jour', corps, url=reverse('engagement:defi') + f'?jour={d.date:%Y-%m-%d}',
                   kind='defi')
    transaction.on_commit(prevenir)
    return d


# --- Série de jours --------------------------------------------------------------------------
def _semaine(jour):
    a, s, _ = jour.isocalendar()
    return f'{a}-S{s:02d}'


def serie_de(profil):
    return Serie.objects.filter(profil=profil).first()


def serie_affichee(serie, jour=None):
    """Valeur à afficher : une série dont le dernier jour est trop ancien est déjà perdue."""
    if not serie or not serie.dernier_jour:
        return 0
    jour = jour or timezone.localdate()
    ecart = (jour - serie.dernier_jour).days
    if ecart <= 1:
        return serie.actuelle
    if ecart == 2 and serie.joker_semaine != _semaine(jour - timedelta(days=1)):
        return serie.actuelle
    return 0


def maj_serie(profil, jour=None):
    config = Config.get()
    if not (config.serie_active and fidelite_active(config)):
        return None
    jour = jour or timezone.localdate()
    s, _ = Serie.objects.select_for_update().get_or_create(profil=profil)
    if s.dernier_jour == jour:
        return s
    ecart = (jour - s.dernier_jour).days if s.dernier_jour else None
    manque = jour - timedelta(days=1)
    if ecart == 1:
        s.actuelle += 1
    elif ecart == 2 and s.joker_semaine != _semaine(manque):
        s.actuelle += 1
        s.joker_semaine = _semaine(manque)  # un jour manqué toléré par semaine
    else:
        s.actuelle, s.paliers = 1, []
    s.dernier_jour = jour
    s.record = max(s.record, s.actuelle)
    for jours, jetons in paliers_serie(config):
        if s.actuelle >= jours and jours not in s.paliers:
            s.paliers = s.paliers + [jours]
            _crediter(profil, jetons, f'Série de {jours} jours')
            _notifier(profil, f'🔥 {jours} jours de suite !', f'+{jetons} jetons pour ta série. Continue demain !',
                      reverse('player:portefeuille'), 'serie')
    s.save()
    return s


# --- Mission du jour -------------------------------------------------------------------------
def missions_possibles(config):
    codes = ['jouer', 'captures', 'arrives']
    if config.activer_bot:
        codes.append('gagner_bot')
    if config.defi_actif:
        codes.append('defi')
    if config.activer_privee or config.activer_publique:
        codes.append('ami')
    return codes


def mission_du_jour(profil, jour=None, creer=True):
    config = Config.get()
    if not (config.missions_actives and fidelite_active(config)):
        return None
    jour = jour or timezone.localdate()
    m = MissionJour.objects.filter(profil=profil, date=jour).first()
    if m or not creer:
        return m
    code = random.Random(f'{profil.pk}-{jour.isoformat()}').choice(missions_possibles(config))
    m, _ = MissionJour.objects.get_or_create(profil=profil, date=jour, defaults=dict(
        code=code, objectif=MISSIONS[code][1], recompense=config.mission_recompense))
    return m


def _avance(m, partie, participation, s):
    gagne = partie.vainqueur_id == participation.pk
    return {
        'jouer': 1,
        'gagner_bot': 1 if partie.est_bot and gagne else 0,
        'captures': int(s.get('captures') or 0),
        'arrives': 4 if gagne else int(s.get('arrives') or 0),
        'defi': 1 if partie.defi else 0,
        'ami': 0 if partie.est_bot else 1,
    }.get(m.code, 0)


def maj_mission(profil, partie, participation, stats):
    m = mission_du_jour(profil)
    if not m or m.terminee_le:
        return m
    m = MissionJour.objects.select_for_update().get(pk=m.pk)
    s = stats.get(str(participation.siege)) or stats.get(participation.siege) or {}
    m.progres = min(m.objectif, m.progres + _avance(m, partie, participation, s))
    if m.progres >= m.objectif:
        m.terminee_le = timezone.now()
        _crediter(profil, m.recompense, 'Mission du jour réussie')
        _notifier(profil, 'Mission du jour réussie ✅', f'{m.libelle} : +{m.recompense} jetons !',
                  reverse('jeu:accueil'), 'mission')
    m.save()
    return m


# --- Fin de partie -------------------------------------------------------------------------
def apres_partie(partie, stats):
    """Appelé une seule fois par partie terminée, dans la transaction de règlement."""
    for part in partie.participations.filter(est_bot=False).select_related('profil'):
        if partie.defi:
            _noter_essai(partie, part, stats)
        maj_serie(part.profil)
        maj_mission(part.profil, partie, part, stats)


# --- Tâche périodique --------------------------------------------------------------------------
def tache_defi(maintenant=None):
    """Annonce l'ouverture du défi du jour et clôture les défis terminés. Toutes les 5 minutes."""
    maintenant = maintenant or timezone.now()
    bilan = {'defi_annonce': 0, 'defi_clotures': 0}
    d = defi_du_jour(timezone.localtime(maintenant).date())
    if d and not d.annonce and d.debut <= maintenant < d.fin:
        bilan['defi_annonce'] = annoncer(d)
    # 20 minutes de grâce : les parties lancées juste avant la clôture ont le temps de finir.
    for ancien in Defi.objects.filter(cloture=False, fin__lte=maintenant - GRACE):
        cloturer(ancien)
        bilan['defi_clotures'] += 1
    return bilan

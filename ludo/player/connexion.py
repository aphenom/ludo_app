"""Connexion des joueurs par numéro de téléphone, sans mot de passe (repris de MaxQuiz).

Deux chemins :
- WhatsApp (player/whatsapp.py) : le joueur envoie un message pré-rempli au numéro de la
  plateforme ; WhatsApp garantit son numéro. Gratuit côté Meta pour les messages reçus.
- Code à 6 chiffres reçu par SMS, ou par WhatsApp si CONNEXION_CODE_PAR=whatsapp :

1. /connexion/ : le joueur saisit son numéro ; on lui envoie un code à 6 chiffres ;
2. /connexion/code/ : il saisit le code (10 minutes, 5 essais) ;
3. numéro déjà inscrit : il est connecté ; sinon /connexion/inscription/ lui demande
   seulement son pseudo, son pays, un éventuel code de parrainage et la confirmation d'âge.

Pas de mot de passe à retenir ni à réinitialiser. L'équipe garde /accounts/login/
(identifiant + mot de passe) pour l'espace de gestion.
"""
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import InscriptionForm, normaliser_telephone
from .models import CodeConnexion

VALIDITE_MIN = 10
ESSAIS_MAX = 5
CODES_PAR_FENETRE = 3
FENETRE_MIN = 15
CODES_PAR_IP_HEURE = 10


def _ip(request):
    return (request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
            or request.META.get('REMOTE_ADDR')) or None


def numeros_test():
    """OTP_NUMEROS_TEST normalisés : {'2250700000000': '123456'}."""
    return {normaliser_telephone(k) or k: v for k, v in settings.OTP_NUMEROS_TEST.items()}


def _trop_de_codes(tel, ip):
    if tel in numeros_test():
        return False
    maintenant = timezone.now()
    if CodeConnexion.objects.filter(telephone=tel, date_creation__gte=maintenant - timedelta(minutes=FENETRE_MIN)
                                    ).count() >= CODES_PAR_FENETRE:
        return True
    return bool(ip) and CodeConnexion.objects.filter(
        ip=ip, date_creation__gte=maintenant - timedelta(hours=1)).count() >= CODES_PAR_IP_HEURE


def envoyer_code(tel, ip=None, canal=None):
    """Crée et envoie un code ; renvoie (code, canal utilisé). Numéro de test : code fixe,
    jamais de message. WhatsApp en échec : le SMS prend le relais. Lève SmsError."""
    from . import whatsapp
    fixe = numeros_test().get(tel)
    code = fixe or f'{secrets.randbelow(1_000_000):06d}'
    CodeConnexion.objects.create(telephone=tel, code=code, ip=ip)
    if fixe:
        return code, 'test'
    if canal != 'sms' and whatsapp.code_par_whatsapp():
        try:
            whatsapp.envoyer_code(tel, code)
            return code, 'whatsapp'
        except whatsapp.WhatsAppError:
            pass
    from .sms import envoyer_code as sms
    sms(tel, code)
    return code, 'sms'


def verifier_code(tel, saisi):
    """None si le code est bon (il est alors consommé), sinon le message d'erreur."""
    saisi = ''.join(c for c in str(saisi or '') if c.isdigit())
    c = CodeConnexion.objects.filter(telephone=tel, utilise=False).first()
    if not c or c.date_creation < timezone.now() - timedelta(minutes=VALIDITE_MIN):
        return 'Code expiré : demande un nouveau code.'
    if c.tentatives >= ESSAIS_MAX:
        return 'Trop de tentatives : demande un nouveau code.'
    if not secrets.compare_digest(saisi, c.code):
        c.tentatives += 1
        c.save(update_fields=['tentatives'])
        reste = ESSAIS_MAX - c.tentatives
        return f'Code incorrect ({reste} essai{"s" if reste > 1 else ""} restant{"s" if reste > 1 else ""}).' \
            if reste else 'Trop de tentatives : demande un nouveau code.'
    c.utilise = True
    c.save(update_fields=['utilise'])
    return None


def _suivant(request, valeur):
    if valeur and url_has_allowed_host_and_scheme(valeur, allowed_hosts={request.get_host()}):
        return valeur
    return ''


def _afficher_code():
    return settings.DEBUG or settings.OTP_AFFICHER_CODE


def connexion(request):
    if request.user.is_authenticated:
        return redirect(_suivant(request, request.GET.get('next')) or 'jeu:accueil')
    if request.GET.get('ref'):
        request.session['otp_ref'] = request.GET['ref'][:10].upper()
    if request.GET.get('next'):
        request.session['otp_next'] = _suivant(request, request.GET['next'])
    erreur = None
    saisie = ''
    if request.method == 'POST':
        saisie = request.POST.get('telephone', '').strip()
        tel = normaliser_telephone(saisie)
        ip = _ip(request)
        if not tel:
            from core.pays import pays
            erreur = f'Numéro invalide : un mobile de {pays().nom}, par exemple {pays().exemple}.'
        elif _trop_de_codes(tel, ip):
            erreur = f'Trop de codes demandés. Réessaie dans {FENETRE_MIN} minutes.'
        else:
            from .sms import SmsError
            try:
                code, canal = envoyer_code(tel, ip)
            except SmsError:
                erreur = "Le SMS n'a pas pu partir. Réessaie dans un instant, ou contacte le support si ça continue."
            else:
                request.session['otp_tel'] = tel
                request.session['otp_canal'] = canal
                request.session['otp_dev'] = code if _afficher_code() else ''
                return redirect('player:connexion_code')
    from . import whatsapp
    return render(request, 'account/connexion.html', {
        'erreur': erreur, 'saisie': saisie, 'whatsapp_lien': whatsapp.lien_actif(),
        'code_par_whatsapp': whatsapp.code_par_whatsapp()})


def _affichage(tel):
    """'2250701020304' -> '+225 07 01 02 03 04' (format du pays, voir core/pays.py)."""
    from core.pays import afficher_numero
    return afficher_numero(tel)


def connexion_code(request):
    tel = request.session.get('otp_tel')
    if not tel:
        return redirect('player:connexion')
    erreur = None
    if request.method == 'POST':
        if request.POST.get('renvoyer'):
            if _trop_de_codes(tel, _ip(request)):
                erreur = f'Trop de codes demandés. Réessaie dans {FENETRE_MIN} minutes.'
            else:
                from .sms import SmsError
                try:
                    code, canal = envoyer_code(tel, _ip(request), canal=request.POST.get('renvoyer'))
                    request.session['otp_canal'] = canal
                    request.session['otp_dev'] = code if _afficher_code() else ''
                    messages.success(request, 'Nouveau code envoyé par SMS.' if canal == 'sms' else 'Nouveau code envoyé.')
                except SmsError:
                    erreur = "Le SMS n'a pas pu partir. Réessaie dans un instant."
        else:
            erreur = verifier_code(tel, request.POST.get('code'))
            if not erreur:
                request.session.pop('otp_tel', None)
                request.session.pop('otp_dev', None)
                return redirect(numero_verifie(request, tel))
    return render(request, 'account/connexion_code.html', {
        'telephone': _affichage(tel), 'erreur': erreur, 'code_dev': request.session.get('otp_dev') or '',
        'canal': request.session.get('otp_canal', 'sms')})


def numero_verifie(request, tel):
    """Le numéro est prouvé (code ou WhatsApp) : connecte le joueur ou l'envoie s'inscrire.
    Renvoie l'adresse où aller."""
    from django.urls import reverse
    user = User.objects.filter(username=tel).first()
    if user:
        if not user.is_active:
            messages.error(request, 'Ce compte est désactivé. Contacte le support.')
            return reverse('player:connexion')
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return request.session.pop('otp_next', '') or reverse('jeu:accueil')
    request.session['otp_verifie'] = {'tel': tel, 't': timezone.now().timestamp()}
    return reverse('player:connexion_inscription')


# --- Connexion par lien WhatsApp ----------------------------------------------------------
DEMANDES_WA_PAR_IP_HEURE = 20


def connexion_whatsapp(request):
    """POST : crée une demande et affiche le bouton qui ouvre WhatsApp ; la page attend ensuite
    que le message arrive (vérification toutes les 2 secondes)."""
    from django.http import Http404

    from . import whatsapp
    from .models import DemandeWhatsApp
    if not whatsapp.lien_actif():
        raise Http404
    if request.user.is_authenticated:
        return redirect('jeu:accueil')
    if request.method == 'POST':
        ip = _ip(request)
        if ip and DemandeWhatsApp.objects.filter(ip=ip, date_creation__gte=timezone.now() - timedelta(hours=1)
                                                 ).count() >= DEMANDES_WA_PAR_IP_HEURE:
            messages.error(request, 'Trop de tentatives. Réessaie dans une heure ou reçois un code par SMS.')
            return redirect('player:connexion')
        for _ in range(5):
            code = whatsapp.nouveau_code()
            if not DemandeWhatsApp.objects.filter(code=code).exists():
                break
        d = DemandeWhatsApp.objects.create(code=code, ip=ip)
        request.session['wa_demande'] = d.pk
        return redirect('player:connexion_whatsapp')
    d = DemandeWhatsApp.objects.filter(pk=request.session.get('wa_demande'), utilisee=False).first()
    if not d or d.date_creation < timezone.now() - timedelta(minutes=whatsapp.VALIDITE_MIN):
        return redirect('player:connexion')
    return render(request, 'account/connexion_whatsapp.html', {
        'code': d.code, 'lien': whatsapp.lien_wa_me(d.code), 'message': whatsapp.texte_message(d.code),
        'numero': _affichage(settings.WHATSAPP_NUMERO), 'numero_brut': settings.WHATSAPP_NUMERO})


def connexion_whatsapp_etat(request):
    """Interrogé par la page d'attente : {'attente': true} ou {'url': adresse où aller}."""
    from django.http import JsonResponse

    from . import whatsapp
    from .models import DemandeWhatsApp
    d = DemandeWhatsApp.objects.filter(pk=request.session.get('wa_demande'), utilisee=False).first()
    if not d or d.date_creation < timezone.now() - timedelta(minutes=whatsapp.VALIDITE_MIN):
        return JsonResponse({'expire': True})
    if not d.telephone:
        return JsonResponse({'attente': True})
    if DemandeWhatsApp.objects.filter(pk=d.pk, utilisee=False).update(utilisee=True) != 1:
        return JsonResponse({'expire': True})
    request.session.pop('wa_demande', None)
    return JsonResponse({'url': numero_verifie(request, d.telephone)})


def connexion_inscription(request):
    """Première connexion : on complète le profil (le numéro est déjà vérifié)."""
    v = request.session.get('otp_verifie') or {}
    if not v or timezone.now().timestamp() - v.get('t', 0) > 30 * 60:
        request.session.pop('otp_verifie', None)
        return redirect('player:connexion')
    tel = v['tel']
    if request.method == 'POST':
        form = InscriptionForm(request.POST)
        if form.is_valid():
            from .adapters import completer_profil
            user, cree = User.objects.get_or_create(username=tel)
            if cree:
                user.set_unusable_password()
                user.save()
            profil = completer_profil(user, form.cleaned_data)
            request.session.pop('otp_verifie', None)
            request.session.pop('otp_ref', None)
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            messages.success(request, f'Bienvenue {profil.pseudo} !')
            return redirect(request.session.pop('otp_next', '') or 'jeu:accueil')
    else:
        form = InscriptionForm(initial={'code_parrain': request.session.get('otp_ref', '')})
    return render(request, 'account/connexion_inscription.html', {'form': form, 'telephone': _affichage(tel)})


def ancienne_inscription(request):
    """/accounts/signup/ (anciens liens de parrainage) -> nouvelle connexion par code."""
    from urllib.parse import urlencode
    params = {k: request.GET[k] for k in ('ref', 'next') if request.GET.get(k)}
    return redirect('/connexion/' + (('?' + urlencode(params)) if params else ''))

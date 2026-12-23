"""Application installable (PWA), abonnement aux notifications push et centre de
notifications (repris de MaxQuiz). Contrat avec un futur APK, minimal et stable :

- APK TWA (recommandé) : rien à coder dans l'APK ; le site fait tout (service worker +
  Web Push) et /.well-known/assetlinks.json prouve à Android que l'APK et le site vont ensemble ;
- APK WebView/natif : l'APK obtient un jeton Firebase et appelle window.betludoJetonFcm(jeton)
  dans la page (ou POST /api/push/fcm/). Les notifications portent data.url à ouvrir.
"""
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from core.models import Config

from . import push
from .models import Notification, PushDevice, Rappel

VERSION_SW = '1'


@cache_control(max_age=0, no_cache=True)
def service_worker(request):
    from core.identite import icone_url
    config = Config.get()
    # La version change avec l'icône : les téléphones reprennent alors le nouveau service worker.
    resp = render(request, 'alertes/sw.js', {
        'version': f'{VERSION_SW}.{config.icones_version}', 'app': config.app_name,
        'icone': icone_url(config, 'icon-192'), 'badge': icone_url(config, 'badge-96')},
        content_type='application/javascript')
    resp['Service-Worker-Allowed'] = '/'
    return resp


@cache_control(max_age=0, no_cache=True)
def hors_ligne(request):
    return render(request, 'alertes/hors_ligne.html')


@cache_control(max_age=3600)
def manifest(request):
    config = Config.get()
    from core.identite import icone_url
    icone = lambda nom, taille, but='any': {'src': icone_url(config, nom), 'sizes': f'{taille}x{taille}',
                                            'type': 'image/png', 'purpose': but}
    data = {
        'id': '/', 'name': config.app_name, 'short_name': config.app_name[:12], 'lang': 'fr', 'dir': 'ltr',
        'description': config.slogan or 'Le ludo en ligne, entre amis ou contre l\'ordinateur.',
        'start_url': '/?source=app', 'scope': '/', 'display': 'standalone',
        'display_override': ['standalone', 'minimal-ui'], 'orientation': 'portrait',
        'categories': ['games'], 'background_color': config.couleur_fond, 'theme_color': config.couleur_fond,
        'launch_handler': {'client_mode': 'navigate-existing'},
        'prefer_related_applications': False,
        'shortcuts': [
            {'name': 'Jouer contre l\'ordinateur', 'url': '/jouer/ordinateur/?source=raccourci',
             'icons': [icone('icon-192', 192)]},
            {'name': 'Créer une partie', 'url': '/jouer/creer/?source=raccourci', 'icons': [icone('icon-192', 192)]},
        ],
        'icons': [icone('icon-192', 192), icone('icon-512', 512),
                  icone('maskable-192', 192, 'maskable'), icone('maskable-512', 512, 'maskable')],
    }
    if settings.ANDROID_PACKAGE_NAME:
        data['related_applications'] = [{'platform': 'play', 'id': settings.ANDROID_PACKAGE_NAME}]
    return HttpResponse(json.dumps(data, ensure_ascii=False), content_type='application/manifest+json')


def assetlinks(request):
    paquet = settings.ANDROID_PACKAGE_NAME
    empreintes = [e.strip() for e in settings.ANDROID_SHA256_FINGERPRINTS.split(',') if e.strip()]
    data = [] if not (paquet and empreintes) else [{
        'relation': ['delegate_permission/common.handle_all_urls'],
        'target': {'namespace': 'android_app', 'package_name': paquet, 'sha256_cert_fingerprints': empreintes},
    }]
    return JsonResponse(data, safe=False)


# --- Abonnement des appareils -------------------------------------------------------
def push_config(request):
    return JsonResponse({'webpush': push.webpush_configured(), 'vapidPublicKey': push.vapid_public_key()})


def _attacher(request, kind, endpoint, p256dh='', auth=''):
    if not request.user.is_authenticated:
        return JsonResponse({'erreur': 'connexion requise'}, status=401)
    if not endpoint or len(endpoint) > 700 or (kind == 'webpush' and not endpoint.startswith('https://')):
        return HttpResponseBadRequest('abonnement invalide')
    PushDevice.objects.update_or_create(endpoint=endpoint, defaults=dict(
        kind=kind, user=request.user, p256dh=p256dh[:200], auth=auth[:100], active=True,
        user_agent=request.META.get('HTTP_USER_AGENT', '')[:200]))
    return JsonResponse({'ok': True})


@require_POST
def push_abonner(request):
    try:
        sub = json.loads(request.body)
        cles = sub.get('keys') or {}
        return _attacher(request, 'webpush', sub.get('endpoint', ''), cles.get('p256dh', ''), cles.get('auth', ''))
    except (ValueError, AttributeError):
        return HttpResponseBadRequest('JSON invalide')


@require_POST
def push_fcm(request):
    try:
        jeton = (json.loads(request.body).get('token') or '').strip()
    except (ValueError, AttributeError):
        jeton = request.POST.get('token', '').strip()
    return _attacher(request, 'fcm', jeton)


@require_POST
def push_desabonner(request):
    try:
        endpoint = json.loads(request.body).get('endpoint', '')
    except (ValueError, AttributeError):
        endpoint = ''
    if request.user.is_authenticated and endpoint:
        PushDevice.objects.filter(endpoint=endpoint, user=request.user).update(active=False)
    return JsonResponse({'ok': True})


# --- Centre de notifications ------------------------------------------------------------
ICONES = {'partie_debut': '🎲', 'partie_rejoint': '👋', 'partie_gagnee': '🏆', 'partie_perdue': '🎯',
          'partie_annulee': '↩️', 'depot_ok': '💰', 'retrait_ok': '💸', 'paiement_refuse': '⚠️',
          'parrainage': '🤝', 'rappel': '⏰', 'annonce': '📣', 'defi': '🏁', 'serie': '🔥',
          'mission': '✅'}


def _il_y_a(date):
    minutes = int((timezone.now() - date).total_seconds() // 60)
    if minutes < 1:
        return "à l'instant"
    if minutes < 60:
        return f'il y a {minutes} min'
    if minutes < 1440:
        return f'il y a {minutes // 60} h'
    return timezone.localtime(date).strftime('%d/%m')


@login_required
def centre(request):
    items = list(Notification.objects.filter(user=request.user)[:50])
    for n in items:
        n.ago = _il_y_a(n.created_at)
        n.icone = ICONES.get(n.kind, '🔔')
    non_lues = {n.id for n in items if not n.read_at}
    rappel = Rappel.objects.filter(user=request.user).first()
    reponse = render(request, 'alertes/centre.html', {
        'items': items, 'non_lues_ids': non_lues, 'rappels_actifs': rappel.actif if rappel else True,
        'appareils': PushDevice.objects.filter(user=request.user, active=True).count()})
    if non_lues:
        Notification.objects.filter(id__in=non_lues).update(read_at=timezone.now())
    return reponse


@login_required
def ouvrir(request, pk):
    n = Notification.objects.filter(pk=pk, user=request.user).first()
    if not n:
        return redirect('alertes:centre')
    if not n.read_at:
        n.read_at = timezone.now()
        n.save(update_fields=['read_at'])
    return redirect(n.url or 'alertes:centre')


@login_required
def non_lues(request):
    qs = Notification.objects.filter(user=request.user, read_at__isnull=True)
    dernier = qs.first()
    return JsonResponse({'nombre': qs.count(), 'dernier': dernier and {
        'id': dernier.id, 'titre': dernier.title, 'texte': dernier.body, 'url': dernier.url}})


@require_POST
@login_required
def rappels(request):
    r, _ = Rappel.objects.get_or_create(user=request.user)
    r.actif = request.POST.get('actif') == '1'
    r.ignores_de_suite = 0
    r.save(update_fields=['actif', 'ignores_de_suite'])
    return redirect('alertes:centre')


def cron_rappels(request):
    """Pour un service de tâches planifiées externe (cron-job.org) toutes les 30 minutes :
    /cron/rappels/?token=<CRON_TOKEN>. Équivaut à `manage.py envoyer_rappels`."""
    jeton = settings.CRON_TOKEN
    if not jeton or request.GET.get('token') != jeton:
        return HttpResponse(status=404)
    from .rappels import envoyer_rappels
    return JsonResponse(envoyer_rappels())

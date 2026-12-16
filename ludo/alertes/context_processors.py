def notifications(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}
    from .models import Notification
    from .push import webpush_configured
    return {'notifs_non_lues': Notification.objects.filter(user=user, read_at__isnull=True).count(),
            'push_actif': webpush_configured()}

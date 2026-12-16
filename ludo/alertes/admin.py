from django.contrib import admin

from .models import Diffusion, Notification, PushDevice, Rappel


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'kind', 'created_at', 'read_at', 'pushed')
    list_filter = ('kind',)
    search_fields = ('title', 'user__username', 'user__profil__pseudo')
    raw_id_fields = ('user',)


@admin.register(PushDevice)
class PushDeviceAdmin(admin.ModelAdmin):
    list_display = ('user', 'kind', 'active', 'created_at', 'last_success_at')
    list_filter = ('kind', 'active')
    search_fields = ('user__username', 'user__profil__pseudo')
    raw_id_fields = ('user',)
    readonly_fields = ('endpoint', 'p256dh', 'auth', 'user_agent')


admin.site.register(Rappel)
admin.site.register(Diffusion)

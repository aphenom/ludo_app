from django.urls import path
from .consumers import BotLauncherConsumer

websocket_urlpatterns = [
    path('ws/bot_launcher/', BotLauncherConsumer.as_asgi()),
]

import asyncio
from channels.generic.websocket import AsyncWebsocketConsumer
from django.core.cache import cache
from channels.layers import get_channel_layer

class BotLauncherConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        await self.channel_layer.group_add("bot_launcher", self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard("bot_launcher", self.channel_name)

    async def start_bot(self, event):
        room_name = event['room_name']
        bot_id = f"{room_name}_bot"

        # Vérifie si le bot est déjà connecté
        if not cache.get(bot_id):
            # Crée un bot qui s'ajoute au groupe de la room et écoute les messages
            await self.channel_layer.group_add(room_name, self.channel_name)
            cache.set(bot_id, self.channel_name)
            await self.send(text_data=f"Bot for room {room_name} started")

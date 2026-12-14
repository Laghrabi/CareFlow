from channels.generic.websocket import AsyncWebsocketConsumer
import json
from accounts.permissions import is_active_approved_user
from .websocket_security import is_websocket_user_authorized

class NotificationConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        user = self.scope["user"]
        if not is_active_approved_user(user):
            await self.close()
            return
        self.group_name = f"user.{user.pk}"
        await self.channel_layer.group_add(self.group_name,self.channel_name)

        self.account_group = f"account.{user.pk}"
        await self.channel_layer.group_add(self.account_group,self.channel_name)
        
        if not await is_websocket_user_authorized(user.pk):
            await self.close(code=4403)
            return
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name,self.channel_name)
        if hasattr(self, "account_group"):
            await self.channel_layer.group_discard(self.account_group,self.channel_name)

    async def notification_message(self, event):
        user_id = self.scope["user"].pk
        if not await is_websocket_user_authorized(user_id):
            await self.close(code=4403)
            return
        await self.send(text_data=json.dumps({"type": "notification","message": event["message"]}))

    async def account_disconnect(self, event):
        await self.close(code=4403)
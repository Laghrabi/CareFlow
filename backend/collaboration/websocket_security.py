from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from accounts.permissions import is_active_approved_user



@database_sync_to_async
def is_websocket_user_authorized(user_id):
    User = get_user_model()

    user = User.objects.filter(pk=user_id).first()

    if user is None:
        return False

    return is_active_approved_user(user)


def disconnect_user_websockets(user_id):

    def broadcast_disconnect():
        layer = get_channel_layer()

        async_to_sync(layer.group_send)(f"account.{user_id}",{"type": "account.disconnect"})

    transaction.on_commit(broadcast_disconnect, robust=True)

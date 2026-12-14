from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction


def broadcast_analytics_update(*department_ids):

    group_names = {"analytics.hospital"}

    for department_id in department_ids:
        if department_id is not None:
            group_names.add(f"analytics.department.{department_id}")
    def broadcast():
        layer = get_channel_layer()
        for group_name in group_names:
            async_to_sync(layer.group_send)(
                group_name,
                {"type": "analytics.updated"}
            )
    transaction.on_commit(broadcast, robust=True)

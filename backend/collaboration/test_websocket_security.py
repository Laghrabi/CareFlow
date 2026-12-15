"""CareFlow account WebSocket revocation tests.

Save as backend/collaboration/test_websocket_security.py.
Run: python manage.py test collaboration.test_websocket_security -v 2
Uses committed fixtures in Django's disposable test database. The Redis test
uses a unique prefix so events cannot reach live development connections.
The Delete User HTTP endpoint is intentionally not needed yet.
"""
from contextlib import asynccontextmanager
from copy import deepcopy
from uuid import uuid4

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.test import Client, TransactionTestCase, override_settings

from analytics.consumers import AnalyticsConsumer
from collaboration.consumers import NotificationConsumer
from collaboration.websocket_security import disconnect_user_websockets
from organizations.models import Department, DepartmentMembership, Role

MEMORY_CHANNELS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
CONFIGURED_CHANNELS = deepcopy(settings.CHANNEL_LAYERS)
FAST_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
NOTIFICATION = {"type": "notification", "message": "Security test notification"}
ANALYTICS = {"type": "analytics.updated"}
TIMEOUT = 5


class SocketFixtures:
    def setUp(self):
        self.User = get_user_model()
        self.department = Department.objects.create(name="Socket Security Test")
        role, _ = Role.objects.get_or_create(name="Doctor")
        self.target = self.make_user("target")
        self.other = self.make_user("other")
        for user in (self.target, self.other):
            DepartmentMembership.objects.create(
                user=user, department=self.department, role=role
            )
        self.target_id = self.target.pk
        self.other_id = self.other.pk
        self.analytics_group = f"analytics.department.{self.department.pk}"

    def make_user(self, label, **changes):
        fields = dict(name=label, is_active=True, approval_status="approved")
        fields.update(changes)
        return self.User.objects.create_user(
            email=f"socket-security-{label}@example.test",
            password="Test-only-password-42!", **fields
        )

    @asynccontextmanager
    async def sockets(self):
        opened = []

        async def connect(consumer, user, expected=True, application=None, headers=None):
            path = "/ws/notifications/" if consumer is NotificationConsumer else "/ws/analytics/"
            if application is None:
                ws = WebsocketCommunicator(consumer.as_asgi(), path)
                # Deliberately keep the original user object to reproduce stale scope.
                ws.scope["user"] = user
            else:
                ws = WebsocketCommunicator(application, path, headers=headers or [])
            opened.append(ws)
            connected, _ = await ws.connect(timeout=TIMEOUT)
            self.assertEqual(connected, expected, f"Unexpected handshake result: {path}")
            return ws

        try:
            yield connect
        finally:
            for ws in reversed(opened):
                await ws.disconnect(timeout=TIMEOUT)

    async def pair(self, connect, user, **kwargs):
        return (
            await connect(NotificationConsumer, user, **kwargs),
            await connect(AnalyticsConsumer, user, **kwargs),
        )

    async def send_notification(self, user_id):
        await get_channel_layer().group_send(
            f"user.{user_id}",
            {"type": "notification.message", "message": NOTIFICATION["message"]},
        )

    async def send_analytics(self):
        await get_channel_layer().group_send(self.analytics_group, ANALYTICS.copy())

    async def assert_delivery(self, pair):
        self.assertEqual(await pair[0].receive_json_from(timeout=TIMEOUT), NOTIFICATION)
        self.assertEqual(await pair[1].receive_json_from(timeout=TIMEOUT), ANALYTICS)

    async def assert_closed(self, ws):
        # Any notification/analytics frame instead of a close fails the test.
        event = await ws.receive_output(timeout=TIMEOUT)
        self.assertEqual(event.get("type"), "websocket.close", event)
        self.assertEqual(event.get("code"), 4403, event)

    def delete_target(self, broadcast=False):
        with transaction.atomic():
            user = self.User.objects.get(pk=self.target_id)
            user_id = user.pk
            user.delete()
            if broadcast:
                disconnect_user_websockets(user_id)

    def rollback_deletion(self):
        class ForcedRollback(Exception):
            pass
        try:
            with transaction.atomic():
                user = self.User.objects.get(pk=self.target_id)
                user_id = user.pk
                user.delete()
                disconnect_user_websockets(user_id)
                raise ForcedRollback()
        except ForcedRollback:
            pass

    async def change_target(self, changes):
        if changes is None:
            await database_sync_to_async(self.delete_target)()
        else:
            count = await database_sync_to_async(
                self.User.objects.filter(pk=self.target_id).update
            )(**changes)
            self.assertEqual(count, 1)


@override_settings(CHANNEL_LAYERS=MEMORY_CHANNELS, PASSWORD_HASHERS=FAST_HASHERS)
class WebSocketSecurityTests(SocketFixtures, TransactionTestCase):
    def test_normal_delivery_and_recipient_isolation(self):
        async def scenario():
            async with self.sockets() as connect:
                target = await self.pair(connect, self.target)
                other = await self.pair(connect, self.other)
                await self.send_notification(self.target_id)
                await self.send_analytics()
                await self.assert_delivery(target)
                self.assertEqual(await other[1].receive_json_from(timeout=TIMEOUT), ANALYTICS)
                self.assertTrue(await other[0].receive_nothing(timeout=0.2))
                await self.send_notification(self.other_id)
                self.assertEqual(await other[0].receive_json_from(timeout=TIMEOUT), NOTIFICATION)
        async_to_sync(scenario)()

    def test_committed_delete_closes_all_tabs_only_for_target(self):
        async def scenario():
            async with self.sockets() as connect:
                first = await self.pair(connect, self.target)
                second = await self.pair(connect, self.target)
                other = await self.pair(connect, self.other)
                await database_sync_to_async(self.delete_target)(broadcast=True)
                for ws in first + second:
                    await self.assert_closed(ws)
                # Other user is in the SAME department and must still receive events.
                await self.send_notification(self.other_id)
                await self.send_analytics()
                await self.assert_delivery(other)
        async_to_sync(scenario)()
        self.assertFalse(self.User.objects.filter(pk=self.target_id).exists())
        self.assertTrue(self.User.objects.filter(pk=self.other_id).exists())

    def assert_revocation_without_broadcast(self, changes):
        async def scenario():
            async with self.sockets() as connect:
                target = await self.pair(connect, self.target)
                other = await self.pair(connect, self.other)
                await self.send_notification(self.target_id)
                await self.send_analytics()
                await self.assert_delivery(target)
                self.assertEqual(await other[1].receive_json_from(timeout=TIMEOUT), ANALYTICS)
                # No account.disconnect event: this must exercise the fresh DB checks.
                await self.change_target(changes)
                await self.send_notification(self.target_id)
                await self.send_analytics()
                for ws in target:
                    await self.assert_closed(ws)
                self.assertEqual(await other[1].receive_json_from(timeout=TIMEOUT), ANALYTICS)
                await self.send_notification(self.other_id)
                self.assertEqual(await other[0].receive_json_from(timeout=TIMEOUT), NOTIFICATION)
        async_to_sync(scenario)()

    def test_deleted_account_cannot_receive_events_without_disconnect_broadcast(self):
        self.assert_revocation_without_broadcast(None)

    def test_inactive_account_cannot_receive_events(self):
        self.assert_revocation_without_broadcast({"is_active": False})

    def test_pending_account_cannot_receive_events(self):
        self.assert_revocation_without_broadcast({"approval_status": "pending"})

    def test_rejected_account_cannot_receive_events(self):
        self.assert_revocation_without_broadcast({"approval_status": "rejected"})

    def test_rollback_keeps_connections_open(self):
        async def scenario():
            async with self.sockets() as connect:
                target = await self.pair(connect, self.target)
                await database_sync_to_async(self.rollback_deletion)()
                for ws in target:
                    self.assertTrue(await ws.receive_nothing(timeout=0.2))
                await self.send_notification(self.target_id)
                await self.send_analytics()
                await self.assert_delivery(target)
        async_to_sync(scenario)()
        self.assertTrue(self.User.objects.filter(pk=self.target_id).exists())

    def test_disconnect_for_user_with_no_open_sockets_is_safe(self):
        async def scenario():
            async with self.sockets() as connect:
                other = await self.pair(connect, self.other)
                await database_sync_to_async(disconnect_user_websockets)(self.target_id)
                await self.send_notification(self.other_id)
                await self.send_analytics()
                await self.assert_delivery(other)
        async_to_sync(scenario)()

    def test_rejects_anonymous_inactive_pending_and_rejected_handshakes(self):
        inactive = self.make_user("inactive", is_active=False)
        pending = self.make_user("pending", approval_status="pending")
        rejected = self.make_user("rejected", approval_status="rejected")
        async def scenario():
            async with self.sockets() as connect:
                for consumer in (NotificationConsumer, AnalyticsConsumer):
                    for user in (AnonymousUser(), inactive, pending, rejected):
                        await connect(consumer, user, expected=False)
        async_to_sync(scenario)()

    def test_handshake_rechecks_stale_approved_user(self):
        # A stale superuser scope still passes the old analytics scope check.
        # The fresh check before accept must reject it after DB deletion.
        stale = self.make_user("stale", is_superuser=True, is_staff=True)
        self.User.objects.filter(pk=stale.pk).delete()
        async def scenario():
            async with self.sockets() as connect:
                for consumer in (NotificationConsumer, AnalyticsConsumer):
                    await connect(consumer, stale, expected=False)
        async_to_sync(scenario)()


@override_settings(ALLOWED_HOSTS=["testserver"], PASSWORD_HASHERS=FAST_HASHERS)
class WebSocketSecurityRedisTests(SocketFixtures, TransactionTestCase):
    def test_real_redis_asgi_session_deletion_and_reconnect(self):
        from config.asgi import application
        if CONFIGURED_CHANNELS["default"]["BACKEND"] != "channels_redis.core.RedisChannelLayer":
            self.skipTest("Real Redis channel layer is not configured")
        layers = deepcopy(CONFIGURED_CHANNELS)
        layers["default"].setdefault("CONFIG", {})["prefix"] = "careflow-ws-security-" + uuid4().hex

        def headers(user):
            client = Client()
            client.force_login(user)
            cookie = client.cookies[settings.SESSION_COOKIE_NAME].value
            return [(b"origin", b"https://testserver"),
                    (b"cookie", f"{settings.SESSION_COOKIE_NAME}={cookie}".encode())]

        target_headers = headers(self.target)
        other_headers = headers(self.other)

        async def scenario():
            async with self.sockets() as connect:
                target = await self.pair(connect, self.target, application=application, headers=target_headers)
                second = await self.pair(connect, self.target, application=application, headers=target_headers)
                other = await self.pair(connect, self.other, application=application, headers=other_headers)
                await self.send_notification(self.target_id)
                await self.send_analytics()
                await self.assert_delivery(target)
                await self.assert_delivery(second)
                self.assertEqual(await other[1].receive_json_from(timeout=TIMEOUT), ANALYTICS)
                await database_sync_to_async(self.delete_target)(broadcast=True)
                for ws in target + second:
                    await self.assert_closed(ws)
                await self.send_notification(self.other_id)
                await self.send_analytics()
                await self.assert_delivery(other)
                # Old browser cookie cannot establish a new connection.
                for consumer in (NotificationConsumer, AnalyticsConsumer):
                    await connect(consumer, self.target, expected=False,
                                  application=application, headers=target_headers)
        with override_settings(CHANNEL_LAYERS=layers):
            async_to_sync(scenario)()
        self.assertFalse(self.User.objects.filter(pk=self.target_id).exists())

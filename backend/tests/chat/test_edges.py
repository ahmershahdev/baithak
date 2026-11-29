"""Rare paths in chat: events that race a socket's own unsubscribe, garbage from a client, and a
message deleted while someone was still acting on it."""

from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.chat import events, messages
from apps.chat.consumers import SSO_NEEDED, Readable, WorkspaceConsumer, presence_batches
from apps.chat.models import Channel
from apps.workspaces.models import Workspace
from tests.accounts.factories import make_user


class Recorder:
    def __init__(self) -> None:
        self.sent: list[Any] = []
        self.closed: list[int | None] = []

    async def send_json(self, content: Any, close: bool = False) -> None:
        self.sent.append(content)

    async def close(self, code: int | None = None, reason: str | None = None) -> None:
        self.closed.append(code)


def consumer(**state: Any) -> tuple[WorkspaceConsumer, Recorder]:
    socket = WorkspaceConsumer()
    record = Recorder()
    socket.send_json = record.send_json  # type: ignore[method-assign]
    socket.close = record.close  # type: ignore[method-assign]
    for name, value in state.items():
        setattr(socket, name, value)
    return socket, record


class TestSocketEdges:
    async def test_a_socket_that_never_finished_connecting_disconnects_quietly(self) -> None:
        socket, record = consumer()
        await socket.disconnect(1000)
        assert record.sent == record.closed == []

    async def test_frames_that_are_not_objects_are_ignored(self) -> None:
        socket, record = consumer()
        await socket.receive_json(["ping"])
        assert record.sent == []

    async def test_typing_in_a_thread_needs_a_numeric_thread(self) -> None:
        socket, record = consumer(joined={5})
        await socket.receive_json({"type": "typing", "channel": 5, "thread": "seven"})
        assert record.sent == []

    @pytest.mark.parametrize("handler", ["chat_message", "chat_channel", "chat_read"])
    async def test_events_for_a_channel_just_left_are_dropped(self, handler: str) -> None:
        socket, record = consumer(subscribed={1})
        await getattr(socket, handler)(
            {"channel": 2, "event": 1, "message": {}, "data": {}, "last_read_seq": 1}
        )
        assert record.sent == []

    async def test_access_now_held_back_by_company_sign_in_closes(self) -> None:
        socket, record = consumer()

        async def held_back() -> Readable:
            return Readable(1, set(), set(), held_back=True)

        socket._readable = held_back  # type: ignore[method-assign]
        await socket.chat_access({})
        assert record.closed == [SSO_NEEDED]

    async def test_company_sign_in_turned_on_closes_unproven_sockets(self) -> None:
        socket, record = consumer(sso_exempt=False)
        await socket.chat_sso({})
        assert record.closed == [SSO_NEEDED]

    async def test_company_sign_in_turned_on_spares_proven_sockets(self) -> None:
        socket, record = consumer(sso_exempt=True)
        await socket.chat_sso({})
        assert record.closed == []

    async def test_an_empty_presence_batch_sends_nothing(self) -> None:
        sent: list[Any] = []

        class Layer:
            async def group_send(self, group: str, message: Any) -> None:
                sent.append(message)

        await presence_batches._flush(Layer(), {}, 1)
        assert sent == []


def test_without_a_channel_layer_nothing_is_broadcast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "get_channel_layer", lambda: None)
    events._send("channel-1", {"type": "chat.message"})


@pytest.mark.django_db
class TestDeletedMeanwhile:
    """The message vanished between finding it and acting on it: answer 404, change nothing."""

    @pytest.fixture
    def general(self, api: APIClient) -> Channel:
        owner = make_user()
        api.force_authenticate(owner)
        api.post("/api/v1/workspaces/", {"name": "Team"}, format="json")
        workspace = Workspace.objects.get(slug="team")
        return Channel.objects.for_workspace(workspace).get(name="general")

    @pytest.fixture
    def gone(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def raise_gone(*args: Any, **kwargs: Any) -> None:
            raise messages.Gone

        for name in ("edit", "delete", "react"):
            monkeypatch.setattr(messages, name, raise_gone)

    def url(self, channel: Channel) -> str:
        return f"/api/v1/workspaces/team/channels/{channel.pk}/messages/"

    def test_edit_delete_and_react(self, api: APIClient, general: Channel, gone: None) -> None:
        sent = api.post(self.url(general), {"body": "hello"}, format="json").json()
        one = f"{self.url(general)}{sent['seq']}/"
        assert api.patch(one, {"body": "changed"}, format="json").status_code == 404
        deleted = api.delete(one)
        assert deleted.status_code == 404
        reacted = api.post(f"{one}reactions/", {"emoji": "✅"}, format="json")
        assert reacted.status_code == 404

    def test_a_reply_with_a_file_that_is_no_longer_free(
        self, api: APIClient, general: Channel
    ) -> None:
        sent = api.post(self.url(general), {"body": "hello"}, format="json").json()
        reply = api.post(
            f"{self.url(general)}{sent['seq']}/replies/",
            {"body": "with a file", "attachments": [999_999]},
            format="json",
        )
        assert reply.status_code == 400
        assert "attachments" in reply.json()

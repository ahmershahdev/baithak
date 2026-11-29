import shutil
import socketserver
import threading
from collections.abc import Iterator

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.chat.models import Channel
from apps.workspaces.models import Workspace
from tests.accounts.factories import make_user


@pytest.fixture(autouse=True)
def _clean_files() -> Iterator[None]:
    yield
    shutil.rmtree(settings.FILES_ROOT, ignore_errors=True)


@pytest.fixture
def owner() -> User:
    return make_user(username="owner")


@pytest.fixture
def workspace(api: APIClient, owner: User) -> Workspace:
    api.force_authenticate(owner)
    response = api.post("/api/v1/workspaces/", {"name": "Karachi Team"}, format="json")
    return Workspace.objects.get(slug=response.json()["slug"])


@pytest.fixture
def general(workspace: Workspace) -> Channel:
    return Channel.objects.for_workspace(workspace).get(name="general")


class FakeClamd(socketserver.BaseRequestHandler):
    reply = b"stream: OK\0"
    received: bytes = b""

    def handle(self) -> None:
        data = b""
        while not data.endswith(b"\0\0\0\0") or len(data) < 14:
            chunk = self.request.recv(65536)
            if not chunk:
                break
            data += chunk
        FakeClamd.received = data
        self.request.sendall(FakeClamd.reply)


@pytest.fixture
def clamd() -> Iterator[tuple[str, int]]:
    server = socketserver.TCPServer(("127.0.0.1", 0), FakeClamd)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    yield str(host), int(port)
    server.shutdown()
    server.server_close()

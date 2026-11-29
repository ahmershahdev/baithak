import hashlib
import hmac
import json
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.chat.models import Channel
from apps.integrations import tasks
from tests.integrations.conftest import WEBHOOKS
from tests.integrations.test_github import connect, pull_opened

pytestmark = pytest.mark.django_db


def test_an_incoming_webhook_needs_a_name(api: APIClient, general: Channel) -> None:
    made = api.post(WEBHOOKS, {"kind": "incoming", "channel_id": general.pk}, format="json")
    assert made.status_code == 400
    assert made.json() == {"name": ["Give it a name."]}


def test_an_unknown_webhook(api: APIClient, general: Channel) -> None:
    deleted = api.delete(f"{WEBHOOKS}999999/")
    assert deleted.status_code == 404
    assert api.get(f"{WEBHOOKS}999999/deliveries/").status_code == 404


def test_a_delivery_that_could_not_be_queued_can_be_sent_again(
    api: APIClient, general: Channel, monkeypatch: pytest.MonkeyPatch
) -> None:
    hook = dict(connect(api, general).json())
    body = json.dumps(pull_opened()).encode()
    signature = "sha256=" + hmac.new(hook["secret"].encode(), body, hashlib.sha256).hexdigest()

    def deliver() -> Any:
        return APIClient().generic(
            "POST",
            hook["url"].removeprefix("http://web.test"),
            body.decode(),
            content_type="application/json",
            HTTP_X_GITHUB_EVENT="pull_request",
            HTTP_X_HUB_SIGNATURE_256=signature,
            HTTP_X_GITHUB_DELIVERY="d-1",
        )

    real = tasks.queue

    def broken(*args: Any) -> None:
        raise RuntimeError("broker down")

    monkeypatch.setattr(tasks, "queue", broken)
    with pytest.raises(RuntimeError):
        deliver()
    monkeypatch.setattr(tasks, "queue", real)
    retried = deliver()
    assert retried.status_code == 202
    assert "Ignored" not in json.dumps(retried.json())

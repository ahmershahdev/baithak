"""How each row names itself in the admin and in logs. Unsaved rows are enough: the names only
read the fields set here."""

import pytest
from django.db import models

from apps.accounts.models import (
    ContactMessage,
    Device,
    ExternalIdentity,
    PasswordResetCode,
    RecoveryCode,
    TwoStep,
)
from apps.chat.models import Channel, ChannelMember, Message, Reaction
from apps.files.models import Attachment
from apps.integrations.models import Webhook, WebhookDelivery
from apps.issues.models import Issue, Label, Project
from apps.notifications.models import Notification
from apps.workspaces.models import (
    AuditEvent,
    Invitation,
    Member,
    SingleSignOn,
    SsoSignUp,
    Workspace,
)


@pytest.mark.parametrize(
    ("row", "name"),
    [
        (PasswordResetCode(user_id=7), "reset code for 7"),
        (ContactMessage(name="Amna", email="amna@example.com"), "Amna <amna@example.com>"),
        (TwoStep(user_id=7), "two-step sign-in for 7"),
        (RecoveryCode(user_id=7), "recovery code for 7"),
        (Device(pk=3, user_id=7), "device 3 of 7"),
        (ExternalIdentity(provider="google", user_id=7), "google identity of 7"),
        (Channel(name="dev"), "#dev"),
        (ChannelMember(user_id=7, channel_id=2), "7 in 2"),
        (Message(channel_id=2, seq=5), "2#5"),
        (Message(channel_id=2, parent_id=9, thread_seq=3), "2#9/3"),
        (Reaction(user_id=7, emoji="fire", message_id=9), "7 fire on 9"),
        (Attachment(name="agenda.txt"), "agenda.txt"),
        (Webhook(kind="github", repo="a/b", channel_id=2), "github a/b -> 2"),
        (WebhookDelivery(event="push", status="posted", webhook_id=4), "push posted for 4"),
        (Project(key="MON"), "MON"),
        (Label(name="bug"), "bug"),
        (Issue(project_id=1, number=12), "1-12"),
        (Notification(kind="mention", user_id=7, message_id=9), "mention for 7 on 9"),
        (Notification(kind="assigned", user_id=7, issue_id=4), "assigned for 7 on 4"),
        (Workspace(name="Chai and Code"), "Chai and Code"),
        (Member(user_id=7, workspace_id=1, role="owner"), "7 in 1 as owner"),
        (AuditEvent(action="update", model="channel", object_id="2"), "update channel:2"),
        (
            Invitation(email="b@example.com", workspace_id=1, role="member"),
            "b@example.com to 1 as member",
        ),
        (
            SingleSignOn(issuer="https://id.example.com", workspace_id=1),
            "https://id.example.com for 1",
        ),
        (SsoSignUp(email="c@example.com", workspace_id=1), "c@example.com into 1"),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, models.Model) else "",
)
def test_rows_name_themselves(row: models.Model, name: str) -> None:
    assert str(row) == name

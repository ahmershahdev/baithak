from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.accounts.tasks import SIGN_OFF, email_task
from apps.workspaces import sso
from apps.workspaces.invitation_tokens import new_token
from apps.workspaces.models import Invitation, SsoSignUp


@email_task
def send_invitation_email(invitation_id: int) -> None:
    invitation = (
        Invitation.objects.select_related("workspace", "invited_by")
        .filter(pk=invitation_id)
        .first()
    )
    if invitation is None or not invitation.is_pending:
        return
    token = new_token(invitation)
    inviter = invitation.invited_by
    who = (inviter.display_name or inviter.username) if inviter else "Someone"
    workspace = invitation.workspace.name
    link = f"{settings.FRONTEND_URL}/invite?token={token}"
    send_mail(
        f"{who} invited you to {workspace} on Baithak",
        f"{who} invited you to join {workspace} on Baithak as {invitation.role}.\n\n"
        f"Open this link to accept:\n\n{link}\n\n"
        "The link works once and expires in 7 days. If you did not expect this, you can ignore "
        "this email.",
        None,
        [invitation.email],
    )


@email_task
def send_sso_code(sign_up_id: int) -> None:
    sign_up = (
        SsoSignUp.objects.select_related("workspace")
        .filter(pk=sign_up_id, used_at=None, expires_at__gt=timezone.now())
        .first()
    )
    if sign_up is None:
        return
    code = sso.issue_code(sign_up)
    send_mail(
        f"{code} is your Baithak code",
        f"You signed in to {sign_up.workspace.name} through your company for the first time. "
        f"To make your Baithak account, enter this code:\n\n    {code}\n\n"
        f"It works once and expires in {sso.CODE_MINUTES} minutes. If this wasn't you, ignore "
        "this email; no account is made." + SIGN_OFF,
        None,
        [sign_up.email],
    )

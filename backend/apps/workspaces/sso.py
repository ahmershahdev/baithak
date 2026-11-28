"""Company sign-in for a workspace: its provider's settings, the proof kept in the session, and
the rule that holds members back until they use it (docs/architecture.md, Company sign-in)."""

import hashlib
import hmac
import re
import secrets
from collections.abc import Callable, Iterable
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone

from apps.accounts import oidc
from apps.core import sso as rules
from apps.core.roles import Role
from apps.files import crypto
from apps.workspaces.models import Member, SingleSignOn, SsoSignUp, Workspace

SESSION_KEY = "sso_workspaces"
HELD_BACK = "This workspace asks you to sign in through your company first."
CODE_MINUTES = 10
TRIES_PER_CODE = 3
WORKSPACE_PATH = re.compile(r"^/api/v1/workspaces/(?P<slug>[-\w]+)/")


def config_for(workspace: Workspace) -> SingleSignOn | None:
    return SingleSignOn.objects.for_workspace(workspace).first()


def provider_key(config: SingleSignOn) -> str:
    # A new issuer is a new provider: its subjects mean nothing to the old one's links.
    digest = hashlib.sha256(config.issuer.encode()).hexdigest()[:12]
    return f"sso:{config.workspace_id}:{digest}"


def callback_path(workspace: Workspace) -> str:
    return f"/api/v1/auth/sso/{workspace.slug}/callback/"


def provider(config: SingleSignOn) -> oidc.Provider:
    return oidc.Provider(
        key=provider_key(config),
        issuers=(config.issuer,),
        client_id=config.client_id,
        client_secret=crypto.unseal(bytes(config.client_secret)).decode(),
        authorize_url=config.authorize_url,
        exchange_url=config.token_url,
        jwks_url=config.jwks_url,
        callback_path=callback_path(config.workspace),
    )


def discover(issuer: str) -> dict[str, str]:
    """The provider's endpoints from its discovery document (OpenID Connect Discovery 1.0)."""
    document = oidc._fetch_json(f"{issuer.rstrip('/')}/.well-known/openid-configuration")
    if not isinstance(document, dict):
        raise oidc.Refused("The provider's discovery document is not valid.")
    named = str(document.get("issuer", ""))
    # Section 4.3: the document must name the same issuer it was fetched for.
    if named.rstrip("/") != issuer.rstrip("/"):
        raise oidc.Refused("The provider names a different issuer.")
    found = {"issuer": named}
    for field, source in (
        ("authorize_url", "authorization_endpoint"),
        ("token_url", "token_endpoint"),
        ("jwks_url", "jwks_uri"),
    ):
        value = document.get(source)
        if not isinstance(value, str) or rules.issuer_problem(value.split("?", 1)[0]):
            raise oidc.Refused(f"The provider's {source} is missing or not https.")
        found[field] = value
    return found


def proven(request: HttpRequest) -> list[int]:
    return list(request.session.get(SESSION_KEY, []))


def prove(request: HttpRequest, workspace: Workspace) -> None:
    """Call after login(): signing in as someone else starts a new session."""
    request.session[SESSION_KEY] = sorted({*proven(request), workspace.pk})


def holds_back(member: Member, proven_ids: Iterable[int]) -> bool:
    """Needs the member with select_related("workspace__sso")."""
    config: SingleSignOn | None = getattr(member.workspace, "sso", None)
    return rules.must_use_provider(
        required=config is not None and config.required,
        role=Role(member.role),
        proven=member.workspace_id in set(proven_ids),
    )


class SsoRequiredMiddleware:
    """Every workspace API call answers 403 to a member the workspace holds back. The socket
    makes the same check (apps/chat/consumers.py)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        match = WORKSPACE_PATH.match(request.path_info)
        if match and request.user.is_authenticated:
            member = (
                Member.objects.select_related("workspace", "workspace__sso")
                .filter(workspace__slug=match["slug"], user_id=request.user.pk)
                .first()
            )
            if member is not None and holds_back(member, proven(request)):
                return JsonResponse({"detail": HELD_BACK, "sso_required": True}, status=403)
        return self.get_response(request)


def _digest(code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), code.encode(), hashlib.sha256).hexdigest()


def start_sign_up(
    workspace: Workspace, provider_key_: str, claims: dict[str, Any], next_path: str
) -> SsoSignUp:
    return SsoSignUp.objects.create(
        workspace=workspace,
        provider=provider_key_,
        subject=str(claims["sub"]),
        email=str(claims.get("email", "")).strip().lower(),
        name=str(claims.get("name", ""))[:80],
        next_path=next_path,
        expires_at=timezone.now() + timedelta(minutes=CODE_MINUTES),
    )


def issue_code(sign_up: SsoSignUp) -> str:
    code = f"{secrets.randbelow(1_000_000):06d}"
    sign_up.code_hash = _digest(code)
    sign_up.save(update_fields=["code_hash"])
    return code


def redeem(workspace: Workspace, sign_up_id: int, code: str) -> SsoSignUp | None:
    """The sign-up if the code is right; three tries, ten minutes, one use."""
    now = timezone.now()
    with transaction.atomic():
        sign_up = (
            SsoSignUp.objects.for_workspace(workspace)
            .select_for_update()
            .filter(pk=sign_up_id, used_at=None, expires_at__gt=now)
            .exclude(code_hash="")
            .first()
        )
        if sign_up is None:
            return None
        if hmac.compare_digest(sign_up.code_hash, _digest(code)):
            sign_up.used_at = now
            sign_up.save(update_fields=["used_at"])
            return sign_up
        sign_up.attempts += 1
        if sign_up.attempts >= TRIES_PER_CODE:
            sign_up.used_at = now
        sign_up.save(update_fields=["attempts", "used_at"])
        return None

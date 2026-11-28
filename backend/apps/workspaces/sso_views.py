import logging
from typing import Any, cast

from django.conf import settings
from django.contrib.auth import login
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import external, lockout, oidc
from apps.accounts.models import User
from apps.accounts.serializers import CodeSerializer, DetailSerializer
from apps.accounts.views import safe_next
from apps.chat import events
from apps.chat.services import join_default_channels
from apps.core import sso as rules
from apps.core.roles import Role
from apps.files import crypto
from apps.workspaces import audit, sso
from apps.workspaces.access import membership, role_of
from apps.workspaces.invitations import mask_email
from apps.workspaces.models import Member, SingleSignOn, SsoSignUp, Workspace
from apps.workspaces.tasks import send_sso_code

logger = logging.getLogger(__name__)

SIGN_UP_KEY = "sso_sign_up"
NOT_REACHED = (
    "Could not read the provider's settings at that address. Check the issuer address: it "
    "must serve /.well-known/openid-configuration over https and name itself as the issuer."
)
WRONG_CODE = "That code is wrong or has expired. Sign in through your company again for a new one."
ACCOUNT_EXISTS = "An account with this email exists. Sign in to it first."


class SsoSettingsSerializer(serializers.Serializer[None]):
    connected = serializers.BooleanField(read_only=True)
    issuer = serializers.CharField(max_length=300)
    client_id = serializers.CharField(max_length=255)
    client_secret = serializers.CharField(
        max_length=1000, write_only=True, required=False, allow_blank=True
    )
    enforced = serializers.BooleanField(
        default=False, help_text="Required for everyone but owners."
    )
    redirect_uri = serializers.CharField(read_only=True)

    def validate_issuer(self, value: str) -> str:
        value = value.strip()
        if problem := rules.issuer_problem(value):
            raise serializers.ValidationError(problem)
        return value


class SsoSignUpSerializer(serializers.Serializer[None]):
    email = serializers.CharField()
    workspace = serializers.CharField()


class LandingSerializer(serializers.Serializer[None]):
    next = serializers.CharField()


def _settings(workspace: Workspace, config: SingleSignOn | None) -> dict[str, Any]:
    return {
        "connected": config is not None,
        "issuer": config.issuer if config else "",
        "client_id": config.client_id if config else "",
        "enforced": config.required if config else False,
        "redirect_uri": f"{settings.FRONTEND_URL}{sso.callback_path(workspace)}",
    }


def _audited(config: SingleSignOn) -> dict[str, Any]:
    return {"issuer": config.issuer, "client_id": config.client_id, "required": config.required}


class SsoSettingsView(APIView):
    def _owner(self, request: Request, slug: str) -> Member:
        member = membership(cast(User, request.user), slug)
        if role_of(member) is not Role.OWNER:
            raise PermissionDenied("Only owners can set up company sign-in.")
        return member

    @extend_schema(responses={200: SsoSettingsSerializer}, summary="Company sign-in settings")
    def get(self, request: Request, slug: str) -> Response:
        workspace = self._owner(request, slug).workspace
        return Response(_settings(workspace, sso.config_for(workspace)))

    @extend_schema(
        request=SsoSettingsSerializer,
        responses={200: SsoSettingsSerializer, 400: DetailSerializer, 403: DetailSerializer},
        summary="Connect or change the workspace's OpenID Connect provider",
    )
    def put(self, request: Request, slug: str) -> Response:
        member = self._owner(request, slug)
        workspace = member.workspace
        serializer = SsoSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        existing = sso.config_for(workspace)
        secret = data.get("client_secret", "")
        if existing is None and not secret:
            return Response(
                {"client_secret": ["Paste the client secret from your provider."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        endpoints: dict[str, str] = {}
        if existing is None or existing.issuer.rstrip("/") != data["issuer"].rstrip("/"):
            try:
                endpoints = sso.discover(data["issuer"])
            except oidc.Refused as problem:
                logger.info("Company sign-in discovery failed for %s: %s", workspace.slug, problem)
                return Response({"detail": NOT_REACHED}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            config = existing or SingleSignOn(workspace=workspace)
            before = _audited(config) if existing else dict.fromkeys(_audited(config))
            for field, value in endpoints.items():
                setattr(config, field, value)
            config.client_id = data["client_id"].strip()
            config.required = data["enforced"]
            if secret:
                config.client_secret = crypto.seal(secret.encode())
            config.save()
            changes: dict[str, Any] = audit.diff(before, _audited(config))
            if secret:
                changes["client_secret"] = ["", "changed"]
            if existing is None or changes:
                action = "sso.connect" if existing is None else "sso.update"
                audit.record(workspace, member.user, action, config, changes)
            if config.required and not before.get("required"):
                events.sso_required(workspace.pk)
        return Response(_settings(workspace, config))

    @extend_schema(
        responses={204: None, 403: DetailSerializer}, summary="Disconnect company sign-in"
    )
    def delete(self, request: Request, slug: str) -> Response:
        member = self._owner(request, slug)
        config = sso.config_for(member.workspace)
        if config is not None:
            with transaction.atomic():
                audit.record(
                    member.workspace, member.user, "sso.disconnect", config, _audited(config)
                )
                config.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _workspace_provider(slug: str) -> tuple[Workspace, oidc.Provider]:
    config = SingleSignOn.objects.select_related("workspace").filter(workspace__slug=slug).first()
    if config is None:
        raise Http404
    return config.workspace, sso.provider(config)


def _to_sign_in(problem: str) -> HttpResponseRedirect:
    return HttpResponseRedirect(f"{settings.FRONTEND_URL}/signin?error={problem}")


def _sign_in(request: HttpRequest, user: User, workspace: Workspace) -> None:
    """Signs in, joins the workspace as a member the first time, and marks the session."""
    lockout.record_success(user)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    with transaction.atomic():
        member, created = Member.objects.get_or_create(
            workspace=workspace, user=user, defaults={"role": Role.MEMBER.value}
        )
        if created:
            audit.record(workspace, user, "member.add", member, {"role": member.role, "via": "sso"})
            join_default_channels(workspace, user, Role.MEMBER)
    sso.prove(request, workspace)


class SsoStartView(APIView):
    permission_classes = (AllowAny,)
    throttle_scope = "auth"

    @extend_schema(
        responses={302: None, 404: DetailSerializer},
        summary="Go to the workspace's own provider to sign in",
    )
    def get(self, request: Request, slug: str) -> HttpResponseRedirect:
        workspace, chosen = _workspace_provider(slug)
        landing = safe_next(request.query_params.get("next"))
        if landing == "/":
            landing = f"/w/{workspace.slug}"
        return HttpResponseRedirect(oidc.start(request._request, chosen, landing))


class SsoCallbackView(APIView):
    permission_classes = (AllowAny,)
    throttle_scope = "auth"

    @extend_schema(
        responses={302: None, 404: DetailSerializer},
        summary="Where the workspace's provider sends the person back",
    )
    def get(self, request: Request, slug: str) -> HttpResponseRedirect:
        workspace, chosen = _workspace_provider(slug)
        params = request.query_params
        if params.get("error"):
            return _to_sign_in("sso_cancelled")
        signed_in = request.user if request.user.is_authenticated else None
        try:
            claims, landing = oidc.finish(
                request._request, chosen, params.get("code", ""), params.get("state", "")
            )
            user = external.company_account(chosen.key, claims, signed_in)
        except oidc.Refused:
            return _to_sign_in("sso_failed")
        except external.NotAllowed as refused:
            return _to_sign_in(refused.reason)
        except external.ConfirmEmail:
            with transaction.atomic():
                sign_up_id = sso.start_sign_up(workspace, chosen.key, claims, landing).pk
                transaction.on_commit(lambda: send_sso_code.delay(sign_up_id))
            request.session[SIGN_UP_KEY] = [workspace.pk, sign_up_id]
            return HttpResponseRedirect(f"{settings.FRONTEND_URL}/sso/confirm")
        _sign_in(request._request, user, workspace)
        return HttpResponseRedirect(f"{settings.FRONTEND_URL}{landing}")


def _pending(request: Request) -> tuple[Workspace, int] | None:
    pending = request.session.get(SIGN_UP_KEY)
    if not isinstance(pending, list) or len(pending) != 2:
        return None
    workspace = Workspace.objects.filter(pk=pending[0]).first()
    return (workspace, int(pending[1])) if workspace else None


@method_decorator(csrf_protect, name="dispatch")
class SsoConfirmView(APIView):
    permission_classes = (AllowAny,)
    throttle_scope = "auth"

    @extend_schema(
        responses={200: SsoSignUpSerializer, 404: DetailSerializer},
        summary="The first company sign-in waiting for its emailed code",
    )
    def get(self, request: Request) -> Response:
        pending = _pending(request)
        if pending is None:
            raise Http404
        workspace, sign_up_id = pending
        sign_up = (
            SsoSignUp.objects.for_workspace(workspace).filter(pk=sign_up_id, used_at=None).first()
        )
        if sign_up is None:
            raise Http404
        return Response({"email": mask_email(sign_up.email), "workspace": workspace.name})

    @extend_schema(
        request=CodeSerializer,
        responses={200: LandingSerializer, 400: DetailSerializer},
        summary="Make the account with the emailed code and sign in",
    )
    def post(self, request: Request) -> Response:
        serializer = CodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pending = _pending(request)
        if pending is None:
            return Response({"detail": WRONG_CODE}, status=status.HTTP_400_BAD_REQUEST)
        workspace, sign_up_id = pending
        sign_up = sso.redeem(workspace, sign_up_id, serializer.validated_data["code"].strip())
        if sign_up is None:
            return Response({"detail": WRONG_CODE}, status=status.HTTP_400_BAD_REQUEST)
        request.session.pop(SIGN_UP_KEY, None)
        try:
            user = external.create_confirmed(
                sign_up.provider, sign_up.subject, sign_up.email, sign_up.name
            )
        except external.NotAllowed:
            return Response({"detail": ACCOUNT_EXISTS}, status=status.HTTP_400_BAD_REQUEST)
        _sign_in(request._request, user, workspace)
        return Response({"next": sign_up.next_path})

import base64
import hashlib
import time
import urllib.parse
from typing import Any

import pytest
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core import mail
from django.test import Client, TestCase
from django.utils import timezone
from joserfc import jwt
from joserfc.jwk import RSAKey
from rest_framework.test import APIClient

from apps.accounts import oidc
from apps.accounts.models import ExternalIdentity, User
from apps.core.roles import Role
from apps.files import crypto
from apps.workspaces import tasks as workspace_tasks
from apps.workspaces.models import AuditEvent, Member, SingleSignOn, SsoSignUp, Workspace
from tests.accounts.factories import make_user
from tests.test_access import ENDPOINTS
from tests.test_access import _call as call_endpoint
from tests.test_access import _path as endpoint_path
from tests.test_access import workspace as access_workspace  # noqa: F401

pytestmark = pytest.mark.django_db

AUTH = "/api/v1/auth/"
ISSUER = "https://acme.okta.example"
CLIENT_ID = "baithak-at-acme"
KEY = RSAKey.generate_key(2048, parameters={"kid": "acme-1", "alg": "RS256", "use": "sig"})


class FakeIdp:
    """Stands in for a company's OpenID Connect provider."""

    def __init__(self) -> None:
        self.claims: dict[str, Any] = {}
        self.challenge = ""
        self.nonce = ""
        self.discovery: dict[str, Any] = {
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/oauth2/v1/authorize",
            "token_endpoint": f"{ISSUER}/oauth2/v1/token",
            "jwks_uri": f"{ISSUER}/oauth2/v1/keys",
        }

    def fetch(self, url: str, form: dict[str, str] | None = None) -> Any:
        if url.endswith("/.well-known/openid-configuration"):
            return self.discovery
        if url.endswith("/keys"):
            return {"keys": [KEY.as_dict(private=False)]}
        assert form is not None
        assert form["client_secret"] == "acme-secret"
        digest = hashlib.sha256(form["code_verifier"].encode()).digest()
        assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": "acme-00u1",
            "email": "sana@acme.example",
            "email_verified": True,
            "name": "Sana Mir",
            "iat": now,
            "exp": now + 600,
            "nonce": self.nonce,
        } | self.claims
        return {"id_token": jwt.encode({"alg": "RS256", "kid": "acme-1"}, claims, KEY)}


@pytest.fixture
def idp(monkeypatch: pytest.MonkeyPatch) -> FakeIdp:
    fake = FakeIdp()
    monkeypatch.setattr(oidc, "_fetch_json", fake.fetch)
    return fake


@pytest.fixture
def owner() -> User:
    return make_user(username="owner")


@pytest.fixture
def workspace(owner: User) -> Workspace:
    workspace = Workspace.objects.create(name="Acme", slug="acme", created_by=owner)
    Member.objects.create(workspace=workspace, user=owner, role=Role.OWNER)
    return workspace


def connect(api: APIClient, owner: User, *, required: bool = False) -> Any:
    api.force_authenticate(owner)
    response = api.put(
        "/api/v1/workspaces/acme/sso/",
        {
            "issuer": ISSUER,
            "client_id": CLIENT_ID,
            "client_secret": "acme-secret",
            "enforced": required,
        },
        format="json",
    )
    api.force_authenticate(None)
    return response


@pytest.fixture
def connected(api: APIClient, owner: User, workspace: Workspace, idp: FakeIdp) -> Workspace:
    assert connect(api, owner).status_code == 200
    return workspace


def go_and_come_back(api: APIClient, idp: FakeIdp, next_path: str = "") -> Any:
    response = api.get(f"{AUTH}sso/acme/start/", {"next": next_path} if next_path else {})
    assert response.status_code == 302
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(response["Location"]).query))
    idp.challenge, idp.nonce = query["code_challenge"], query["nonce"]
    with TestCase.captureOnCommitCallbacks(execute=True):
        return api.get(f"{AUTH}sso/acme/callback/", {"code": "c", "state": query["state"]})


def signed_in_as(api: APIClient) -> str | None:
    response = api.get(f"{AUTH}me/")
    return response.json()["email"] if response.status_code == 200 else None


class TestSettings:
    def test_connecting_finds_the_endpoints_seals_the_secret_and_is_audited(
        self, api: APIClient, owner: User, workspace: Workspace, idp: FakeIdp
    ) -> None:
        response = connect(api, owner)

        assert response.status_code == 200
        assert response.json() == {
            "connected": True,
            "issuer": ISSUER,
            "client_id": CLIENT_ID,
            "enforced": False,
            "redirect_uri": f"{settings.FRONTEND_URL}/api/v1/auth/sso/acme/callback/",
        }
        config = SingleSignOn.objects.for_workspace(workspace).get()
        assert config.token_url == f"{ISSUER}/oauth2/v1/token"
        assert b"acme-secret" not in bytes(config.client_secret)
        assert crypto.unseal(bytes(config.client_secret)) == b"acme-secret"
        event = AuditEvent.objects.for_workspace(workspace).get(action="sso.connect")
        assert "acme-secret" not in str(event.changes)

    def test_a_provider_naming_another_issuer_is_refused(
        self, api: APIClient, owner: User, workspace: Workspace, idp: FakeIdp
    ) -> None:
        idp.discovery["issuer"] = "https://evil.example"

        assert connect(api, owner).status_code == 400
        assert not SingleSignOn.objects.exists()

    def test_endpoints_that_are_not_https_are_refused(
        self, api: APIClient, owner: User, workspace: Workspace, idp: FakeIdp
    ) -> None:
        idp.discovery["token_endpoint"] = "http://10.0.0.5/token"

        assert connect(api, owner).status_code == 400

    @pytest.mark.parametrize("role", [Role.ADMIN, Role.MEMBER])
    def test_only_owners_may_set_it_up(
        self, api: APIClient, workspace: Workspace, idp: FakeIdp, role: Role
    ) -> None:
        someone = make_user(username="someone")
        Member.objects.create(workspace=workspace, user=someone, role=role)

        assert connect(api, someone).status_code == 403
        api.force_authenticate(someone)
        assert api.get("/api/v1/workspaces/acme/sso/").status_code == 403

    def test_disconnecting_is_audited(
        self, api: APIClient, owner: User, connected: Workspace
    ) -> None:
        api.force_authenticate(owner)
        response = api.delete("/api/v1/workspaces/acme/sso/")

        assert response.status_code == 204
        assert not SingleSignOn.objects.exists()
        assert AuditEvent.objects.for_workspace(connected).filter(action="sso.disconnect").exists()
        assert api.get(f"{AUTH}sso/acme/start/").status_code == 404


class TestSigningIn:
    def test_a_new_person_proves_their_email_then_joins_as_a_member(
        self, api: APIClient, connected: Workspace, idp: FakeIdp
    ) -> None:
        response = go_and_come_back(api, idp)

        assert response["Location"] == f"{settings.FRONTEND_URL}/sso/confirm"
        assert signed_in_as(api) is None
        assert not User.objects.filter(email="sana@acme.example").exists()
        assert api.get(f"{AUTH}sso/confirm/").json() == {
            "email": "s***@acme.example",
            "workspace": "Acme",
        }
        code = mail.outbox[-1].subject.split()[0]
        assert mail.outbox[-1].to == ["sana@acme.example"]

        confirmed = api.post(f"{AUTH}sso/confirm/", {"code": code}, format="json")

        assert confirmed.json() == {"next": "/w/acme"}
        assert signed_in_as(api) == "sana@acme.example"
        user = User.objects.get(email="sana@acme.example")
        assert user.email_verified
        assert not user.has_usable_password()
        assert Member.objects.for_workspace(connected).get(user=user).role == Role.MEMBER.value
        assert api.get("/api/v1/workspaces/acme/").status_code == 200

    def test_wrong_codes_run_out(self, api: APIClient, connected: Workspace, idp: FakeIdp) -> None:
        go_and_come_back(api, idp)
        code = mail.outbox[-1].subject.split()[0]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(3):
            assert (
                api.post(f"{AUTH}sso/confirm/", {"code": wrong}, format="json").status_code == 400
            )

        assert api.post(f"{AUTH}sso/confirm/", {"code": code}, format="json").status_code == 400
        assert SsoSignUp.objects.get().used_at is not None
        assert not User.objects.filter(email="sana@acme.example").exists()

    def test_the_providers_email_never_takes_over_an_existing_account(
        self, api: APIClient, connected: Workspace, idp: FakeIdp
    ) -> None:
        make_user(username="sana", email="sana@acme.example")

        response = go_and_come_back(api, idp)

        assert response["Location"] == f"{settings.FRONTEND_URL}/signin?error=link"
        assert signed_in_as(api) is None
        assert not ExternalIdentity.objects.exists()

    def test_someone_signed_in_links_their_account_and_signs_in_with_it_after(
        self, api: APIClient, connected: Workspace, idp: FakeIdp
    ) -> None:
        sana = make_user(username="sana", email="sana@acme.example")
        api.force_login(sana)

        assert go_and_come_back(api, idp)["Location"] == f"{settings.FRONTEND_URL}/w/acme"
        assert ExternalIdentity.objects.get().user == sana

        api.post(f"{AUTH}signout/")
        go_and_come_back(api, idp, "/w/acme/channels")
        assert signed_in_as(api) == "sana@acme.example"

    def test_a_token_from_another_issuer_is_refused(
        self, api: APIClient, connected: Workspace, idp: FakeIdp
    ) -> None:
        idp.claims = {"iss": "https://accounts.google.com"}

        response = go_and_come_back(api, idp)

        assert response["Location"] == f"{settings.FRONTEND_URL}/signin?error=sso_failed"

    def test_a_workspace_without_it_is_404(self, api: APIClient, workspace: Workspace) -> None:
        assert api.get(f"{AUTH}sso/acme/start/").status_code == 404
        assert api.get(f"{AUTH}sso/nowhere/callback/").status_code == 404


class TestRequired:
    @pytest.fixture
    def member(self, workspace: Workspace) -> User:
        member = make_user(username="member")
        Member.objects.create(workspace=workspace, user=member, role=Role.MEMBER)
        return member

    def test_members_are_held_back_until_they_use_it_and_owners_never(
        self, api: APIClient, owner: User, member: User, workspace: Workspace, idp: FakeIdp
    ) -> None:
        connect(api, owner, required=True)
        ExternalIdentity.objects.create(
            user=member,
            provider=f"sso:{workspace.pk}:{hashlib.sha256(ISSUER.encode()).hexdigest()[:12]}",
            subject="acme-00u1",
            email=member.email,
        )
        api.force_login(member)

        held = api.get("/api/v1/workspaces/acme/channels/")
        assert held.status_code == 403
        assert held.json()["sso_required"] is True
        assert api.get("/api/v1/workspaces/").status_code == 200

        go_and_come_back(api, idp)
        assert api.get("/api/v1/workspaces/acme/channels/").status_code == 200

        api.force_login(owner)
        assert api.get("/api/v1/workspaces/acme/channels/").status_code == 200


@pytest.mark.parametrize(("name", "method", "path", "body"), ENDPOINTS)
def test_every_workspace_endpoint_holds_back_a_member_who_skipped_it(
    api: APIClient,
    access_workspace: Workspace,  # noqa: F811
    name: str,
    method: str,
    path: str,
    body: Any,
) -> None:
    SingleSignOn.objects.create(
        workspace=access_workspace,
        issuer=ISSUER,
        client_id=CLIENT_ID,
        client_secret=crypto.seal(b"s"),
        authorize_url=f"{ISSUER}/a",
        token_url=f"{ISSUER}/t",
        jwks_url=f"{ISSUER}/k",
        required=True,
    )
    member = make_user(username="held")
    Member.objects.create(workspace=access_workspace, user=member, role=Role.ADMIN)
    api.force_login(member)

    assert call_endpoint(api, method, endpoint_path(path, access_workspace), body) == 403


@pytest.mark.django_db(transaction=True)
async def test_the_socket_refuses_a_member_who_skipped_it() -> None:
    from asgiref.sync import sync_to_async

    from config.asgi import application

    def setup() -> tuple[str, str]:
        owner = make_user(username="owner")
        workspace = Workspace.objects.create(name="Acme", slug="acme", created_by=owner)
        Member.objects.create(workspace=workspace, user=owner, role=Role.OWNER)
        member = make_user(username="member")
        Member.objects.create(workspace=workspace, user=member, role=Role.MEMBER)
        SingleSignOn.objects.create(
            workspace=workspace,
            issuer=ISSUER,
            client_id=CLIENT_ID,
            client_secret=crypto.seal(b"s"),
            required=True,
        )
        client = Client()
        client.force_login(member)
        return client.cookies["sessionid"].value, "http://localhost"

    session, origin = await sync_to_async(setup)()
    communicator = WebsocketCommunicator(
        application,
        "/ws/workspaces/acme/",
        headers=[(b"cookie", f"sessionid={session}".encode()), (b"origin", origin.encode())],
    )
    connected, code = await communicator.connect()
    assert not connected
    assert code == 4403


class TestSettingsEdges:
    def test_reading_the_settings(self, api: APIClient, owner: User, connected: Workspace) -> None:
        api.force_authenticate(owner)
        assert api.get("/api/v1/workspaces/acme/sso/").json()["connected"] is True

    def test_a_first_connection_needs_the_secret(
        self, api: APIClient, owner: User, workspace: Workspace, idp: FakeIdp
    ) -> None:
        api.force_authenticate(owner)
        response = api.put(
            "/api/v1/workspaces/acme/sso/",
            {"issuer": ISSUER, "client_id": CLIENT_ID, "enforced": False},
            format="json",
        )
        assert response.status_code == 400
        assert "client_secret" in response.json()

    def test_saving_the_same_settings_writes_no_audit_row(
        self, api: APIClient, owner: User, connected: Workspace
    ) -> None:
        before = AuditEvent.objects.count()
        api.force_authenticate(owner)
        response = api.put(
            "/api/v1/workspaces/acme/sso/",
            {"issuer": ISSUER, "client_id": CLIENT_ID, "enforced": False},
            format="json",
        )
        assert response.status_code == 200
        assert AuditEvent.objects.count() == before

    def test_disconnecting_what_was_never_connected(
        self, api: APIClient, owner: User, workspace: Workspace
    ) -> None:
        api.force_authenticate(owner)
        response = api.delete("/api/v1/workspaces/acme/sso/")
        assert response.status_code == 204

    def test_an_issuer_that_is_not_https(
        self, api: APIClient, owner: User, workspace: Workspace
    ) -> None:
        api.force_authenticate(owner)
        response = api.put(
            "/api/v1/workspaces/acme/sso/",
            {
                "issuer": "http://acme.example",
                "client_id": "x",
                "client_secret": "y",
                "enforced": False,
            },
            format="json",
        )
        assert response.status_code == 400
        assert "issuer" in response.json()

    def test_a_discovery_document_that_is_not_an_object(
        self, api: APIClient, owner: User, workspace: Workspace, idp: FakeIdp
    ) -> None:
        idp.discovery = ["not", "an", "object"]  # type: ignore[assignment]
        assert connect(api, owner).status_code == 400


class TestSignUpEdges:
    def test_cancelled_at_the_provider(self, api: APIClient, connected: Workspace) -> None:
        response = api.get(f"{AUTH}sso/acme/callback/", {"error": "access_denied"})
        assert response.status_code == 302
        assert "sso_cancelled" in response["Location"]

    def test_confirming_with_nothing_pending(self, api: APIClient, connected: Workspace) -> None:
        assert api.get(f"{AUTH}sso/confirm/").status_code == 404
        assert api.post(f"{AUTH}sso/confirm/", {"code": "123456"}, format="json").status_code == 400

    def test_a_pending_sign_up_already_used(
        self, api: APIClient, connected: Workspace, idp: FakeIdp
    ) -> None:
        go_and_come_back(api, idp)
        SsoSignUp.objects.update(used_at=timezone.now())
        assert api.get(f"{AUTH}sso/confirm/").status_code == 404

    def test_an_account_made_with_that_email_meanwhile(
        self, api: APIClient, connected: Workspace, idp: FakeIdp
    ) -> None:
        go_and_come_back(api, idp)
        code = mail.outbox[-1].subject.split()[0]
        make_user(email="sana@acme.example")
        response = api.post(f"{AUTH}sso/confirm/", {"code": code}, format="json")
        assert response.status_code == 400

    def test_a_code_for_a_sign_up_that_is_gone(self) -> None:
        workspace_tasks.send_sso_code(999_999)
